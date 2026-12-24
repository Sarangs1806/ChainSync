"""Cached data access, shared settings and table formats for the Streamlit pages."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

import pandas as pd
import streamlit as st

from .. import SOURCE_STAMP
from ..config import DATABASE_PATH, ROAD_MATRIX_PATH, PlannerConfig
from ..database import build_database, load_network
from ..exact import InfeasiblePlanError
from ..network import MEAN_PERIOD, Metric, Network
from ..planning import Method, Plan, make_plan
from ..scenario import Response, ScenarioResult, monthly_analysis, run_scenario
from ..siting import ClusterCountAnalysis, SitePlan, analyse_cluster_count, propose_sites
from ..state import StateStore
from ..tradeoff import efficient_frontier, penalty_curve


def version() -> str:
    """Identify the running code and data, for use in every cache key.

    Streamlit Community Cloud updates a running app in place and keeps its caches. Without this, a
    new release would receive objects that the previous one had made.
    """
    data = [
        str(path.stat().st_mtime_ns) if path.exists() else ""
        for path in (DATABASE_PATH, ROAD_MATRIX_PATH)
    ]
    return "-".join([SOURCE_STAMP, *data])


# A network is large and never changes, so caches tell two networks apart by their distance basis.
_KEY: dict[str | type[Any], Callable[[Any], Any]] = {
    Network: lambda value: (version(), value.metric.name)
}


@st.cache_resource(show_spinner="Loading the network...", max_entries=len(Metric))
def _network(metric: Metric, release: str) -> Network:
    if not DATABASE_PATH.exists():
        build_database()
    return load_network(metric=metric)


def network(metric: Metric | None = None) -> Network:
    """The network with the distance basis chosen in the sidebar, or a given one."""
    # The session may still hold a choice made before the package was loaded again.
    return _network(Metric(metric or st.session_state.get("metric", Metric.ROAD)), version())


@st.cache_resource(max_entries=1)
def _store(release: str) -> StateStore:
    return StateStore()


def store() -> StateStore:
    return _store(version())


# Plans are immutable, so they are shared between sessions instead of copied.
@st.cache_resource(show_spinner="Planning...", max_entries=64, hash_funcs=_KEY)
def _plan(
    net: Network, method: Method, config: PlannerConfig, period: str, closed: tuple[str, ...]
) -> Plan:
    return make_plan(net, method, config, period, closed)


def plan(
    method: Method, config: PlannerConfig, period: str = MEAN_PERIOD, closed: tuple[str, ...] = ()
) -> Plan:
    return _plan(network(), method, config, period, closed)


@st.cache_resource(show_spinner="Running the scenario...", max_entries=64, hash_funcs=_KEY)
def _scenario(
    net: Network,
    base_method: Method,
    config: PlannerConfig,
    period: str,
    closed: tuple[str, ...],
    response: Response,
    transfer_to: str | None,
    name: str,
) -> ScenarioResult:
    base = _plan(net, base_method, config, MEAN_PERIOD, ())
    return run_scenario(net, base, period, closed, response, config, transfer_to, name)


def scenario(
    base_method: Method,
    config: PlannerConfig,
    period: str,
    closed: tuple[str, ...],
    response: Response,
    transfer_to: str | None,
    name: str,
) -> ScenarioResult:
    return _scenario(network(), base_method, config, period, closed, response, transfer_to, name)


@st.cache_resource(show_spinner="Planning twelve months...", max_entries=16, hash_funcs=_KEY)
def _months(
    net: Network, base_method: Method, config: PlannerConfig, closed: tuple[str, ...]
) -> tuple[pd.DataFrame, dict[str, ScenarioResult]]:
    return monthly_analysis(net, _plan(net, base_method, config, MEAN_PERIOD, ()), config, closed)


def months(
    base_method: Method, config: PlannerConfig, closed: tuple[str, ...]
) -> tuple[pd.DataFrame, dict[str, ScenarioResult]]:
    return _months(network(), base_method, config, closed)


@st.cache_data(show_spinner="Tracing the trade-off...", max_entries=16, hash_funcs=_KEY)
def _tradeoff(
    net: Network, config: PlannerConfig, period: str
) -> tuple[pd.DataFrame, pd.DataFrame]:
    return penalty_curve(net, config, period), efficient_frontier(net, config, period)


def tradeoff(config: PlannerConfig, period: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    return _tradeoff(network(), config, period)


@st.cache_data(show_spinner="Comparing depot counts...", max_entries=16, hash_funcs=_KEY)
def _cluster_counts(net: Network, config: PlannerConfig, period: str) -> ClusterCountAnalysis:
    return analyse_cluster_count(net, net.demand(period), config)


def cluster_counts(config: PlannerConfig, period: str) -> ClusterCountAnalysis:
    return _cluster_counts(network(), config, period)


@st.cache_data(show_spinner="Finding depot sites...", max_entries=32, hash_funcs=_KEY)
def _sites(net: Network, config: PlannerConfig, period: str, k: int, weighted: bool) -> SitePlan:
    return propose_sites(net, net.demand(period), k, config, weight_by_demand=weighted)


def sites(config: PlannerConfig, period: str, k: int, weighted: bool) -> SitePlan:
    return _sites(network(), config, period, k, weighted)


def settings() -> tuple[Method, PlannerConfig]:
    """Draw the sidebar settings that every page shares."""
    with st.sidebar:
        st.subheader("Planning settings")
        st.selectbox(
            "Distance",
            list(Metric),
            key="metric",
            format_func=str,
            help="Road: the shortest drive for a lorry, from OpenStreetMap-based road data. "
            "Straight line: the measure used in the thesis.",
        )
        method = st.selectbox(
            "Baseline plan",
            [Method.HEURISTIC, Method.EXACT],
            key="base_method",
            format_func=str,
            help="The plan that closures and monthly changes are measured against. The heuristic "
            "follows the thesis. The exact optimum is the shortest plan that fits every depot.",
        )
        limit = st.slider(
            "Depot capacity limit",
            80,
            110,
            100,
            step=5,
            format="%d%%",
            key="capacity_limit",
            help="The share of its stated capacity that a depot may use.",
        )
        alpha = st.slider(
            "Penalty weight",
            0.0,
            5.0,
            1.0,
            step=0.25,
            key="alpha",
            help="In cost = distance x (1 + weight x utilisation). A higher weight sends shops "
            "to emptier depots, at the price of extra distance.",
        )
        with st.expander("Delivery and distance limits"):
            vehicle = st.number_input(
                "Vehicle capacity (kg)",
                5_000,
                30_000,
                12_000,
                step=500,
                key="vehicle",
                help="Two shops can share a run when their combined demand fits one vehicle.",
            )
            separation = st.number_input(
                "Largest gap between paired shops (km)",
                0.0,
                20.0,
                5.0,
                step=0.5,
                key="separation",
            )
            limited = st.toggle(
                "Limit added distance per shop",
                key="limit_extra",
                help="Stops a shop being sent far beyond its nearest open depot. Tight limits can "
                "leave a depot over capacity.",
            )
            extra = st.number_input(
                "Largest added distance (km)",
                1.0,
                60.0,
                15.0,
                step=1.0,
                key="extra",
                disabled=not limited,
            )
    config = PlannerConfig(
        utilisation_weight=float(alpha),
        capacity_limit=limit / 100,
        vehicle_capacity_kg=float(vehicle),
        pair_max_separation_km=float(separation),
        max_extra_km=float(extra) if limited else None,
    )
    return method, config


def current() -> tuple[Method, PlannerConfig]:
    """Settings chosen in the sidebar during this run."""
    return st.session_state["_settings"]


def plan_or_none(method: Method, config: PlannerConfig, period: str = MEAN_PERIOD) -> Plan | None:
    """Return the plan, or ``None`` when no plan fits the chosen limits."""
    try:
        return plan(method, config, period)
    except InfeasiblePlanError:
        return None


def baseline() -> Plan:
    """The baseline chosen in the sidebar. Stops the page with advice if none exists."""
    method, config = current()
    try:
        return plan(method, config)
    except InfeasiblePlanError as error:
        st.error(f"No baseline plan fits these settings. {error}")
        st.markdown(
            "Raise the depot capacity limit or loosen the added-distance limit in the sidebar."
        )
        st.stop()


def table(frame: pd.DataFrame, columns: Mapping[str, Any], key: str, **options: Any) -> Any:
    """Show a table, rounding every column that is displayed as a whole number."""
    whole = [
        name
        for name, column in columns.items()
        if isinstance(column, dict)
        and name in frame
        and (column.get("type_config") or {}).get("format") == "localized"
    ]
    return st.dataframe(
        frame.assign(**{name: frame[name].round(0) for name in whole}),
        hide_index=True,
        column_config=columns,
        key=key,
        **options,
    )


def fact(slot: Any, label: str, value: str) -> None:
    """A short text fact in a bordered tile, for values too long for a metric."""
    with slot.container(border=True):
        st.caption(label)
        st.markdown(f"**{value}**")


DEPOT_COLUMNS = {
    "depot": st.column_config.TextColumn("Depot"),
    "shops": st.column_config.NumberColumn("Shops", format="localized"),
    "demand_t": st.column_config.NumberColumn("Demand (t)", format="localized"),
    "capacity_t": st.column_config.NumberColumn("Capacity (t)", format="localized"),
    "used": st.column_config.NumberColumn("Capacity used", format="%.0f%%"),
    "direct_km": st.column_config.NumberColumn("Direct distance (km)", format="localized"),
    "mean_km": st.column_config.NumberColumn("Average per shop (km)", format="%.1f"),
    "paired_shops": st.column_config.NumberColumn("Shops in pairs", format="localized"),
}

SHOP_COLUMNS = {
    "shop_id": st.column_config.TextColumn("Shop"),
    "epos_id": st.column_config.TextColumn("ePOS number"),
    "demand_kg": st.column_config.NumberColumn("Demand (kg)", format="localized"),
    "previous_depot": st.column_config.TextColumn("From"),
    "depot_code": st.column_config.TextColumn("Depot"),
    "distance_km": st.column_config.NumberColumn("Distance (km)", format="%.1f"),
    "extra_km": st.column_config.NumberColumn("Change (km)", format="%+.1f"),
    "paired_with": st.column_config.TextColumn("Paired with"),
}


def depot_frame(value: Plan) -> pd.DataFrame:
    table = value.depot_table()
    table["demand_t"] = table["demand_kg"] / 1000
    table["capacity_t"] = table["capacity_kg"] / 1000
    table["used"] = table["utilisation"] * 100
    return table[list(DEPOT_COLUMNS)]


def show_depots(value: Plan, key: str) -> None:
    table(depot_frame(value), DEPOT_COLUMNS, key)


def show_shops(frame: pd.DataFrame, columns: list[str], key: str) -> None:
    table(frame[columns], SHOP_COLUMNS, key, height=420)
