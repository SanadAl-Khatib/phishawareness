"""The organisation's lock - tenancy.lock_roster, what every roster writer takes first - on an organisation
whose six secrets this server cannot read (Phase 9c, F-a - the found item of R-e's log; design call N3539),
shared by the SQLite tests (test_roster_secret_it_cannot_read.py) and test_postgres.py.

The lock loaded the organisation's row, and loading it decrypts its six secret columns: with one of them
saved under another ENCRYPTION_KEY every roster writer answered 500. It is taken by the organisation's id
alone now, as a local run's create and send, the portal's alert, the daily summary and the recompute take
theirs - and it is the same lock still: each case shows a writer waiting for another's commit and reading
the roster after it.
"""
from __future__ import annotations

import threading
import uuid
from contextlib import contextmanager

from cryptography.fernet import Fernet
from sqlalchemy import event, select, text

import app.db.base as base
from app.db import models as m
from app.integrations.directory_sync import upsert_roster_from_directory
from app.tenancy import lock_roster

WAIT = 10.0         # seconds: a step's wait for the other writer (a safety net - it never runs out)
HELD = 0.5          # how long a writer is seen waiting at the lock while the other holds it
SECRETS = ("webhook_secret", "ingest_token", "gophish_api_key", "portal_service_token", "entra_client_secret",
           "ldap_bind_password")


def an_organisation() -> str:
    """An organisation all of whose secrets are saved under ANOTHER key, with SQL, never through the model."""
    other = Fernet(Fernet.generate_key())
    values = {c: other.encrypt(f"{c} under another key".encode()).decode() for c in SECRETS}
    with base.SessionLocal() as s:
        tenant = m.Tenant(name=f"F-a {uuid.uuid4().hex[:8]}")
        s.add(tenant)
        s.commit()
        s.execute(text(f"UPDATE tenants SET {', '.join(f'{c} = :{c}' for c in SECRETS)} WHERE id = :id"),
                  {**values, "id": tenant.id})
        s.commit()
        return tenant.id


def record(email: str, name: str) -> dict:
    """A directory's record of a person, as its map function gives it."""
    return {"email": email, "full_name": name, "department": "Finance", "job_title": "Clerk",
            "office_location": None, "seniority_level": None, "directory_id": None, "enabled": True}


def synced(tenant_id: str, *people: dict) -> dict:
    """A directory sync of `people` into the organisation's roster."""
    with base.SessionLocal() as s:
        return upsert_roster_from_directory(s, tenant_id, list(people), dict, "entra-sync", "sync_entra",
                                            "entra")


def _the_lock(statement: str) -> bool:
    """The statement that waits: SQLite - the no-op UPDATE; Postgres - the row FOR NO KEY UPDATE."""
    said = " ".join(statement.split()).upper()
    return said.startswith("UPDATE TENANTS SET NAME") or (
        said.startswith("SELECT TENANTS.") and said.endswith("FOR NO KEY UPDATE"))


class Writer:
    """`work` in a thread of its own; `reached` - it is about to take the organisation's lock."""

    def __init__(self, work):
        self.reached, self.done = threading.Event(), threading.Event()
        self.answer = self.error = None
        self.thread = threading.Thread(target=self._run, args=(work,), daemon=True)

    def _run(self, work):
        try:
            self.answer = work()
        except BaseException as exc:          # noqa: BLE001 - said in the case's assertion
            self.error = exc
        finally:
            self.done.set()

    def _before(self, conn, cursor, statement, parameters, context, executemany):
        if threading.current_thread() is self.thread and _the_lock(statement):
            self.reached.set()

    def waits(self) -> bool:
        """Start it: it reaches the lock, and HELD seconds later has not got past it."""
        self.thread.start()
        assert self.reached.wait(WAIT), f"it never reached the organisation's lock: {self.error!r}"
        return not self.done.wait(HELD)


@contextmanager
def heard(writer: Writer):
    event.listen(base.engine, "before_cursor_execute", writer._before)
    try:
        yield writer
    finally:
        writer.done.wait(40)
        event.remove(base.engine, "before_cursor_execute", writer._before)


def a_sync_waits_for_a_manual_add_and_finds_the_person():
    """A person being added by hand - the lock held, the row written, not committed yet - and a directory sync
    that lists them: the sync waits at the lock, reads the roster after the commit and updates the one record.
    Unheld it would read a roster without them and insert the address a second time (the unique index: the
    sync failed)."""
    tid = an_organisation()
    with base.SessionLocal() as s:
        lock_roster(s, tid)
        s.add(m.Employee(tenant_id=tid, full_name="Ann by hand", email="ann@fa.test", department="Finance",
                         job_title="Clerk"))
        s.flush()
        with heard(Writer(lambda: synced(tid, record("ann@fa.test", "Ann Lee")))) as sync:
            waited = sync.waits()
            s.commit()
    assert waited and sync.error is None, sync.error
    assert (sync.answer["created"], sync.answer["updated"]) == (0, 1)
    with base.SessionLocal() as s:
        assert s.execute(select(m.Employee.full_name).where(m.Employee.tenant_id == tid)).all() == [
            ("Ann Lee",)]


def two_syncs_at_once_add_a_person_once():
    """Two directory syncs of one organisation at once, both listing a new person: the second waits for the
    first's commit and updates the record the first made."""
    tid = an_organisation()
    ann = record("ann@fa.test", "Ann Lee")
    second = Writer(lambda: synced(tid, ann))
    seen = []

    def mapped(raw):                          # the first's first record: read under its lock
        if not seen:
            seen.append(second.waits())
        return dict(raw)
    with heard(second), base.SessionLocal() as s:
        first = upsert_roster_from_directory(s, tid, [ann], mapped, "entra-sync", "sync_entra", "entra")
    assert seen == [True] and second.error is None, second.error
    assert [(x["created"], x["updated"]) for x in (first, second.answer)] == [(1, 0), (0, 1)]


CASES = (a_sync_waits_for_a_manual_add_and_finds_the_person, two_syncs_at_once_add_a_person_once)
