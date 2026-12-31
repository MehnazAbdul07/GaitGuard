"""Change the email address of someone who lost access to the old one. Check who they are first."""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from backend import database, mailer

if __name__ == "__main__":
    try:
        database.init_database()
        user = database.get_user_by_username(input("MR number or username: "))
        if user is None:
            sys.exit("There is no account with this MR number or username.")
        database.set_email_from_script(user["id"], input(f"New email for {user['label']}: "))
    except database.DatabaseError as exc:
        sys.exit(f"Nothing was changed: {exc}")
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nCancelled. Nothing was changed.")
    if user["email"]:
        mailer.notify_email_changed(user["email"])
    print("Email changed. They can now use Forgot Password, which also verifies the new address.")
