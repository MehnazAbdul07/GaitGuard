"""The sign-in cookie, so that a page refresh does not sign people out.

After sign-in the page sends a one-time ticket to /session/start. The answer sets a cookie
that scripts in the page cannot read. The database stores only a hash of its key.
"""

from __future__ import annotations

import json
from urllib.parse import urlsplit

import streamlit as st
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from backend import database
from config import SESSION_COOKIE


def _same_site(request: Request) -> bool:
    """Accept only requests sent by our own pages."""
    origin = request.headers.get("origin", "")
    return bool(origin) and urlsplit(origin).netloc == request.headers.get("host")


def _is_https(request: Request) -> bool:
    return "https" in (request.url.scheme, request.headers.get("x-forwarded-proto", ""))


async def _start(request: Request) -> Response:
    if not _same_site(request):
        return Response(status_code=403)
    ticket = (await request.body())[:200].decode("ascii", "ignore")
    result = await run_in_threadpool(database.redeem_ticket, ticket)
    if result is None:
        return Response(status_code=403)
    token, max_age = result
    response = Response(status_code=204)
    response.set_cookie(
        SESSION_COOKIE, token, max_age=max_age, path="/", httponly=True, samesite="lax", secure=_is_https(request)
    )
    return response


async def _end(request: Request) -> Response:
    if not _same_site(request):
        return Response(status_code=403)
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="lax", secure=_is_https(request))
    return response


routes = [
    Route("/session/start", _start, methods=["POST"]),
    Route("/session/end", _end, methods=["POST"]),
]


def cookie_key() -> str | None:
    """Return the key from the browser's cookie, if there is one."""
    return st.context.cookies.get(SESSION_COOKIE)


def sync_cookie() -> None:
    """Ask the browser to store or remove the cookie after a sign-in or sign-out."""
    ticket = st.session_state.pop("cookie_ticket", None)
    clear = st.session_state.pop("cookie_clear", False)
    if ticket:
        path, body = "/session/start", ticket
    elif clear:
        path, body = "/session/end", ""
    else:
        return
    st.html(
        f"<script>fetch({json.dumps(path)}, {{method: 'POST', body: {json.dumps(body)}}});</script>",
        unsafe_allow_javascript=True,
    )
