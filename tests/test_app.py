"""Every page must render without an exception, with default and stressed settings."""

import sys
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import pds_resilience
from pds_resilience.network import Metric

ROOT = Path(__file__).resolve().parents[1]
PAGES = sorted(path.name for path in (ROOT / "app_pages").glob("*.py"))


@pytest.fixture
def app(tmp_path, monkeypatch):
    from pds_resilience.state import StateStore
    from pds_resilience.ui import common

    state = StateStore(tmp_path / "state.db")
    monkeypatch.setattr(common, "store", lambda: state)
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=90)


@pytest.mark.parametrize("page", PAGES)
@pytest.mark.parametrize("metric", list(Metric))
def test_page_renders(app, page, metric):
    app.run()
    app.selectbox(key="metric").set_value(metric)
    app.switch_page(f"app_pages/{page}").run()
    assert not app.exception


def test_closure_request_fills_the_form(app):
    app.run()
    app.switch_page("app_pages/closures.py").run()
    app.text_input(key="request").set_value("Close Vadakara and CSK in February").run()
    assert not app.exception
    assert set(app.multiselect(key="closed").value) == {"VDK", "CSK"}
    assert app.selectbox(key="closure_period").value == "2025-02"


def test_impossible_closure_is_explained(app):
    app.run()
    app.switch_page("app_pages/closures.py").run()
    app.text_input(key="request").set_value("Close CNK, KYD and VDK in January, optimise").run()
    assert not app.exception
    assert any("No plan fits" in message.value for message in app.error)


def test_sale_updates_stock_and_refuses_oversell(app):
    app.run()
    app.switch_page("app_pages/shops.py").run()

    def stock() -> str:
        return next(m.value for m in app.metric if m.label == "In stock")

    before = stock()
    app.number_input(key="sale_quantity").set_value(100.0)
    next(b for b in app.button if b.label == "Record sale").click().run()
    assert stock() != before
    app.number_input(key="sale_quantity").set_value(10_000_000.0)
    next(b for b in app.button if b.label == "Record sale").click().run()
    assert any("left in stock" in message.value for message in app.error)


@pytest.mark.parametrize("page", ["overview.py", "assignment.py", "closures.py", "siting.py"])
def test_impossible_limits_are_explained_not_raised(app, page):
    app.run()
    app.selectbox(key="base_method").set_value("Exact optimum").run()
    app.toggle(key="limit_extra").set_value(True).run()
    app.number_input(key="extra").set_value(1.0).run()
    app.switch_page(f"app_pages/{page}").run()
    assert not app.exception


def test_changed_source_files_are_loaded_again(app, monkeypatch):
    kept = {name: module for name, module in sys.modules.items() if "pds_resilience" in name}
    monkeypatch.setattr(pds_resilience, "SOURCE_STAMP", "earlier files")
    try:
        app.run()
        assert not app.exception
        assert sys.modules["pds_resilience"] is not pds_resilience
        assert sys.modules["pds_resilience.ui.common"] is not kept["pds_resilience.ui.common"]
    finally:
        sys.modules.update(kept)


def test_a_new_release_never_receives_the_old_network(app, monkeypatch):
    """Streamlit Community Cloud keeps the caches when it updates a running app."""
    from pds_resilience.ui import common

    before = common.network(Metric.ROAD)
    assert common.network(Metric.ROAD) is before
    monkeypatch.setattr(common, "SOURCE_STAMP", "next release")
    assert common.network(Metric.ROAD) is not before
