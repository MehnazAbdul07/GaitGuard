import sys, pathlib, sqlite3
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import config as C

C.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
con = sqlite3.connect(C.DB_PATH)
con.execute("PRAGMA foreign_keys = ON")
tables = con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
con.commit()
con.close()

print("Database file:", C.DB_PATH)
print("SQLite version:", sqlite3.sqlite_version)
print("Tables inside:", len(tables), "(0 is correct for now)")