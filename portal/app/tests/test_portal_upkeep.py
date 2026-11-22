"""The portal's upkeep job (Phase 7a, N15 - the backend's N46 for the portal): one
daemon thread that wakes every few minutes, or at once when woken, and runs
Job.run_once(now) - tests call that with their own clock.

* The PORTAL_UPKEEP setting keeps the thread from starting: on unless it says
  "0", "false", "no" or "off" - the tests turn it off.
* The thread starts with the app (after the database is ready) and stops with it,
  before the shutdown waits for the queued email; a failed run is logged and the
  next one comes - the thread never dies of one.
* Every run gives PhishAwareness the high-risk events that wait for the
  administrators (upkeep.tell_administrators - the outbox of N12). While that
  fails, the log says so about once a day - not at every run (288 lines a day) -
  with how many failures it left out; once it works again the next failure is
  news at once.
"""
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, update

import app.db as dbm
from app import models as m
from app import upkeep
from app.accounts import wrong_passwords
from app.config import settings
from app.main import app
from app.tests import test_employee_alert_outbox as outbox_tests
from app.tests.conftest import set_setting

# that module's fixtures: PhishAwareness's alert endpoint as httpx sees it; Ann's account
backend, ann = outbox_tests.backend, outbox_tests.ann
_event, _row, _Answer, ANN = outbox_tests._event, outbox_tests._row, outbox_tests._Answer, outbox_tests.ANN

T0 = datetime(2026, 10, 28, 9, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _fresh_job_state():
    upkeep.clear()
    yield
    upkeep.stop()
    upkeep.clear()


# --- the setting -----------------------------------------------------------------------------
def test_the_setting_is_on_unless_it_says_off():
    code = ("import importlib, json, os\n"
            "import app.config as c\n"
            "seen = {}\n"
            "for v in (None, '1', 'yes', 'on', 'true', 'typo', '0', 'false', 'No', ' OFF '):\n"
            "    os.environ.pop('PORTAL_UPKEEP', None)\n"
            "    if v is not None:\n"
            "        os.environ['PORTAL_UPKEEP'] = v\n"
            "    seen[repr(v)] = importlib.reload(c).settings.UPKEEP\n"
            "print(json.dumps(seen))")
    env = {k: v for k, v in os.environ.items() if k != "PORTAL_UPKEEP"}
    r = subprocess.run([sys.executable, "-c", code], env=env, cwd=Path(__file__).parents[2],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == {"None": True, "'1'": True, "'yes'": True, "'on'": True, "'true'": True,
                                    "'typo'": True, "'0'": False, "'false'": False, "'No'": False,
                                    "' OFF '": False}


def test_the_tests_run_without_it():
    assert os.environ["PORTAL_UPKEEP"] == "0" and settings.UPKEEP is False


# --- the thread --------------------------------------------------------------------------------
def test_the_thread_starts_and_stops(monkeypatch):
    monkeypatch.setattr(settings, "UPKEEP", True)
    ran = []
    monkeypatch.setattr(upkeep.Job, "run_once", lambda self, now=None: ran.append(now))
    upkeep.start()
    thread = upkeep._thread
    try:
        assert upkeep.running() and thread.name == "portal-upkeep" and thread.daemon
        upkeep.start()                                               # once
        assert upkeep._thread is thread
        assert upkeep.wait_for_a_run(5)                              # the first run comes at the start
        upkeep._ran.clear()
        upkeep.wake()
        assert upkeep.wait_for_a_run(5)                              # another at once when woken
    finally:
        upkeep.stop()
    assert not upkeep.running() and not thread.is_alive() and len(ran) >= 2


def test_it_wakes_every_five_minutes():
    assert upkeep.EVERY == timedelta(minutes=5)


def test_it_does_not_start_when_the_setting_is_off(monkeypatch):
    monkeypatch.setattr(settings, "UPKEEP", False)
    upkeep.start()
    assert not upkeep.running() and upkeep._thread is None


def test_a_failed_run_is_logged_and_the_next_one_comes(monkeypatch, caplog):
    monkeypatch.setattr(settings, "UPKEEP", True)
    runs = []

    def run_once(self, now=None):
        runs.append(now)
        if len(runs) == 1:
            raise RuntimeError("boom")
    monkeypatch.setattr(upkeep.Job, "run_once", run_once)
    upkeep.start()
    try:
        assert upkeep.wait_for_a_run(5)
        upkeep._ran.clear()
        upkeep.wake()
        assert upkeep.wait_for_a_run(5)
        assert upkeep.running()
    finally:
        upkeep.stop()
    assert len(runs) >= 2 and "upkeep: a run failed" in caplog.text and "boom" in caplog.text


def test_the_app_starts_it_once_the_database_is_ready_and_stops_it_before_waiting_for_mail(monkeypatch):
    import app.main as main_module
    monkeypatch.setattr(settings, "UPKEEP", True)
    in_a_run = threading.Event()
    # each run takes a while: the stop has to wait for the one going on (review PY4)
    monkeypatch.setattr(upkeep.Job, "run_once", lambda self, now=None: in_a_run.set() or time.sleep(0.5))
    at_init, at_mail_wait, threads = [], [], []
    real_init = main_module.init_db
    monkeypatch.setattr(main_module, "init_db", lambda: at_init.append(upkeep.running()) or real_init())
    # the thread itself, not running(): that turns False as soon as stop() lets go of it, before it ends
    monkeypatch.setattr(main_module, "wait_for_queued_mail",
                        lambda timeout: at_mail_wait.append(threads[0].is_alive()) or True)
    with TestClient(app):
        assert upkeep.running()
        threads.append(upkeep._thread)
        assert in_a_run.wait(5)
    assert not upkeep.running() and not threads[0].is_alive()
    assert at_init == [False] and at_mail_wait == [False]


# --- what every run does -------------------------------------------------------------------------
def test_every_run_tells_the_administrators(monkeypatch):
    told = []
    monkeypatch.setattr(upkeep, "tell_administrators", lambda now=None: told.append(now) or 0)
    job = upkeep.Job(started=T0)
    for minutes in (0, 5, 10):
        job.run_once(T0 + timedelta(minutes=minutes))
    assert told == [T0, T0 + timedelta(minutes=5), T0 + timedelta(minutes=10)]


def test_a_run_gives_the_waiting_events_to_phishawareness(backend, ann):
    event = _event(ann, at=T0, after=T0)
    upkeep.Job(started=T0).run_once(T0 + timedelta(seconds=1))
    assert len(backend.calls) == 1 and _row(event).admins_told_at == T0 + timedelta(seconds=1)


# --- the alerts' failure log: about once a day -----------------------------------------------------
def _lines(caplog, words) -> list[str]:
    return [r.getMessage() for r in caplog.records if words in r.getMessage()]


def test_while_phishawareness_is_away_the_log_says_so_about_once_a_day(backend, ann, caplog):
    backend.answer = httpx.ConnectError("no answer")
    _event(ann, at=T0, after=T0)
    job = upkeep.Job(started=T0)
    for minutes in (0, 5, 10, 60 * 24 - 5):                     # each run claims it again, and fails
        job.run_once(T0 + timedelta(minutes=minutes))
    assert len(backend.calls) == 4
    [line] = _lines(caplog, "could not be told")
    assert "more" not in line
    job.run_once(T0 + timedelta(days=1))                         # a day after that line: the next
    assert len(backend.calls) == 5
    first, second = _lines(caplog, "could not be told")
    assert "3 more" in second
    for minutes in (5, 60 * 24):                                 # the count starts again with each line
        job.run_once(T0 + timedelta(days=1, minutes=minutes))
    *_, third = _lines(caplog, "could not be told")
    assert len(_lines(caplog, "could not be told")) == 3 and " 1 more" in third


def test_once_phishawareness_answers_the_next_failure_is_news_again(backend, ann, caplog):
    backend.answer = httpx.ConnectError("no answer")
    first = _event(ann, at=T0, after=T0)
    upkeep.tell_administrators(T0)
    backend.answer = _Answer(200, {"status": "sent", "admins": 1})
    assert upkeep.tell_administrators(T0 + upkeep.CLAIM_FOR) == 1 and _row(first).admins_told_at is not None
    backend.answer = httpx.ConnectError("no answer again")
    _event(ann, "code_lock", at=T0 + timedelta(minutes=6), after=T0 + timedelta(minutes=6))
    upkeep.tell_administrators(T0 + timedelta(minutes=10))
    assert len(_lines(caplog, "could not be told")) == 2


def test_a_refused_alert_is_said_about_once_a_day_naming_it(backend, ann, caplog):
    """Review PY1: PhishAwareness refuses an alert for something else than its roster - it
    is tried at every run, and the log says so about once a day (N85), naming it."""
    backend.answer = outbox_tests.IN_THE_FUTURE
    event = _event(ann, at=T0, after=T0)
    for minutes in (0, 5, 10):                                   # each run claims it again: refused
        upkeep.tell_administrators(T0 + timedelta(minutes=minutes))
    assert len(backend.calls) == 3 and _row(event).admins_told_at is None
    [line] = _lines(caplog, "refused it")
    assert event in line and "`at` is in the future." in line


def test_a_refusal_is_an_answer_so_the_next_failure_is_news_again(backend, ann, caplog):
    """N85: a refusal says PhishAwareness answers - the next time it does not is news at once."""
    backend.answer = httpx.ConnectError("no answer")
    _event(ann, at=T0, after=T0)
    upkeep.tell_administrators(T0)                                       # away: said
    _event(ann, "code_lock", at=T0 + timedelta(minutes=1), after=T0 + timedelta(minutes=1))
    backend.answer = [outbox_tests.IN_THE_FUTURE, httpx.ConnectError("no answer again")]
    upkeep.tell_administrators(T0 + upkeep.CLAIM_FOR)                    # the first refused, then away
    assert [call["body"]["kind"] for call in backend.calls] == ["copied_device", "copied_device", "code_lock"]
    assert len(_lines(caplog, "could not be told")) == 2


def test_without_a_service_token_the_log_says_so_about_once_a_day(backend, ann, caplog):
    set_setting(pa_service_token="")
    _event(ann, at=T0, after=T0)
    for minutes in (0, 5, 10):
        upkeep.tell_administrators(T0 + timedelta(minutes=minutes))
    assert len(_lines(caplog, "no service token")) == 1
    upkeep.tell_administrators(T0 + timedelta(days=1, minutes=1))
    lines = _lines(caplog, "no service token")
    assert len(lines) == 2 and "2 more" in lines[1] and backend.calls == []


def test_once_the_token_is_back_its_next_absence_is_news_again(backend, ann, caplog):
    set_setting(pa_service_token="")
    _event(ann, at=T0, after=T0)
    upkeep.tell_administrators(T0)
    set_setting(pa_service_token="svc-token")
    assert upkeep.tell_administrators(T0 + timedelta(minutes=5)) == 1
    set_setting(pa_service_token="")
    _event(ann, "code_lock", at=T0 + timedelta(minutes=6), after=T0 + timedelta(minutes=6))
    upkeep.tell_administrators(T0 + timedelta(minutes=10))
    assert len(_lines(caplog, "no service token")) == 2


def test_without_a_service_token_and_nothing_waiting_nothing_is_said(backend, ann, caplog):
    set_setting(pa_service_token="")
    _event(ann, "new_device", at=T0, after=None)                 # never for the administrators
    upkeep.tell_administrators(T0)
    assert _lines(caplog, "no service token") == [] and backend.calls == []


def test_a_busy_database_is_said_about_once_a_day_too(backend, ann, caplog, monkeypatch):
    from sqlalchemy.exc import OperationalError

    real = upkeep._claim

    def busy(now):
        raise OperationalError("UPDATE", {}, Exception("database is locked"))
    monkeypatch.setattr(upkeep, "_claim", busy)
    for minutes in (0, 5):
        assert upkeep.tell_administrators(T0 + timedelta(minutes=minutes)) == 0
    assert len(_lines(caplog, "database is busy")) == 1
    upkeep.tell_administrators(T0 + timedelta(days=1))
    assert len(_lines(caplog, "database is busy")) == 2
    monkeypatch.setattr(upkeep, "_claim", real)                 # it works again ...
    upkeep.tell_administrators(T0 + timedelta(days=1, minutes=5))
    monkeypatch.setattr(upkeep, "_claim", busy)                 # ... so the next one is news at once
    upkeep.tell_administrators(T0 + timedelta(days=1, minutes=10))
    assert len(_lines(caplog, "database is busy")) == 3


# --- the 90-day cleanup (N47 for the portal) --------------------------------------------------------
OLD, RECENT = T0 - timedelta(days=91), T0 - timedelta(days=89)


def _session(subject, *, created, revoked=None, expires=None, stage="active", kind="employee", tag="x"):
    with dbm.SessionLocal() as s:
        row = m.PortalSession(kind=kind, subject=subject, stage=stage, token_hash=f"{tag:0>64}"[-64:],
                              created_at=created, last_seen_at=created,
                              expires_at=expires or created + timedelta(hours=8), revoked_at=revoked,
                              revoked_reason="signed_out" if revoked else None)
        s.add(row)
        s.flush()
        s.add(m.PortalSessionNetwork(session_id=row.id, ip_prefix="198.51.100.0/24", first_seen_at=created))
        s.commit()
        return row.id


def _count(model, **where) -> int:
    with dbm.SessionLocal() as s:
        return s.query(model).filter_by(**where).count()


def _ids(model) -> set:
    with dbm.SessionLocal() as s:
        return {row.id for row in s.query(model)}


def _old_event(user_id, at=OLD, tag="a"):
    with dbm.SessionLocal() as s:
        s.add(m.PortalSignInEvent(user_id=user_id, kind="new_device", created_at=at, ip_prefix=tag))
        s.commit()


def test_events_and_devices_older_than_90_days_go(ann):
    with dbm.SessionLocal() as s:
        for at, tag in ((OLD, "a"), (RECENT, "b")):
            s.add(m.PortalSignInEvent(user_id=ann, kind="wrong_password", created_at=at, ip_prefix=tag))
            s.add(m.PortalDevice(user_id=ann, cookie_hash=tag * 64, first_seen_at=OLD, last_seen_at=at))
        s.commit()
    assert upkeep.cleanup(T0) == {"events": 1, "devices": 1, "sessions": 0, "links": 0, "allowances": 0,
                                  "networks": 0, "lookup_days": 0}
    with dbm.SessionLocal() as s:
        assert [e.ip_prefix for e in s.query(m.PortalSignInEvent)] == ["b"]
        assert [d.cookie_hash[0] for d in s.query(m.PortalDevice)] == ["b"]      # seen lately: kept


def test_sessions_that_ended_more_than_90_days_ago_go_with_their_networks(ann):
    gone = {_session(ann, created=OLD - timedelta(hours=1), revoked=OLD, tag="1"),
            _session("pa-admin", created=OLD - timedelta(hours=9), tag="2", kind="admin")}    # ran out
    kept = {_session(ann, created=OLD - timedelta(hours=1), revoked=RECENT, tag="3"),      # ended lately
            _session(ann, created=T0 - timedelta(hours=1), tag="4"),                       # running
            _session("pa-admin", created=OLD, stage="pending", expires=RECENT, tag="5", kind="admin")}
    assert upkeep.cleanup(T0)["sessions"] == 2
    assert _ids(m.PortalSession) == kept
    with dbm.SessionLocal() as s:
        assert {n.session_id for n in s.query(m.PortalSessionNetwork)} == kept
    assert not gone & _ids(m.PortalSession)


def test_links_used_revoked_or_expired_more_than_90_days_ago_go(ann):
    with dbm.SessionLocal() as s:
        def link(tag, **at):
            s.add(m.AccountLink(purpose=at.pop("purpose", m.LINK_RESET), email=ANN,
                                user_id=at.pop("user", ann), token_hash=tag * 64,
                                created_at=at.pop("created", OLD),
                                expires_at=at.pop("expires", OLD + timedelta(hours=1)), **at))
        link("a")                                                        # expired long ago
        link("b", used_at=OLD, expires=RECENT)                           # used long ago (its end: later)
        link("c", revoked_at=OLD - timedelta(minutes=1), expires=RECENT)
        link("d", purpose=m.LINK_ACTIVATION, user=None)                  # an address's activation link
        link("e", created=RECENT, expires=RECENT + timedelta(hours=1))   # expired lately
        link("f", created=T0, expires=T0 + timedelta(hours=1))           # still usable
        link("g", expires=RECENT)                                        # made long ago, ran out lately
        s.commit()
    assert upkeep.cleanup(T0)["links"] == 4
    with dbm.SessionLocal() as s:
        assert sorted(link.token_hash[0] for link in s.query(m.AccountLink)) == ["e", "f", "g"]


def test_the_record_two_step_sign_in_and_the_accounts_are_never_cleaned_up(ann):
    with dbm.SessionLocal() as s:
        s.add(m.PortalAuditLog(action="old", at=OLD, subject_id=ann))
        s.add(m.PortalRecoveryCode(user_id=ann, code_hash="f" * 64, created_at=OLD, used_at=OLD))
        s.query(m.PortalUserTotp).filter_by(user_id=ann).update({"confirmed_at": OLD})
        s.query(m.PortalUser).filter_by(id=ann).update({"created_at": OLD})
        s.commit()
    before = (_count(m.PortalAuditLog), _count(m.PortalRecoveryCode), _count(m.PortalUserTotp),
              _count(m.PortalUser))
    upkeep.cleanup(T0)
    assert (_count(m.PortalAuditLog), _count(m.PortalRecoveryCode), _count(m.PortalUserTotp),
            _count(m.PortalUser)) == before


def test_the_lookups_answers_go_after_7_days_and_its_days_after_90(ann, monkeypatch):
    monkeypatch.setattr(upkeep, "CLEANUP_BATCH", 2)
    n, day = m.PortalNetworkCountry, m.PortalCountryLookupDay
    try:
        with dbm.SessionLocal() as s:
            for i, back in enumerate((8, 9, 10, 6)):
                s.add(n(network=f"198.51.{i}.0/24", country="FR" if i else None,
                        answered_at=T0 - timedelta(days=back)))
            for back in (91, 92, 93, 90, 0):
                s.add(day(day=(T0 - timedelta(days=back)).date(), asked=back, not_asked=1))
            s.commit()
        done = upkeep.cleanup(T0)
        assert (done["networks"], done["lookup_days"]) == (3, 3)
        with dbm.SessionLocal() as s:
            assert [row.network for row in s.query(n)] == ["198.51.3.0/24"]
            assert sorted(row.asked for row in s.query(day)) == [0, 90]
    finally:
        with dbm.SessionLocal() as s:
            s.query(n).delete()
            s.query(day).delete()
            s.commit()


def test_the_lookups_tables_are_made_with_the_portals(ann):
    from sqlalchemy import inspect
    tables = set(inspect(dbm.engine).get_table_names())
    assert {"portal_network_countries", "portal_country_lookup_days"} <= tables
    assert {c["name"] for c in inspect(dbm.engine).get_columns("portal_country_lookup_days")} == {
        "day", "asked", "not_asked"}


def test_the_cleanup_works_in_batches(ann, monkeypatch):
    monkeypatch.setattr(upkeep, "CLEANUP_BATCH", 2)
    for i in range(5):
        _old_event(ann, OLD - timedelta(minutes=i))
    commits = []
    real = upkeep._delete_batch
    monkeypatch.setattr(upkeep, "_delete_batch", lambda *a: commits.append(1) or real(*a))
    assert upkeep.cleanup(T0)["events"] == 5
    assert len(commits) == 3                                             # 2 + 2 + 1, each on its own
    assert _count(m.PortalSignInEvent) == 0


def test_the_batches_are_big_ones():
    assert upkeep.CLEANUP_BATCH == 500 and upkeep.KEEP == timedelta(days=90)


def test_a_busy_database_is_tried_again_at_the_next_run(ann, monkeypatch, caplog):
    from sqlalchemy.exc import OperationalError
    _old_event(ann)
    real, calls = upkeep._delete_batch, []

    def locked_once(*args):
        calls.append(1)
        if len(calls) == 1:
            raise OperationalError("DELETE", {}, Exception("database is locked"))
        return real(*args)
    monkeypatch.setattr(upkeep, "_delete_batch", locked_once)
    monkeypatch.setattr(upkeep, "tell_administrators", lambda now=None: 0)
    job = upkeep.Job(started=T0 - timedelta(minutes=2))
    job.run_once(T0)
    assert _count(m.PortalSignInEvent) == 1 and "the 90-day cleanup did not finish" in caplog.text
    job.run_once(T0 + timedelta(minutes=5))                              # not a day later: at once
    assert _count(m.PortalSignInEvent) == 0


def test_a_device_seen_again_between_the_select_and_the_delete_is_kept(file_db, ann):
    """Review DB3 (FX5): the cleanup picks the old rows' ids, then deletes them in a later
    transaction. A device idle for 90 days that signed in between (another connection renews
    it) was deleted all the same - its next sign-in a false "new device". The DELETE now
    repeats the age condition, and the count is what it deleted."""
    with dbm.SessionLocal() as s:
        for tag in ("a", "b"):                                           # both idle for 91 days
            s.add(m.PortalDevice(user_id=ann, cookie_hash=tag * 64, first_seen_at=OLD, last_seen_at=OLD))
        s.commit()
    renewed = []

    def sign_in(conn, cursor, statement, *rest):
        if not renewed and statement.startswith("DELETE FROM portal_devices"):
            renewed.append("a")                                          # "a" signs in just then
            with file_db.begin() as other:
                other.execute(update(m.PortalDevice).where(m.PortalDevice.cookie_hash == "a" * 64)
                              .values(last_seen_at=T0))
    event.listen(file_db, "before_cursor_execute", sign_in)
    try:
        done = upkeep.cleanup(T0)
    finally:
        event.remove(file_db, "before_cursor_execute", sign_in)
    assert renewed == ["a"]
    with dbm.SessionLocal() as s:
        assert [d.cookie_hash[0] for d in s.query(m.PortalDevice)] == ["a"]   # seen again: kept
    assert done["devices"] == 1


def test_the_first_cleanup_comes_a_minute_after_the_start_then_once_a_day(monkeypatch):
    runs = []
    monkeypatch.setattr(upkeep, "cleanup", lambda now: runs.append(now) or {})
    monkeypatch.setattr(upkeep, "tell_administrators", lambda now=None: 0)
    job = upkeep.Job(started=T0)
    for minutes in (0, 0.5, 1, 6, 60 * 23, 60 * 24 + 1, 60 * 24 + 6):
        job.run_once(T0 + timedelta(minutes=minutes))
    assert runs == [T0 + timedelta(minutes=1), T0 + timedelta(minutes=60 * 24 + 1)]


def test_what_a_cleanup_deleted_is_logged(ann, monkeypatch, caplog):
    import logging
    caplog.set_level(logging.INFO, logger="app.upkeep")
    monkeypatch.setattr(upkeep, "tell_administrators", lambda now=None: 0)
    upkeep.Job(started=T0).run_once(T0 + timedelta(minutes=1))
    assert "deleted" not in caplog.text                                  # nothing to delete: nothing said
    _old_event(ann)
    upkeep.Job(started=T0).run_once(T0 + timedelta(minutes=1))
    assert "the 90-day cleanup deleted" in caplog.text and "'events': 1" in caplog.text


# --- a step that fails (review PY3, FX4) ----------------------------------------------------------------
# A step that raised anything but a busy database skipped the rest of the run - for good, when it
# failed at every run - and the thread logged the run's traceback every 5 minutes. Now the run goes
# on, and the step's failure is logged with its traceback at most once a day (N85's rule) - news
# again once it worked.
STEPS = ("write", "deliver", "tell_administrators", "cleanup")


def _steps(monkeypatch, ran, failing=None):
    """The run's four steps as recorders; the one named `failing` raises."""
    def step(name):
        def run(now=None):
            ran.append(name)
            if name == failing:
                raise RuntimeError(f"{name} broke")
            return {} if name == "cleanup" else 0
        return run
    monkeypatch.setattr(wrong_passwords, "write", step("write"))
    for name in STEPS[1:]:
        monkeypatch.setattr(upkeep, name, step(name))


def _failed(caplog) -> list:
    return [r for r in caplog.records if " failed " in r.getMessage()]


@pytest.mark.parametrize("failing", STEPS)
def test_a_step_that_fails_is_logged_and_the_run_goes_on(monkeypatch, caplog, failing):
    ran = []
    _steps(monkeypatch, ran, failing)
    upkeep.Job(started=T0).run_once(T0 + timedelta(minutes=1))          # the cleanup is due
    assert ran == list(STEPS)                                            # the rest of the run went on
    [record] = _failed(caplog)
    assert record.levelname == "ERROR" and "(RuntimeError)" in record.getMessage()
    assert str(record.exc_info[1]) == f"{failing} broke"                 # with its traceback


def test_a_busy_database_is_said_at_every_run_as_a_warning(monkeypatch, caplog):
    """A busy database passes: unlike a failure that comes back, it is said each time (N86)."""
    from sqlalchemy.exc import OperationalError

    def busy(now):
        raise OperationalError("UPDATE", {}, Exception("database is locked"))
    _steps(monkeypatch, [])
    monkeypatch.setattr(upkeep, "deliver", busy)
    job = upkeep.Job(started=T0)
    for minutes in (0, 5):
        job.run_once(T0 + timedelta(minutes=minutes))
    lines = [r for r in caplog.records if "the database was busy" in r.getMessage()]
    assert [r.levelname for r in lines] == ["WARNING"] * 2 and _failed(caplog) == []


def test_a_step_that_fails_at_every_run_is_logged_about_once_a_day(monkeypatch, caplog):
    ran = []
    _steps(monkeypatch, ran, "deliver")
    job = upkeep.Job(started=T0)
    for minutes in (0, 5, 10, 60 * 24 - 5):                              # every run fails the same way
        job.run_once(T0 + timedelta(minutes=minutes))
    [first] = _failed(caplog)
    assert "delayed sign-in emails" in first.getMessage() and "more" not in first.getMessage()
    job.run_once(T0 + timedelta(days=1))                                 # a day after that line: the next
    assert _failed(caplog)[1].getMessage().endswith(" - 3 more such failures since the last such line")
    _steps(monkeypatch, ran)                                             # it works again ...
    job.run_once(T0 + timedelta(days=1, minutes=5))
    _steps(monkeypatch, ran, "deliver")                                  # ... its next failure: news at once
    job.run_once(T0 + timedelta(days=1, minutes=10))
    lines = _failed(caplog)
    assert len(lines) == 3 and "more" not in lines[2].getMessage()


def _another_key(monkeypatch):
    """A new PORTAL_ENCRYPTION_KEY set without the rotation: the stored service token can no
    longer be read (security.py already expects this for a session's backend token)."""
    from cryptography.fernet import Fernet
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", "")


def test_a_service_token_this_key_cannot_read_is_like_none_and_the_run_goes_on(backend, ann, caplog,
                                                                               monkeypatch):
    """Review PY3 (FX4): the alerts' claim raised CryptoError at every run, so the 90-day cleanup
    after it never ran again. Now the alerts wait as without a token - said about once a day -
    and the run goes on."""
    waiting = _event(ann, at=T0, after=T0)
    _old_event(ann)
    _another_key(monkeypatch)
    job = upkeep.Job(started=T0)
    for minutes in (1, 6, 11):
        job.run_once(T0 + timedelta(minutes=minutes))
    assert backend.calls == [] and _row(waiting).admins_after == T0      # it waits, unclaimed
    assert _ids(m.PortalSignInEvent) == {waiting}                        # the old one went: the cleanup ran
    alerts, countries = _lines(caplog, "cannot read")
    assert alerts.startswith("administrators' alerts: 1 wait, but ")
    # FX25 (D2): the setting's read says it too - before, its failure path read the whole settings row, the
    # token decrypted again, and the step raised instead
    assert countries.startswith("sign-in countries: PhishAwareness is not asked - the portal has a "
                                "service token this server cannot read")


def test_with_nothing_due_the_connection_is_not_read(backend, ann, caplog, monkeypatch):
    """Review PY3 (FX4): the connection was read at every run, due or not - with a service token
    this key cannot read, every run failed though nothing waited."""
    _event(ann, "new_device", at=T0, after=None)                         # never for the administrators
    _another_key(monkeypatch)
    sql = []

    def statement(conn, cursor, text, *rest):
        sql.append(text)
    event.listen(dbm.engine, "before_cursor_execute", statement)
    try:
        assert upkeep.tell_administrators(T0) == 0
    finally:
        event.remove(dbm.engine, "before_cursor_execute", statement)
    assert sql and not [s for s in sql if "FROM settings" in s]
    assert _lines(caplog, "cannot read") == [] and backend.calls == []
