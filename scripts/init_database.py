"""Create any missing tables in the real database and list what is stored."""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import config
from backend import database

if __name__ == "__main__":
    database.init_database()
    print("Database file:", config.DB_PATH)
    for table, rows in database.list_tables().items():
        print(f"  {table}: {rows} rows")
