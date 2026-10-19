"""Another site cannot start a sign-in in your browser (Phase 6b review FX18 / S6).

A page on another site could post a form to /auth/login with an account of
its own - one without an authenticator - and the browser kept the answer's
cookies: an unfinished sign-in of THAT account, set up next under a console
screen still about the person's own. The console's page has carried the
proof of the sign-in it began since FX14, so it cannot be steered into the
other one; now the other site's form is refused in the first place. A
browser says where a request comes from (Sec-Fetch-Site); a console served
from another origin is one of CORS_ORIGINS. A refused request checks no
password and sets nothing.
"""
import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.api import routes_auth
from app.config import settings
from app.db import models as m
from app.main import app
from app.tests.accounts import make_user

LOGIN = "/api/v1/auth/login"
REFUSED = {"detail": "This sign-in did not come from the console's own page - open the console and sign in "
                     "there."}
CONSOLE = "https://console.example"


@pytest.fixture
def account(fresh_db, monkeypatch):
    """An account without an authenticator (the kind another site would use) -
    and a console served from an origin of its own."""
    monkeypatch.setattr(settings, "CORS_ORIGINS", f"{CONSOLE},http://localhost:5173")
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Northwind")
        s.add(tenant)
        s.commit()
        tid = tenant.id
    return make_user(tid, "operator", two_step=False)


def _login(account, headers):
    return TestClient(app).post(LOGIN, data={"username": account["email"], "password": account["password"]},
                                headers=headers)


def _sign_ins(account):
    with base.SessionLocal() as s:
        return s.query(m.AuthSession).filter_by(user_id=account["id"]).count()


@pytest.mark.parametrize("headers", [
    {"Sec-Fetch-Site": "cross-site", "Origin": "https://evil.example"},
    {"Sec-Fetch-Site": "same-site", "Origin": "https://evil.console.example"},
    {"Sec-Fetch-Site": "cross-site", "Origin": "null"},                     # a sandboxed frame
    {"Sec-Fetch-Site": "cross-site"},
    {"Sec-Fetch-Site": "cross-site", "Origin": f"{CONSOLE}.evil.example"},
], ids=["another-site", "a-neighbour", "null", "no-origin", "look-alike"])
def test_a_form_another_site_posts_starts_no_sign_in(account, headers, monkeypatch):
    checked = []
    real = routes_auth._check_password
    monkeypatch.setattr(routes_auth, "_check_password", lambda *a: checked.append(1) or real(*a))
    r = _login(account, headers)
    assert (r.status_code, r.json()) == (403, REFUSED)
    assert not r.cookies and _sign_ins(account) == 0
    assert checked == []                                    # no password was looked at - nothing counted


@pytest.mark.parametrize("headers", [
    {},                                                     # no browser: a script, the portal's server
    {"Sec-Fetch-Site": "same-origin", "Origin": "http://testserver"},     # with the API (or Vite's proxy)
    {"Sec-Fetch-Site": "none"},                             # what a person did themselves
    {"Sec-Fetch-Site": "cross-site", "Origin": CONSOLE},    # the console on an origin of its own
    {"Sec-Fetch-Site": "same-site", "Origin": "http://localhost:5173"},
], ids=["no-browser", "same-origin", "own", "console-elsewhere", "console-neighbour"])
def test_the_consoles_own_page_still_signs_in(account, headers):
    r = _login(account, headers)
    assert (r.status_code, r.json()["next"]) == (200, "set_up")
    assert _sign_ins(account) == 1


def test_the_api_description_says_so():
    responses = app.openapi()["paths"][LOGIN]["post"]["responses"]
    assert "another site" in responses["403"]["description"]
