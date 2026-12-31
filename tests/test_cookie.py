"""The two small routes that set and clear the sign-in cookie."""

import asyncio

from starlette.requests import Request

import config
from backend import database, web_session


def post(handler, body="", origin="http://clinic.test", scheme="http"):
    async def receive():
        return {"type": "http.request", "body": body.encode(), "more_body": False}

    headers = [(b"host", b"clinic.test")] + ([(b"origin", origin.encode())] if origin else [])
    scope = {"type": "http", "method": "POST", "path": "/", "query_string": b"", "scheme": scheme,
             "server": ("clinic.test", 80), "headers": headers}
    return asyncio.run(handler(Request(scope, receive)))


def test_ticket_becomes_a_protected_cookie(people):
    session, ticket = database.create_login_session(people["patient1"]["id"], True)
    response = post(web_session._start, ticket, scheme="https")
    cookie = response.headers["set-cookie"]
    assert response.status_code == 204
    assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=lax" in cookie and "Max-Age=2592000" in cookie
    key = cookie.split(";")[0].split("=", 1)[1]
    assert database.find_login_session(key) == session
    assert post(web_session._start, ticket).status_code == 403  # used already


def test_staff_cookie_ends_with_the_browser(people):
    _, ticket = database.create_login_session(people["physio1"]["id"], True)
    assert "Max-Age" not in post(web_session._start, ticket).headers["set-cookie"]


def test_other_websites_are_refused(people):
    _, ticket = database.create_login_session(people["patient1"]["id"], True)
    for origin in ("http://evil.test", ""):
        assert post(web_session._start, ticket, origin=origin).status_code == 403
        assert post(web_session._end, origin=origin).status_code == 403
    assert post(web_session._start, ticket).status_code == 204  # the refusals did not use it up


def test_sign_out_clears_the_cookie():
    cookie = post(web_session._end).headers["set-cookie"]
    assert config.SESSION_COOKIE in cookie and "Max-Age=0" in cookie
