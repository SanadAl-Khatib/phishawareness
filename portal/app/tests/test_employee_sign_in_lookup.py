"""The lookup service at an employee's sign-in (Phase 7b, step 7 item 3, its
second part; design calls N201, N205, N207, N292-N298, N325, N328 - the
backend's test_country_lookup_sign_in.py, for the portal).

* The question goes out once the password is right and the unfinished
  sign-in is committed - for Alert and for Block - when N201 holds (a
  service on this portal, the organisation's tick, the files put the
  network inside by a country's code); under Block with the tick a network
  the files put outside is asked about too (S5). It counts on the employee
  (S4).
* Block waits for a missing answer at most LOOKUP_WAIT_S, BEFORE the
  person's lock and whatever the code is; Alert never waits. An answer in
  time decides with the files (N205); none: the files decide and the
  question goes on - its late answer (security.late_answer) puts the
  sign-in on record when it says outside, and clears the day trust it gave.
The provider is faked at the lookup's opener (the outermost I/O); the
database is a file (the worker threads write).
"""
from __future__ import annotations

import io
import json
import logging
import threading
import time
from datetime import timedelta

import pytest

import app.db as dbm
from app import models as m
from app import routes_employee, security
from app.config import settings
from app.countries import lookup
from app.mail import mailer
from app.tests import test_employee_sign_in_countries as c
from app.tests.accounts import make_employee, password_step

mail_env, table, clock = c.mail_env, c.table, c.clock          # that module's fixtures
ANN, NOW, PARIS_MIDNIGHT = c.ANN, c.NOW, c.PARIS_MIDNIGHT
FR_IP, US_IP, OFFICE_IP = c.FR_IP, c.US_IP, c.OFFICE_IP


class _Response:
    def __init__(self, body: bytes):
        self.stream, self.status = io.BytesIO(body), 200

    def read(self, n=-1):
        return self.stream.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _Provider:
    """The lookup service: `country` for every address asked (None: its own "no
    country"); each request recorded; `gate`, when set, holds a request until opened - `closed()` is
    told."""

    def __init__(self, closed=lambda: None):
        self.country, self.requests, self._gate, self._closed = "FR", [], None, closed

    @property
    def gate(self):
        return self._gate

    @gate.setter
    def gate(self, gate):
        self._gate = gate
        self._closed()

    def open(self, req, timeout=None):
        first = req.full_url.rsplit("/", 1)[1]
        self.requests.append(first)
        if self.gate is not None:
            self.gate.wait(10)
        fields = {"ip": first, "country": "x"}
        if self.country is not None:
            fields["country_code"] = self.country
        else:
            fields["anycast"] = True
        return _Response(json.dumps(fields).encode())


def _settle(seconds=10):
    """Every question in flight has been answered and its callbacks run."""
    deadline = time.monotonic() + seconds
    while lookup._in_flight and time.monotonic() < deadline:
        time.sleep(0.01)
    for _ in range(lookup.WORKERS):                     # the callbacks run after the question leaves
        lookup._POOL.submit(time.sleep, 0).result(seconds)
    assert mailer.wait_until_sent(10)


@pytest.fixture
def provider(monkeypatch):
    """The fake service. Block waits for its answer as long as it takes - 30 s at most, far past any answer of
    the fake's: the wait ends on the answer, so a loaded PC's slow worker changes nothing (Phase 9c, F-d; with
    the 0.5 s it was, a test that needs the answer in time failed there - FX61's flake). Once the gate is
    closed no answer comes in time: it is waited for half a second."""
    fake = _Provider(closed=lambda: monkeypatch.setattr(routes_employee, "LOOKUP_WAIT_S", 0.5))
    monkeypatch.setattr(lookup, "_OPENER", fake)
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP", "ipinfo")
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_KEY", "test-lookup-token")
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_DAILY_MAX", 10000)
    monkeypatch.setattr(routes_employee, "LOOKUP_WAIT_S", 30)
    lookup.clear()
    yield fake
    if fake.gate is not None:
        fake.gate.set()
    _settle()
    lookup.clear()


@pytest.fixture
def people(file_db, fake_pa, table, clock, provider):
    return {"ann": make_employee(fake_pa, ANN)}


@pytest.fixture
def late(monkeypatch):
    """Each late answer, once security.late_answer has dealt with it."""
    done, real = [], getattr(security, "late_answer", None)

    def spy(answer, **kw):
        try:
            real(answer, **kw)
        finally:
            done.append(answer)
    monkeypatch.setattr(security, "late_answer", spy, raising=False)
    return done


def _set(mode, second=True):
    c._set(mode, second=second)


def _waits(monkeypatch):
    calls, real = [], lookup.wait

    def spy(network, seconds, **kw):
        calls.append((network, seconds, kw.get("account")))
        return real(network, seconds, **kw)
    monkeypatch.setattr(lookup, "wait", spy)
    return calls


def _until(test, seconds=10):
    deadline = time.monotonic() + seconds
    while not test():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.01)


# --- the question at the password step ----------------------------------------------------------------
@pytest.mark.parametrize("mode", ["alert", "block"])
def test_the_question_goes_out_once_the_password_is_right(people, provider, mode):
    _set(mode)
    assert password_step(c._browser(FR_IP), ANN).status_code == 200
    _settle()
    assert provider.requests == ["2.1.2.0"]


def test_a_wrong_password_sends_nothing(people, provider):
    _set("block")
    assert password_step(c._browser(FR_IP), ANN, "Wrong-Password-Here-12").status_code == 401
    _settle()
    assert provider.requests == []


@pytest.mark.parametrize("ip, mode, second", [(FR_IP, "alert", False), (OFFICE_IP, "block", True),
                                              (US_IP, "alert", True), (FR_IP, "off", True),
                                              (US_IP, "block", False)])
def test_nothing_is_sent_unless_it_is_to_be_asked(people, provider, ip, mode, second):
    _set(mode, second)
    password_step(c._browser(ip), ANN)
    _settle()
    assert provider.requests == []


@pytest.mark.parametrize("ip", [FR_IP, US_IP])
def test_nothing_is_sent_or_waited_for_without_a_service_on_this_portal(people, provider, monkeypatch, ip):
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP", "")
    _set("block")
    waits = _waits(monkeypatch)
    c._code_step(ip)
    _settle()
    assert provider.requests == [] and waits == []


# --- Block: the answer in time decides with the files -------------------------------------------------
def test_block_with_the_services_outside_answer_in_time_refuses(people, provider):
    _set("block")
    provider.country = "US"
    r = c._code_step(FR_IP)[2]
    assert (r.status_code, r.json()["code"]) == (403, "needs_approval")
    [(kind, detail, _, _)] = c._events()
    assert (kind, detail["country"], detail["second"], detail["outside"]) == ("blocked_country", "FR", "US",
                                                                              ["US"])
    words = "registered in France (FR); the lookup service places it in United States (US)"
    assert words in c._body(c.BLOCKED)


def test_block_with_the_services_answer_inside_lets_it_in_and_trusts_the_day(people, provider, late):
    _set("block")
    provider.country = "DE"
    assert c._code_step(FR_IP)[2].status_code == 200
    _settle()
    assert c._events() == [] and c._trusted() == [PARIS_MIDNIGHT] and late == []


def test_the_services_no_country_leaves_it_to_the_files(people, provider):
    _set("block")
    provider.country = None
    assert c._code_step(FR_IP)[2].status_code == 200
    assert c._trusted() == [PARIS_MIDNIGHT]


def test_a_remembered_answer_is_used_without_a_new_question_or_a_wait(people, provider, monkeypatch):
    _set("block")
    provider.country = "US"
    assert lookup.wait("2.1.2.0/24", 5) == "US"
    waits = _waits(monkeypatch)
    assert c._code_step(FR_IP)[2].status_code == 403
    _settle()
    assert provider.requests == ["2.1.2.0"] and waits == []


def test_block_waits_before_the_lock_whatever_the_code_and_counts_on_the_employee(people, provider,
                                                                                    monkeypatch):
    _set("block")
    provider.gate = threading.Event()
    waits = _waits(monkeypatch)
    r = c._code_step(FR_IP, code="000000")[2]
    assert r.status_code == 401 and waits == [("2.1.2.0/24", 0.5, people["ann"])]


def test_block_with_the_tick_waits_the_same_for_a_network_outside(people, provider, monkeypatch):
    _set("block")
    provider.gate = threading.Event()                   # no answer yet: the code step waits
    waits = _waits(monkeypatch)
    assert c._code_step(US_IP, code="000000")[2].status_code == 401
    assert waits == [("3.200.1.0/24", 0.5, people["ann"])]


def test_alert_never_waits(people, provider, monkeypatch):
    _set("alert")
    provider.gate = threading.Event()
    waits = _waits(monkeypatch)
    started = time.monotonic()
    assert c._code_step(FR_IP)[2].status_code == 200
    assert waits == [] and time.monotonic() - started < 2


# --- no answer in time: the files decide, the late answer follows ----------------------------------------
def test_without_an_answer_in_time_block_goes_on_and_the_late_answer_puts_it_on_record(people, provider,
                                                                                         late):
    _set("block")
    provider.gate, provider.country = threading.Event(), "US"
    assert c._code_step(FR_IP)[2].status_code == 200                # by the files, after the wait
    assert c._trusted() == [PARIS_MIDNIGHT]
    provider.gate.set()
    _until(lambda: late)
    _settle()
    [(kind, detail, listed, queued)] = c._events()
    assert (kind, detail["second"], detail["running"], listed, queued) == ("blocked_country", "US", True,
                                                                          True, True)
    assert c._trusted() == [None]                                    # the day trust it gave is cleared
    assert c._headlines() == ["Your signed-in account was refused on a network outside the countries your "
                              "organisation trusts"]
    assert "You can go on from there once they have allowed it." in c._mails()[0][1]


def test_under_alert_a_late_outside_answer_uses_the_sign_ins_words(people, provider, late):
    _set("alert")
    provider.gate, provider.country = threading.Event(), "US"
    assert c._code_step(FR_IP)[2].status_code == 200
    provider.gate.set()
    _until(lambda: late)
    _settle()
    [(kind, detail, _, _)] = c._events()
    assert kind == "outside_country" and "running" not in detail
    assert c._headlines() == [c.OUTSIDE]


def test_a_late_answer_after_the_setting_went_off_does_nothing(people, provider, late):
    _set("block")
    provider.gate, provider.country = threading.Event(), "US"
    assert c._code_step(FR_IP)[2].status_code == 200
    _set("off")
    provider.gate.set()
    _until(lambda: late)
    assert c._events() == [] and c._trusted() == [PARIS_MIDNIGHT]


def test_a_late_answer_clears_only_the_trust_it_gave(people, provider, late):
    _set("block")
    provider.gate, provider.country = threading.Event(), "US"
    assert c._code_step(FR_IP)[2].status_code == 200
    with dbm.SessionLocal() as db:                                  # trusted again since (another time)
        db.query(m.PortalDevice).update({"trusted_until": PARIS_MIDNIGHT + timedelta(days=1)})
        db.commit()
    provider.gate.set()
    _until(lambda: late)
    assert c._trusted() == [PARIS_MIDNIGHT + timedelta(days=1)]


def test_block_waits_at_the_set_up_too(people, provider, monkeypatch, fake_pa):
    make_employee(fake_pa, c.NEW, two_step=False)
    _set("block")
    provider.gate = threading.Event()
    waits = _waits(monkeypatch)
    assert c._set_up_step(FR_IP)[2].status_code == 200
    assert [w[:2] for w in waits] == [("2.1.2.0/24", 0.5)]


def test_an_employees_questions_count_on_their_account(people, provider, monkeypatch):
    monkeypatch.setattr(lookup, "ACCOUNT_DAILY_MAX", 0)              # none left for anyone today
    _set("alert")
    assert c._code_step(FR_IP)[2].status_code == 200                # the early and the late question
    _settle()
    assert provider.requests == []


def test_a_late_outside_answer_an_allowance_covers_is_quiet(people, provider, late):
    _set("block")
    c._allow(people["ann"])
    provider.gate, provider.country = threading.Event(), "US"
    assert c._code_step(FR_IP)[2].status_code == 200
    provider.gate.set()
    _until(lambda: late)
    _settle()
    [(kind, detail, listed, queued)] = c._events()
    assert (kind, detail.get("allowed"), listed, queued) == ("outside_country", True, False, False)
    assert c._headlines() == []


def test_a_late_answer_for_an_account_that_left_does_nothing(people, provider, late):
    _set("alert")
    provider.gate, provider.country = threading.Event(), "US"
    assert c._code_step(FR_IP)[2].status_code == 200
    with dbm.SessionLocal() as db:
        db.query(m.PortalUser).filter_by(id=people["ann"]).update({"status": m.STATUS_DEPARTED})
        db.commit()
    provider.gate.set()
    _until(lambda: late)
    assert c._events() == []


# --- FX26 (the database review's D3, N444): the wait holds no database connection ------------------------
@pytest.fixture
def one_connection(file_db, monkeypatch):
    """file_db's database behind a pool of ONE connection that gives up after 2 s (the backend's
    one_connection_pool)."""
    from sqlalchemy import create_engine
    from sqlalchemy.pool import QueuePool
    tight = create_engine(file_db.url, poolclass=QueuePool, pool_size=1, max_overflow=0, pool_timeout=2,
                          connect_args={"check_same_thread": False, "timeout": 30})
    monkeypatch.setattr(dbm, "engine", tight)
    dbm.SessionLocal.configure(bind=tight)
    try:
        yield tight
    finally:
        dbm.SessionLocal.configure(bind=file_db)
        tight.dispose()


def _a_connection() -> bool:
    """Another user of the database - the lookup's own worker, another request - gets one of the pool's
    connections now."""
    from sqlalchemy import text
    from sqlalchemy.exc import TimeoutError as NoConnection
    try:
        with dbm.SessionLocal() as other:
            other.execute(text("SELECT 1"))
    except NoConnection:
        return False
    return True


@pytest.mark.parametrize("step", ["code", "set_up"])
def test_while_block_waits_its_connection_is_free_for_others(people, provider, monkeypatch, fake_pa,
                                                            one_connection, step):
    """FX26 (the database review's D3, N444): Block's wait for the lookup holds
    no database connection - a pool of ONE: while the sign-in waits, another
    user of the database gets it; the sign-in goes on by the files after."""
    if step == "set_up":
        make_employee(fake_pa, c.NEW, two_step=False)
    _set("block")
    had = []
    monkeypatch.setattr(lookup, "wait", lambda network, seconds, **kw: had.append(_a_connection()))
    monkeypatch.setattr(lookup, "ask", lambda network, then=None, *, account=None, counted=False: True)
    run = c._code_step if step == "code" else c._set_up_step
    assert run(FR_IP)[2].status_code == 200
    assert had == [True]


def test_a_request_with_changes_pending_cannot_give_its_connection_back(people):
    with dbm.SessionLocal() as db:
        db.add(m.PortalNetworkCountry(network="9.9.9.0/24", country="US", answered_at=lookup._now()))
        with pytest.raises(RuntimeError, match="changes pending"):
            dbm.give_back(db)



# --- FX23 (the late reviews' Q2, N441): the late answer on a busy database --------------------------------
def _busy(monkeypatch, tries):
    """From now the database is busy for the first `tries` takes of an employee's lock - the late answer's
    first write, nothing else takes it here: refused as SQLite refuses a write lock it waited for in vain.
    Returns (the takes, the lock waits each try set, the pauses between tries - recorded, not slept)."""
    from sqlalchemy.exc import OperationalError

    from app import sessions
    taken, waits, pauses = [], [], []
    real_lock, real_wait = sessions.lock_subject, security.short_lock_wait

    def lock(db, kind, subject):
        taken.append(subject)
        if len(taken) <= tries:
            raise OperationalError("UPDATE portal_users", {}, Exception("database is locked"))
        return real_lock(db, kind, subject)

    def wait(conn, ms):
        waits.append(ms)
        return real_wait(conn, ms)
    monkeypatch.setattr(sessions, "lock_subject", lock)
    monkeypatch.setattr(security, "short_lock_wait", wait)
    monkeypatch.setattr(security, "sleep", pauses.append, raising=False)
    return taken, waits, pauses


@pytest.mark.parametrize("mode, kind", [("alert", "outside_country"), ("block", "blocked_country")])
def test_a_late_answer_that_meets_a_busy_database_is_tried_again(people, provider, late, monkeypatch, mode,
                                                                 kind):
    """FX23 (the late python review's Q2, the silent-failure review's Q2; N441):
    the late answer's transaction is tried again on a busy database - under
    Alert it is the only writer of the event and its emails when no request
    follows (N207); each try waits a short time for the write lock."""
    _set(mode)
    provider.gate, provider.country = threading.Event(), "US"
    assert c._code_step(FR_IP)[2].status_code == 200
    taken, waits, pauses = _busy(monkeypatch, 1)                      # its first try finds it busy
    provider.gate.set()
    _until(lambda: late)
    _settle()
    assert [k for k, *_ in c._events()] == [kind]                     # put on record by the second try
    assert len(c._headlines()) == 1 and c._trusted() == [None]
    assert len(taken) == 2 and pauses == [security.LATE_PAUSE_S]
    assert waits == [security.SIGN_IN_WAIT_MS] * 2


def test_a_late_answer_the_database_stays_busy_for_is_said_with_its_session(people, provider, late,
                                                                            monkeypatch, caplog):
    _set("alert")
    provider.gate, provider.country = threading.Event(), "US"
    assert c._code_step(FR_IP)[2].status_code == 200
    taken, _, pauses = _busy(monkeypatch, 100)                        # busy at every try
    with caplog.at_level(logging.ERROR, logger="app.security"):
        provider.gate.set()
        _until(lambda: late)
        _settle()
    with dbm.SessionLocal() as db:
        sid = db.query(m.PortalSession).filter_by(kind="employee", stage="active").one().id
    lines = [r.getMessage() for r in caplog.records if "late answer" in r.getMessage()]
    assert len(lines) == 1, lines
    assert lines[0] == (f"session {sid}: the lookup's late answer could not be put on record - the database "
                        "was still busy after 3 tries (OperationalError); nobody was told of it, and a day "
                        "trust given with the question stays")
    assert len(taken) == 3 and len(pauses) == 2
    assert c._events() == [] and c._headlines() == []
