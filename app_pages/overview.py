import streamlit as st

from pds_resilience.labels import distance_basis, existing_note
from pds_resilience.planning import Method
from pds_resilience.ui import charts, common, maps

base_method, config = common.current()
existing = common.plan(Method.EXISTING, config)
base = common.baseline()
network = common.network()

st.title("Kozhikode PDS network")
saving = 1 - base.direct_km / existing.direct_km
if base.feasible:
    capacity = "and keeps every depot within its limit"
else:
    capacity = f"but leaves {', '.join(base.overloaded)} over the limit"
st.markdown(
    f"The baseline plan serves {network.n_shops} shops from {network.n_depots} depots. It cuts "
    f"direct distance by **{saving:.0%}** against the modelled existing assignment "
    f"{capacity}."
)

columns = st.columns(4)
columns[0].metric(
    "Direct distance",
    f"{base.direct_km:,.0f} km",
    f"{base.direct_km - existing.direct_km:,.0f} km",
    delta_color="inverse",
    border=True,
    help=f"{distance_basis(network)} if each shop has its own run.",
)
columns[1].metric(
    "Delivery distance",
    f"{base.delivery_km:,.0f} km",
    f"{base.delivery_km - existing.delivery_km:,.0f} km",
    delta_color="inverse",
    border=True,
    help="The same, after nearby shops are paired on one vehicle.",
)
columns[2].metric(
    "Busiest depot",
    f"{base.peak_utilisation:.0%}",
    f"{(base.peak_utilisation - existing.peak_utilisation) * 100:+.0f} points",
    delta_color="inverse",
    border=True,
    help="Share of depot capacity used.",
)
columns[3].metric(
    "Shops that change depot",
    f"{int(base.moved_from(existing).sum()):,}",
    f"{base.moved_from(existing).mean():.0%} of all shops",
    delta_color="off",
    delta_arrow="off",
    border=True,
)
st.caption(f"{distance_basis(network)}. {existing_note(network)}")

left, right = st.columns([3, 2], gap="large")
with left:
    views = {
        "Baseline plan": base,
        "Existing (modelled)": existing,
        "Recorded codes": common.plan(Method.RECORDED, config),
    }
    view = st.segmented_control(
        "Show on map",
        list(views),
        default="Baseline plan",
        required=True,
        key="overview_view",
    )
    maps.plan_map(views[view], key=f"overview_map_{view}", height=600)
    if view == "Recorded codes":
        st.caption(
            "Depot codes as supplied. The three city depots are mixed shop by shop because the "
            "locations of their shops look generated. See Data and checks."
        )
with right:
    st.subheader("Depot load")
    charts.show(charts.utilisation_bars([existing, base], config.capacity_limit), "overview_load")
    st.caption("Average month. Bars show the share of each depot's capacity in use.")

st.subheader("Depots in the baseline plan")
common.show_depots(base, "overview_depots")
