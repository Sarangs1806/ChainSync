"""Road distances: the shipped files, and the routing rules on a small invented map."""

import numpy as np
import pytest

from pds_resilience.database import DataError, build_database, read_table
from pds_resilience.geo import distance_matrix
from pds_resilience.network import Metric
from pds_resilience.quality import REMOTE_GAP_M
from pds_resilience.roads import lorry_directions, measure


def test_road_is_never_shorter_than_the_straight_line(network, straight):
    assert (network.distances >= straight.distances * 0.999).all()
    assert (network.between_shops >= straight.between_shops * 0.999).all()
    assert np.isfinite(network.between_shops).all()


def test_model_agrees_with_the_measured_sample(supplied, database):
    network = supplied.epos.measured_by(Metric.ROAD)
    sample = read_table("road_distance_sample", database)
    shop = [network.epos_ids.index(epos) for epos in sample["epos_id"]]
    model = network.distances[shop, network.depot_codes.index("KYD")]
    assert model.sum() == pytest.approx(sample["road_km"].sum(), rel=0.03)
    assert (abs(model / sample["road_km"] - 1) < 0.2).all()


def test_misplaced_shops_are_listed(network, database):
    findings = read_table("data_finding", database).set_index("finding_id")
    assert sum(bool(water) for water in network.road.water) == 10
    assert findings.loc["shops-in-water", "evidence"].startswith("1 shop(s): 11KYD225")
    remote = (network.road.gap_km * 1000 > REMOTE_GAP_M) & ~network.assumed_location
    on_land = np.array([not water for water in network.road.water])
    assert findings.loc["shops-off-road", "evidence"].startswith(f"{(remote & on_land).sum()} ")


def test_distances_for_other_locations_are_refused(tmp_path):
    other = tmp_path / "road_access.csv"
    other.write_text("place_id,latitude,longitude\nCNK,11.0,75.0\n")
    with pytest.raises(DataError, match="build_road_distances"):
        build_database(target=tmp_path / "network.db", road_access_path=other)


def test_access_rules():
    one_way = {"access_type": "denied", "when": {"heading": "backward"}}
    no_lorries = {"access_type": "denied", "when": {"mode": ["hgv"]}}
    no_cycles = {"access_type": "denied", "when": {"mode": ["bicycle"]}}
    assert lorry_directions(None) == (True, True)
    assert lorry_directions([one_way]) == (True, False)
    assert lorry_directions([no_lorries]) == (False, False)
    assert lorry_directions([no_cycles]) == (True, True)


def test_routing_on_a_small_map():
    """A square of roads, one side one-way, with a footpath, a cut-off road and a pond.

    The corners are 0.01 degrees apart. A stands on the west side and B on the east side.
    """
    shapely = pytest.importorskip("shapely")
    corners = {"sw": (75.0, 11.0), "nw": (75.0, 11.01), "ne": (75.01, 11.01), "se": (75.01, 11.0)}

    def road(start, end, kind="residential", rules=None):
        return {
            "geometry": shapely.LineString([corners[start], corners[end]]),
            "subtype": "road",
            "class": kind,
            "connectors": [{"at": 0.0, "connector_id": start}, {"at": 1.0, "connector_id": end}],
            "access_restrictions": rules,
        }

    corners |= {"far": (75.02, 11.005), "farther": (75.021, 11.005)}
    one_way = [{"access_type": "denied", "when": {"heading": "backward"}}]
    roads = [
        road("sw", "nw"),
        road("nw", "ne", rules=one_way),
        road("se", "ne"),
        road("sw", "se"),
        road("nw", "se", kind="footway"),
        road("far", "farther"),
    ]
    pond = {"geometry": shapely.box(75.019, 11.004, 75.022, 11.006), "subtype": "pond"}
    # A and B are on the roads; C is in the pond beside the cut-off road.
    places = np.array([[11.008, 75.0], [11.008, 75.01], [11.005, 75.02]])
    metres, access = measure(places, roads, [pond])

    width = distance_matrix(np.array([[11.01, 75.0]]), np.array([[11.01, 75.01]]))[0, 0] * 1000
    height = 0.01 * 110_574
    assert metres[0, 1] == pytest.approx(0.4 * height + width, rel=1e-3)
    assert metres[1, 0] == pytest.approx(1.6 * height + width, rel=1e-3)
    assert access["water"].tolist() == ["", "", "pond"]
    assert access["gap_m"].tolist() == pytest.approx([0, 0, width], rel=1e-3, abs=0.01)
    assert metres[1, 2] == pytest.approx(0.3 * height + width, rel=1e-3)
