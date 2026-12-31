"""GaitGuard pages and role-based navigation. Started by app.py."""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

# Lets the files in frontend/app_pages/ import backend, frontend and config.
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

st.set_page_config(
    page_icon=":material/directions_walk:",
    layout="wide",
    initial_sidebar_state="auto",
)

from backend.auth import cancel_abandoned_request, get_current_user, init_session_state, watch_idle_time
from config import LOGO_PATH, STYLES_PATH, ensure_directories
from backend.database import DatabaseError, init_database
from backend.web_session import sync_cookie

ensure_directories()
try:
    init_database()
except DatabaseError as exc:
    st.error(str(exc), icon=":material/database_off:")
    st.stop()
init_session_state()

if LOGO_PATH.exists():
    st.logo(str(LOGO_PATH))

if STYLES_PATH.exists():
    st.html(f"<style>{STYLES_PATH.read_text(encoding='utf-8')}</style>")

home_page = st.Page(
    "frontend/app_pages/home.py",
    title="Home",
    icon=":material/home:",
    url_path="home",
    default=True,
    help="GaitGuard landing page with platform overview, clinical features, workflow, and sign-in.",
)
# Sign In and Sign Up are opened with the homepage buttons, so they are not in the menu.
login_page = st.Page(
    "frontend/app_pages/login.py", title="Sign In", icon=":material/login:", url_path="login", visibility="hidden"
)
signup_page = st.Page(
    "frontend/app_pages/signup.py", title="Sign Up", icon=":material/person_add:", url_path="signup", visibility="hidden"
)
forgot_page = st.Page(
    "frontend/app_pages/forgot_password.py", title="Forgot Password", icon=":material/lock_reset:", url_path="forgot-password"
)
account_page = st.Page(
    "frontend/app_pages/account.py", title="My Account", icon=":material/account_circle:", url_path="account"
)
patient_page = st.Page(
    "frontend/app_pages/patient_dashboard.py",
    title="Patient Portal",
    icon=":material/personal_injury:",
    url_path="patient-dashboard",
    help="Patient dashboard for uploading walking videos, viewing results, comparing sessions, and downloading PDF reports.",
)
physio_page = st.Page(
    "frontend/app_pages/physiotherapist_dashboard.py",
    title="Physiotherapist Portal",
    icon=":material/medical_services:",
    url_path="physiotherapist-dashboard",
    help="Clinician dashboard for managing assigned patients, reviewing walking videos, adding observations, and exporting PDF reports.",
)
admin_page = st.Page(
    "frontend/app_pages/admin_dashboard.py",
    title="Admin Console",
    icon=":material/admin_panel_settings:",
    url_path="admin-dashboard",
    help="Administrator console for accounts, assignments, uploads and the activity log.",
)

user = get_current_user()
if user is None:
    pages = [home_page, login_page, signup_page, forgot_page]
    page_map = {"home": home_page, "login": login_page}
else:
    role = user["role"]
    active_dashboard = {"patient": patient_page, "physiotherapist": physio_page, "admin": admin_page}[role]
    pages = [home_page, active_dashboard, account_page]
    page_map = {"home": home_page, role: active_dashboard}

current_page = st.navigation(pages, position="sidebar")

pending = st.session_state.pop("pending_redirect", None)
if pending and pending in page_map and current_page != page_map[pending]:
    st.switch_page(page_map[pending])

sync_cookie()
if user is not None:
    watch_idle_time()

try:
    cancel_abandoned_request(current_page.url_path)
    current_page.run()
except DatabaseError as exc:
    st.error(str(exc), icon=":material/error:")
