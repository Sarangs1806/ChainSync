"""Entry point. Run with: streamlit run streamlit_app.py"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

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
