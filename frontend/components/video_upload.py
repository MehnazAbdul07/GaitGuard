"""Walking video upload: check the file, store it and link it to the right patient."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import uuid4

import cv2
import streamlit as st

import config
from backend import database


def read_video_details(video_path: Path) -> dict[str, Any]:
    """Read the technical video details. Anything the file does not tell us stays None."""
    cap = cv2.VideoCapture(str(video_path))
    try:
        readable, frame = cap.read()
        if not readable or frame is None:
            raise ValueError("This file cannot be read as a video. Nothing was saved.")
        fps = cap.get(cv2.CAP_PROP_FPS)
        fps = round(fps, 2) if 1 < fps <= 240 else None
        frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        height, width = frame.shape[:2]
        return {
            "duration_sec": round(frames / fps, 2) if fps and frames > 0 else None,
            "resolution": f"{width}x{height}",
            "fps": fps,
        }
    finally:
        cap.release()


def save_uploaded_video(content: bytes, original_name: str, patient_id: int, user_id: int) -> int:
    """Save a video under a random name and create its session. Return the session id.

    The original file name is not kept, because it may contain a patient's name.
    """
    extension = Path(original_name).suffix.lower().lstrip(".")
    if extension not in config.ALLOWED_VIDEO_EXTENSIONS:
        raise ValueError("This file type is not supported.")
    if len(content) > config.MAX_VIDEO_SIZE_MB * 1024 * 1024:
        raise ValueError(f"The file is larger than {config.MAX_VIDEO_SIZE_MB} MB.")
    config.UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    path = config.UPLOADS_DIR / f"{uuid4().hex}.{extension}"
    try:
        path.write_bytes(content)
        return database.create_video_with_session(
            patient_id=patient_id,
            uploaded_by=user_id,
            stored_name=path.name,
            file_format=extension,
            size_bytes=len(content),
            **read_video_details(path),
        )
    except Exception:
        path.unlink(missing_ok=True)  # never leave a file that no patient is linked to
        raise


def render_video_upload(user: dict[str, Any], patient_id: int, mr_number: str) -> None:
    """Show the upload box for one patient."""
    st.info(
        "Upload a short walking video (MP4, MOV, AVI, or WEBM). It is stored and "
        "linked to the patient. Analysis not available yet.",
        icon=":material/smart_display:",
    )
    saved = st.session_state.pop("upload_saved_message", None)
    if saved:
        st.success(saved, icon=":material/check_circle:")

    # The patient is part of the key, so a chosen file can never move to another patient.
    round_no = st.session_state.get("upload_round", 0)
    uploaded = st.file_uploader(
        f"Walking video for {mr_number}",
        type=config.ALLOWED_VIDEO_EXTENSIONS,
        key=f"upload_file_{patient_id}_{round_no}",
        help=f"Maximum {config.MAX_VIDEO_SIZE_MB} MB.",
    )
    if uploaded is None:
        return
    with st.container(border=True):
        st.markdown("**Video Preview**")
        st.video(uploaded)
        if st.button(
            f"Save Video for {mr_number}",
            key=f"upload_save_{patient_id}",
            type="primary",
            icon=":material/upload:",
        ):
            try:
                session_id = save_uploaded_video(uploaded.getvalue(), uploaded.name, patient_id, user["id"])
            except (ValueError, OSError, database.DatabaseError) as exc:
                st.error(f"The video was not saved. {exc}")
            else:
                st.session_state["upload_round"] = round_no + 1
                st.session_state["upload_saved_message"] = (
                    f"Video saved for {mr_number} as session #{session_id}."
                )
                st.rerun()
