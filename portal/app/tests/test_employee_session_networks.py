"""The code again on an unknown network, for employees (Phase 7a, design call N19 - the
user's Gate 1 answer Q1 - and the backend's N33-N37, its test_session_networks.py).

* An employee's request from a network (sessions.ip_prefix: /24, /48) that is not the
  session's own (the sign-in's), that THIS session has not confirmed, and that none of
  the employee's completed sign-ins used in the last 90 days is PAUSED: a 401
  `confirm_again` - the session is not ended and the request did nothing (no activity
  either). The first paused request notes the network for the session, and the event
  the upkeep job tells the employee of when nobody answers (network_paused, 15 min).
* POST /api/portal/auth/session/confirm with the employee's code, typed FROM that
  network, lets that network in for this session. A code typed elsewhere confirms
  nothing there - a network already known is let through at once, no code looked at.
  A recovery code does not confirm (it is for signing in).
* A wrong code is refused, on the record, counted for that network AND on the
  account's lock ladder; the 5th wrong code from one network ends the WHOLE session
  (the owner too, on purpose), tells the employee and - high risk (Q2) - waits for
  PhishAwareness to tell their administrators (the outbox, N12).
* Paused like any other request: End, Forget and "This wasn't me" too (the user's
  Gate 2 answer A2 - N126 withdrawn; on a known network they ask no code of their
  own - N11).
* Not paused: the sign-out.
"""
import re
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

import app.db as dbm
from app import models as m
from app import security, sessions
from app.accounts import networks
from app.mail import mailer, outbox
from app.main import app
from app.tests import test_employee_sign_in_watch as w
from app.tests.accounts import code_for, password_step, recovery_codes_for, secret_of

# that module's fixtures: the mail outbox (autouse), the sessions' clock, Ann's account
mail_env, clock, ann = w.mail_env, w.clock, w.ann
ANN, CHROME, FIREFOX = w.ANN, w.CHROME, w.FIREFOX
HOME, CAFE, HOME_NET, CAFE_NET = w.HOME, w.CAFE, w.HOME_NET, w.CAFE_NET
_browser, _sign_in, _events, _told, _mail, _defanged = (w._browser, w._sign_in, w._events, w._told, w._mail,
                                                         w._defanged)

CONFIRM = "/api/portal/auth/session/confirm"
SESSION = "/api/portal/auth/session"
KEEPALIVE = "/api/portal/auth/session/keepalive"
LOGOUT = "/api/portal/auth/logout"
HOME_TOO, TRAVEL, TRAVEL_NET = "198.51.100.200", "192.0.2.5", "192.0.2.0/24"
V6_HOME, V6_HOME_TOO, V6_AWAY = "2001:db8:1:2::5", "2001:db8:1:ffff::9", "2001:db8:2::1"
NETWORK_CODES = "Wrong codes were typed for your sign-in from a new network - it was ended"
LOCKED = w.LOCKED


def _from(browser, ip, ua=FIREFOX) -> TestClient:
    """The same browser - its User-Agent and cookies - on another network."""
    other = TestClient(app, client=(ip, 4567), headers={"user-agent": ua})
    for name in (security.EMPLOYEE_SESSION_COOKIE, security.EMPLOYEE_CSRF_COOKIE):
        other.cookies.set(name, browser.cookies.get(name))
    return other


def _confirm(client, code, csrf=True):
    headers = {security.CSRF_HEADER: client.cookies.get(security.EMPLOYEE_CSRF_COOKIE)} if csrf else {}
    return client.post(CONFIRM, json={"code": code}, headers=headers)


def _newest(user_id) -> m.PortalSession:
    with dbm.SessionLocal() as db:
        return (db.query(m.PortalSession).filter_by(kind="employee", subject=user_id, stage="active")
                .order_by(m.PortalSession.created_at.desc()).first())


def _networks(user_id) -> list[tuple]:
    row = _newest(user_id)
    with dbm.SessionLocal() as db:
        return sorted((n.ip_prefix, n.confirmed_at is not None, n.misses)
                      for n in db.query(m.PortalSessionNetwork).filter_by(session_id=row.id))


def _actions(user_id, action) -> list:
    with dbm.SessionLocal() as db:
        return [row.detail for row in db.query(m.PortalAuditLog).filter_by(subject_id=user_id, action=action)]


def _totp(user_id) -> m.PortalUserTotp:
    with dbm.SessionLocal() as db:
        return db.query(m.PortalUserTotp).filter_by(user_id=user_id).one()


def _paused(r) -> bool:
    return (r.status_code, r.json().get("code")) == (401, "confirm_again")


def _code() -> str:
    return code_for(secret_of(ANN))


# --- what is known, what pauses ----------------------------------------------------------------
def test_the_sign_ins_own_network_goes_on_and_notes_nothing(ann):
    browser = _browser()
    _sign_in(browser)
    assert browser.get(SESSION).status_code == 200
    assert _from(browser, HOME_TOO).get(SESSION).status_code == 200            # the same /24
    assert _networks(ann) == [] and _events(ann) == []


def test_a_new_network_pauses_the_session_without_ending_it(ann, clock):
    browser = _browser()
    _sign_in(browser)
    away = _from(browser, CAFE)
    r = away.get(SESSION)
    assert _paused(r)
    assert r.json()["detail"] == security.ENDED_SENTENCES["confirm_again"]
    assert _paused(away.get("/api/portal/me"))                                 # still, and noted once
    assert _networks(ann) == [(CAFE_NET, False, 0)]
    assert _newest(ann).revoked_at is None
    assert browser.get(SESSION).status_code == 200                             # the owner goes on
    assert _told() == []                                                       # nobody told yet
    [event] = _events(ann)                                                     # the job's, later
    assert (event.kind, event.session_id, event.ua_family, event.ip_prefix) == (
        "network_paused", _newest(ann).id, "Firefox on Windows", CAFE_NET)
    assert event.notify_after == event.created_at + timedelta(minutes=15) == clock.t + timedelta(minutes=15)
    assert (event.notified_at, event.listed_at, event.admins_after) == (None, None, None)


def test_a_paused_request_does_nothing_and_is_no_activity(ann, clock):
    browser = _browser()
    _sign_in(browser)
    last_seen = _newest(ann).last_seen_at
    clock.advance(minutes=5)
    away = _from(browser, CAFE)
    assert _paused(away.post(KEEPALIVE, headers={security.CSRF_HEADER: away.cookies.get(
        security.EMPLOYEE_CSRF_COOKIE)}))
    assert _newest(ann).last_seen_at == last_seen


def test_a_network_a_completed_sign_in_used_goes_on(ann, clock):
    _sign_in(_browser(ip=CAFE))                                    # an earlier sign-in from the cafe
    clock.advance(hours=1)
    browser = _browser()
    _sign_in(browser)
    assert _from(browser, CAFE).get(SESSION).status_code == 200
    assert _networks(ann) == []


def test_a_network_only_the_password_reached_is_still_new(ann):
    password_step(_browser(ip=CAFE), ANN)                          # the password, never the code
    browser = _browser()
    _sign_in(browser)
    assert _paused(_from(browser, CAFE).get(SESSION))


def test_another_employees_sign_in_from_there_does_not_count(fake_pa, ann):
    w.make_employee(fake_pa, "bob@acme.test")
    _sign_in(_browser(ip=CAFE), "bob@acme.test")
    browser = _browser()
    _sign_in(browser)
    assert _paused(_from(browser, CAFE).get(SESSION))


def test_a_network_last_used_more_than_90_days_ago_is_new_again(ann, clock):
    _sign_in(_browser(ip=CAFE))
    clock.advance(days=91)
    browser = _browser()
    _sign_in(browser)
    assert _paused(_from(browser, CAFE).get(SESSION))


def _warnings(monkeypatch) -> list[str]:
    """What networks.py logs as a warning from now on."""
    said = []
    monkeypatch.setattr(networks.log, "warning", lambda msg, *args: said.append(msg % args))
    return said


def test_a_session_notes_at_most_ten_networks_and_every_other_still_pauses(ann, clock, monkeypatch):
    # review S3, N123: one stolen cookie replayed from a pool of networks wrote a row and an
    # event per network - and the owner's email a line per network
    said = _warnings(monkeypatch)
    browser = _browser()
    _sign_in(browser)
    for i in range(12):
        clock.advance(seconds=1)
        assert _paused(_from(browser, f"198.18.{i}.7").get(SESSION))
    assert _networks(ann) == sorted((f"198.18.{i}.0/24", False, 0) for i in range(10))      # the first ten
    assert [e.ip_prefix for e in _events(ann, "network_paused")] == [f"198.18.{i}.0/24" for i in range(10)]
    assert _paused(_from(browser, "198.18.11.7").get(SESSION))                # still paused, not noted
    assert len(_networks(ann)) == 10
    assert said == [f"session {_newest(ann).id}: paused on 10 networks - more are still paused, "
                    "but no longer noted (N123)"]                             # once, at the tenth
    assert _newest(ann).revoked_at is None
    assert browser.get(SESSION).status_code == 200                             # the owner goes on


def test_a_busy_database_notes_nothing_and_the_request_is_still_paused(ann, monkeypatch):
    browser = _browser()
    _sign_in(browser)
    said = _warnings(monkeypatch)

    def busy(db, write, ms):
        raise OperationalError("INSERT", {}, Exception("database is locked"))
    monkeypatch.setattr(networks, "side_write", busy)
    assert _paused(_from(browser, CAFE).get(SESSION))
    assert _networks(ann) == [] and _events(ann, "network_paused") == []
    assert said == ["a paused session's network was not noted: OperationalError"]


def test_without_an_address_nothing_is_compared_and_that_is_logged_once(ann, monkeypatch):
    # N34: no address - nothing to compare - goes on as known; FX14: no longer in silence
    monkeypatch.setattr(networks, "_no_address_said", False, raising=False)    # as when a process starts
    said = _warnings(monkeypatch)
    browser = _browser()
    _sign_in(browser)
    nowhere = _from(browser, "testclient")                                     # no client address
    assert nowhere.get(SESSION).status_code == 200
    assert nowhere.get(SESSION).status_code == 200
    assert _networks(ann) == []
    assert len(said) == 1 and "no usable client address" in said[0] and "(N34)" in said[0]  # once


def test_a_network_another_sign_in_confirmed_is_new_for_this_one(ann, clock):
    first = _browser()
    _sign_in(first)
    assert _confirm(_from(first, CAFE), _code()).json() == {"status": "ok"}   # that sign-in's only
    clock.advance(minutes=1)
    second = _browser()
    _sign_in(second)                                               # the newest sign-in wins
    assert _paused(_from(second, CAFE).get(SESSION))


def test_ipv6_is_compared_by_its_48(ann):
    browser = _browser(ip=V6_HOME)
    _sign_in(browser)
    assert _from(browser, V6_HOME_TOO).get(SESSION).status_code == 200
    assert _paused(_from(browser, V6_AWAY).get(SESSION))


def test_the_sign_out_is_never_paused(ann):
    browser = _browser()
    _sign_in(browser)
    away = _from(browser, CAFE)
    r = away.post(LOGOUT, headers={security.CSRF_HEADER: away.cookies.get(security.EMPLOYEE_CSRF_COOKIE)})
    assert r.json() == {"status": "signed_out"}
    assert _newest(ann).revoked_reason == "signed_out"


# --- the code from that network ------------------------------------------------------------------
def test_the_right_code_from_that_network_lets_it_in(ann):
    browser = _browser()
    _sign_in(browser)
    away = _from(browser, CAFE)
    assert _paused(away.get(SESSION))
    r = _confirm(away, _code())
    assert (r.status_code, r.json()) == (200, {"status": "ok"})
    assert away.get(SESSION).status_code == 200
    assert _networks(ann) == [(CAFE_NET, True, 0)]
    assert _told() == []                                                       # the owner moved
    assert [e.kind for e in _events(ann)] == ["network_paused"]                # the job drops it


def test_a_code_typed_elsewhere_confirms_nothing_there(ann):
    browser = _browser()
    _sign_in(browser)
    away = _from(browser, CAFE)
    assert _paused(away.get(SESSION))
    code = _code()
    assert _confirm(browser, code).json() == {"status": "ok"}       # at home: known, nothing looked at
    assert _paused(away.get(SESSION))
    assert _confirm(away, code).status_code == 200                  # so the code is still unused


def test_a_known_network_looks_at_no_code(ann):
    browser = _browser()
    _sign_in(browser)
    assert _confirm(browser, "000000").json() == {"status": "ok"}
    assert _totp(ann).failed_count == 0 and _networks(ann) == []


def test_a_wrong_code_is_refused_counted_and_on_the_record(ann):
    browser = _browser()
    _sign_in(browser)
    away = _from(browser, CAFE)
    r = _confirm(away, "000000")
    assert (r.status_code, r.json()["code"]) == (403, "wrong_code")
    assert _networks(ann) == [(CAFE_NET, False, 1)]
    assert _actions(ann, "network_code_refused") == [{"network": CAFE_NET}]
    assert _totp(ann).failed_count == 1                             # on the account's lock ladder
    assert _paused(away.get(SESSION))
    assert _newest(ann).revoked_at is None


def test_a_recovery_code_does_not_confirm(ann):
    browser = _browser()
    _sign_in(browser)
    [code] = recovery_codes_for(ann, 1)
    away = _from(browser, CAFE)
    assert _confirm(away, code).json()["code"] == "wrong_code"
    with dbm.SessionLocal() as db:
        assert db.query(m.PortalRecoveryCode).filter_by(user_id=ann).one().used_at is None


def test_five_wrong_codes_from_one_network_end_the_whole_session(ann):
    browser = _browser()
    _sign_in(browser)
    away = _from(browser, CAFE)
    for _ in range(4):
        assert _confirm(away, "000000").json()["code"] == "wrong_code"
    r = _confirm(away, "000000")
    assert (r.status_code, r.json()["code"]) == (401, "network_code_failed")
    assert r.json()["detail"] == security.ENDED_SENTENCES["network_code_failed"]
    assert r.json()["detail"].endswith("If that wasn't you, sign in again and look at the portal's Security "
                                       "page.")                                          # G2-F 1
    row = _newest(ann)
    assert row.revoked_reason == "network_code_failed"
    assert browser.get(SESSION).json()["code"] == "network_code_failed"         # the owner too
    [event] = _events(ann, "network_code_failed")
    assert (event.session_id, event.ua_family, event.ip_prefix, event.detail) == (
        row.id, "Firefox on Windows", CAFE_NET, {"signed_in_from": HOME_NET})
    assert event.notified_at is not None and event.listed_at is not None        # told, on the list
    assert event.admins_after == event.created_at and event.admins_told_at is None   # the outbox (N12)
    assert _told() == [NETWORK_CODES]
    body = _mail(NETWORK_CODES)
    assert f"Used from: {_defanged(CAFE_NET)}" in body and f"Signed in from: {_defanged(HOME_NET)}" in body
    assert "administrators" in body and "http" not in body
    assert "see the portal's Security page\n" in body                  # the fact whole, not cut; G2-F 1


def test_nothing_ends_and_nobody_is_told_when_the_end_is_not_committed(ann, monkeypatch):
    browser = _browser()
    _sign_in(browser)
    away = _from(browser, CAFE)
    for _ in range(4):
        _confirm(away, "000000")
    commit = Session.commit

    def full_disk(self):
        if any(isinstance(row, m.PortalSignInEvent) and row.kind == "network_code_failed"
               for row in self.new):
            raise OperationalError("COMMIT", {}, Exception("database or disk is full"))
        return commit(self)
    monkeypatch.setattr(Session, "commit", full_disk)
    with pytest.raises(OperationalError):
        _confirm(away, "000000")
    assert _newest(ann).revoked_at is None
    assert _told() == []


def test_the_wrong_codes_are_counted_per_network(ann):
    browser = _browser()
    _sign_in(browser)
    away, travel = _from(browser, CAFE), _from(browser, TRAVEL)
    for _ in range(4):
        assert _confirm(away, "000000").status_code == 403
        assert _confirm(travel, "000000").status_code == 403
    assert _newest(ann).revoked_at is None
    assert _networks(ann) == [(TRAVEL_NET, False, 4), (CAFE_NET, False, 4)]


def test_a_lock_is_refused_and_told(ann, clock):
    browser = _browser()
    _sign_in(browser)
    with dbm.SessionLocal() as db:                                  # nine wrong codes a moment ago
        row = db.query(m.PortalUserTotp).filter_by(user_id=ann).one()
        row.failed_count, row.failed_since = 9, clock.t
        db.commit()
    away = _from(browser, CAFE)
    r = _confirm(away, "000000")                                    # the tenth locks the account
    assert (r.status_code, r.json()["code"]) == (429, "locked")
    assert _networks(ann) == [(CAFE_NET, False, 1)]                 # a wrong code from there
    assert _told() == [LOCKED]
    assert "While: going on with a sign-in from a new network" in _mail(LOCKED)
    [event] = _events(ann, "code_lock")
    assert event.detail["at"] == "network" and event.ip_prefix == CAFE_NET
    assert event.admins_after == event.created_at
    assert _confirm(away, _code()).status_code == 429               # nothing checked
    assert _networks(ann) == [(CAFE_NET, False, 1)]


def test_confirming_needs_the_same_browser_and_the_csrf_value(ann):
    browser = _browser()
    _sign_in(browser)
    away = _from(browser, CAFE)
    r = _confirm(away, _code(), csrf=False)
    assert r.status_code == 403 and "code" not in r.json()
    r = _confirm(_from(browser, CAFE, ua=CHROME), _code())
    assert (r.status_code, r.json()["code"]) == (401, "different_browser")


def test_an_ended_session_cannot_confirm(ann):
    browser = _browser()
    _sign_in(browser)
    away = _from(browser, CAFE)
    browser.post(LOGOUT, headers={security.CSRF_HEADER: browser.cookies.get(security.EMPLOYEE_CSRF_COOKIE)})
    r = _confirm(away, _code())
    assert (r.status_code, r.json()["code"]) == (401, "signed_out")


def test_a_lesson_heartbeat_from_a_new_network_is_paused_too(ann):
    browser = _browser()
    _sign_in(browser)
    away = _from(browser, CAFE)
    r = away.post("/api/portal/assignments/none/heartbeat", json={"seconds": 0},
                  headers={security.CSRF_HEADER: away.cookies.get(security.EMPLOYEE_CSRF_COOKIE)})
    assert _paused(r)


# --- after "This wasn't me" (review S1 - N121) --------------------------------------------------
FAR, NEW_PASSWORD = "100.64.7.7", "Lantern-Orchid-Quarry-58"


def _report(browser):
    """The employee says "This wasn't me" from `browser` (its sign-in ends with every other)."""
    r = browser.post("/api/portal/security/wasnt-me",
                     headers={security.CSRF_HEADER: browser.cookies.get(security.EMPLOYEE_CSRF_COOKIE)})
    assert r.status_code == 200, r.text


def _reset():
    """Ann chooses a new password with the link "This wasn't me" sent."""
    assert mailer.wait_until_sent(10)
    [mail] = [x for x in (outbox.read(y["id"]) for y in outbox.list_messages())
              if x["to"] == ANN and "Reset" in x["subject"]]
    token = re.search(r"#link=([A-Za-z0-9_-]+)", mail["body"]).group(1)
    r = TestClient(app).post("/api/portal/account/link/complete",
                             json={"token": token, "password": NEW_PASSWORD})
    assert r.status_code == 200, r.text


def _sign_in_anew(browser):
    """Ann's sign-in with her new password: both steps; the code step's answer."""
    step = password_step(browser, ANN, NEW_PASSWORD)
    assert step.status_code == 200, step.text
    r = browser.post(w.CODE, headers=w.step_headers(step), json={"code": _code()})
    assert r.status_code == 200, r.text
    return r


def test_after_this_wasnt_me_only_later_sign_ins_make_a_network_known(ann, clock):
    """Review S1: "This wasn't me" disowns every sign-in made before it, so their networks
    are new again - a stolen cookie of the employee's NEXT session, replayed from where the
    reported sign-in came, still has to give the code."""
    _sign_in(_browser(ip=CAFE, ua=CHROME))                         # someone with the password and a code
    clock.advance(minutes=1)
    home = _browser()
    _sign_in(home)                                                 # Ann, at home
    _report(home)                                                  # said at that same moment
    _reset()
    clock.advance(minutes=1)
    _sign_in_anew(_browser(ip=TRAVEL))                             # her next sign-ins
    clock.advance(minutes=1)
    far = _browser(ip=FAR)
    _sign_in_anew(far)
    assert far.get(SESSION).status_code == 200
    assert _from(far, TRAVEL).get(SESSION).status_code == 200      # a sign-in after it: known
    assert _paused(_from(far, CAFE).get(SESSION))                  # the reported one's: new again
    assert _paused(_from(far, HOME).get(SESSION))                  # ... and the one it was said from


def test_after_this_wasnt_me_a_reported_sign_ins_network_is_a_new_network_again(ann, clock):
    """N4 with N121: the next sign-in from where the reported sign-in came is told as a new
    network."""
    _sign_in(_browser(ip=CAFE, ua=CHROME))
    clock.advance(minutes=1)
    home = _browser()
    _sign_in(home)
    _report(home)
    _reset()
    clock.advance(minutes=1)
    device = w._device(_sign_in_anew(home))                        # her browser - new again (N40)
    clock.advance(hours=1)
    _sign_in_anew(_browser(ip=CAFE, cookie=device))                # that browser, at the cafe
    told = [(e.ip_prefix, e.notified_at is not None) for e in _events(ann, "new_network")]
    assert told == [(CAFE_NET, True)]
    assert w.NEW_NETWORK in _told()


def test_another_employees_report_leaves_a_known_network_known(fake_pa, ann, clock):
    w.make_employee(fake_pa, "bob@acme.test")
    _sign_in(_browser(ip=CAFE))                                    # Ann's earlier sign-in from the cafe
    clock.advance(minutes=1)
    home = _browser()
    _sign_in(home)
    bobs = _browser(ua=CHROME)
    _sign_in(bobs, "bob@acme.test")
    _report(bobs)                                                  # Bob's "This wasn't me"
    assert _from(home, CAFE).get(SESSION).status_code == 200


@pytest.mark.parametrize("reason", ["confirm_again", "network_code_failed"])
def test_the_new_codes_have_their_sentences(reason):
    assert reason in (sessions.CONFIRM_AGAIN, sessions.NETWORK_CODE_FAILED)
    ended = security.SessionEnded(reason)
    assert ended.code == reason and ended.detail == security.ENDED_SENTENCES[reason]


# --- End, Forget and "This wasn't me" wait for the code too (Gate 2 answer A2: N126 withdrawn) ---
SECURITY = "/api/portal/security"


def _post_from(client, url):
    return client.post(url, headers={security.CSRF_HEADER: client.cookies.get(security.EMPLOYEE_CSRF_COOKIE)})


def _with_a_half_sign_in(clock):
    """The employee's browser, signed in; someone's half sign-in (the password typed)."""
    browser = _browser()
    _sign_in(browser)
    clock.advance(minutes=1)
    password_step(_browser(ua=CHROME, ip=CAFE), ANN)
    page = browser.get(SECURITY).json()
    return browser, page["unfinished"][0]["id"], page["devices"][0]["id"]


def _what_they_change(user_id, browser):
    """All the three could change: the other sign-in, the devices, the password,
    the sign-ins ended, the mail sent, the events written (but the pause's own)."""
    page = browser.get(SECURITY).json()
    with dbm.SessionLocal() as db:
        password = db.get(m.PortalUser, user_id).password_hash
        ended = db.query(m.PortalSession).filter(m.PortalSession.subject == user_id,
                                                 m.PortalSession.revoked_at.isnot(None)).count()
    return ([row["id"] for row in page["unfinished"]], [row["id"] for row in page["devices"]], password,
            ended, len(_told()),
            sorted((e.kind, e.session_id) for e in _events(user_id) if e.kind != "network_paused"))


def test_end_forget_and_this_wasnt_me_wait_for_the_code_on_a_new_network(ann, clock):
    """From a network the session has not used, each of the three waits for the
    employee's code - as every request but the sign-out does - and changes
    nothing; after the code from there, each works."""
    browser, half, device = _with_a_half_sign_in(clock)
    before = _what_they_change(ann, browser)
    away = _from(browser, TRAVEL)
    three = (f"{SECURITY}/sessions/{half}/end", f"{SECURITY}/devices/{device}/forget", f"{SECURITY}/wasnt-me")
    for url in three:
        r = _post_from(away, url)
        assert (r.status_code, r.json().get("code")) == (401, "confirm_again"), url
    assert _what_they_change(ann, browser) == before                  # nothing done, nobody told
    assert _confirm(away, _code()).json() == {"status": "ok"}
    r = _post_from(away, three[0])
    assert (r.status_code, r.json()) == (200, {"status": "ended"})
    r = _post_from(away, three[1])
    assert (r.status_code, r.json()) == (200, {"status": "forgotten"})
    r = _post_from(away, three[2])
    assert (r.status_code, r.json()["status"]) == (200, "reported")
    with dbm.SessionLocal() as db:
        assert db.get(m.PortalUser, ann).password_hash == security.RESET_BY_OWNER


def test_their_pause_is_noted_as_any_pause_and_is_no_activity(ann, clock):
    """Paused, they are noted as a paused read is (one network row, one
    `network_paused` event for the upkeep job) and keep nothing alive; on a
    known network they ask no code of their own (N11) and count as activity."""
    browser, half, device = _with_a_half_sign_in(clock)
    last_seen = _newest(ann).last_seen_at
    clock.advance(minutes=5)
    away = _from(browser, TRAVEL)
    assert _paused(_post_from(away, f"{SECURITY}/devices/{device}/forget"))
    assert _paused(_post_from(away, f"{SECURITY}/sessions/{half}/end"))
    assert _paused(_post_from(away, f"{SECURITY}/wasnt-me"))
    assert _newest(ann).last_seen_at == last_seen
    assert _networks(ann) == [(TRAVEL_NET, False, 0)]
    assert [e.ip_prefix for e in _events(ann, "network_paused")] == [TRAVEL_NET]
    assert _post_from(browser, f"{SECURITY}/sessions/gone/end").status_code == 404
    assert _newest(ann).last_seen_at > last_seen                 # at home: activity (even a 404)
