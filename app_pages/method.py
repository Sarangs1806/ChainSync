import streamlit as st

from pds_resilience.config import PROJECT_ROOT

st.markdown((PROJECT_ROOT / "docs" / "METHODOLOGY.md").read_text(encoding="utf-8"))
