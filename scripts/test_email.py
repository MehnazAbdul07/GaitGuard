"""Send a test email from the GaitGuard Gmail account to itself."""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from backend import mailer

if __name__ == "__main__":
    try:
        address, _ = mailer._sender()
        mailer.send_email(address, "GaitGuard test", "Email works. GaitGuard can send codes.")
    except mailer.MailError as exc:
        sys.exit(f"Failed: {exc}")
    print(f"Sent. Now check the inbox of {address}.")
