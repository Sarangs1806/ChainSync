import pytest

from pds_resilience.config import PlannerConfig
from pds_resilience.database import build_database, load_network
from pds_resilience.planning import Method, make_plan


@pytest.fixture(scope="session")
def database(tmp_path_factory):
    """Build from the source files, so the tests also cover the build itself."""
    return build_database(target=tmp_path_factory.mktemp("data") / "network.db")


@pytest.fixture(scope="session")
def network(database):
    return load_network(database)


@pytest.fixture(scope="session")
def config():
    return PlannerConfig()


@pytest.fixture(scope="session")
def baseline(network):
    return make_plan(network, Method.HEURISTIC)
