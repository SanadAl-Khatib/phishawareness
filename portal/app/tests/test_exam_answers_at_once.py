"""The final security review's po-app-6 = py-8: three tries per lesson hold
for answers sent at the same moment.

submit_exam read failed_attempts, graded, and wrote it back with nothing held
in between: a dozen answer sheets sent at once by a script were all graded
against "no failed try yet", each answer said how many were right - which
gives the whole key away - and one failure was counted. The assignment is held
now before it is read (N3800), so the answers are graded one after the other,
each on what the one before it left.

On a database FILE, with a connection for each request as in production
(conftest.file_db): the shared in-memory one is a single connection, where
nothing can wait for a lock.
"""
import threading
import time

import pytest
from fastapi.testclient import TestClient

import app.db as dbm
from app import models as m
from app import routes_employee, security
from app.main import app
from app.tests.accounts import employee
from app.tests.conftest import auth, correct_answers_for, dwell, wrong_answers_for

pytestmark = pytest.mark.usefixtures("file_db")


def _ready(client, fake_pa, email="bob@acme.test"):
    """An employee whose first lesson is read to its end: its exam is open."""
    tok = employee(client, fake_pa, email, full_name="Bob B")["session"]
    a = next(a for a in client.get("/api/portal/assignments", headers=auth(tok)).json()
             if a["module"]["kind"] == "onboarding")
    dwell(client, tok, a["id"], a["module"]["min_seconds"])
    return tok, a


def _answer(client, tok, aid, answers):
    return client.post(f"/api/portal/assignments/{aid}/exam", json={"answers": answers}, headers=auth(tok))


def _at_once(tok, aid, sheets):
    """Every sheet sent by a thread of its own, all let go together."""
    start, got = threading.Barrier(len(sheets)), [None] * len(sheets)

    def send(i, answers):
        client = TestClient(app)
        start.wait(20)
        got[i] = _answer(client, tok, aid, answers)
    workers = [threading.Thread(target=send, args=pair) for pair in enumerate(sheets)]
    for w in workers:
        w.start()
    for w in workers:
        w.join(60)
    assert all(r is not None for r in got)
    return got


def _slow_grading(monkeypatch):
    """Grading takes a moment, so that every answer sent at once has read the
    row before the first one writes it - unless something holds it."""
    real = routes_employee._choice_order

    def slow(*args):
        time.sleep(0.02)
        return real(*args)
    monkeypatch.setattr(routes_employee, "_choice_order", slow)


def _stored(aid):
    with dbm.SessionLocal() as db:
        a = db.get(m.Assignment, aid)
        return (db.query(m.ExamAttempt).filter_by(assignment_id=aid).count(), a.attempts, a.failed_attempts,
                a.watched_seconds, a.status)


def test_a_dozen_wrong_answers_at_once_are_three_tries(client, fake_pa, monkeypatch):
    tok, a = _ready(client, fake_pa)
    _slow_grading(monkeypatch)
    got = _at_once(tok, a["id"], [wrong_answers_for(a["module"]["key"], a["id"])] * 12)
    graded = [r.json() for r in got if r.status_code == 200]
    assert sorted(r.status_code for r in got) == [200] * 3 + [409] * 9
    assert sorted((g["attempts_left"], g["restudy_required"]) for g in graded) == [
        (0, True), (1, False), (2, False)]
    # every graded sheet is on record, and the lesson has to be read again
    assert _stored(a["id"]) == (3, 3, 0, 0, "in_progress")


def test_the_right_answers_sent_twice_at_once_end_the_lesson_once(client, fake_pa, monkeypatch):
    tok, a = _ready(client, fake_pa)
    ended = []
    real = routes_employee.rem.on_module_completed

    def once(db, user, assignment):
        ended.append(assignment.id)
        real(db, user, assignment)
    monkeypatch.setattr(routes_employee.rem, "on_module_completed", once)
    _slow_grading(monkeypatch)
    got = _at_once(tok, a["id"], [correct_answers_for(a["module"]["key"], a["id"])] * 4)
    assert [(r.status_code, r.json()["passed"]) for r in got] == [(200, True)] * 4
    assert ended == [a["id"]]
    assert _stored(a["id"])[:3] == (4, 4, 0)


def test_a_busy_database_is_said_and_no_try_is_counted(client, fake_pa, monkeypatch, file_db):
    """Another writer holds the database: 503, as a sign-in's - never a 500, never half a minute's wait."""
    tok, a = _ready(client, fake_pa)
    monkeypatch.setattr(security, "SIGN_IN_WAIT_MS", 50)
    before = _stored(a["id"])
    holder = file_db.connect()
    try:
        holder.exec_driver_sql("BEGIN IMMEDIATE")
        r = _answer(client, tok, a["id"], wrong_answers_for(a["module"]["key"], a["id"]))
    finally:
        holder.exec_driver_sql("ROLLBACK")
        holder.close()
    assert (r.status_code, r.json()["detail"], r.headers["Retry-After"]) == (503, security.BUSY, "5")
    assert _stored(a["id"]) == before


def test_somebody_elses_assignment_is_not_there(client, fake_pa):
    tok, a = _ready(client, fake_pa)
    other = employee(client, fake_pa, "eve@acme.test", full_name="Eve E")["session"]
    before = _stored(a["id"])
    r = _answer(client, other, a["id"], correct_answers_for(a["module"]["key"], a["id"]))
    assert (r.status_code, r.json()["detail"]) == (404, "assignment not found")
    assert _stored(a["id"]) == before
