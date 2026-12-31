"""Opens the real pages the way a browser session would."""

import pytest
from streamlit.testing.v1 import AppTest

from backend import auth
import config
from backend import database
from frontend.components.sidebar import ROLE_SECTIONS
from frontend.components.video_upload import save_uploaded_video
from tests.conftest import PASSWORD, ROOT

LOGINS = {"patient": "mr/1001", "physiotherapist": "physio1", "admin": "boss"}
KEYS = {"patient": "patient1", "physiotherapist": "physio1", "admin": "admin"}
NEW = PASSWORD[::-1] + "x"


def open_app():
    app = AppTest.from_file(str(ROOT / "main.py"), default_timeout=60).run()
    assert not app.exception
    return app


def click(app, label):
    next(b for b in app.button if b.label == label).click().run()
    assert not app.exception
    return app


def fill(app, label, value):
    next(t for t in app.text_input if t.label == label).input(value)


def sign_in(username, password=PASSWORD):
    app = click(open_app(), "Sign In")
    app.text_input(key="login_identifier_input").input(username)
    app.text_input(key="login_password_input").input(password)
    return click(app, "Sign In")


def test_public_pages_open_on_an_empty_database():
    app = open_app()
    for page in ("login", "signup", "forgot_password"):
        app.switch_page(f"frontend/app_pages/{page}.py").run()
        assert not app.exception
    app.switch_page("frontend/app_pages/login.py").run()
    assert any("No administrator exists yet" in w.value for w in app.warning)


def test_invalid_login_is_refused(people):
    app = sign_in("mr/1001", "wrong-password")
    assert app.error and not app.session_state["login_session_id"]


@pytest.mark.parametrize("role", LOGINS)
@pytest.mark.parametrize("with_data", [False, True])
def test_role_sees_every_section_and_no_other_portal(people, video_bytes, role, with_data):
    if with_data:
        patient = people["patient1"]
        for n in range(3):
            session = save_uploaded_video(video_bytes, "a.avi", patient["patient_id"], patient["id"])
            if n < 2:
                items = [
                    {"metric": m, "side": s, "value": 1.0, "unit": u, "method": "test only"}
                    for m, (_l, u, _d) in config.GAIT_METRICS.items()
                    for s in ("both", "left", "right")
                    if m != "symmetry"
                ]
                database.save_measurements(session, items)
        database.add_note(session, people["physio1"]["id"], "A note")
    app = sign_in(LOGINS[role])
    for section, _icon in ROLE_SECTIONS[role]:
        click(app, section)
        assert app.session_state["dashboard_section"] == section
        assert not app.error, section
    for other in set(LOGINS) - {role}:
        with pytest.raises(ValueError):  # the page is not even registered for this role
            app.switch_page(config.ROLE_PAGE_PATHS[other])
    app.switch_page("frontend/app_pages/account.py").run()
    assert not app.exception and not app.error
    app.switch_page("frontend/app_pages/home.py").run()
    click(app, "Open My Dashboard")
    click(app, "Logout")
    assert not app.session_state["login_session_id"]


@pytest.mark.parametrize("role", LOGINS)
def test_page_itself_refuses_other_roles(people, role):
    """Runs each dashboard without the navigation, so only require_role protects it."""
    for other in LOGINS:
        app = AppTest.from_file(str(ROOT / config.ROLE_PAGE_PATHS[role]), default_timeout=60)
        app.session_state["login_session_id"] = database.create_login_session(people[KEYS[other]]["id"], False)[0]
        app.run()
        assert not app.exception
        assert bool(app.error) == (other != role)
        assert bool(app.metric) == (other == role)


def enter_code(app, sent_codes):
    code = sent_codes[-1][1]
    fill(app, "6-Digit Code", "000000" if code != "000000" else "111111")
    click(app, "Create Account")
    assert app.error and not app.session_state["login_session_id"]
    fill(app, "6-Digit Code", code)
    click(app, "Create Account")


def fill_patient_form(app, people, mr_number):
    fill(app, "MR Number", mr_number)
    fill(app, "Full Name", "Third Patient")
    app.selectbox(key="signup_physio").select(people["physio2"]["physiotherapist_id"])
    fill(app, "Email", "third@example.com")
    fill(app, "New Password", PASSWORD)
    fill(app, "Repeat New Password", PASSWORD)
    return click(app, "Send Code")


def test_patient_signs_up_alone(people, sent_codes):
    app = fill_patient_form(click(open_app(), "Sign Up"), people, "3001")  # the first button is on the patient card
    enter_code(app, sent_codes)
    user = app.session_state["user"]
    assert (user["full_name"], user["assigned_physio_name"]) == ("Third Patient", "Physio 2") and app.metric


def test_sign_up_with_a_used_mr_number_looks_the_same(people, sent_codes):
    sent_codes.clear()
    screens = [
        [i.value for i in fill_patient_form(click(open_app(), "Sign Up"), people, mr).info]
        for mr in ("mr/1001", "3001")
    ]
    assert screens[0] == screens[1] and screens[0]
    assert len(sent_codes) == 1


def test_patients_wait_for_the_first_physiotherapist():
    app = click(open_app(), "Sign Up")
    assert any("first physiotherapist" in i.value for i in app.info)
    assert "Send Code" not in {b.label for b in app.button}


def test_admin_adds_staff_who_sign_up(people, sent_codes):
    app = click(sign_in("boss"), "User Management")
    fill(app, "Username*", "physio3")
    fill(app, "Display Name*", "Physio 3")
    fill(app, "Work Email*", "physio3@example.com")
    click(app, "Add Staff Member")
    assert not app.error and database.get_registrations()[0]["username"] == "physio3"

    app = open_app()
    app.button(key="home_signup_physio").click().run()
    fill(app, "Username", "physio3")
    fill(app, "Email", "physio3@example.com")
    fill(app, "New Password", PASSWORD)
    fill(app, "Repeat New Password", PASSWORD)
    click(app, "Send Code")
    enter_code(app, sent_codes)
    assert app.session_state["user"]["role"] == "physiotherapist" and app.metric


def test_unknown_person_sees_the_same_message(people, sent_codes):
    messages = []
    sent_codes.clear()
    for username in ("mr/1001", "9999"):
        app = click(click(open_app(), "Sign In"), "Forgot Password?")
        fill(app, "MR Number or Username", username)
        fill(app, "Email", "patient1@example.com")
        click(app, "Send Code")
        messages.append([i.value for i in app.info])
    assert messages[0] == messages[1] and messages[0]
    assert len(sent_codes) == 1


def test_forgot_password(people, sent_codes):
    app = click(click(open_app(), "Sign In"), "Forgot Password?")
    fill(app, "MR Number or Username", "physio1")
    fill(app, "Email", "physio1@example.com")
    click(app, "Send Code")
    fill(app, "6-Digit Code", sent_codes[-1][1])
    fill(app, "New Password", NEW)
    fill(app, "Repeat New Password", NEW)
    click(app, "Save New Password")
    assert app.success and database.authenticate_user("physio1", NEW)[0]


def test_my_account(people, sent_codes):
    app = sign_in("mr/1001")
    app.switch_page("frontend/app_pages/account.py").run()
    app.text_input(key="account_current_0").input(PASSWORD)
    fill(app, "New Password", NEW)
    fill(app, "Repeat New Password", NEW)
    click(app, "Save Password")
    assert app.success and database.authenticate_user("mr/1001", NEW)[0]
    fill(app, "New Email", "fresh@example.com")
    app.text_input(key="account_email_password").input(NEW)
    click(app, "Send Code")
    fill(app, "6-Digit Code", sent_codes[-1][1])
    click(app, "Save New Email")
    assert database.get_user_by_id(people["patient1"]["id"])["email"] == "fresh@example.com"
    assert sent_codes[-1] == ("patient1@example.com", "changed")


def test_admin_editors(people):
    app = click(sign_in("boss"), "User Management")
    fill(app, "Name", "Corrected Name")
    click(app, "Save Name")
    assert "Corrected Name" in {u["label"] for u in database.get_all_users()}
    click(app, "Deactivate Account")
    assert sum(not u["is_active"] for u in database.get_all_users()) == 1


def test_physiotherapist_adds_a_note(people, video_bytes):
    patient = people["patient1"]
    save_uploaded_video(video_bytes, "a.avi", patient["patient_id"], patient["id"])
    app = click(sign_in("physio1"), "Gait Analysis Review")
    app.text_area[0].input("Seen in the clinic")
    click(app, "Save Note")
    notes = database.get_patient_sessions(patient["patient_id"], patient["id"])[0]["notes"]
    assert [n["note"] for n in notes] == ["Seen in the clinic"]


def test_ended_session_signs_out_the_open_page(people):
    app = sign_in("mr/1001")
    database.end_login_session(app.session_state["login_session_id"])
    app.run()
    assert not app.exception and not app.session_state["login_session_id"]
    assert any("signed out" in i.value for i in app.info)


def test_cookie_signs_a_refreshed_page_in(people, monkeypatch):
    _, ticket = database.create_login_session(people["patient1"]["id"], True)
    token, _ = database.redeem_ticket(ticket)
    monkeypatch.setattr(auth, "cookie_key", lambda: token)
    assert open_app().session_state["user"]["id"] == people["patient1"]["id"]
    monkeypatch.setattr(auth, "cookie_key", lambda: "made-up")
    assert not open_app().session_state["login_session_id"]


def test_admin_link_on_the_homepage_opens_sign_in(people):
    app = click(open_app(), "Admin Sign In")
    app.text_input(key="login_identifier_input").input("boss")
    app.text_input(key="login_password_input").input(PASSWORD)
    click(app, "Sign In")
    assert app.session_state["user"]["role"] == "admin" and app.metric


@pytest.mark.parametrize("leave_to", ["home", "login", "forgot_password"])
def test_leaving_sign_up_cancels_the_code(people, sent_codes, leave_to):
    database.register_person(role="physiotherapist", username="sara", full_name="Sara",
                             email="sara@example.com", registered_by=people["admin"]["id"])
    app = open_app()
    app.button(key="home_signup_physio").click().run()
    fill(app, "Username", "sara")
    fill(app, "Email", "sara@example.com")
    fill(app, "New Password", PASSWORD)
    fill(app, "Repeat New Password", PASSWORD)
    click(app, "Send Code")
    attempt = app.session_state["code_request"]["attempt_id"]
    app.run()
    assert "code_request" in app.session_state  # staying on the page keeps it

    app.switch_page(f"frontend/app_pages/{leave_to}.py").run()
    app.switch_page("frontend/app_pages/home.py").run()
    click(app, "Sign Up")  # the patient button
    assert "Send Code" in {b.label for b in app.button}
    assert "Create Account" not in {b.label for b in app.button}
    assert database.finish_sign_up(attempt, sent_codes[-1][1]) is None
    assert database.get_user_by_username("sara") is None
