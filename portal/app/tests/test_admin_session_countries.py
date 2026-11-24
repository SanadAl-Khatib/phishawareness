"""A portal ADMINISTRATOR's running session and the trusted countries (Phase 7b, step 7
item 4, its second part; design calls N193, N192, N342, N367 onward; the early
review's Q4).

* The portal checks its administrators' running sessions itself (N193) - with its own
  country data (the files, its own lookup's remembered answer) and its copy of the
  organisation's setting - FIRST, before N19's pause and before PhishAwareness is asked
  about the session: outside under Block without an allowance of the admin's covering
  it, 401 `outside_country`, NOT an end; the admin's allowances are PhishAwareness's
  (`allowed` in the minute's check, kept on the session row - asked again, at most
  once a minute, when a refusal is due); the super administrator is never checked.
* PhishAwareness puts it on record (the portal has no events of its own for its
  administrators): the portal tells it once per session, network and kind
  (POST /auth/portal-session/outside with the session's own token); when it cannot be
  told, a later request tries again.
* The question about the admin's network goes to this portal's own lookup service -
  the session's own network too (the sign-in asked PhishAwareness's): from its answer
  on, Block refuses the session's next request from there (Q4).
* The code to go on (the admins' confirm) runs the country check first.
The real routes run; PhishAwareness is the fake of conftest.py; only the client's
address, the clocks and the mail transport are replaced.
"""
from __future__ import annotations

import logging
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

import app.db as dbm
from app import countries, security
from app import models as m
from app import pa_client as pa
from app.config import settings
from app.countries import lookup
from app.main import app
from app.tests import test_employee_session_countries as s
from app.tests import test_employee_sign_in_countries as c
from app.tests.accounts import admin_sign_in

mail_env, table, clock, service = c.mail_env, c.table, c.clock, s.service       # their fixtures
NOW, FIREFOX = c.NOW, c.FIREFOX
FR_IP, DE_IP, US_IP, US_NET, FR_NET = c.FR_IP, c.DE_IP, c.US_IP, c.US_NET, s.FR_NET
ADMIN = "ops@acme.test"
OVERVIEW = "/api/portal/admin/overview"
SESSION = "/api/portal/admin/auth/session"
CONFIRM = "/api/portal/admin/auth/session/confirm"
LOGOUT = "/api/portal/admin/auth/logout"
OUTSIDE_401, PAUSED_401, REFUSED = s.OUTSIDE_401, s.PAUSED_401, s.REFUSED
_said = s._said
# the allowances end on fixed days (ANY: 8 days after NOW), so a test that judges one takes `clock` - on the
# real clock they ran out on 20 Nov 2026 (FX52)
ANY = {"scope": "any", "countries": None, "until": "2026-11-20T10:00:00+00:00"}


@pytest.fixture(autouse=True)
def _nothing_told_yet():
    told = getattr(security, "_told", {})
    told.clear()
    yield
    told.clear()


def _signed_in(fake_pa, ip=FR_IP) -> TestClient:
    browser = TestClient(app, client=(ip, 50000), headers={"user-agent": FIREFOX})
    admin_sign_in(browser, ADMIN)
    return browser


def _from(browser, ip) -> TestClient:
    other = TestClient(app, client=(ip, 4567), headers={"user-agent": FIREFOX})
    for name in (security.ADMIN_SESSION_COOKIE, security.ADMIN_CSRF_COOKIE):
        other.cookies.set(name, browser.cookies.get(name))
    return other


def _row() -> m.PortalSession:
    with dbm.SessionLocal() as db:
        return (db.query(m.PortalSession).filter_by(kind="admin")
                .order_by(m.PortalSession.created_at.desc()).first())


def _allow(fake_pa, *allowances):
    fake_pa.sessions[fake_pa.last_token]["allowed"] = list(allowances)


# --- Block --------------------------------------------------------------------------------------------
def test_block_refuses_the_admins_request_from_outside_and_phishawareness_is_told(fake_pa, table, clock):
    browser = _signed_in(fake_pa)
    c._set("block")
    before, checks = _row(), len(fake_pa.checks)
    clock[0] += timedelta(minutes=2)
    away = _from(browser, US_IP)
    r = away.get(OVERVIEW)
    assert _said(r) == OUTSIDE_401 and r.json()["detail"] == REFUSED
    row = _row()
    assert row.revoked_at is None and row.last_seen_at == before.last_seen_at          # no end, no activity
    assert fake_pa.outside == [(fake_pa.last_token, US_NET, "Firefox on Windows", "US", None)]
    assert len(fake_pa.checks) == checks + 1          # its allowances were asked for once (none read yet)
    for _ in range(3):
        assert _said(away.get(OVERVIEW)) == OUTSIDE_401
    assert len(fake_pa.outside) == 1 and len(fake_pa.checks) == checks + 1     # once; within the minute
    assert browser.get(OVERVIEW).status_code == 200                              # home goes on
    with dbm.SessionLocal() as db:
        assert db.query(m.PortalSignInEvent).count() == 0                        # the admins' are PA's


def test_another_network_is_told_too(fake_pa, table):
    browser = _signed_in(fake_pa)
    c._set("block")
    for ip in (US_IP, "3.200.2.10", US_IP):
        assert _said(_from(browser, ip).get(OVERVIEW)) == OUTSIDE_401
    assert [n for _, n, *_ in fake_pa.outside] == [US_NET, "3.200.2.0/24"]


def test_when_phishawareness_cannot_be_told_a_later_request_tries_again(fake_pa, table, clock, caplog):
    browser = _signed_in(fake_pa)
    c._set("block")
    fake_pa.outside_refusal = pa.PAUnavailable("PhishAwareness is unavailable")
    away = _from(browser, US_IP)
    with caplog.at_level(logging.WARNING, logger="app.security"):
        assert _said(away.get(OVERVIEW)) == OUTSIDE_401                          # refused all the same
    assert any("could not be told" in rec.getMessage() for rec in caplog.records)
    fake_pa.outside_refusal = None
    assert _said(away.get(OVERVIEW)) == OUTSIDE_401 and fake_pa.outside == []    # not at once
    clock[0] += security.CHECK_PAUSE
    assert _said(away.get(OVERVIEW)) == OUTSIDE_401
    assert [n for _, n, *_ in fake_pa.outside] == [US_NET]


def test_a_session_phishawareness_ended_ends_here_when_it_is_told(fake_pa, table):
    browser = _signed_in(fake_pa)
    c._set("block")
    fake_pa.outside_refusal = pa.PASessionEnded("password_changed")
    assert _said(_from(browser, US_IP).get(OVERVIEW)) == (401, "password_changed")
    assert _row().revoked_reason == "password_changed"


def test_the_sign_out_is_never_refused(fake_pa, table):
    browser = _signed_in(fake_pa)
    c._set("block")
    away = _from(browser, US_IP)
    r = away.post(LOGOUT, headers={security.CSRF_HEADER: away.cookies.get(security.ADMIN_CSRF_COOKIE)})
    assert r.status_code == 200 and _row().revoked_reason == "signed_out" and fake_pa.outside == []


# --- the admin's allowances are PhishAwareness's ---------------------------------------------------------
@pytest.mark.parametrize("allowance", [ANY, {"scope": "listed", "countries": ["US", "JP"],
                                              "until": "2026-11-20T10:00:00+00:00"}])
def test_an_allowance_in_the_checks_answer_lifts_block(fake_pa, table, clock, allowance):
    browser = _signed_in(fake_pa)
    _allow(fake_pa, allowance)
    c._set("block")
    assert _said(_from(browser, US_IP).get(OVERVIEW)) == PAUSED_401                # N19 asks, as in 7a
    assert [n for _, n, *_ in fake_pa.outside] == [US_NET]                        # on record all the same
    assert _row().allowed == [allowance]


@pytest.mark.parametrize("allowance", [
    {"scope": "listed", "countries": ["JP"], "until": "2026-11-20T10:00:00Z"},
    {**ANY, "until": "2026-11-12T09:59:00+00:00"}])                                         # ran out
def test_an_allowance_that_does_not_cover_it_lifts_nothing(fake_pa, table, clock, allowance):
    browser = _signed_in(fake_pa)
    _allow(fake_pa, allowance)
    c._set("block")
    assert _said(_from(browser, US_IP).get(OVERVIEW)) == OUTSIDE_401


def test_an_allowance_given_meanwhile_counts_from_the_next_minutes_check(fake_pa, table, clock):
    browser = _signed_in(fake_pa)
    c._set("block")
    away = _from(browser, US_IP)
    assert _said(away.get(OVERVIEW)) == OUTSIDE_401
    _allow(fake_pa, ANY)
    clock[0] += timedelta(seconds=30)
    assert _said(away.get(OVERVIEW)) == OUTSIDE_401                               # within the minute
    clock[0] += security.RECHECK_EVERY
    assert _said(away.get(OVERVIEW)) == PAUSED_401                                # asked again: covered


def test_while_phishawareness_cannot_answer_refused_requests_wait_out_check_pause(fake_pa, table, clock):
    """P4 (N428): allowances never read (the sign-in's answer has none) and PhishAwareness away - the refused
    requests from outside ask it once, then wait out CHECK_PAUSE, as every other request does (review CR-M3);
    before, each one forced a check (each up to SESSION_CHECK_TIMEOUT on a worker every request shares).
    Past the pause it is asked again; once it answers, an allowance counts."""
    browser = _signed_in(fake_pa)
    c._set("block")
    assert _row().allowed is None
    fake_pa.reachable = False
    before = len(fake_pa.checks)
    away = _from(browser, US_IP)
    assert [_said(away.get(OVERVIEW)) for _ in range(4)] == [OUTSIDE_401] * 4      # not covered: none is kept
    assert len(fake_pa.checks) == before + 1                                   # one check, then the pause
    clock[0] += security.CHECK_PAUSE
    assert _said(away.get(OVERVIEW)) == OUTSIDE_401 and len(fake_pa.checks) == before + 2     # asked again
    fake_pa.reachable = True
    _allow(fake_pa, ANY)
    clock[0] += security.CHECK_PAUSE
    assert _said(away.get(OVERVIEW)) == PAUSED_401                                 # it answers: covered


def test_an_older_phishawareness_without_allowances_covers_nothing(fake_pa, table):
    browser = _signed_in(fake_pa)
    fake_pa.sessions[fake_pa.last_token].pop("allowed", None)
    c._set("block")
    assert _said(_from(browser, US_IP).get(OVERVIEW)) == OUTSIDE_401
    assert _row().allowed == []


def test_an_allowance_of_another_shape_is_left_out():
    good = [ANY, {"scope": "listed", "countries": ["US", "unknown"], "until": "2026-11-20T10:00:00Z"}]
    bad = [{"scope": "all", "until": "2026-11-20T10:00:00Z"}, {"scope": "listed", "countries": "US",
                                                               "until": "2026-11-20T10:00:00Z"},
           {"scope": "listed", "countries": ["usa"], "until": "2026-11-20T10:00:00Z"},
           {"scope": "any", "until": "soon"}, {"scope": "any"}, "any", None]
    assert pa.allowed({"allowed": good + bad}) == good
    assert pa.allowed({"allowed": "any"}) == [] and pa.allowed({}) == []


# --- what is checked, and what is not ------------------------------------------------------------------
def test_alert_tells_phishawareness_and_goes_on_to_n19(fake_pa, table):
    browser = _signed_in(fake_pa)
    c._set("alert")
    assert _said(_from(browser, US_IP).get(OVERVIEW)) == PAUSED_401
    assert [n for _, n, *_ in fake_pa.outside] == [US_NET]


def test_the_super_administrator_is_never_checked(fake_pa, table):
    fake_pa.roles[ADMIN] = "super_admin"
    browser = _signed_in(fake_pa)
    c._set("block")
    assert _said(_from(browser, US_IP).get(OVERVIEW)) == PAUSED_401 and fake_pa.outside == []


@pytest.mark.parametrize("how", ["no copy", "off", "no data"])
def test_without_the_check_it_is_as_today(fake_pa, table, monkeypatch, how):
    browser = _signed_in(fake_pa)
    if how == "off":
        c._set("off")
    elif how == "no data":
        c._set("block")
        monkeypatch.setattr(countries, "_table", None)
    assert _said(_from(browser, US_IP).get(OVERVIEW)) == PAUSED_401 and fake_pa.outside == []


def test_inside_it_is_as_today(fake_pa, table):
    browser = _signed_in(fake_pa)
    c._set("block")
    assert _said(_from(browser, DE_IP).get(OVERVIEW)) == PAUSED_401 and fake_pa.outside == []


def test_the_code_to_go_on_from_outside_is_refused_before_phishawareness_checks_a_code(fake_pa, table):
    browser = _signed_in(fake_pa)
    c._set("block")
    away, checks = _from(browser, US_IP), len(fake_pa.checks)
    r = away.post(CONFIRM, json={"code": "123456"},
                  headers={security.CSRF_HEADER: away.cookies.get(security.ADMIN_CSRF_COOKIE)})
    assert _said(r) == OUTSIDE_401 and fake_pa.step_ups == []
    assert len(fake_pa.checks) == checks                  # nor is it asked about the session (N19's rule)


def test_am_i_still_signed_in_asks_phishawareness_nothing(fake_pa, table):
    browser = _signed_in(fake_pa)
    c._set("block")
    checks = len(fake_pa.checks)
    assert _said(_from(browser, US_IP).get(SESSION)) == OUTSIDE_401
    assert len(fake_pa.checks) == checks


# --- this portal's own lookup service (Q4) ---------------------------------------------------------------
def test_the_admins_own_network_is_asked_about_here_once(fake_pa, table, service, monkeypatch):
    browser = _signed_in(fake_pa)
    c._set("block", second=True)
    asked = []
    monkeypatch.setattr(lookup, "ask", lambda network, then=None, *, account=None, counted=False:
                        asked.append((network, then, account)))
    for _ in range(3):
        assert browser.get(OVERVIEW).status_code == 200                           # nothing waits
    assert asked == [(FR_NET, None, "pa-" + ADMIN)]       # its sign-in asked PhishAwareness's, not this one


def test_a_late_outside_answer_is_followed_by_the_refusal(fake_pa, table, service):
    browser = _signed_in(fake_pa)
    c._set("block", second=True)
    s._remember(FR_NET, "US")                                 # this portal's lookup placed it in the US
    assert _said(browser.get(OVERVIEW)) == OUTSIDE_401
    assert fake_pa.outside == [(fake_pa.last_token, FR_NET, "Firefox on Windows", "FR", "US")]


# --- the call to PhishAwareness, and the column --------------------------------------------------------
def test_the_portal_tells_phishawareness_with_the_sessions_own_token(monkeypatch):
    sent = []

    def post(url, **kw):
        sent.append((url, kw["json"], kw["headers"]))
        return httpx.Response(sent[0] and len(sent) == 1 and 200 or 401,     # a 200 is its own answer (FX114)
                              json={"status": "ok"} if len(sent) == 1 else {"code": "idle"},
                              request=httpx.Request("POST", url))
    monkeypatch.setattr(httpx, "post", post)
    pa.portal_outside("https://pa.test/", "pas_token", True, network=US_NET, browser="Firefox on Windows",
                      country="US", second=None)
    assert sent == [("https://pa.test/api/v1/auth/portal-session/outside",
                     {"network": US_NET, "browser": "Firefox on Windows", "country": "US"},
                     {"Authorization": "Bearer pas_token"})]
    with pytest.raises(pa.PASessionEnded):
        pa.portal_outside("https://pa.test", "pas_token", True, network=US_NET, browser=None, country="FR",
                          second="US")
    assert sent[1][1] == {"network": US_NET, "browser": None, "country": "FR", "second": "US"}


def test_an_older_portal_db_gains_the_column(tmp_path, monkeypatch):
    from sqlalchemy import create_engine, inspect
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}", future=True)
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE portal_sessions (id VARCHAR(36) PRIMARY KEY, kind VARCHAR(20))")
        conn.exec_driver_sql("CREATE TABLE settings (id VARCHAR(20) PRIMARY KEY)")
    monkeypatch.setattr(dbm, "engine", engine)
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite:///{tmp_path / 'old.db'}")
    dbm._patch_schema()
    dbm._patch_schema()
    assert "allowed" in {col["name"] for col in inspect(engine).get_columns("portal_sessions")}
