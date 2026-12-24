import pandas as pd
import streamlit as st

from pds_resilience.labels import period_label
from pds_resilience.quality import REMOTE_GAP_M
from pds_resilience.ui import charts, common

base_method, config = common.current()
network = common.network()
base = common.baseline()

st.title("Shops and stock")
left, right = st.columns([2, 1])
labels = {
    shop: shop if shop == epos else f"{shop} (ePOS {epos})"
    for shop, epos in zip(network.shop_ids, network.epos_ids, strict=True)
}
shop_id = left.selectbox(
    "Shop",
    network.shop_ids,
    format_func=labels.get,
    key="shop",
    help="Type a shop code or an ePOS number.",
)
period = right.selectbox(
    "Month",
    network.periods,
    index=len(network.periods) - 1,
    format_func=period_label,
    key="stock_period",
)
index = network.shop_ids.index(shop_id)
allotted = float(network.demand(period)[index])
partner = int(base.pairing.partner[index])
depot = network.depots[base.assignment[index]]

slots = st.columns(4)
common.fact(slots[0], "Depot in the baseline plan", depot.name)
common.fact(slots[1], "Distance", f"{base.assigned_km[index]:.1f} km")
common.fact(
    slots[2],
    "Existing depot, modelled" if network.modelled[index] else "Existing depot",
    network.depots[network.existing[index]].name,
)
common.fact(slots[3], "Delivery partner", network.shop_ids[partner] if partner >= 0 else "None")

gap_m, water = network.road.gap_km[index] * 1000, network.road.water[index]
if water or gap_m > REMOTE_GAP_M:
    place = f"inside a water body ({water})" if water else "away from any mapped road"
    st.warning(
        f"The recorded location of this shop is {place}. Its road distance is measured from the "
        f"nearest road, {gap_m:,.0f} m away. Check the coordinates.",
        icon=":material/wrong_location:",
    )

if network.modelled[index]:
    st.caption(
        f"The source codes this shop to {network.depot_codes[network.recorded[index]]}. Its "
        "location looks generated, so its existing depot is modelled and its distances are "
        "provisional."
    )

stock_side, info_side = st.columns([1, 1], gap="large")
with stock_side:
    st.subheader(f"Stock ledger, {period_label(period)}")
    st.caption(
        "A simulation. Opening stock is set to the month's demand because the source data "
        "has no stock counts."
    )
    sales = common.store().sales(shop_id, period)
    sold = float(sales["quantity_kg"].sum())
    balance = allotted - sold
    figures = st.columns(3)
    figures[0].metric("Opening", f"{allotted:,.0f} kg")
    figures[1].metric("Sold", f"{sold:,.0f} kg")
    figures[2].metric("In stock", f"{balance:,.0f} kg")
    st.progress(min(1.0, max(0.0, balance / allotted)) if allotted else 0.0)
    with st.form("sale", clear_on_submit=True, border=False):
        quantity = st.number_input(
            "Quantity sold (kg)", min_value=0.0, step=10.0, key="sale_quantity"
        )
        submitted = st.form_submit_button("Record sale", type="primary")
    if submitted:
        try:
            common.store().record_sale(shop_id, period, quantity, allotted)
        except ValueError as error:
            st.error(str(error))
        else:
            st.rerun()
    if len(sales):
        common.table(
            sales,
            {
                "recorded_at": "Recorded",
                "quantity_kg": st.column_config.NumberColumn("Sold (kg)", format="localized"),
            },
            "sales_table",
            column_order=["recorded_at", "quantity_kg"],
        )
        if st.button("Undo last sale", icon=":material/undo:"):
            common.store().undo_last_sale(shop_id, period)
            st.rerun()
with info_side:
    st.subheader("Depot options")
    options = pd.DataFrame(
        {
            "depot": [d.name for d in network.depots],
            "distance": network.distances[index],
            "load": base.utilisation * 100,
            "cost": network.distances[index] * (1 + config.utilisation_weight * base.utilisation),
        }
    ).sort_values("cost")
    common.table(
        options,
        {
            "depot": "Depot",
            "distance": st.column_config.NumberColumn("Distance (km)", format="%.1f"),
            "load": st.column_config.NumberColumn("Capacity used", format="%.0f%%"),
            "cost": st.column_config.NumberColumn(
                "Penalised cost",
                format="%.1f",
                help="Distance x (1 + weight x utilisation), at the baseline loads.",
            ),
        },
        "depot_options",
    )
    st.subheader("Demand by month")
    charts.show(
        charts.monthly_bars(
            network.periods,
            [network.demand(p)[index] for p in network.periods],
            "Demand (kg)",
            " kg",
        ),
        "shop_demand",
    )
    filed_under = network.demand_filed_under[index]
    if filed_under is None:
        st.caption(
            "Estimated: the source has a mean for this shop but no monthly records. The mean is "
            "spread over the months like the rest of its office."
        )
    elif filed_under != shop_id:
        st.caption(f"In the source workbook these records stand beside shop {filed_under}.")
