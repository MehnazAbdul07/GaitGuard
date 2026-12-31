"""Sign In: one page for patients and staff."""

from __future__ import annotations

import streamlit as st

from backend.auth import login_with_credentials
from frontend.components.sidebar import render_sidebar
from config import IDLE_LOGOUT_MINUTES, LOGO_PATH, STAY_SIGNED_IN_DAYS
from backend.database import get_main_admin

render_sidebar("login")
st.page_link("frontend/app_pages/home.py", label="Back to Home", icon=":material/arrow_back:")
st.title("Sign In", icon=":material/login:")
st.caption("One page for patients, physiotherapists and administrators.")

if st.session_state.pop("idle_notice", None):
    st.info("You were signed out. Please sign in again.", icon=":material/timer_off:")
if st.session_state.pop("password_reset_done", None):
    st.success("Your new password is saved. You can sign in now.", icon=":material/check_circle:")

form_col, info_col = st.columns([1.15, 1], gap="large")
with form_col, st.container(border=True):
    if LOGO_PATH.exists():
        st.image(str(LOGO_PATH), width=56, alt="GaitGuard emblem")
    with st.form("gaitguard_login_form", border=False):
        identifier = st.text_input("MR Number or Username", key="login_identifier_input")
        password = st.text_input("Password", type="password", key="login_password_input")
        stay = st.checkbox(
            f"Stay signed in for {STAY_SIGNED_IN_DAYS} days (patients only)",
            key="login_stay_input",
            help="Tick this only on your own device. "
            f"Everyone else is signed out after {IDLE_LOGOUT_MINUTES} inactive minutes.",
        )
        submitted = st.form_submit_button(
            "Sign In", type="primary", icon=":material/lock_open:", width="stretch"
        )
    if submitted:
        ok, error = login_with_credentials(identifier, password, stay)
        if ok:
            st.rerun()
        st.error(error, icon=":material/error:")
    if st.button("Forgot Password?", key="login_forgot", type="tertiary"):
        st.switch_page("frontend/app_pages/forgot_password.py")

with info_col, st.container(border=True):
    st.subheader("First Time Here?")
    st.write("Sign up once to verify your email and choose a password.")
    if st.button("Sign Up", key="login_signup", icon=":material/person_add:"):
        st.switch_page("frontend/app_pages/signup.py")
    st.markdown("- **Patients** sign in with their MR number.\n- **Staff** sign in with their username.")
    if get_main_admin() is None:
        st.warning(
            "No administrator exists yet. Create the first one in a terminal with "
            "`python scripts/create_admin.py`.",
            icon=":material/admin_panel_settings:",
        )
