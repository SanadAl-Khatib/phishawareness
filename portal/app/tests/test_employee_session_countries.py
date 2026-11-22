"""An employee's RUNNING session and the trusted countries (Phase 7b, step 7 item 4;
design calls N188, N192, N205, N207, N303-N315 - the backend's test_country_running.py,
test_country_day_trust.py and test_country_confirm.py, for the portal).

* Every request of a signed-in employee is checked FIRST against where its network
  stands NOW (security.require_inside_country): the files and, with the lookup
  ticked, its remembered answer - nothing waits. Outside under Block without an
  allowance: 401 `outside_country` - NOT an end: the session is not revoked, the
  request does nothing else and is no activity, and the session goes on from a
  trusted network; a network otherwise known is refused too. Outside under Alert,
  or with an allowance: on to N19's check as in 7a. The record: the ONE writer,
  once per session, network and kind, in a short write of its own (the emails
  after its commit) - and a plain read first, so a later request takes no write
  lock. The sign-out is never refused.
* The day trust (N188): a device trusted until the end of the organisation's day -
  a right code typed on it from inside - knows every network inside the trusted
  countries (networks.day_trusted, N19's fourth rule).
* The code to go on (confirm_network): the country check first - from outside
  under Block, the same 401 before any code is looked at; a right code from
  inside gives the day trust.
The real routes run; only the client's address, the clocks and the mail transport
are replaced. The country data is the made-up sample (2.x France, 5.1.0-5.1.5
Germany, 3.x the US, 1.0.16-1.0.31 Japan).
"""
from __future__ import annotations

import logging
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

import app.db as dbm
from app import countries, security, sessions
from app import models as m
from app.accounts import devices, sign_in_watch
from app.config import settings
from app.countries import lookup
from app.main import app
from app.tests import test_employee_sign_in_countries as c
from app.tests.accounts import code_for, secret_of

mail_env, table, clock, people = c.mail_env, c.table, c.clock, c.people          # that module's fixtures
ANN, NOW, PARIS_MIDNIGHT, FIREFOX, CHROME = c.ANN, c.NOW, c.PARIS_MIDNIGHT, c.FIREFOX, c.CHROME
FR_IP, DE_IP, US_IP, US_NET = c.FR_IP, c.DE_IP, c.US_IP, c.US_NET
FR_NET, DE_NET = "2.1.2.0/24", "5.1.4.0/24"
FR2_IP, FR3_IP, US2_IP, US2_NET, JP_IP = "2.1.3.10", "2.1.4.10", "3.200.2.10", "3.200.2.0/24", "1.0.16.10"
SESSION = "/api/portal/auth/session"
KEEPALIVE = "/api/portal/auth/session/keepalive"
CONFIRM = "/api/portal/auth/session/confirm"
LOGOUT = "/api/portal/auth/logout"
REFUSED = ("This network is outside the countries your organisation trusts. An administrator must approve "
           "it. Your administrators have been told.")
RUNNING_OUTSIDE = "Your signed-in account was used from outside the countries your organisation trusts"
RUNNING_BLOCKED = ("Your signed-in account was refused on a network outside the countries your organisation "
                   "trusts")
RUNNING_BLOCKED_IF_YOU = ("If this was you, an administrator of your organisation must allow it first - your "
                          "administrators have been told. You can go on from there once they have allowed "
                          "it.")
OUTSIDE_401, PAUSED_401 = (401, "outside_country"), (401, "confirm_again")


def _signed_in(ip=FR_IP, ua=FIREFOX, email=ANN):
    browser, _, r = c._code_step(ip, email=email, ua=ua)
    assert r.status_code == 200, r.text
    return browser


def _from(browser, ip, ua=FIREFOX, device=True) -> TestClient:
    """The same browser - its User-Agent and cookies, the device cookie too - on another network."""
    other = TestClient(app, client=(ip, 4567), headers={"user-agent": ua})
    names = (security.EMPLOYEE_SESSION_COOKIE, security.EMPLOYEE_CSRF_COOKIE) + (
        (security.DEVICE_COOKIE,) if device else ())
    for name in names:
        if browser.cookies.get(name):
            other.cookies.set(name, browser.cookies.get(name))
    return other


def _said(r) -> tuple:
    return r.status_code, r.json().get("code")


def _csrf(client) -> dict:
    return {security.CSRF_HEADER: client.cookies.get(security.EMPLOYEE_CSRF_COOKIE)}


def _session(email=ANN) -> m.PortalSession:
    with dbm.SessionLocal() as db:
        return (db.query(m.PortalSession).filter_by(kind="employee", subject=c._id(email), stage="active")
                .order_by(m.PortalSession.created_at.desc()).first())


def _networks(email=ANN) -> list[tuple]:
    row = _session(email)
    with dbm.SessionLocal() as db:
        return sorted((n.ip_prefix, n.confirmed_at is not None)
                      for n in db.query(m.PortalSessionNetwork).filter_by(session_id=row.id))


def _country_events(email=ANN) -> list[tuple]:
    """(kind, network, detail, listed, queued, session id) of the employee's country events, oldest first."""
    with dbm.SessionLocal() as db:
        rows = (db.query(m.PortalSignInEvent).filter_by(user_id=c._id(email))
                .filter(m.PortalSignInEvent.kind.in_(c.KINDS)).order_by(m.PortalSignInEvent.created_at).all())
        return [(r.kind, r.ip_prefix, r.detail, r.listed_at is not None, r.admins_after is not None,
                 r.session_id) for r in rows]


def _running(email=ANN) -> list[tuple]:
    """(kind, network, detail) of the events a running session wrote."""
    return [(k, n, d) for k, n, d, *_ in _country_events(email) if (d or {}).get("running")]


def _headlines(email=ANN) -> list[str]:
    return c._headlines(email)


def _code() -> str:
    return code_for(secret_of(ANN))


def _remember(network, country):
    with dbm.SessionLocal() as db:
        db.add(m.PortalNetworkCountry(network=network, country=country, answered_at=lookup._now()))
        db.commit()


@pytest.fixture
def service(monkeypatch):
    """A lookup service on this portal - its opener refuses: nothing may be asked here."""
    class _Refuses:
        def open(self, req, timeout=None):
            raise AssertionError(f"nothing is asked in these tests: {req.full_url}")
    monkeypatch.setattr(lookup, "_OPENER", _Refuses())
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP", "ipinfo")
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_KEY", "test-lookup-token")
    lookup.clear()
    yield
    lookup.clear()


# --- Block: the request is refused, the session goes on -------------------------------------------------
def test_block_refuses_a_request_from_outside_and_the_session_goes_on_from_home(people, clock):
    browser = _signed_in()                                     # no setting yet: nothing trusted
    c._set("block")
    before = _session()
    clock[0] += timedelta(minutes=2)                          # a touch would be due
    away = _from(browser, US_IP)
    r = away.get(SESSION)
    assert _said(r) == OUTSIDE_401 and r.json()["detail"] == REFUSED
    row = _session()
    assert row.revoked_at is None and row.last_seen_at == before.last_seen_at        # no end, no activity
    assert _networks() == []                                                        # no N19 note either
    assert _running() == [("blocked_country", US_NET, {"country": "US", "outside": ["US"], "running": True,
                                                       "admins": True})]
    [(_, _, _, listed, queued, sid)] = _country_events()
    assert listed and queued and sid == row.id
    assert _headlines() == [RUNNING_BLOCKED]
    body = c._body(RUNNING_BLOCKED)
    assert RUNNING_BLOCKED_IF_YOU in body and "From: United States (US)" in body
    assert "Trusted countries: France (FR) and Germany (DE)" in body
    assert browser.get(SESSION).status_code == 200                                  # home goes on


def test_a_known_network_outside_is_still_refused(people, clock):
    _signed_in(ip=US_IP)                                      # a trip last month: the US network is known
    clock[0] += timedelta(minutes=5)
    browser = _signed_in()
    assert _from(browser, US_IP).get(SESSION).status_code == 200                    # 7a: known
    c._set("block")
    assert _said(_from(browser, US_IP).get(SESSION)) == OUTSIDE_401


def test_the_record_is_once_per_session_network_and_kind_and_later_requests_take_no_write_lock(
        people, clock, monkeypatch):
    browser = _signed_in()
    c._set("block")
    writes, real = [], security.side_write
    monkeypatch.setattr(security, "side_write",
                        lambda db, write, ms: (writes.append(ms), real(db, write, ms))[1])
    away = _from(browser, US_IP)
    for _ in range(4):
        clock[0] += timedelta(seconds=30)
        assert _said(away.get(SESSION)) == OUTSIDE_401
    assert writes == [sessions.TOUCH_WAIT_MS]                 # the first request's side write; then reads
    assert len(_country_events()) == 1 and _headlines() == [RUNNING_BLOCKED]
    assert _said(_from(browser, US2_IP).get(SESSION)) == OUTSIDE_401                # another network: its own
    assert [(k, n) for k, n, _ in _running()] == [("blocked_country", US_NET), ("blocked_country", US2_NET)]


def test_the_sign_out_is_never_refused(people):
    browser = _signed_in()
    c._set("block")
    away = _from(browser, US_IP)
    r = away.post(LOGOUT, headers=_csrf(away))
    assert r.status_code == 200 and _session().revoked_reason == "signed_out"
    assert _country_events() == []


def test_the_lookups_remembered_answer_puts_the_sessions_own_network_outside(people, service):
    browser = _signed_in()
    c._set("block", second=True)
    _remember(FR_NET, "US")
    assert _said(browser.get(SESSION)) == OUTSIDE_401
    assert _running() == [("blocked_country", FR_NET, {"country": "FR", "second": "US", "outside": ["US"],
                                                       "running": True, "admins": True})]


def test_without_the_tick_the_remembered_answer_is_not_used(people, service):
    browser = _signed_in()
    c._set("block")
    _remember(FR_NET, "US")
    assert browser.get(SESSION).status_code == 200 and _country_events() == []


def test_without_a_service_on_this_portal_the_remembered_answer_is_not_used(people):
    browser = _signed_in()
    c._set("block", second=True)                               # ticked - but this portal has no service
    _remember(FR_NET, "US")
    assert browser.get(SESSION).status_code == 200 and _country_events() == []


def test_a_busy_database_skips_the_record_and_the_next_request_writes_it(people, monkeypatch, caplog):
    browser = _signed_in()
    c._set("block")
    real, calls = security.side_write, []

    def busy_once(db, write, ms):
        calls.append(ms)
        if len(calls) == 1:
            db.rollback()
            raise OperationalError("UPDATE portal_sessions", {}, Exception("database is locked"))
        return real(db, write, ms)
    monkeypatch.setattr(security, "side_write", busy_once)
    away = _from(browser, US_IP)
    with caplog.at_level(logging.WARNING, logger="app.security"):
        assert _said(away.get(SESSION)) == OUTSIDE_401                              # refused all the same
    assert _country_events() == []
    assert any("not put on record" in rec.getMessage() for rec in caplog.records)
    assert _said(away.get(SESSION)) == OUTSIDE_401
    assert [k for k, *_ in _country_events()] == ["blocked_country"]


# --- what comes before the check, and what is no running session --------------------------------------
def test_a_service_token_this_server_cannot_read_fails_no_request(people, monkeypatch):
    """D2 (N443): every request's country check reads the copy alone, never the service token it does not
    use - with a new PORTAL_ENCRYPTION_KEY set without the rotation (the token cannot be decrypted), the
    employees' requests go on as before (before: each one failed, decrypting the token)."""
    from cryptography.fernet import Fernet

    from app.tests.conftest import set_setting
    browser = _signed_in()
    c._set("block")
    set_setting(pa_service_token="svc-token")                       # encrypted with the key of now
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", "")
    assert browser.get(SESSION).status_code == 200                               # inside: on as before
    assert _said(_from(browser, US_IP).get(SESSION)) == OUTSIDE_401              # outside: refused as before


def test_a_cookie_request_without_the_csrf_value_is_refused_before_the_country_check(people):
    browser = _signed_in()
    c._set("block")
    r = _from(browser, US_IP).post(KEEPALIVE)                 # a state change without its CSRF value
    assert r.status_code == 403 and _country_events() == []


def test_another_browser_from_outside_under_block_ends_the_session_as_anywhere(people):
    browser = _signed_in()
    c._set("block")
    assert _said(_from(browser, US_IP, ua=CHROME).get(SESSION)) == (401, "different_browser")
    assert _country_events() == []


def test_a_closed_account_is_refused_before_the_country_check(people):
    browser = _signed_in()
    c._set("block")
    with dbm.SessionLocal() as db:
        db.get(m.PortalUser, c._id(ANN)).status = m.STATUS_DEPARTED
        db.commit()
    assert _from(browser, US_IP).get(SESSION).status_code == 403 and _country_events() == []


def test_outside_country_is_no_end(people):
    assert sessions.OUTSIDE_COUNTRY not in security.END_REASONS
    assert security.end_reason("outside_country") == "signed_out"       # PhishAwareness never ends one so


# --- Alert, and an allowance: on to N19's check -------------------------------------------------------
def test_alert_puts_it_on_record_and_goes_on_to_the_network_check(people):
    browser = _signed_in()
    c._set("alert")
    away = _from(browser, US_IP)
    assert _said(away.get(SESSION)) == PAUSED_401                                   # N19: a new network
    assert _said(away.get(SESSION)) == PAUSED_401
    assert _networks() == [(US_NET, False)]
    assert _running() == [("outside_country", US_NET, {"country": "US", "outside": ["US"], "running": True,
                                                       "admins": True})]
    assert _headlines() == [RUNNING_OUTSIDE]
    assert "If this was you, there is nothing to do." in c._body(RUNNING_OUTSIDE)


def test_alert_on_a_known_network_lets_it_through_on_record(people, clock):
    _signed_in(ip=US_IP)
    clock[0] += timedelta(minutes=5)
    browser = _signed_in()
    c._set("alert")
    assert _from(browser, US_IP).get(SESSION).status_code == 200
    assert [k for k, _, _ in _running()] == ["outside_country"]


def test_an_allowance_lifts_only_block_quietly(people):
    browser = _signed_in()
    c._set("block")
    c._allow(c._id(ANN))
    assert _said(_from(browser, US_IP).get(SESSION)) == PAUSED_401                  # N19 still asks
    [(kind, net, detail, listed, queued, _)] = _country_events()
    assert (kind, net, detail, listed, queued) == ("outside_country", US_NET,
                                                   {"country": "US", "outside": ["US"], "running": True,
                                                    "allowed": True}, False, False)
    assert _headlines() == []


@pytest.mark.parametrize("codes", [["US"], ["US", "JP"]])
def test_a_listed_allowance_with_the_country_lifts_block_quietly(people, codes):
    browser = _signed_in()
    c._set("block")
    c._allow(c._id(ANN), scope="listed", codes=codes)
    assert _said(_from(browser, US_IP).get(SESSION)) == PAUSED_401
    assert [d.get("allowed") for _, _, d in _running()] == [True]


def test_an_allowance_of_other_countries_or_someone_else_covers_nothing(people):
    browser = _signed_in()
    c._set("block")
    c._allow(c._id(ANN), scope="listed", codes=["JP"])
    c._allow(c._id("bob@acme.test"))
    assert _said(_from(browser, US_IP).get(SESSION)) == OUTSIDE_401


def test_a_session_let_in_under_alert_is_refused_once_it_turns_to_block_and_told(people, clock):
    _signed_in(ip=US_IP)
    clock[0] += timedelta(minutes=5)
    browser = _signed_in()
    c._set("alert")
    away = _from(browser, US_IP)
    assert away.get(SESSION).status_code == 200
    c._set("block")
    clock[0] += timedelta(minutes=1)
    assert _said(away.get(SESSION)) == OUTSIDE_401
    assert [k for k, _, _ in _running()] == ["outside_country", "blocked_country"]
    assert [h for h in _headlines() if h.startswith("Your signed-in")] == sorted([RUNNING_OUTSIDE,
                                                                                  RUNNING_BLOCKED])


def test_an_ended_allowance_refuses_again(people, clock):
    browser = _signed_in()
    c._set("block")
    c._allow(c._id(ANN), until=NOW + timedelta(minutes=20))
    away = _from(browser, US_IP)
    assert _said(away.get(SESSION)) == PAUSED_401
    clock[0] = NOW + timedelta(minutes=20)                     # the allowance's end: over
    assert _said(away.get(SESSION)) == OUTSIDE_401
    assert [k for k, _, _ in _running()] == ["outside_country", "blocked_country"]


# --- as today -------------------------------------------------------------------------------------------
@pytest.mark.parametrize("how", ["no copy", "off", "this install", "no data"])
def test_without_the_check_it_is_as_today(people, monkeypatch, how):
    browser = _signed_in()
    if how == "off":
        c._set("off")
    elif how == "this install":
        c._set("block")
        monkeypatch.setattr(settings, "SIGN_IN_COUNTRIES", "off")
    elif how == "no data":
        c._set("block")
        monkeypatch.setattr(countries, "_table", None)
    assert _said(_from(browser, US_IP).get(SESSION)) == PAUSED_401                  # 7a's N19, nothing more
    assert _country_events() == []


def test_inside_it_is_as_today(people):
    browser = _signed_in()
    c._set("block")
    assert _said(_from(browser, DE_IP).get(SESSION)) == PAUSED_401                  # a new network, no trust
    assert browser.get(SESSION).status_code == 200
    assert _country_events() == []


def test_a_request_with_no_address_is_not_checked(people, monkeypatch):
    from app.accounts import networks, trusted_countries
    monkeypatch.setattr(trusted_countries, "_no_address", [None, 0])       # its lines are said once a day:
    monkeypatch.setattr(networks, "_no_address_said", False)              # leave them as they were
    browser = _signed_in()
    c._set("block")
    other = TestClient(app, client=("testclient", 4567), headers={"user-agent": FIREFOX})
    for name in (security.EMPLOYEE_SESSION_COOKIE, security.EMPLOYEE_CSRF_COOKIE):
        other.cookies.set(name, browser.cookies.get(name))
    assert other.get(SESSION).status_code == 200 and _country_events() == []


# --- S4: a session's outside events an hour, at most ----------------------------------------------------
def test_a_session_on_many_networks_outside_is_put_on_record_at_most_so_often_an_hour(people, clock, caplog):
    browser = _signed_in()
    c._set("block")
    sign_in_watch._over_said[:] = [None, 0]
    with caplog.at_level(logging.WARNING, logger="app.accounts.sign_in_watch"):
        for i in range(sign_in_watch.OUTSIDE_PER_SESSION_HOUR + 2):
            assert _said(_from(browser, f"3.201.{i}.10").get(SESSION)) == OUTSIDE_401   # refused, each
    assert len(_running()) == sign_in_watch.OUTSIDE_PER_SESSION_HOUR
    assert sum("no more of them are put on record" in rec.getMessage() for rec in caplog.records) == 1
    for _ in range(3):                                         # the next hour (the session kept alive)
        clock[0] += timedelta(minutes=20, seconds=1)
        assert browser.get("/api/portal/me").status_code == 200
    assert _said(_from(browser, "3.202.0.10").get(SESSION)) == OUTSIDE_401
    assert len(_running()) == sign_in_watch.OUTSIDE_PER_SESSION_HOUR + 1


def test_past_the_cap_a_request_takes_no_write_lock(people, clock, monkeypatch, caplog):
    """FX6 (the late python review's P3, N427): a network the cap left off the
    record finds no row in the plain read, so the request reads the session's
    count as well (sign_in_watch.past_the_cap) and takes no write lock: the
    writer and the employee's lock are not reached. The setting applies all
    the same, and the cap's line is said once."""
    browser = _signed_in()
    c._set("block")
    monkeypatch.setattr(sign_in_watch, "_over_said", [None, 0])
    cap = sign_in_watch.OUTSIDE_PER_SESSION_HOUR
    with caplog.at_level(logging.WARNING, logger="app.accounts.sign_in_watch"):
        for i in range(cap):                                               # the hour's cap, used up
            assert _said(_from(browser, f"3.201.{i}.10").get(SESSION)) == OUTSIDE_401
        assert len(_running()) == cap
        writers, locks = [], []
        writer, lock = sign_in_watch.outside_country, sessions.lock_subject
        monkeypatch.setattr(sign_in_watch, "outside_country",
                            lambda *a, **kw: (writers.append(kw["network"]), writer(*a, **kw))[1])
        monkeypatch.setattr(sessions, "lock_subject", lambda *a: (locks.append(a[1:]), lock(*a))[1])
        away = _from(browser, "3.209.0.10")                                # ONE more network, again and again
        for _ in range(5):
            clock[0] += timedelta(seconds=5)
            assert _said(away.get(SESSION)) == OUTSIDE_401                 # the setting applies all the same
    assert writers == [] and locks == []                                   # no side write, no write lock
    assert len(_running()) == cap
    assert sum("no more of them are put on record" in rec.getMessage() for rec in caplog.records) == 1


# --- the day trust (N188) -------------------------------------------------------------------------------
def _trusted_session(clock, at=NOW):
    """Ann signed in from France under Block: her device is trusted until midnight in Paris."""
    clock[0] = at
    c._set("block")
    browser = _signed_in()
    assert c._trusted() == [PARIS_MIDNIGHT]
    return browser


def test_a_trusted_device_moves_between_trusted_networks_and_is_paused_after_midnight(people, clock):
    browser = _trusted_session(clock, at=PARIS_MIDNIGHT - timedelta(minutes=20))
    for ip in (DE_IP, FR2_IP):
        clock[0] += timedelta(minutes=5)
        assert _from(browser, ip).get(SESSION).status_code == 200                   # no code asked
    assert _networks() == []
    clock[0] = PARIS_MIDNIGHT + timedelta(minutes=1)
    assert _said(_from(browser, FR3_IP).get(SESSION)) == PAUSED_401                 # a new day


def test_the_edge_of_trusted_until(people, clock):
    browser = _trusted_session(clock, at=PARIS_MIDNIGHT - timedelta(minutes=10))
    clock[0] = PARIS_MIDNIGHT - timedelta(seconds=1)
    assert _from(browser, DE_IP).get(SESSION).status_code == 200
    clock[0] = PARIS_MIDNIGHT                                 # the moment itself is the next day
    assert _said(_from(browser, FR2_IP).get(SESSION)) == PAUSED_401


def test_no_device_cookie_no_day_trust(people, clock):
    browser = _trusted_session(clock)
    assert _said(_from(browser, DE_IP, device=False).get(SESSION)) == PAUSED_401


def test_another_employees_trusted_device_is_no_trust(people, clock):
    browser = _trusted_session(clock)
    c._set("off")
    bob = _signed_in(email="bob@acme.test")                   # Bob's own session: no trust of his
    bob_away = _from(bob, DE_IP, device=False)
    bob_away.cookies.set(security.DEVICE_COOKIE, browser.cookies.get(security.DEVICE_COOKIE))   # Ann's
    c._set("block")
    assert _said(bob_away.get(SESSION)) == PAUSED_401


def test_a_device_cookie_copied_into_another_browser_is_no_trust(people, clock):
    firefox = _trusted_session(clock)                          # Ann's Firefox device: trusted
    c._set("off")
    clock[0] += timedelta(minutes=1)
    chrome = _signed_in(ua=CHROME)                             # her Chrome session (no trust: Off)
    c._set("block")
    away = _from(chrome, DE_IP, ua=CHROME, device=False)
    away.cookies.set(security.DEVICE_COOKIE, firefox.cookies.get(security.DEVICE_COOKIE))   # copied in
    assert _said(away.get(SESSION)) == PAUSED_401


def test_no_trust_given_no_day_trust(people):
    browser = _signed_in()                                     # signed in with no setting: nothing trusted
    c._set("block")
    assert _said(_from(browser, DE_IP).get(SESSION)) == PAUSED_401


def test_outside_the_trusted_countries_the_day_trust_does_not_count(people, clock):
    browser = _trusted_session(clock)
    c._set("alert")
    assert _said(_from(browser, US_IP).get(SESSION)) == PAUSED_401                  # Alert: N19 asks
    assert [k for k, _, _ in _running()] == ["outside_country"]


def test_outside_by_the_lookups_remembered_answer_the_day_trust_does_not_count(people, clock, service):
    browser = _trusted_session(clock)
    c._set("alert", second=True)
    _remember(DE_NET, "US")
    assert _said(_from(browser, DE_IP).get(SESSION)) == PAUSED_401


@pytest.mark.parametrize("how", ["off", "no data"])
def test_off_or_no_data_keeps_7as_rule_exactly(people, clock, monkeypatch, how):
    browser = _trusted_session(clock)
    if how == "off":
        c._set("off")
    else:
        monkeypatch.setattr(countries, "_table", None)
    assert _said(_from(browser, DE_IP).get(SESSION)) == PAUSED_401


def test_the_device_is_looked_up_only_for_a_network_not_known(people, clock, monkeypatch):
    browser = _trusted_session(clock)
    looked, real = [], devices.of_browser
    monkeypatch.setattr(devices, "of_browser", lambda *a, **k: (looked.append(a[2]), real(*a, **k))[1])
    assert browser.get(SESSION).status_code == 200            # the session's own network
    assert looked == []
    assert _from(browser, DE_IP).get(SESSION).status_code == 200
    assert len(looked) == 1


# --- the code to go on (confirm_network) ---------------------------------------------------------------
def _totp(email=ANN) -> m.PortalUserTotp:
    with dbm.SessionLocal() as db:
        return db.query(m.PortalUserTotp).filter_by(user_id=c._id(email)).one()


def test_the_code_to_go_on_from_outside_under_block_is_refused_before_any_code_is_looked_at(people):
    browser = _signed_in()
    c._set("block")
    away = _from(browser, US_IP)
    used = _totp().last_used_step
    for code in ("000000", _code()):
        r = away.post(CONFIRM, json={"code": code}, headers=_csrf(away))
        assert _said(r) == OUTSIDE_401 and r.json()["detail"] == REFUSED
    totp = _totp()
    assert totp.last_used_step == used and totp.failed_count == 0                  # nothing looked at
    assert _networks() == [] and _session().revoked_at is None
    assert [k for k, _, _ in _running()] == ["blocked_country"]


def test_a_right_code_from_inside_gives_the_day_trust(people, clock):
    browser = _signed_in()                                     # no setting at the sign-in: no trust
    c._set("block")
    away = _from(browser, DE_IP)
    assert _said(away.get(SESSION)) == PAUSED_401
    assert away.post(CONFIRM, json={"code": _code()}, headers=_csrf(away)).json() == {"status": "ok"}
    assert c._trusted() == [PARIS_MIDNIGHT] and _networks() == [(DE_NET, True)]
    assert _from(browser, FR2_IP).get(SESSION).status_code == 200                  # the day trust


def test_a_right_code_from_outside_confirms_the_network_only(people):
    browser = _signed_in()
    c._set("alert")
    away = _from(browser, US_IP)
    assert _said(away.get(SESSION)) == PAUSED_401
    assert away.post(CONFIRM, json={"code": _code()}, headers=_csrf(away)).json() == {"status": "ok"}
    assert c._trusted() == [None] and _networks() == [(US_NET, True)]
    assert away.get(SESSION).status_code == 200


def test_a_right_code_with_the_setting_off_gives_no_day_trust(people):
    browser = _signed_in()
    away = _from(browser, DE_IP)
    assert away.post(CONFIRM, json={"code": _code()}, headers=_csrf(away)).json() == {"status": "ok"}
    assert c._trusted() == [None]


def test_a_wrong_code_gives_no_day_trust(people):
    browser = _signed_in()
    c._set("block")
    away = _from(browser, DE_IP)
    r = away.post(CONFIRM, json={"code": "000000"}, headers=_csrf(away))
    assert _said(r) == (403, "wrong_code") and c._trusted() == [None]


def test_the_day_trust_goes_only_to_the_device_of_this_browser(people):
    browser = _signed_in()
    c._set("block")
    away = _from(browser, DE_IP, device=False)                # no device cookie: no row is made
    assert away.post(CONFIRM, json={"code": _code()}, headers=_csrf(away)).json() == {"status": "ok"}
    assert c._trusted() == [None]
    with dbm.SessionLocal() as db:
        assert db.query(m.PortalDevice).count() == 1


def test_the_code_to_go_on_needs_no_code_on_a_trusted_device(people, clock):
    browser = _trusted_session(clock)
    away = _from(browser, DE_IP)
    used = _totp().last_used_step
    assert away.post(CONFIRM, json={"code": "000000"}, headers=_csrf(away)).json() == {"status": "ok"}
    assert _totp().last_used_step == used and _networks() == []
