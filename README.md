# GaitGuard

Student gait-analysis and rehabilitation-monitoring tool. It is decision support for
physiotherapists, **not a diagnostic device**. The automatic gait analysis is not available yet.

## Start (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\create_admin.py
.\.venv\Scripts\python.exe -m streamlit run app.py
```

## Accounts

There are no default accounts.

1. `create_admin.py` creates the main administrator.
2. The administrator adds each staff member: username, name and email. They then open **Sign Up** and use the same details.
3. Patients register themselves with **Sign Up**: MR number, name, physiotherapist and email. Nobody checks the MR number.
   Both groups type a 6-digit code from the email.
4. Afterwards everyone signs in with MR number or username plus password. No code is needed.

Forgotten passwords are reset with an emailed code. Two cases need a script on the server:

```powershell
.\.venv\Scripts\python.exe scripts\reset_admin_password.py   # the main administrator's password
.\.venv\Scripts\python.exe scripts\change_email.py           # someone lost access to their email
```

## Email

Codes are sent from the project's Gmail account. Fill in `.streamlit/secrets.toml` (ignored by Git),
then run `scripts\test_email.py`:

```toml
[email]
address = "..."
app_password = "..."
```

## Folders

| Folder or file | Contents |
|---|---|
| `app.py`, `main.py` | Start file, and the list of pages for each role |
| `config.py` | Settings used everywhere |
| `backend/` | Database, sign-in, passwords, emails, sign-in cookie, PDF reports |
| `frontend/` | Pages (`app_pages`), shared page parts (`components`), logo and styles (`assets`) |
| `scripts/` | Tools for the administrator |
| `tests/` | Automatic tests |

## Useful commands

```powershell
.\.venv\Scripts\python.exe scripts\init_database.py   # create missing tables, list row counts
.\.venv\Scripts\python.exe -m pytest tests            # tests use a temporary database
```

Data is stored in `db/gaitguard.db` and videos in `data/uploads`. Never commit either of them.
