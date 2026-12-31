"""Top navigation bar, dashboard header banners, and status badge helpers."""

from __future__ import annotations

import base64
from html import escape
from pathlib import Path

import streamlit as st

from config import LOGO_PATH, SESSION_STATUS_LABELS


def _get_logo_data_uri(logo_path: Path = LOGO_PATH) -> str:
    """Return a base64 data URI for the GaitGuard logo if available."""
    if not logo_path.exists():
        return ""
    encoded = base64.b64encode(logo_path.read_bytes()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def status_pill_html(status: str) -> str:
    """Return a pill with the processing status of a session (not a clinical status)."""
    cls = {"completed": "gg-pill-live", "failed": "gg-pill-attention"}.get(status, "gg-pill-sample")
    return f'<span class="gg-pill {cls}">{SESSION_STATUS_LABELS[status]}</span>'


def render_home_navbar() -> None:
    """Render the homepage top navigation bar with working section links."""
    logo_uri = _get_logo_data_uri()
    logo_img = (
        f'<img src="{logo_uri}" alt="GaitGuard emblem" style="width:38px;height:38px;border-radius:10px;" />'
        if logo_uri
        else ""
    )
    st.html(
        f"""
        <div class="gg-navbar" id="home-top">
            <div class="gg-brand">
                {logo_img}
                <div>
                    <div class="gg-brand-title">GaitGuard</div>
                    <div class="gg-brand-sub">Gait Analysis Support</div>
                </div>
            </div>
            <div class="gg-nav-links">
                <a href="#home-top">Home</a>
                <a href="#features">Features</a>
                <a href="#how-it-works">How It Works</a>
                <a href="#about">About</a>
            </div>
        </div>
        """
    )


def render_dashboard_header(
    title: str,
    subtitle: str,
    *,
    role_badge: str,
) -> None:
    """Render a consistent dashboard header. Navigation and Logout are in the sidebar."""
    st.html(
        f"""
        <div class="gg-dash-header">
            <div>
                <h1 class="gg-dash-title">{escape(title)}</h1>
                <p class="gg-dash-subtitle">{escape(subtitle)}</p>
            </div>
            <div>
                <span class="gg-pill gg-pill-live">{role_badge}</span>
            </div>
        </div>
        """
    )
