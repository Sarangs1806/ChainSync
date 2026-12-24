import hashlib
import sqlite3
from contextlib import closing
from itertools import combinations

import numpy as np
import pandas as pd
import pytest

from pds_resilience.config import DATABASE_PATH, RAW_DATA_DIR
from pds_resilience.database import EPOS_FILE, DataError, build_database, read_table
from pds_resilience.epos import STOCK_COLUMNS, ReportError, parse_offtake
from pds_resilience.geo import distance_matrix, from_plane, to_plane
from pds_resilience.placement import office_areas, place_shops
from pds_resilience.state import StateStore


def test_record_counts(network, supplied):
    assert supplied.network.n_shops == 964
    assert (network.n_shops, network.n_depots, len(network.periods)) == (942, 6, 12)
    assert network.periods[0] == "2024-09"
    assert network.periods[-1] == "2025-08"


def test_demand_is_the_quantity_on_epos(network):
    epos = pd.read_csv(RAW_DATA_DIR / EPOS_FILE, dtype={"epos_id": str})
    issued = epos.set_index(["epos_id", "period"])["issued_kg"]
    for period in ("2024-09", "2025-08"):
        expected = issued.loc[[(shop, period) for shop in network.epos_ids]]
        assert network.demand(period).tolist() == expected.tolist()


def test_only_shops_that_issued_nothing_are_left_out(network, supplied):
    left_out = set(supplied.network.shop_ids) - set(network.shop_ids)
    issued = dict(zip(supplied.epos.shop_ids, supplied.epos.mean_demand, strict=True))
    assert len(left_out) == 22
    assert all((issued[shop] == 0) == (shop in left_out) for shop in issued)


def test_subset_keeps_every_shop_with_its_own_data(network, supplied):
    listed = supplied.epos
    for i in (0, 400, 941):
        j = listed.shop_ids.index(network.shop_ids[i])
        assert network.epos_ids[i] == listed.epos_ids[j]
        assert network.existing[i] == listed.existing[j]
        assert network.mean_demand[i] == listed.mean_demand[j]
        assert (network.road.from_depot[i] == listed.road.from_depot[j]).all()
        k = listed.shop_ids.index(network.shop_ids[7])
        assert network.road.between_shops[i, 7] == listed.road.between_shops[j, k]


def _report(rows: str) -> str:
    stock = "".join(f"<td>{name}</td>" for name in STOCK_COLUMNS)
    names = ["RAW RICE", "BOILED RICE", "TOTAL", "WHEAT", "SUGAR", "ATTA", "PMGKAY Dall"]
    header = "".join(f"<td colspan=7>{name}</td>" for name in names)
    return f"<table><tr>{header}</tr><tr>{stock * 7}</tr>{rows}</table>"


def test_offtake_report_is_read():
    # OB, RECEIPT, EXTRA, MOVED, TOTAL, ISSUE and CB of each commodity, in the order of the header.
    values = [
        *(0, 100, 20, 0, 120, 90, 30),
        *(5, 0, 50, 0, 55, 40, 15),
        *(5, 100, 70, 0, 175, 130, 45),
        *(0, 0, 30, 0, 30, 10, 20),
        *([0, 9, 9, 0, 18, 9, 9] * 3),
    ]
    row = "".join(f"<td> {value}.000 </td>" for value in values)
    table = parse_offtake(_report(f"<tr><td>1</td><td><b>2157001</b></td>{row}</tr>"))
    assert table.to_dict("records") == [
        {"epos_id": "2157001", "issued_kg": 140.0, "delivered_kg": 200.0}
    ]


@pytest.mark.parametrize("page", ["<html>Service unavailable</html>", _report("")])
def test_unusable_report_is_refused(page):
    with pytest.raises(ReportError):
        parse_offtake(page)


def test_quality_report_flags_the_source_faults(database):
    findings = read_table("data_finding", database).set_index("finding_id")
    for finding, words in {"demand-source": "11KYD001", "city-locations": "0.50 km"}.items():
        assert findings.loc[finding, "severity"] == "high"
        assert words in findings.loc[finding, "evidence"]
    assert "964 of 964" in findings.loc["shop-offices", "evidence"]
    for finding in ("shop-offices", "completeness", "issued-delivered"):
        assert findings.loc[finding, "severity"] == "pass"


def test_city_shops_belong_to_the_office_of_their_number(supplied):
    network = supplied.network
    offices = {"2157": "CNK", "2158": "CSK", "2159": "TKD"}
    existing = np.array(network.depot_codes)[network.existing]
    numbered = {
        i: offices[shop[:4]] for i, shop in enumerate(network.shop_ids) if shop[:4] in offices
    }
    assert sorted(numbered) == np.flatnonzero(network.assumed_location).tolist()
    assert all(existing[i] == office for i, office in numbered.items())
    counts = np.bincount(network.existing).tolist()
    assert dict(zip(network.depot_codes, counts, strict=True)) == {
        "CNK": 77,
        "CSK": 89,
        "TKD": 209,
        "KYD": 253,
        "VDK": 214,
        "TSY": 122,
    }


def test_only_city_shops_are_placed_and_the_points_stay_the_same(supplied, database):
    network, columns = supplied.network, ["latitude", "longitude"]
    city = network.assumed_location
    shops = read_table("shop", database).sort_values("source_row")
    placed, points = shops[columns].to_numpy(), network.shop_coordinates
    assert (placed[~city] == points[~city]).all()
    assert (np.sort(placed[city], axis=0) == np.sort(points[city], axis=0)).all()

    def neighbours_of_same_office(places):
        between = distance_matrix(places[city], places[city])
        np.fill_diagonal(between, np.inf)
        nearest = np.argsort(between, axis=1)[:, :5]
        office = network.existing[city]
        return (office[nearest] == office[:, None]).mean()

    assert neighbours_of_same_office(points) < 0.4
    assert neighbours_of_same_office(placed) > 0.85


def test_road_data_follows_the_placed_shops(network, supplied):
    before = dict(zip(supplied.network.shop_ids, supplied.network.shop_coordinates, strict=True))
    source = np.array([before[shop] for shop in network.shop_ids])
    moved = np.flatnonzero((network.shop_coordinates != source).any(axis=1))
    assert len(moved) > 100
    gap = np.hypot(*(network.road.points - network.shop_coordinates).T) * 110
    assert np.allclose(gap[moved], network.road.gap_km[moved], atol=0.05)


def test_office_areas_are_the_shortest_with_their_counts():
    distances = np.random.default_rng(5).uniform(1, 20, (6, 2))
    area = office_areas(distances, np.array([2, 4]))
    assert np.bincount(area).tolist() == [2, 4]
    best = min(
        sum(distances[point, 0 if point in chosen else 1] for point in range(6))
        for chosen in combinations(range(6), 2)
    )
    assert distances[np.arange(6), area].sum() == pytest.approx(best)


def test_supplied_locations_are_kept_when_none_is_assumed(network):
    points = network.shop_coordinates
    none = np.zeros(len(points), dtype=bool)
    placed = place_shops(points, network.existing, network.depot_coordinates, none)
    assert placed.tolist() == list(range(len(points)))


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
