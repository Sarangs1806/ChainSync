"""Plans: one assignment of every shop, with its measures."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

import numpy as np
import pandas as pd

from .assignment import (
    depot_loads,
    improve,
    minimise_penalised_total,
    nearest_depot,
    permitted_depots,
    relieve_overloads,
)
from .config import PlannerConfig
from .exact import solve_assignment
from .geo import FloatArray
from .network import MEAN_PERIOD, BoolArray, IntArray, Network
from .pairing import Pairing, pair_shops


class Method(StrEnum):
    RECORDED = "Recorded codes"
    EXISTING = "Existing (modelled)"
    NEAREST = "Nearest depot"
    HEURISTIC = "Penalty heuristic"
    EXACT = "Exact optimum"


@dataclass(frozen=True)
class Plan:
    """An assignment and everything measured from it."""

    label: str
    network: Network
    period: str
    demand: FloatArray
    open_mask: BoolArray
    assignment: IntArray
    pairing: Pairing
    config: PlannerConfig
    optimality_gap: float | None = None

    @property
    def assigned_km(self) -> FloatArray:
        return self.network.distances[np.arange(self.network.n_shops), self.assignment]

    @property
    def loads(self) -> FloatArray:
        return depot_loads(self.assignment, self.demand, self.network.n_depots)

    @property
    def utilisation(self) -> FloatArray:
        """Load over nominal capacity, per depot."""
        return self.loads / self.network.capacity

    @property
    def direct_km(self) -> float:
        return self.pairing.direct_km

    @property
    def delivery_km(self) -> float:
        return self.pairing.delivery_km

    @property
    def tonne_km(self) -> float:
        return float(self.assigned_km @ self.demand / 1000)

    @property
    def peak_utilisation(self) -> float:
        return float(self.utilisation[self.open_mask].max())

    @property
    def mean_utilisation(self) -> float:
        """Average utilisation across open depots (thesis eq. 3.22)."""
        return float(self.utilisation[self.open_mask].mean())

    @property
    def overloaded(self) -> tuple[str, ...]:
        limit = self.config.capacity_limit + 1e-9
        return tuple(
            code
            for code, value in zip(self.network.depot_codes, self.utilisation, strict=True)
            if value > limit
        )

    @property
    def feasible(self) -> bool:
        return not self.overloaded

    def moved_from(self, reference: Plan) -> BoolArray:
        return self.assignment != reference.assignment

    def stability(self, reference: Plan) -> float:
        """Share of shops that keep their depot (thesis eq. 3.24)."""
        return float(1 - self.moved_from(reference).mean())

    def depot_table(self) -> pd.DataFrame:
        """One row per depot, open or closed."""
        km = self.assigned_km
        counts = np.bincount(self.assignment, minlength=self.network.n_depots)
        totals = np.bincount(self.assignment, weights=km, minlength=self.network.n_depots)
        paired = np.bincount(
            self.assignment, weights=self.pairing.partner >= 0, minlength=self.network.n_depots
        )
        return pd.DataFrame(
            {
                "depot_code": self.network.depot_codes,
                "depot": [depot.name for depot in self.network.depots],
                "open": self.open_mask,
                "shops": counts,
                "demand_kg": self.loads,
                "capacity_kg": self.network.capacity,
                "utilisation": self.utilisation,
                "direct_km": totals,
                "mean_km": np.divide(totals, counts, out=np.zeros_like(totals), where=counts > 0),
                "paired_shops": paired.astype(int),
            }
        )

    def shop_table(self, reference: Plan | None = None) -> pd.DataFrame:
        """One row per shop, with the reference depot when one is given."""
        codes = np.array(self.network.depot_codes)
        ids = np.array(self.network.shop_ids, dtype=object)
        partner = self.pairing.partner
        table = pd.DataFrame(
            {
                "shop_id": ids,
                "epos_id": self.network.epos_ids,
                "latitude": self.network.shop_coordinates[:, 0],
                "longitude": self.network.shop_coordinates[:, 1],
                "demand_kg": self.demand,
                "recorded_depot": codes[self.network.recorded],
                "depot_code": codes[self.assignment],
                "distance_km": self.assigned_km,
                "paired_with": [ids[j] if j >= 0 else None for j in partner],
            }
        )
        if reference is not None:
            table["previous_depot"] = codes[reference.assignment]
            table["moved"] = self.moved_from(reference)
            table["extra_km"] = self.assigned_km - reference.assigned_km
        return table


def evaluate(
    label: str,
    network: Network,
    period: str,
    assignment: IntArray,
    config: PlannerConfig,
    open_mask: BoolArray | None = None,
    optimality_gap: float | None = None,
    keep_pairs: frozenset[tuple[int, int]] = frozenset(),
) -> Plan:
    """Measure an assignment, pairing shops for delivery along the way."""
    demand = network.demand(period)
    assigned_km = network.distances[np.arange(network.n_shops), assignment]
    return Plan(
        label=label,
        network=network,
        period=period,
        demand=demand,
        open_mask=network.open_mask() if open_mask is None else open_mask,
        assignment=assignment,
        pairing=pair_shops(
            network.between_shops, demand, assignment, assigned_km, config, keep_pairs
        ),
        config=config,
        optimality_gap=optimality_gap,
    )


def make_plan(
    network: Network,
    method: Method,
    config: PlannerConfig | None = None,
    period: str = MEAN_PERIOD,
    closed: tuple[str, ...] = (),
) -> Plan:
    """Plan the whole network from scratch with one method."""
    config = config or PlannerConfig()
    demand = network.demand(period)
    open_mask = network.open_mask(closed)
    allowed = permitted_depots(network.distances, open_mask, config)
    capacity = network.capacity * config.capacity_limit
    gap = None

    if method in (Method.RECORDED, Method.EXISTING):
        if closed:
            raise ValueError("The existing assignment is only defined with every depot open.")
        assignment = network.recorded if method is Method.RECORDED else network.existing
    elif method is Method.NEAREST:
        assignment = nearest_depot(network.distances, open_mask)
    elif method is Method.HEURISTIC:
        start = nearest_depot(network.distances, open_mask)
        assignment = relieve_overloads(
            start, network.distances, demand, capacity, allowed, config.utilisation_weight
        )
        assignment = improve(assignment, network.distances, demand, capacity, allowed)
    else:
        solution = solve_assignment(network.distances, demand, capacity, allowed)
        assignment, gap = solution.assignment, solution.gap

    return evaluate(
        method.value, network, period, assignment, config, open_mask, optimality_gap=gap
    )


def balanced_plan(
    network: Network, alpha: float, config: PlannerConfig, period: str = MEAN_PERIOD
) -> Plan:
    """Minimise total penalised cost, so that ``alpha`` sets the weight given to balance."""
    start = make_plan(network, Method.HEURISTIC, config, period)
    assignment = minimise_penalised_total(
        start.assignment,
        network.distances,
        start.demand,
        network.capacity,
        network.capacity * config.capacity_limit,
        permitted_depots(network.distances, start.open_mask, config),
        alpha,
    )
    return evaluate(f"Penalty weight {alpha:g}", network, period, assignment, config)
