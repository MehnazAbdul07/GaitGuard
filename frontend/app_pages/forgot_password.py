"""Choose a new password with an emailed code."""

from __future__ import annotations

import streamlit as st

from backend import auth, database
from frontend.components.code_step import WRONG_CODE, render_code_actions, render_code_box
from frontend.components.password_fields import render_new_password
from frontend.components.sidebar import render_sidebar
from backend.passwords import password_problem

render_sidebar("forgot")
st.page_link("frontend/app_pages/home.py", label="Back to Home", icon=":material/arrow_back:")
st.title("Forgot Password", icon=":material/lock_reset:")
st.caption("We email you a code, then you choose a new password.")

form_col, _ = st.columns([1.15, 1], gap="large")
with form_col, st.container(border=True):
    request = auth.code_request("reset_password")
    if request is None:
        with st.form("forgot_form", border=False):
            username = st.text_input("MR Number or Username", key="forgot_username")
            email = st.text_input("Email", key="forgot_email")
            submitted = st.form_submit_button("Send Code", type="primary", icon=":material/mail:", width="stretch")
        if submitted:
            error = auth.request_code("reset_password", username, email)
            if error:
                st.error(error, icon=":material/error:")
            else:
                st.rerun()
        st.caption(
            "Lost access to your email? Visit the clinic. The main administrator uses a script on the server."
        )
    else:
        code = render_code_box(request)
        password, mismatch = render_new_password("code_reset")
        if st.button("Save New Password", type="primary", icon=":material/save:", width="stretch"):
            error = mismatch or password_problem(password, request["username"], request["email"])
            if error:
                st.error(error, icon=":material/error:")
            elif database.finish_password_reset(request["attempt_id"], code, password):
                auth.cancel_code_request()
                st.session_state["password_reset_done"] = True
                st.switch_page("frontend/app_pages/login.py")
            else:
                st.error(WRONG_CODE, icon=":material/error:")
        render_code_actions()
