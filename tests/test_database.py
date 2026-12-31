import sqlite3

import pytest

import config
from backend import database
from backend.report_generator import generate_gait_report_pdf
from frontend.components.sessions import format_change, format_value
from frontend.components.video_upload import save_uploaded_video


def upload(video_bytes, patient, uploader):
    return save_uploaded_video(video_bytes, "Private Name.avi", patient["patient_id"], uploader["id"])


def test_new_database_is_empty():
    assert len(database.list_tables()) == 14
    assert set(database.list_tables().values()) == {0}
    assert set(database.get_system_counts().values()) == {0}


def test_only_the_right_roles_can_change_accounts(people):
    physio, patient, admin = people["physio1"], people["patient1"], people["admin"]
    for action in (
        lambda: database.set_user_active(patient["id"], False, physio["id"]),
        lambda: database.update_name(patient["id"], "Other", physio["id"]),
        lambda: database.assign_patient(patient["patient_id"], None, physio["id"]),
        lambda: database.set_user_active(admin["id"], False, admin["id"]),
    ):
        with pytest.raises(database.DatabaseError):
            action()


def test_physiotherapist_access_follows_assignment(people, video_bytes):
    patient, first, second = people["patient1"], people["physio1"], people["physio2"]
    session = upload(video_bytes, patient, patient)
    assert [p["mr_number"] for p in database.get_patients_for_physio(first["physiotherapist_id"])] == ["MR/1001"]
    database.add_note(session, first["id"], "First note")
    for outsider in (second, people["patient2"], people["admin"]):
        with pytest.raises(database.DatabaseError):
            database.get_patient_sessions(patient["patient_id"], outsider["id"])
        with pytest.raises(database.DatabaseError):
            database.add_note(session, outsider["id"], "Not allowed")
        with pytest.raises(database.DatabaseError):
            upload(video_bytes, patient, outsider)
    database.assign_patient(patient["patient_id"], second["physiotherapist_id"], people["admin"]["id"])
    with pytest.raises(database.DatabaseError):
        database.get_patient_sessions(patient["patient_id"], first["id"])
    seen = database.get_patient_sessions(patient["patient_id"], second["id"])
    assert seen[0]["notes"][0]["note"] == "First note"
    assert database.list_tables()["assignments"] == 3  # the ended one is kept


def test_video_is_linked_and_rejected_files_leave_nothing(people, video_bytes):
    upload(video_bytes, people["patient1"], people["physio1"])
    session = database.get_patient_sessions(people["patient1"]["patient_id"], people["patient1"]["id"])[0]
    assert (config.UPLOADS_DIR / session["stored_name"]).read_bytes() == video_bytes
    assert "Private" not in session["stored_name"]
    assert session["status"] == "awaiting_analysis" and session["measurements"] == {}
    assert (session["resolution"], session["fps"], session["duration_sec"]) == ("64x48", 10, 1)
    assert database.get_patient_sessions(people["patient2"]["patient_id"], people["patient2"]["id"]) == []
    with pytest.raises(ValueError):
        save_uploaded_video(b"not a video", "x.mp4", people["patient1"]["patient_id"], people["patient1"]["id"])
    assert len(list(config.UPLOADS_DIR.iterdir())) == 1
    with sqlite3.connect(config.DB_PATH) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        with pytest.raises(sqlite3.IntegrityError):  # session cannot point to another patient's video
            conn.execute("UPDATE assessment_sessions SET patient_id = ?", (people["patient2"]["patient_id"],))
    conn.close()


def test_missing_measurements_stay_missing(people, video_bytes):
    patient = people["patient1"]
    first, second = (upload(video_bytes, patient, patient) for _ in range(2))
    database.save_measurements(first, [{"metric": "cadence", "value": None, "unit": "steps/min"}])
    database.save_measurements(
        second, [{"metric": "cadence", "value": 1.0, "unit": "steps/min", "method": "test only"}]
    )
    new, old = database.get_patient_sessions(patient["patient_id"], patient["id"])
    assert format_value(old, "cadence") == format_value(old, "symmetry") == "n/a"
    assert format_change(new, old, "cadence") == "n/a"
    third = upload(video_bytes, patient, patient)
    with pytest.raises(database.DatabaseError):  # a value must say how it was measured
        database.save_measurements(third, [{"metric": "cadence", "value": 1.0, "unit": "steps/min"}])
    assert database.get_system_counts()["completed_assessments"] == 2


def test_pdf_with_and_without_results(people, video_bytes):
    patient = people["patient1"]
    session = upload(video_bytes, patient, patient)
    database.add_note(session, people["physio1"]["id"], "Uses <b> & symbols\nsecond line")
    read = lambda: database.get_patient_sessions(patient["patient_id"], patient["id"])[0]
    pdf, file_name = generate_gait_report_pdf("MR/1001", "Patient <1>", read())
    assert pdf.startswith(b"%PDF") and "/" not in file_name and "Patient" not in file_name
    database.save_measurements(session, [])
    assert generate_gait_report_pdf("MR/1001", "Patient <1>", read(), read())[0].startswith(b"%PDF")
