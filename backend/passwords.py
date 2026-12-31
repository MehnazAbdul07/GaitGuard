"""Password hashing and rules. Long passwords matter more than forced symbols."""

from __future__ import annotations

import hashlib
import hmac
import os

import config

HASH_ITERATIONS = 600_000

# Common words and patterns; a password that is only one of these plus digits or symbols is refused.
_COMMON_WORDS = (
    "password passwort passw0rd p@ssword p@ssw0rd qwerty qwertyuiop qwertyui asdfghjkl asdfgh zxcvbnm "
    "iloveyou welcome letmein admin administrator superman batman princess sunshine football cricket "
    "dragon monkey baseball master shadow michael jordan computer internet starwars whatever trustno1 "
    "abc abcd abcde abcdef abcdefghij hello india bharat krishna ganesh jesus google samsung "
    "test testing changeme default secret login user guest hospital clinic doctor patient physio "
    "physiotherapist gaitguard qazwsx qazwsxedc 1q2w3e4r 1q2w3e4r5t 1qaz2wsx 1qaz2wsx3edc q1w2e3r4t5"
).split()


def hash_password(password: str) -> str:
    """Hash a password (or emailed code) with PBKDF2-HMAC-SHA256 and a random salt."""
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, HASH_ITERATIONS)
    return f"pbkdf2_sha256${HASH_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Check a password against a stored hash."""
    try:
        _, iterations, salt, expected = stored_hash.split("$")
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt), int(iterations)
        )
    except ValueError:
        return False
    return hmac.compare_digest(digest.hex(), expected)


def _is_sequence(text: str) -> bool:
    """True for runs such as 1234567890, 0987654321 or abcdefghij."""
    steps = {(ord(b) - ord(a)) % 10 if a.isdigit() and b.isdigit() else ord(b) - ord(a)
             for a, b in zip(text, text[1:])}
    return steps in ({1}, {-1}, {9})


def password_problem(password: str, *own_details: str | None) -> str | None:
    """Return why a new password is not acceptable, or None if it is fine."""
    if len(password) < config.MIN_PASSWORD_LENGTH:
        return f"The password must have at least {config.MIN_PASSWORD_LENGTH} characters."
    if len(password) > 128:
        return "The password is too long."
    lowered = password.lower()
    core = lowered.strip("0123456789!@#$%^&*()_-+=.,?/ ")
    if core in _COMMON_WORDS or lowered in _COMMON_WORDS or _is_sequence(lowered) or not core and len(set(lowered)) < 6:
        return "This password is too common. Try three or four unrelated words."
    if len(set(lowered)) < 5:
        return "This password repeats the same few characters. Please choose another."
    for detail in own_details:
        name = (detail or "").lower().partition("@")[0]
        if len(name) >= 4 and name in lowered:
            return "The password must not contain your username, MR number or email."
    return None


def password_strength(password: str) -> tuple[float, str]:
    """Return a value from 0 to 1 and a label for the strength bar."""
    if password_problem(password):
        return min(len(password) / 40, 0.2), "Too weak"
    score = min(len(password), 20) / 20 * 0.7 + min(len(set(password)), 12) / 12 * 0.3
    return score, "Strong" if score >= 0.85 else "Good" if score >= 0.68 else "OK - longer is better"
