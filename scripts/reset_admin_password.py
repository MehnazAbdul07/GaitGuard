"""Set a new password for the main administrator, and unlock the account."""

import getpass
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from backend import database


def main() -> int:
    try:
        database.init_database()
        password = getpass.getpass("New password (nothing appears while you type): ")
        if password != getpass.getpass("Repeat password: "):
            print("The two passwords do not match. Nothing was changed.")
            return 1
        username = database.recover_main_admin(password)
    except database.DatabaseError as exc:
        print(f"Nothing was changed: {exc}")
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nCancelled. Nothing was changed.")
        return 1
    print(f"New password saved for '{username}'.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
