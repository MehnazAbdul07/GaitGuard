"""Patient portal: overview, video upload, results, progress and PDF reports."""

from __future__ import annotations

import streamlit as st

from backend.auth import require_role
from frontend.components.navbar import render_dashboard_header
from frontend.components.sessions import (
    completed_only,
    previous_completed,
    render_notes,
    render_progress,
    render_report,
    render_results,
    render_video,
    select_session,
    sessions_table,
)
from frontend.components.sidebar import current_section, go_to_section, render_sidebar
from frontend.components.video_upload import render_video_upload
from backend.database import get_patient_sessions

user = require_role("patient")
render_sidebar("patient")
render_dashboard_header(
    f"Welcome, {user['label']}",
    "Upload walking videos, follow your sessions, and read your physiotherapist's notes.",
    role_badge="Patient Portal",
)
active_section = current_section("patient")
sessions = get_patient_sessions(user["patient_id"], user["id"])


def _render_overview() -> None:
    c1, c2, c3 = st.columns(3)
    c1.metric("Uploaded Videos", len(sessions), border=True, height="stretch")
    c2.metric("Completed Assessments", len(completed_only(sessions)), border=True, height="stretch")
    c3.metric("Physiotherapist Notes", sum(len(s["notes"]) for s in sessions), border=True, height="stretch")

    st.space("small")
    profile_col, latest_col = st.columns([1.15, 2.0], gap="medium")
    with profile_col, st.container(border=True, height="stretch"):
        st.subheader("Patient Profile", icon=":material/badge:")
        st.table(
            {
                "Name": user["label"],
                "MR Number": user["mr_number"],
                "Physiotherapist": user["assigned_physio_name"] or "Unassigned",
                "Latest Upload": sessions[0]["uploaded_at"][:10] if sessions else "n/a",
                "Account Created": user["created_at"][:10],
            },
            border="horizontal",
            width="content",
        )
        st.button(
            "Upload Video",
            key="patient_go_upload",
            type="primary",
            icon=":material/upload:",
            width="stretch",
            on_click=go_to_section,
            args=("Upload Video",),
        )
        st.button(
            "View Reports",
            key="patient_go_reports",
            icon=":material/description:",
            width="stretch",
            on_click=go_to_section,
            args=("Reports",),
        )
    with latest_col, st.container(border=True, height="stretch"):
        st.subheader("Latest Session", icon=":material/monitoring:")
        if sessions:
            render_results(sessions[0], previous_completed(sessions, sessions[0]))
            render_notes(sessions[0])
        else:
            st.info("No sessions yet. Upload your first walking video to start.")


def _render_upload() -> None:
    render_video_upload(user, user["patient_id"], user["mr_number"])
    with st.container(border=True):
        st.subheader("Upload History", icon=":material/history:")
        if sessions:
            sessions_table(sessions)
        else:
            st.info("No videos uploaded yet.")


def _render_analysis() -> None:
    if not sessions:
        st.info("No sessions yet. Go to **Upload Video** to add your first walking video.")
        return
    session = select_session(sessions, "patient_analysis_session")
    render_results(session, previous_completed(sessions, session))
    video_col, notes_col = st.columns(2, gap="medium")
    with video_col, st.container(border=True, height="stretch"):
        st.subheader("Walking Video", icon=":material/videocam:")
        render_video(session)
    with notes_col, st.container(border=True, height="stretch"):
        st.subheader("Physiotherapist Notes", icon=":material/clinical_notes:")
        render_notes(session)


def _render_reports() -> None:
    if not sessions:
        st.info("No reports yet. Upload a walking video first.")
        return
    session = select_session(sessions, "patient_report_session")
    with st.container(border=True):
        st.subheader(f"Session #{session['id']} — {session['created_at'][:10]}", icon=":material/description:")
        st.caption("The report contains the stored measurements and your physiotherapist's notes.")
        render_report(user, user, session, previous_completed(sessions, session))


if active_section == "Overview":
    _render_overview()
elif active_section == "Upload Video":
    _render_upload()
elif active_section == "Gait Analysis":
    _render_analysis()
elif active_section == "Progress Tracking":
    with st.container(border=True):
        render_progress(sessions, "patient_progress_metric")
elif active_section == "Reports":
    _render_reports()
