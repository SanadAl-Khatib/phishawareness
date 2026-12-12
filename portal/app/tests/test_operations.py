"""
Regression tests for the portal's operations (audit finding H12).

The portal configured no logging at all; its automatic sync loop swallowed
every exception (`except Exception: pass`), so a broken PhishAwareness
connection failed silently forever; and it ran the synchronous sync -
blocking HTTP calls to PhishAwareness - directly on the event loop,
stalling every portal request while it ran.
"""
import asyncio
import logging
import threading
from datetime import datetime, timezone

import pytest

from app import main
from app import remediation as rem


def test_the_portal_logs_through_its_own_handler():
    from app.logging_config import configure_logging
    logger = configure_logging()

    def own():
        # pytest also attaches its capture handlers to a non-propagating logger
        # that already exists when a test starts (an earlier test's app
        # startup made this one): count only the portal's own
        return [h for h in logger.handlers if not type(h).__module__.startswith("_pytest")]

    assert logger.name == "app" and len(own()) == 1 and logger.propagate is False
    assert configure_logging() is logger and len(own()) == 1              # idempotent


# S9's job (5 Dec): "500" was looked for in the answer - and the time of that run held it
# ('2026-12-05T08:45:51.150001+00:00'). The clock is set to such a time here: the checks read no digits
# (N1809).
A_TIME_WITH_500 = datetime(2026, 12, 5, 8, 45, 51, 150001, tzinfo=timezone.utc)


class _Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return A_TIME_WITH_500.astimezone(tz)


def test_a_failed_automatic_sync_is_logged_and_reported(client, monkeypatch):
    logged = []
    monkeypatch.setattr(main.log, "exception", lambda msg, *a: logged.append(msg % a))
    monkeypatch.setattr(main, "datetime", _Clock)

    def boom(db, now=None):
        raise RuntimeError("PhishAwareness answered 500")
    monkeypatch.setattr(rem, "sync_all", boom)
    asyncio.run(main.run_auto_sync())
    assert logged and "sync" in logged[0]
    r = client.get("/health")
    # time and outcome only, the time the clock's - and the failure's words stay in the log
    assert r.json()["auto_sync"] == {"last_run": A_TIME_WITH_500.isoformat(), "ok": False}
    assert "answered" not in r.text


def test_the_sync_runs_off_the_event_loop(client, monkeypatch):
    seen = {}

    def record(db, now=None):
        seen["thread"] = threading.current_thread()
        return {"synced": 3, "changed": 0, "results": []}
    monkeypatch.setattr(rem, "sync_all", record)

    async def go():
        seen["loop_thread"] = threading.current_thread()
        await main.run_auto_sync()
    asyncio.run(go())
    assert seen["thread"] is not seen["loop_thread"]
    health = client.get("/health").json()["auto_sync"]
    assert health["ok"] is True and "synced" not in health     # no counts in public


def test_unreachable_phishawareness_is_not_reported_as_healthy(client, monkeypatch):
    monkeypatch.setattr(rem, "sync_all", lambda db, now=None: {
        "synced": 2, "changed": 0, "not_on_roster": 0, "unreachable": 2,
        "results": [{"actions": ["pa_unreachable"]}, {"actions": ["pa_unreachable"]}]})
    monkeypatch.setattr(main.log, "warning", lambda *a: None)
    asyncio.run(main.run_auto_sync())
    assert client.get("/health").json()["auto_sync"]["ok"] is False


@pytest.mark.parametrize("off,ok", [(2, False), (1, True)])
def test_a_portal_bound_to_the_wrong_organisation_is_not_healthy(client, fake_pa,
                                                                  monkeypatch, off, ok):
    """RF9 (review SF-3): every account "on no roster record" answered ok."""
    from app.tests.accounts import make_employee
    for who in ("ann", "bob", "cat"):
        make_employee(fake_pa, f"{who}@acme.test")
    for who in ("ann", "bob")[:off]:
        del fake_pa.emps[f"{who}@acme.test"]
    asyncio.run(main.run_auto_sync())
    assert client.get("/health").json()["auto_sync"]["ok"] is ok


def test_logging_level_names_are_respected(monkeypatch):
    from app import logging_config
    monkeypatch.setenv("PORTAL_LOG_LEVEL", "warning")
    logger = logging.getLogger("app")
    handlers, logger.handlers = logger.handlers, []
    try:
        assert logging_config.configure_logging().level == logging.WARNING
    finally:
        logger.handlers = handlers


def test_every_timestamp_column_reads_back_aware_utc():
    """M8, as in PhishAwareness: timestamps are written as UTC and read back
    aware on SQLite too, so no module keeps its own "make it UTC" helper."""
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import DateTime

    import app.db as dbm
    from app import models as m
    from app.db import Base, TZDateTime
    cols = [c for t in Base.metadata.tables.values() for c in t.columns]
    assert [c for c in cols if isinstance(c.type, DateTime)] == []   # TZDateTime isn't one
    assert sum(isinstance(c.type, TZDateTime) for c in cols) >= 15
    db = dbm.SessionLocal()
    try:
        u = m.PortalUser(email="tz@x.test", full_name="Tz", password_hash="x",
                         created_at=datetime(2027, 3, 1, 7, 0, tzinfo=timezone(timedelta(hours=-5))))
        db.add(u)
        db.commit()
        uid = u.id
        db.expunge_all()
        got = db.get(m.PortalUser, uid).created_at
    finally:
        db.close()
    assert got.utcoffset() == timedelta(0)
    assert got == datetime(2027, 3, 1, 12, 0, tzinfo=timezone.utc)
