"""The code again on an unknown network, for the portal's ADMINISTRATORS (Phase 7a,
design call N19 - the user's Gate 1 answer Q1; the employees' side is
test_employee_session_networks.py).

* An admin request from a network (sessions.ip_prefix) that is not the session's own,
  that THIS session has not confirmed, and that none of the admin's completed portal
  sign-ins used in the last 90 days is PAUSED: a 401 `confirm_again` - the session is
  not ended, the request did nothing: no activity, and PhishAwareness is not asked
  about the session either. The first paused request notes the network.
* POST /api/portal/admin/auth/session/confirm with the admin's OWN code, typed FROM
  that network: PhishAwareness checks it (its portal step-up, `at` "network" - the
  portal keeps no copy of an admin's key); right - that network is let in for this
  session. A network already known goes on at once - no code asked for.
* A wrong code is counted for that network (PhishAwareness counts it on the admin's
  account and records it); the 5th from one network ends the session
  (`network_code_failed`) and PhishAwareness is told why - it ends its session too and
  tells the admin and their administrators. A lock, an unreachable PhishAwareness, an
  ended session there: passed on as they come, nothing counted here.
* Not paused: the sign-out, and the confirm request itself.
* After the admin's "This wasn't me" - said at PhishAwareness, which tells the portal when
  (review S1's gap for the administrators - FX31, N129) - the networks of their portal
  sign-ins made before it are new again.
"""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

import app.db as dbm
from app import models as m
from app import pa_client as pa
from app import security, sessions
from app.main import app
from app.tests import test_employee_sign_in_watch as w
from app.tests.accounts import admin_sign_in
from app.tests.test_admin_session_browser import WHERE

mail_env, clock = w.mail_env, w.clock
FIREFOX, HOME, CAFE, CAFE_NET = w.FIREFOX, w.HOME, w.CAFE, w.CAFE_NET
_browser = w._browser

SESSION = "/api/portal/admin/auth/session"
OVERVIEW = "/api/portal/admin/overview"
LOGOUT = "/api/portal/admin/auth/logout"
CONFIRM = "/api/portal/admin/auth/session/confirm"
ADMIN = "ops@acme.test"
HOME_TOO, TRAVEL, TRAVEL_NET = "198.51.100.200", "192.0.2.5", "192.0.2.0/24"


def _signed_in(ip=HOME) -> TestClient:
    browser = _browser(ip=ip)
    admin_sign_in(browser, ADMIN)
    return browser


def _from(browser, ip) -> TestClient:
    """The same browser - its User-Agent and cookies - on another network."""
    other = TestClient(app, client=(ip, 4567), headers={"user-agent": FIREFOX})
    for name in (security.ADMIN_SESSION_COOKIE, security.ADMIN_CSRF_COOKIE):
        other.cookies.set(name, browser.cookies.get(name))
    return other


def _confirm(client, code="123456", csrf=True):
    headers = {security.CSRF_HEADER: client.cookies.get(security.ADMIN_CSRF_COOKIE)} if csrf else {}
    return client.post(CONFIRM, json={"code": code}, headers=headers)


def _row() -> m.PortalSession:
    with dbm.SessionLocal() as db:
        return (db.query(m.PortalSession).filter_by(kind="admin").order_by(m.PortalSession.created_at.desc())
                .first())


def _backend_token():
    """The PhishAwareness token the admin's newest session holds (a deferred column: read in a session)."""
    with dbm.SessionLocal() as db:
        return (db.query(m.PortalSession).filter_by(kind="admin").order_by(m.PortalSession.created_at.desc())
                .first().backend_token)


def _networks() -> list[tuple]:
    row = _row()
    with dbm.SessionLocal() as db:
        return sorted((n.ip_prefix, n.confirmed_at is not None, n.misses)
                      for n in db.query(m.PortalSessionNetwork).filter_by(session_id=row.id))


def _paused(r) -> bool:
    return (r.status_code, r.json().get("code")) == (401, "confirm_again")


def _events() -> int:
    with dbm.SessionLocal() as db:
        return db.query(m.PortalSignInEvent).count()


# --- what is known, what pauses ------------------------------------------------------------------
def test_the_sign_ins_own_network_goes_on(fake_pa):
    browser = _signed_in()
    assert browser.get(OVERVIEW).status_code == 200
    assert _from(browser, HOME_TOO).get(OVERVIEW).status_code == 200            # the same /24
    assert _networks() == []


def test_a_new_network_pauses_the_session_without_asking_phishawareness(fake_pa, clock):
    browser = _signed_in()
    before = _row()
    checks = len(fake_pa.checks)
    clock.advance(minutes=5)                                                   # a re-check would be due
    away = _from(browser, CAFE)
    r = away.get(OVERVIEW)
    assert _paused(r) and r.json()["detail"] == security.ENDED_SENTENCES["confirm_again"]
    assert _paused(away.get(SESSION))                                          # still, and noted once
    assert _networks() == [(CAFE_NET, False, 0)]
    row = _row()
    assert row.revoked_at is None and row.last_seen_at == before.last_seen_at  # no activity
    assert len(fake_pa.checks) == checks                                       # PhishAwareness not asked
    assert _events() == 0                                                      # the admins' are PA's
    assert browser.get(OVERVIEW).status_code == 200                            # the owner goes on


def test_a_network_an_earlier_sign_in_of_the_admin_used_is_known(fake_pa, clock):
    _signed_in(ip=CAFE)                                                        # yesterday, from the cafe
    clock.advance(hours=20)
    browser = _signed_in()
    assert _from(browser, CAFE).get(OVERVIEW).status_code == 200


def test_the_sign_out_is_not_paused(fake_pa):
    browser = _signed_in()
    away = _from(browser, CAFE)
    r = away.post(LOGOUT, headers={security.CSRF_HEADER: away.cookies.get(security.ADMIN_CSRF_COOKIE)})
    assert r.status_code == 200 and _row().revoked_reason == "signed_out"


# --- the code from there ----------------------------------------------------------------------------
def test_the_admins_code_from_there_lets_that_network_in(fake_pa):
    browser = _signed_in()
    away = _from(browser, CAFE)
    assert _paused(away.get(OVERVIEW))
    token = _backend_token()
    r = _confirm(away)
    assert (r.status_code, r.json()) == (200, {"status": "ok"})
    assert fake_pa.step_ups[-1] == (token, "123456", None) and fake_pa.step_up_ats[-1] == "network"
    assert fake_pa.step_up_bases[-1] == _row().pa_base_url
    assert _networks() == [(CAFE_NET, True, 0)]
    assert away.get(OVERVIEW).status_code == 200
    assert _paused(_from(browser, TRAVEL).get(OVERVIEW))                       # that network only


def test_a_known_network_goes_on_without_asking_for_a_code(fake_pa):
    browser = _signed_in()
    r = _confirm(browser, code="000000")
    assert (r.status_code, r.json()) == (200, {"status": "ok"}) and fake_pa.step_ups == []


def test_the_confirmation_needs_the_csrf_value(fake_pa):
    away = _from(_signed_in(), CAFE)
    assert _confirm(away, csrf=False).status_code == 403
    assert fake_pa.step_ups == []


def test_a_wrong_code_is_refused_and_counted_for_that_network(fake_pa):
    away = _from(_signed_in(), CAFE)
    r = _confirm(away, "000000")
    assert (r.status_code, r.json()["code"]) == (403, "wrong_code")
    assert _networks() == [(CAFE_NET, False, 1)] and _row().revoked_at is None
    assert fake_pa.step_up_ats == ["network"]


def test_five_wrong_codes_from_one_network_end_it_and_phishawareness_is_told_why(fake_pa):
    browser = _signed_in()
    away = _from(browser, CAFE)
    token = _backend_token()
    for _ in range(4):
        assert _confirm(away, "000000").status_code == 403
    r = _confirm(away, "000000")
    assert (r.status_code, r.json()["code"]) == (401, "network_code_failed")
    assert r.json()["detail"].endswith("If that wasn't you, go to Security in the PhishAwareness console. "
                                       + WHERE)                                          # G2-F 1
    row = _row()
    assert row.revoked_reason == "network_code_failed"
    assert fake_pa.whys == [(token, "network_code_failed", "Firefox on Windows", CAFE_NET)]
    assert fake_pa.ended[token] == ("network_code_failed", None)
    again = browser.get(OVERVIEW).json()
    assert again == {"detail": r.json()["detail"], "code": "network_code_failed"}   # the owner too


def test_wrong_codes_from_two_networks_are_counted_apart(fake_pa):
    browser = _signed_in()
    for ip in (CAFE, TRAVEL):
        away = _from(browser, ip)
        for _ in range(4):
            assert _confirm(away, "000000").status_code == 403
    assert _networks() == [(TRAVEL_NET, False, 4), (CAFE_NET, False, 4)]
    assert _row().revoked_at is None and fake_pa.whys == []


def test_a_lock_is_passed_on_and_counts_nothing_here(fake_pa):
    away = _from(_signed_in(), CAFE)
    assert _paused(away.get(OVERVIEW))
    fake_pa.step_up_refusal = pa.PAStepRefused(429, "locked", "Too many wrong codes.", retry_after="900",
                                               until="2026-10-28T10:00:00+00:00")
    r = _confirm(away, "000000")
    assert (r.status_code, r.json()["code"]) == (429, "locked")
    assert r.json()["until"] == "2026-10-28T10:00:00+00:00" and r.headers["retry-after"] == "900"
    assert _networks() == [(CAFE_NET, False, 0)]


def test_while_phishawareness_is_away_nothing_is_counted(fake_pa):
    away = _from(_signed_in(), CAFE)
    assert _paused(away.get(OVERVIEW))
    fake_pa.step_up_refusal = pa.PAUnavailable("PhishAwareness is unavailable")
    r = _confirm(away, "000000")
    assert r.status_code == 503 and r.headers["retry-after"] == "30"
    assert _networks() == [(CAFE_NET, False, 0)] and _row().revoked_at is None


def test_a_session_phishawareness_ended_ends_here_too(fake_pa):
    away = _from(_signed_in(), CAFE)
    fake_pa.end(_backend_token(), "password_changed")
    r = _confirm(away, "000000")
    assert (r.status_code, r.json()["code"]) == (401, "password_changed")
    assert _row().revoked_reason == "password_changed" and fake_pa.whys == []


def test_two_last_wrong_codes_at_once_tell_phishawareness_once(fake_pa, monkeypatch):
    """Both found the session before either ended it: only the one whose end
    was written tells."""
    browser = _signed_in()
    away = _from(browser, CAFE)
    for _ in range(4):
        _confirm(away, "000000")
    with dbm.SessionLocal() as db:
        row = db.query(m.PortalSession).filter_by(kind="admin").one()
        assert row.backend_token                                   # deferred: loaded before it is detached
        db.expunge(row)
    # PhishAwareness had answered both before either told it of the end
    fake_pa.step_up_refusal = pa.PAStepRefused(403, "wrong_code", "That code is not right.")
    real = sessions.find
    monkeypatch.setattr(sessions, "find", lambda db, token, kind, **kw: row if kind == "admin" else
                        real(db, token, kind, **kw))
    assert _confirm(away, "000000").json()["code"] == "network_code_failed"
    assert _confirm(away, "000000").status_code == 403             # ended by the other: told by it only
    assert [why for _, why, *_ in fake_pa.whys] == ["network_code_failed"]


def test_the_session_ends_here_when_phishawareness_cannot_be_told(fake_pa, caplog):
    away = _from(_signed_in(), CAFE)
    for _ in range(4):
        _confirm(away, "000000")
    fake_pa.reachable = False
    r = _confirm(away, "000000")
    assert r.json()["code"] == "network_code_failed" and _row().revoked_reason == "network_code_failed"
    assert "could not be told" in caplog.text and _backend_token() is None


def test_without_a_phishawareness_token_to_ask_with_the_session_ends(fake_pa):
    away = _from(_signed_in(), CAFE)
    with dbm.SessionLocal() as db:
        db.query(m.PortalSession).filter_by(kind="admin").update({"backend_token": None})
        db.commit()
    r = _confirm(away, "123456")
    assert (r.status_code, r.json()["code"]) == (401, "signed_out")
    assert _row().revoked_reason == "signed_out" and fake_pa.step_ups == []


def test_the_confirm_needs_a_live_admin_session(fake_pa, client):
    assert client.post(CONFIRM, json={"code": "123456"}).status_code == 401
    assert fake_pa.step_ups == []


def test_an_employee_session_is_no_admin_session(fake_pa, client):
    from app.tests.accounts import make_employee, sign_in
    make_employee(fake_pa, "ann@acme.test")
    sign_in(client, "ann@acme.test")
    assert client.post(CONFIRM, json={"code": "123456"}).status_code == 401


def test_a_long_or_empty_code_is_refused_before_anything(fake_pa):
    away = _from(_signed_in(), CAFE)
    assert _confirm(away, "").status_code == 422 and _confirm(away, "1" * 65).status_code == 422
    assert fake_pa.step_ups == []


def test_the_pause_and_its_code_leave_the_clock_alone(fake_pa, clock):
    browser = _signed_in()
    before = _row().last_seen_at
    clock.advance(minutes=1, seconds=5)                                        # a touch would be due
    away = _from(browser, CAFE)
    assert _confirm(away).status_code == 200
    assert _row().last_seen_at == before                                       # the confirm is no activity
    assert away.get(OVERVIEW).status_code == 200
    assert _row().last_seen_at > before                                        # the next request is
    assert _row().last_seen_at - before >= timedelta(minutes=1)


# --- after the admin's "This wasn't me" at PhishAwareness (review S1's gap - FX31, N129) ---------------
def _z(at) -> str:
    """A time as PhishAwareness's answers carry it (ISO 8601, UTC as "Z")."""
    return at.isoformat().replace("+00:00", "Z")


def _report(fake_pa, clock):
    """The admin says "This wasn't me" in PhishAwareness's console, now by ITS clock: every
    sign-in of theirs there ends, and its answers carry the time from then on."""
    fake_pa.reported[ADMIN] = _z(clock() + fake_pa.skew)
    for token in fake_pa.sessions:
        fake_pa.end(token, "reported")


def _unreadable(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records
            if r.name == "app.pa_client" and "unreadable" in r.getMessage()]


def test_after_this_wasnt_me_the_networks_of_earlier_sign_ins_are_new_again(fake_pa, clock):
    """Review S1 for the portal's ADMINISTRATORS: "This wasn't me" is said at PhishAwareness,
    which tells the portal when - the sign-in's answer and every check's carry `reported_at`.
    The networks of the admin's portal sign-ins made before it (at that same instant too) are
    new again: a stolen cookie of the admin's NEXT session, replayed from where the reported
    sign-in came, is paused for the code - from its first request on."""
    _signed_in(ip=CAFE)                                        # someone with the password and a code
    _report(fake_pa, clock)                                    # said at that same moment
    clock.advance(minutes=20)
    browser = _signed_in()                                     # the owner, with their new password
    assert _paused(_from(browser, CAFE).get(OVERVIEW))         # the reported sign-in's network: new again
    assert browser.get(OVERVIEW).status_code == 200            # ... the owner goes on at home


def test_with_no_report_an_earlier_sign_ins_network_stays_known(fake_pa, clock, caplog, monkeypatch):
    # the log's "said once" afresh: an earlier answer must not hide a null called unreadable
    monkeypatch.setattr(pa, "_unreadable_said", False, raising=False)
    fake_pa.reported[ADMIN] = None                             # PhishAwareness: never said
    _signed_in(ip=CAFE)
    clock.advance(minutes=20)
    browser = _signed_in()
    assert _from(browser, CAFE).get(OVERVIEW).status_code == 200
    assert _unreadable(caplog) == []


def test_the_report_is_read_by_this_portals_clock(fake_pa, clock):
    """Two servers' clocks may differ (N122): the portal moves the report's time by the
    difference between its own clock and the answer's `now` (PhishAwareness's). With
    PhishAwareness's 10 minutes behind, a sign-in 2 minutes before the report is still before
    it."""
    fake_pa.skew = -timedelta(minutes=10)
    _signed_in(ip=CAFE)
    clock.advance(minutes=2)
    _report(fake_pa, clock)
    clock.advance(minutes=20)
    browser = _signed_in()
    assert _paused(_from(browser, CAFE).get(OVERVIEW))


def test_a_sign_in_after_the_report_makes_its_network_known_whatever_the_clocks(fake_pa, clock):
    """... and with PhishAwareness's 10 minutes ahead, the owner's first sign-in 2 minutes after
    the report still counts: their next session may be used from where it came."""
    fake_pa.skew = timedelta(minutes=10)
    _signed_in(ip=CAFE)
    clock.advance(minutes=2)
    _report(fake_pa, clock)
    clock.advance(minutes=2)
    _signed_in(ip=TRAVEL)                                      # the owner's first sign-in after it
    clock.advance(hours=1)
    browser = _signed_in()                                     # ... and the next, at home
    assert _from(browser, TRAVEL).get(OVERVIEW).status_code == 200   # a sign-in after it: known
    assert _paused(_from(browser, CAFE).get(OVERVIEW))               # the reported one's: new again


def test_a_sessions_check_brings_the_report_too(fake_pa, clock):
    """Each check of the session (at most a minute apart) carries it too: a session whose
    sign-in's answer told none (a PhishAwareness from before it, upgraded since) learns it at
    its next check."""
    _signed_in(ip=CAFE)
    clock.advance(minutes=10)
    said = _z(clock())
    clock.advance(minutes=10)
    browser = _signed_in()                                     # its answer: no such field
    assert _from(browser, CAFE).get(OVERVIEW).status_code == 200     # nothing set aside, as before
    fake_pa.reported[ADMIN] = said                             # PhishAwareness tells it from now on
    clock.advance(seconds=61)                                  # ... and is asked again
    assert browser.get(OVERVIEW).status_code == 200
    assert _paused(_from(browser, CAFE).get(OVERVIEW))


@pytest.mark.parametrize("told", [
    {"reported_at": "yesterday"}, {"reported_at": 1730000000}, {"now": "in a moment"},
    {"reported_at": "9999-12-31T23:59:59Z", "now": "2000-01-01T00:00:00Z"},
], ids=["no time", "a number", "no clock", "out of range"])
def test_a_report_this_portal_cannot_read_sets_nothing_aside_and_is_said_once(
        fake_pa, clock, caplog, monkeypatch, told):
    """Never a failed request over it: nothing is set aside, and the log says so once."""
    monkeypatch.setattr(pa, "_unreadable_said", False, raising=False)
    fake_pa.reported[ADMIN] = _z(clock())
    fake_pa.told_as = told
    _signed_in(ip=CAFE)
    clock.advance(minutes=20)
    browser = _signed_in()
    assert _from(browser, CAFE).get(OVERVIEW).status_code == 200
    clock.advance(seconds=61)                                  # ... and at its check
    assert _from(browser, CAFE).get(OVERVIEW).status_code == 200
    assert len(_unreadable(caplog)) == 1
