"""Immutable description of the depot network used by every planning method."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

import numpy as np
from numpy.typing import NDArray

from .geo import FloatArray

IntArray = NDArray[np.int64]
BoolArray = NDArray[np.bool_]

MEAN_PERIOD = "mean"


@dataclass(frozen=True, slots=True)
class Depot:
    code: str
    name: str
    location: str
    latitude: float
    longitude: float
    capacity_kg: float


@dataclass(frozen=True)
class Network:
    """Shops, depots, demand and distances. Rows are shops, columns are depots."""

    depots: tuple[Depot, ...]
    shop_ids: tuple[str, ...]
    epos_ids: tuple[str, ...]
    shop_coordinates: FloatArray
    distances: FloatArray
    existing: IntArray
    monthly_demand: dict[str, FloatArray]
    source_mean_demand: FloatArray

    @property
    def n_shops(self) -> int:
        return len(self.shop_ids)

    @property
    def n_depots(self) -> int:
        return len(self.depots)

    @cached_property
    def depot_codes(self) -> tuple[str, ...]:
        return tuple(depot.code for depot in self.depots)

    @cached_property
    def capacity(self) -> FloatArray:
        return np.array([depot.capacity_kg for depot in self.depots])

    @cached_property
    def periods(self) -> tuple[str, ...]:
        return tuple(self.monthly_demand)

    @cached_property
    def mean_demand(self) -> FloatArray:
        """Mean monthly demand per shop, always derived from the monthly records."""
        return np.mean(list(self.monthly_demand.values()), axis=0)

    def demand(self, period: str) -> FloatArray:
        """Demand for ``YYYY-MM``, or the monthly mean for ``"mean"``."""
        if period == MEAN_PERIOD:
            return self.mean_demand
        try:
            return self.monthly_demand[period]
        except KeyError:
            raise ValueError(f"No demand data for period {period!r}.") from None

    def open_mask(self, closed: tuple[str, ...] | frozenset[str] | set[str] = ()) -> BoolArray:
        """Return which depots are open after closing the given depot codes."""
        unknown = set(closed) - set(self.depot_codes)
        if unknown:
            raise ValueError(f"Unknown depot code: {', '.join(sorted(unknown))}")
        mask = np.array([code not in closed for code in self.depot_codes])
        if not mask.any():
            raise ValueError("At least one depot must stay open.")
        return mask
