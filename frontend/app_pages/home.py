"""GaitGuard Homepage / Landing Page."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from backend.auth import is_authenticated
from frontend.components.navbar import render_home_navbar
from frontend.components.sidebar import render_sidebar
from config import ADVISORY_TEXT, ROLE_PAGE_PATHS

render_sidebar("home")
render_home_navbar()

# Welcome and sign-in
st.html(
    f"""
    <div class="gg-section-head">
        <h1 class="gg-section-title">Welcome to GaitGuard</h1>
        <p>{ADVISORY_TEXT}</p>
    </div>
    """
)
signed_in = is_authenticated()
if signed_in:
    if st.button("Open My Dashboard", key="home_dashboard", type="primary", icon=":material/dashboard:"):
        st.switch_page(ROLE_PAGE_PATHS[st.session_state["user"]["role"]])

role_cards = [
    (
        "patient",
        ":material/personal_injury: Patients",
        "Sign up yourself with your MR number and email, and choose your physiotherapist. Then upload "
        "walking videos, read their notes and download your reports.",
    ),
    (
        "physio",
        ":material/medical_services: Physiotherapists",
        "Sign up once with the username from your administrator, then review your assigned patients' "
        "videos, compare sessions, add notes and download reports.",
    ),
]
for col, (key, title, desc) in zip(st.columns(2, gap="medium"), role_cards):
    with col, st.container(border=True, height="stretch"):
        st.markdown(f"#### {title}")
        st.write(desc)
        if not signed_in:
            with st.container(horizontal=True):
                if st.button("Sign In", key=f"home_signin_{key}", type="primary", icon=":material/login:"):
                    st.switch_page("frontend/app_pages/login.py")
                if st.button("Sign Up", key=f"home_signup_{key}", icon=":material/person_add:"):
                    st.session_state["signup_role"] = "Patient" if key == "patient" else "Staff member"
                    st.switch_page("frontend/app_pages/signup.py")

if not signed_in:
    if st.button("Admin Sign In", key="home_signin_admin", type="tertiary", icon=":material/admin_panel_settings:"):
        st.switch_page("frontend/app_pages/login.py")

# Features Section
st.html(
    """
    <div id="features" class="gg-section-head">
        <div class="gg-section-kicker">Core Capabilities</div>
        <h2 class="gg-section-title">What GaitGuard Does</h2>
    </div>
    """
)

features = [
    (
        ":material/motion_photos_auto:",
        "Walking Video Storage",
        "Each MP4, MOV, AVI, or WEBM video is checked, stored, and linked to the right patient.",
    ),
    (
        ":material/trending_up:",
        "Progress Tracking",
        "Once results exist, charts and tables compare the first, previous, and latest sessions.",
    ),
    (
        ":material/picture_as_pdf:",
        "Session Reports",
        "Download a PDF with the stored measurements and physiotherapist notes. Missing values are shown as n/a.",
    ),
    (
        ":material/medical_services:",
        "Physiotherapist Monitoring",
        "Physiotherapists see only their assigned patients, watch their videos, and record notes.",
    ),
]

for row in (features[:2], features[2:]):
    for col, (icon, title, desc) in zip(st.columns(2, gap="medium"), row):
        with col, st.container(border=True, height="stretch"):
            st.markdown(f"#### {icon} {title}")
            st.write(desc)

# How It Works Section
st.html(
    """
    <div id="how-it-works" class="gg-section-head">
        <div class="gg-section-kicker">Clinical Workflow</div>
        <h2 class="gg-section-title">How GaitGuard Works</h2>
    </div>
    """
)

steps = [
    ("1", "Video Upload", "The patient or assigned physiotherapist uploads a walking video."),
    ("2", "Check and Store", "GaitGuard checks that the video is readable and links it to the patient."),
    ("3", "Report", "A PDF of the session can be downloaded at any time."),
    ("4", "Review", "The assigned physiotherapist watches the video, compares sessions, and adds notes."),
]

cards = "".join(
    f'<div class="gg-card"><div class="gg-step-num">{num}</div><h3>{title}</h3><p>{desc}</p></div>'
    for num, title, desc in steps
)
st.html(f'<div class="gg-steps">{cards}</div>')

# About GaitGuard Section
st.html(
    """
    <div id="about" class="gg-section-head">
        <div class="gg-section-kicker">About GaitGuard</div>
        <h2 class="gg-section-title">Platform Highlights</h2>
    </div>
    """
)

# The cards open Sign Up, or the dashboard of someone who is signed in.
if signed_in:
    target = Path(ROLE_PAGE_PATHS[st.session_state["user"]["role"]]).stem.replace("_", "-")
    link_text = "Open dashboard"
else:
    target, link_text = "signup", "Sign up to use"

highlights = [
    ("videocam", "Video Upload", "Add a walking video and preview it."),
    ("analytics", "Session Charts", "Compare sessions side by side."),
    ("description", "PDF Reports", "Download a report of any session."),
    ("history", "Activity Log", "Important actions are recorded."),
]
cards = (
    '<div class="gg-highlight"><span class="gg-highlight-icon" aria-hidden="true">verified_user</span>'
    "<h3>Protected Portals</h3><p>Each role sees only its own pages.</p></div>"
)
for icon, title, desc in highlights:
    cards += (
        f'<a class="gg-highlight" href="{target}" target="_self">'
        f'<span class="gg-highlight-icon" aria-hidden="true">{icon}</span>'
        f'<h3>{title}</h3><p>{desc}</p><span class="gg-highlight-link">{link_text} &rarr;</span></a>'
    )
st.html(f'<div class="gg-steps">{cards}</div>')

# Footer
st.html(
    """
    <footer class="gg-footer">
        <div class="gg-footer-grid">
            <div>
                <h4>Clinical Notice</h4>
                <p>Decision support for physiotherapists. Not a diagnostic device, and its output is not a diagnosis.</p>
            </div>
        </div>
        <div class="gg-footer-bottom">
            <span>&copy; 2026 GaitGuard Student Project</span>
            <span>Student prototype</span>
        </div>
    </footer>
    """
)
