import sqlite3
from contextlib import closing
from dataclasses import replace
from io import BytesIO
from itertools import combinations

import numpy as np
import pandas as pd
import pytest

from pds_resilience.exact import InfeasiblePlanError
from pds_resilience.network import Metric
from pds_resilience.planning import Method, make_plan
from pds_resilience.reports import plan_workbook, scenario_pdf, scenario_workbook
from pds_resilience.request import parse_request
from pds_resilience.scenario import Response, monthly_analysis, run_scenario
from pds_resilience.siting import (
    analyse_cluster_count,
    elbow_point,
    propose_sites,
    site_table,
    substitute,
)
from pds_resilience.state import StateStore
from pds_resilience.validation import (
    PHASE4_MONTHLY_MOVES,
    phase4_monthly_moves,
    phase4_pair_first,
    reproduction_table,
)


@pytest.mark.parametrize("code", ["CNK", "CSK", "TKD", "KYD", "VDK", "TSY"])
def test_reclustering_empties_the_closed_depot_and_reports_any_overload(network, baseline, code):
    result = run_scenario(network, baseline, "mean", (code,))
    closed = network.depot_codes.index(code)
    assert (result.plan.assignment != closed).all()
    assert result.moved >= result.displaced > 0
    assert result.plan.loads.sum() == pytest.approx(network.mean_demand.sum())
    room = np.delete(network.capacity, closed).sum()
    if network.mean_demand.sum() > room:
        assert result.plan.overloaded


def test_reclustering_moves_only_the_shops_of_the_closed_depot_when_there_is_room(network):
    quiet = replace(
        network, monthly_demand={p: kg * 0.7 for p, kg in network.monthly_demand.items()}
    )
    baseline = make_plan(quiet, Method.HEURISTIC)
    for code in quiet.depot_codes:
        result = run_scenario(quiet, baseline, "mean", (code,))
        moved = result.plan.moved_from(baseline)
        assert result.plan.feasible
        assert (baseline.assignment[moved] == quiet.depot_codes.index(code)).all()
        assert result.moved == result.displaced


def test_transfer_can_overload_and_reoptimising_cannot(network, baseline):
    month, closed = "2024-10", ("CSK",)  # In an average month no plan fits without CSK.
    transfer = run_scenario(network, baseline, month, closed, Response.TRANSFER, transfer_to="TKD")
    best = run_scenario(network, baseline, month, closed, Response.REOPTIMISE)
    cluster = run_scenario(network, baseline, month, closed)
    assert transfer.plan.overloaded == ("TKD",)
    assert best.plan.feasible
    assert cluster.plan.feasible
    assert best.plan.direct_km <= cluster.plan.direct_km


def test_impossible_closure_is_reported(network, baseline):
    closed = ("CNK", "KYD", "VDK")
    with pytest.raises(InfeasiblePlanError):
        run_scenario(network, baseline, "mean", closed, Response.REOPTIMISE)
    fallback = run_scenario(network, baseline, "mean", closed)
    assert not fallback.plan.feasible
    assert fallback.plan.loads.sum() == pytest.approx(network.mean_demand.sum())


def test_transfer_needs_an_open_receiver(network, baseline):
    with pytest.raises(ValueError, match="must be open"):
        run_scenario(network, baseline, "mean", ("CSK",), Response.TRANSFER, transfer_to="CSK")


def test_monthly_analysis(network, baseline):
    table, results = monthly_analysis(network, baseline)
    assert len(table) == 12
    fits = table["demand_t"] * 1000 <= network.capacity.sum()
    assert (table["feasible"] == fits).all()
    assert table.loc[~fits, "period"].tolist() == ["2024-09", "2025-08"]
    assert np.allclose(table["stability"], 1 - table["moved_shops"] / network.n_shops)
    pairs = len(baseline.pairing.pairs)
    assert (table["pairs"] == pairs + table["pairs_created"] - table["pairs_broken"]).all()
    quiet = table[table["baseline_peak_utilisation"] <= 1]
    assert (quiet["moved_shops"] == 0).all()
    assert set(results) == set(network.periods)


def test_phase4_files_are_reproduced(supplied):
    assert reproduction_table(supplied)["matches"].all()
    network = supplied.network
    six = phase4_pair_first(network, supplied.mean_demand)
    for period, moves in PHASE4_MONTHLY_MOVES.items():
        assert phase4_monthly_moves(network, six.assignment, network.demand(period)) == moves


def test_elbow_rule_on_a_known_curve():
    assert elbow_point(np.arange(1.0, 7.0), np.array([100.0, 40.0, 15.0, 11.0, 8.0, 6.0])) == 3


def test_cluster_count_never_recommends_too_little_capacity(network, config):
    analysis = analyse_cluster_count(network, network.mean_demand, config)
    assert analysis.minimum_for_capacity == 6
    assert analysis.recommended >= 6
    assert analysis.table["total_km"].is_monotonic_decreasing


@pytest.mark.parametrize("metric", list(Metric))
@pytest.mark.parametrize("k", [6, 8])
def test_sites_fit_and_beat_the_present_network(network, config, metric, k):
    measured = network.measured_by(metric)
    plan = propose_sites(measured, network.mean_demand, k, config)
    assert plan.converged
    assert (plan.loads <= config.new_site_capacity_kg * (1 + 1e-6)).all()
    assert plan.direct_km < make_plan(measured, Method.EXACT).direct_km
    table = site_table(plan, measured)
    assert table["shops"].sum() == network.n_shops
    assert table["latitude"].is_monotonic_decreasing


def test_sites_by_road_stand_on_a_road(network, config):
    plan = propose_sites(network, network.mean_demand, 6, config)
    on_road = {tuple(point) for point in network.road.points.tolist()}
    assert all(tuple(site) in on_road for site in plan.sites.tolist())


def test_substitution_finds_the_best_sites_of_a_small_case():
    rng = np.random.default_rng(3)
    points = rng.uniform(0, 10, (12, 2))
    options = np.hypot(*(points[:, None] - points[None]).transpose(2, 0, 1))
    best = min(options[list(c)].min(axis=0).sum() for c in combinations(range(12), 3))
    sites = substitute(options, np.array([0, 1, 2]), np.ones(12))
    assert options[sites].min(axis=0).sum() == pytest.approx(best)


def test_too_few_sites_are_refused(network, config):
    with pytest.raises(InfeasiblePlanError):
        propose_sites(network, network.mean_demand, 5, config)


@pytest.mark.parametrize(
    ("text", "closed", "period"),
    [
        ("Close CSK in August", ("CSK",), "2025-08"),
        ("We may shut CRO South and Vadakara in Sept", ("CSK", "VDK"), "2024-09"),
        ("shutdown Quilandy", ("KYD",), None),
        ("February demand", (), "2025-02"),
        ("close TSO Kozhikode in May", ("TKD",), "2025-05"),
        ("close tamarind thamarassery, average month", ("TSY",), "mean"),
    ],
)
def test_requests_are_understood(network, text, closed, period):
    request = parse_request(text, network)
    assert request.problem is None
    assert (request.closed, request.period) == (closed, period)


@pytest.mark.parametrize("text", ["", "Who won the cricket?", "Close the depot in August"])
def test_unclear_requests_ask_for_more(network, text):
    assert parse_request(text, network).problem


def test_reports_open_and_agree_with_the_plan(network, baseline):
    result = run_scenario(network, baseline, "2025-08", ("CSK",), name="CSK closed")
    assert scenario_pdf(result).startswith(b"%PDF")
    moved = pd.read_excel(BytesIO(scenario_workbook(result)), sheet_name="Moved shops")
    assert len(moved) == result.moved
    shops = pd.read_excel(BytesIO(plan_workbook(baseline)), sheet_name="Shops")
    assert shops["Demand kg"].sum() == pytest.approx(network.mean_demand.sum())


def test_exports_say_which_locations_are_assumed(baseline):
    summary = pd.read_excel(BytesIO(plan_workbook(baseline)), sheet_name="Summary")
    assert "are assumed" in summary.set_index("Item").loc["Shop locations", "Value"]


def test_state_store(tmp_path, network, baseline):
    store = StateStore(tmp_path / "state.db")
    store.save_scenario(run_scenario(network, baseline, "mean", ("CSK",), name="Trial"))
    saved = store.saved_scenarios()
    assert saved["name"].tolist() == ["Trial"]
    assert saved["distance"].tolist() == ["Road"]
    store.delete_scenarios(saved["id"].tolist())
    assert store.saved_scenarios().empty

    assert store.record_sale("11KYD001", "2025-08", 40, opening_kg=100) == 60
    with pytest.raises(ValueError, match="Only 60 kg"):
        store.record_sale("11KYD001", "2025-08", 61, opening_kg=100)
    store.undo_last_sale("11KYD001", "2025-08")
    assert store.sales("11KYD001", "2025-08").empty


def test_scenarios_saved_by_version_1_0_are_kept(tmp_path):
    path = tmp_path / "state.db"
    with closing(sqlite3.connect(path)) as connection:
        connection.execute(
            "CREATE TABLE saved_scenario (id INTEGER PRIMARY KEY, saved_at TEXT, name TEXT, "
            "period TEXT, closed_depots TEXT, response TEXT, moved_shops INTEGER, direct_km REAL, "
            "delivery_km REAL, peak_utilisation REAL, feasible INTEGER)"
        )
        connection.execute(
            "INSERT INTO saved_scenario VALUES (1, '', 'Old', 'mean', 'CSK', '', 75, 1, 1, 1, 1)"
        )
        connection.commit()
    assert StateStore(path).saved_scenarios()["distance"].tolist() == ["Straight line"]
