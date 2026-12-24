"""Model parameters and file locations, kept in one place.

Every default is traceable: ``docs/METHODOLOGY.md`` lists the source of each value.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_DATA_DIR = PROJECT_ROOT / "data" / "raw"
ROAD_ACCESS_PATH = PROJECT_ROOT / "data" / "roads" / "road_access.csv"
ROAD_MATRIX_PATH = PROJECT_ROOT / "data" / "roads" / "road_matrix.npz"
DATABASE_PATH = PROJECT_ROOT / "data" / "pds_network.db"
SCHEMA_PATH = PROJECT_ROOT / "database" / "schema.sql"
RUNTIME_DATABASE_PATH = PROJECT_ROOT / "runtime" / "planner_state.db"

KM_PER_DEGREE_LATITUDE = 110.574
KM_PER_DEGREE_LONGITUDE_AT_EQUATOR = 111.320

MODELLED_SHOP_COUNTS = {"CNK": 209, "CSK": 89, "TKD": 77}
"""Shops served today by the three Kozhikode city depots (thesis table 5.1). The locations of their
shops are not reliable, so the existing assignment is modelled for them. See ``baseline.py``."""


@dataclass(frozen=True, slots=True)
class PlannerConfig:
    """Tunable parameters shared by all planning methods."""

    utilisation_weight: float = 1.0
    """Alpha in ``cost = distance * (1 + alpha * utilisation)`` (thesis eq. 3.23)."""

    capacity_limit: float = 1.0
    """Share of the nominal depot capacity that a plan may use."""

    max_distance_km: float | None = None
    """Optional ceiling on the depot-to-shop distance of a reassigned shop."""

    max_extra_km: float | None = None
    """Optional ceiling on the distance added by moving a shop off its nearest open depot."""

    vehicle_capacity_kg: float = 12_000.0
    pair_max_separation_km: float = 5.0
    pair_min_saving_km: float = 2.0
    new_site_capacity_kg: float = 1_576_000.0
    random_seed: int = 42

    def __post_init__(self) -> None:
        if self.utilisation_weight < 0:
            raise ValueError("The utilisation weight cannot be negative.")
        if not 0 < self.capacity_limit <= 1.5:
            raise ValueError("The capacity limit must be above 0% and at most 150%.")
        if self.vehicle_capacity_kg <= 0 or self.new_site_capacity_kg <= 0:
            raise ValueError("Vehicle and site capacities must be positive.")
        if self.pair_max_separation_km < 0 or self.pair_min_saving_km < 0:
            raise ValueError("Pairing limits cannot be negative.")
        for limit in (self.max_distance_km, self.max_extra_km):
            if limit is not None and limit < 0:
                raise ValueError("Distance limits cannot be negative.")
