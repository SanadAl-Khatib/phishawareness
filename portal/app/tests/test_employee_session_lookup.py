"""The lookup service for an employee's RUNNING session (Phase 7b, step 7 item 4;
design calls N207, N316-N320 - the backend's test_country_lookup_running.py, for
the portal).

* A request from a network that is not the session's own, inside by the files,
  with the tick on, a service on this portal and no remembered answer, sends the
  question in the background - once per session and network in this process (a
  bounded memo); nothing waits.
* Its late answer (security.late_answer, the ONE late answer) puts the session's
  use of that network on record when it says outside - in the session's words -
  and from then on Block refuses the session's next request from there (the
  remembered answer). The code to go on that gave a day trust asks with a
  callback of its own that clears that trust.
* The late answer and a real refused request of the same session at once write
  one event.
The provider is faked at the lookup's opener (the outermost I/O); the database is
a file (the worker threads write).
"""
from __future__ import annotations

import threading
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import app.db as dbm
from app import models as m
from app import security, sessions
from app.accounts import sign_in_watch
from app.countries import lookup
from app.mail import mailer
from app.main import app
from app.tests import test_employee_session_countries as s
from app.tests import test_employee_sign_in_countries as c
from app.tests import test_employee_sign_in_lookup as lk

mail_env, table, clock, provider, people, late = c.mail_env, c.table, c.clock, lk.provider, lk.people, lk.late
ANN, FR_IP, DE_IP, US_IP, FIREFOX = c.ANN, c.FR_IP, c.DE_IP, c.US_IP, c.FIREFOX
FR_NET, DE_NET, DE2_IP, FR2_IP = s.FR_NET, s.DE_NET, "5.1.5.10", s.FR2_IP
SESSION, CONFIRM = s.SESSION, s.CONFIRM
OUTSIDE_401, PAUSED_401 = s.OUTSIDE_401, s.PAUSED_401
_said, _from, _csrf, _running = s._said, s._from, s._csrf, s._running


def _asks(monkeypatch) -> list:
    """Each lookup.ask: (network, has a callback, account) - nothing is really asked; each "went out"."""
    calls = []
    monkeypatch.setattr(lookup, "ask", lambda network, then=None, *, account=None, counted=False:
                        calls.append((network, then is not None, account)) or True)
    return calls


def _signed_in():
    """Ann, signed in from France with no setting yet: no question at her sign-in, no day trust."""
    return s._signed_in()


# --- the question ---------------------------------------------------------------------------------------
def test_a_request_from_another_network_asks_once_in_the_background(people, provider, late):
    browser = _signed_in()
    provider.country = "DE"
    lk._set("alert")
    away = _from(browser, DE_IP)
    for _ in range(3):
        assert _said(away.get(SESSION)) == PAUSED_401          # N19 asks as before; nothing waits
    lk._settle()
    lk._until(lambda: late)                                     # its callback has run
    assert provider.requests == ["5.1.4.0"] and late == ["DE"]  # one question, one callback
    assert _running() == []                                     # inside by both: nothing on record


def test_a_question_without_an_answer_is_not_asked_again_by_each_request(people, monkeypatch):
    browser = _signed_in()
    lk._set("block")
    asked = _asks(monkeypatch)
    away = _from(browser, DE_IP)
    for _ in range(3):
        assert _said(away.get(SESSION)) == PAUSED_401
    assert asked == [(DE_NET, True, c._id(ANN))]               # once - on the employee's account (S4)


@pytest.mark.parametrize("how", ["the session's own", "outside by the files", "no tick", "remembered",
                                 "off"])
def test_nothing_is_asked_unless_it_is_to_be(people, monkeypatch, how):
    browser = _signed_in()
    lk._set("alert", second=how != "no tick")
    if how == "remembered":
        s._remember(DE_NET, "DE")
    if how == "off":
        c._set("off")
    asked = _asks(monkeypatch)
    ip = {"the session's own": FR_IP, "outside by the files": US_IP}.get(how, DE_IP)
    (browser if how == "the session's own" else _from(browser, ip)).get(SESSION)
    assert asked == []


def test_the_memo_is_bounded(people, monkeypatch):
    browser = _signed_in()
    lk._set("block")
    monkeypatch.setattr(security, "ASKED_MAX", 2)
    security._asked.clear()
    asked = _asks(monkeypatch)
    for ip in (DE_IP, DE2_IP, FR2_IP, DE_IP, FR2_IP):
        _from(browser, ip).get(SESSION)
    assert [n for n, *_ in asked] == [DE_NET, "5.1.5.0/24", "2.1.3.0/24", DE_NET]    # the oldest forgotten
    assert len(security._asked) == 2


# --- the late answer ------------------------------------------------------------------------------------
def test_a_late_outside_answer_under_block_reaches_the_running_session(people, provider, late):
    browser = _signed_in()
    provider.country = "US"
    lk._set("block")
    away = _from(browser, DE_IP)
    assert _said(away.get(SESSION)) == PAUSED_401              # by the files: inside, a new network
    lk._settle()
    lk._until(lambda: late)
    assert late == ["US"]
    assert _running() == [("blocked_country", DE_NET, {"country": "DE", "second": "US", "outside": ["US"],
                                                       "running": True, "late": True, "admins": True})]
    assert c._headlines() == [s.RUNNING_BLOCKED]
    assert _said(away.get(SESSION)) == OUTSIDE_401             # the remembered answer: refused from now on
    assert len(_running()) == 1                                 # still one event
    assert browser.get(SESSION).status_code == 200              # home goes on


def test_a_late_outside_answer_under_alert_has_the_sessions_words(people, provider, late):
    browser = _signed_in()
    provider.country = "US"
    lk._set("alert")
    assert _said(_from(browser, DE_IP).get(SESSION)) == PAUSED_401
    lk._settle()
    lk._until(lambda: late)
    assert [k for k, _, _ in _running()] == ["outside_country"]
    assert c._headlines() == [s.RUNNING_OUTSIDE]


def test_the_code_to_go_ons_callback_clears_the_day_trust_it_gave(people, provider, late):
    browser = _signed_in()
    provider.country = "US"
    lk._set("block")
    away = _from(browser, DE_IP)
    r = away.post(CONFIRM, json={"code": s._code()}, headers=_csrf(away))
    assert r.json() == {"status": "ok"}                         # by the files: inside - the day trust given
    lk._settle()
    lk._until(lambda: len(late) == 2)                           # the request's question, the code's own
    assert c._trusted() == [None]                               # ... and cleared by its answer
    assert [k for k, _, _ in _running()] == ["blocked_country"]
    assert _said(away.get(SESSION)) == OUTSIDE_401


def test_the_code_to_go_ons_day_trust_stays_when_the_answer_agrees(people, provider, late):
    browser = _signed_in()
    provider.country = "DE"
    lk._set("block")
    away = _from(browser, DE_IP)
    assert away.post(CONFIRM, json={"code": s._code()}, headers=_csrf(away)).json() == {"status": "ok"}
    lk._settle()
    lk._until(lambda: len(late) == 2)
    assert c._trusted() == [c.PARIS_MIDNIGHT] and _running() == []
    assert _from(browser, FR2_IP).get(SESSION).status_code == 200


# --- the race -------------------------------------------------------------------------------------------
def _late_answer_and_a_refused_request_at_once(user_id: str) -> tuple[list, int]:
    """The late answer ("US" for the session's own French network) and a REAL request of the same session
    - refused under Block, as the remembered answer says US - at the same moment: (what each said, the
    events written)."""
    with dbm.SessionLocal() as db:
        token, row = sessions.issue(db, sessions.EMPLOYEE, user_id, ip=FR_IP, ua=FIREFOX)
        db.commit()
        sid = row.id
    start, done = threading.Barrier(2), []

    def the_callback():
        start.wait()
        security.late_answer("US", user_id=user_id, session_id=sid, judged=FR_NET, network=FR_NET,
                             family="Firefox on Windows", device=None, trusted=None)
        done.append("callback")

    def a_request():
        client = TestClient(app, client=(FR_IP, 4567),
                            headers={"user-agent": FIREFOX, "Authorization": f"Bearer {token}"})
        start.wait()
        done.append(client.get(SESSION).json().get("code"))

    threads = [threading.Thread(target=f) for f in (the_callback, a_request)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    with dbm.SessionLocal() as db:
        written = db.query(m.PortalSignInEvent).filter(
            m.PortalSignInEvent.session_id == sid, m.PortalSignInEvent.kind.in_(c.KINDS)).count()
    assert mailer.wait_until_sent(10)
    return sorted(map(str, done)), written


def test_the_late_answer_and_a_real_refused_request_write_one_event(people, provider):
    lk._set("block")
    s._remember(FR_NET, "US")
    for _ in range(3):
        said, written = _late_answer_and_a_refused_request_at_once(c._id(ANN))
        assert said == ["callback", "outside_country"] and written == 1


# --- FX16 (the silent-failure review's F3, N433): a question the lookup refused unsent ---------------------
def _breaker_open(monkeypatch):
    t = [datetime(2026, 11, 12, 10, 0, tzinfo=timezone.utc)]
    monkeypatch.setattr(lookup, "_now", lambda: t[0])
    monkeypatch.setattr(lookup, "_open_until", t[0] + lookup.BREAKER_FOR)
    return t


def test_a_question_refused_unsent_is_asked_again_once_the_breaker_closed(people, provider, late,
                                                                         monkeypatch):
    browser = _signed_in()
    lk._set("alert")
    t = _breaker_open(monkeypatch)
    asks, real = [], lookup.ask               # each lookup.ask as it is called (its callback comes later)
    monkeypatch.setattr(lookup, "ask", lambda net, *a, **kw: asks.append(net) or real(net, *a, **kw))
    away = _from(browser, DE_IP)
    for _ in range(3):
        away.get(SESSION)
        lk._settle()
    assert provider.requests == [] and asks == [DE_NET]                 # refused once, not asked again yet
    t[0] += lookup.BREAKER_FOR
    for _ in range(2):
        away.get(SESSION)
        lk._settle()
    assert provider.requests == ["5.1.4.0"] and asks == [DE_NET] * 2    # asked again - once


def test_a_sign_ins_question_refused_unsent_is_asked_by_its_running_session(people, provider, late,
                                                                            monkeypatch):
    t = _breaker_open(monkeypatch)
    lk._set("alert")
    browser = _signed_in()                                              # by the files: its question refused
    browser.get(SESSION)
    lk._settle()
    assert provider.requests == []
    t[0] += lookup.BREAKER_FOR
    for _ in range(2):
        browser.get(SESSION)
        lk._settle()
    assert provider.requests == ["2.1.2.0"]                             # its own network, once



def test_the_writer_keeps_the_cap_for_the_late_answer(people, provider, clock, monkeypatch):
    """S4 stays the writer's own (FX6, N427): the lookup's late answer comes to
    it with no read before it - for a session past the cap it puts nothing on
    record (and two requests at the cap's edge meet there too)."""
    browser = _signed_in()
    lk._set("block")
    monkeypatch.setattr(sign_in_watch, "_over_said", [None, 0])
    cap = sign_in_watch.OUTSIDE_PER_SESSION_HOUR
    for i in range(cap):                                                  # the hour's cap, used up
        assert _said(_from(browser, f"3.201.{i}.10").get(SESSION)) == OUTSIDE_401
    assert len(_running()) == cap
    security.late_answer("US", user_id=c._id(ANN), session_id=s._session().id, judged=DE_NET, network=DE_NET,
                         family="Firefox on Windows", device=None, trusted=None)
    assert len(_running()) == cap                                         # nothing past the cap
