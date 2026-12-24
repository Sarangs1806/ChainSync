"""Puts the monthly demand records back beside the shops they belong to.

In the source workbook the 12 monthly columns are out of step with the shop codes. The supplied mean
column gives the way back: it was calculated from the same records before they moved, so each mean
identifies its record. ``docs/VALIDATION.md``, section 2.2, sets out the evidence.
"""

from __future__ import annotations

from collections import defaultdict
from itertools import pairwise

import numpy as np
from numpy.typing import NDArray

from .geo import FloatArray
from .network import IntArray

NO_RECORD = -1
_TOLERANCE_KG = 0.01


def locate_records(months: FloatArray, supplied_mean: FloatArray) -> IntArray:
    """Return, for each shop, the row of ``months`` that holds its records.

    A row is recognised by its mean. A shop between two recognised neighbours takes the row between
    theirs, because the records moved in blocks. Shops without a record get ``NO_RECORD``. Records
    that already agree with most of the supplied means are left where they are.
    """
    n = len(supplied_mean)
    means = months.mean(axis=1)
    if np.isclose(means, supplied_mean, atol=_TOLERANCE_KG).mean() >= 0.5:
        return np.arange(n, dtype=np.int64)

    by_mean: defaultdict[int, list[int]] = defaultdict(list)
    for row, value in enumerate(means):
        by_mean[round(value)].append(row)
    rows = np.full(n, NO_RECORD, dtype=np.int64)
    offset = 0
    for shop, value in enumerate(supplied_mean):
        near = {round(value) + step for step in (-1, 0, 1)}
        matches = [
            row for key in near for row in by_mean[key] if abs(means[row] - value) < _TOLERANCE_KG
        ]
        if matches:
            # A few means occur twice. The block the previous shop belongs to decides.
            rows[shop] = min(matches, key=lambda row: abs(row - shop - offset))
            offset = int(rows[shop]) - shop
    if (rows != NO_RECORD).mean() < 0.5:
        return np.arange(n, dtype=np.int64)

    known = np.flatnonzero(rows != NO_RECORD)
    for before, after in pairwise(known):
        if rows[after] - rows[before] == after - before:
            rows[before:after] = rows[before] + np.arange(after - before)
    return rows


def realign(
    months: FloatArray, rows: IntArray, supplied_mean: FloatArray, office: NDArray[np.str_]
) -> FloatArray:
    """Move the records to their shops.

    A shop without a record gets its supplied mean, spread over the months in the proportions of the
    other shops of its office.
    """
    result = months[rows]
    missing = rows == NO_RECORD
    for code in np.unique(office[missing]):
        members = office == code
        total = result[members & ~missing].sum(axis=0)
        result[members & missing] = np.outer(supplied_mean[members & missing], total / total.mean())
    return result


def pattern_fit(months: FloatArray, office: NDArray[np.str_]) -> tuple[float, float]:
    """Test whether the records stand beside the right offices.

    Shops of one office share a seasonal pattern, because their stock is released together. Returns
    the share of the variation in pattern that the offices explain, and the share of all shifts of
    the records against the codes that explain at least as much. A small second value means that the
    agreement is unlikely to be chance.
    """
    level = np.log(months + 200)  # The constant keeps a month without demand finite.
    pattern = level - level.mean(axis=1, keepdims=True)
    pattern -= pattern.mean(axis=0)
    member = (office[:, None] == np.unique(office)).astype(float)
    size = member.sum(axis=0)

    def explained(shift: int) -> float:
        group_total = member.T @ np.roll(pattern, shift, axis=0)
        return float(((group_total**2).sum(axis=1) / size).sum() / (pattern**2).sum())

    fit = explained(0)
    shifts = [explained(shift) for shift in range(1, len(office))]
    return fit, float(np.mean(np.array(shifts) >= fit))
