"""The upkeep job (Phase 7a, design calls N15 and N46-N48): a background thread
that wakes every few minutes and runs run_once(now) - tests call that with their
own clock.

* The 90-day cleanup, once a day (the first a minute after the start): sign-in
  events and devices older than 90 days, sessions that ended more than 90 days
  ago (with their networks), account links used, revoked or expired more than 90
  days ago - nothing newer, and never the audit log or the two-step tables. In
  batches, each its own transaction; a busy database is logged and the next run
  tries again.
* The thread starts with the app (unless the UPKEEP setting is off, as in the
  tests) and stops with it.
"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, update
from sqlalchemy.exc import OperationalError

import app.db.base as base
from app.accounts import upkeep, wrong_passwords
from app.config import settings
from app.db import models as m
from app.tests.accounts import make_user

NOW = datetime(2026, 10, 27, 9, 0, tzinfo=timezone.utc)
OLD, RECENT = NOW - timedelta(days=91), NOW - timedelta(days=89)


@pytest.fixture
def user(fresh_db):
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Northwind")
        s.add(tenant)
        s.commit()
        tid = tenant.id
    return make_user(tid, "operator")


def _session(user_id, *, created, revoked=None, expires=None, stage=m.SessionStage.active, tag="x",
             app=m.SessionApp.console):
    with base.SessionLocal() as s:
        row = m.AuthSession(user_id=user_id, app=app, stage=stage,
                            token_hash=f"{tag:0>64}"[-64:], created_at=created, last_seen_at=created,
                            expires_at=expires or created + timedelta(hours=8), revoked_at=revoked,
                            revoked_reason="signed_out" if revoked else None)
        s.add(row)
        s.flush()
        s.add(m.SessionNetwork(session_id=row.id, ip_prefix="198.51.100.0/24", first_seen_at=created))
        s.commit()
        return row.id


def _count(model, **where):
    with base.SessionLocal() as s:
        return s.query(model).filter_by(**where).count()


def _ids(model):
    with base.SessionLocal() as s:
        return {row.id for row in s.query(model)}


# --- the cleanup ---------------------------------------------------------------------------------
def test_events_and_devices_older_than_90_days_go(user):
    with base.SessionLocal() as s:
        for at, tag in ((OLD, "a"), (RECENT, "b")):
            s.add(m.SignInEvent(user_id=user["id"], app=m.SessionApp.console,
                                kind=m.SignInEventKind.new_device, created_at=at, ip_prefix=tag))
            s.add(m.Device(user_id=user["id"], app=m.SessionApp.console, cookie_hash=tag * 64,
                           first_seen_at=OLD, last_seen_at=at))
        s.commit()
    assert upkeep.cleanup(NOW) == {"events": 1, "devices": 1, "sessions": 0, "links": 0, "allowances": 0,
                                   "networks": 0, "lookup_days": 0, "ai_days": 0}
    with base.SessionLocal() as s:
        assert [e.ip_prefix for e in s.query(m.SignInEvent)] == ["b"]
        assert [d.cookie_hash[0] for d in s.query(m.Device)] == ["b"]     # seen recently: kept


def test_sessions_that_ended_more_than_90_days_ago_go_with_their_networks(user):
    gone = {_session(user["id"], created=OLD - timedelta(hours=1), revoked=OLD, tag="1"),
            _session(user["id"], created=OLD - timedelta(hours=9), tag="2",    # ran out, never revoked
                     app=m.SessionApp.portal_admin)}
    kept = {_session(user["id"], created=OLD - timedelta(hours=1), revoked=RECENT, tag="3"),   # ended lately
            _session(user["id"], created=NOW - timedelta(hours=1), tag="4"),           # running
            _session(user["id"], created=OLD, stage=m.SessionStage.pending,
                     expires=RECENT, tag="5")}
    assert upkeep.cleanup(NOW)["sessions"] == 2
    assert _ids(m.AuthSession) == kept
    with base.SessionLocal() as s:
        assert {n.session_id for n in s.query(m.SessionNetwork)} == kept
    assert not gone & _ids(m.AuthSession)


def test_links_used_revoked_or_expired_more_than_90_days_ago_go(user):
    with base.SessionLocal() as s:
        def link(tag, **at):
            s.add(m.AccountLink(user_id=user["id"], purpose=m.LinkPurpose.reset, token_hash=tag * 64,
                                created_by="self_service", created_at=at.pop("created", OLD),
                                expires_at=at.pop("expires", OLD + timedelta(hours=1)), **at))
        link("a")                                                    # expired long ago
        link("b", used_at=OLD, expires=RECENT)                       # used long ago (its end: later)
        link("c", revoked_at=OLD - timedelta(minutes=1), expires=RECENT)
        link("d", created=RECENT, expires=RECENT + timedelta(hours=1))           # expired lately
        link("e", created=NOW, expires=NOW + timedelta(hours=1))                 # still usable
        s.commit()
    assert upkeep.cleanup(NOW)["links"] == 3
    with base.SessionLocal() as s:
        assert sorted(link.token_hash[0] for link in s.query(m.AccountLink)) == ["d", "e"]


def test_the_record_and_two_step_sign_in_are_never_cleaned_up(user):
    with base.SessionLocal() as s:
        s.add(m.AuditLog(tenant_id=None, actor="someone", action="old", created_at=OLD))
        s.add(m.RecoveryCode(user_id=user["id"], code_hash="f" * 64, created_at=OLD, used_at=OLD))
        s.commit()
    before = (_count(m.AuditLog), _count(m.RecoveryCode), _count(m.UserTotp))
    upkeep.cleanup(NOW)
    assert (_count(m.AuditLog), _count(m.RecoveryCode), _count(m.UserTotp)) == before


def test_the_cleanup_works_in_batches(user, monkeypatch):
    monkeypatch.setattr(upkeep, "BATCH", 2)
    with base.SessionLocal() as s:
        for i in range(5):
            s.add(m.SignInEvent(user_id=user["id"], app=m.SessionApp.console,
                                kind=m.SignInEventKind.new_device, created_at=OLD - timedelta(minutes=i)))
        s.commit()
    commits = []
    real = upkeep._delete_batch
    monkeypatch.setattr(upkeep, "_delete_batch", lambda *a: commits.append(1) or real(*a))
    assert upkeep.cleanup(NOW)["events"] == 5
    assert len(commits) == 3                                         # 2 + 2 + 1, each on its own
    assert _count(m.SignInEvent) == 0


def test_a_busy_database_is_tried_again_at_the_next_run(user, monkeypatch, caplog):
    with base.SessionLocal() as s:
        s.add(m.SignInEvent(user_id=user["id"], app=m.SessionApp.console,
                            kind=m.SignInEventKind.new_device, created_at=OLD))
        s.commit()
    real, calls = upkeep._delete_batch, []

    def locked_once(*args):
        calls.append(1)
        if len(calls) == 1:
            raise OperationalError("DELETE", {}, Exception("database is locked"))
        return real(*args)
    monkeypatch.setattr(upkeep, "_delete_batch", locked_once)
    job = upkeep.Job(started=NOW - timedelta(minutes=2))
    job.run_once(NOW)
    assert _count(m.SignInEvent) == 1 and "the database was busy (OperationalError)" in caplog.text
    job.run_once(NOW + timedelta(minutes=5))                         # not a day later: at once
    assert _count(m.SignInEvent) == 0


def test_a_device_seen_again_between_the_select_and_the_delete_is_kept(user):
    """Review DB3 (FX5): the cleanup picks the old rows' ids, then deletes them in a later
    transaction. A device idle for 90 days that signed in between (another connection renews
    it) was deleted all the same - its next sign-in a false "new device". The DELETE now
    repeats the age condition, and the count is what it deleted."""
    with base.SessionLocal() as s:
        for tag in ("a", "b"):                                       # both idle for 91 days
            s.add(m.Device(user_id=user["id"], app=m.SessionApp.console, cookie_hash=tag * 64,
                           first_seen_at=OLD, last_seen_at=OLD))
        s.commit()
    renewed = []

    def sign_in(conn, cursor, statement, parameters, context, executemany):
        if not renewed and statement.startswith("DELETE FROM devices"):
            renewed.append("a")                                      # "a" signs in just then
            with base.engine.begin() as other:
                other.execute(update(m.Device).where(m.Device.cookie_hash == "a" * 64)
                              .values(last_seen_at=NOW))
    event.listen(base.engine, "before_cursor_execute", sign_in)
    try:
        done = upkeep.cleanup(NOW)
    finally:
        event.remove(base.engine, "before_cursor_execute", sign_in)
    assert renewed == ["a"]
    with base.SessionLocal() as s:
        assert [d.cookie_hash[0] for d in s.query(m.Device)] == ["a"]       # seen again: kept
    assert done["devices"] == 1


# --- when it runs ---------------------------------------------------------------------------------
def test_the_first_cleanup_comes_a_minute_after_the_start_then_once_a_day(user, monkeypatch):
    runs = []
    monkeypatch.setattr(upkeep, "cleanup", lambda now: runs.append(now) or {})
    job = upkeep.Job(started=NOW)
    for minutes in (0, 0.5, 1, 6, 60 * 23, 60 * 24 + 1, 60 * 24 + 6):
        job.run_once(NOW + timedelta(minutes=minutes))
    assert runs == [NOW + timedelta(minutes=1), NOW + timedelta(minutes=60 * 24 + 1)]


def test_the_thread_starts_and_stops(fresh_db, monkeypatch):
    monkeypatch.setattr(settings, "UPKEEP", True)
    ran = []
    monkeypatch.setattr(upkeep.Job, "run_once", lambda self, now=None: ran.append(now))
    upkeep.start()
    thread = upkeep._thread
    try:
        assert upkeep.running() and thread.name == "upkeep" and thread.daemon
        upkeep.start()                                               # once
        assert upkeep._thread is thread
        assert upkeep.wait_for_a_run(5)                              # the first run comes at the start
        upkeep._ran.clear()
        upkeep.wake()
        assert upkeep.wait_for_a_run(5)                              # another at once when woken
    finally:
        upkeep.stop()
    assert not upkeep.running() and not thread.is_alive() and len(ran) >= 2


def test_it_does_not_start_when_the_setting_is_off(fresh_db, monkeypatch):
    monkeypatch.setattr(settings, "UPKEEP", False)
    upkeep.start()
    assert not upkeep.running()


def test_the_app_starts_it_and_stops_it(fresh_db, monkeypatch):
    from app.main import app
    monkeypatch.setattr(settings, "UPKEEP", True)
    monkeypatch.setattr(upkeep.Job, "run_once", lambda self, now=None: None)
    with TestClient(app):
        assert upkeep.running()
        thread = upkeep._thread
    assert not upkeep.running() and not thread.is_alive()


# --- a step that fails (review PY3, FX4) ----------------------------------------------------------------
# A step that raised anything but a busy database skipped the rest of the run, and the thread
# logged the run's traceback at every run (every 5 minutes). Now the run goes on, and the step's
# failure is logged with its traceback at most once a day (N85's rule) - news again once it worked.
STEPS = ("write", "deliver", "cleanup", "summarise")


class _Said:
    """upkeep's log as heard here (the app's logger may not reach caplog once a lifespan ran):
    (level, line, the exception logged with it)."""

    def __init__(self):
        self.lines = []

    def warning(self, msg, *args, exc_info=None, **_kw):
        self.lines.append(("WARNING", msg % args, exc_info))

    def error(self, msg, *args, exc_info=None, **_kw):
        self.lines.append(("ERROR", msg % args, exc_info))

    def info(self, msg, *args, **_kw):
        self.lines.append(("INFO", msg % args, None))

    def failed(self) -> list:
        return [line for line in self.lines if " failed " in line[1]]


@pytest.fixture
def said(monkeypatch):
    monkeypatch.setattr(upkeep, "_failures", {}, raising=False)     # no other test's failures
    heard = _Said()
    monkeypatch.setattr(upkeep, "log", heard)
    return heard


def _steps(monkeypatch, ran, failing=None):
    """The run's four steps as recorders; the one named `failing` raises."""
    def step(name):
        def run(now):
            ran.append(name)
            if name == failing:
                raise RuntimeError(f"{name} broke")
            return {} if name == "cleanup" else 0
        return run
    monkeypatch.setattr(wrong_passwords, "write", step("write"))
    for name in STEPS[1:]:
        monkeypatch.setattr(upkeep, name, step(name))


@pytest.mark.parametrize("failing", STEPS)
def test_a_step_that_fails_is_logged_and_the_run_goes_on(monkeypatch, said, failing):
    ran = []
    _steps(monkeypatch, ran, failing)
    upkeep.Job(started=NOW - timedelta(minutes=2)).run_once(NOW)    # the cleanup and the summary are due
    assert ran == list(STEPS)                                        # the rest of the run went on
    [(level, line, exc)] = said.failed()
    assert level == "ERROR" and "(RuntimeError)" in line and str(exc) == f"{failing} broke"   # its traceback


def test_a_busy_database_is_said_at_every_run_as_a_warning(monkeypatch, said):
    """A busy database passes: unlike a failure that comes back, it is said each time (N47)."""
    def busy(now):
        raise OperationalError("UPDATE", {}, Exception("database is locked"))
    _steps(monkeypatch, [])
    monkeypatch.setattr(upkeep, "deliver", busy)
    job = upkeep.Job(started=NOW)
    for minutes in (0, 5):
        job.run_once(NOW + timedelta(minutes=minutes))
    assert [level for level, line, _ in said.lines if "the database was busy" in line] == ["WARNING"] * 2
    assert said.failed() == []


@pytest.mark.parametrize("failing", ["cleanup", "summarise"])
def test_a_daily_step_that_failed_is_tried_again_at_the_next_run(monkeypatch, said, failing):
    ran = []
    _steps(monkeypatch, ran, failing)
    job = upkeep.Job(started=NOW - timedelta(minutes=2))
    job.run_once(NOW)
    _steps(monkeypatch, ran)                                         # it works again
    ran.clear()
    job.run_once(NOW + timedelta(minutes=5))                         # not a day later: at once
    assert failing in ran


def test_a_step_that_fails_at_every_run_is_logged_about_once_a_day(monkeypatch, said):
    ran = []
    _steps(monkeypatch, ran, "deliver")
    job = upkeep.Job(started=NOW)
    for minutes in (0, 5, 10, 60 * 24 - 5):                          # every run fails the same way
        job.run_once(NOW + timedelta(minutes=minutes))
    [(_, first, _)] = said.failed()
    assert "delayed sign-in emails" in first and "more" not in first
    job.run_once(NOW + timedelta(days=1))                            # a day after that line: the next
    assert said.failed()[1][1].endswith(" - 3 more such failures since the last such line")
    _steps(monkeypatch, ran)                                         # it works again ...
    job.run_once(NOW + timedelta(days=1, minutes=5))
    _steps(monkeypatch, ran, "deliver")                              # ... so its next failure is news at once
    job.run_once(NOW + timedelta(days=1, minutes=10))
    assert len(said.failed()) == 3 and "more" not in said.failed()[2][1]
