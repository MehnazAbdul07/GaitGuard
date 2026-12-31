"""Start file: streamlit run app.py

Serves the pages in main.py plus two small routes that set and clear the sign-in cookie.
"""

import sys
from pathlib import Path

import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.web_session import routes

app = st.App(str(PROJECT_ROOT / "main.py"), routes=routes)
