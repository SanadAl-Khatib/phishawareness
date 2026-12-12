"""The security review's question 3 (chat 56, part 1; Phase 8): a cookie whose quoted value decodes to a
NUL - Starlette reads `"\\000..."` with http.cookies' unquoting, so the portal sees the character - is
answered as an unknown cookie, on an employee's and an administrator's session cookie, the pending cookie and
the device cookie: never 422 (the NUL refusal), never 500, with the rate limit on, as in production - whose
middleware looks a training page's person and a second step's sign-in up by these cookies. And it is refused
BEFORE any query: every cookie a query uses is checked against its pattern first (sessions.find's `_TOKEN`,
devices.well_formed). These tests hold that - a query by an unchecked cookie would bind the character, and in
the middleware no handler answers for it: a 500."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.engine import Engine
from starlette.requests import cookie_parser

from app import security
from app.config import settings
from app.main import app
from app.tests.accounts import code_for, make_employee, password_step, secret_of, step_headers

QUOTED_NUL = '"\\000{}"'                    # as a browser may send it: quoted, the NUL written \000
TOKEN_REST = "a" * 43                       # a session token's length after its prefix
UNKNOWN = "pps_" + TOKEN_REST               # of our shape, opening nothing


def test_the_application_is_given_the_nul_itself():
    """The premise: Starlette unquotes a quoted cookie by http.cookies' rules - the application is given
    the NUL character, not the four characters of its escape."""
    name = security.cookie_name(security.EMPLOYEE_SESSION_COOKIE)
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


CASES = [  # the cookie, the request - and how often a cookie of our shape is looked up there
    # a training page: the middleware asks whose it is (its budget is the person's), then the page does
    (security.EMPLOYEE_SESSION_COOKIE, "POST", "/api/portal/assignments/x/heartbeat", {"json": {}}, 2),
    (security.ADMIN_SESSION_COOKIE, "GET", "/api/portal/admin/auth/session", {}, 1),
    # a second step: the middleware asks whose sign-in it is (its budget is the person's)
    (security.PENDING_COOKIE, "POST", "/api/portal/auth/login/code", {"json": {"code": "123456"}}, None),
]


@pytest.mark.parametrize("cookie, method, path, kw, looked_up", CASES, ids=[c[0] for c in CASES])
def test_a_session_or_pending_cookie_holding_a_nul_is_answered_as_unknown_and_never_looked_up(
        cookie, method, path, kw, looked_up):
    client, name = TestClient(app), security.cookie_name(cookie)
    nul, asked = _asked(client, method, path, f"{name}={QUOTED_NUL.format(TOKEN_REST)}", **kw)
    unknown, asked_unknown = _asked(client, method, path, f"{name}={UNKNOWN}", **kw)
    assert nul.status_code not in (422, 500), nul.text
    assert (nul.status_code, nul.json()) == (unknown.status_code, unknown.json())
    assert asked == 0 and asked_unknown >= 1
    if looked_up is not None:
        assert asked_unknown == looked_up


def test_a_device_cookie_holding_a_nul_is_no_device(fake_pa):
    """The sign-in is completed as from a new device: a device cookie of our own shape is given - never the
    one sent back."""
    make_employee(fake_pa, "nul.device@acme.test")
    client = TestClient(app)
    step = step_headers(password_step(client, "nul.device@acme.test"))
    name = security.cookie_name(security.DEVICE_COOKIE)
    client.cookies.set(name, QUOTED_NUL.format("b" * 22))
    done = client.post("/api/portal/auth/login/code", headers=step,
                       json={"code": code_for(secret_of("nul.device@acme.test"))})
    assert done.status_code == 200, done.text
    given = done.cookies.get(name) or ""
    assert given.startswith("pad_") and len(given) == len("pad_") + 22, given
