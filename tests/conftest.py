import pytest

from pds_resilience.config import PlannerConfig
from pds_resilience.database import build_database, load_network, load_supplied_data
from pds_resilience.network import Metric
from pds_resilience.planning import Method, make_plan


@pytest.fixture(scope="session")
def database(tmp_path_factory):
    """Build from the source files, so the tests also cover the build itself."""
    return build_database(target=tmp_path_factory.mktemp("data") / "network.db")


@pytest.fixture(scope="session")
def network(database):
    """Measured by road, the default."""
    return load_network(database)


@pytest.fixture(scope="session")
def straight(network):
    """The same network measured by straight line, as in the thesis."""
    return network.measured_by(Metric.STRAIGHT)


@pytest.fixture(scope="session")
def supplied(database):
    """Every listed shop at its supplied location, with the earlier demand."""
    return load_supplied_data(database)


@pytest.fixture(scope="session")
def config():
    return PlannerConfig()


@pytest.fixture(scope="session")
def baseline(network):
    return make_plan(network, Method.HEURISTIC)
