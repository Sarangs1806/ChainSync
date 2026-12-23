import pandas as pd
import streamlit as st

from pds_resilience.exact import InfeasiblePlanError
from pds_resilience.labels import (
    capacity_sentence,
    period_label,
    scenario_sentence,
    scenario_title,
)
from pds_resilience.network import MEAN_PERIOD
from pds_resilience.reports import scenario_pdf, scenario_workbook
from pds_resilience.request import parse_request
from pds_resilience.scenario import Response
from pds_resilience.ui import charts, common, maps

base_method, config = common.current()
network = common.network()
names = {depot.code: f"{depot.name} ({depot.code})" for depot in network.depots}

common.baseline()
st.session_state.setdefault("closed", ["CSK"])
st.session_state.setdefault("closure_period", MEAN_PERIOD)
st.session_state.setdefault("response", Response.RECLUSTER)


def apply_request() -> None:
    request = parse_request(st.session_state["request"], network)
    st.session_state["request_problem"] = request.problem
    if request.problem:
        return
    st.session_state["closed"] = list(request.closed)
    if request.period:
        st.session_state["closure_period"] = request.period
    if request.response:
        st.session_state["response"] = request.response


st.title("Depot closures")
st.markdown("Close one or more depots and see where their shops go.")

with st.container(border=True):
    st.text_input(
        "Describe the closure",
        key="request",
        on_change=apply_request,
        placeholder="Close CSK in August",
        help="Press Enter to fill in the fields below. You can also set them yourself.",
    )
    if st.session_state.get("request_problem"):
        st.warning(st.session_state["request_problem"])
    left, middle, right = st.columns([2, 1, 2])
    closed = left.multiselect(
        "Closed depots",
        network.depot_codes,
        key="closed",
        format_func=names.get,
        max_selections=network.n_depots - 1,
        placeholder="All depots open",
    )
    period = middle.selectbox(
        "Demand", [MEAN_PERIOD, *network.periods], key="closure_period", format_func=period_label
    )
    response = right.selectbox(
        "Response",
        list(Response),
        key="response",
        format_func=str,
        help="Transfer sends every displaced shop to one depot. Re-clustering moves only the "
        "shops that must move. Re-optimisation may move any shop.",
    )
    receiver = None
    open_codes = [code for code in network.depot_codes if code not in closed]
    if closed and response is Response.TRANSFER:
        default = open_codes.index("TKD") if "TKD" in open_codes else 0
        receiver = st.selectbox(
            "Receiving depot", open_codes, index=default, format_func=names.get, key="receiver"
        )

closed_key = tuple(code for code in network.depot_codes if code in closed)
if not closed_key and response is Response.TRANSFER:
    st.info("Choose a depot to close before transferring its shops.")
    st.stop()
name = scenario_title(closed_key, period)
try:
    result = common.scenario(base_method, config, period, closed_key, response, receiver, name)
except InfeasiblePlanError as error:
    st.error(f"No plan fits these limits. {error}")
    st.markdown(
        "Raise the depot capacity limit, remove the added-distance limit, or choose "
        "penalty re-clustering to see where the overload would fall."
    )
    st.stop()
plan = result.plan

st.subheader(name)
(st.success if plan.feasible else st.error)(
    scenario_sentence(result),
    icon=":material/check_circle:" if plan.feasible else ":material/error:",
)
columns = st.columns(4)
columns[0].metric("Shops that change depot", f"{result.moved:,}", border=True)
columns[1].metric(
    "Direct distance",
    f"{plan.direct_km:,.0f} km",
    f"{result.extra_direct_km:+,.0f} km",
    delta_color="inverse",
    border=True,
)
columns[2].metric(
    "Delivery distance",
    f"{plan.delivery_km:,.0f} km",
    f"{result.extra_delivery_km:+,.0f} km",
    delta_color="inverse",
    border=True,
)
columns[3].metric("Busiest open depot", f"{plan.peak_utilisation:.0%}", border=True)
st.caption("Changes are measured against the baseline plan with the same month of demand.")

map_tab, load_tab, moved_tab, compare_tab = st.tabs(
    ["Map", "Depot load", "Moved shops", "Compare responses"]
)
with map_tab:
    maps.scenario_map(result, key=f"closure_map_{name}_{response.name}_{receiver}")
    st.caption("Orange shops change depot, with a line to the new one. Grey shops stay.")
with load_tab:
    charts.show(charts.utilisation_bars([plan], config.capacity_limit), "closure_load")
    common.show_depots(plan, "closure_depots")
with moved_tab:
    shops = plan.shop_table(result.baseline)
    moved = shops[shops["moved"]].sort_values("extra_km", ascending=False)
    if moved.empty:
        st.info("No shop changes depot.")
    else:
        common.show_shops(
            moved,
            [
                "shop_id",
                "epos_id",
                "demand_kg",
                "previous_depot",
                "depot_code",
                "distance_km",
                "extra_km",
            ],
            "closure_moved",
        )
with compare_tab:
    rows = []
    for option in Response:
        if option is Response.TRANSFER and not closed_key:
            continue
        target = (
            receiver or ("TKD" if "TKD" in open_codes else open_codes[0])
            if option is Response.TRANSFER
            else None
        )
        label = f"Transfer to {target}" if target else option.value
        try:
            other = common.scenario(base_method, config, period, closed_key, option, target, name)
        except InfeasiblePlanError:
            rows.append({"response": label, "outcome": "No plan fits these limits."})
            continue
        rows.append(
            {
                "response": label,
                "moved": other.moved,
                "direct": other.plan.direct_km,
                "delivery": other.plan.delivery_km,
                "busiest": other.plan.peak_utilisation * 100,
                "outcome": capacity_sentence(other.plan),
            }
        )
    common.table(
        pd.DataFrame(rows),
        {
            "response": "Response",
            "moved": st.column_config.NumberColumn("Shops moved", format="localized"),
            "direct": st.column_config.NumberColumn("Direct (km)", format="localized"),
            "delivery": st.column_config.NumberColumn("Delivery (km)", format="localized"),
            "busiest": st.column_config.NumberColumn("Busiest depot", format="%.0f%%"),
            "outcome": st.column_config.TextColumn("Capacity", width="large"),
        },
        "compare_table",
    )

stem = f"pds_closure_{'_'.join(closed_key).lower() or 'none'}_{period}"
with st.container(horizontal=True):
    st.download_button(
        "Download report (PDF)",
        data=lambda: scenario_pdf(result),
        file_name=f"{stem}.pdf",
        icon=":material/picture_as_pdf:",
        on_click="ignore",
    )
    st.download_button(
        "Download data (Excel)",
        data=lambda: scenario_workbook(result),
        file_name=f"{stem}.xlsx",
        icon=":material/download:",
        on_click="ignore",
    )
    if st.button("Save scenario", icon=":material/bookmark:"):
        common.store().save_scenario(result)
        st.toast("Scenario saved.")

saved = common.store().saved_scenarios()
if len(saved):
    st.divider()
    st.subheader("Saved scenarios")
    saved["peak_utilisation"] *= 100
    saved["period"] = saved["period"].map(period_label)
    event = common.table(
        saved,
        {
            "name": "Scenario",
            "response": "Response",
            "distance": "Distance",
            "moved_shops": st.column_config.NumberColumn("Shops moved", format="localized"),
            "direct_km": st.column_config.NumberColumn("Direct (km)", format="localized"),
            "delivery_km": st.column_config.NumberColumn("Delivery (km)", format="localized"),
            "peak_utilisation": st.column_config.NumberColumn("Busiest depot", format="%.0f%%"),
            "feasible": st.column_config.CheckboxColumn("Fits"),
            "saved_at": "Saved",
        },
        "saved_table",
        on_select="rerun",
        selection_mode="multi-row",
        column_order=[
            "name",
            "response",
            "distance",
            "moved_shops",
            "direct_km",
            "delivery_km",
            "peak_utilisation",
            "feasible",
            "saved_at",
        ],
    )
    picked = saved.iloc[event.selection.rows]["id"].tolist()
    if picked and st.button(f"Delete selected ({len(picked)})", icon=":material/delete:"):
        common.store().delete_scenarios(picked)
        st.rerun()
