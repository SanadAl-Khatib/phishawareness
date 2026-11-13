"""A portal administrator's CHANGE asks PhishAwareness first (Phase 7a, Gate 2 G2-F 5 - N175).

PhishAwareness cannot call the portal: a sign-in ended there (End on the console's
Security page, "This wasn't me", a disabled account, a role change) was learnt here only
at the next check, at most once a minute (RECHECK_EVERY) - and until then the admin pages
kept working, changes included.

* Every administrator request that CHANGES something - any method but GET, HEAD, OPTIONS -
  asks PhishAwareness NOW, before it does anything: a sign-in ended there changes nothing
  here from that moment.
* Reading keeps the minute: a GET within it is still served (the residual, pinned here).
* No answer: as a forced check - the change goes on within TRUST_UNREACHABLE of the last
  good answer, then 503. A change inside CHECK_PAUSE after a check got no answer is answered
  without asking again (review CR-M3: each would wait for the timeout on a shared worker).
* Not asked by: "Am I still signed in?", the code for a new network, the sign-in and the
  sign-out; and a request paused for the network code (N19) does nothing and asks nothing.
"""
import pytest

import app.db as dbm
from app import models as m
from app import security
from app.tests.accounts import admin_sign_in
from app.tests.test_admin_session_networks import (
    CONFIRM,
    LOGOUT,
    SESSION,
    TRAVEL,
    _from,
    _paused,
    _signed_in,
    clock,
    mail_env,
)

__all__ = ["clock", "mail_env"]          # the fixtures, used by name

OVERVIEW = "/api/portal/admin/overview"
SETTINGS = "/api/portal/admin/settings"
CHANGES = [("PUT", SETTINGS, {"inperson_after_days": 12}),               # current_org_admin
           ("POST", "/api/portal/admin/sync", None),                     # current_admin
           ("POST", "/api/portal/admin/policies", {"title": "T", "body_html": "B"}),
           ("DELETE", "/api/portal/admin/modules/no-such-module", None),
           ("POST", "/api/portal/admin/activity/review/no-such-entry/reviewed", {"note": ""})]


def _csrf(client) -> dict:
    return {security.CSRF_HEADER: client.cookies.get(security.ADMIN_CSRF_COOKIE)}


def _send(client, method, path, body):
    return client.request(method, path, json=body, headers=_csrf(client))


def _inperson_after_days():
    with dbm.SessionLocal() as db:
        row = db.get(m.Setting, "singleton")
        return None if row is None else row.inperson_after_days


def _revoked_reason():
    with dbm.SessionLocal() as db:
        row = (db.query(m.PortalSession).filter_by(kind="admin")
               .order_by(m.PortalSession.created_at.desc()).first())
        return row.revoked_reason


# --- an ended sign-in changes nothing -------------------------------------------------------------
@pytest.mark.parametrize("code", ["ended_by_owner", "reported"])
def test_a_sign_in_ended_there_changes_nothing_here_within_the_minute(fake_pa, clock, code):
    browser = _signed_in()
    before = _inperson_after_days()
    clock.advance(seconds=10)                       # the sign-in's own check was just now
    fake_pa.end(fake_pa.last_token, code)
    r = _send(browser, "PUT", SETTINGS, {"inperson_after_days": 12})
    assert (r.status_code, r.json().get("code")) == (401, code)
    assert r.json()["detail"] == security.ENDED_SENTENCES[code]
    assert _inperson_after_days() == before != 12                       # nothing changed
    assert fake_pa.checks == [fake_pa.last_token] and _revoked_reason() == code


@pytest.mark.parametrize("method,path,body", CHANGES)
def test_every_change_asks_first(fake_pa, clock, method, path, body):
    browser = _signed_in()
    clock.advance(seconds=10)
    fake_pa.end(fake_pa.last_token, "ended_by_owner")
    r = _send(browser, method, path, body)
    assert (r.status_code, r.json().get("code")) == (401, "ended_by_owner")
    assert len(fake_pa.checks) == 1


def test_a_change_from_a_live_sign_in_is_made_after_the_answer(fake_pa, clock):
    browser = _signed_in()
    clock.advance(seconds=10)
    assert _send(browser, "PUT", SETTINGS, {"inperson_after_days": 12}).status_code == 200
    assert _inperson_after_days() == 12 and fake_pa.checks == [fake_pa.last_token]
    clock.advance(seconds=1)
    assert _send(browser, "PUT", SETTINGS, {"inperson_after_days": 13}).status_code == 200
    assert len(fake_pa.checks) == 2                 # each change asks, not once a minute


# --- reading keeps the minute (the residual) ---------------------------------------------------------
def test_reading_is_served_within_the_minute_and_refused_after_it(fake_pa, clock):
    browser = _signed_in()
    fake_pa.end(fake_pa.last_token, "ended_by_owner")
    clock.advance(seconds=59)
    assert browser.get(OVERVIEW).status_code == 200
    assert browser.get(SETTINGS).status_code == 200
    assert fake_pa.checks == []
    clock.advance(seconds=1)
    r = browser.get(OVERVIEW)
    assert (r.status_code, r.json().get("code")) == (401, "ended_by_owner")


# --- no answer from PhishAwareness ---------------------------------------------------------------------
def test_a_change_without_an_answer_goes_on_within_five_minutes_then_is_refused(fake_pa, clock):
    browser = _signed_in()
    fake_pa.reachable = False
    clock.advance(seconds=30)
    assert _send(browser, "PUT", SETTINGS, {"inperson_after_days": 12}).status_code == 200
    assert len(fake_pa.checks) == 1                 # asked, no answer: within TRUST_UNREACHABLE
    clock.advance(minutes=5)
    r = _send(browser, "PUT", SETTINGS, {"inperson_after_days": 13})
    assert r.status_code == 503 and r.headers["retry-after"]
    assert _inperson_after_days() == 12 and _revoked_reason() is None   # on hold, not ended


def test_changes_inside_the_pause_after_no_answer_do_not_ask_again(fake_pa, clock):
    """Review CR-M3 kept for changes: one check without an answer, then the
    session's requests - changes too - do not wait on PhishAwareness again
    for CHECK_PAUSE."""
    browser = _signed_in()
    fake_pa.reachable = False
    clock.advance(seconds=30)
    for days in (12, 13, 14):
        assert _send(browser, "PUT", SETTINGS, {"inperson_after_days": days}).status_code == 200
        clock.advance(seconds=4)
    assert len(fake_pa.checks) == 1
    clock.advance(seconds=security.CHECK_PAUSE.total_seconds())
    assert _send(browser, "PUT", SETTINGS, {"inperson_after_days": 15}).status_code == 200
    assert len(fake_pa.checks) == 2


def test_inside_the_pause_a_change_is_still_refused_after_five_minutes(fake_pa, clock):
    browser = _signed_in()
    clock.advance(minutes=4, seconds=50)
    assert browser.get(OVERVIEW).status_code == 200             # the last good answer
    fake_pa.reachable = False
    clock.advance(minutes=4, seconds=55)
    assert _send(browser, "PUT", SETTINGS, {"inperson_after_days": 12}).status_code == 200
    clock.advance(seconds=5)
    r = _send(browser, "PUT", SETTINGS, {"inperson_after_days": 13})
    assert r.status_code == 503 and len(fake_pa.checks) == 2   # refused without asking again
    assert _inperson_after_days() == 12


# --- what does not ask --------------------------------------------------------------------------------
def test_the_session_question_the_network_code_and_signing_in_and_out_do_not_ask(fake_pa, clock):
    browser = _signed_in()
    assert fake_pa.checks == []                                 # the sign-in
    clock.advance(seconds=10)
    assert browser.get(SESSION).status_code == 200              # "Am I still signed in?"
    away = _from(browser, TRAVEL)
    assert _paused(_send(away, "PUT", SETTINGS, {"inperson_after_days": 12}))
    assert _inperson_after_days() != 12                         # paused: nothing done
    r = away.post(CONFIRM, json={"code": "123456"}, headers=_csrf(away))
    assert r.status_code == 200 and fake_pa.step_ups            # the code's own check
    assert browser.post(LOGOUT, headers=_csrf(browser)).status_code == 200
    assert fake_pa.checks == []


def test_a_change_paused_for_the_network_code_asks_nothing_of_an_ended_sign_in(fake_pa, clock):
    browser = _signed_in()
    clock.advance(seconds=10)
    fake_pa.end(fake_pa.last_token, "ended_by_owner")
    away = _from(browser, TRAVEL)
    assert _paused(_send(away, "PUT", SETTINGS, {"inperson_after_days": 12}))
    assert fake_pa.checks == [] and _revoked_reason() is None


def test_a_second_admin_sign_in_is_no_change_of_the_first(client, fake_pa):
    """The sign-in itself goes to /auth/verify, never to the session check."""
    admin_sign_in(client)
    admin_sign_in(client)
    assert fake_pa.checks == []
