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

from app import main
from app import remediation as rem


def test_the_portal_logs_through_its_own_handler():
    from app.logging_config import configure_logging
    logger = configure_logging()
    assert logger.name == "app" and logger.handlers and logger.propagate is False
    assert configure_logging() is logger and len(logger.handlers) == 1   # idempotent


def test_a_failed_automatic_sync_is_logged_and_reported(client, monkeypatch):
    logged = []
    monkeypatch.setattr(main.log, "exception", lambda msg, *a: logged.append(msg % a))

    def boom(db, now=None):
        raise RuntimeError("PhishAwareness answered 500")
    monkeypatch.setattr(rem, "sync_all", boom)
    asyncio.run(main.run_auto_sync())
    assert logged and "sync" in logged[0]
    health = client.get("/health").json()["auto_sync"]
    assert health["ok"] is False and health["last_run"]
    assert "500" not in str(health)                     # details stay in the log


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
        "synced": 2, "changed": 0,
        "results": [{"actions": ["pa_unreachable"]}, {"actions": ["pa_unreachable"]}]})
    monkeypatch.setattr(main.log, "warning", lambda *a: None)
    asyncio.run(main.run_auto_sync())
    assert client.get("/health").json()["auto_sync"]["ok"] is False


def test_logging_level_names_are_respected(monkeypatch):
    from app import logging_config
    monkeypatch.setenv("PORTAL_LOG_LEVEL", "warning")
    logger = logging.getLogger("app")
    handlers, logger.handlers = logger.handlers, []
    try:
        assert logging_config.configure_logging().level == logging.WARNING
    finally:
        logger.handlers = handlers
