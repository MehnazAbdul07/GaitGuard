"""Session parts shared by the patient and physiotherapist portals."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

import config
from backend import database
from frontend.components.charts import (
    build_left_right_chart,
    build_phase_donut_chart,
    build_progress_chart,
    get_value,
)
from frontend.components.navbar import status_pill_html
from backend.report_generator import generate_gait_report_pdf
from config import ADVISORY_TEXT, GAIT_METRICS, SESSION_STATUS_LABELS

NOT_AVAILABLE = "n/a"


def format_value(session: dict[str, Any], metric: str, side: str = "both") -> str:
    """Return a measurement with its unit, or 'n/a'."""
    value = get_value(session, metric, side)
    _, unit, decimals = GAIT_METRICS[metric]
    return NOT_AVAILABLE if value is None else f"{value:.{decimals}f} {unit}"


def format_change(current: dict[str, Any], earlier: dict[str, Any], metric: str) -> str:
    """Return the change between two sessions, or 'n/a' if either value is missing."""
    new, old = get_value(current, metric), get_value(earlier, metric)
    _, unit, decimals = GAIT_METRICS[metric]
    return NOT_AVAILABLE if new is None or old is None else f"{new - old:+.{decimals}f} {unit}"


def completed_only(sessions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [s for s in sessions if s["status"] == "completed"]


def previous_completed(
    sessions: list[dict[str, Any]], session: dict[str, Any]
) -> dict[str, Any] | None:
    """Return the newest completed session that is older than this one."""
    return next((s for s in completed_only(sessions) if s["id"] < session["id"]), None)


def select_session(sessions: list[dict[str, Any]], key: str) -> dict[str, Any]:
    """Let the user pick a session from a non-empty list."""
    by_id = {s["id"]: s for s in sessions}
    chosen = st.selectbox(
        "Select Session",
        options=list(by_id),
        format_func=lambda i: (
            f"#{i} — {by_id[i]['created_at'][:16]} ({SESSION_STATUS_LABELS[by_id[i]['status']]})"
        ),
        key=key,
    )
    return by_id[chosen]


def sessions_table(sessions: list[dict[str, Any]]) -> None:
    """Show the upload history."""
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Session": s["id"],
                    "Uploaded": s["uploaded_at"][:16],
                    "Uploaded By": config.ROLE_LABELS[s["uploaded_by_role"]],
                    "Format": s["format"],
                    "Size (MB)": f"{s['size_bytes'] / 1024 / 1024:.1f}",
                    "Duration (s)": NOT_AVAILABLE if s["duration_sec"] is None else f"{s['duration_sec']:.1f}",
                    "Status": SESSION_STATUS_LABELS[s["status"]],
                    "Notes": len(s["notes"]),
                }
                for s in sessions
            ]
        ),
        hide_index=True,
        alt="Uploaded walking video history",
    )


def render_video(session: dict[str, Any]) -> None:
    """Play the stored video of a session."""
    path = config.UPLOADS_DIR / session["stored_name"]
    if not path.is_file():
        st.warning("The video file could not be found.")
        return
    st.video(str(path))
    if session["format"] in ("AVI", "MOV"):
        st.caption("Some browsers cannot play AVI or MOV files. The stored file is not affected.")


def render_results(session: dict[str, Any], previous: dict[str, Any] | None) -> None:
    """Show stored measurements, or say that the analysis is not available yet."""
    st.html(status_pill_html(session["status"]))
    if session["status"] == "awaiting_analysis":
        st.info(
            "Analysis not available yet. The video is stored safely, but the automatic gait "
            "analysis has not been built yet.",
            icon=":material/hourglass_empty:",
        )
        return
    if session["status"] == "failed":
        st.warning("The analysis of this video failed, so there are no measurements.")
        return

    metrics = list(GAIT_METRICS)
    for start in range(0, len(metrics), 4):
        for col, metric in zip(st.columns(4), metrics[start : start + 4]):
            measurement = session["measurements"].get((metric, "both"), {})
            col.metric(
                GAIT_METRICS[metric][0],
                format_value(session, metric),
                delta=f"{format_change(session, previous, metric)} vs. previous" if previous else None,
                delta_color="off",
                delta_arrow="off",
                help=f"How it was measured: {measurement.get('method') or NOT_AVAILABLE}",
                border=True,
            )
    charts = [c for c in (build_left_right_chart(session), build_phase_donut_chart(session)) if c]
    if charts:
        for i, (col, chart) in enumerate(zip(st.columns(len(charts)), charts)):
            with col, st.container(border=True):
                st.plotly_chart(chart, width="stretch", key=f"result_chart_{session['id']}_{i}")
    st.caption(ADVISORY_TEXT)


def render_notes(session: dict[str, Any]) -> None:
    """Show all physiotherapist notes of a session, newest first."""
    if not session["notes"]:
        st.caption("No physiotherapist notes yet.")
    for note in session["notes"]:
        with st.container(border=True):
            st.caption(f"{note['author']} — {note['created_at'][:16]}")
            st.text(note["note"])


def render_progress(sessions: list[dict[str, Any]], key: str) -> None:
    """Show one measurement over time and compare the completed sessions."""
    completed = completed_only(sessions)
    if not completed:
        st.info("Progress will appear here once analysis results exist. Analysis not available yet.")
        return
    metric = st.selectbox(
        "Measurement", list(GAIT_METRICS), format_func=lambda m: GAIT_METRICS[m][0], key=key
    )
    chart = build_progress_chart(completed, metric)
    if chart:
        st.plotly_chart(chart, width="stretch", key=f"{key}_chart")
    else:
        st.info("This measurement is n/a in every session.")

    if len(completed) < 2:
        st.info("At least two completed sessions are needed for a comparison.")
        return
    latest, previous, first = completed[0], completed[1], completed[-1]
    st.subheader("Session Comparison", icon=":material/compare_arrows:")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Measurement": GAIT_METRICS[m][0],
                    f"Latest (#{latest['id']})": format_value(latest, m),
                    f"Previous (#{previous['id']})": format_value(previous, m),
                    "Change vs. Previous": format_change(latest, previous, m),
                    "Change vs. First": format_change(latest, first, m),
                }
                for m in GAIT_METRICS
            ]
        ),
        hide_index=True,
        alt="Comparison of completed sessions",
    )
    st.caption("Changes are plain differences. A physiotherapist must interpret them.")


def render_report(
    user: dict[str, Any], patient: dict[str, Any], session: dict[str, Any], previous: dict[str, Any] | None
) -> None:
    """Offer the PDF report of a session and record each download."""
    pdf, file_name = generate_gait_report_pdf(
        patient["mr_number"], patient["full_name"], session, previous
    )
    st.download_button(
        "Download PDF",
        data=pdf,
        file_name=file_name,
        mime="application/pdf",
        key=f"report_download_{session['id']}",
        type="primary",
        icon=":material/download:",
        on_click=database.record_report,
        args=(session["id"], user["id"], file_name),
    )
