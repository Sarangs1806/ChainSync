import streamlit as st

from pds_resilience.labels import period_label
from pds_resilience.ui import charts, common

base_method, config = common.current()
network = common.network()

st.title("Monthly demand")
st.markdown(
    "Start each month from the same baseline plan and move shops only where a depot would overflow."
)
closed = st.multiselect(
    "Closed depots",
    network.depot_codes,
    key="monthly_closed",
    placeholder="All depots open",
    max_selections=network.n_depots - 1,
    format_func=lambda code: network.depots[network.depot_codes.index(code)].name,
)
closed_key = tuple(code for code in network.depot_codes if code in closed)
common.baseline()
table, results = common.months(base_method, config, closed_key)

peak = table.loc[table["demand_t"].idxmax()]
low = table.loc[table["stability"].idxmin()]
columns = st.columns(4)
columns[0].metric(
    "Average stability",
    f"{table['stability'].mean():.1%}",
    border=True,
    help="Share of shops that keep their depot, averaged over the months.",
)
columns[1].metric(
    "Least stable month",
    period_label(low["period"])[:3] + " " + low["period"][:4],
    f"{int(low['moved_shops'])} shops move",
    delta_color="off",
    delta_arrow="off",
    border=True,
)
columns[2].metric(
    "Highest demand",
    period_label(peak["period"])[:3] + " " + peak["period"][:4],
    f"{peak['demand_t']:,.0f} t",
    delta_color="off",
    delta_arrow="off",
    border=True,
)
columns[3].metric(
    "Months within capacity", f"{int(table['feasible'].sum())} of {len(table)}", border=True
)

st.subheader("Load on the busiest depot")
charts.show(charts.monthly_load_chart(table), "monthly_load")
left, right = st.columns(2, gap="large")
with left:
    st.subheader("Shops that move")
    charts.show(
        charts.monthly_bars(table["period"], table["moved_shops"], "Shops"), "monthly_moves"
    )
with right:
    st.subheader("Delivery distance")
    charts.show(
        charts.monthly_bars(table["period"], table["delivery_km"], "Distance (km)", " km"),
        "monthly_distance",
    )

st.subheader("Depot load after re-clustering")
charts.show(charts.utilisation_heatmap({p: r.plan for p, r in results.items()}), "monthly_heat")

st.subheader("All measures")
shown = table.assign(
    month=table["period"].map(period_label),
    stability=table["stability"] * 100,
    mean_utilisation=table["mean_utilisation"] * 100,
)
common.table(
    shown,
    {
        "month": "Month",
        "demand_t": st.column_config.NumberColumn("Demand (t)", format="localized"),
        "stability": st.column_config.NumberColumn("Stability", format="%.1f%%"),
        "moved_shops": "Shops moved",
        "mean_utilisation": st.column_config.NumberColumn("Average depot load", format="%.0f%%"),
        "pairs": "Pairs",
        "pairs_created": "Pairs created",
        "pairs_broken": "Pairs broken",
        "direct_km": st.column_config.NumberColumn("Direct (km)", format="localized"),
        "delivery_km": st.column_config.NumberColumn("Delivery (km)", format="localized"),
        "delivery_change_km": st.column_config.NumberColumn("Change (km)", format="%+.0f"),
    },
    "monthly_table",
    column_order=[
        "month",
        "demand_t",
        "stability",
        "moved_shops",
        "mean_utilisation",
        "pairs",
        "pairs_created",
        "pairs_broken",
        "direct_km",
        "delivery_km",
        "delivery_change_km",
    ],
)
st.caption("Change is the delivery distance against the baseline plan in an average month.")
st.download_button(
    "Download table (CSV)",
    table.to_csv(index=False).encode(),
    "pds_monthly_analysis.csv",
    "text/csv",
    icon=":material/download:",
    on_click="ignore",
)
