"""Pre-registration, Sign Up, sign-in, password reset and sessions, without the pages."""

import sqlite3

import pytest

import config
from backend import database
from backend.passwords import password_problem
from tests.conftest import PASSWORD, patient_sign_up, sign_up

OTHER = PASSWORD[::-1] + "x"
PAST = "2000-01-01 00:00:00"


def sql(statement):
    conn = sqlite3.connect(config.DB_PATH)
    with conn:
        rows = conn.execute(statement).fetchall()
    conn.close()
    return rows


def wrong(code):
    return "000000" if code != "000000" else "111111"


def add(people, **changes):
    details = dict(role="physiotherapist", username="newbie", full_name="New Physio", email="new@example.com",
                   registered_by=people["admin"]["id"])
    return database.register_person(**(details | changes))


def begin(people, **changes):
    details = dict(mr_number="2001", full_name="New Patient", email="new@example.com", password=PASSWORD,
                   physiotherapist_id=people["physio1"]["physiotherapist_id"])
    return database.start_patient_sign_up(**(details | changes))


def test_patient_signs_up_without_the_admin(people):
    attempt, (to, code) = begin(people, email="NEW@example.com")
    assert to == "new@example.com"
    assert database.get_user_by_username("2001") is None  # nothing exists before the code
    user = database.get_user_by_id(database.finish_sign_up(attempt, code))
    assert (user["role"], user["mr_number"], user["full_name"]) == ("patient", "2001", "New Patient")
    assert user["assigned_physio_name"] == "Physio 1" and user["email_verified_at"]
    mine = database.get_patients_for_physio(people["physio1"]["physiotherapist_id"])
    other = database.get_patients_for_physio(people["physio2"]["physiotherapist_id"])
    assert "2001" in {p["mr_number"] for p in mine} and "2001" not in {p["mr_number"] for p in other}
    assert database.authenticate_user("2001", PASSWORD)[0]


def test_used_details_send_nothing_and_change_nothing(people):
    assert begin(people, mr_number="mr/1001")[1] is None
    assert begin(people, email="patient1@example.com")[1] is None
    assert begin(people, mr_number="physio1")[1] is None
    assert database.authenticate_user("mr/1001", PASSWORD)[0]["email"] == "patient1@example.com"


def test_unfinished_sign_up_does_not_block_the_real_patient(people):
    stranger, (_, stranger_code) = begin(people, email="stranger@example.com")
    assert patient_sign_up("2001", "Real", "real@example.com", people["physio2"]["physiotherapist_id"])
    with pytest.raises(database.DatabaseError):
        database.finish_sign_up(stranger, stranger_code)
    assert database.get_user_by_username("2001")["email"] == "real@example.com"


def test_patient_details_are_checked(people):
    database.set_user_active(people["physio2"]["id"], False, people["admin"]["id"])
    for changes in (
        {"mr_number": "a b"}, {"mr_number": ""}, {"full_name": " "}, {"email": "nonsense"}, {"password": "short"},
        {"physiotherapist_id": None}, {"physiotherapist_id": people["physio2"]["physiotherapist_id"]},
    ):
        with pytest.raises(database.DatabaseError):
            begin(people, **changes)
    assert list(database.get_active_physiotherapists().values()) == ["Physio 1"]


def test_physiotherapist_who_left_meanwhile_is_not_assigned(people):
    attempt, (_, code) = begin(people)
    database.set_user_active(people["physio1"]["id"], False, people["admin"]["id"])
    user = database.get_user_by_id(database.finish_sign_up(attempt, code))
    assert user["assigned_physio_id"] is None


def test_only_staff_added_by_the_admin_can_become_staff(people):
    assert database.start_sign_up("newbie", "new@example.com", PASSWORD)[1] is None
    add(people)
    assert database.get_system_counts()["waiting"] == 1
    assert database.start_sign_up("newbie", "other@example.com", PASSWORD)[1] is None
    assert begin(people, mr_number="newbie", email="x@example.com")[1] is None
    user = database.get_user_by_id(sign_up("newbie", "NEW@example.com"))
    assert (user["role"], user["label"]) == ("physiotherapist", "New Physio")
    assert database.get_registrations() == []


def test_sign_up_codes_expire_run_out_and_belong_to_one_browser(people):
    attempt, (_, code) = begin(people)
    other_attempt, (_, other_code) = begin(people)
    assert code == other_code or database.finish_sign_up(other_attempt, code) is None
    for _ in range(config.MAX_CODE_TRIES):
        assert database.finish_sign_up(attempt, wrong(code)) is None
    assert database.finish_sign_up(attempt, code) is None
    _, code = database.resend_code(attempt, "sign_up")
    sql(f"UPDATE email_codes SET expires_at = '{PAST}'")
    assert database.finish_sign_up(attempt, code) is None
    _, code = database.resend_code(attempt, "sign_up")
    assert database.finish_sign_up(attempt, code)
    assert database.authenticate_user("2001", PASSWORD)[0]


def test_hourly_code_limits(people, monkeypatch):
    sent = [begin(people, mr_number=f"30{n}")[1] for n in range(7)]  # another MR number does not help
    assert [bool(s) for s in sent] == [True] * config.MAX_CODES_PER_HOUR + [False] * 2
    assert begin(people, email="someone.else@example.com")[1]
    add(people, email="staff@example.com")
    sent = [database.start_sign_up("newbie", "staff@example.com", PASSWORD)[1] for _ in range(7)]
    assert [bool(s) for s in sent] == [True] * config.MAX_CODES_PER_HOUR + [False] * 2
    monkeypatch.setattr(config, "MAX_PATIENT_SIGN_UP_CODES_PER_HOUR", 1)
    assert begin(people, email="third@example.com")[1] is None


def test_correcting_a_registration_cancels_old_codes(people):
    add(people)
    attempt, (_, code) = database.start_sign_up("newbie", "new@example.com", PASSWORD)
    person = database.get_registrations()[0]
    database.update_registration(person["id"], full_name="Right Name", email="right@example.com",
                                 changed_by=people["admin"]["id"])
    assert database.finish_sign_up(attempt, code) is None
    assert sign_up("newbie", "right@example.com")


def test_registration_details_are_checked(people):
    for changes in (
        {"email": "nonsense"}, {"email": "patient1@example.com"}, {"username": "physio1"}, {"username": "a b"},
        {"username": "1234"}, {"full_name": " "}, {"role": "patient"},
        {"registered_by": people["physio1"]["id"]}, {"registered_by": people["patient1"]["id"]},
    ):
        with pytest.raises(database.DatabaseError):
            add(people, **changes)
    assert database.get_registrations() == []


def test_only_the_main_admin_manages_admins(people):
    add(people, role="admin", username="helper", full_name="Clinic Helper", email="helper@example.com")
    helper = sign_up("helper", "helper@example.com")
    assert database.get_user_by_id(helper)["label"] == "Clinic Helper"
    add(people, registered_by=helper)
    with pytest.raises(database.DatabaseError):
        add(people, role="admin", username="third", email="third@example.com", registered_by=helper)
    with pytest.raises(database.DatabaseError):
        database.set_user_active(people["admin"]["id"], False, helper)
    with pytest.raises(database.DatabaseError):
        database.create_main_admin("second", PASSWORD)
    database.set_user_active(helper, False, people["admin"]["id"])


def test_password_reset(people):
    uid = people["physio1"]["id"]
    session, _ = database.create_login_session(uid, False)
    assert database.start_password_reset("physio1", "wrong@example.com")[1] is None
    assert database.start_password_reset("boss", "")[1] is None
    attempt, (_, code) = database.start_password_reset("physio1", "physio1@example.com")
    assert not database.finish_password_reset(attempt, wrong(code), OTHER)
    assert database.finish_password_reset(attempt, code, OTHER)
    assert not database.finish_password_reset(attempt, code, OTHER)
    assert database.get_session_user(session) is None
    assert database.authenticate_user("physio1", PASSWORD)[0] is None
    assert database.authenticate_user("physio1", OTHER)[0]


def test_a_reset_code_dies_when_the_email_changes(people):
    uid = people["physio1"]["id"]
    attempt, (_, code) = database.start_password_reset("physio1", "physio1@example.com")
    database.set_email_from_script(uid, "fresh@example.com")
    assert not database.finish_password_reset(attempt, code, OTHER)
    assert database.start_password_reset("physio1", "fresh@example.com")[1]


def test_email_change_needs_password_and_code(people):
    uid = people["patient1"]["id"]
    with pytest.raises(database.DatabaseError):
        database.start_email_change(uid, "wrong", "fresh@example.com")
    attempt, (to, code) = database.start_email_change(uid, PASSWORD, "fresh@example.com")
    assert to == "fresh@example.com"
    assert database.finish_email_change(uid, attempt, wrong(code)) is None
    assert database.get_user_by_id(uid)["email"] == "patient1@example.com"
    assert database.finish_email_change(uid, attempt, code) == "patient1@example.com"
    assert database.get_user_by_id(uid)["email"] == "fresh@example.com"


def test_lock_after_wrong_passwords(people):
    for _ in range(config.MAX_FAILED_SIGN_INS):
        assert database.authenticate_user("physio1", "wrong")[0] is None
    assert database.authenticate_user("physio1", PASSWORD)[0] is None
    assert database.authenticate_user("physio2", PASSWORD)[0]
    sql(f"UPDATE users SET locked_until = '{PAST}' WHERE locked_until IS NOT NULL")
    assert database.authenticate_user("physio1", PASSWORD)[0]


def test_changing_the_password_keeps_only_this_browser(people):
    uid = people["patient1"]["id"]
    here, _ = database.create_login_session(uid, True)
    elsewhere, _ = database.create_login_session(uid, True)
    database.change_own_password(uid, PASSWORD, OTHER, here)
    assert database.get_session_user(here) and database.get_session_user(elsewhere) is None


def test_ticket_works_once_and_keys_are_not_stored(people):
    session, ticket = database.create_login_session(people["patient1"]["id"], True)
    token, max_age = database.redeem_ticket(ticket)
    assert max_age == 30 * 86400
    assert database.redeem_ticket(ticket) is None
    assert database.find_login_session(token) == session
    assert token.encode() not in config.DB_PATH.read_bytes()
    database.end_login_session(session)
    assert database.find_login_session(token) is None


def test_idle_rules_differ_for_ticked_patients(people):
    ticked, _ = database.create_login_session(people["patient1"]["id"], True)
    unticked, _ = database.create_login_session(people["patient1"]["id"], False)
    staff, ticket = database.create_login_session(people["physio1"]["id"], True)
    assert database.redeem_ticket(ticket)[1] is None  # the tick box is ignored for staff
    sql("UPDATE login_sessions SET last_seen = datetime('now', 'localtime', '-31 minutes')")
    assert database.get_session_user(ticked)
    assert database.get_session_user(unticked) is None and database.get_session_user(staff) is None


def test_deactivation_signs_out_and_blocks(people):
    uid = people["physio1"]["id"]
    session, _ = database.create_login_session(uid, False)
    database.set_user_active(uid, False, people["admin"]["id"])
    assert database.get_session_user(session) is None
    assert "deactivated" in database.authenticate_user("physio1", PASSWORD)[1]
    assert database.start_password_reset("physio1", "physio1@example.com")[1] is None


def test_main_admin_recovery(people):
    assert database.recover_main_admin(OTHER) == "boss"
    assert database.authenticate_user("boss", OTHER)[0]


def test_nothing_secret_or_named_in_the_log(people):
    raw = config.DB_PATH.read_bytes()
    assert PASSWORD.encode() not in raw
    labels = {a["user_label"] for a in database.get_recent_activity(100)}
    assert "MR/1001" in labels and not any("Patient <" in label for label in labels)


@pytest.mark.parametrize("bad", ["short", "password123", "1234567890", "aaaaaaaaaaaa", "Qwertyuiop1!", "MyPhysio1word"])
def test_weak_passwords_are_refused(bad):
    assert password_problem(bad, "physio1", "x@example.com")


def test_good_password_needs_no_symbols():
    assert password_problem("river lamp orange cloud", "physio1") is None


def test_old_database_is_upgraded(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password_hash TEXT NOT NULL, role TEXT NOT NULL, is_active INTEGER NOT NULL DEFAULT 1,
            must_change_password INTEGER NOT NULL DEFAULT 1 CHECK (must_change_password IN (0, 1)),
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE patient_profiles (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL UNIQUE
            REFERENCES users(id), patient_code TEXT NOT NULL UNIQUE COLLATE NOCASE,
            created_by INTEGER NOT NULL REFERENCES users(id), created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        INSERT INTO users VALUES (1, 'boss', 'h', 'admin', 1, 0, 'x', 'x'), (2, 'GG-1', 'h', 'patient', 1, 0, 'x', 'x');
        INSERT INTO patient_profiles VALUES (1, 2, 'GG-1', 1, 'x', 'x');
        """
    )
    conn.close()
    monkeypatch.setattr(config, "DB_PATH", path)
    database.init_database()
    database.init_database()
    assert database.get_main_admin()["username"] == "boss"
    assert database.get_user_by_username("gg-1")["mr_number"] == "GG-1"


def test_code_table_of_the_previous_version_is_renewed(tmp_path, monkeypatch):
    path = tmp_path / "previous.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE email_codes (id INTEGER PRIMARY KEY, created_at TEXT)")
    conn.close()
    monkeypatch.setattr(config, "DB_PATH", path)
    database.init_database()
    database.init_database()
    assert "sign_up_id" in {r[1] for r in sql("PRAGMA table_info(email_codes)")}
