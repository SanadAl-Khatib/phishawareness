"""A running console session outside the trusted countries (Phase 7b, step 5
item 1: N192, N205, N207; design calls N303 onward).

* Every request of a console session asks first where its network stands NOW,
  by both sources - the registries' files and, with the tick, the lookup's
  REMEMBERED answer (a running session never waits and this check sends
  nothing) - before 7a's network check (N19). A network outside counts as
  outside even when it is otherwise "known" (N192: history must not get round
  Block).
* Block, and no allowance of the person covers it: 401 `outside_country` - NOT
  an end: the session is not revoked, the request does nothing else and is no
  activity, the same session works on from a trusted network. The sign-out is
  never refused.
* Block with an allowance, or Alert: on to N19's check as today.
* The record: the ONE writer (sign_in_watch.outside_country, `running=True`),
  once per session, network and kind (N303), in a short write of its own beside
  the request - and only after a plain read found none (the write lock is not
  taken by every request); the emails after its commit; a busy database skips it
  (logged), the next request tries again.
* Off, no setting, no country data, the install's switch, the super
  administrator, a network inside: exactly as today.
Only the client's address, the clock, the mail transport and (for a busy
database) the side write's commit are replaced; the country data is the
made-up sample (2.x France, 5.1.x Germany, 3.x the US, 1.0.16.x Japan)."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy.exc import OperationalError

import app.db.base as base
from app import countries
from app.accounts import sessions, sign_in_watch
from app.api import security
from app.config import settings
from app.countries import lookup, parse
from app.db import models as m
from app.main import app
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import make_user, password_step, sent_mail
from app.tests.test_country_verify import SAMPLE
from app.tests.test_session_browser import _thief
from app.tests.test_session_networks import _from
from app.tests.test_sign_in_watch import CHROME, FIREFOX, _browser, _second_step, _sign_in

tid, clock = watch.tid, watch.clock      # an organisation with a portal token, a set clock (mfa, totp too)
K = m.SignInEventKind
A = "/api/v1/auth"
HOME, HOME_TOO, PARIS, BERLIN = "2.1.2.9", "2.1.2.77", "2.5.5.5", "5.1.1.9"
US, TOKYO = "3.200.1.7", "1.0.17.3"
US_NET, TOKYO_NET, HOME_NET = "3.200.1.0/24", "1.0.17.0/24", "2.1.2.0/24"
NOTICE, ALERT = "PhishAwareness security notice: ", "PhishAwareness security alert: "
REFUSED = ("This network is outside the countries your organisation trusts. An administrator must approve "
           "it. Your administrators have been told.")


@pytest.fixture(autouse=True)
def _country_data(monkeypatch):
    monkeypatch.setattr(countries, "_table", None)
    countries.install(parse(SAMPLE.read_text(encoding="ascii").splitlines()))
    lookup.clear()
    yield
    lookup.clear()


@pytest.fixture
def people(tid):
    return {"amy": make_user(tid, "operator", email="amy@northwind.test"),
            "boss": make_user(tid, "org_admin", email="boss@northwind.test")}


def _set(tid, mode, codes=("FR", "DE"), *, second_source=False):
    with base.SessionLocal() as s:
        s.merge(m.SignInCountries(tenant_id=tid, mode=m.CountryMode(mode), countries=list(codes),
                                  time_zone="Europe/Paris", second_source=second_source))
        s.commit()


def _allow(user, until, scope=m.AllowanceScope.any, codes=None):
    with base.SessionLocal() as s:
        s.add(m.SignInAllowance(user_id=user["id"], scope=scope, countries=codes, until=until,
                                granted_by="boss@northwind.test", created_at=until - timedelta(days=1)))
        s.commit()


def _signed_in(user, clock, ip=HOME):
    browser = _browser(ip=ip)
    _sign_in(user, clock, browser)
    return browser


def _session(user):
    with base.SessionLocal() as s:
        return s.query(m.AuthSession).filter_by(user_id=user["id"], stage=m.SessionStage.active) \
            .order_by(m.AuthSession.created_at.desc()).first()


def _events(user):
    with base.SessionLocal() as s:
        return [(r.kind, r.ip_prefix, r.detail, r.notified_at is not None)
                for r in s.query(m.SignInEvent).filter_by(user_id=user["id"])
                .order_by(m.SignInEvent.created_at)
                if r.kind in (K.outside_country, K.blocked_country)]


def _noted(user):
    with base.SessionLocal() as s:
        return [n.ip_prefix for n in s.query(m.SessionNetwork).filter_by(session_id=_session(user).id)]


def _subjects(to):
    from app.mail import mailer
    assert mailer.wait_until_sent()
    return [x["subject"] for x in sent_mail(to)]


def _bodies(to):
    from app.mail import mailer
    assert mailer.wait_until_sent()
    return [x["body"] for x in sent_mail(to)]


def _code(r):
    return r.status_code, r.json().get("code")


def _keepalive(client):
    return client.post(f"{A}/session/keepalive", headers={"X-CSRF-Token": client.cookies.get("pa_csrf")})


REFUSED_401 = (401, "outside_country")
PAUSED = (401, "confirm_again")
DETAIL = {"country": "US", "outside": ["US"], "running": True, "admins": True}


# --- Block ------------------------------------------------------------------------------------------
def test_block_refuses_a_request_from_outside_and_the_session_goes_on_from_home(people, tid, clock):
    amy = people["amy"]
    browser = _signed_in(amy, clock)
    _set(tid, "block")
    before = _session(amy).last_seen_at
    clock[0] += timedelta(minutes=2)
    r = _keepalive(_from(browser, US))
    assert _code(r) == REFUSED_401
    assert r.json()["detail"] == REFUSED == security.ENDED_SENTENCES[sessions.OUTSIDE_COUNTRY]
    row = _session(amy)
    assert row.revoked_at is None and row.last_seen_at == before         # not ended, and no activity
    assert _noted(amy) == []                                             # nothing else: not even N19's note
    assert _events(amy) == [(K.blocked_country, US_NET, DETAIL, True)]
    assert _subjects("amy@northwind.test") == [NOTICE + sign_in_watch.RUNNING_BLOCKED]
    assert _subjects("boss@northwind.test") == [ALERT + sign_in_watch.RUNNING_BLOCKED_ADMIN]
    body = _bodies("amy@northwind.test")[0]
    assert "Signed in to: the console\n" in body and "From: United States (US)\n" in body
    assert sign_in_watch.RUNNING_BLOCKED_IF_YOU in body
    assert _keepalive(browser).status_code == 200                       # the same session, from home


def test_a_known_network_outside_is_still_refused(people, tid, clock):
    amy = people["amy"]
    _signed_in(amy, clock, ip=US)                     # a trip last month: the US network is known
    clock[0] += timedelta(minutes=5)
    browser = _signed_in(amy, clock)
    assert _from(browser, US).get(f"{A}/session").status_code == 200    # 7a: known
    _set(tid, "block")
    assert _code(_from(browser, US).get(f"{A}/session")) == REFUSED_401


def test_the_record_is_once_per_session_network_and_kind_and_later_requests_take_no_write_lock(
        people, tid, clock, monkeypatch):
    amy = people["amy"]
    browser = _signed_in(amy, clock)
    _set(tid, "block")
    writes, real = [], base.side_write
    monkeypatch.setattr(base, "side_write", lambda db, write, ms: (writes.append(ms), real(db, write, ms))[1])
    away = _from(browser, US)
    for _ in range(4):
        clock[0] += timedelta(seconds=30)
        assert _code(away.get(f"{A}/session")) == REFUSED_401
    assert writes == [sessions.TOUCH_WAIT_MS]          # one side write, the first request's; then a read
    assert len(_events(amy)) == 1
    assert _subjects("amy@northwind.test") == [NOTICE + sign_in_watch.RUNNING_BLOCKED]
    assert _code(_from(browser, TOKYO).get(f"{A}/session")) == REFUSED_401      # another network: its own
    assert [(k, n) for k, n, *_ in _events(amy)] == [(K.blocked_country, US_NET),
                                                     (K.blocked_country, TOKYO_NET)]


def test_the_sign_out_is_never_refused(people, tid, clock):
    amy = people["amy"]
    browser = _signed_in(amy, clock)
    _set(tid, "block")
    away = _from(browser, US)
    r = away.post(f"{A}/logout", headers={"X-CSRF-Token": away.cookies.get("pa_csrf")})
    assert r.status_code == 200
    assert _session(amy).revoked_reason == sessions.SIGNED_OUT


def test_the_lookups_remembered_answer_puts_the_sessions_own_network_outside(people, tid, clock):
    amy = people["amy"]
    browser = _signed_in(amy, clock)
    _set(tid, "block", second_source=True)
    with base.SessionLocal() as s:
        s.add(m.NetworkCountry(network=HOME_NET, country="US", answered_at=lookup._now()))
        s.commit()
    assert _code(browser.get(f"{A}/session")) == REFUSED_401
    assert _events(amy) == [(K.blocked_country, HOME_NET,
                             {"country": "FR", "second": "US", "outside": ["US"], "running": True,
                              "admins": True}, True)]


def test_without_the_tick_the_remembered_answer_is_not_used(people, tid, clock):
    amy = people["amy"]
    browser = _signed_in(amy, clock)
    _set(tid, "block")
    with base.SessionLocal() as s:
        s.add(m.NetworkCountry(network=HOME_NET, country="US", answered_at=lookup._now()))
        s.commit()
    assert browser.get(f"{A}/session").status_code == 200
    assert _events(amy) == []


def test_a_busy_database_skips_the_record_and_the_next_request_writes_it(people, tid, clock, monkeypatch,
                                                                         caplog):
    amy = people["amy"]
    browser = _signed_in(amy, clock)
    _set(tid, "block")
    real, calls = base.side_write, []

    def busy_once(db, write, ms):
        calls.append(ms)
        if len(calls) == 1:
            db.rollback()
            raise OperationalError("UPDATE users", {}, Exception("database is locked"))
        return real(db, write, ms)
    monkeypatch.setattr(base, "side_write", busy_once)
    away = _from(browser, US)
    assert _code(away.get(f"{A}/session")) == REFUSED_401              # refused all the same
    assert _events(amy) == []
    assert any("not put on record" in rec.getMessage() for rec in caplog.records)
    assert _code(away.get(f"{A}/session")) == REFUSED_401
    assert [k for k, *_ in _events(amy)] == [K.blocked_country]


# --- what comes before the check (N307's order), and what is no running session -----------------------
@pytest.mark.parametrize("bearer", [False, True], ids=["cookie", "bearer"])
def test_the_pending_token_of_a_sign_in_block_stopped_is_signed_out(people, tid, clock, bearer):
    """Block ends an UNFINISHED sign-in with the reason `outside_country` (routes_auth._countries).
    Its token presented as a session's is plainly `signed_out` - never `outside_country`, which on a
    session's request means "not an end": sessions.find asks for the stage before the end reason."""
    amy = people["amy"]
    _set(tid, "block")
    browser = _browser(ip=US)
    first = password_step(browser, amy["email"], amy["password"])
    r = browser.post(f"{A}/login/code", headers=_second_step(browser, first),
                     json={"code": watch._code(amy["totp_secret"], clock)})
    assert _code(r) == (403, "needs_approval")
    with base.SessionLocal() as s:
        row = s.query(m.AuthSession).filter_by(user_id=amy["id"]).one()
        assert (row.stage, row.revoked_reason) == (m.SessionStage.pending, sessions.OUTSIDE_COUNTRY)
    pending = first.cookies.get(security.cookie_name(security.PENDING_COOKIE))
    r = _thief(pending, ua=FIREFOX, ip=US, bearer=bearer).get(f"{A}/session")
    assert _code(r) == (401, sessions.SIGNED_OUT)
    assert r.json()["detail"] == security.ENDED_SENTENCES[sessions.SIGNED_OUT]


def test_another_browser_from_outside_under_block_ends_the_session_as_anywhere(people, tid, clock):
    """N307: the same-browser check comes first - a copied cookie used from outside under Block ends the
    session (`different_browser`); the country check never runs (no `blocked_country` event)."""
    amy = people["amy"]
    browser = _signed_in(amy, clock)
    _set(tid, "block")
    r = _thief(browser.cookies.get("pa_session"), ua=CHROME, ip=US).get(f"{A}/session")
    assert _code(r) == (401, sessions.DIFFERENT_BROWSER)
    assert _session(amy).revoked_reason == sessions.DIFFERENT_BROWSER
    assert _events(amy) == []
    assert _subjects("amy@northwind.test") == [NOTICE + sign_in_watch.DIFFERENT_BROWSER]


def test_a_cookie_request_without_the_csrf_value_is_refused_before_the_country_check(people, tid, clock):
    """N307: by cookie, a state change without the session's CSRF value is refused by the CSRF check
    before anything is written - no event, no email. With the value, Block refuses it."""
    amy = people["amy"]
    browser = _signed_in(amy, clock)
    _set(tid, "block")
    away = _from(browser, US)
    r = away.post(f"{A}/session/keepalive")
    assert r.status_code == 403 and "CSRF" in r.json()["detail"]
    assert _events(amy) == []
    assert _subjects("amy@northwind.test") == [] and _subjects("boss@northwind.test") == []
    assert _code(_keepalive(away)) == REFUSED_401


# --- what lets it on to N19's check ----------------------------------------------------------------
def test_alert_puts_it_on_record_and_goes_on_to_the_network_check(people, tid, clock):
    amy = people["amy"]
    browser = _signed_in(amy, clock)
    _set(tid, "alert")
    away = _from(browser, US)
    assert _code(away.get(f"{A}/session")) == PAUSED                   # unknown: 7a's code
    assert _code(away.get(f"{A}/session")) == PAUSED
    assert _events(amy) == [(K.outside_country, US_NET, DETAIL, True)]
    assert _subjects("amy@northwind.test") == [NOTICE + sign_in_watch.RUNNING_OUTSIDE]
    assert _subjects("boss@northwind.test") == [ALERT + sign_in_watch.RUNNING_OUTSIDE_ADMIN]
    assert "If this was you, there is nothing to do." in _bodies("amy@northwind.test")[0]


def test_alert_on_a_known_network_lets_it_through_on_record(people, tid, clock):
    amy = people["amy"]
    _signed_in(amy, clock, ip=US)
    clock[0] += timedelta(minutes=5)
    browser = _signed_in(amy, clock)
    _set(tid, "alert")
    assert _from(browser, US).get(f"{A}/session").status_code == 200
    assert [k for k, *_ in _events(amy)] == [K.outside_country]


def test_an_allowance_lifts_only_block_quietly(people, tid, clock):
    amy = people["amy"]
    browser = _signed_in(amy, clock)
    _set(tid, "block")
    _allow(amy, clock[0] + timedelta(days=7))
    assert _code(_from(browser, US).get(f"{A}/session")) == PAUSED      # on to N19
    assert _events(amy) == [(K.outside_country, US_NET,
                             {"country": "US", "outside": ["US"], "running": True, "allowed": True}, False)]
    assert _subjects("amy@northwind.test") == []


@pytest.mark.parametrize("codes", [["US"], ["JP", "US", "IT"]], ids=["these_countries_only", "chosen"])
def test_a_listed_allowance_with_the_country_lifts_block_quietly(people, tid, clock, codes):
    """m.AllowanceScope has two names, `listed` and `any`: "these countries only" (here one country)
    and "chosen countries" are one stored shape - `listed` (N212). Each lets a running session from
    there on to N19, quietly, as `any` does."""
    amy = people["amy"]
    browser = _signed_in(amy, clock)
    _set(tid, "block")
    _allow(amy, clock[0] + timedelta(days=7), m.AllowanceScope.listed, codes)
    assert _code(_from(browser, US).get(f"{A}/session")) == PAUSED      # on to N19
    assert _events(amy) == [(K.outside_country, US_NET,
                             {"country": "US", "outside": ["US"], "running": True, "allowed": True}, False)]
    assert _subjects("amy@northwind.test") == [] and _subjects("boss@northwind.test") == []


def test_an_allowance_of_other_countries_does_not_cover_it(people, tid, clock):
    amy = people["amy"]
    browser = _signed_in(amy, clock)
    _set(tid, "block")
    _allow(amy, clock[0] + timedelta(days=7), m.AllowanceScope.listed, ["JP"])
    assert _code(_from(browser, US).get(f"{A}/session")) == REFUSED_401


def test_a_session_let_in_under_alert_is_refused_once_it_turns_to_block_and_told(people, tid, clock):
    amy = people["amy"]
    _signed_in(amy, clock, ip=US)
    clock[0] += timedelta(minutes=5)
    browser = _signed_in(amy, clock)
    _set(tid, "alert")
    away = _from(browser, US)
    assert away.get(f"{A}/session").status_code == 200
    clock[0] += timedelta(minutes=5)
    _set(tid, "block")
    assert _code(away.get(f"{A}/session")) == REFUSED_401
    assert [k for k, *_ in _events(amy)] == [K.outside_country, K.blocked_country]
    assert _subjects("amy@northwind.test")[0] == NOTICE + sign_in_watch.RUNNING_BLOCKED     # newest first


def test_an_ended_allowance_refuses_again(people, tid, clock):
    amy = people["amy"]
    _signed_in(amy, clock, ip=US)
    clock[0] += timedelta(minutes=5)
    browser = _signed_in(amy, clock)
    _set(tid, "block")
    _allow(amy, clock[0] + timedelta(minutes=20))
    away = _from(browser, US)
    assert away.get(f"{A}/session").status_code == 200
    clock[0] += timedelta(minutes=21)        # its end has come (the session is not idle yet)
    assert _code(away.get(f"{A}/session")) == REFUSED_401
    assert [k for k, *_ in _events(amy)] == [K.outside_country, K.blocked_country]


# --- as today -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("how", ["off", "no_setting", "no_data", "install_off"])
def test_without_the_check_it_is_as_today(people, tid, clock, monkeypatch, how):
    amy = people["amy"]
    browser = _signed_in(amy, clock)
    if how == "off":
        _set(tid, "off")
    elif how != "no_setting":
        _set(tid, "block")
    if how == "no_data":
        monkeypatch.setattr(countries, "_table", None)
    if how == "install_off":
        monkeypatch.setattr(settings, "SIGN_IN_COUNTRIES", "off")
    assert _code(_from(browser, US).get(f"{A}/session")) == PAUSED      # 7a's rule, nothing more
    assert _events(amy) == []


def test_the_super_administrator_is_never_checked(tid, clock):
    _set(tid, "block")
    root = make_user(None, "super_admin", email="root@example.test")
    browser = _signed_in(root, clock)
    assert _code(_from(browser, US).get(f"{A}/session")) == PAUSED
    assert _events(root) == []


def test_inside_it_is_as_today(people, tid, clock):
    amy = people["amy"]
    browser = _signed_in(amy, clock)
    _set(tid, "block")
    assert _from(browser, HOME_TOO).get(f"{A}/session").status_code == 200      # the session's own /24
    assert _code(_from(browser, PARIS).get(f"{A}/session")) == PAUSED           # inside, new: N19
    assert _code(_from(browser, BERLIN).get(f"{A}/session")) == PAUSED
    assert _events(amy) == []


# --- the API's description ----------------------------------------------------------------------------
def test_the_401_says_what_outside_country_means():
    spec = app.openapi()
    said = spec["paths"]["/api/v1/auth/session"]["get"]["responses"]["401"]["description"]
    assert "`outside_country`" in said and "`confirm_again`" in said


# --- the early review's S4 (a): many networks outside, one session (N326, N327) -----------------------------
def _hourly_networks(browser, clock, first, count, answer=REFUSED_401):
    """`count` requests of the session, each from another US network, ten seconds apart."""
    for i in range(first, first + count):
        clock[0] += timedelta(seconds=10)
        assert _code(_from(browser, f"3.200.{i}.7").get(f"{A}/session")) == answer   # the setting applies


@pytest.mark.parametrize("mode, answer", [("block", REFUSED_401), ("alert", PAUSED)])
def test_a_session_on_many_networks_outside_is_put_on_record_at_most_so_often_an_hour(
        people, tid, clock, monkeypatch, mode, answer):
    amy = people["amy"]
    browser = _signed_in(amy, clock)
    _set(tid, mode)
    said = []
    monkeypatch.setattr(sign_in_watch.log, "warning", lambda msg, *a, **kw: said.append(msg % a))
    monkeypatch.setattr(sign_in_watch, "_over_said", [None, 0])
    cap = sign_in_watch.OUTSIDE_PER_SESSION_HOUR
    assert cap == 20
    _hourly_networks(browser, clock, 1, cap + 5, answer)
    assert len(_events(amy)) == cap                                    # past it: no row ...
    words = sign_in_watch.RUNNING_BLOCKED if mode == "block" else sign_in_watch.RUNNING_OUTSIDE
    assert _subjects("amy@northwind.test") == [NOTICE + words]         # ... and no email
    [line] = [x for x in said if "networks outside" in x]
    assert f"more than {cap} networks outside" in line and _session(amy).id not in line
    for _ in range(3):                                                 # an hour on, kept alive from home
        clock[0] += timedelta(minutes=20)
        assert _keepalive(browser).status_code == 200
    _hourly_networks(browser, clock, 100, 1, answer)
    assert len(_events(amy)) == cap + 1                                # on record again
    assert len([x for x in said if "networks outside" in x]) == 1     # said once, not at each


def test_each_session_has_its_own_cap(people, tid, clock, monkeypatch):
    amy = people["amy"]
    monkeypatch.setattr(sign_in_watch, "OUTSIDE_PER_SESSION_HOUR", 2)
    first = _signed_in(amy, clock)
    _set(tid, "block")
    _hourly_networks(first, clock, 1, 3)
    assert len(_events(amy)) == 2
    clock[0] += timedelta(minutes=1)
    second = _signed_in(amy, clock)                                    # another session of the person
    _hourly_networks(second, clock, 10, 1)
    assert len(_events(amy)) == 3


@pytest.mark.parametrize("mode, answer", [("block", REFUSED_401), ("alert", PAUSED)])
def test_past_the_cap_a_request_takes_no_write_lock(people, tid, clock, monkeypatch, mode, answer):
    """FX6 (the late python review's P3, N427): a network the cap left off the
    record finds no row in the plain read, so the request reads the session's
    count as well (sign_in_watch.past_the_cap) and takes no write lock: the
    writer and the person's lock are not reached. The setting applies all the
    same, and the cap's line is said once."""
    amy = people["amy"]
    browser = _signed_in(amy, clock)
    _set(tid, mode)
    said = []
    monkeypatch.setattr(sign_in_watch.log, "warning", lambda msg, *a, **kw: said.append(msg % a))
    monkeypatch.setattr(sign_in_watch, "_over_said", [None, 0])
    cap = sign_in_watch.OUTSIDE_PER_SESSION_HOUR
    _hourly_networks(browser, clock, 1, cap, answer)                    # the hour's cap, used up
    assert len(_events(amy)) == cap and not [x for x in said if "networks outside" in x]
    writers, locks = [], []
    writer, lock = sign_in_watch.outside_country, sessions.lock_person
    monkeypatch.setattr(sign_in_watch, "outside_country",
                        lambda *a, **kw: (writers.append(kw["network"]), writer(*a, **kw))[1])
    monkeypatch.setattr(sessions, "lock_person",
                        lambda db, user_id: (locks.append(user_id), lock(db, user_id))[1])
    away = _from(browser, "3.209.0.7")                                  # ONE more network, again and again
    for _ in range(5):
        clock[0] += timedelta(seconds=5)
        assert _code(away.get(f"{A}/session")) == answer               # the setting applies all the same
    assert writers == [] and locks == []                                # no side write, no write lock
    assert len(_events(amy)) == cap
    assert len([x for x in said if "networks outside" in x]) == 1       # the cap's line, once


def test_the_writers_reads_are_bounded_index_searches(people, tid, clock):
    """No read of the writer scans a person's events beyond its window: each
    is an index search with a lower bound on the time (SQLite's plan)."""
    from sqlalchemy import event
    amy = people["amy"]
    browser = _signed_in(amy, clock)
    _set(tid, "block")
    seen = []

    def spy(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT") and "sign_in_events.user_id = " in statement:
            seen.append((statement, parameters))
    event.listen(base.engine, "before_cursor_execute", spy)
    try:
        assert _code(_from(browser, US).get(f"{A}/session")) == REFUSED_401
    finally:
        event.remove(base.engine, "before_cursor_execute", spy)
    assert seen
    with base.engine.connect() as c:
        for statement, parameters in seen:
            plan = " | ".join(row[-1] for row in c.exec_driver_sql("EXPLAIN QUERY PLAN " + statement,
                                                                   parameters))
            wanted = "USING INDEX ix_sign_in_events_user_kind (user_id=? AND kind=? AND created_at>"
            assert wanted in plan, plan
