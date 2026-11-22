"""The code again on an unknown network (Phase 7a, design call N19 - the user's
Gate 1 answer Q1 - and N33-N37).

* A console request from a network (sessions.ip_prefix: /24, /48) that is not
  the session's own (the sign-in's), that THIS session has not confirmed, and
  that none of the person's completed sign-ins (any app) used in the last 90
  days is PAUSED: a 401 `confirm_again` - the session is not ended and the
  request did nothing (no activity either). The first paused request notes the
  network for the session (the upkeep job tells the owner of a pause nobody
  answered).
* POST /auth/session/confirm with the owner's code, typed FROM that network,
  lets that network in for this session. A code typed elsewhere confirms nothing
  there - a network already known is let through at once, no code looked at. A
  recovery code does not confirm (it is for signing in).
* A wrong code is refused, on the record, counted for that network AND on the
  account's lock ladder; the 5th wrong code from one network ends the WHOLE
  session (the owner too, on purpose) and tells the person and their
  administrators (high risk - Q2).
* Paused like any other request: End, Forget and "This wasn't me" too (the
  user's Gate 2 answer A2 - N126 withdrawn; on a known network they ask no code
  of their own - N11).
* Not paused: the sign-out, and the portal's admin sessions (the backend sees
  only the portal server - the portal checks its admins).
"""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

import app.db.base as base
from app.accounts import networks, sessions, sign_in_watch
from app.api import security
from app.db import models as m
from app.main import app
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import link_token, make_user, password_step, recovery_codes_for
from app.tests.test_security_page import NEW_PASSWORD, _resets
from app.tests.test_session_browser import WHERE, _session_row, _thief
from app.tests.test_sign_in_watch import (
    ALERT,
    AWAY,
    CHROME,
    FAR,
    FIREFOX,
    HOME,
    HOME_TOO,
    NOTICE,
    TRAVEL,
    _bodies,
    _browser,
    _code,
    _commit_fails_with,
    _events,
    _org,
    _portal,
    _sign_in,
    _subjects,
)

tid, clock = watch.tid, watch.clock      # its fixtures: an organisation with a portal token, a set clock
A = "/api/v1/auth"
CONFIRM = f"{A}/session/confirm"
V6_HOME, V6_HOME_TOO, V6_AWAY = "2001:db8:1:2::5", "2001:db8:1:ffff::9", "2001:db8:2::1"


def _from(browser, ip, ua=FIREFOX):
    """The same browser - its User-Agent and cookies - on another network."""
    other = _thief(browser.cookies.get("pa_session"), ua=ua, ip=ip)
    other.cookies.set("pa_csrf", browser.cookies.get("pa_csrf"))
    return other


def _confirm(client, code, csrf=True):
    headers = {"X-CSRF-Token": client.cookies.get("pa_csrf")} if csrf else {}
    return client.post(CONFIRM, json={"code": code}, headers=headers)


def _newest(user):
    with base.SessionLocal() as s:
        return s.query(m.AuthSession).filter_by(user_id=user["id"], stage=m.SessionStage.active) \
            .order_by(m.AuthSession.created_at.desc()).first()


def _networks(user):
    row = _newest(user)
    with base.SessionLocal() as s:
        return sorted((n.ip_prefix, n.confirmed_at is not None, n.misses)
                      for n in s.query(m.SessionNetwork).filter_by(session_id=row.id))


def _actions(user, action):
    with base.SessionLocal() as s:
        return [row.detail for row in s.query(m.AuditLog).filter_by(actor=user["email"], action=action)]


def _paused(r):
    return (r.status_code, r.json().get("code")) == (401, "confirm_again")


# --- what is known, what pauses ----------------------------------------------------------------
def test_the_sign_ins_own_network_goes_on_and_notes_nothing(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    assert browser.get(f"{A}/session").status_code == 200
    assert _from(browser, HOME_TOO).get(f"{A}/session").status_code == 200      # the same /24
    assert _networks(user) == []


def test_a_new_network_pauses_the_session_without_ending_it(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    before = len(_subjects(user["email"]))
    away = _from(browser, AWAY)
    r = away.get(f"{A}/session")
    assert _paused(r)
    assert r.json()["detail"] == security.ENDED_SENTENCES[sessions.CONFIRM_AGAIN]
    assert _paused(away.get(f"{A}/session"))                                   # still, and noted once
    assert _networks(user) == [("198.51.100.0/24", False, 0)]
    assert _session_row(user).revoked_at is None
    assert browser.get(f"{A}/session").status_code == 200                      # the owner goes on
    assert len(_subjects(user["email"])) == before                             # nobody told yet
    assert _events(user) == [("network_paused", "console", False, False)]      # the job's, later


def test_a_paused_request_does_nothing_and_is_no_activity(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    last_seen = _session_row(user).last_seen_at
    clock[0] += timedelta(minutes=5)
    away = _from(browser, AWAY)
    assert _paused(away.post(f"{A}/session/keepalive",
                             headers={"X-CSRF-Token": away.cookies.get("pa_csrf")}))
    assert _session_row(user).last_seen_at == last_seen


def test_a_network_a_completed_sign_in_used_goes_on(tid, clock):
    user = make_user(tid, "operator")
    _sign_in(user, clock, _browser(ip=AWAY))                       # an earlier sign-in from AWAY
    clock[0] += timedelta(hours=1)
    browser = _browser()
    _sign_in(user, clock, browser)
    assert _from(browser, AWAY).get(f"{A}/session").status_code == 200
    assert _networks(user) == []


def test_a_network_only_the_password_reached_is_still_new(tid, clock):
    user = make_user(tid, "operator")
    away = _browser(ip=AWAY)
    password_step(away, user["email"], user["password"])          # the password, never the code
    browser = _browser()
    _sign_in(user, clock, browser)
    assert _paused(_from(browser, AWAY).get(f"{A}/session"))


def test_a_network_last_used_more_than_90_days_ago_is_new_again(tid, clock):
    user = make_user(tid, "operator")
    _sign_in(user, clock, _browser(ip=AWAY))
    clock[0] += timedelta(days=91)
    browser = _browser()
    _sign_in(user, clock, browser)
    assert _paused(_from(browser, AWAY).get(f"{A}/session"))


def test_ipv6_is_compared_by_its_48(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser(ip=V6_HOME)
    _sign_in(user, clock, browser)
    assert _from(browser, V6_HOME_TOO).get(f"{A}/session").status_code == 200
    assert _paused(_from(browser, V6_AWAY).get(f"{A}/session"))


def test_the_sign_out_is_never_paused(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    away = _from(browser, AWAY)
    r = away.post(f"{A}/logout", headers={"X-CSRF-Token": away.cookies.get("pa_csrf")})
    assert r.json() == {"status": "logged_out"}
    assert _session_row(user).revoked_reason == "signed_out"


def test_the_portals_admin_sessions_are_left_to_the_portal(tid, clock):
    admin = make_user(tid, "org_admin")
    token = _portal(admin, clock, tid=tid).json()["session_token"]
    for ip in (HOME, TRAVEL, "100.64.7.7"):
        r = TestClient(app, client=(ip, 4567)).get(f"{A}/portal-session",
                                                   headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 200, r.text


def _warnings(monkeypatch) -> list[str]:
    """What networks.py logs as a warning from now on."""
    said = []
    monkeypatch.setattr(networks.log, "warning", lambda msg, *args: said.append(msg % args))
    return said


def test_a_session_notes_at_most_ten_networks_and_every_other_still_pauses(tid, clock, monkeypatch):
    # review S3, N123: one stolen cookie replayed from a pool of networks wrote a row and an
    # event per network - and the owner's email a line per network
    said = _warnings(monkeypatch)
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    for i in range(12):
        clock[0] += timedelta(seconds=1)
        assert _paused(_from(browser, f"198.18.{i}.7").get(f"{A}/session"))
    assert _networks(user) == sorted((f"198.18.{i}.0/24", False, 0) for i in range(10))     # the first ten
    assert _events(user) == [("network_paused", "console", False, False)] * 10
    assert _paused(_from(browser, "198.18.11.7").get(f"{A}/session"))         # still paused, not noted
    assert len(_networks(user)) == 10
    assert said == [f"session {_newest(user).id}: paused on 10 networks - more are still paused, "
                    "but no longer noted (N123)"]                             # once, at the tenth
    assert _session_row(user).revoked_at is None
    assert browser.get(f"{A}/session").status_code == 200                      # the owner goes on


def test_a_busy_database_notes_nothing_and_the_request_is_still_paused(tid, clock, monkeypatch):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    said = _warnings(monkeypatch)

    def busy(db, write, ms):
        raise OperationalError("INSERT", {}, Exception("database is locked"))
    monkeypatch.setattr(base, "side_write", busy)
    assert _paused(_from(browser, AWAY).get(f"{A}/session"))
    assert _networks(user) == [] and _events(user) == []
    assert len(said) == 1 and said[0].startswith("a paused session's network was not noted: ")


def test_a_request_with_no_usable_address_goes_on_and_is_logged_once(tid, clock, monkeypatch):
    # N34: no address - nothing to compare - goes on as known; FX14: no longer in silence
    monkeypatch.setattr(networks, "_no_address_said", False, raising=False)    # as when a process starts
    said = _warnings(monkeypatch)
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    nowhere = _from(browser, "testclient")       # the test client's own default: no IP address
    assert nowhere.get(f"{A}/session").status_code == 200
    assert nowhere.get(f"{A}/session").status_code == 200
    assert _networks(user) == []
    assert len(said) == 1 and "no usable client address" in said[0] and "(N34)" in said[0]  # once


# --- the code from that network ------------------------------------------------------------------
def test_the_right_code_from_that_network_lets_it_in(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    before = len(_subjects(user["email"]))
    away = _from(browser, AWAY)
    assert _paused(away.get(f"{A}/session"))
    r = _confirm(away, _code(user["totp_secret"], clock))
    assert (r.status_code, r.json()) == (200, {"status": "ok"})
    assert away.get(f"{A}/session").status_code == 200
    assert _networks(user) == [("198.51.100.0/24", True, 0)]
    assert len(_subjects(user["email"])) == before                             # the owner moved
    assert _events(user) == [("network_paused", "console", False, False)]      # the job drops it


def test_a_code_typed_elsewhere_confirms_nothing_there(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    away = _from(browser, AWAY)
    assert _paused(away.get(f"{A}/session"))
    code = _code(user["totp_secret"], clock)
    assert _confirm(browser, code).json() == {"status": "ok"}      # at home: known, nothing looked at
    assert _paused(away.get(f"{A}/session"))
    assert _confirm(away, code).status_code == 200                 # so the code is still unused


def test_a_wrong_code_is_refused_counted_and_on_the_record(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    away = _from(browser, AWAY)
    r = _confirm(away, "000000")
    assert (r.status_code, r.json()["code"]) == (403, "wrong_code")
    assert _networks(user) == [("198.51.100.0/24", False, 1)]
    assert _actions(user, "network_code_refused") == [{"network": "198.51.100.0/24"}]
    with base.SessionLocal() as s:                                 # on the account's lock ladder
        assert s.query(m.UserTotp).filter_by(user_id=user["id"]).one().failed_count == 1
    assert _paused(away.get(f"{A}/session"))
    assert _session_row(user).revoked_at is None


def test_a_recovery_code_does_not_confirm(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    code = recovery_codes_for(user, 1)[0]
    away = _from(browser, AWAY)
    assert _confirm(away, code).json()["code"] == "wrong_code"
    with base.SessionLocal() as s:
        assert s.query(m.RecoveryCode).filter_by(user_id=user["id"]).one().used_at is None


def test_five_wrong_codes_from_one_network_end_the_whole_session(tid, clock):
    people = _org(tid)
    victim = people["operator"]
    browser = _browser()
    _sign_in(victim, clock, browser)
    away = _from(browser, AWAY)
    for _ in range(4):
        assert _confirm(away, "000000").json()["code"] == "wrong_code"
    r = _confirm(away, "000000")
    assert (r.status_code, r.json()["code"]) == (401, "network_code_failed")
    assert r.json()["detail"] == security.ENDED_SENTENCES[sessions.NETWORK_CODE_FAILED]
    assert r.json()["detail"].endswith("If that wasn't you, sign in again and go to Security. "
                                       + WHERE)                                          # G2-F 1
    assert _session_row(victim).revoked_reason == "network_code_failed"
    assert browser.get(f"{A}/session").json()["code"] == "network_code_failed"   # the owner too
    assert _events(victim) == [("network_code_failed", "console", True, True)]    # mailed, listed
    assert _subjects(victim["email"])[-1] == NOTICE + sign_in_watch.NETWORK_CODES
    body = _bodies(victim["email"])[-1]
    assert "198[.]51[.]100[.]0/24" in body or "198.51.100.0/24" in body
    assert "if it was not you, look under Security\n" in body and WHERE in body           # G2-F 1
    for admin in ("admin", "admin2"):
        assert _subjects(people[admin]["email"]) == [ALERT + sign_in_watch.NETWORK_CODES_ADMIN]
    for nobody in ("gone", "invited", "foreign", "boss", "old_boss"):
        assert _subjects(people[nobody]["email"]) == []


def test_nothing_ends_and_nobody_is_told_when_the_end_is_not_committed(tid, clock, monkeypatch):
    people = _org(tid)
    victim = people["operator"]
    browser = _browser()
    _sign_in(victim, clock, browser)
    before = len(_subjects(victim["email"]))
    away = _from(browser, AWAY)
    for _ in range(4):
        _confirm(away, "000000")
    _commit_fails_with(m.SignInEventKind.network_code_failed, monkeypatch)
    with pytest.raises(OperationalError):
        _confirm(away, "000000")
    assert _session_row(victim).revoked_at is None
    assert len(_subjects(victim["email"])) == before
    assert _subjects(people["admin"]["email"]) == []


def test_the_wrong_codes_are_counted_per_network(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    away, travel = _from(browser, AWAY), _from(browser, TRAVEL)
    for _ in range(4):
        assert _confirm(away, "000000").status_code == 403
        assert _confirm(travel, "000000").status_code == 403
    assert _session_row(user).revoked_at is None
    assert _networks(user) == [("192.0.2.0/24", False, 4), ("198.51.100.0/24", False, 4)]


def test_a_lock_is_refused_and_told(tid, clock):
    people = _org(tid)
    victim = people["operator"]
    browser = _browser()
    _sign_in(victim, clock, browser)
    with base.SessionLocal() as s:                                 # nine wrong codes a moment ago
        totp_row = s.query(m.UserTotp).filter_by(user_id=victim["id"]).one()
        totp_row.failed_count, totp_row.failed_since = 9, clock[0]
        s.commit()
    away = _from(browser, AWAY)
    r = _confirm(away, "000000")                                   # the tenth locks the account
    assert (r.status_code, r.json()["code"]) == (429, "locked")
    assert _networks(victim) == [("198.51.100.0/24", False, 1)]    # a wrong code from there
    assert _subjects(victim["email"])[-1] == NOTICE + sign_in_watch.LOCKED
    assert "a sign-in from a new network" in _bodies(victim["email"])[-1]
    assert _subjects(people["admin"]["email"]) == [ALERT + sign_in_watch.LOCKED_ADMIN]
    assert _confirm(away, _code(victim["totp_secret"], clock)).status_code == 429  # nothing checked
    assert _networks(victim) == [("198.51.100.0/24", False, 1)]


def test_confirming_needs_the_same_browser_and_the_csrf_value(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    away = _from(browser, AWAY)
    r = _confirm(away, _code(user["totp_secret"], clock), csrf=False)
    assert r.status_code == 403 and "code" not in r.json()
    r = _confirm(_from(browser, AWAY, ua=CHROME), _code(user["totp_secret"], clock))
    assert (r.status_code, r.json()["code"]) == (401, "different_browser")


def test_an_ended_session_cannot_confirm(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    away = _from(browser, AWAY)
    browser.post(f"{A}/logout", headers={"X-CSRF-Token": browser.cookies.get("pa_csrf")})
    r = _confirm(away, _code(user["totp_secret"], clock))
    assert (r.status_code, r.json()["code"]) == (401, "signed_out")


# --- after "This wasn't me" (review S1 - N121) --------------------------------------------------
def _report(browser):
    """The owner says "This wasn't me" from `browser` (its sign-in ends with every other)."""
    r = browser.post("/api/v1/security/wasnt-me", headers={"X-CSRF-Token": browser.cookies.get("pa_csrf")})
    assert r.status_code == 200, r.text


def _reset(user) -> dict:
    """The owner chooses a new password with the link "This wasn't me" sent: the account with it."""
    r = TestClient(app).post("/api/v1/account/link/complete",
                             json={"token": link_token(_resets(user["email"])[-1]), "password": NEW_PASSWORD})
    assert r.status_code == 200, r.text
    return {**user, "password": NEW_PASSWORD}


def test_after_this_wasnt_me_only_later_sign_ins_make_a_network_known(tid, clock):
    """Review S1: "This wasn't me" disowns every sign-in made before it, so their networks
    are new again - a stolen cookie of the owner's NEXT session, replayed from where the
    reported sign-in came, still has to give the code."""
    user = make_user(tid, "operator")
    _sign_in(user, clock, _browser(ua=CHROME, ip=AWAY))            # someone with the password and a code
    home = _browser()
    _sign_in(user, clock, home)                                    # the owner, at home
    _report(home)                                                  # said at that same moment
    user = _reset(user)
    _sign_in(user, clock, _browser(ip=TRAVEL))                     # the owner's next sign-ins
    far = _browser(ip=FAR)
    _sign_in(user, clock, far)
    assert far.get(f"{A}/session").status_code == 200
    assert _from(far, TRAVEL).get(f"{A}/session").status_code == 200   # a sign-in after it: known
    assert _paused(_from(far, AWAY).get(f"{A}/session"))                # the reported one's: new again
    assert _paused(_from(far, HOME).get(f"{A}/session"))                # ... and the one it was said from


def test_after_this_wasnt_me_a_reported_sign_ins_network_is_a_new_network_again(tid, clock):
    """N4 with N121: the next sign-in from where the reported sign-in came is told as a new
    network."""
    user = make_user(tid, "operator")
    _sign_in(user, clock, _browser(ua=CHROME, ip=AWAY))
    home = _browser()
    _sign_in(user, clock, home)
    _report(home)
    user = _reset(user)
    _sign_in(user, clock, home)                                    # the owner's browser - new again (N40)
    clock[0] += timedelta(hours=1)
    _sign_in(user, clock, _browser(ip=AWAY, device=home.cookies.get("pa_device")))   # that browser, at AWAY
    assert _events(user)[-1] == ("new_network", "console", True, False)
    assert NOTICE + sign_in_watch.NEW_NETWORK in _subjects(user["email"])


def test_another_persons_report_leaves_a_known_network_known(tid, clock):
    user, other = make_user(tid, "operator"), make_user(tid, "operator")
    _sign_in(user, clock, _browser(ip=AWAY))                       # an earlier sign-in from AWAY
    home = _browser()
    _sign_in(user, clock, home)
    theirs = _browser(ua=CHROME)
    _sign_in(other, clock, theirs)
    _report(theirs)                                                # someone else's "This wasn't me"
    assert _from(home, AWAY).get(f"{A}/session").status_code == 200


# --- the portal is told of it (review S1's gap for the portal's administrators - FX31, N129) ----
def _check(token):
    """The portal SERVER re-checks its admin's session here, with that session's own token."""
    return TestClient(app).get(f"{A}/portal-session", headers={"Authorization": f"Bearer {token}"})


def _z(at):
    """A time as the API sends it (ISO 8601, UTC as "Z")."""
    return at.isoformat().replace("+00:00", "Z")


def test_the_portal_is_told_when_its_admin_last_said_this_wasnt_me(tid, clock):
    """The portal pauses its administrators' sessions on networks they have not used (N19), but
    an administrator says "This wasn't me" here: the answers the portal gets about their session
    - the sign-in's and every check's - carry the account's latest report, so the portal sets
    aside the networks of the admin's portal sign-ins before it, from the new session's first
    request on."""
    admin = make_user(tid, "org_admin")
    console = _browser()
    _sign_in(admin, clock, console)
    said = clock[0]
    _report(console)                                               # in the console's Security panel
    admin = _reset(admin)
    clock[0] += timedelta(hours=1)
    signed_in = _portal(admin, clock, tid=tid)
    assert signed_in.status_code == 200, signed_in.text
    assert signed_in.json().get("reported_at") == _z(said)
    assert _check(signed_in.json()["session_token"]).json().get("reported_at") == _z(said)


def test_before_any_report_the_portal_is_told_none_and_this_servers_clock(tid, clock):
    """Null before any "This wasn't me" - another kind of event is no report - with `now`, this
    server's clock: the portal reads the report's time by it (two servers' clocks may differ)."""
    admin = make_user(tid, "org_admin")
    _sign_in(admin, clock, _browser())                             # at home: the portal's from AWAY is
    signed_in = _portal(admin, clock, tid=tid)
    assert _events(admin)[-1][0] == "new_network"                  # ... a new network
    assert (signed_in.json().get("reported_at", "no field"), signed_in.json().get("now")) == (
        None, _z(clock[0]))
    clock[0] += timedelta(minutes=5)
    checked = _check(signed_in.json()["session_token"]).json()
    assert (checked.get("reported_at", "no field"), checked.get("now")) == (None, _z(clock[0]))


def test_another_persons_report_is_not_told_to_the_portal(tid, clock):
    admin, other = make_user(tid, "org_admin"), make_user(tid, "operator")
    theirs = _browser(ua=CHROME)
    _sign_in(other, clock, theirs)
    _report(theirs)                                                # someone else's "This wasn't me"
    signed_in = _portal(admin, clock, tid=tid)
    assert signed_in.json().get("reported_at", "no field") is None
    assert _check(signed_in.json()["session_token"]).json().get("reported_at", "no field") is None


def test_the_portal_is_told_the_latest_report(tid, clock):
    admin = make_user(tid, "org_admin")
    console = _browser()
    _sign_in(admin, clock, console)
    _report(console)                                               # a first "This wasn't me"
    admin = _reset(admin)
    used = link_token(_resets(admin["email"])[0])
    clock[0] += timedelta(days=1)
    console = _browser()
    _sign_in(admin, clock, console)
    said = clock[0]
    _report(console)                                               # ... and a later one
    (token,) = [link_token(mail) for mail in _resets(admin["email"]) if link_token(mail) != used]
    r = TestClient(app).post("/api/v1/account/link/complete", json={"token": token, "password": NEW_PASSWORD})
    assert r.status_code == 200, r.text
    assert _portal(admin, clock, tid=tid).json().get("reported_at") == _z(said)


# --- an unproved portal forwarding (review S2 - N124) -------------------------------------------
PORTAL_HOST, PORTAL_HOST_TOO = "100.64.7.7", "100.64.7.20"


def _portal_server_verify(user, clock, tid, token):
    """The portal SERVER (at PORTAL_HOST) signs its admin in, forwarding the admin's address
    (AWAY) - proved only when `token` is the organisation's own portal service token."""
    return TestClient(app, client=(PORTAL_HOST, 4567)).post(f"{A}/verify", headers={
        "X-Portal-Token": token, "X-Portal-Tenant": tid, "X-Portal-Client-IP": AWAY,
        "X-Portal-Client-UA": FIREFOX}, data={"username": user["email"], "password": user["password"],
                                              "code": _code(user["totp_secret"], clock)})


def _portal_rows(user):
    with base.SessionLocal() as s:
        return [(row.ip, row.ip_prefix) for row in s.query(m.AuthSession).filter_by(
            user_id=user["id"], app=m.SessionApp.portal_admin).order_by(m.AuthSession.created_at)]


def test_an_unproved_portal_forwarding_records_no_network(tid, clock):
    """Review S2: when the portal's forwarding is not proved (no service token yet, or one
    rotated in the console before the portal's Settings), /verify comes from the portal
    server - its /24 is no admin's network: the session records none, and a console session
    used from the portal host's /24 still pauses. A proved forwarding records the admin's own."""
    admin = make_user(tid, "org_admin")
    browser = _browser()
    _sign_in(admin, clock, browser)                                # the console, at home
    assert _portal_server_verify(admin, clock, tid, "a-rotated-token").status_code == 200
    assert _portal_rows(admin) == [(PORTAL_HOST, None)]            # the caller's address - no network
    assert _paused(_from(browser, PORTAL_HOST_TOO).get(f"{A}/session"))
    assert _portal_server_verify(admin, clock, tid, watch.PORTAL_TOKEN).status_code == 200
    assert _portal_rows(admin)[-1] == (AWAY, "198.51.100.0/24")    # proved: the admin's own
    assert _from(browser, AWAY).get(f"{A}/session").status_code == 200   # ... a network they used


@pytest.mark.parametrize("reason", ["confirm_again", "network_code_failed"])
def test_the_new_codes_have_their_sentences(reason):
    assert reason in (sessions.CONFIRM_AGAIN, sessions.NETWORK_CODE_FAILED)
    assert security.SessionEnded(reason).detail == security.ENDED_SENTENCES[reason]


# --- End, Forget and "This wasn't me" wait for the code too (Gate 2 answer A2: N126 withdrawn) ---
SEC = "/api/v1/security"


def _post_from(client, url):
    return client.post(url, headers={"X-CSRF-Token": client.cookies.get("pa_csrf")})


def _two_sign_ins(user, clock):
    """The owner's browser, signed in, and a half sign-in (the password typed in
    another browser - the console runs one sign-in at a time)."""
    browser = _browser()
    _sign_in(user, clock, browser)
    clock[0] += timedelta(minutes=1)
    password_step(_browser(ua=CHROME, ip=FAR), user["email"], user["password"])
    page = browser.get(SEC).json()
    return browser, page["unfinished"][0]["id"], [row["id"] for row in page["devices"]]


def _last_seen(user):
    """The first sign-in's (the owner's browser's) last-seen time."""
    with base.SessionLocal() as s:
        return s.query(m.AuthSession).filter_by(user_id=user["id"], stage=m.SessionStage.active) \
            .order_by(m.AuthSession.created_at).first().last_seen_at


def _what_they_change(user, browser):
    """All the three could change: the other sign-in, the devices, the password,
    the sign-ins ended, the mail sent, the events written (but the pause's own)."""
    page = browser.get(SEC).json()
    with base.SessionLocal() as s:
        password = s.get(m.User, user["id"]).password_hash
        ended = s.query(m.AuthSession).filter(m.AuthSession.user_id == user["id"],
                                              m.AuthSession.revoked_at.isnot(None)).count()
    return ([row["id"] for row in page["unfinished"]], [row["id"] for row in page["devices"]], password,
            ended, len(_subjects(user["email"])), [e for e in _events(user) if e[0] != "network_paused"])


def test_end_forget_and_this_wasnt_me_wait_for_the_code_on_a_new_network(tid, clock):
    """From a network the session has not used, each of the three waits for the
    owner's code - as every request but the sign-out does - and changes nothing;
    after the code from there, each works."""
    user = make_user(tid, "operator")
    browser, other, devices = _two_sign_ins(user, clock)
    before = _what_they_change(user, browser)
    away = _from(browser, AWAY)
    three = (f"{SEC}/sessions/{other}/end", f"{SEC}/devices/{devices[0]}/forget", f"{SEC}/wasnt-me")
    for url in three:
        r = _post_from(away, url)
        assert (r.status_code, r.json().get("code")) == (401, "confirm_again"), url
    assert _what_they_change(user, browser) == before                 # nothing done, nobody told
    assert _confirm(away, _code(user["totp_secret"], clock)).json() == {"status": "ok"}
    r = _post_from(away, three[0])
    assert (r.status_code, r.json()) == (200, {"status": "ended"})
    r = _post_from(away, three[1])
    assert (r.status_code, r.json()) == (200, {"status": "forgotten"})
    r = _post_from(away, three[2])
    assert (r.status_code, r.json()["status"]) == (200, "reported")
    with base.SessionLocal() as s:
        assert s.get(m.User, user["id"]).password_hash == security.RESET_BY_OWNER


def test_their_pause_is_noted_as_any_pause_and_is_no_activity(tid, clock):
    """Paused, they are noted as a paused read is (one network row, one
    `network_paused` event for the upkeep job) and keep nothing alive; on a
    known network they ask no code of their own (N11) and count as activity."""
    user = make_user(tid, "operator")
    browser, other, devices = _two_sign_ins(user, clock)
    last_seen = _last_seen(user)
    clock[0] += timedelta(minutes=5)
    away = _from(browser, AWAY)
    assert _paused(_post_from(away, f"{SEC}/devices/{devices[0]}/forget"))
    assert _paused(_post_from(away, f"{SEC}/sessions/{other}/end"))
    assert _paused(_post_from(away, f"{SEC}/wasnt-me"))
    assert _last_seen(user) == last_seen
    assert _networks(user) == [("198.51.100.0/24", False, 0)]
    assert [kind for kind, *_ in _events(user)].count("network_paused") == 1
    assert _post_from(browser, f"{SEC}/sessions/gone/end").status_code == 404
    assert _last_seen(user) > last_seen                          # at home: activity (even a 404)
