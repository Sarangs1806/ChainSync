"""Exact assignment as a mixed-integer linear programme (HiGHS solver through SciPy).

This is the classic generalised assignment problem: thesis eqs. 3.5, 3.6 and 3.11 without
the pairing variables. It gives the shortest direct distance that respects every capacity, and a
proven bound against which the heuristic is measured.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import csr_array

from .geo import FloatArray
from .network import BoolArray, IntArray


class InfeasiblePlanError(ValueError):
    """Raised when no assignment that satisfies all limits could be found."""


@dataclass(frozen=True)
class ExactSolution:
    assignment: IntArray
    objective: float
    lower_bound: float

    @property
    def gap(self) -> float:
        """Relative distance between the solution and the proven bound."""
        if self.objective == 0:
            return 0.0
        return max(0.0, (self.objective - self.lower_bound) / abs(self.objective))


def solve_assignment(
    cost: FloatArray,
    demand: FloatArray,
    capacity: FloatArray,
    allowed: BoolArray | None = None,
    *,
    relative_gap: float = 1e-3,
    time_limit_s: float = 30.0,
) -> ExactSolution:
    """Minimise total cost so that each shop has one site and no site exceeds its capacity."""
    n, m = cost.shape
    allowed = np.ones((n, m), dtype=bool) if allowed is None else allowed
    if not allowed.any(axis=1).all():
        raise InfeasiblePlanError("At least one shop has no permitted depot under these limits.")
    usable = capacity[allowed.any(axis=0)].sum()
    if demand.sum() > usable:
        raise InfeasiblePlanError(
            f"Demand of {demand.sum() / 1000:,.0f} t exceeds the open capacity of "
            f"{usable / 1000:,.0f} t."
        )

    shop, site = np.nonzero(allowed)
    variable = np.arange(len(shop))
    one_site = csr_array((np.ones(len(shop)), (shop, variable)), shape=(n, len(shop)))
    # Loads are scaled to a share of capacity, which keeps the coefficients well conditioned.
    load = csr_array((demand[shop] / capacity[site], (site, variable)), shape=(m, len(shop)))
    result = milp(
        cost[shop, site],
        constraints=[LinearConstraint(one_site, 1, 1), LinearConstraint(load, -np.inf, 1)],
        integrality=np.ones(len(shop)),
        bounds=Bounds(0, 1),
        options={"mip_rel_gap": relative_gap, "time_limit": time_limit_s},
    )
    if result.x is None:
        if result.status == 2:
            raise InfeasiblePlanError("No assignment satisfies the capacity and distance limits.")
        raise InfeasiblePlanError(f"No plan was found within {time_limit_s:.0f} seconds.")

    assignment = np.empty(n, dtype=np.int64)
    chosen = result.x > 0.5
    assignment[shop[chosen]] = site[chosen]
    return ExactSolution(assignment, float(result.fun), float(result.mip_dual_bound))
