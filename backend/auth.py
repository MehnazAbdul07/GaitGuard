"""Sign-in, sign-up, sign-out and role checks. The SQL is in database.py."""

from __future__ import annotations

import threading
import time
from typing import Any

import streamlit as st

import config
from backend import database, mailer
from config import ROLE_LABELS, ROLE_PAGE_PATHS
from backend.passwords import password_problem
from backend.web_session import cookie_key


# Which page (url_path) each emailed code belongs to.
CODE_PAGES = {"sign_up": "signup", "reset_password": "forgot-password"}


def init_session_state() -> None:
    """Set the default session values once per browser session."""
    for key, value in {
        "login_session_id": None,
        "user": None,
        "dashboard_section": "Overview",
        "pending_redirect": None,
    }.items():
        st.session_state.setdefault(key, value)


def is_authenticated() -> bool:
    """Return True if someone is signed in."""
    return bool(st.session_state.get("login_session_id") and st.session_state.get("user"))


def get_current_user() -> dict[str, Any] | None:
    """Return the signed-in user, freshly read from the database, or None."""
    session_id = st.session_state.get("login_session_id")
    from_cookie = False
    if session_id is None:
        key = cookie_key()  # a refreshed page starts empty and is recognised by its cookie
        session_id = database.find_login_session(key) if key else None
        from_cookie = session_id is not None
    if session_id is None:
        return None
    user = database.get_session_user(session_id)
    if user is None:
        _clear_session("login")
        st.session_state["cookie_clear"] = True
        st.session_state["idle_notice"] = not from_cookie
        return None
    st.session_state["login_session_id"] = session_id
    st.session_state["user"] = user
    return user


def login_with_credentials(username: str, password: str, stay_signed_in: bool = False) -> tuple[bool, str]:
    """Check the password and open the matching dashboard on the next run."""
    user, error = database.authenticate_user(username, password)
    if user is None:
        return False, error
    _start_session(user, stay_signed_in)
    return True, ""


def _start_session(user: dict[str, Any], stay_signed_in: bool = False) -> None:
    session_id, ticket = database.create_login_session(user["id"], stay_signed_in)
    _clear_session(user["role"])
    st.session_state["login_session_id"] = session_id
    st.session_state["user"] = user
    st.session_state["cookie_ticket"] = ticket


def logout_user(redirect_to: str = "home") -> None:
    """Sign out and forget everything about this session."""
    session_id = st.session_state.get("login_session_id")
    _clear_session(redirect_to)
    st.session_state["cookie_clear"] = True
    if session_id is not None:
        database.end_login_session(session_id)


def _clear_session(redirect_to: str) -> None:
    for key in list(st.session_state.keys()):
        if key.startswith(("patient_", "physio_", "admin_", "upload_", "account_", "code_", "cookie_")):
            del st.session_state[key]
    st.session_state["login_session_id"] = None
    st.session_state["user"] = None
    st.session_state["dashboard_section"] = "Overview"
    st.session_state["pending_redirect"] = redirect_to


@st.fragment(run_every=30)
def watch_idle_time() -> None:
    """Every 30 seconds, check that the session is still valid, without extending it."""
    session_id = st.session_state.get("login_session_id")
    if session_id is not None and database.get_session_user(session_id, active=False) is None:
        st.rerun(scope="app")


# ------------------------------------------------ Sign Up and Forgot Password


def _send_in_background(email: str, code: str) -> None:
    """Send without waiting, so the page takes equally long whether or not the details match."""

    def send() -> None:
        try:
            mailer.send_code(email, code)
        except mailer.MailError:
            database.log_audit(None, "An email code could not be sent")

    threading.Thread(target=send, daemon=True).start()


def request_code(
    purpose: str, username: str, email: str, password: str = "", patient: dict[str, Any] | None = None
) -> str:
    """Start Sign Up or Forgot Password. Return an error message, or an empty text.

    A patient signing up also gives {"full_name", "physiotherapist_id"}. The result never reveals
    whether someone already has an account or has been added by the admin.
    """
    if not username.strip() or not database.EMAIL_RE.fullmatch(email.strip().lower()):
        return "Please enter your MR number or username and a valid email address."
    if purpose == "sign_up" and (problem := password_problem(password, username, email)):
        return problem
    if (wait := seconds_until_resend()) > 0:
        return f"Please wait {wait} seconds before requesting another code."
    try:
        mailer.check_ready()
        if patient is not None:
            attempt_id, issued = database.start_patient_sign_up(
                mr_number=username, email=email, password=password, **patient
            )
        elif purpose == "sign_up":
            attempt_id, issued = database.start_sign_up(username, email, password)
        else:
            attempt_id, issued = database.start_password_reset(username, email)
    except (database.DatabaseError, mailer.MailError) as exc:
        return str(exc)
    if issued:
        _send_in_background(*issued)
    st.session_state["code_request"] = {
        "purpose": purpose, "attempt_id": attempt_id, "username": username, "email": email.strip().lower()
    }
    st.session_state["last_code_time"] = time.time()
    return ""


def seconds_until_resend() -> int:
    """Return how long this browser must wait before it may request another code."""
    return max(0, int(config.CODE_RESEND_SECONDS - (time.time() - st.session_state.get("last_code_time", 0))))


def code_request(purpose: str) -> dict[str, Any] | None:
    """Return the running request of this browser, if it has one."""
    request = st.session_state.get("code_request")
    return request if request and request["purpose"] == purpose else None


def send_another_code() -> str:
    """Send a new code for the running request. Return an error message, or an empty text."""
    if (wait := seconds_until_resend()) > 0:
        return f"Please wait {wait} seconds before requesting another code."
    request = st.session_state["code_request"]
    issued = database.resend_code(request["attempt_id"], request["purpose"])
    if issued:
        _send_in_background(*issued)
    st.session_state["last_code_time"] = time.time()
    return ""


def cancel_code_request() -> None:
    """Forget the running request. Its emailed code stops working."""
    request = st.session_state.pop("code_request", None)
    if request:
        database.cancel_codes(request["attempt_id"])


def cancel_abandoned_request(open_page: str) -> None:
    """Cancel the request if the person has left the page it belongs to."""
    request = st.session_state.get("code_request")
    if request and open_page != CODE_PAGES[request["purpose"]]:
        cancel_code_request()


def finish_sign_up(code: str) -> bool:
    """Create the account and sign the person in, if the code is right."""
    user_id = database.finish_sign_up(st.session_state["code_request"]["attempt_id"], code)
    if user_id is None:
        return False
    cancel_code_request()
    _start_session(database.get_user_by_id(user_id))
    return True


# ---------------------------------------------------------------- role checks


def require_login() -> dict[str, Any]:
    """Stop the page unless someone is signed in."""
    user = get_current_user()
    if user is None:
        st.error("You must sign in to open this page.", icon=":material/lock:")
        if st.button("Go to Sign In", type="primary", icon=":material/login:"):
            st.switch_page("frontend/app_pages/login.py")
        st.stop()
    return user


def require_role(expected_role: str) -> dict[str, Any]:
    """Stop the page unless a user with the expected role is signed in."""
    user = require_login()
    if user["role"] != expected_role:
        st.error(
            f"Access restricted: your account role is {ROLE_LABELS[user['role']]}. "
            f"This portal is reserved for {ROLE_LABELS[expected_role]} accounts.",
            icon=":material/gpp_maybe:",
        )
        if st.button("Go to My Dashboard", type="primary", icon=":material/dashboard:"):
            st.switch_page(ROLE_PAGE_PATHS[user["role"]])
        st.stop()
    return user
