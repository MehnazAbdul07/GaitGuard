"""Physiotherapist portal: assigned patients, session review, notes and PDF reports."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from backend import database
from backend.auth import require_role
from frontend.components.navbar import render_dashboard_header
from frontend.components.sessions import (
    previous_completed,
    render_notes,
    render_progress,
    render_report,
    render_results,
    render_video,
    select_session,
    sessions_table,
)
from frontend.components.sidebar import current_section, render_sidebar
from frontend.components.video_upload import render_video_upload

user = require_role("physiotherapist")
render_sidebar("physiotherapist")
render_dashboard_header(
    f"Physiotherapist Workspace — {user['label']}",
    "Follow your assigned patients, review their walking videos, compare sessions, and add notes.",
    role_badge="Physiotherapist Portal",
)
active_section = current_section("physiotherapist")
patients = database.get_patients_for_physio(user["physiotherapist_id"])


def _select_patient(options: list[dict[str, Any]], key: str) -> dict[str, Any]:
    by_id = {p["patient_id"]: p for p in options}
    chosen = st.selectbox(
        "Select Patient", list(by_id), format_func=lambda i: f"{by_id[i]['mr_number']} — {by_id[i]['full_name']}", key=key
    )
    return by_id[chosen]


def _render_overview() -> None:
    sessions = [
        (p["mr_number"], s)
        for p in patients
        for s in database.get_patient_sessions(p["patient_id"], user["id"])
    ]
    without_notes = [(code, s) for code, s in sessions if not s["notes"]]

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Assigned Patients", len(patients), border=True, height="stretch")
    k2.metric("Uploaded Videos", len(sessions), border=True, height="stretch")
    k3.metric(
        "Completed Assessments",
        sum(s["status"] == "completed" for _, s in sessions),
        border=True,
        height="stretch",
    )
    k4.metric("Sessions Without Notes", len(without_notes), border=True, height="stretch")

    st.space("small")
    queue_col, activity_col = st.columns(2, gap="medium")
    with queue_col, st.container(border=True, height="stretch"):
        st.subheader("Sessions Without Notes", icon=":material/pending_actions:")
        if without_notes:
            st.dataframe(
                pd.DataFrame(
                    [
                        {"MR Number": code, "Session": s["id"], "Uploaded": s["uploaded_at"][:16]}
                        for code, s in without_notes
                    ]
                ),
                hide_index=True,
            )
        else:
            st.info("Every session has a note." if sessions else "No sessions yet.")
    with activity_col, st.container(border=True, height="stretch"):
        st.subheader("My Recent Activity", icon=":material/history:")
        st.dataframe(
            pd.DataFrame(
                [
                    {"Time": a["created_at"], "Action": a["action"]}
                    for a in database.get_recent_activity(10, user["id"])
                ]
            ),
            hide_index=True,
        )


def _render_patient_management() -> None:
    if not patients:
        st.info("No patients are assigned to you yet. The administrator registers them and assigns them to you.")
        return
    query = st.text_input("Search by MR number or name", key="physio_patient_search").strip().lower()
    filtered = [p for p in patients if query in f"{p['mr_number']} {p['full_name']}".lower()]
    if not filtered:
        st.warning("No assigned patient matches this search.")
        return
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "MR Number": p["mr_number"],
                    "Name": p["full_name"],
                    "Assigned Since": p["assigned_at"][:10],
                    "Videos": p["total_videos"],
                    "Completed Assessments": p["completed_sessions"],
                    "Latest Session": (p["latest_session"] or "n/a")[:10],
                }
                for p in filtered
            ]
        ),
        hide_index=True,
        alt="Assigned patients",
    )
    patient = _select_patient(filtered, "physio_manage_patient")
    sessions = database.get_patient_sessions(patient["patient_id"], user["id"])
    with st.container(border=True):
        st.subheader(f"Videos of {patient['mr_number']}", icon=":material/videocam:")
        if sessions:
            sessions_table(sessions)
        else:
            st.info("No videos uploaded yet.")
        render_video_upload(user, patient["patient_id"], patient["mr_number"])
    with st.container(border=True):
        st.subheader("Progress", icon=":material/trending_up:")
        render_progress(sessions, "physio_progress_metric")


def _pick_patient_and_session(key: str) -> tuple[dict, dict, dict | None] | None:
    """Choose a patient and one session; return them with the previous completed session."""
    if not patients:
        st.info("No patients are assigned to you yet.")
        return None
    c1, c2 = st.columns(2)
    with c1:
        patient = _select_patient(patients, f"physio_{key}_patient")
    sessions = database.get_patient_sessions(patient["patient_id"], user["id"])
    if not sessions:
        st.info("This patient has no sessions yet.")
        return None
    with c2:
        session = select_session(sessions, f"physio_{key}_session_{patient['patient_id']}")
    return patient, session, previous_completed(sessions, session)


def _render_review() -> None:
    picked = _pick_patient_and_session("review")
    if picked is None:
        return
    _, session, previous = picked
    render_results(session, previous)
    video_col, notes_col = st.columns(2, gap="medium")
    with video_col, st.container(border=True, height="stretch"):
        st.subheader("Walking Video", icon=":material/smart_display:")
        render_video(session)
    with notes_col, st.container(border=True, height="stretch"):
        st.subheader("Physiotherapist Notes", icon=":material/edit_note:")
        with st.form(f"physio_note_form_{session['id']}", clear_on_submit=True, border=False):
            note = st.text_area(
                "New Note",
                height=120,
                help="Saved notes cannot be changed; add another note to correct one.",
            )
            st.caption("The patient can read this note. Do not write names or contact details.")
            save = st.form_submit_button("Save Note", type="primary", icon=":material/save:")
        if save:
            try:
                database.add_note(session["id"], user["id"], note)
            except database.DatabaseError as exc:
                st.error(str(exc))
            else:
                st.toast("Note saved.", icon=":material/check_circle:")
                st.rerun()
        render_notes(session)


def _render_reports() -> None:
    picked = _pick_patient_and_session("report")
    if picked is None:
        return
    patient, session, previous = picked
    with st.container(border=True):
        st.subheader(f"Report — {patient['mr_number']}, session #{session['id']}", icon=":material/description:")
        render_results(session, previous)
        render_notes(session)
        render_report(user, patient, session, previous)


if active_section == "Overview":
    _render_overview()
elif active_section == "Patient Management":
    _render_patient_management()
elif active_section == "Gait Analysis Review":
    _render_review()
elif active_section == "Reports":
    _render_reports()
