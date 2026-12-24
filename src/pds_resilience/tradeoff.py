"""How much distance does a better-balanced network cost?"""

from __future__ import annotations

import pandas as pd

from .assignment import permitted_depots
from .config import PlannerConfig
from .exact import InfeasiblePlanError, solve_assignment
from .network import MEAN_PERIOD, Network
from .planning import balanced_plan, evaluate

DEFAULT_WEIGHTS = (0.0, 0.25, 0.5, 1.0, 2.0, 3.0, 5.0, 8.0)
DEFAULT_LIMITS = (1.0, 0.99, 0.98, 0.97, 0.96, 0.9, 0.8)


def penalty_curve(
    network: Network,
    config: PlannerConfig,
    period: str = MEAN_PERIOD,
    weights: tuple[float, ...] = DEFAULT_WEIGHTS,
) -> pd.DataFrame:
    """Distance and peak utilisation as the penalty weight alpha rises."""
    plans = [balanced_plan(network, weight, config, period) for weight in weights]
    return pd.DataFrame(
        {
            "setting": weights,
            "peak_utilisation": [plan.peak_utilisation for plan in plans],
            "direct_km": [plan.direct_km for plan in plans],
        }
    )


def efficient_frontier(
    network: Network,
    config: PlannerConfig,
    period: str = MEAN_PERIOD,
    limits: tuple[float, ...] = DEFAULT_LIMITS,
) -> pd.DataFrame:
    """Shortest possible distance for each ceiling on utilisation (epsilon-constraint method).

    Ceilings that no assignment can meet are left out.
    """
    demand = network.demand(period)
    open_mask = network.open_mask()
    allowed = permitted_depots(network.distances, open_mask, config)
    rows = []
    for limit in limits:
        try:
            solution = solve_assignment(
                network.distances, demand, network.capacity * limit, allowed
            )
        except InfeasiblePlanError:
            continue
        plan = evaluate(f"{limit:.0%}", network, period, solution.assignment, config, open_mask)
        rows.append(
            {
                "setting": limit,
                "peak_utilisation": plan.peak_utilisation,
                "direct_km": plan.direct_km,
            }
        )
    return pd.DataFrame(rows, columns=["setting", "peak_utilisation", "direct_km"])
