import streamlit as st

from pds_resilience.database import read_table
from pds_resilience.ui import common
from pds_resilience.validation import correction_table, reproduction_table

network = common.network()

st.title("Data and checks")
st.markdown(
    "What was found in the source files, how it was handled, and proof that the earlier "
    "results can be reproduced."
)

findings_tab, results_tab, source_tab = st.tabs(
    ["Data findings", "Earlier results", "Source files"]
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


@st.cache_data(show_spinner="Repeating the earlier calculations...")
def tables():
    return reproduction_table(common.network()), correction_table(common.network())


with results_tab:
    reproduced, corrected = tables()
    st.subheader("Reproduced exactly")
    st.markdown("The original Phase 4 rules were run again on the supplied data, faults included.")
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
                help="Measured with the demand recalculated from the monthly records.",
            ),
        },
        "corrected",
    )
    st.markdown(
        "The original script added each paired run twice, once per shop. It also used a mean "
        "demand that does not match the monthly records. Measured with the recalculated mean, its "
        "plan overloads two depots."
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
        "changing any of them."
    )
