"""SQLite database layer for GaitGuard. All SQL lives in this file.

A person is first pre-registered by an admin (table registrations). Only a correct
emailed code turns that into a real account (table users). Accounts are never
deleted, only deactivated, so clinical history is kept.
Times are stored as local time, "YYYY-MM-DD HH:MM:SS".
"""

from __future__ import annotations

import hashlib
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Any, Iterator

import config
from backend.passwords import hash_password, password_problem, verify_password

MR_NUMBER_RE = re.compile(r"[A-Z0-9][A-Z0-9/_-]{0,19}")
USERNAME_RE = re.compile(r"[a-z][a-z0-9._-]{2,29}")
EMAIL_RE = re.compile(r"[a-z0-9._%+-]{1,64}@[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,24}")


class DatabaseError(Exception):
    """A database problem with a message that is safe to show to the user."""


# --------------------------------------------------------- connection, tables


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    """Open the database; commit on success, undo everything on error."""
    conn = None
    try:
        config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(config.DB_PATH)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        yield conn
        conn.commit()
    except sqlite3.IntegrityError as exc:
        raise DatabaseError("This change conflicts with data that is already stored.") from exc
    except sqlite3.Error as exc:
        raise DatabaseError(f"The database could not be used: {exc}") from exc
    finally:
        if conn is not None:
            conn.close()  # closing without a commit discards unfinished changes


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('patient', 'physiotherapist', 'admin')),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    is_main_admin INTEGER NOT NULL DEFAULT 0,
    display_name TEXT,  -- used for admins; the other roles have a profile table
    email TEXT,
    email_verified_at TEXT,
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS patient_profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL UNIQUE REFERENCES users(id),
    mr_number TEXT NOT NULL UNIQUE COLLATE NOCASE,
    full_name TEXT NOT NULL DEFAULT '',
    created_by INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS physiotherapist_profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL UNIQUE REFERENCES users(id),
    display_name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- People an admin has added who have not finished Sign Up yet.
CREATE TABLE IF NOT EXISTS registrations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,  -- the MR number for patients
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    role TEXT NOT NULL CHECK (role IN ('patient', 'physiotherapist', 'admin')),
    full_name TEXT NOT NULL,
    physiotherapist_id INTEGER REFERENCES physiotherapist_profiles(id),
    registered_by INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK ((role = 'patient') = (physiotherapist_id IS NOT NULL))
);

-- Emailed 6-digit codes. attempt_id ties a code to the browser session that asked for it.
-- Patients register themselves. The details wait here until the emailed code is entered.
-- Nothing is unique, so an unfinished sign-up cannot block someone else's MR number.
CREATE TABLE IF NOT EXISTS patient_sign_ups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mr_number TEXT NOT NULL,
    full_name TEXT NOT NULL,
    physiotherapist_id INTEGER NOT NULL REFERENCES physiotherapist_profiles(id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS email_codes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    attempt_id TEXT NOT NULL,
    purpose TEXT NOT NULL CHECK (purpose IN ('sign_up', 'reset_password', 'change_email')),
    registration_id INTEGER REFERENCES registrations(id) ON DELETE CASCADE,  -- staff
    sign_up_id INTEGER REFERENCES patient_sign_ups(id) ON DELETE CASCADE,    -- patients
    user_id INTEGER REFERENCES users(id),
    email TEXT NOT NULL,
    code_hash TEXT NOT NULL,
    password_hash TEXT,  -- the password chosen at Sign Up, used once the code is correct
    wrong_tries INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    CHECK ((purpose = 'sign_up') = ((registration_id IS NULL) <> (sign_up_id IS NULL))),
    CHECK ((purpose = 'sign_up') = (user_id IS NULL))
);

-- Browsers that are signed in. Only hashes of the secret keys are stored.
CREATE TABLE IF NOT EXISTS login_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    ticket_hash TEXT,
    token_hash TEXT UNIQUE,
    stay_signed_in INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS assignments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id INTEGER NOT NULL REFERENCES patient_profiles(id),
    physiotherapist_id INTEGER NOT NULL REFERENCES physiotherapist_profiles(id),
    assigned_by INTEGER NOT NULL REFERENCES users(id),
    assigned_at TEXT NOT NULL,
    ended_at TEXT
);
-- Only one open assignment per patient; ended ones stay as history.
CREATE UNIQUE INDEX IF NOT EXISTS one_active_assignment
    ON assignments(patient_id) WHERE ended_at IS NULL;

CREATE TABLE IF NOT EXISTS videos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id INTEGER NOT NULL REFERENCES patient_profiles(id),
    uploaded_by INTEGER NOT NULL REFERENCES users(id),
    stored_name TEXT NOT NULL UNIQUE,
    format TEXT NOT NULL,
    size_bytes INTEGER NOT NULL CHECK (size_bytes > 0),
    duration_sec REAL,
    resolution TEXT,
    fps REAL,
    uploaded_at TEXT NOT NULL,
    UNIQUE (id, patient_id)
);

CREATE TABLE IF NOT EXISTS assessment_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id INTEGER NOT NULL REFERENCES patient_profiles(id),
    video_id INTEGER NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'awaiting_analysis'
        CHECK (status IN ('awaiting_analysis', 'completed', 'failed')),
    created_at TEXT NOT NULL,
    completed_at TEXT,
    CHECK ((status = 'completed') = (completed_at IS NOT NULL)),
    -- The video must belong to the same patient as the session.
    FOREIGN KEY (video_id, patient_id) REFERENCES videos(id, patient_id)
);

CREATE TABLE IF NOT EXISTS gait_measurements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES assessment_sessions(id),
    metric TEXT NOT NULL,
    side TEXT NOT NULL DEFAULT 'both' CHECK (side IN ('left', 'right', 'both')),
    value REAL,
    unit TEXT NOT NULL,
    method TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (session_id, metric, side),
    -- A value may be missing, but a stored value must say how it was measured.
    CHECK (value IS NULL OR method IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS physiotherapist_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES assessment_sessions(id),
    physiotherapist_id INTEGER NOT NULL REFERENCES physiotherapist_profiles(id),
    note TEXT NOT NULL CHECK (length(trim(note)) > 0),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES assessment_sessions(id),
    generated_by INTEGER NOT NULL REFERENCES users(id),
    file_name TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(id),
    role TEXT,
    action TEXT NOT NULL,
    target_type TEXT,
    target_id INTEGER,
    created_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS one_account_per_email ON users(email);
CREATE INDEX IF NOT EXISTS idx_videos_patient ON videos(patient_id);
CREATE INDEX IF NOT EXISTS idx_sessions_patient ON assessment_sessions(patient_id);
CREATE INDEX IF NOT EXISTS idx_notes_session ON physiotherapist_notes(session_id);
"""


def _upgrade_old_database(conn: sqlite3.Connection) -> None:
    """Change a database from the earlier version (temporary passwords) to the current tables."""

    def columns(table: str) -> set[str]:
        return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}

    users = columns("users")
    if not users or "is_main_admin" in users:
        return
    conn.execute("BEGIN IMMEDIATE")
    for name, definition in (
        ("email", "TEXT"),
        ("email_verified_at", "TEXT"),
        ("failed_attempts", "INTEGER NOT NULL DEFAULT 0"),
        ("locked_until", "TEXT"),
        ("display_name", "TEXT"),
        ("is_main_admin", "INTEGER NOT NULL DEFAULT 0"),
    ):
        if name not in users:
            conn.execute(f"ALTER TABLE users ADD COLUMN {name} {definition}")
    if "must_change_password" in users:
        conn.execute("ALTER TABLE users DROP COLUMN must_change_password")
    conn.execute(
        "UPDATE users SET is_main_admin = 1 WHERE id = (SELECT MIN(id) FROM users WHERE role = 'admin')"
    )
    conn.execute("ALTER TABLE patient_profiles RENAME COLUMN patient_code TO mr_number")
    conn.execute("ALTER TABLE patient_profiles ADD COLUMN full_name TEXT NOT NULL DEFAULT ''")
    conn.execute("DROP TABLE IF EXISTS login_codes")  # held only short-lived sign-in codes
    conn.commit()


def init_database() -> None:
    """Create any missing tables. Never adds users or sample data."""
    with get_connection() as conn:
        _upgrade_old_database(conn)
        code_columns = {r["name"] for r in conn.execute("PRAGMA table_info(email_codes)")}
        if code_columns and "sign_up_id" not in code_columns:
            conn.execute("DROP TABLE email_codes")  # holds only short-lived codes; recreated below
        conn.executescript(SCHEMA)


def list_tables() -> dict[str, int]:
    """Return every table name with its number of rows."""
    with get_connection() as conn:
        names = [
            r["name"]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        return {n: conn.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0] for n in names}


def _now(**offset: int) -> str:
    """Return the current time, optionally moved, e.g. _now(minutes=5)."""
    return (datetime.now() + timedelta(**offset)).strftime("%Y-%m-%d %H:%M:%S")


# ---------------------------------------------------------------- audit log


def _audit(
    conn: sqlite3.Connection,
    user_id: int | None,
    action: str,
    target_type: str | None = None,
    target_id: int | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO audit_log (user_id, role, action, target_type, target_id, created_at)
        VALUES (?, (SELECT role FROM users WHERE id = ?), ?, ?, ?, ?)
        """,
        (user_id, user_id, action, target_type, target_id, _now()),
    )


def log_audit(
    user_id: int | None, action: str, target_type: str | None = None, target_id: int | None = None
) -> None:
    """Record an event such as a sign-in or sign-out."""
    with get_connection() as conn:
        _audit(conn, user_id, action, target_type, target_id)


def get_recent_activity(limit: int = 20, user_id: int | None = None) -> list[dict[str, Any]]:
    """Return the newest audit entries, optionally only those of one user."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT a.*, COALESCE(ph.display_name, u.username, 'n/a') AS user_label
            FROM audit_log a
            LEFT JOIN users u ON u.id = a.user_id
            LEFT JOIN physiotherapist_profiles ph ON ph.user_id = u.id
            WHERE ? IS NULL OR a.user_id = ?
            ORDER BY a.id DESC LIMIT ?
            """,
            (user_id, user_id, limit),
        ).fetchall()
    return [dict(r) for r in rows]


# ------------------------------------------------------------------- users

# "label" is the name the pages show. Patients are never listed by name in the activity log.
_USER_SELECT = """
    SELECT u.id, u.username, u.role, u.is_active, u.is_main_admin, u.created_at,
           u.email, u.email_verified_at,
           p.id AS patient_id, p.mr_number, p.full_name,
           ph.id AS physiotherapist_id,
           COALESCE(ph.display_name, u.display_name) AS display_name,
           COALESCE(ph.display_name, NULLIF(p.full_name, ''), u.display_name, u.username) AS label,
           a.physiotherapist_id AS assigned_physio_id, aph.display_name AS assigned_physio_name
    FROM users u
    LEFT JOIN patient_profiles p ON p.user_id = u.id
    LEFT JOIN physiotherapist_profiles ph ON ph.user_id = u.id
    LEFT JOIN assignments a ON a.patient_id = p.id AND a.ended_at IS NULL
    LEFT JOIN physiotherapist_profiles aph ON aph.id = a.physiotherapist_id
"""

_DUMMY_HASH = hash_password("unused")


def get_user_by_id(user_id: int) -> dict[str, Any] | None:
    """Return one user without the password hash."""
    with get_connection() as conn:
        row = conn.execute(_USER_SELECT + " WHERE u.id = ?", (user_id,)).fetchone()
    return dict(row) if row else None


def get_user_by_username(username: str) -> dict[str, Any] | None:
    """Return one user by username or MR number, without the password hash."""
    with get_connection() as conn:
        row = conn.execute(_USER_SELECT + " WHERE u.username = ?", (username.strip(),)).fetchone()
    return dict(row) if row else None


def get_all_users() -> list[dict[str, Any]]:
    """Return all users without password hashes."""
    with get_connection() as conn:
        rows = conn.execute(_USER_SELECT + " ORDER BY u.role, u.username").fetchall()
    return [dict(r) for r in rows]


def get_main_admin() -> dict[str, Any] | None:
    """Return the first administrator, or None if there is none yet."""
    with get_connection() as conn:
        row = conn.execute(_USER_SELECT + " WHERE u.is_main_admin = 1").fetchone()
    return dict(row) if row else None


def _require_role(conn: sqlite3.Connection, user_id: int, *roles: str) -> sqlite3.Row:
    """Stop unless this active user has one of the given roles."""
    row = conn.execute("SELECT * FROM users WHERE id = ? AND is_active = 1", (user_id,)).fetchone()
    if row is None or row["role"] not in roles:
        raise DatabaseError("You are not allowed to do this.")
    return row


def _check_new_password(password: str, *own_details: str | None) -> None:
    problem = password_problem(password, *own_details)
    if problem:
        raise DatabaseError(problem)


def _clean_username(username: str) -> str:
    username = username.strip().lower()
    if not USERNAME_RE.fullmatch(username):
        raise DatabaseError(
            "The username needs 3 to 30 characters, must start with a letter, and may contain "
            "letters, digits, dots, dashes or underscores."
        )
    return username


def _clean_mr_number(mr_number: str) -> str:
    mr_number = mr_number.strip().upper()
    if not MR_NUMBER_RE.fullmatch(mr_number):
        raise DatabaseError(
            "The MR number needs 1 to 20 characters: letters, digits, slash, dash or underscore."
        )
    return mr_number


def _clean_name(name: str) -> str:
    name = " ".join(name.split())
    if not name or len(name) > 80:
        raise DatabaseError("The name needs 1 to 80 characters.")
    return name


def _clean_email(
    conn: sqlite3.Connection, email: str, *, user_id: int | None = None, registration_id: int | None = None
) -> str:
    """Accept a well-formed, unused address. An emailed code later proves that it is real."""
    email = email.strip().lower()
    if not EMAIL_RE.fullmatch(email) or ".." in email:
        raise DatabaseError("Please enter a valid email address.")
    if conn.execute(
        """
        SELECT 1 FROM users WHERE email = :email AND id IS NOT :user
        UNION ALL SELECT 1 FROM registrations WHERE email = :email AND id IS NOT :registration
        """,
        {"email": email, "user": user_id, "registration": registration_id},
    ).fetchone():
        raise DatabaseError("This email address is already used by someone else.")
    return email


def create_main_admin(username: str, password: str) -> int:
    """Create the first administrator. Only scripts/create_admin.py uses this."""
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM users WHERE is_main_admin = 1").fetchone():
            raise DatabaseError("The main administrator already exists. Add other admins in the app.")
        username = _clean_username(username)
        _check_new_password(password, username)
        now = _now()
        user_id = conn.execute(
            """
            INSERT INTO users (username, password_hash, role, is_main_admin, created_at, updated_at)
            VALUES (?, ?, 'admin', 1, ?, ?)
            """,
            (username, hash_password(password), now, now),
        ).lastrowid
        _audit(conn, user_id, "Main administrator created", "user", user_id)
    return user_id


def update_name(user_id: int, name: str, changed_by: int) -> None:
    """Change the name of a patient or physiotherapist."""
    name = _clean_name(name)
    with get_connection() as conn:
        _require_role(conn, changed_by, "admin")
        for table, column in (("physiotherapist_profiles", "display_name"), ("patient_profiles", "full_name")):
            conn.execute(
                f"UPDATE {table} SET {column} = ?, updated_at = ? WHERE user_id = ?", (name, _now(), user_id)
            )
        _audit(conn, changed_by, "Name changed", "user", user_id)


def set_user_active(user_id: int, is_active: bool, changed_by: int) -> None:
    """Activate or deactivate an account. Deactivating signs the person out everywhere."""
    if user_id == changed_by:
        raise DatabaseError("You cannot change the status of your own account.")
    with get_connection() as conn:
        admin = _require_role(conn, changed_by, "admin")
        target = conn.execute("SELECT role FROM users WHERE id = ?", (user_id,)).fetchone()
        if target is None or (target["role"] == "admin" and not admin["is_main_admin"]):
            raise DatabaseError("Only the main administrator can change another administrator.")
        conn.execute(
            "UPDATE users SET is_active = ?, updated_at = ? WHERE id = ?",
            (int(is_active), _now(), user_id),
        )
        if not is_active:
            conn.execute("DELETE FROM login_sessions WHERE user_id = ?", (user_id,))
        _audit(conn, changed_by, "Account activated" if is_active else "Account deactivated", "user", user_id)


# ----------------------------------------------------------- pre-registration


def _clean_registration(
    conn: sqlite3.Connection, full_name: str, email: str, registration_id: int | None = None
) -> tuple[str, str]:
    return _clean_name(full_name), _clean_email(conn, email, registration_id=registration_id)


def register_person(
    *, role: str, username: str, full_name: str, email: str, registered_by: int
) -> str:
    """Add a staff member who may then use Sign Up. Return the stored username."""
    if role not in ("physiotherapist", "admin"):
        raise DatabaseError("Patients register themselves with Sign Up.")
    username = _clean_username(username)
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        admin = _require_role(conn, registered_by, "admin")
        if role == "admin" and not admin["is_main_admin"]:
            raise DatabaseError("Only the main administrator can add other administrators.")
        full_name, email = _clean_registration(conn, full_name, email)
        if conn.execute(
            "SELECT 1 FROM users WHERE username = :u UNION ALL SELECT 1 FROM registrations WHERE username = :u",
            {"u": username},
        ).fetchone():
            raise DatabaseError(f"'{username}' is already in use.")
        now = _now()
        registration_id = conn.execute(
            """
            INSERT INTO registrations (username, email, role, full_name, registered_by, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (username, email, role, full_name, registered_by, now, now),
        ).lastrowid
        _audit(conn, registered_by, f"Pre-registered a {config.ROLE_LABELS[role].lower()}",
               "registration", registration_id)
    return username


def get_registrations() -> list[dict[str, Any]]:
    """Return the staff who are waiting for sign-up."""
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM registrations ORDER BY id DESC").fetchall()
    return [dict(r) for r in rows]


def _changeable_registration(conn: sqlite3.Connection, registration_id: int, changed_by: int) -> sqlite3.Row:
    admin = _require_role(conn, changed_by, "admin")
    row = conn.execute("SELECT * FROM registrations WHERE id = ?", (registration_id,)).fetchone()
    if row is None:
        raise DatabaseError("This person has already signed up or was removed.")
    if row["role"] == "admin" and not admin["is_main_admin"]:
        raise DatabaseError("Only the main administrator can change another administrator.")
    return row


def update_registration(
    registration_id: int, *, full_name: str, email: str, changed_by: int
) -> None:
    """Correct the details of someone who has not signed up yet. Codes already sent stop working."""
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        _changeable_registration(conn, registration_id, changed_by)
        full_name, email = _clean_registration(conn, full_name, email, registration_id)
        conn.execute(
            "UPDATE registrations SET full_name = ?, email = ?, updated_at = ? WHERE id = ?",
            (full_name, email, _now(), registration_id),
        )
        conn.execute("UPDATE email_codes SET used_at = ? WHERE registration_id = ? AND used_at IS NULL",
                     (_now(), registration_id))
        _audit(conn, changed_by, "Pre-registration corrected", "registration", registration_id)


def delete_registration(registration_id: int, changed_by: int) -> None:
    """Remove someone who was added by mistake and never signed up."""
    with get_connection() as conn:
        _changeable_registration(conn, registration_id, changed_by)
        conn.execute("DELETE FROM registrations WHERE id = ?", (registration_id,))
        _audit(conn, changed_by, "Pre-registration removed", "registration", registration_id)


# --------------------------------------------------------------- emailed codes


def _issue_code(
    conn: sqlite3.Connection, attempt_id: str, purpose: str, email: str, *,
    registration_id: int | None = None, sign_up_id: int | None = None, user_id: int | None = None,
    password_hash: str | None = None,
) -> tuple[str, str] | None:
    """Store a new code and return (email, code), or None if the hourly limit is reached."""
    conn.execute("DELETE FROM email_codes WHERE created_at < ?", (_now(days=-1),))
    hour_ago = _now(hours=-1)
    if sign_up_id is not None:  # anyone can start one, so count per address and in total
        recent, total = conn.execute(
            """
            SELECT COALESCE(SUM(email = ?), 0), COUNT(*) FROM email_codes
            WHERE created_at > ? AND sign_up_id IS NOT NULL
            """,
            (email, hour_ago),
        ).fetchone()
        if total >= config.MAX_PATIENT_SIGN_UP_CODES_PER_HOUR:
            return None
    else:
        recent = conn.execute(
            """
            SELECT COUNT(*) FROM email_codes
            WHERE created_at > ? AND registration_id IS ? AND user_id IS ? AND sign_up_id IS NULL
            """,
            (hour_ago, registration_id, user_id),
        ).fetchone()[0]
    if recent >= config.MAX_CODES_PER_HOUR:
        return None
    code = f"{secrets.randbelow(1_000_000):06d}"
    conn.execute(
        """
        INSERT INTO email_codes (attempt_id, purpose, registration_id, sign_up_id, user_id, email, code_hash,
                                 password_hash, created_at, expires_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (attempt_id, purpose, registration_id, sign_up_id, user_id, email, hash_password(code), password_hash,
         _now(), _now(minutes=config.CODE_VALID_MINUTES)),
    )
    return email, code


def _latest_code(conn: sqlite3.Connection, attempt_id: str, purpose: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM email_codes WHERE attempt_id = ? AND purpose = ? ORDER BY id DESC LIMIT 1",
        (attempt_id, purpose),
    ).fetchone()


def _use_code(conn: sqlite3.Connection, attempt_id: str, purpose: str, code: str) -> sqlite3.Row | None:
    """Return the stored row and mark it used if the code is right; count a wrong try otherwise."""
    row = _latest_code(conn, attempt_id, purpose)
    usable = (
        row is not None
        and row["used_at"] is None
        and row["expires_at"] > _now()
        and row["wrong_tries"] < config.MAX_CODE_TRIES
    )
    valid = verify_password(code.strip(), row["code_hash"] if usable else _DUMMY_HASH)
    if not usable:
        return None
    if not valid:
        conn.execute("UPDATE email_codes SET wrong_tries = wrong_tries + 1 WHERE id = ?", (row["id"],))
        return None
    conn.execute("UPDATE email_codes SET used_at = ? WHERE id = ?", (_now(), row["id"]))
    return row


def cancel_codes(attempt_id: str) -> None:
    """Make every code of an abandoned request useless."""
    with get_connection() as conn:
        conn.execute("UPDATE email_codes SET used_at = ? WHERE attempt_id = ? AND used_at IS NULL", (_now(), attempt_id))


def resend_code(attempt_id: str, purpose: str) -> tuple[str, str] | None:
    """Create another code for the same request. None means there is nothing to send."""
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = _latest_code(conn, attempt_id, purpose)
        if row is None or row["used_at"] is not None:
            hash_password("same work as a real code")
            return None
        return _issue_code(conn, attempt_id, purpose, row["email"], registration_id=row["registration_id"],
                           sign_up_id=row["sign_up_id"], user_id=row["user_id"], password_hash=row["password_hash"])


def start_patient_sign_up(
    *, mr_number: str, full_name: str, email: str, password: str, physiotherapist_id: int | None
) -> tuple[str, tuple[str, str] | None]:
    """Begin a patient's own Sign Up. Return an attempt id and, if the details are free, (email, code).

    Pages must show the same message in both cases, so nobody can find out who is a patient.
    """
    mr_number, full_name, email = _clean_mr_number(mr_number), _clean_name(full_name), email.strip().lower()
    if not EMAIL_RE.fullmatch(email) or ".." in email:
        raise DatabaseError("Please enter a valid email address.")
    _check_new_password(password, mr_number, email)
    attempt_id, password_hash = secrets.token_urlsafe(24), hash_password(password)
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if not _is_active_physio(conn, physiotherapist_id):
            raise DatabaseError("Please choose your physiotherapist.")
        conn.execute("DELETE FROM patient_sign_ups WHERE created_at < ?", (_now(days=-1),))
        if _is_taken(conn, mr_number, email):
            hash_password("same work as a real code")
            return attempt_id, None
        sign_up_id = conn.execute(
            "INSERT INTO patient_sign_ups (mr_number, full_name, physiotherapist_id, created_at) VALUES (?, ?, ?, ?)",
            (mr_number, full_name, physiotherapist_id, _now()),
        ).lastrowid
        return attempt_id, _issue_code(conn, attempt_id, "sign_up", email, sign_up_id=sign_up_id,
                                       password_hash=password_hash)


def _is_taken(conn: sqlite3.Connection, username: str, email: str) -> bool:
    return conn.execute(
        """
        SELECT 1 FROM users WHERE username = :u OR email = :e
        UNION ALL SELECT 1 FROM registrations WHERE username = :u OR email = :e
        """,
        {"u": username, "e": email},
    ).fetchone() is not None


def _create_patient(conn: sqlite3.Connection, used: sqlite3.Row) -> int:
    """Create the account of a patient whose email is now verified."""
    person = conn.execute("SELECT * FROM patient_sign_ups WHERE id = ?", (used["sign_up_id"],)).fetchone()
    if _is_taken(conn, person["mr_number"], used["email"]):  # someone else finished first
        raise DatabaseError("An account with these details already exists. Please contact the clinic.")
    now = _now()
    user_id = conn.execute(
        """
        INSERT INTO users (username, password_hash, role, email, email_verified_at, created_at, updated_at)
        VALUES (?, ?, 'patient', ?, ?, ?, ?)
        """,
        (person["mr_number"], used["password_hash"], used["email"], now, now, now),
    ).lastrowid
    patient_id = conn.execute(
        """
        INSERT INTO patient_profiles (user_id, mr_number, full_name, created_by, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (user_id, person["mr_number"], person["full_name"], user_id, now, now),
    ).lastrowid
    # If the physiotherapist has left meanwhile, the admin sees the patient as unassigned.
    if _is_active_physio(conn, person["physiotherapist_id"]):
        _assign(conn, patient_id, person["physiotherapist_id"], user_id)
    conn.execute("DELETE FROM patient_sign_ups WHERE id = ?", (person["id"],))
    _audit(conn, user_id, "Signed up and verified email", "user", user_id)
    return user_id


def start_sign_up(username: str, email: str, password: str) -> tuple[str, tuple[str, str] | None]:
    """Begin Sign Up for staff added by the admin. Return an attempt id and, only if the details match, (email, code).

    Pages must show the same message in both cases, so nobody can find out who is registered.
    """
    username, email = username.strip(), email.strip().lower()
    _check_new_password(password, username, email)
    attempt_id, password_hash = secrets.token_urlsafe(24), hash_password(password)
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT id, email FROM registrations WHERE username = ? AND email = ?", (username, email)
        ).fetchone()
        if row is None:
            hash_password("same work as a real code")
            return attempt_id, None
        return attempt_id, _issue_code(conn, attempt_id, "sign_up", row["email"], registration_id=row["id"],
                                       password_hash=password_hash)


def finish_sign_up(attempt_id: str, code: str) -> int | None:
    """Create the account if the code is right and return the user id, otherwise None."""
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        used = _use_code(conn, attempt_id, "sign_up", code)
        if used is None:
            return None
        if used["sign_up_id"] is not None:
            return _create_patient(conn, used)
        person = conn.execute(
            "SELECT * FROM registrations WHERE id = ?", (used["registration_id"],)
        ).fetchone()
        now, role, name = _now(), person["role"], person["full_name"]
        user_id = conn.execute(
            """
            INSERT INTO users (username, password_hash, role, display_name, email, email_verified_at,
                               created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (person["username"], used["password_hash"], role, name if role == "admin" else None,
             person["email"], now, now, now),
        ).lastrowid
        if role == "physiotherapist":
            conn.execute(
                """
                INSERT INTO physiotherapist_profiles (user_id, display_name, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (user_id, name, now, now),
            )
        conn.execute("DELETE FROM registrations WHERE id = ?", (person["id"],))
        _audit(conn, user_id, "Signed up and verified email", "user", user_id)
    return user_id


def start_password_reset(username: str, email: str) -> tuple[str, tuple[str, str] | None]:
    """Begin a password reset. Works like start_sign_up. The main admin uses a script instead."""
    attempt_id = secrets.token_urlsafe(24)
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            """
            SELECT id, email FROM users
            WHERE username = ? AND email = ? AND is_active = 1 AND is_main_admin = 0
            """,
            (username.strip(), email.strip().lower()),
        ).fetchone()
        if row is None:
            hash_password("same work as a real code")
            return attempt_id, None
        _audit(conn, row["id"], "Password reset requested", "user", row["id"])
        return attempt_id, _issue_code(conn, attempt_id, "reset_password", row["email"], user_id=row["id"])


def finish_password_reset(attempt_id: str, code: str, new_password: str) -> bool:
    """Set the new password if the code is right. Signs the person out everywhere."""
    _check_new_password(new_password)
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = _latest_code(conn, attempt_id, "reset_password")
        if row is not None:
            user = conn.execute("SELECT username, email FROM users WHERE id = ?", (row["user_id"],)).fetchone()
            _check_new_password(new_password, user["username"], user["email"])
        used = _use_code(conn, attempt_id, "reset_password", code)
        if used is None or used["email"] != user["email"]:
            return False
        _set_password(conn, used["user_id"], new_password)
        conn.execute(
            """
            UPDATE users SET failed_attempts = 0, locked_until = NULL,
                   email_verified_at = COALESCE(email_verified_at, ?) WHERE id = ?
            """,
            (_now(), used["user_id"]),
        )
        _audit(conn, used["user_id"], "Password reset by email code", "user", used["user_id"])
    return True


def start_email_change(user_id: int, current_password: str, new_email: str) -> tuple[str, tuple[str, str]]:
    """Send a code to a new address. The old one stays until the code is entered."""
    attempt_id = secrets.token_urlsafe(24)
    _check_current_password(user_id, current_password)
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        new_email = _clean_email(conn, new_email, user_id=user_id)
        issued = _issue_code(conn, attempt_id, "change_email", new_email, user_id=user_id)
    if issued is None:
        raise DatabaseError(f"At most {config.MAX_CODES_PER_HOUR} codes are sent per hour. Try again later.")
    return attempt_id, issued


def finish_email_change(user_id: int, attempt_id: str, code: str) -> str | None:
    """Store the new address if the code is right. Return the old address ('' if none), else None."""
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        used = _use_code(conn, attempt_id, "change_email", code)
        if used is None or used["user_id"] != user_id:
            return None
        email = _clean_email(conn, used["email"], user_id=user_id)
        old = conn.execute("SELECT email FROM users WHERE id = ?", (user_id,)).fetchone()["email"]
        conn.execute(
            "UPDATE users SET email = ?, email_verified_at = ?, updated_at = ? WHERE id = ?",
            (email, _now(), _now(), user_id),
        )
        _audit(conn, user_id, "Email changed", "user", user_id)
    return old or ""


def set_email_from_script(user_id: int, email: str) -> None:
    """Replace a lost address (scripts/change_email.py). Forgot Password then verifies it."""
    with get_connection() as conn:
        email = _clean_email(conn, email, user_id=user_id)
        conn.execute(
            "UPDATE users SET email = ?, email_verified_at = NULL, updated_at = ? WHERE id = ?",
            (email, _now(), user_id),
        )
        conn.execute("DELETE FROM login_sessions WHERE user_id = ?", (user_id,))
        _audit(conn, None, "Email changed by script", "user", user_id)


# ------------------------------------------------------- passwords and sign-in


def _set_password(conn: sqlite3.Connection, user_id: int, password: str, keep_session: int | None = None) -> None:
    conn.execute(
        "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
        (hash_password(password), _now(), user_id),
    )
    conn.execute("DELETE FROM login_sessions WHERE user_id = ? AND id IS NOT ?", (user_id, keep_session))


def _check_current_password(user_id: int, password: str) -> None:
    """Confirm the password of a signed-in user. Wrong tries count towards the lock."""
    user = get_user_by_id(user_id)
    if user is None or authenticate_user(user["username"], password)[0] is None:
        raise DatabaseError("Your current password is not correct.")


def change_own_password(
    user_id: int, current_password: str, new_password: str, keep_session: int | None = None
) -> None:
    """Change a user's own password and sign out their other browsers."""
    _check_current_password(user_id, current_password)
    user = get_user_by_id(user_id)
    _check_new_password(new_password, user["username"], user["email"])
    if new_password == current_password:
        raise DatabaseError("The new password must be different from the current one.")
    with get_connection() as conn:
        _set_password(conn, user_id, new_password, keep_session)
        _audit(conn, user_id, "Password changed", "user", user_id)


def recover_main_admin(new_password: str) -> str:
    """Set a new password for the main admin (scripts/reset_admin_password.py)."""
    admin = get_main_admin()
    if admin is None:
        raise DatabaseError("There is no main administrator yet. Use scripts/create_admin.py.")
    _check_new_password(new_password, admin["username"])
    with get_connection() as conn:
        _set_password(conn, admin["id"], new_password)
        conn.execute(
            "UPDATE users SET failed_attempts = 0, locked_until = NULL, is_active = 1 WHERE id = ?", (admin["id"],)
        )
        _audit(conn, None, "Main administrator recovered by script", "user", admin["id"])
    return admin["username"]


def authenticate_user(username: str, password: str) -> tuple[dict[str, Any] | None, str]:
    """Check a username (or MR number) and password."""
    username = username.strip()
    if not username or not password:
        return None, "Please enter both your MR number or username and your password."
    refused = (
        "Incorrect MR number, username or password. If you have not signed up yet, please sign up first. "
        f"After {config.MAX_FAILED_SIGN_INS} wrong tries an account is locked for {config.LOCK_MINUTES} minutes."
    )
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")  # parallel guesses must be counted one by one
        row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        # Always do the slow check, so response time does not reveal which usernames exist.
        valid = verify_password(password, row["password_hash"] if row else _DUMMY_HASH)
        if row is None:
            _audit(conn, None, "Failed sign-in")
            return None, refused
        if row["locked_until"] is not None and row["locked_until"] > _now():
            return None, refused
        if not valid:
            failures = row["failed_attempts"] + 1
            locked = failures >= config.MAX_FAILED_SIGN_INS
            conn.execute(
                "UPDATE users SET failed_attempts = ?, locked_until = ? WHERE id = ?",
                (0 if locked else failures, _now(minutes=config.LOCK_MINUTES) if locked else None, row["id"]),
            )
            _audit(conn, row["id"], "Failed sign-in")
            if locked:
                _audit(conn, row["id"], "Account locked", "user", row["id"])
            return None, refused
        if not row["is_active"]:
            return None, "This account is deactivated. Please contact the clinic."
        conn.execute("UPDATE users SET failed_attempts = 0 WHERE id = ?", (row["id"],))
    return get_user_by_id(row["id"]), ""


# ------------------------------------------------------- signed-in browsers


def _key_hash(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()  # fast is fine: the keys are long and random


def create_login_session(user_id: int, stay_signed_in: bool) -> tuple[int, str]:
    """Remember a sign-in. Return its id and a one-time ticket for setting the browser cookie."""
    ticket = secrets.token_urlsafe(32)
    with get_connection() as conn:
        role = conn.execute("SELECT role FROM users WHERE id = ?", (user_id,)).fetchone()["role"]
        stay = stay_signed_in and role == "patient"  # clinic computers are often shared
        length = {"days": config.STAY_SIGNED_IN_DAYS} if stay else {"hours": config.MAX_SESSION_HOURS}
        conn.execute("DELETE FROM login_sessions WHERE expires_at < ?", (_now(),))
        session_id = conn.execute(
            """
            INSERT INTO login_sessions (user_id, ticket_hash, stay_signed_in, created_at, last_seen, expires_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_id, _key_hash(ticket), int(stay), _now(), _now(), _now(**length)),
        ).lastrowid
        _audit(conn, user_id, "Signed in")
    return session_id, ticket


def redeem_ticket(ticket: str) -> tuple[str, int | None] | None:
    """Swap a ticket (valid once, for 2 minutes) for the cookie key and its lifetime in seconds."""
    token = secrets.token_urlsafe(32)
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM login_sessions WHERE ticket_hash = ? AND created_at > ?",
            (_key_hash(ticket), _now(minutes=-2)),
        ).fetchone()
        if row is None:
            return None
        conn.execute(
            "UPDATE login_sessions SET ticket_hash = NULL, token_hash = ? WHERE id = ?",
            (_key_hash(token), row["id"]),
        )
    return token, config.STAY_SIGNED_IN_DAYS * 86400 if row["stay_signed_in"] else None


def find_login_session(token: str) -> int | None:
    """Return the session id that belongs to a cookie key."""
    with get_connection() as conn:
        row = conn.execute("SELECT id FROM login_sessions WHERE token_hash = ?", (_key_hash(token),)).fetchone()
    return row["id"] if row else None


def get_session_user(session_id: int, *, active: bool = True) -> dict[str, Any] | None:
    """Return the user of a session that is still valid. active=False only looks, without extending it."""
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT s.*, u.is_active FROM login_sessions s JOIN users u ON u.id = s.user_id
            WHERE s.id = ? AND s.expires_at > ?
            """,
            (session_id, _now()),
        ).fetchone()
        idle_limit = _now(minutes=-config.IDLE_LOGOUT_MINUTES)
        if row is None or not row["is_active"] or (not row["stay_signed_in"] and row["last_seen"] < idle_limit):
            conn.execute("DELETE FROM login_sessions WHERE id = ?", (session_id,))
            return None
        if active and row["last_seen"] < _now(minutes=-1):
            conn.execute("UPDATE login_sessions SET last_seen = ? WHERE id = ?", (_now(), session_id))
    return get_user_by_id(row["user_id"])


def end_login_session(session_id: int) -> None:
    """Sign out one browser. Its cookie stops working immediately."""
    with get_connection() as conn:
        row = conn.execute("SELECT user_id FROM login_sessions WHERE id = ?", (session_id,)).fetchone()
        if row is not None:
            conn.execute("DELETE FROM login_sessions WHERE id = ?", (session_id,))
            _audit(conn, row["user_id"], "Signed out")


# ------------------------------------------------------------- assignments


def _is_active_physio(conn: sqlite3.Connection, physiotherapist_id: int | None) -> bool:
    return (
        conn.execute(
            """
            SELECT 1 FROM physiotherapist_profiles ph JOIN users u ON u.id = ph.user_id
            WHERE ph.id = ? AND u.is_active = 1
            """,
            (physiotherapist_id,),
        ).fetchone()
        is not None
    )


def _assign(
    conn: sqlite3.Connection, patient_id: int, physiotherapist_id: int | None, assigned_by: int
) -> None:
    current = conn.execute(
        "SELECT physiotherapist_id FROM assignments WHERE patient_id = ? AND ended_at IS NULL",
        (patient_id,),
    ).fetchone()
    if (current["physiotherapist_id"] if current else None) == physiotherapist_id:
        return
    now = _now()
    conn.execute(
        "UPDATE assignments SET ended_at = ? WHERE patient_id = ? AND ended_at IS NULL",
        (now, patient_id),
    )
    if physiotherapist_id is None:
        _audit(conn, assigned_by, "Patient unassigned", "patient", patient_id)
        return
    if not _is_active_physio(conn, physiotherapist_id):
        raise DatabaseError("Please choose an active physiotherapist.")
    conn.execute(
        """
        INSERT INTO assignments (patient_id, physiotherapist_id, assigned_by, assigned_at)
        VALUES (?, ?, ?, ?)
        """,
        (patient_id, physiotherapist_id, assigned_by, now),
    )
    _audit(conn, assigned_by, "Patient assigned", "patient", patient_id)


def assign_patient(patient_id: int, physiotherapist_id: int | None, assigned_by: int) -> None:
    """Assign a patient to a physiotherapist, or to nobody with None. History is kept."""
    with get_connection() as conn:
        _require_role(conn, assigned_by, "admin")
        _assign(conn, patient_id, physiotherapist_id, assigned_by)


def _require_patient_access(conn: sqlite3.Connection, user_id: int, patient_id: int) -> None:
    """Allow only the patient or the currently assigned physiotherapist."""
    allowed = conn.execute(
        """
        SELECT 1 FROM users u
        WHERE u.id = :user AND u.is_active = 1 AND (
            EXISTS (SELECT 1 FROM patient_profiles p WHERE p.user_id = u.id AND p.id = :patient)
            OR EXISTS (
                SELECT 1 FROM physiotherapist_profiles ph
                JOIN assignments a ON a.physiotherapist_id = ph.id AND a.ended_at IS NULL
                WHERE ph.user_id = u.id AND a.patient_id = :patient
            )
        )
        """,
        {"user": user_id, "patient": patient_id},
    ).fetchone()
    if allowed is None:
        raise DatabaseError("You do not have access to this patient.")


def get_patients_for_physio(physiotherapist_id: int) -> list[dict[str, Any]]:
    """Return the active patients currently assigned to a physiotherapist."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT p.id AS patient_id, p.mr_number, p.full_name, a.assigned_at,
                   (SELECT COUNT(*) FROM videos v WHERE v.patient_id = p.id) AS total_videos,
                   (SELECT COUNT(*) FROM assessment_sessions s
                    WHERE s.patient_id = p.id AND s.status = 'completed') AS completed_sessions,
                   (SELECT MAX(s.created_at) FROM assessment_sessions s
                    WHERE s.patient_id = p.id) AS latest_session
            FROM assignments a
            JOIN patient_profiles p ON p.id = a.patient_id
            JOIN users u ON u.id = p.user_id
            WHERE a.physiotherapist_id = ? AND a.ended_at IS NULL AND u.is_active = 1
            ORDER BY p.mr_number
            """,
            (physiotherapist_id,),
        ).fetchall()
    return [dict(r) for r in rows]


# ----------------------------------------------------- videos and sessions


def create_video_with_session(
    *,
    patient_id: int,
    uploaded_by: int,
    stored_name: str,
    file_format: str,
    size_bytes: int,
    duration_sec: float | None,
    resolution: str | None,
    fps: float | None,
) -> int:
    """Store a video and open its assessment session; return the session id."""
    with get_connection() as conn:
        _require_patient_access(conn, uploaded_by, patient_id)
        now = _now()
        video_id = conn.execute(
            """
            INSERT INTO videos (patient_id, uploaded_by, stored_name, format, size_bytes,
                                duration_sec, resolution, fps, uploaded_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (patient_id, uploaded_by, stored_name, file_format.upper(), size_bytes,
             duration_sec, resolution, fps, now),
        ).lastrowid
        session_id = conn.execute(
            "INSERT INTO assessment_sessions (patient_id, video_id, created_at) VALUES (?, ?, ?)",
            (patient_id, video_id, now),
        ).lastrowid
        _audit(conn, uploaded_by, "Video uploaded", "session", session_id)
    return session_id


def get_patient_sessions(patient_id: int, viewer_id: int) -> list[dict[str, Any]]:
    """Return a patient's sessions, newest first, with video, measurements and notes."""
    with get_connection() as conn:
        _require_patient_access(conn, viewer_id, patient_id)
        sessions = [
            dict(r)
            for r in conn.execute(
                """
                SELECT s.*, v.stored_name, v.format, v.size_bytes, v.duration_sec,
                       v.resolution, v.fps, v.uploaded_at, u.role AS uploaded_by_role
                FROM assessment_sessions s
                JOIN videos v ON v.id = s.video_id
                JOIN users u ON u.id = v.uploaded_by
                WHERE s.patient_id = ?
                ORDER BY s.id DESC
                """,
                (patient_id,),
            )
        ]
        for session in sessions:
            session["measurements"] = {
                (r["metric"], r["side"]): dict(r)
                for r in conn.execute(
                    "SELECT metric, side, value, unit, method FROM gait_measurements WHERE session_id = ?",
                    (session["id"],),
                )
            }
            session["notes"] = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT n.note, n.created_at, ph.display_name AS author
                    FROM physiotherapist_notes n
                    JOIN physiotherapist_profiles ph ON ph.id = n.physiotherapist_id
                    WHERE n.session_id = ? ORDER BY n.id DESC
                    """,
                    (session["id"],),
                )
            ]
    return sessions


def save_measurements(session_id: int, measurements: list[dict[str, Any]]) -> None:
    """Store the results of the future analysis pipeline and complete the session.

    Each item needs metric, unit, value (None if not measurable) and method;
    side is 'left', 'right' or 'both' (default).
    """
    with get_connection() as conn:
        now = _now()
        updated = conn.execute(
            """
            UPDATE assessment_sessions SET status = 'completed', completed_at = ?
            WHERE id = ? AND status != 'completed'
            """,
            (now, session_id),
        ).rowcount
        if updated != 1:
            raise DatabaseError("This session does not exist or is already completed.")
        conn.executemany(
            """
            INSERT INTO gait_measurements (session_id, metric, side, value, unit, method, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (session_id, m["metric"], m.get("side", "both"), m["value"], m["unit"], m.get("method"), now)
                for m in measurements
            ],
        )
        _audit(conn, None, "Analysis completed", "session", session_id)


def _session_patient(conn: sqlite3.Connection, session_id: int) -> int:
    row = conn.execute(
        "SELECT patient_id FROM assessment_sessions WHERE id = ?", (session_id,)
    ).fetchone()
    if row is None:
        raise DatabaseError("This session does not exist.")
    return row["patient_id"]


def add_note(session_id: int, user_id: int, note: str) -> None:
    """Add a note by the assigned physiotherapist. Earlier notes are never overwritten."""
    if not note.strip():
        raise DatabaseError("The note is empty.")
    with get_connection() as conn:
        _require_role(conn, user_id, "physiotherapist")
        _require_patient_access(conn, user_id, _session_patient(conn, session_id))
        conn.execute(
            """
            INSERT INTO physiotherapist_notes (session_id, physiotherapist_id, note, created_at)
            VALUES (?, (SELECT id FROM physiotherapist_profiles WHERE user_id = ?), ?, ?)
            """,
            (session_id, user_id, note.strip(), _now()),
        )
        _audit(conn, user_id, "Note added", "session", session_id)


def record_report(session_id: int, user_id: int, file_name: str) -> None:
    """Record that a PDF report was downloaded."""
    with get_connection() as conn:
        _require_patient_access(conn, user_id, _session_patient(conn, session_id))
        conn.execute(
            "INSERT INTO reports (session_id, generated_by, file_name, created_at) VALUES (?, ?, ?, ?)",
            (session_id, user_id, file_name, _now()),
        )
        _audit(conn, user_id, "Report downloaded", "session", session_id)


# ----------------------------------------------------------- admin and home


def get_all_sessions_admin() -> list[dict[str, Any]]:
    """Return every session with its video details, without measurements or notes."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT s.id, p.mr_number, s.status, s.created_at, s.completed_at,
                   v.format, v.size_bytes, v.duration_sec, v.resolution, v.fps,
                   u.role AS uploaded_by_role,
                   (SELECT COUNT(*) FROM physiotherapist_notes n WHERE n.session_id = s.id) AS note_count
            FROM assessment_sessions s
            JOIN patient_profiles p ON p.id = s.patient_id
            JOIN videos v ON v.id = s.video_id
            JOIN users u ON u.id = v.uploaded_by
            ORDER BY s.id DESC
            """
        ).fetchall()
    return [dict(r) for r in rows]


def get_active_physiotherapists() -> dict[int, str]:
    """Return {id: display name} for the list on the Sign Up page."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT ph.id, ph.display_name FROM physiotherapist_profiles ph JOIN users u ON u.id = ph.user_id
            WHERE u.is_active = 1 ORDER BY ph.display_name COLLATE NOCASE
            """
        ).fetchall()
    return {r["id"]: r["display_name"] for r in rows}


def get_system_counts() -> dict[str, int]:
    """Return the real totals shown on the homepage and admin dashboard."""
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT (SELECT COUNT(*) FROM users WHERE role = 'patient') AS patients,
                   (SELECT COUNT(*) FROM users WHERE role = 'physiotherapist') AS physiotherapists,
                   (SELECT COUNT(*) FROM registrations) AS waiting,
                   (SELECT COUNT(*) FROM users WHERE is_active = 1) AS active_accounts,
                   (SELECT COUNT(*) FROM assessment_sessions WHERE status = 'completed')
                       AS completed_assessments,
                   (SELECT COUNT(*) FROM videos) AS videos,
                   (SELECT COUNT(DISTINCT session_id) FROM physiotherapist_notes) AS sessions_with_notes
            """
        ).fetchone()
    return dict(row)
