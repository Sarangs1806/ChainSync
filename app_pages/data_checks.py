import numpy as np
import pandas as pd
import streamlit as st

from pds_resilience.database import load_supplied_data, read_table
from pds_resilience.labels import location_note
from pds_resilience.network import Metric
from pds_resilience.quality import REMOTE_GAP_M
from pds_resilience.ui import common, maps
from pds_resilience.validation import correction_table, reproduction_table

network = common.network()

st.title("Data and checks")
st.markdown(
    "What was found in the source files, how it was handled, and proof that the earlier "
    "results can be reproduced."
)

findings_tab, places_tab, results_tab, source_tab = st.tabs(
    ["Data findings", "Shop locations", "Earlier results", "Source files"]
)

with findings_tab:
    marks = {
        "high": (":material/error:", "red", "High"),
        "medium": (":material/warning:", "orange", "Medium"),
        "low": (":material/info:", "blue", "Low"),
        "pass": (":material/check_circle:", "green", "Passed"),
    }
    for finding in read_table("data_finding").itertuples():
        icon, colour, label = marks[finding.severity]
        with st.container(border=True):
            st.badge(label, icon=icon, color=colour)
            st.markdown(f"**{finding.title}**")
            st.markdown(finding.evidence)
            st.markdown(f"*Handling:* {finding.resolution}")


with places_tab:
    road = network.road
    chosen = [
        i
        for i in np.flatnonzero(~network.assumed_location).tolist()
        if road.water[i] or road.gap_km[i] * 1000 > REMOTE_GAP_M
    ]
    chosen.sort(key=lambda i: (not road.water[i], -road.gap_km[i]))
    in_water = sum(bool(road.water[i]) for i in chosen)
    assumed = np.flatnonzero(network.assumed_location).tolist()
    if assumed:
        st.subheader("Assumed locations")
        st.markdown(
            f"{location_note(network)} Each shop is placed inside the area of its own office. To "
            "replace them, fill in this list with surveyed coordinates."
        )
        st.download_button(
            f"Download the {len(assumed)} shops to survey (CSV)",
            pd.DataFrame(
                {
                    "shop_id": [network.shop_ids[i] for i in assumed],
                    "office": [network.depots[network.existing[i]].name for i in assumed],
                    "assumed_latitude": network.shop_coordinates[assumed, 0],
                    "assumed_longitude": network.shop_coordinates[assumed, 1],
                    "surveyed_latitude": "",
                    "surveyed_longitude": "",
                }
            )
            .round(6)
            .to_csv(index=False)
            .encode(),
            "city_shops_to_survey.csv",
            "text/csv",
            icon=":material/download:",
            on_click="ignore",
        )
    st.subheader("Doubtful locations")
    st.markdown(
        f"**{len(chosen)} other shops need their coordinates checked.** {in_water} recorded inside "
        f"a river, lake or backwater, and {len(chosen) - in_water} on land but more than "
        f"{REMOTE_GAP_M} m from a mapped road. Each one is measured from the nearest road that "
        "connects to the network, plus the straight gap to it."
    )
    maps.access_map(network, chosen, "access_map")
    st.caption("Blue shops are in water, orange shops are far from a road. Lines lead to the road.")
    places = pd.DataFrame(
        {
            "shop_id": [network.shop_ids[i] for i in chosen],
            "epos_id": [network.epos_ids[i] for i in chosen],
            "problem": ["In water" if road.water[i] else "Far from a road" for i in chosen],
            "water": [road.water[i] for i in chosen],
            "gap_m": [road.gap_km[i] * 1000 for i in chosen],
            "latitude": network.shop_coordinates[chosen, 0],
            "longitude": network.shop_coordinates[chosen, 1],
        }
    )
    places["map"] = [
        f"https://www.google.com/maps/search/?api=1&query={r.latitude:.6f},{r.longitude:.6f}"
        for r in places.itertuples()
    ]
    common.table(
        places,
        {
            "shop_id": "Shop",
            "epos_id": "ePOS number",
            "problem": "Problem",
            "water": "Water body",
            "gap_m": st.column_config.NumberColumn("Gap to road (m)", format="localized"),
            "latitude": st.column_config.NumberColumn("Latitude", format="%.5f"),
            "longitude": st.column_config.NumberColumn("Longitude", format="%.5f"),
            "map": st.column_config.LinkColumn("Map", display_text="Open"),
        },
        "places",
    )
    st.download_button(
        "Download this list (CSV)",
        places.round({"gap_m": 0}).to_csv(index=False).encode(),
        "shops_to_check.csv",
        "text/csv",
        icon=":material/download:",
        on_click="ignore",
    )


@st.cache_data(show_spinner="Repeating the earlier calculations...")
def tables(release: str):
    # The thesis measured straight lines, so its results can only be compared on that basis.
    supplied = load_supplied_data()
    return reproduction_table(supplied), correction_table(common.network(Metric.STRAIGHT), supplied)


with results_tab:
    reproduced, corrected = tables(common.version())
    st.subheader("Reproduced exactly")
    st.markdown(
        "The original Phase 4 rules were run again on the supplied data, faults included. This tab "
        "always uses straight-line distance, as the thesis did."
    )
    common.table(
        reproduced,
        {
            "result": "Result",
            "phase4_file": st.column_config.NumberColumn("Phase 4 file", format="%.2f"),
            "reproduced": st.column_config.NumberColumn("Run again", format="%.2f"),
            "matches": st.column_config.CheckboxColumn("Match"),
        },
        "reproduced",
    )
    st.subheader("What each correction changes")
    corrected["peak_utilisation"] *= 100
    common.table(
        corrected,
        {
            "step": st.column_config.TextColumn("Six-depot plan", width="medium"),
            "delivery_km": st.column_config.NumberColumn("Delivery (km)", format="localized"),
            "direct_km": st.column_config.NumberColumn("Direct (km)", format="localized"),
            "peak_utilisation": st.column_config.NumberColumn(
                "Busiest depot",
                format="%.0f%%",
                help="Measured with the ePOS demand.",
            ),
            "unserved": st.column_config.NumberColumn(
                "Shops left out",
                help="The original script drops a shop when no depot has room for it.",
            ),
        },
        "corrected",
    )
    st.markdown(
        "The original script added each paired run twice, once per shop. Its demand figures do not "
        "match the quantities on the ePOS portal, which this app uses instead."
    )

with source_tab:
    common.table(
        read_table("source_file"),
        {
            "file_name": "File",
            "role": "Contents",
            "row_count": "Rows",
            "sha256": st.column_config.TextColumn("SHA-256", width="medium"),
        },
        "sources",
        column_order=["file_name", "role", "row_count", "sha256"],
    )
    st.markdown(
        "The files are in `data/raw`. Run `python scripts/build_database.py` after "
        "changing any of them. After changing a location, first run "
        "`python scripts/build_road_distances.py`."
    )
    st.markdown(
        f"Road distances come from Overture Maps {network.road.release}, whose road lines are "
        "mostly © OpenStreetMap contributors."
    )
