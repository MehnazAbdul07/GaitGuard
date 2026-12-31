"""Persistent sidebar navigation, role section menu, and logout controls."""

from __future__ import annotations

from html import escape

import streamlit as st

from backend.auth import get_current_user, logout_user
from config import APP_VERSION, ROLE_LABELS, ROLE_PAGE_PATHS

ROLE_SECTIONS: dict[str, list[tuple[str, str]]] = {
    "patient": [
        ("Overview", ":material/dashboard:"),
        ("Upload Video", ":material/video_call:"),
        ("Gait Analysis", ":material/analytics:"),
        ("Progress Tracking", ":material/trending_up:"),
        ("Reports", ":material/description:"),
    ],
    "physiotherapist": [
        ("Overview", ":material/dashboard:"),
        ("Patient Management", ":material/group:"),
        ("Gait Analysis Review", ":material/fact_check:"),
        ("Reports", ":material/description:"),
    ],
    "admin": [
        ("Overview", ":material/dashboard:"),
        ("User Management", ":material/manage_accounts:"),
        ("System Monitoring", ":material/monitor_heart:"),
        ("Analytics & Reports", ":material/bar_chart:"),
    ],
}


def go_to_section(section: str) -> None:
    """Open a dashboard section. Use as a button's on_click callback."""
    st.session_state["dashboard_section"] = section


def current_section(role: str) -> str:
    """Return the open dashboard section."""
    names = [name for name, _ in ROLE_SECTIONS[role]]
    if st.session_state.get("dashboard_section") not in names:
        st.session_state["dashboard_section"] = names[0]
    return st.session_state["dashboard_section"]


def render_sidebar(current_page_key: str) -> None:
    """Show who is signed in, the dashboard menu and Logout. Page links are above it."""
    user = get_current_user()
    with st.sidebar:
        if user is None:
            st.caption("Gait Analysis & Rehabilitation Monitoring")
            st.caption(f"GaitGuard v{APP_VERSION}")
            return

        role = user["role"]
        st.html(
            f"""
            <div class="gg-sidebar-user">
                <div class="gg-sidebar-user-name">{escape(user['label'])}</div>
                <div class="gg-sidebar-user-role">{ROLE_LABELS[role]}</div>
            </div>
            """
        )
        st.markdown("#### Dashboard Menu")
        active = current_section(role)
        for name, icon in ROLE_SECTIONS[role]:
            clicked = st.button(
                name,
                key=f"sb_sec_{role}_{name}",
                icon=icon,
                type="primary" if current_page_key == role and active == name else "secondary",
                width="stretch",
                on_click=go_to_section,
                args=(name,),
            )
            if clicked and current_page_key != role:
                st.switch_page(ROLE_PAGE_PATHS[role])

        st.space("small")
        if st.button("Logout", key="sb_logout", icon=":material/logout:", width="stretch"):
            logout_user(redirect_to="home")
            st.rerun()
        st.caption(f"GaitGuard v{APP_VERSION}")
