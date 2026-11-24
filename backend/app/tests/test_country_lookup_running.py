"""The lookup service for a RUNNING console session (Phase 7b, step 5 item 4: N207; design calls N316
onward).

* A request of a running session from a network that is NOT the session's own, inside by the files,
  with the tick on, a service there and no remembered answer: the question goes out in the background
  with a callback - at most once per session and network in a process (a small bounded memo), never a
  question or a callback per request, never waited for. Nothing is asked about the session's own
  network (its sign-in asked), one the files put outside, without the tick or a service, or when an
  answer is remembered.
* The late answer is ONE function for a sign-in and a running session (security.late_answer): when it
  puts the network outside, the ONE writer puts it on record in the session's words (item 1's), the
  emails go after its commit - and from then on Block refuses the session's next request from there
  (it reads the remembered answer).
* The code to go on that gave a day trust asks with its own callback, which clears that trust when the
  answer puts the network outside.
* The late answer and a real refused request of the same session at once write one event (SQLite here,
  Postgres in test_postgres.py).
A fake provider replaces the opener (the outermost I/O); only the client's address, the clock and the
mail transport are replaced besides. The country data is the made-up sample (2.x France, 5.1.x Germany,
3.x the US)."""
from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.accounts import sessions, sign_in_watch
from app.api import security
from app.config import settings
from app.countries import lookup
from app.db import models as m
from app.mail import mailer
from app.main import app
from app.tests import test_country_lookup_sign_in as lookup_sign_in
from app.tests import test_country_running as running
from app.tests import test_sign_in_watch as watch
from app.tests.test_country_day_trust import LYON, MIDNIGHT, PARIS_NET, _device, _on
from app.tests.test_country_lookup_sign_in import _settle, _until, _waits
from app.tests.test_country_running import (
    ALERT,
    BERLIN,
    HOME,
    HOME_NET,
    HOME_TOO,
    NOTICE,
    PARIS,
    PAUSED,
    REFUSED_401,
    US,
    A,
    K,
    _code,
    _events,
    _keepalive,
    _session,
    _set,
    _signed_in,
    _subjects,
)
from app.tests.test_session_networks import _confirm, _from

tid, clock, people = running.tid, running.clock, running.people      # the same fixtures
_country_data = running._country_data                                 # the made-up sample, autouse
provider = lookup_sign_in.provider                                    # the fake service, by the opener

PARIS_FIRST, LYON_FIRST = "2.5.5.0", "2.7.7.0"                        # what the service is asked
FIREFOX = watch.FIREFOX
LYON_NET = "2.7.7.0/24"


@pytest.fixture
def late(monkeypatch):
    """Each late answer, once security.late_answer has dealt with it."""
    done, real = [], security.late_answer

    def spy(answer, **kw):
        try:
            real(answer, **kw)
        finally:
            done.append(answer)
    monkeypatch.setattr(security, "late_answer", spy)
    return done


def _ticked(user, tid, clock, mode):
    """`user` signed in from home while the setting was off (the sign-in asked nothing); now `mode` with
    the tick on."""
    browser = _signed_in(user, clock)
    _set(tid, mode, second_source=True)
    return browser


def _answer(provider, late, country, n=1):
    """The held question is answered `country`; wait until `n` callbacks have run."""
    provider.country = country
    provider.gate.set()
    _until(lambda: len(late) >= n)
    _settle()


def _down(provider, monkeypatch):
    """The service cannot be reached: each question is recorded, then fails."""
    def refuse(req, timeout=None):
        provider.requests.append(req.full_url.rsplit("/", 1)[1])
        raise OSError("the service cannot be reached")
    monkeypatch.setattr(provider, "open", refuse)


# --- the question ---------------------------------------------------------------------------------------
@pytest.mark.parametrize("mode", ["alert", "block"])
def test_a_request_from_another_network_asks_once_in_the_background(people, tid, clock, provider, late,
                                                                    monkeypatch, mode):
    amy = people["amy"]
    browser = _ticked(amy, tid, clock, mode)
    waits, _ = _waits(monkeypatch)
    provider.gate = threading.Event()
    away = _from(browser, PARIS)
    for _ in range(3):
        assert _code(away.get(f"{A}/session")) == PAUSED            # inside by the files: N19 as today
    _until(lambda: provider.requests)
    _answer(provider, late, "FR")
    assert provider.requests == [PARIS_FIRST] and late == ["FR"]     # one question, one callback
    assert waits == []                                               # never waited for
    assert _events(amy) == []                                        # it agrees: nothing


def test_a_question_that_failed_is_not_asked_again_by_each_request(people, tid, clock, provider, late,
                                                                   monkeypatch):
    amy = people["amy"]
    browser = _ticked(amy, tid, clock, "alert")
    _down(provider, monkeypatch)
    away = _from(browser, PARIS)
    for _ in range(3):
        assert _code(away.get(f"{A}/session")) == PAUSED
        _settle()
    assert provider.requests == [PARIS_FIRST] and late == [None]    # no answer: the files decided


@pytest.mark.parametrize("how", ["own_network", "outside_by_the_files", "no_tick", "no_service",
                                 "remembered"])
def test_nothing_is_asked_unless_it_is_to_be(people, tid, clock, provider, late, monkeypatch, how):
    amy = people["amy"]
    browser = _signed_in(amy, clock)
    _set(tid, "alert", second_source=how != "no_tick")
    if how == "no_service":
        monkeypatch.setattr(settings, "COUNTRY_LOOKUP_KEY", "")
    if how == "remembered":
        with base.SessionLocal() as s:
            s.add(m.NetworkCountry(network=PARIS_NET, country="FR", answered_at=lookup._now()))
            s.commit()
    ip = {"own_network": HOME_TOO, "outside_by_the_files": US}.get(how, PARIS)
    _from(browser, ip).get(f"{A}/session")
    _settle()
    assert provider.requests == [] and late == []


def test_a_running_sessions_questions_count_on_the_persons_account(people, tid, clock, provider, late,
                                                                    monkeypatch):
    amy = people["amy"]
    browser = _ticked(amy, tid, clock, "alert")
    monkeypatch.setattr(lookup, "ACCOUNT_DAILY_MAX", 1)                 # the early review's S4 (b), N328
    for ip in (PARIS, LYON):
        _from(browser, ip).get(f"{A}/session")
        _settle()
    assert provider.requests == [PARIS_FIRST]                           # Lyon's: the files decide


def test_the_memo_is_bounded(people, tid, clock, provider, late, monkeypatch):
    amy = people["amy"]
    browser = _ticked(amy, tid, clock, "alert")
    monkeypatch.setattr(security, "ASKED_MAX", 2)
    for ip in (PARIS, BERLIN, LYON):
        _from(browser, ip).get(f"{A}/session")
        _settle()
    assert len(security._asked) == 2
    assert list(security._asked)[-2:] == [(_session(amy).id, "5.1.1.0/24"), (_session(amy).id, LYON_NET)]


# --- the late answer -------------------------------------------------------------------------------------
def test_a_late_outside_answer_under_block_reaches_the_running_session(people, tid, clock, provider, late):
    amy = people["amy"]
    browser = _ticked(amy, tid, clock, "block")
    provider.gate = threading.Event()
    away = _from(browser, PARIS)
    assert _code(away.get(f"{A}/session")) == PAUSED                 # by the files: inside, N19
    _answer(provider, late, "US")
    assert _events(amy) == [(K.blocked_country, PARIS_NET,
                             {"country": "FR", "second": "US", "outside": ["US"], "running": True,
                              "late": True, "admins": True}, True)]
    assert _subjects("amy@northwind.test") == [NOTICE + sign_in_watch.RUNNING_BLOCKED]
    assert _subjects("boss@northwind.test") == [ALERT + sign_in_watch.RUNNING_BLOCKED_ADMIN]
    assert _code(away.get(f"{A}/session")) == REFUSED_401             # from now on: refused there
    assert len(_events(amy)) == 1                                     # ... and on record once
    assert _session(amy).revoked_at is None
    assert _keepalive(browser).status_code == 200                     # from home it goes on


def test_a_late_outside_answer_under_alert_has_the_sessions_words(people, tid, clock, provider, late):
    amy = people["amy"]
    browser = _ticked(amy, tid, clock, "alert")
    provider.gate = threading.Event()
    away = _from(browser, PARIS)
    away.get(f"{A}/session")
    _answer(provider, late, "US")
    assert [(k, d.get("running")) for k, _, d, _ in _events(amy)] == [(K.outside_country, True)]
    assert _subjects("amy@northwind.test") == [NOTICE + sign_in_watch.RUNNING_OUTSIDE]
    assert _subjects("boss@northwind.test") == [ALERT + sign_in_watch.RUNNING_OUTSIDE_ADMIN]
    assert _code(away.get(f"{A}/session")) == PAUSED                  # Alert: N19 as today
    assert len(_events(amy)) == 1


# --- the code to go on ----------------------------------------------------------------------------------
def test_the_code_to_go_ons_callback_clears_the_day_trust_it_gave(people, tid, clock, provider, late):
    amy = people["amy"]
    browser = _ticked(amy, tid, clock, "block")                       # no day trust: signed in while Off
    provider.gate = threading.Event()
    lyon = _on(browser, LYON)
    assert _code(lyon.get(f"{A}/session")) == PAUSED                  # asks (the request's callback)
    r = _confirm(lyon, watch._code(amy["totp_secret"], clock))
    assert r.json() == {"status": "ok"}, r.text
    assert _device(amy).replace(tzinfo=MIDNIGHT.tzinfo) == MIDNIGHT    # trusted until Paris midnight
    _answer(provider, late, "US", n=2)
    assert provider.requests == [LYON_FIRST] and late == ["US", "US"]  # one question, two callbacks
    assert _device(amy) is None                                        # the trust it gave is cleared
    assert [k for k, *_ in _events(amy)] == [K.blocked_country]
    assert _code(lyon.get(f"{A}/session")) == REFUSED_401


def test_the_code_to_go_ons_day_trust_stays_when_the_answer_agrees(people, tid, clock, provider, late):
    amy = people["amy"]
    browser = _ticked(amy, tid, clock, "block")
    provider.gate = threading.Event()
    lyon = _on(browser, LYON)
    assert _confirm(lyon, watch._code(amy["totp_secret"], clock)).json() == {"status": "ok"}
    _answer(provider, late, "FR", n=2)
    assert _device(amy).replace(tzinfo=MIDNIGHT.tzinfo) == MIDNIGHT
    assert lyon.get(f"{A}/session").status_code == 200


# --- the race ------------------------------------------------------------------------------------------
def late_answer_and_a_refused_request_at_once(user_id: str) -> tuple[list, int]:
    """The late answer (security.late_answer: "US" for the session's own French network) and a REAL
    request of the same session - refused under Block, as the remembered answer says US - at the same
    moment: (what each said, the events written). The person's organisation must be on Block with the
    tick, France trusted, and the country data in; the answer "US" for HOME's network is remembered."""
    with base.SessionLocal() as s:
        token, row = sessions.issue(s, user_id, m.SessionApp.console, ip=HOME, ua=FIREFOX)
        s.commit()
        sid = row.id
    start, done = threading.Barrier(2), []

    def the_callback():
        start.wait()
        security.late_answer("US", user_id=user_id, app=m.SessionApp.console, session_id=sid,
                             judged=HOME_NET, network=HOME_NET, family="Firefox on Windows", device=None,
                             trusted=None)
        done.append("callback")

    def a_request():
        client = TestClient(app, client=(HOME, 4567),
                            headers={"User-Agent": FIREFOX, "Authorization": f"Bearer {token}"})
        start.wait()
        done.append(client.get(f"{A}/session").json().get("code"))

    threads = [threading.Thread(target=f) for f in (the_callback, a_request)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    with base.SessionLocal() as s:
        written = s.query(m.SignInEvent).filter(
            m.SignInEvent.session_id == sid,
            m.SignInEvent.kind.in_((K.outside_country, K.blocked_country))).count()
    assert mailer.wait_until_sent()
    return sorted(map(str, done)), written


def test_the_late_answer_and_a_real_refused_request_write_one_event(people, tid, clock, provider):
    _set(tid, "block", second_source=True)
    with base.SessionLocal() as s:
        s.add(m.NetworkCountry(network=HOME_NET, country="US", answered_at=lookup._now()))
        s.commit()
    for _ in range(3):
        said, written = late_answer_and_a_refused_request_at_once(people["amy"]["id"])
        assert said == ["callback", "outside_country"] and written == 1


# --- FX16 (the silent-failure review's F3, N433): a question the lookup refused unsent ---------------------
def _lookup_clock(monkeypatch, at):
    t = [at]
    monkeypatch.setattr(lookup, "_now", lambda: t[0])
    return t


def _asks(monkeypatch):
    """The networks each lookup.ask was given, as it is called (a refused question's callback comes in a
    worker's thread, later)."""
    asks, real = [], lookup.ask
    monkeypatch.setattr(lookup, "ask", lambda net, *a, **kw: asks.append(net) or real(net, *a, **kw))
    return asks


@pytest.mark.parametrize("why", ["breaker", "account"])
def test_a_question_refused_unsent_is_asked_again_once_it_has_waited(people, tid, clock, provider, late,
                                                                     monkeypatch, why):
    """Refused unsent: the breaker - asked again after BREAKER_FOR; the account's quota (and the cap) -
    once the UTC day has changed, here 2 minutes later at midnight. Not again before."""
    amy = people["amy"]
    browser = _ticked(amy, tid, clock, "alert")
    at = (10, 0) if why == "breaker" else (23, 58)
    t = _lookup_clock(monkeypatch, datetime(2026, 11, 12, *at, tzinfo=timezone.utc))
    if why == "breaker":
        monkeypatch.setattr(lookup, "_open_until", t[0] + lookup.BREAKER_FOR)
    else:
        monkeypatch.setattr(lookup, "ACCOUNT_DAILY_MAX", 1)
        _from(browser, BERLIN).get(f"{A}/session")                       # her account's one question today
        _settle()
    asked, asks = list(provider.requests), _asks(monkeypatch)
    away = _from(browser, PARIS)
    for _ in range(3):
        away.get(f"{A}/session")
        _settle()
    assert provider.requests == asked and asks == [PARIS_NET]            # refused once, not asked again yet
    t[0] += lookup.BREAKER_FOR if why == "breaker" else timedelta(minutes=2)
    for _ in range(2):
        away.get(f"{A}/session")
        _settle()
    assert provider.requests == [*asked, PARIS_FIRST] and asks == [PARIS_NET] * 2       # asked again - once


def test_a_sign_ins_question_refused_unsent_is_asked_by_its_running_session(people, tid, clock, provider,
                                                                            late, monkeypatch):
    """The sign-in went on by the files and its question was refused unsent (the breaker): once that has
    waited, the running session asks about its own network - once."""
    amy = people["amy"]
    t = _lookup_clock(monkeypatch, datetime(2026, 11, 12, 10, 0, tzinfo=timezone.utc))
    monkeypatch.setattr(lookup, "_open_until", t[0] + lookup.BREAKER_FOR)
    _set(tid, "alert", second_source=True)
    browser = _signed_in(amy, clock)
    assert _keepalive(browser).status_code == 200
    _settle()
    assert provider.requests == []                                       # the breaker still open
    t[0] += lookup.BREAKER_FOR
    for _ in range(2):
        assert _keepalive(browser).status_code == 200
        _settle()
    assert provider.requests == [HOME_NET.split("/")[0]]



def test_the_writer_keeps_the_cap_for_the_late_answer(people, tid, clock, provider, monkeypatch):
    """S4 stays the writer's own (FX6, N427): the lookup's late answer comes to
    it with no read before it - for a session past the cap it puts nothing on
    record (and two requests at the cap's edge meet there too)."""
    amy = people["amy"]
    browser = _ticked(amy, tid, clock, "block")
    monkeypatch.setattr(sign_in_watch, "_over_said", [None, 0])
    cap = sign_in_watch.OUTSIDE_PER_SESSION_HOUR
    running._hourly_networks(browser, clock, 1, cap)                     # the hour's cap, used up
    assert len(_events(amy)) == cap
    security.late_answer("US", user_id=amy["id"], app=m.SessionApp.console, session_id=_session(amy).id,
                         judged=PARIS_NET, network=PARIS_NET, family="Firefox on Windows", device=None,
                         trusted=None)
    assert len(_events(amy)) == cap                                      # nothing past the cap
