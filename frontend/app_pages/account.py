"""My Account: own details, password and email."""

from __future__ import annotations

import streamlit as st

from backend import database, mailer
from backend.auth import require_login
from frontend.components.code_step import WRONG_CODE
from frontend.components.password_fields import render_new_password
from frontend.components.sidebar import render_sidebar
from config import CODE_VALID_MINUTES, ROLE_LABELS

user = require_login()
render_sidebar("account")
st.title("My Account", icon=":material/account_circle:")

saved = st.session_state.pop("account_message", None)
if saved:
    st.success(saved, icon=":material/check_circle:")

details = {"Name": user["label"]}
details["MR Number" if user["role"] == "patient" else "Username"] = user["username"]
details["Role"] = ROLE_LABELS[user["role"]]
details["Email"] = user["email"] or "n/a"
if user["role"] == "patient":
    details["Physiotherapist"] = user["assigned_physio_name"] or "Unassigned"
with st.container(border=True):
    st.subheader("My Details", icon=":material/badge:")
    st.table(details, border="horizontal", width="content")
    st.caption("If your name is wrong, please tell the clinic.")

round_no = st.session_state.get("account_round", 0)  # a new number empties the password boxes
password_col, email_col = st.columns(2, gap="medium")
with password_col, st.container(border=True, height="stretch"):
    st.subheader("Change Password", icon=":material/lock_reset:")
    current = st.text_input("Current Password", type="password", key=f"account_current_{round_no}")
    new, mismatch = render_new_password(f"account_new_{round_no}")
    if st.button("Save Password", type="primary", icon=":material/save:"):
        try:
            if mismatch:
                raise database.DatabaseError(mismatch)
            database.change_own_password(user["id"], current, new, st.session_state["login_session_id"])
        except database.DatabaseError as exc:
            st.error(str(exc))
        else:
            st.session_state["account_round"] = round_no + 1
            st.session_state["account_message"] = "Password changed. Your other devices were signed out."
            st.rerun()

with email_col, st.container(border=True, height="stretch"):
    st.subheader("Change Email", icon=":material/mail:")
    pending = st.session_state.get("account_email_attempt")
    if pending is None:
        with st.form("account_email_form", border=False):
            new_email = st.text_input("New Email")
            confirm = st.text_input("Current Password", type="password", key="account_email_password")
            submitted = st.form_submit_button("Send Code", type="primary", icon=":material/mail:")
        if submitted:
            try:
                mailer.check_ready()
                attempt_id, (address, code) = database.start_email_change(user["id"], confirm, new_email)
                mailer.send_code(address, code)
            except (database.DatabaseError, mailer.MailError) as exc:
                st.error(str(exc))
            else:
                st.session_state["account_email_attempt"] = {"id": attempt_id, "email": address}
                st.rerun()
    else:
        st.info(f"A code was sent to **{pending['email']}**. It works for {CODE_VALID_MINUTES} minutes.")
        with st.form("account_code_form", border=False):
            code = st.text_input("6-Digit Code", max_chars=6)
            submitted = st.form_submit_button("Save New Email", type="primary", icon=":material/save:")
        if submitted:
            old = database.finish_email_change(user["id"], pending["id"], code)
            if old is None:
                st.error(WRONG_CODE)
            else:
                if old:
                    mailer.notify_email_changed(old)
                del st.session_state["account_email_attempt"]
                st.session_state["account_message"] = "Your new email is verified and saved."
                st.rerun()
        if st.button("Cancel", key="account_email_cancel"):
            del st.session_state["account_email_attempt"]
            st.rerun()
