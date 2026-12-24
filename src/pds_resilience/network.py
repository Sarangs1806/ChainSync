"""Immutable description of the depot network used by every planning method."""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum
from functools import cached_property

import numpy as np
from numpy.typing import NDArray

from .config import MODELLED_SHOP_COUNTS
from .geo import FloatArray, distance_matrix

IntArray = NDArray[np.int64]
BoolArray = NDArray[np.bool_]

MEAN_PERIOD = "mean"


class Metric(StrEnum):
    """How distance is measured."""

    ROAD = "Road"
    STRAIGHT = "Straight line"


@dataclass(frozen=True, slots=True)
class RoadData:
    """Road distances in kilometres and the point where each shop joins the road."""

    from_depot: FloatArray
    """Rows are shops, columns are depots."""

    between_shops: FloatArray
    """Entry ``[i, j]`` is the drive from shop ``i`` to shop ``j``."""

    points: FloatArray
    gap_km: FloatArray
    water: tuple[str, ...]
    release: str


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
    """Shops, depots, demand and distances.

    Every method reads ``distances`` and ``between_shops``, so one switch of ``metric`` changes the
    distance used by all of them.
    """

    depots: tuple[Depot, ...]
    shop_ids: tuple[str, ...]
    epos_ids: tuple[str, ...]
    shop_coordinates: FloatArray
    existing: IntArray
    """Existing depot of each shop, modelled where the source locations are not reliable."""

    recorded: IntArray
    """Existing depot of each shop as coded in the source."""

    monthly_demand: dict[str, FloatArray]
    source_monthly_demand: dict[str, FloatArray]
    """Monthly records as supplied, out of step with the shops. For validation only."""

    source_mean_demand: FloatArray
    demand_filed_under: tuple[str | None, ...]
    """Shop code beside each shop's records in the source, or ``None`` if it has no record."""

    road: RoadData
    metric: Metric = Metric.ROAD

    def measured_by(self, metric: Metric) -> Network:
        """The same network with another kind of distance."""
        return self if metric is self.metric else replace(self, metric=metric)

    @cached_property
    def distances(self) -> FloatArray:
        """Kilometres to every shop (row) from every depot (column)."""
        if self.metric is Metric.ROAD:
            return self.road.from_depot
        return distance_matrix(self.shop_coordinates, self.depot_coordinates)

    @cached_property
    def between_shops(self) -> FloatArray:
        """Kilometres from every shop (row) to every other shop (column)."""
        if self.metric is Metric.ROAD:
            return self.road.between_shops
        return distance_matrix(self.shop_coordinates, self.shop_coordinates)

    @cached_property
    def depot_coordinates(self) -> FloatArray:
        return np.array([(depot.latitude, depot.longitude) for depot in self.depots])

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
        """Mean monthly demand per shop, always derived from the monthly figures."""
        return np.mean(list(self.monthly_demand.values()), axis=0)

    @cached_property
    def modelled(self) -> BoolArray:
        """Shops whose existing depot is modelled: those recorded at a city depot."""
        codes = [self.depot_codes.index(code) for code in MODELLED_SHOP_COUNTS]
        return np.isin(self.recorded, codes)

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
