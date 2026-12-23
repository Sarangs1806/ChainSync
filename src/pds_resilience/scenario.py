"""Depot closures and monthly demand changes, measured against a baseline plan."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

import numpy as np
import pandas as pd

from .assignment import assign_by_penalty, permitted_depots, relieve_overloads
from .config import PlannerConfig
from .exact import solve_assignment
from .network import Network
from .planning import Plan, evaluate


class Response(StrEnum):
    TRANSFER = "Transfer to one depot"
    RECLUSTER = "Penalty re-clustering"
    REOPTIMISE = "Full re-optimisation"


@dataclass(frozen=True)
class ScenarioResult:
    name: str
    response: Response
    closed: tuple[str, ...]
    baseline: Plan
    """The standing plan, measured with the demand of the scenario month."""

    plan: Plan

    @property
    def moved(self) -> int:
        return int(self.plan.moved_from(self.baseline).sum())

    @property
    def displaced(self) -> int:
        """Shops whose baseline depot is closed."""
        return int((~self.plan.open_mask[self.baseline.assignment]).sum())

    @property
    def extra_direct_km(self) -> float:
        return self.plan.direct_km - self.baseline.direct_km

    @property
    def extra_delivery_km(self) -> float:
        return self.plan.delivery_km - self.baseline.delivery_km


def run_scenario(
    network: Network,
    baseline: Plan,
    period: str,
    closed: tuple[str, ...] = (),
    response: Response = Response.RECLUSTER,
    config: PlannerConfig | None = None,
    transfer_to: str | None = None,
    name: str = "",
) -> ScenarioResult:
    """Adapt ``baseline`` to one month of demand and a set of closed depots.

    * Transfer: displaced shops all go to one named depot, whatever its capacity (scenario A).
    * Re-cluster: displaced shops go to their cheapest depot by the penalty function, then
      overloads are relieved. Other shops keep their depot (scenario B).
    * Re-optimise: every shop may move; the exact model finds the shortest feasible plan.
    """
    config = config or baseline.config
    demand = network.demand(period)
    open_mask = network.open_mask(closed)
    allowed = permitted_depots(network.distances, open_mask, config)
    capacity = network.capacity * config.capacity_limit
    schedule = baseline.pairing.pairs
    standing = evaluate(
        baseline.label, network, period, baseline.assignment, config, keep_pairs=schedule
    )
    displaced = np.flatnonzero(~open_mask[baseline.assignment])
    gap = None

    if response is Response.TRANSFER:
        if transfer_to is None or transfer_to not in network.depot_codes:
            raise ValueError("Choose the depot that receives the displaced shops.")
        if transfer_to in closed:
            raise ValueError("The receiving depot must be open.")
        assignment = baseline.assignment.copy()
        assignment[displaced] = network.depot_codes.index(transfer_to)
    elif response is Response.RECLUSTER:
        assignment = baseline.assignment.copy()
        assignment[displaced] = -1
        assignment = assign_by_penalty(
            displaced,
            assignment,
            network.distances,
            demand,
            capacity,
            allowed,
            config.utilisation_weight,
        )
        assignment = relieve_overloads(
            assignment, network.distances, demand, capacity, allowed, config.utilisation_weight
        )
    else:
        solution = solve_assignment(network.distances, demand, capacity, allowed)
        assignment, gap = solution.assignment, solution.gap

    plan = evaluate(
        response.value,
        network,
        period,
        assignment,
        config,
        open_mask,
        optimality_gap=gap,
        keep_pairs=schedule,
    )
    return ScenarioResult(name or response.value, response, tuple(closed), standing, plan)


def monthly_analysis(
    network: Network,
    baseline: Plan,
    config: PlannerConfig | None = None,
    closed: tuple[str, ...] = (),
) -> tuple[pd.DataFrame, dict[str, ScenarioResult]]:
    """Re-cluster every month from the same baseline (thesis section 3.8)."""
    results = {
        period: run_scenario(network, baseline, period, closed, Response.RECLUSTER, config)
        for period in network.periods
    }
    base_pairs = baseline.pairing.pairs
    rows = []
    for period, result in results.items():
        plan, pairs = result.plan, result.plan.pairing.pairs
        rows.append(
            {
                "period": period,
                "demand_t": plan.demand.sum() / 1000,
                "baseline_peak_utilisation": result.baseline.peak_utilisation
                if not closed
                else np.nan,
                "peak_utilisation": plan.peak_utilisation,
                "mean_utilisation": plan.mean_utilisation,
                "moved_shops": result.moved,
                "stability": plan.stability(result.baseline),
                "pairs": len(pairs),
                "pairs_created": len(pairs - base_pairs),
                "pairs_broken": len(base_pairs - pairs),
                "direct_km": plan.direct_km,
                "delivery_km": plan.delivery_km,
                "delivery_change_km": plan.delivery_km - baseline.delivery_km,
                "feasible": plan.feasible,
            }
        )
    return pd.DataFrame(rows), results
