import pandas as pd
import streamlit as st

from pds_resilience.labels import capacity_sentence, existing_note, period_label
from pds_resilience.network import MEAN_PERIOD
from pds_resilience.planning import Method
from pds_resilience.reports import plan_workbook
from pds_resilience.ui import charts, common, maps

_, config = common.current()
network = common.network()

st.title("Depot assignment")
st.markdown("Compare the present network with three ways to decide which depot serves each shop.")
period = st.selectbox(
    "Demand",
    [MEAN_PERIOD, *network.periods],
    format_func=period_label,
    key="assignment_period",
    width=260,
)
found = {method: common.plan_or_none(method, config, period) for method in Method}
plans = {method: plan for method, plan in found.items() if plan is not None}
heuristic, exact = plans[Method.HEURISTIC], plans.get(Method.EXACT)

left, right = st.columns([2, 3], gap="large")
with left:
    st.subheader("Distance by method")
    charts.show(charts.method_bars(list(plans.values())), "method_bars")
    if exact is None:
        st.warning("No assignment fits every depot under the current limits.")
    elif heuristic.feasible:
        excess = heuristic.direct_km / exact.direct_km - 1
        st.markdown(
            f"The penalty heuristic is within **{excess:.1%}** of "
            "the shortest plan that fits every depot."
        )
    else:
        st.markdown(
            "The penalty heuristic leaves a depot over its limit here. The exact plan does not."
        )
with right:
    st.subheader("Measures")
    rows = [
        {
            "method": plan.label,
            "direct": plan.direct_km,
            "delivery": plan.delivery_km,
            "tonne_km": plan.tonne_km,
            "busiest": plan.peak_utilisation * 100,
            "fits": plan.feasible,
        }
        for plan in plans.values()
    ]
    common.table(
        pd.DataFrame(rows),
        {
            "method": "Method",
            "direct": st.column_config.NumberColumn("Direct (km)", format="localized"),
            "delivery": st.column_config.NumberColumn("Delivery (km)", format="localized"),
            "tonne_km": st.column_config.NumberColumn("Tonne-km", format="localized"),
            "busiest": st.column_config.NumberColumn("Busiest depot", format="%.0f%%"),
            "fits": st.column_config.CheckboxColumn("Fits"),
        },
        "method_table",
    )
    st.caption(
        "Delivery distance pairs nearby shops on one vehicle. Tonne-km weighs each "
        "kilometre by the load carried."
    )
    st.caption(existing_note(network) + " Recorded codes are the depot codes as supplied.")

st.divider()
st.subheader("Distance against balance")
st.markdown(
    "The penalty function makes a full depot look further away: "
    "**cost = distance × (1 + weight × utilisation)**. Raising the weight spreads the load and "
    "adds distance. The line shows the shortest distance possible at each level of load."
)
curve, frontier = common.tradeoff(config, period)
if frontier.empty:
    st.info(
        "No plan fits every depot at 100% of capacity for this month, so there is no line to draw."
    )
else:
    charts.show(charts.tradeoff_chart(curve, frontier, config.utilisation_weight), "tradeoff")

st.divider()
st.subheader("Inspect one method")
method = st.segmented_control(
    "Method",
    list(plans),
    default=Method.HEURISTIC,
    required=True,
    format_func=str,
    key="inspect_method",
    label_visibility="collapsed",
)
plan = plans[method]
st.markdown(capacity_sentence(plan))
map_tab, depot_tab, shop_tab = st.tabs(["Map", "Depots", "Shops"])
with map_tab:
    maps.plan_map(plan, key=f"assignment_map_{method.name}_{period}")
with depot_tab:
    common.show_depots(plan, "assignment_depots")
with shop_tab:
    table = plan.shop_table(plans[Method.EXISTING])
    common.show_shops(
        table,
        [
            "shop_id",
            "epos_id",
            "demand_kg",
            "previous_depot",
            "depot_code",
            "distance_km",
            "extra_km",
            "paired_with",
        ],
        "assignment_shops",
    )
    st.caption("From is the depot in the modelled existing assignment.")
st.download_button(
    "Download this plan (Excel)",
    data=lambda: plan_workbook(plan, plans[Method.EXISTING]),
    file_name=f"pds_plan_{method.name.lower()}_{period}.xlsx",
    icon=":material/download:",
    on_click="ignore",
)
