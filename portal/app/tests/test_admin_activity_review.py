"""The review state on the administrators' Activity list (Phase 7a; design calls N20, N43-N45
and the user's Gate 1 answers Q2, Q4 (a) - the backend's "To review" list, for the
portal's employees).

* GET /api/portal/admin/activity/review: the sign-in events the watch put on the list
  (listed_at) - the open ones, or (state=reviewed) those reviewed - of the last 90 days,
  newest first, at most 100: the employee's address, what happened, `high` for Q2's
  kinds, browser, network, when, how many, and the review (by whom, when, the note).
  The existing GET /activity (the audit log) is left as it is.
* POST .../{id}/reviewed {note?}: off the open list, by whom and when - once (one
  atomic UPDATE: two administrators at once, one wins); on the portal's audit log.
  Anything else - unknown, not listed, reviewed already - the same 404.
* Organisation administrators only (an operator: 403), as the Activity list.
"""
import uuid
from datetime import datetime, timedelta, timezone

import pytest

import app.db as dbm
from app import models as m
from app import security
from app.tests import test_employee_sign_in_watch as w
from app.tests.accounts import admin_sign_in, make_employee

REVIEW = "/api/portal/admin/activity/review"
NOT_FOUND = "No such entry waits for your review."
mail_env = w.mail_env


def _now():
    return datetime.now(timezone.utc)


def _event(user_id, kind, *, listed=True, age=timedelta(0), reviewed=False) -> str:
    at = _now() - age
    with dbm.SessionLocal() as db:
        row = m.PortalSignInEvent(user_id=user_id, kind=kind, created_at=at, listed_at=at if listed else None,
                                  ua_family="Chrome on Windows", ip_prefix="203.0.113.0/24", count=1,
                                  reviewed_at=at if reviewed else None,
                                  reviewed_by="earlier@acme.test" if reviewed else None)
        db.add(row)
        db.commit()
        return row.id


def _admin(fake_pa, email="boss@acme.test", role="org_admin"):
    fake_pa.roles[email] = role
    browser = w._browser()
    admin_sign_in(browser, email)
    return browser


def _reviewed(browser, entry_id, note=None):
    body = {} if note is None else {"note": note}
    return browser.post(f"{REVIEW}/{entry_id}/reviewed", json=body,
                        headers={security.CSRF_HEADER: browser.cookies.get(security.ADMIN_CSRF_COOKIE)})


@pytest.fixture
def ann(fake_pa):
    return make_employee(fake_pa, "ann@acme.test")


def test_the_open_entries_are_the_listed_ones_newest_first(fake_pa, ann):
    older = _event(ann, "tries_used_up", age=timedelta(hours=2))
    newer = _event(ann, "copied_device", age=timedelta(hours=1))
    _event(ann, "new_device", listed=False)                      # told, but not on the list
    _event(ann, "unfinished", reviewed=True)                     # reviewed already
    _event(ann, "code_lock", age=timedelta(days=91))             # too old
    r = _admin(fake_pa).get(REVIEW)
    assert r.status_code == 200
    entries = r.json()["entries"]
    assert [e["id"] for e in entries] == [newer, older]
    first = entries[0]
    shown = tuple(first[key] for key in ("account", "kind", "high", "browser", "network", "count"))
    assert shown == ("ann@acme.test", "copied_device", True, "Chrome on Windows", "203.0.113.0/24", 1)
    assert (first["reviewed_at"], first["reviewed_by"], first["note"]) == (None, None, None)
    assert entries[1]["high"] is False                            # too many codes: listed, not high


def test_reviewing_takes_it_off_the_open_list_once_and_is_on_the_record(fake_pa, ann):
    entry = _event(ann, "different_browser")
    boss = _admin(fake_pa)
    r = _reviewed(boss, entry, "  asked her - it was her new laptop  ")
    assert (r.status_code, r.json()) == (200, {"status": "reviewed"})
    assert boss.get(REVIEW).json()["entries"] == []
    [done] = boss.get(f"{REVIEW}?state=reviewed").json()["entries"]
    assert (done["id"], done["reviewed_by"], done["note"]) == (entry, "boss@acme.test",
                                                              "asked her - it was her new laptop")
    assert done["reviewed_at"] is not None
    with dbm.SessionLocal() as db:
        [record] = db.query(m.PortalAuditLog).filter_by(action="sign_in_reviewed").all()
        assert (record.actor_email, record.subject_id, record.subject_email) == (
            "boss@acme.test", ann, "ann@acme.test")
        assert record.detail == {"kind": "different_browser", "note": True}
    again = _reviewed(boss, entry)
    assert (again.status_code, again.json()["detail"]) == (404, NOT_FOUND)


def test_an_empty_note_is_no_note(fake_pa, ann):
    entry = _event(ann, "code_lock")
    boss = _admin(fake_pa)
    assert _reviewed(boss, entry, "   ").status_code == 200
    [done] = boss.get(f"{REVIEW}?state=reviewed").json()["entries"]
    assert done["note"] is None
    with dbm.SessionLocal() as db:
        assert db.query(m.PortalAuditLog).filter_by(action="sign_in_reviewed").one().detail["note"] is False


def test_a_note_is_at_most_500_characters(fake_pa, ann):
    entry = _event(ann, "code_lock")
    assert _reviewed(_admin(fake_pa), entry, "x" * 501).status_code == 422


def test_anything_else_is_the_same_404(fake_pa, ann):
    boss = _admin(fake_pa)
    for entry in (_event(ann, "new_device", listed=False), _event(ann, "code_lock", reviewed=True),
                  str(uuid.uuid4())):
        r = _reviewed(boss, entry)
        assert (r.status_code, r.json()["detail"]) == (404, NOT_FOUND)


def test_operators_may_not(fake_pa, ann):
    entry = _event(ann, "code_lock")
    operator = _admin(fake_pa, "ops@acme.test", role="operator")
    assert operator.get(REVIEW).status_code == 403
    assert _reviewed(operator, entry).status_code == 403
    with dbm.SessionLocal() as db:
        assert db.get(m.PortalSignInEvent, entry).reviewed_at is None


def test_an_employee_may_not(fake_pa, ann):
    browser = w._browser()
    w._sign_in(browser, "ann@acme.test")
    assert browser.get(REVIEW).status_code == 401


def test_the_state_must_be_open_or_reviewed(fake_pa):
    assert _admin(fake_pa).get(f"{REVIEW}?state=all").status_code == 422


def test_reviewing_needs_the_csrf_value(fake_pa, ann):
    entry = _event(ann, "code_lock")
    boss = _admin(fake_pa)
    assert boss.post(f"{REVIEW}/{entry}/reviewed", json={}).status_code == 403
    with dbm.SessionLocal() as db:
        assert db.get(m.PortalSignInEvent, entry).reviewed_at is None
