import hashlib
import sqlite3
from contextlib import closing
from itertools import combinations

import numpy as np
import pytest

from pds_resilience.alignment import NO_RECORD, locate_records, pattern_fit, realign
from pds_resilience.baseline import compact_assignment
from pds_resilience.config import DATABASE_PATH, MODELLED_SHOP_COUNTS, RAW_DATA_DIR
from pds_resilience.database import DataError, build_database, read_table
from pds_resilience.geo import distance_matrix, from_plane, to_plane
from pds_resilience.state import StateStore


def test_record_counts(network):
    assert (network.n_shops, network.n_depots, len(network.periods)) == (964, 6, 12)
    assert network.periods[0] == "2024-09"
    assert network.periods[-1] == "2025-08"


def test_demand_records_are_moved_to_their_shops(network):
    index = network.shop_ids.index("11KYD001")
    assert network.demand_filed_under[index] == "2159332"
    assert network.mean_demand[index] == pytest.approx(8_963.75)
    filed = np.mean(list(network.source_monthly_demand.values()), axis=0)
    assert filed[index] == pytest.approx(13_809.25)

    used = [code for code in network.demand_filed_under if code is not None]
    assert len(used) == len(set(used)) == 941
    agree = np.isclose(network.mean_demand, network.source_mean_demand, atol=0.01)
    assert agree.sum() == 950  # 927 recognised by their mean and 23 estimated from it


def test_moved_records_fit_the_offices_and_filed_ones_do_not(network):
    office = np.array(network.depot_codes)[network.recorded]
    has_record = np.array([code is not None for code in network.demand_filed_under])
    filed = np.column_stack(list(network.source_monthly_demand.values()))
    moved = np.column_stack(list(network.monthly_demand.values()))
    fit_filed, chance_filed = pattern_fit(filed, office)
    fit_moved, chance_moved = pattern_fit(moved[has_record], office[has_record])
    assert fit_moved > fit_filed
    assert chance_filed > 0.3
    assert chance_moved < 0.01


def test_records_that_agree_are_left_alone():
    months = np.random.default_rng(1).uniform(1_000, 9_000, (40, 12))
    assert locate_records(months, months.mean(axis=1)).tolist() == list(range(40))


def test_a_shifted_block_is_found_again():
    rng = np.random.default_rng(1)
    true = rng.uniform(1_000, 9_000, (40, 12))
    supplied = true.mean(axis=1)
    supplied[20] -= 1_000  # edited by hand, so recognised only by its position
    rows = locate_records(np.roll(true, 5, axis=0), supplied)
    assert rows.tolist() == [(shop + 5) % 40 for shop in range(40)]


def test_a_shop_without_records_keeps_its_supplied_mean():
    months = np.array([[1.0, 3.0], [2.0, 6.0], [9.0, 9.0]])
    rows = np.array([0, 1, NO_RECORD])
    result = realign(months, rows, np.array([2.0, 4.0, 10.0]), np.array(["A", "A", "A"]))
    assert result.tolist() == [[1.0, 3.0], [2.0, 6.0], [5.0, 15.0]]


def test_quality_report_flags_the_source_faults(database):
    findings = read_table("data_finding", database).set_index("finding_id")
    for finding, words in {"demand-misfiled": "0 of 964", "city-locations": "0.50 km"}.items():
        assert findings.loc[finding, "severity"] == "high"
        assert words in findings.loc[finding, "evidence"]
    assert findings.loc["completeness", "severity"] == "pass"


def test_existing_assignment_is_modelled_for_the_city_only(network):
    codes = np.array(network.depot_codes)
    city = network.modelled
    assert city.sum() == 375
    assert (network.existing[~city] == network.recorded[~city]).all()
    counts = dict(zip(*np.unique(codes[network.existing[city]], return_counts=True), strict=True))
    assert counts == MODELLED_SHOP_COUNTS


def test_compact_assignment_is_the_shortest_with_its_counts():
    distances = np.random.default_rng(5).uniform(1, 20, (7, 3))
    recorded = np.array([0, 0, 1, 1, 1, 2, 0])
    result = compact_assignment(distances, recorded, {0: 2, 1: 4})
    assert result[5] == 2
    city = [0, 1, 2, 3, 4, 6]
    best = min(
        sum(distances[shop, 0 if shop in chosen else 1] for shop in city)
        for chosen in combinations(city, 2)
    )
    assert distances[city, result[city]].sum() == pytest.approx(best)
    with pytest.raises(ValueError, match="add up to 5"):
        compact_assignment(distances, recorded, {0: 2, 1: 3})


def test_source_hashes_match_the_files(database):
    for source in read_table("source_file", database).itertuples():
        content = (RAW_DATA_DIR / source.file_name).read_bytes()
        assert hashlib.sha256(content).hexdigest() == source.sha256


def test_shipped_database_is_up_to_date(database):
    for table in ("depot", "shop", "monthly_demand", "road_access", "data_finding", "source_file"):
        assert read_table(table, DATABASE_PATH).equals(read_table(table, database))


def test_reference_database_is_opened_read_only(database):
    with (
        sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True) as connection,
        pytest.raises(sqlite3.OperationalError),
    ):
        connection.execute("DELETE FROM shop")


def test_failed_build_keeps_the_existing_database(tmp_path):
    target = tmp_path / "network.db"
    target.write_text("previous")
    with pytest.raises(FileNotFoundError):
        build_database(raw_dir=tmp_path, target=target)
    assert target.read_text() == "previous"


def test_missing_database_says_how_to_build_it(tmp_path):
    with pytest.raises(DataError, match="build_database"):
        read_table("shop", tmp_path / "absent.db")


def test_databases_avoid_strict_tables(tmp_path):
    """STRICT needs SQLite 3.37; Streamlit Community Cloud has 3.34 and could not open the file."""
    state_path = tmp_path / "state.db"
    StateStore(state_path)
    for path in (DATABASE_PATH, state_path):
        with closing(sqlite3.connect(path)) as connection:
            definitions = connection.execute("SELECT sql FROM sqlite_master").fetchall()
        assert definitions
        assert not any("STRICT" in (sql or "").upper() for (sql,) in definitions)


def test_distance_formula():
    shop, depot = np.array([[11.5, 75.8]]), np.array([[11.4, 75.7]])
    d_lat, d_lon = 0.1 * 110.574, 0.1 * 111.32 * np.cos(np.radians(11.4))
    assert distance_matrix(shop, depot)[0, 0] == pytest.approx(np.hypot(d_lat, d_lon))


def test_projection_round_trip(network):
    plane = to_plane(network.shop_coordinates, 11.4)
    assert np.allclose(from_plane(plane, 11.4), network.shop_coordinates)
