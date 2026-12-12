"""The security review's question 3 (chat 56, part 1; Phase 8): a cookie whose quoted value decodes to a NUL -
Starlette reads `"\\000..."` with http.cookies' unquoting, so the application sees the character - is answered
as an unknown cookie, on the session, the pending and the device cookie: never 422 (the NUL refusal), never
500, with the rate limit on, as in production. And it is refused BEFORE any query: every cookie a query uses
is checked against its pattern first (sessions.find's `_TOKEN`, devices.well_formed). These tests hold that -
a query by an unchecked cookie would bind the character, and in a middleware no handler answers for it."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.engine import Engine
from starlette.requests import cookie_parser

from app.api import security
from app.config import settings
from app.main import app
from app.tests.accounts import LOGIN_CODE, code_for, make_user, password_step, secret_of, step_headers

QUOTED_NUL = '"\\000{}"'                    # as a browser may send it: quoted, the NUL written \000
TOKEN_REST = "a" * 43                       # a session token's length after its prefix
UNKNOWN = "pas_" + TOKEN_REST               # of our shape, opening nothing


def test_the_application_is_given_the_nul_itself():
    """The premise: Starlette unquotes a quoted cookie by http.cookies' rules - the application is given
    the NUL character, not the four characters of its escape."""
    name = security.cookie_name(security.SESSION_COOKIE)
    assert cookie_parser(f"{name}={QUOTED_NUL.format('abc')}")[name] == chr(0) + "abc"


@pytest.fixture(autouse=True)
def limited(monkeypatch):
    """The rate limit on, as in production (the tests' default is off)."""
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 1000)


def _asked(client, method, path, cookie, **kw):
    """The answer, and how many statements looked a session up by its token's hash."""
    seen = []

    def counting(conn, cursor, statement, *args):
        if "token_hash" in statement:
            seen.append(statement)
    event.listen(Engine, "before_cursor_execute", counting)
    try:
        r = client.request(method, path, headers={"Cookie": cookie}, **kw)
    finally:
        event.remove(Engine, "before_cursor_execute", counting)
    return r, len(seen)


@pytest.mark.parametrize("cookie, path", [(security.SESSION_COOKIE, "/api/v1/auth/session"),
                                          (security.PENDING_COOKIE, "/api/v1/auth/login/state")])
def test_a_session_or_pending_cookie_holding_a_nul_is_answered_as_unknown_and_never_looked_up(
        fresh_db, cookie, path):
    client, name = TestClient(app), security.cookie_name(cookie)
    nul, asked = _asked(client, "GET", path, f"{name}={QUOTED_NUL.format(TOKEN_REST)}")
    unknown, asked_unknown = _asked(client, "GET", path, f"{name}={UNKNOWN}")
    assert nul.status_code not in (422, 500), nul.text
    assert (nul.status_code, nul.json()) == (unknown.status_code, unknown.json())
    assert (asked, asked_unknown) == (0, 1)


def test_a_device_cookie_holding_a_nul_is_no_device(fresh_db):
    """The sign-in is completed as from a new device: a device cookie of our own shape is given - never the
    one sent back."""
    user = make_user(None, "super_admin", email="nul.device@example.test")
    client = TestClient(app)
    step = step_headers(password_step(client, user["email"], user["password"]))
    name = security.cookie_name(security.DEVICE_COOKIE)
    step["Cookie"] += f"; {name}={QUOTED_NUL.format('b' * 22)}"
    done = client.post(LOGIN_CODE, json={"code": code_for(secret_of(user["email"]))}, headers=step)
    assert done.status_code == 200, done.text
    given = done.cookies.get(name) or ""
    assert given.startswith("pad_") and len(given) == len("pad_") + 22, given
