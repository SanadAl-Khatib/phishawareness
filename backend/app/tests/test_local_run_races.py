"""Phase 9c, R-e - the sixth adversarial check's rf-1 and rf-2 on a local run's create, send, halt and
complete (D/c70_adv6_findings.md; the manager's calls of chat 70), each first seen as the reviewer's probe,
here a test:

rf-1. A roster delete that lands while a run's send - or its create - is between its read of the people and
      its commit made the request answer 500 (FOREIGN KEY constraint failed): the send wrote a message and a
      "sent" event, the create a target, for a person deleted meanwhile. Every roster writer takes the
      organisation's lock before it writes (tenancy.lock_roster); the create and the send now take the same
      lock before they read the people (sim_runs.lock_people), so the delete waits for the run's commit - or
      the run, waiting for the delete's, reads the roster after it. Here the delete is started, in a thread
      of its own, after the request has read its people: it reaches the lock and waits there until the
      request has answered, and the request answers its own answer, never a 500.
      The lock is taken by the organisation's id alone, never its row (design call N3460, N2985's pattern):
      lock_roster loads the row, which decrypts the organisation's six secret columns, so one this server
      cannot read (saved under another ENCRYPTION_KEY) would have failed every create and send (N2984).
rf-2. A run deleted in Manage while its send, its halt or its complete was in flight got a refusal naming a
      wrong cause - "not approved", "halted or completed before it was sent", "never sent" - for a run that
      was gone. Each write now asks, when it finds no row to write, whether the run is still there: gone, the
      run's own 404 (RUN_NOT_FOUND). Here the run's sim_runs row is deleted in the request's own transaction
      right before its write - what the write sees after another transaction's delete has committed
      (Postgres's READ COMMITTED; on SQLite the send's lock keeps a delete out, but an end takes no lock) -
      and the request's refusal rolls it back.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import event, func, text

import app.db.base as base
from app.api import sim_runs
from app.api.manage import roster
from app.api.security import CurrentUser
from app.db import models as m
from app.main import app
from app.tests.local_runs import (
    draft,
    make_run,
    messages,
    organisation,
    person,
    runs_path,
    send,
    sent_run,
    signed_in,
)

WAIT_S = 10.0           # a safety net: a step's wait for the other thread (it never runs out)
HELD_S = 0.5            # how long the delete is seen waiting at the lock while the request holds it


@pytest.fixture
def client(fresh_db):                       # a database FILE: two connections see each other's commits
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def acme(fresh_db):
    return organisation("Acme")


@pytest.fixture
def operator(acme):
    return signed_in(acme, "operator")[0]


def _deleter(tenant_id: str, employee_id: str) -> CurrentUser:
    return CurrentUser({"sub": "deleter", "email": "deleter@acme.example", "role": "operator",
                        "tenant_id": tenant_id})


class RosterDelete:
    """The roster's own delete of one person (manage/roster.delete_employee - lock_roster first), run in a
    thread of its own when `start()` is called; `reached` - its lock's statement is about to run; `passed` -
    it has run (the lock taken)."""

    def __init__(self, engine, tenant_id: str, employee_id: str):
        self.engine, self.tenant_id, self.employee_id = engine, tenant_id, employee_id
        self.reached, self.passed, self.done = threading.Event(), threading.Event(), threading.Event()
        self.answer = None
        self.error = None
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _lock(self, statement: str) -> bool:
        return (threading.current_thread() is self.thread
                and statement.lstrip().upper().startswith("UPDATE TENANTS SET NAME"))

    def _before(self, conn, cursor, statement, parameters, context, executemany):
        if self._lock(statement):
            self.reached.set()

    def _after(self, conn, cursor, statement, parameters, context, executemany):
        if self._lock(statement):
            self.passed.set()

    def _run(self):
        try:
            with base.SessionLocal() as s:
                self.answer = roster.delete_employee(self.tenant_id, self.employee_id, db=s,
                                                     user=_deleter(self.tenant_id, self.employee_id))
        except BaseException as exc:          # noqa: BLE001 - said in the test's assertion
            self.error = exc
        finally:
            self.done.set()

    def start(self) -> bool:
        """Start the delete and see whether it waits at the lock: True - it reached the lock and had not
        passed it HELD_S later (the request holds it); False - it went through (the delete committed)."""
        self.thread.start()
        assert self.reached.wait(WAIT_S), "the delete never reached the organisation's lock"
        if self.passed.wait(HELD_S):
            self.done.wait(WAIT_S)            # nothing held it: let it commit before the request goes on
            return False
        return True


@contextmanager
def listening(engine, delete: RosterDelete):
    event.listen(engine, "before_cursor_execute", delete._before)
    event.listen(engine, "after_cursor_execute", delete._after)
    try:
        yield delete
    finally:
        delete.done.wait(40)                  # the request answered: the delete goes on (busy timeout 30 s)
        event.remove(engine, "after_cursor_execute", delete._after)
        event.remove(engine, "before_cursor_execute", delete._before)


def _people_cap_then(monkeypatch, then):
    """sim_runs.people_cap - read by the create after its people and by the send after its people - runs
    `then()` first, once."""
    real = sim_runs.people_cap
    ran = []

    def cap(db):
        if not ran:
            ran.append(then())
        return real(db)
    monkeypatch.setattr(sim_runs, "people_cap", cap)
    return ran


# --- rf-1: a roster delete during a send or a create waits for it ------------------------------------------
def test_a_roster_delete_during_a_send_waits_for_it_and_the_send_answers_its_own_answer(
        client, acme, operator, fresh_db, monkeypatch):
    ann, bob = person(acme, "Ann Lee"), person(acme, "Bob Ray")
    run = make_run(client, acme, operator, [ann, bob])
    draft(run["id"])
    with listening(fresh_db, RosterDelete(fresh_db, acme, ann)) as delete:
        held = _people_cap_then(monkeypatch, delete.start)
        r = send(client, acme, run["id"], operator)
    assert held == [True]                     # the delete waited at the lock while the send held it
    assert r.status_code == 200, r.text
    assert sorted(p["full_name"] for p in r.json()["people"]) == ["Ann Lee", "Bob Ray"]
    assert delete.error is None and delete.answer == {"deleted": ann}
    assert list(messages(run["id"])) == [bob]  # Ann's message went with her target, by the cascade (R7)


def test_a_roster_delete_during_a_create_waits_for_it_and_the_create_answers_its_own_answer(
        client, acme, operator, fresh_db, monkeypatch):
    ann, bob = person(acme, "Ann Lee"), person(acme, "Bob Ray")
    with listening(fresh_db, RosterDelete(fresh_db, acme, ann)) as delete:
        held = _people_cap_then(monkeypatch, delete.start)
        r = client.post(runs_path(acme), headers=operator,
                        json={"name": "Spring check", "tier": 2, "vector": "credential_harvest",
                              "employee_ids": [ann, bob]})
    assert held == [True]
    assert r.status_code == 201, r.text
    assert sorted(p["full_name"] for p in r.json()["people"]) == ["Ann Lee", "Bob Ray"]
    assert delete.error is None and delete.answer == {"deleted": ann}
    with base.SessionLocal() as s:
        left = s.query(m.CampaignTarget.employee_id).filter_by(campaign_id=r.json()["id"]).all()
    assert left == [(bob,)]


def test_a_roster_delete_committed_before_the_sends_lock_is_read_by_the_send(client, acme, operator,
                                                                              fresh_db):
    """The other order: the delete went first - the send reads the roster after it and is sent to who is
    left (R-c's sentence when nobody is)."""
    ann, bob = person(acme, "Ann Lee"), person(acme, "Bob Ray")
    run = make_run(client, acme, operator, [ann, bob])
    draft(run["id"])
    gone = []

    def delete_first(conn, cursor, statement, parameters, context, executemany):
        if gone or not statement.lstrip().upper().startswith("UPDATE TENANTS SET NAME"):
            return
        gone.append(True)
        with base.SessionLocal() as s:
            roster.delete_employee(acme, ann, db=s, user=_deleter(acme, ann))
    event.listen(fresh_db, "before_cursor_execute", delete_first)
    try:
        r = send(client, acme, run["id"], operator)
    finally:
        event.remove(fresh_db, "before_cursor_execute", delete_first)
    assert gone == [True] and r.status_code == 200, r.text
    assert [p["full_name"] for p in r.json()["people"]] == ["Bob Ray"] and list(messages(run["id"])) == [bob]


# --- N3460: the lock by the organisation's id alone (N2984) ------------------------------------------------
SECRETS = ("webhook_secret", "ingest_token", "gophish_api_key", "portal_service_token", "entra_client_secret",
           "ldap_bind_password")


def test_the_six_secrets_are_the_organisations_every_one():
    """A seventh secret column must be put in SECRETS too (the next test saves them all under another key)."""
    secret = {c.name for c in m.Tenant.__table__.columns if type(c.type).__name__ == "EncryptedSecret"}
    assert secret == set(SECRETS)


def test_an_organisation_whose_secrets_cannot_be_read_still_creates_and_sends_a_run(client, acme, operator):
    other = Fernet(Fernet.generate_key())
    values = {c: other.encrypt(f"{c} under another key".encode()).decode() for c in SECRETS}
    with base.SessionLocal() as s:
        s.execute(text(f"UPDATE tenants SET {', '.join(f'{c} = :{c}' for c in SECRETS)} WHERE id = :id"),
                  {**values, "id": acme})
        s.commit()
    ann = person(acme, "Ann Lee")
    run = make_run(client, acme, operator, [ann])                 # 201 (make_run asserts it)
    draft(run["id"])
    r = send(client, acme, run["id"], operator)
    assert r.status_code == 200, r.text
    assert list(messages(run["id"])) == [ann]


# --- rf-2: a run gone at its write is not found ------------------------------------------------------------
def _gone_at(engine, run_id: str, write: str):
    """Before the request's statement that starts with `write`, its own connection deletes the run's sim_runs
    row - as another transaction's delete, committed, is seen by the write."""
    def delete(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().startswith(write):
            conn.connection.dbapi_connection.execute("DELETE FROM sim_runs WHERE campaign_id = ?", (run_id,))
    return delete


@contextmanager
def _gone(engine, run_id: str, write: str):
    listener = _gone_at(engine, run_id, write)
    event.listen(engine, "before_cursor_execute", listener)
    try:
        yield
    finally:
        event.remove(engine, "before_cursor_execute", listener)


def _counts(run_id):
    with base.SessionLocal() as s:
        actions = ("send_sim_run", "halt_sim_run", "complete_sim_run")
        return (s.get(m.Campaign, run_id).status.value, s.get(m.SimRun, run_id) is not None,
                len(messages(run_id)), s.query(func.count(m.InteractionEvent.id)).scalar(),
                s.query(func.count(m.AuditLog.id)).filter(m.AuditLog.action.in_(actions)).scalar())


def test_a_run_gone_at_its_sends_write_is_not_found(client, acme, operator, fresh_db):
    run = make_run(client, acme, operator, [person(acme, "Ann Lee")])
    draft(run["id"])
    before = _counts(run["id"])
    with _gone(fresh_db, run["id"], "UPDATE sim_runs SET sent_at"):
        r = send(client, acme, run["id"], operator)
    assert (r.status_code, r.json()) == (404, {"detail": sim_runs.RUN_NOT_FOUND})
    assert _counts(run["id"]) == before == ("draft", True, 0, 0, 0)      # the refusal rolled it all back


@pytest.mark.parametrize("how, write", [("halt", "UPDATE sim_runs SET halted_at"),
                                        ("complete", "UPDATE sim_runs SET completed_at")])
def test_a_run_gone_at_its_ends_write_is_not_found(client, acme, operator, fresh_db, how, write):
    run = sent_run(client, acme, operator, [person(acme, "Ann Lee")])
    before = _counts(run["id"])
    with _gone(fresh_db, run["id"], write):
        r = client.post(runs_path(acme, f"/{run['id']}/{how}"), headers=operator)
    assert (r.status_code, r.json()) == (404, {"detail": sim_runs.RUN_NOT_FOUND})
    assert _counts(run["id"]) == before


def test_a_run_whose_people_are_gone_with_it_is_not_found_rather_than_empty(client, acme, operator,
                                                                               fresh_db):
    """The run's delete committed after the send found the run and before it read the people (Postgres: a
    delete that takes no lock of the organisation's): its targets are gone with it - the run is not found,
    never "nobody in it"."""
    run = make_run(client, acme, operator, [person(acme, "Ann Lee")])
    draft(run["id"])

    def gone(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().startswith("SELECT campaign_targets.id"):
            raw = conn.connection.dbapi_connection
            raw.execute("DELETE FROM campaign_targets WHERE campaign_id = ?", (run["id"],))
            raw.execute("DELETE FROM sim_runs WHERE campaign_id = ?", (run["id"],))
    event.listen(fresh_db, "before_cursor_execute", gone)
    try:
        r = send(client, acme, run["id"], operator)
    finally:
        event.remove(fresh_db, "before_cursor_execute", gone)
    assert (r.status_code, r.json()) == (404, {"detail": sim_runs.RUN_NOT_FOUND})


def test_the_sentences_of_a_run_still_there_are_unchanged(client, acme, operator):
    """A refused write of a run still there says why as before (R-b's, R-c's)."""
    run = sent_run(client, acme, operator, [person(acme)])
    assert send(client, acme, run["id"], operator).json() == {
        "detail": sim_runs.SENT_ONCE.format(status="running")}
    with base.SessionLocal() as s:
        s.get(m.Campaign, run["id"]).status = m.CampaignStatus.draft
        s.commit()
    assert send(client, acme, run["id"], operator).json() == {"detail": sim_runs.SENT_ALREADY}
