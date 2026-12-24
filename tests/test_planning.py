from dataclasses import replace
from itertools import product

import numpy as np
import pytest

from pds_resilience.assignment import (
    assign_by_penalty,
    depot_loads,
    improve,
    minimise_penalised_total,
    penalised_cost,
    relieve_overloads,
)
from pds_resilience.config import PlannerConfig
from pds_resilience.exact import InfeasiblePlanError, solve_assignment
from pds_resilience.network import Metric
from pds_resilience.pairing import pair_shops
from pds_resilience.planning import Method, balanced_plan, make_plan
from pds_resilience.tradeoff import efficient_frontier


def test_penalty_function_is_equation_3_23():
    cost = penalised_cost(np.array([10.0, 12.0]), np.array([0.5, 0.0]), alpha=1.0)
    assert cost.tolist() == [15.0, 12.0]


def test_penalty_sends_a_shop_to_the_emptier_depot():
    distances = np.array([[1.0, 50.0], [10.0, 12.0]])
    demand, capacity = np.array([50.0, 10.0]), np.array([100.0, 100.0])
    placed = {
        alpha: assign_by_penalty(
            np.array([1]),
            np.array([0, -1]),
            distances,
            demand,
            capacity,
            np.ones((2, 2), dtype=bool),
            alpha,
        )[1]
        for alpha in (0.0, 1.0)
    }
    assert placed == {0.0: 0, 1.0: 1}


def test_exact_solver_matches_brute_force():
    rng = np.random.default_rng(7)
    for _ in range(10):
        cost = rng.uniform(1, 20, (6, 3))
        demand = rng.uniform(1, 5, 6)
        capacity = np.full(3, demand.sum() * 0.45)
        best = min(
            (
                cost[np.arange(6), list(choice)].sum()
                for choice in product(range(3), repeat=6)
                if (depot_loads(np.array(choice), demand, 3) <= capacity).all()
            ),
            default=None,
        )
        assert best is not None
        solution = solve_assignment(cost, demand, capacity, relative_gap=0)
        assert solution.objective == pytest.approx(best)


def test_exact_solver_reports_infeasible_demand():
    with pytest.raises(InfeasiblePlanError, match="exceeds the open capacity"):
        solve_assignment(np.ones((2, 1)), np.array([6.0, 6.0]), np.array([10.0]))


@pytest.mark.parametrize("method", [Method.HEURISTIC, Method.EXACT])
@pytest.mark.parametrize("period", ["mean", "2025-01", "2025-02"])
def test_plans_serve_every_shop_within_capacity(network, method, period):
    plan = make_plan(network, method, period=period)
    assert plan.assignment.min() >= 0
    assert plan.loads.sum() == pytest.approx(network.demand(period).sum())
    assert (plan.loads <= network.capacity * (1 + 1e-6)).all()


@pytest.mark.parametrize("metric", list(Metric))
def test_heuristic_is_close_to_the_proven_bound(network, metric):
    measured = network.measured_by(metric)
    exact = make_plan(measured, Method.EXACT)
    nearest = make_plan(measured, Method.NEAREST)
    heuristic = make_plan(measured, Method.HEURISTIC)
    assert nearest.direct_km <= exact.direct_km <= heuristic.direct_km
    assert heuristic.direct_km / exact.direct_km < 1.02
    assert exact.optimality_gap <= 1e-3


def test_two_shops_are_exchanged_when_neither_can_move_alone():
    distances = np.array([[10.0, 1.0], [2.0, 12.0], [1.0, 9.0]])
    demand, capacity = np.array([5.0, 4.0, 3.0]), np.array([8.0, 5.0])
    result = improve(np.array([0, 1, 0]), distances, demand, capacity, np.ones((3, 2), dtype=bool))
    assert result.tolist() == [1, 0, 0]


def test_local_search_only_shortens_and_respects_limits():
    rng = np.random.default_rng(11)
    for _ in range(20):
        distances = rng.uniform(1, 20, (30, 4))
        demand = rng.uniform(1, 5, 30)
        start = rng.integers(0, 4, 30)
        capacity = np.maximum(depot_loads(start, demand, 4), demand.sum() * 0.26)
        allowed = rng.random((30, 4)) < 0.8
        allowed[np.arange(30), start] = True
        result = improve(start, distances, demand, capacity, allowed)
        rows = np.arange(30)
        assert distances[rows, result].sum() < distances[rows, start].sum()
        assert (depot_loads(result, demand, 4) <= capacity + 1e-6).all()
        assert allowed[rows, result].all()


def test_relief_never_overfills_another_depot(network):
    demand = network.demand("2025-02")
    start = make_plan(network, Method.NEAREST, period="2025-02").assignment
    result = relieve_overloads(
        start,
        network.distances,
        demand,
        network.capacity,
        np.ones_like(network.distances, dtype=bool),
        1.0,
    )
    assert (depot_loads(result, demand, 6) <= network.capacity + 1e-6).all()


def test_distance_limit_is_respected_and_overload_stays_visible(network):
    config = PlannerConfig(max_extra_km=2.0)
    plan = make_plan(network, Method.HEURISTIC, config, "2025-02")
    extra = plan.assigned_km - network.distances.min(axis=1)
    assert extra.max() <= 2.0 + 1e-9
    assert not plan.feasible
    assert plan.overloaded == ("VDK", "TSY")


def test_penalised_search_never_raises_its_objective(network, baseline):
    def objective(assignment, alpha):
        km = np.bincount(assignment, network.distances[np.arange(network.n_shops), assignment], 6)
        load = np.bincount(assignment, network.mean_demand, 6)
        return (km * (1 + alpha * load / network.capacity)).sum()

    for alpha in (0.5, 3.0):
        result = minimise_penalised_total(
            baseline.assignment,
            network.distances,
            network.mean_demand,
            network.capacity,
            network.capacity,
            np.ones_like(network.distances, dtype=bool),
            alpha,
        )
        assert objective(result, alpha) < objective(baseline.assignment, alpha)
        assert (depot_loads(result, network.mean_demand, 6) <= network.capacity + 1e-6).all()


def test_larger_penalty_weight_buys_balance_with_distance(network, config):
    # At full demand the depots are 95% full, which leaves no room to balance.
    quiet = replace(
        network, monthly_demand={p: kg * 0.75 for p, kg in network.monthly_demand.items()}
    )
    light, heavy = (balanced_plan(quiet, alpha, config) for alpha in (0.0, 5.0))
    assert heavy.peak_utilisation < light.peak_utilisation
    assert heavy.direct_km > light.direct_km


def test_frontier_costs_more_distance_as_the_ceiling_falls(network, config):
    frontier = efficient_frontier(network, config, limits=(1.0, 0.97, 0.5))
    assert frontier["setting"].tolist() == [1.0, 0.97]  # 50% cannot hold the demand
    assert frontier["direct_km"].is_monotonic_increasing


def test_pairs_obey_every_rule(network, baseline, config):
    pairs = baseline.pairing.pairs
    assert pairs
    seen = [shop for pair in pairs for shop in pair]
    assert len(seen) == len(set(seen))
    for i, j in pairs:
        assert baseline.assignment[i] == baseline.assignment[j]
        assert baseline.demand[i] + baseline.demand[j] <= config.vehicle_capacity_kg


def test_paired_run_is_counted_once():
    # The vehicle calls at the nearer shop first, so the 1.5 km drive from it counts,
    # not the 3 km back.
    between = np.array([[0.0, 1.5], [3.0, 0.0]])
    km = np.array([20.0, 21.0])
    result = pair_shops(
        between, np.array([5_000.0, 6_000.0]), np.array([0, 0]), km, PlannerConfig()
    )
    assert result.delivery_km == pytest.approx(21.5)
    assert result.direct_km == 41.0


def test_pairing_needs_vehicle_room(network, baseline, config):
    small = replace(config, vehicle_capacity_kg=1.0)
    pairing = pair_shops(
        network.between_shops,
        baseline.demand,
        baseline.assignment,
        baseline.assigned_km,
        small,
    )
    assert not pairing.pairs
    assert pairing.delivery_km == pairing.direct_km


@pytest.mark.parametrize(
    "changes", [{"utilisation_weight": -1}, {"capacity_limit": 0}, {"max_extra_km": -2}]
)
def test_invalid_settings_are_refused(changes):
    with pytest.raises(ValueError):
        PlannerConfig(**changes)


def test_headline_figures_match_the_documents(network, straight):
    """README.md and docs/VALIDATION.md quote these totals."""
    expected = {
        Method.EXISTING: (13_256, 10_409),
        Method.NEAREST: (11_120, 8_542),
        Method.HEURISTIC: (12_578, 9_890),
        Method.EXACT: (12_416, 9_757),
    }
    for method, (by_road, by_line) in expected.items():
        # Two exact plans can differ within the solver's 0.1% tolerance.
        tolerance = 13 if method is Method.EXACT else 0.6
        assert make_plan(network, method).direct_km == pytest.approx(by_road, abs=tolerance)
        assert make_plan(straight, method).direct_km == pytest.approx(by_line, abs=tolerance)
