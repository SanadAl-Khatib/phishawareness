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
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app import upkeep
from app.config import settings
from app.main import app
from app.tests import test_employee_alert_outbox as outbox_tests
from app.tests.conftest import set_setting

# that module's fixtures: PhishAwareness's alert endpoint as httpx sees it; Ann's account
backend, ann = outbox_tests.backend, outbox_tests.ann
_event, _row, _Answer = outbox_tests._event, outbox_tests._row, outbox_tests._Answer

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
    monkeypatch.setattr(upkeep.Job, "run_once", lambda self, now=None: None)
    at_init, at_mail_wait = [], []
    real_init = main_module.init_db
    monkeypatch.setattr(main_module, "init_db", lambda: at_init.append(upkeep.running()) or real_init())
    monkeypatch.setattr(main_module, "wait_for_queued_mail",
                        lambda timeout: at_mail_wait.append(upkeep.running()) or True)
    with TestClient(app):
        assert upkeep.running()
        thread = upkeep._thread
    assert not upkeep.running() and not thread.is_alive()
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
