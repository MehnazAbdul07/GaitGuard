"""The 'enter your code' step shared by Sign Up and Forgot Password."""

from __future__ import annotations

import streamlit as st

from backend import auth
from config import CODE_VALID_MINUTES, MAX_CODES_PER_HOUR

WRONG_CODE = "This code is not correct or has expired. Check it, or request a new one."


def render_code_box(request: dict) -> str:
    """Explain where the code went and return what the person typed."""
    st.info(
        f"If these details can be used, a 6-digit code was sent to **{request['email']}**. "
        f"It works for {CODE_VALID_MINUTES} minutes. Check your spam folder too.",
        icon=":material/mail:",
    )
    return st.text_input("6-Digit Code", max_chars=6, key="code_input")


def render_code_actions() -> None:
    """Buttons for another code and for starting again."""
    c1, c2 = st.columns(2)
    if c1.button("Send New Code", key="code_resend", icon=":material/forward_to_inbox:", width="stretch"):
        error = auth.send_another_code()
        if error:
            st.warning(error)
        else:
            st.toast("If these details can be used, a new code is on its way.")
    if c2.button("Change Details", key="code_cancel", icon=":material/arrow_back:", width="stretch"):
        auth.cancel_code_request()
        st.rerun()
    st.caption(
        f"No email? At most {MAX_CODES_PER_HOUR} codes are sent per hour. "
        "You may already have an account: try Sign In or Forgot Password, or ask the clinic."
    )
