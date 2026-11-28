"""FX81 (Phase 7b re-review: RS4 + RS7; design call N524): two error lines of
the country data that came back at EVERY upkeep run while their cause lasted -
12 an hour, 288 a day - follow the module's rule for a failure that comes
back: at once, then about once a FAILURE_LOG_EVERY, saying how many were left
out; news at once again once the thing worked.
* RS4: a saved table that cannot be OPENED (a PermissionError - another OS
  user's file in a shared folder). It is still tried at every run (N478: it
  may pass); a good read makes its next failure news at once.
* RS7: "the daily step could not be started" (the process cannot start a
  thread). The step is still tried at every run (N489); a step that starts
  makes its next failure news at once.
The twin module is the backend's here; the portal's is byte for byte the same.
Only the file's opening and the thread's start are played."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

import pytest

from app import countries
from app.config import settings
from app.countries import parse, refresh
from app.tests.test_sign_in_countries import SAMPLE

T0 = datetime(2026, 11, 12, 10, 0, tzinfo=timezone.utc)
HOUR = [T0 + timedelta(minutes=m) for m in range(0, 60, 5)]       # an hour of upkeep runs


@pytest.fixture
def folder(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "COUNTRY_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(countries, "_table", None)
    refresh.clear()
    yield tmp_path
    refresh.clear()


def _lines(caplog, words):
    return [r.getMessage() for r in caplog.records if words in r.getMessage()]


def _cannot_open(monkeypatch):
    def read(path):
        raise PermissionError(13, "Permission denied", str(path))
    monkeypatch.setattr(refresh, "_read", read)


def test_a_saved_table_that_cannot_be_opened_is_said_once_a_day(folder, monkeypatch, caplog):
    refresh._save(parse(SAMPLE.read_text(encoding="ascii").splitlines()), "0" * 64, folder / refresh.TABLE)
    real = refresh._read
    _cannot_open(monkeypatch)
    with caplog.at_level(logging.WARNING):
        for now in HOUR:
            assert refresh.load(now) is False                  # tried at every run (N478)
        assert len(_lines(caplog, "could not be read (PermissionError)")) == 1
        refresh.load(T0 + timedelta(days=1))                  # a day after that line: the next one
        later = _lines(caplog, "could not be read (PermissionError)")
        assert len(later) == 2 and later[1].endswith(" - 11 more such failures since the last such line")
        monkeypatch.setattr(refresh, "_read", real)
        assert refresh.load(T0 + timedelta(days=1, minutes=5)) is True     # it can be read again ...
        countries.install(None)
        monkeypatch.setattr(refresh, "_loaded_stamp", None)
        _cannot_open(monkeypatch)
        refresh.load(T0 + timedelta(days=1, minutes=10))      # ... so its next failure is news at once
    assert len(_lines(caplog, "could not be read (PermissionError)")) == 3


def test_the_daily_step_that_cannot_start_is_said_once_a_day(folder, monkeypatch, caplog):
    monkeypatch.setattr(settings, "COUNTRY_DOWNLOAD", "1")
    monkeypatch.setattr(refresh, "_next", None)
    real = refresh._start_thread

    def cannot(target):
        raise RuntimeError("can't start new thread")
    monkeypatch.setattr(refresh, "_start_thread", cannot)
    with caplog.at_level(logging.WARNING):
        for now in HOUR:
            assert refresh.upkeep_step(now) is False           # tried at every run (N489)
        assert len(_lines(caplog, "could not be started")) == 1
        assert refresh._running.acquire(blocking=False)       # the lock is free (FX53)
        refresh._running.release()
        refresh.upkeep_step(T0 + timedelta(days=1))
        later = _lines(caplog, "could not be started")
        assert len(later) == 2 and later[1].endswith(" - 11 more such failures since the last such line")
        started = []
        monkeypatch.setattr(refresh, "_start_thread", lambda target: started.append(target))
        refresh.upkeep_step(T0 + timedelta(days=1, minutes=5))   # it starts ...
        assert started
        refresh._running.release()                            # (the played thread never ran: let go)
        monkeypatch.setattr(refresh, "_start_thread", cannot)
        monkeypatch.setattr(refresh, "_next", None)
        refresh.upkeep_step(T0 + timedelta(days=1, minutes=10))  # ... so its next failure is news at once
    assert len(_lines(caplog, "could not be started")) == 3
    monkeypatch.setattr(refresh, "_start_thread", real)
