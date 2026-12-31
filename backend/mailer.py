"""Sends emails through the project's own Gmail account.

The address and App Password are read from .streamlit/secrets.toml, which Git ignores.
"""

from __future__ import annotations

import smtplib
import ssl
import tomllib
from email.message import EmailMessage

import config


class MailError(Exception):
    """An email problem with a message that is safe to show to the user."""


def _sender() -> tuple[str, str]:
    try:
        settings = tomllib.loads(config.SECRETS_PATH.read_text(encoding="utf-8-sig"))["email"]
        address = settings["address"].strip()
        password = settings["app_password"].replace(" ", "")
    except (OSError, KeyError, AttributeError, TypeError, ValueError):
        address = password = ""
    if not address or not password:
        raise MailError("Email is not set up yet. An administrator must fill in .streamlit/secrets.toml.")
    return address, password


def send_email(to: str, subject: str, text: str) -> None:
    """Send one plain-text email, or raise MailError."""
    address, password = _sender()
    message = EmailMessage()
    message["From"] = f"{config.APP_NAME} <{address}>"
    message["To"] = to
    message["Subject"] = subject
    message.set_content(text)
    try:
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=15) as server:
            server.starttls(context=ssl.create_default_context())
            server.login(address, password)
            server.send_message(message)
    except smtplib.SMTPAuthenticationError as exc:
        raise MailError("Gmail refused the sender address or App Password in secrets.toml.") from exc
    except smtplib.SMTPRecipientsRefused as exc:
        raise MailError("Gmail refused this email address.") from exc
    except (smtplib.SMTPException, OSError) as exc:
        raise MailError("The email could not be sent. Check the internet connection and try again.") from exc


def check_ready() -> None:
    """Raise MailError if the sender account has not been set up."""
    _sender()


def send_code(to: str, code: str) -> None:
    """Send a 6-digit code. The text contains no name, MR number or health information."""
    send_email(
        to,
        f"Your {config.APP_NAME} code",
        f"Your {config.APP_NAME} code is: {code}\n\n"
        f"It works once and expires in {config.CODE_VALID_MINUTES} minutes. Do not share it.\n"
        "If you did not ask for it, you can ignore this email.",
    )


def notify_email_changed(old_address: str) -> None:
    """Warn the previous address after a change. A failure does not undo the change."""
    try:
        send_email(
            old_address,
            f"Your {config.APP_NAME} email was changed",
            f"The email address of your {config.APP_NAME} account was changed.\n"
            "If this was not you, contact the clinic immediately.",
        )
    except MailError:
        pass
