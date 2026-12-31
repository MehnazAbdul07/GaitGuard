"""Every test uses its own temporary database and upload folder, and never sends a real email."""

import secrets
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend import auth
import config
from backend import database, mailer, passwords

PASSWORD = secrets.token_hex(12)  # a new random password on every run


@pytest.fixture(autouse=True)
def sent_codes(tmp_path, monkeypatch):
    """Isolate the test and collect emailed codes as (address, code)."""
    sent = []
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")
    monkeypatch.setattr(config, "SECRETS_PATH", tmp_path / "secrets.toml")
    monkeypatch.setattr(passwords, "HASH_ITERATIONS", 1000)  # keeps the tests fast
    monkeypatch.setattr(database, "_DUMMY_HASH", passwords.hash_password("unused"))
    monkeypatch.setattr(mailer, "check_ready", lambda: None)
    monkeypatch.setattr(mailer, "send_code", lambda to, code: sent.append((to, code)))
    monkeypatch.setattr(mailer, "notify_email_changed", lambda to: sent.append((to, "changed")))
    monkeypatch.setattr(auth, "_send_in_background", lambda to, code: sent.append((to, code)))
    monkeypatch.setattr(auth, "cookie_key", lambda: None)  # AppTest has no real browser cookies
    database.init_database()
    return sent


def sign_up(username, email, password=PASSWORD):
    attempt, issued = database.start_sign_up(username, email, password)
    return database.finish_sign_up(attempt, issued[1])


def patient_sign_up(mr_number, name, email, physiotherapist_id, password=PASSWORD):
    attempt, issued = database.start_patient_sign_up(
        mr_number=mr_number, full_name=name, email=email, password=password, physiotherapist_id=physiotherapist_id
    )
    return database.finish_sign_up(attempt, issued[1])


@pytest.fixture
def people():
    """One main admin, two physiotherapists and one patient for each of them."""
    admin = database.create_main_admin("boss", PASSWORD)
    result = {"admin": database.get_user_by_id(admin)}
    for n in ("1", "2"):
        database.register_person(role="physiotherapist", username=f"physio{n}", full_name=f"Physio {n}",
                                 email=f"physio{n}@example.com", registered_by=admin)
        physio = database.get_user_by_id(sign_up(f"physio{n}", f"physio{n}@example.com"))
        patient = database.get_user_by_id(
            patient_sign_up(f"mr/100{n}", f"Patient <{n}>", f"patient{n}@example.com", physio["physiotherapist_id"])
        )
        result |= {f"physio{n}": physio, f"patient{n}": patient}
    return result


@pytest.fixture
def video_bytes(tmp_path):
    path = tmp_path / "sample.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
    assert writer.isOpened()
    for _ in range(10):
        writer.write(np.zeros((48, 64, 3), dtype=np.uint8))
    writer.release()
    return path.read_bytes()
