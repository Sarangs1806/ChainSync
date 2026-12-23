import hashlib
import sqlite3
from contextlib import closing

import numpy as np
import pytest

from pds_resilience.config import DATABASE_PATH, RAW_DATA_DIR
from pds_resilience.database import DataError, build_database, read_table
from pds_resilience.geo import distance_matrix, from_plane, row_distance, to_plane
from pds_resilience.state import StateStore


def test_record_counts(network):
    assert (network.n_shops, network.n_depots, len(network.periods)) == (964, 6, 12)
    assert network.periods[0] == "2024-09"
    assert network.periods[-1] == "2025-08"


def test_mean_demand_comes_from_the_monthly_records(network):
    index = network.shop_ids.index("11KYD001")
    assert network.mean_demand[index] == pytest.approx(13_809.25)
    assert network.source_mean_demand[index] == pytest.approx(8_963.75)


def test_quality_report_flags_the_mean_demand_mismatch(database):
    findings = read_table("data_finding", database).set_index("finding_id")
    assert findings.loc["mean-demand", "severity"] == "high"
    assert "0 of 964" in findings.loc["mean-demand", "evidence"]
    assert findings.loc["completeness", "severity"] == "pass"


def test_source_hashes_match_the_files(database):
    for source in read_table("source_file", database).itertuples():
        content = (RAW_DATA_DIR / source.file_name).read_bytes()
        assert hashlib.sha256(content).hexdigest() == source.sha256


def test_shipped_database_is_up_to_date(database):
    for table in ("depot", "shop", "monthly_demand", "data_finding", "source_file"):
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
    assert row_distance(shop, depot)[0] == pytest.approx(np.hypot(d_lat, d_lon))


def test_projection_round_trip(network):
    plane = to_plane(network.shop_coordinates, 11.4)
    assert np.allclose(from_plane(plane, 11.4), network.shop_coordinates)
