"""Entry point. Run with: streamlit run app.py"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

# Streamlit Community Cloud updates the files of a running app, but modules that are already loaded
# can stay in memory. Forget them when the files have changed, so that pages and package agree.
loaded = sys.modules.get("pds_resilience")
if loaded is not None and (
    not hasattr(loaded, "SOURCE_STAMP") or loaded.source_stamp() != loaded.SOURCE_STAMP
):
    for name in [name for name in sys.modules if name.split(".")[0] == "pds_resilience"]:
        sys.modules.pop(name, None)

import streamlit as st  # noqa: E402

from pds_resilience.ui import common  # noqa: E402

st.set_page_config(page_title="PDS Resilience Platform", page_icon=":material/hub:", layout="wide")

page = st.navigation(
    {
        "Plan": [
            st.Page("app_pages/overview.py", title="Overview", icon=":material/map:", default=True),
            st.Page(
                "app_pages/assignment.py", title="Depot assignment", icon=":material/account_tree:"
            ),
            st.Page("app_pages/siting.py", title="Depot sites", icon=":material/add_location_alt:"),
        ],
        "Test": [
            st.Page("app_pages/closures.py", title="Depot closures", icon=":material/warning:"),
            st.Page(
                "app_pages/monthly.py", title="Monthly demand", icon=":material/calendar_month:"
            ),
        ],
        "Operate": [
            st.Page("app_pages/shops.py", title="Shops and stock", icon=":material/storefront:"),
        ],
        "Evidence": [
            st.Page(
                "app_pages/data_checks.py", title="Data and checks", icon=":material/fact_check:"
            ),
            st.Page("app_pages/method.py", title="Method", icon=":material/menu_book:"),
        ],
    }
)
st.session_state["_settings"] = common.settings()
page.run()
