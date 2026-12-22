"""The final security review's po-app-6 = py-8, its second half: a module is
given once, whoever looks at the same moment.

assign() looked for an open one, then inserted, with nothing held in between
and no unique rule on the table: a sync and the end of somebody's onboarding
that met both found nothing open and both gave the module - the lesson twice.
The person's row is held now before either looks, and before the ladder is
asked which module is next (N3801).

On a database FILE, a connection for each thread (conftest.file_db).
"""
import threading

import pytest
from sqlalchemy import event

import app.db as dbm
from app import models as m
from app import remediation as rem

pytestmark = pytest.mark.usefixtures("file_db")
AT_ONCE = 4


def _person(email="bob@acme.test") -> str:
    with dbm.SessionLocal() as db:
        user = m.PortalUser(email=email, full_name="Bob B", password_hash="!", status=m.STATUS_ACTIVE)
        db.add(user)
        db.commit()
        return user.id


def _at_once(user_id, give):
    """`give(db, user)` by AT_ONCE sessions, each meeting the others after its
    first look at the assignments - where nothing stops them from looking."""
    meet, failed = threading.Barrier(AT_ONCE), []
    seen = threading.local()

    def looked(conn, cursor, statement, parameters, context, executemany):
        if "FROM assignments" in statement and not getattr(seen, "met", False):
            seen.met = True
            try:
                meet.wait(1)
            except threading.BrokenBarrierError:
                pass                                        # the others wait for the row
    event.listen(dbm.engine, "after_cursor_execute", looked)

    def one():
        try:
            with dbm.SessionLocal() as db:
                give(db, db.get(m.PortalUser, user_id))
                db.commit()
        except Exception as exc:                            # shown by the test, not lost in a thread
            failed.append(exc)
    workers = [threading.Thread(target=one) for _ in range(AT_ONCE)]
    try:
        for w in workers:
            w.start()
        for w in workers:
            w.join(60)
    finally:
        event.remove(dbm.engine, "after_cursor_execute", looked)
    assert failed == []


def _given(user_id):
    with dbm.SessionLocal() as db:
        return [(a.module.key, a.reason) for a in db.query(m.Assignment).filter_by(user_id=user_id)]


def test_a_module_assigned_at_the_same_moment_is_given_once():
    uid = _person()

    def give(db, user):
        mod = db.query(m.Module).filter_by(kind=m.KIND_REMEDIATION, level=1).first()
        rem.assign(db, user, mod, m.REASON_FAILURE)
    _at_once(uid, give)
    assert len(_given(uid)) == 1


def test_one_failure_seen_twice_at_once_gives_one_module():
    """The sync's look and the end of onboarding: both choose from the ladder."""
    uid = _person()
    _at_once(uid, rem._remediate)
    assert len(_given(uid)) == 1


def test_the_person_is_held_before_the_ladder_is_asked():
    """Held after the choice, two looks could still choose from an old picture."""
    uid, order = _person(), []

    def on(conn, cursor, statement, parameters, context, executemany):
        order.append(statement)
    with dbm.SessionLocal() as db:
        user = db.get(m.PortalUser, uid)
        event.listen(dbm.engine, "before_cursor_execute", on)
        try:
            rem._remediate(db, user)
        finally:
            event.remove(dbm.engine, "before_cursor_execute", on)
        db.commit()
    assert order[0].startswith("UPDATE portal_users")
    assert _given(uid) == [("remediation-spotting-phishing", m.REASON_FAILURE)]
