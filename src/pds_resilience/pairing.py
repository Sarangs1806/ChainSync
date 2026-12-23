"""Two-shop delivery pairing (thesis section 3.3.2 and eqs. 3.8 to 3.10).

One vehicle may serve two shops of the same depot on a depot -> first -> second run when
their combined demand fits the vehicle and the shops are closer to each other than to the
depot. Pairs are chosen greedily by distance saved, as in the Clarke-Wright method.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from .config import PlannerConfig
from .geo import FloatArray, row_distance, to_plane
from .network import IntArray


@dataclass(frozen=True)
class Pairing:
    """``partner[i]`` is the paired shop index, or -1 when shop ``i`` is served alone."""

    partner: IntArray
    delivery_km: float
    """Total one-way running distance, counting each paired run once."""

    direct_km: float
    """Total distance when every shop is served by its own run."""

    @property
    def pairs(self) -> frozenset[tuple[int, int]]:
        return frozenset((i, int(j)) for i, j in enumerate(self.partner) if j > i)

    @property
    def saving_km(self) -> float:
        return self.direct_km - self.delivery_km


def pair_shops(
    coordinates: FloatArray,
    demand: FloatArray,
    assignment: IntArray,
    assigned_km: FloatArray,
    config: PlannerConfig,
    keep: frozenset[tuple[int, int]] = frozenset(),
) -> Pairing:
    """Choose non-overlapping pairs within each depot, largest saving first.

    Pairs in ``keep`` are taken first whenever they are still feasible, so that a monthly
    update changes a standing delivery schedule only where it has to.
    """
    n = len(demand)
    partner = np.full(n, -1, dtype=np.int64)
    direct = float(assigned_km.sum())
    if n < 2:
        return Pairing(partner, direct, direct)

    # A slightly wider search radius absorbs the difference between the flat projection and
    # the depot-latitude scaling; the exact limit is applied to the exact distance below.
    plane = to_plane(coordinates, float(coordinates[:, 0].mean()))
    near = cKDTree(plane).query_pairs(config.pair_max_separation_km * 1.02, output_type="ndarray")
    if len(near) == 0:
        return Pairing(partner, direct, direct)
    first, second = near.min(axis=1), near.max(axis=1)

    separation = row_distance(coordinates[first], coordinates[second])
    longer = np.maximum(assigned_km[first], assigned_km[second])
    shorter = np.minimum(assigned_km[first], assigned_km[second])
    saving = longer - separation
    feasible = (
        (assignment[first] == assignment[second])
        & (demand[first] + demand[second] <= config.vehicle_capacity_kg)
        & (separation <= config.pair_max_separation_km)
        & (separation < shorter)
        & (saving >= config.pair_min_saving_km)
    )
    first, second, saving = first[feasible], second[feasible], saving[feasible]

    kept = np.array([pair in keep for pair in zip(first.tolist(), second.tolist(), strict=True)])
    saved = 0.0
    for index in np.lexsort((second, first, -saving, ~kept.astype(bool))):
        i, j = int(first[index]), int(second[index])
        if partner[i] < 0 and partner[j] < 0:
            partner[i], partner[j] = j, i
            saved += float(saving[index])
    return Pairing(partner, direct - saved, direct)
