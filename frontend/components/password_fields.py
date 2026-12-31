"""New-password boxes with a strength bar."""

from __future__ import annotations

import streamlit as st

from config import MIN_PASSWORD_LENGTH
from backend.passwords import password_strength


def render_new_password(key: str) -> tuple[str, str]:
    """Show both password boxes. Return (password, error); the error is empty if they match."""
    password = st.text_input(
        "New Password",
        type="password",
        key=f"{key}_password",
        help=f"At least {MIN_PASSWORD_LENGTH} characters. Three or four unrelated words work well.",
    )
    if password:
        value, label = password_strength(password)
        st.progress(value, text=f"Password strength: {label}")
    repeat = st.text_input("Repeat New Password", type="password", key=f"{key}_repeat")
    return password, "" if password == repeat else "The two passwords do not match."
