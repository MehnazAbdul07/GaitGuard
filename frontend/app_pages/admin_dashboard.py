"""Admin portal: accounts, assignments, uploads and the activity log."""

from __future__ import annotations

from collections.abc import Callable

import pandas as pd
import streamlit as st

from backend import database
from backend.auth import require_role
from frontend.components.charts import build_monthly_sessions_chart, build_status_chart
from frontend.components.navbar import render_dashboard_header
from frontend.components.sidebar import current_section, render_sidebar
from config import ROLE_LABELS, SESSION_STATUS_LABELS

user = require_role("admin")
render_sidebar("admin")
render_dashboard_header(
    f"System Administration — {user['label']}",
    "Manage accounts and assignments, and monitor uploads and the activity log.",
    role_badge="Admin Console",
)
active_section = current_section("admin")

counts = database.get_system_counts()
all_users = database.get_all_users()
patients = [u for u in all_users if u["role"] == "patient"]
all_sessions = database.get_all_sessions_admin()
active_physios = {
    u["physiotherapist_id"]: u["display_name"]
    for u in all_users
    if u["role"] == "physiotherapist" and u["is_active"]
}


def _run(action: Callable[[], object], success: str) -> None:
    """Run a database change, then refresh the page or show why it failed."""
    try:
        action()
    except database.DatabaseError as exc:
        st.error(str(exc))
    else:
        st.toast(success, icon=":material/check_circle:")
        st.rerun()


def _activity_table(limit: int) -> None:
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Time": a["created_at"],
                    "User": a["user_label"],
                    "Role": ROLE_LABELS.get(a["role"], "n/a"),
                    "Action": a["action"],
                    "Affected Record": f"{a['target_type']} #{a['target_id']}" if a["target_type"] else "",
                }
                for a in database.get_recent_activity(limit)
            ]
        ),
        hide_index=True,
        alt="Activity log",
    )


def _render_overview() -> None:
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Patients", counts["patients"], border=True)
    k2.metric("Physiotherapists", counts["physiotherapists"], border=True)
    k3.metric("Staff Waiting", counts["waiting"], border=True)
    k4.metric("Uploaded Videos", counts["videos"], border=True)

    unassigned = [u["mr_number"] for u in patients if u["is_active"] and u["assigned_physio_id"] is None]
    if unassigned:
        st.warning(f"Patients without a physiotherapist: {', '.join(unassigned)}")
    with st.container(border=True):
        st.subheader("Recent Activity", icon=":material/receipt_long:")
        _activity_table(15)


def _select_person(people: list[dict], key: str) -> dict:
    by_id = {p["id"]: p for p in people}
    chosen = st.selectbox(
        "Select a Person",
        list(by_id),
        format_func=lambda i: f"{by_id[i]['username']} — {by_id[i].get('label') or by_id[i]['full_name']}",
        key=key,
    )
    return by_id[chosen]


def _render_account_editor(target: dict) -> None:
    uid = target["id"]
    with st.container(border=True):
        st.subheader(f"Manage {target['username']}", icon=":material/manage_accounts:")
        if target["role"] != "admin":
            with st.form(f"admin_name_{uid}", border=False):
                name = st.text_input("Name", value=target["label"])
                if st.form_submit_button("Save Name", icon=":material/save:"):
                    _run(lambda: database.update_name(uid, name, user["id"]), "Name saved.")
        if target["role"] == "patient":
            options = {None: "Unassigned", **active_physios}
            current = target["assigned_physio_id"]
            if current not in options:
                options[current] = f"{target['assigned_physio_name']} (inactive)"
            with st.form(f"admin_assign_{uid}", border=False):
                chosen = st.selectbox(
                    "Assigned Physiotherapist",
                    list(options),
                    index=list(options).index(current),
                    format_func=options.get,
                )
                if st.form_submit_button("Save Assignment", type="primary", icon=":material/save:"):
                    _run(
                        lambda: database.assign_patient(target["patient_id"], chosen, user["id"]),
                        "Assignment saved.",
                    )
        active = bool(target["is_active"])
        if st.button(
            "Deactivate Account" if active else "Activate Account",
            key=f"admin_toggle_{uid}",
            icon=":material/block:" if active else ":material/check_circle:",
        ):
            _run(
                lambda: database.set_user_active(uid, not active, user["id"]),
                "Account deactivated and signed out." if active else "Account activated.",
            )
        st.caption(
            "Forgotten passwords are reset by the person with an emailed code. Deactivate staff on the day they leave."
        )


def _render_people(people: list[dict], role: str) -> None:
    if not people:
        st.info(
            "No patients yet. They register themselves with Sign Up."
            if role == "patient"
            else "Nobody here yet. Use **Add Staff**; they appear here after signing up."
        )
        return
    rows = []
    for u in people:
        row = {"MR Number" if role == "patient" else "Username": u["username"], "Name": u["label"], "Email": u["email"]}
        if role == "patient":
            row["Assigned Physiotherapist"] = u["assigned_physio_name"] or "Unassigned"
        row["Status"] = "Active" if u["is_active"] else "Inactive"
        row["Signed Up"] = u["created_at"][:10]
        rows.append(row)
    st.dataframe(pd.DataFrame(rows), hide_index=True)
    _render_account_editor(_select_person(people, f"admin_select_{role}"))


def _render_waiting() -> None:
    waiting = database.get_registrations()
    if not waiting:
        st.info("Nobody is waiting for sign-up.")
        return
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Username": r["username"],
                    "Name": r["full_name"],
                    "Email": r["email"],
                    "Role": ROLE_LABELS[r["role"]],
                    "Added": r["created_at"][:10],
                }
                for r in waiting
            ]
        ),
        hide_index=True,
    )
    if not user["is_main_admin"]:
        waiting = [r for r in waiting if r["role"] != "admin"]
        if not waiting:
            return
    person = _select_person(waiting, "admin_select_waiting")
    rid = person["id"]
    with st.container(border=True):
        st.subheader(f"Correct {person['username']}", icon=":material/edit:")
        with st.form(f"admin_waiting_{rid}", border=False):
            name = st.text_input("Name", value=person["full_name"])
            email = st.text_input("Email", value=person["email"])
            if st.form_submit_button("Save Changes", type="primary", icon=":material/save:"):
                _run(
                    lambda: database.update_registration(
                        rid, full_name=name, email=email, changed_by=user["id"]
                    ),
                    "Details corrected.",
                )
        if st.button("Remove", key=f"admin_remove_{rid}", icon=":material/delete:"):
            _run(lambda: database.delete_registration(rid, user["id"]), "Removed.")


def _render_add_person() -> None:
    st.info("Only staff are added here. Patients register themselves with Sign Up.")
    roles = ["physiotherapist"] + (["admin"] if user["is_main_admin"] else [])
    role = st.radio("Role", roles, format_func=ROLE_LABELS.get, horizontal=True, key="admin_add_role")
    with st.container(border=True):
        with st.form(f"admin_add_{role}", border=False):
            c1, c2 = st.columns(2)
            username = c1.text_input("Username*")
            name = c2.text_input("Display Name*")
            email = c1.text_input("Work Email*")
            submitted = st.form_submit_button("Add Staff Member", type="primary", icon=":material/person_add:")
        if role == "admin":
            st.caption("Administrators can manage all accounts. Give each person their own account.")
        if submitted:
            _run(
                lambda: database.register_person(
                    role=role, username=username, full_name=name, email=email, registered_by=user["id"]
                ),
                "Added. They can now open Sign Up and use the same email.",
            )


def _render_user_management() -> None:
    # Your own account is under My Account, so it is not listed here.
    admins = [u for u in all_users if u["role"] == "admin" and u["id"] != user["id"]]
    names = ["Patients", "Physiotherapists", "Waiting for Sign-Up", "Add Staff"]
    show_admins = bool(user["is_main_admin"] and admins)
    tabs = st.tabs(names + (["Administrators"] if show_admins else []))
    with tabs[0]:
        _render_people(patients, "patient")
    with tabs[1]:
        _render_people([u for u in all_users if u["role"] == "physiotherapist"], "physiotherapist")
    with tabs[2]:
        _render_waiting()
    with tabs[3]:
        _render_add_person()
    if show_admins:
        with tabs[4]:
            _render_people(admins, "admin")


def _sessions_frame() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "Session": s["id"],
                "MR Number": s["mr_number"],
                "Uploaded": s["created_at"][:10],
                "Status": SESSION_STATUS_LABELS[s["status"]],
                "Uploaded By": ROLE_LABELS[s["uploaded_by_role"]],
                "Format": s["format"],
                "Size (MB)": f"{s['size_bytes'] / 1024 / 1024:.1f}",
                "Duration (s)": "n/a" if s["duration_sec"] is None else f"{s['duration_sec']:.1f}",
                "Resolution": s["resolution"] or "n/a",
                "Notes": s["note_count"],
            }
            for s in all_sessions
        ]
    )


def _render_system_monitoring() -> None:
    st.info(
        "Administrators see uploads and events, but not videos, measurements or physiotherapist notes.",
        icon=":material/security:",
    )
    with st.container(border=True):
        st.subheader("Uploaded Walking Videos", icon=":material/video_library:")
        if all_sessions:
            st.dataframe(_sessions_frame(), hide_index=True, alt="Uploaded videos")
        else:
            st.info("No videos uploaded yet.")
    with st.container(border=True):
        st.subheader("Activity Log", icon=":material/receipt_long:")
        _activity_table(200)


def _render_analytics() -> None:
    p1, p2, p3 = st.columns(3)
    p1.metric("Active Accounts", counts["active_accounts"], border=True)
    p2.metric("Sessions With Notes", counts["sessions_with_notes"], border=True)
    p3.metric("Completed Assessments", counts["completed_assessments"], border=True)
    if not all_sessions:
        st.info("Charts will appear after the first video upload.")
        return
    c1, c2 = st.columns(2, gap="medium")
    with c1, st.container(border=True):
        st.plotly_chart(build_monthly_sessions_chart(all_sessions), width="stretch")
    with c2, st.container(border=True):
        st.plotly_chart(build_status_chart(all_sessions), width="stretch")
    st.download_button(
        "Export Session List (CSV)",
        data=_sessions_frame().to_csv(index=False).encode("utf-8"),
        file_name="gaitguard_sessions.csv",
        mime="text/csv",
        icon=":material/download:",
    )


if active_section == "Overview":
    _render_overview()
elif active_section == "User Management":
    _render_user_management()
elif active_section == "System Monitoring":
    _render_system_monitoring()
elif active_section == "Analytics & Reports":
    _render_analytics()
