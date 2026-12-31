"""Create the main administrator. The password is typed at run time and never shown."""

import getpass
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from backend import database


def main() -> int:
    try:
        database.init_database()
        admin = database.get_main_admin()
        if admin is not None:
            print(f"The main administrator already exists: {admin['username']}.")
            print("Forgot the password? Run scripts/reset_admin_password.py. Add other admins in the app.")
            return 1
        username = input("Admin username: ")
        password = getpass.getpass("Password (nothing appears while you type): ")
        if password != getpass.getpass("Repeat password: "):
            print("The two passwords do not match. Nothing was created.")
            return 1
        database.create_main_admin(username, password)
    except database.DatabaseError as exc:
        print(f"Nothing was created: {exc}")
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nCancelled. Nothing was created.")
        return 1
    print(f"Administrator '{username.strip().lower()}' created. You can now sign in.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
