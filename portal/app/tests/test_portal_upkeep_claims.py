"""The portal upkeep's claims on two real connections (review DB6 / PY4, FX12):
of two processes claiming the same delayed emails at once, the second waits for
the first one's write and then finds nothing left; and every claim - the
delayed emails' and the administrators' alerts' - takes its rows in the order
of their ids, so two processes lock them in the same order."""
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import event

import app.db as dbm
from app import models as m
from app import upkeep
from app.tests import test_employee_alert_outbox as outbox_tests

backend = outbox_tests.backend          # its fixture: PhishAwareness's alert endpoint as httpx sees it
T =datetime(2026, 11, 10, 9, 0, tzinfo=timezone.utc)
IDS = ["ev-3", "ev-2", "ev-1"]          # written in this order: their ids' order is the other way round

pytestmark = pytest.mark.usefixtures("file_db")        # a database FILE: a second connection sees it


@pytest.fixture(autouse=True)
def _fresh_job_state():
    upkeep.clear()
    yield
    upkeep.clear()


def _events(status=m.STATUS_ACTIVE, **values) -> list[str]:
    with dbm.SessionLocal() as db:
        user = m.PortalUser(email="cy@acme.test", full_name="Cy", password_hash="x", status=status,
                            confirmed_at=T)
        db.add(user)
        db.flush()
        for i in IDS:
            db.add(m.PortalSignInEvent(id=i, user_id=user.id, ua_family="Chrome on Windows",
                                       ip_prefix="203.0.113.0/24", session_id=f"session-{i}",
                                       created_at=T - timedelta(minutes=30), **values))
            db.flush()
        db.commit()
    return list(IDS)


def _due(**kw):
    return _events(kind="unfinished", detail={"step": "code"}, notify_after=T - timedelta(minutes=10), **kw)


def _claimed_in_order(run, setting: str) -> list[str]:
    """The ids `run()` claimed - its UPDATEs that set `setting` - in their order."""
    taken = []

    def seen(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("UPDATE PORTAL_SIGN_IN_EVENTS SET " + setting.upper()):
            taken.extend(v for v in parameters if v in IDS)
    event.listen(dbm.engine, "before_cursor_execute", seen)
    try:
        run()
    finally:
        event.remove(dbm.engine, "before_cursor_execute", seen)
    return taken


def test_two_processes_claiming_the_same_delayed_emails_at_once_take_them_once():
    ids = _due()
    out = {}

    def second():
        with dbm.SessionLocal() as db:
            out["second"] = upkeep._claim_emails(db, ids)
            db.commit()
    with dbm.SessionLocal() as db:
        first = upkeep._claim_emails(db, ids)            # not committed yet ...
        other = threading.Thread(target=second)
        other.start()
        time.sleep(1.0)                                  # ... the other claim waits for the write lock
        waited = other.is_alive()
        db.commit()
    other.join(30)
    assert not other.is_alive()
    assert sorted(first) == sorted(ids) and out["second"] == [] and waited


def test_the_delayed_emails_are_claimed_in_the_order_of_their_ids():
    _due(status=m.STATUS_DEPARTED)                       # claimed, then nobody to tell: no mail
    assert _claimed_in_order(lambda: upkeep.deliver(T), "notify_after") == sorted(IDS)


def test_the_administrators_alerts_are_claimed_in_the_order_of_their_ids(backend):
    _events(kind="copied_device", admins_after=T - timedelta(minutes=10))
    assert _claimed_in_order(lambda: upkeep.tell_administrators(T), "admins_after") == sorted(IDS)
