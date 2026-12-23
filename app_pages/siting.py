from dataclasses import replace

import streamlit as st

from pds_resilience.exact import InfeasiblePlanError
from pds_resilience.labels import period_label
from pds_resilience.network import MEAN_PERIOD, Metric
from pds_resilience.planning import Method
from pds_resilience.siting import site_table
from pds_resilience.ui import charts, common, maps

_, config = common.current()
network = common.network()

st.title("Depot sites")
st.markdown(
    "If depots could be placed anywhere, where should they go? The shops are grouped so that no "
    "site exceeds its capacity, and a depot is put at the centre of each group. "
    + (
        "By road, the centre is the point on a road with the shortest total drive to its shops."
        if network.metric is Metric.ROAD
        else "By straight line, the centre is the k-means centroid, as in the thesis."
    )
)

left, middle, right = st.columns(3)
period = left.selectbox(
    "Demand", [MEAN_PERIOD, *network.periods], format_func=period_label, key="siting_period"
)
size = middle.number_input(
    "Capacity of each site (t)",
    500,
    5_000,
    1_576,
    step=50,
    key="site_capacity",
    help="1,576 t is the size of the Thamarassery sub-depot.",
)
weighted = right.toggle(
    "Pull sites towards high demand",
    key="siting_weighted",
    help="Off: each shop counts once, as in the thesis. On: shops count in "
    "proportion to their demand.",
)
config = replace(config, new_site_capacity_kg=float(size) * 1000)
analysis = common.cluster_counts(config, period)

chart_side, choice_side = st.columns([3, 2], gap="large")
with choice_side:
    st.subheader("How many depots?")
    k = st.slider("Number of depots", 1, 10, min(analysis.recommended, 10), key="site_count")
    st.markdown(
        f"The elbow of the curve is at **{analysis.elbow}**, and total demand needs at least "
        f"**{analysis.minimum_for_capacity}** sites of this size. The recommendation is the larger "
        f"of the two, **{analysis.recommended}**. The thesis uses 7."
    )
with chart_side:
    charts.show(charts.elbow_chart(analysis.table, analysis.recommended, k), "elbow")

try:
    plan = common.sites(config, period, k, weighted)
except InfeasiblePlanError as error:
    st.error(f"{k} sites cannot hold the demand. {error}")
    st.stop()
table = site_table(plan, network)
reference = common.plan_or_none(Method.EXACT, config, period)

columns = st.columns(4)
columns[0].metric(
    "Direct distance",
    f"{plan.direct_km:,.0f} km",
    f"{plan.direct_km / reference.direct_km - 1:+.0%} against today's sites" if reference else None,
    delta_color="inverse",
    border=True,
)
columns[1].metric("Delivery distance", f"{plan.delivery_km:,.0f} km", border=True)
columns[2].metric(
    "Average distance per shop", f"{plan.direct_km / network.n_shops:.1f} km", border=True
)
columns[3].metric("Fullest site", f"{table['utilisation'].max():.0%}", border=True)
st.caption("The comparison is with the shortest plan for the six depots in use today.")

maps.site_map(plan, network, table, key=f"site_map_{k}_{period}_{size}_{weighted}")
st.caption("Black diamonds are the depots in use today.")

table["used"] = table["utilisation"] * 100
table["map"] = [
    f"https://www.google.com/maps/search/?api=1&query={r.latitude:.6f},{r.longitude:.6f}"
    for r in table.itertuples()
]
common.table(
    table,
    {
        "site": "Site",
        "latitude": st.column_config.NumberColumn("Latitude", format="%.5f"),
        "longitude": st.column_config.NumberColumn("Longitude", format="%.5f"),
        "shops": "Shops",
        "used": st.column_config.NumberColumn("Capacity used", format="%.0f%%"),
        "mean_km": st.column_config.NumberColumn("Average per shop (km)", format="%.1f"),
        "nearest_depot": "Nearest depot today",
        "km_to_nearest_depot": st.column_config.NumberColumn(
            "Straight line to it (km)", format="%.1f"
        ),
        "map": st.column_config.LinkColumn("Map", display_text="Open"),
    },
    "site_table",
    column_order=[
        "site",
        "latitude",
        "longitude",
        "shops",
        "used",
        "mean_km",
        "nearest_depot",
        "km_to_nearest_depot",
        "map",
    ],
)
st.markdown(
    "A centre is a starting point, not a plot of land. Check land, lorry access and flood risk "
    "near each point."
)
st.download_button(
    "Download sites (CSV)",
    table.drop(columns=["used"]).to_csv(index=False).encode(),
    f"pds_sites_{k}.csv",
    "text/csv",
    icon=":material/download:",
    on_click="ignore",
)
