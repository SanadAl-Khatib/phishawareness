"""Phase 9c, R7 (PLAN_PHASE9C_BUILD.md sections 3 and 7; decision 44 (1)): Claude's day counts (`ai_days` -
the drafts counted, the settled cost, the worst cases reserved, one row a UTC day) go after 90 days with the
upkeep's daily cleanup, as the country lookup's days do: a day older than 90 days at the cleanup's moment -
before (now - 90 days)'s UTC date - goes, whatever it counted; that date and the days since stay. In the
cleanup's own step ("the 90-day cleanup"), in its batches. Nothing goes to the outbox.
"""
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select

import app.db.base as base
from app.accounts import upkeep
from app.db import models as m

NOW = datetime(2026, 12, 20, 9, 0, tzinfo=timezone.utc)


def _days(*backs: int, **counts) -> None:
    with base.SessionLocal() as s:
        for back in backs:
            s.add(m.AIDay(day=(NOW - timedelta(days=back)).date(), drafts=back, **counts))
        s.commit()


def _left() -> list[int]:
    with base.SessionLocal() as s:
        return sorted(s.scalars(select(m.AIDay.drafts)))


def test_the_days_older_than_90_days_go(fresh_db, monkeypatch):
    monkeypatch.setattr(upkeep, "BATCH", 2)                  # in batches, as every kind of the cleanup
    _days(91, 92, 93, 120, 400, 90, 89, 1, 0)
    assert upkeep.cleanup(NOW)["ai_days"] == 5
    assert _left() == [0, 1, 89, 90]


@pytest.mark.parametrize(("now", "kept_from"), [
    (datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc), date(2026, 9, 21)),
    (datetime(2026, 12, 20, 23, 59, 59, tzinfo=timezone.utc), date(2026, 9, 21)),
    (datetime(2027, 3, 1, 12, 0, tzinfo=timezone.utc), date(2026, 12, 1)),     # back over a year's end
])
def test_the_boundary_is_the_utc_date_90_days_back(fresh_db, now, kept_from):
    """N3108's day: the UTC date of the moment 90 days before - that day stays, the one before goes."""
    with base.SessionLocal() as s:
        s.add_all([m.AIDay(day=kept_from, drafts=1), m.AIDay(day=kept_from - timedelta(days=1), drafts=2)])
        s.commit()
    assert upkeep.cleanup(now)["ai_days"] == 1
    assert _left() == [1]


def test_a_day_goes_whatever_it_counted(fresh_db):
    """The cost, the reservations and the drafts are a day's record, not a reason to keep it."""
    _days(91, cost_micro_usd=1_234_567, reserved_micro_usd=2_000_000)
    _days(90, cost_micro_usd=7, reserved_micro_usd=8)
    assert upkeep.cleanup(NOW)["ai_days"] == 1
    assert _left() == [90]


def test_todays_row_and_its_reservations_are_never_touched(fresh_db):
    _days(0, cost_micro_usd=500, reserved_micro_usd=1_120_000)
    assert upkeep.cleanup(NOW)["ai_days"] == 0
    with base.SessionLocal() as s:
        row = s.get(m.AIDay, NOW.date())
        assert (row.drafts, row.cost_micro_usd, row.reserved_micro_usd) == (0, 500, 1_120_000)


def test_the_daily_job_runs_it_in_the_90_day_cleanup(fresh_db, dev_mail):
    """Job.run_once's own step - due FIRST_DAILY after the start, then once a day - and no mail."""
    _days(91, 89)
    job = upkeep.Job(started=NOW - upkeep.FIRST_DAILY)
    job.run_once(NOW)
    assert _left() == [89]
    assert job.cleaned == NOW
    assert not (dev_mail.exists() and any(dev_mail.iterdir()))


def test_the_other_kinds_are_cleaned_as_before(fresh_db):
    """The cleanup's answer names each kind it deleted, Claude's days the last."""
    assert list(upkeep.cleanup(NOW)) == ["events", "devices", "sessions", "links", "allowances", "networks",
                                         "lookup_days", "ai_days"]
