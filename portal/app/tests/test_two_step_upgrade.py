"""Phase 6c step 6 (6c Gate 1 Q3: YES): at the first start with two-step
sign-in, every running employee session ends once (`two_step_required`), so
every employee meets the set-up at their next sign-in - not up to 8 hours
later. "First start" = the portal_user_totp table is not there yet; the
sessions end BEFORE the new tables are made, so a start that fails in
between simply does it again. Administrators' sessions are left alone (their
second step is PhishAwareness's).
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, inspect, text

import app.db as dbm
from app import sessions
from app.config import settings
from app.db import Base
from app.tests.accounts import make_employee
from app.tests.conftest import auth

NOW = datetime.now(timezone.utc)


def _session(c, sid, kind, subject):
    c.execute(text(
        "INSERT INTO portal_sessions (id, kind, subject, stage, token_hash, created_at, "
        "last_seen_at, expires_at) VALUES (:id, :kind, :subject, 'active', :hash, :at, :at, :end)"),
        {"id": sid, "kind": kind, "subject": subject, "hash": f"h-{sid}",
         "at": NOW.isoformat(), "end": (NOW + timedelta(hours=8)).isoformat()})


def _ended(eng):
    with eng.connect() as c:
        return dict(c.execute(text("SELECT id, revoked_reason FROM portal_sessions")).all())


def _older_portal(tmp_path, monkeypatch, name="old.db"):
    """A portal.db as the 6c step-3 build left it, minus the 6c tables."""
    url = f"sqlite:///{(tmp_path / name).as_posix()}"
    eng = create_engine(url, future=True)
    Base.metadata.create_all(eng)
    with eng.begin() as c:
        for t in ("portal_user_totp", "portal_recovery_codes", "portal_audit_log"):
            c.execute(text(f"DROP TABLE {t}"))
        _session(c, "e1", "employee", "u1")
        _session(c, "a1", "admin", "pa-boss")
        _session(c, "e0", "employee", "u0")                    # ended before: keeps its reason
        c.execute(text("UPDATE portal_sessions SET revoked_at = :at, revoked_reason = 'signed_out' "
                       "WHERE id = 'e0'"), {"at": NOW.isoformat()})
    monkeypatch.setattr(dbm, "engine", eng)
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    return eng


def test_the_first_start_with_two_step_ends_every_employee_session_once(tmp_path, monkeypatch):
    eng = _older_portal(tmp_path, monkeypatch)
    dbm.init_db()
    assert _ended(eng) == {"e1": sessions.TWO_STEP_REQUIRED, "a1": None, "e0": "signed_out"}
    assert inspect(eng).has_table("portal_user_totp")
    with eng.begin() as c:
        _session(c, "e2", "employee", "u2")                    # signed in after the upgrade
    dbm.init_db()                                               # the next start
    assert _ended(eng)["e2"] is None


def test_a_start_that_failed_after_ending_them_does_it_again(tmp_path, monkeypatch):
    eng = _older_portal(tmp_path, monkeypatch)
    real = Base.metadata.create_all

    def broken(*args, **kwargs):
        raise RuntimeError("the disk is full")
    monkeypatch.setattr(Base.metadata, "create_all", broken)
    try:
        dbm.init_db()
    except RuntimeError:
        pass
    assert _ended(eng)["e1"] == sessions.TWO_STEP_REQUIRED
    assert not inspect(eng).has_table("portal_user_totp")
    monkeypatch.setattr(Base.metadata, "create_all", real)
    dbm.init_db()
    assert inspect(eng).has_table("portal_user_totp")


def test_a_new_portal_has_nothing_to_end(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'new.db').as_posix()}"
    eng = create_engine(url, future=True)
    monkeypatch.setattr(dbm, "engine", eng)
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    dbm.init_db()
    assert inspect(eng).has_table("portal_user_totp") and _ended(eng) == {}


def test_an_employee_signed_out_by_the_upgrade_is_told_why(client, fake_pa):
    uid = make_employee(fake_pa, "ann@acme.test")
    with dbm.SessionLocal() as db:
        token, row = sessions.issue(db, sessions.EMPLOYEE, uid)
        sessions.revoke(db, row.id, sessions.TWO_STEP_REQUIRED)
        db.commit()
    r = client.get("/api/portal/me", headers=auth(token))
    assert (r.status_code, r.json()["code"]) == (401, "two_step_required")
    assert "two-step sign-in" in r.json()["detail"]
