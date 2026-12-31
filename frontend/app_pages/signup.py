"""First-time Sign Up: patients register themselves, staff are added by the admin first."""

from __future__ import annotations

import streamlit as st

from backend import auth, database
from frontend.components.code_step import WRONG_CODE, render_code_actions, render_code_box
from frontend.components.password_fields import render_new_password
from frontend.components.sidebar import render_sidebar

render_sidebar("signup")
st.page_link("frontend/app_pages/home.py", label="Back to Home", icon=":material/arrow_back:")
st.title("Sign Up", icon=":material/person_add:")
st.caption("For your first visit only. After that, use Sign In.")

form_col, info_col = st.columns([1.15, 1], gap="large")
with info_col, st.container(border=True):
    st.subheader("Before You Start")
    st.markdown(
        "- **Patients:** have your MR number ready and choose your physiotherapist. "
        "Your physiotherapist will see your name, videos and results.\n"
        "- **Staff:** the administrator must add you first. Use the same username and email.\n"
        "- You need to open your email to read the code."
    )
    if st.button("I Already Have an Account", icon=":material/login:"):
        st.switch_page("frontend/app_pages/login.py")

with form_col, st.container(border=True):
    request = auth.code_request("sign_up")
    if request is None:
        st.subheader("Your Details")
        is_patient = st.radio("I am a", ["Patient", "Staff member"], horizontal=True, key="signup_role") == "Patient"
        physios = database.get_active_physiotherapists() if is_patient else {}
        if is_patient and not physios:
            st.info("Patients can sign up once the first physiotherapist has joined. Please try again later.")
            st.stop()
        username = st.text_input("MR Number" if is_patient else "Username", key="signup_username")
        patient = None
        if is_patient:
            patient = {
                "full_name": st.text_input("Full Name", key="signup_name"),
                "physiotherapist_id": st.selectbox(
                    "Your Physiotherapist", list(physios), index=None, format_func=physios.get, key="signup_physio"
                ),
            }
        email = st.text_input("Email", key="signup_email", help="We send a 6-digit code to this address.")
        password, mismatch = render_new_password("signup")
        if st.button("Send Code", type="primary", icon=":material/mail:", width="stretch"):
            error = mismatch or auth.request_code("sign_up", username, email, password, patient)
            if error:
                st.error(error, icon=":material/error:")
            else:
                st.rerun()
    else:
        st.subheader("Verify Your Email")
        code = render_code_box(request)
        if st.button("Create Account", type="primary", icon=":material/verified_user:", width="stretch"):
            if auth.finish_sign_up(code):
                st.rerun()
            st.error(WRONG_CODE, icon=":material/error:")
        render_code_actions()
