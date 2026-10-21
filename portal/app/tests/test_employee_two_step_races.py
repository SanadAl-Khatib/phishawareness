"""Phase 6c step 3: an employee's unfinished sign-in at the same moment - the
two sign-in cases of the backend's app/tests/mfa_cases.py (SIGN_INS_AT_ONCE),
on the portal's own SQLite FILE (file_db: one connection per session, real
locks). Nothing of app/sessions.py is replaced: only a pause is added between
checking the sign-in and ending it.
"""
import threading
import time
import uuid
from datetime import datetime, timezone

import pytest

import app.db as dbm
from app import models as m
from app import sessions

pytestmark = pytest.mark.usefixtures("file_db")


def _at_once(*calls):
    """Each `call(session)` at the same moment, in a request of its own: what
    it returned, or "Ended:<code>", in the order given."""
    start, out = threading.Barrier(len(calls)), {}

    def one(n, call):
        with dbm.SessionLocal() as s:
            start.wait(10)
            try:
                out[n] = call(s)
            except sessions.Ended as ended:
                out[n] = f"Ended:{ended.code}"
            except Exception as exc:          # raised again below, on the test's thread
                out[n] = exc
            s.commit()
    threads = [threading.Thread(target=one, args=item) for item in enumerate(calls)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    for answer in out.values():
        if isinstance(answer, Exception):
            raise answer
    return [out[n] for n in range(len(calls))]


def _unfinished():
    """An employee and an unfinished sign-in of theirs: (user id, its id)."""
    with dbm.SessionLocal() as s:
        u = m.PortalUser(email=f"p{uuid.uuid4().hex[:12]}@acme.test", full_name="Pat P",
                         password_hash="x", confirmed_at=datetime.now(timezone.utc))
        s.add(u)
        s.flush()
        _, row = sessions.issue(s, sessions.EMPLOYEE, u.id, stage=sessions.PENDING)
        s.commit()
        return u.id, row.id


def test_of_two_completions_of_one_sign_in_exactly_one_gets_a_session(monkeypatch):
    """A double submit of the right code must not start two sessions, the
    second ending the first as "signed in elsewhere"."""
    user_id, pending = _unfinished()
    real = sessions.issue

    def slow(*args, **kwargs):          # between checking the sign-in and ending it
        time.sleep(0.2)
        return real(*args, **kwargs)
    monkeypatch.setattr(sessions, "issue", slow)
    answers = _at_once(*[lambda s: sessions.promote(s, pending)[1].id] * 2)
    assert sorted(a if a.startswith("Ended") else "session" for a in answers) == [
        "Ended:completed", "session"]
    with dbm.SessionLocal() as s:
        active = s.query(m.PortalSession).filter_by(subject=user_id, stage=sessions.ACTIVE).all()
        assert [row.revoked_at for row in active] == [None]


def test_a_burst_of_wrong_codes_on_one_sign_in_counts_its_tries_and_no_more():
    _, pending = _unfinished()
    answers = _at_once(*[lambda s: sessions.miss(s, pending, 5)] * 8)
    assert sorted(answers) == [False] * 4 + [True] * 4
    with dbm.SessionLocal() as s:
        row = s.get(m.PortalSession, pending)
        assert (row.mfa_failures, row.revoked_reason) == (5, sessions.TOO_MANY_CODES)
