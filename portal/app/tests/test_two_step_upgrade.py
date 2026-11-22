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


def _columns(eng):
    return {col["name"] for col in inspect(eng).get_columns("portal_sessions")}


SIX_C_TABLES = ("portal_user_totp", "portal_recovery_codes", "portal_audit_log")
# portal_sessions as the last build before 6c made it (950fa36: the 6a-2 table
# plus pa_base_url, review SEC-L2), written out by hand: no mfa_failures - 6c
# adds it (db._patch_schema)
PRE_6C_SESSIONS = (
    "CREATE TABLE portal_sessions (id VARCHAR(36) NOT NULL, kind VARCHAR(20) NOT NULL, "
    "subject VARCHAR(64) NOT NULL, stage VARCHAR(20) NOT NULL, token_hash VARCHAR(64) NOT NULL, "
    "created_at DATETIME NOT NULL, last_seen_at DATETIME NOT NULL, expires_at DATETIME NOT NULL, "
    "ip VARCHAR(45), ua VARCHAR(300), ua_family VARCHAR(60), ip_prefix VARCHAR(50), "
    "revoked_at DATETIME, revoked_reason VARCHAR(30), replaced_by VARCHAR(36), "
    "email VARCHAR(200), role VARCHAR(30), tenant_id VARCHAR(36), backend_token TEXT, "
    "backend_checked_at DATETIME, pa_base_url VARCHAR(500), PRIMARY KEY (id))",
    "CREATE UNIQUE INDEX uq_portal_sessions_token_hash ON portal_sessions (token_hash)",
    "CREATE INDEX ix_portal_sessions_kind_subject ON portal_sessions (kind, subject)",
    "CREATE UNIQUE INDEX uq_portal_sessions_one_active ON portal_sessions (kind, subject) "
    "WHERE stage = 'active' AND revoked_at IS NULL",
)


def _older_portal(tmp_path, monkeypatch, name="old.db"):
    """A portal.db as the last build before 6c left it: no 6c tables, and
    portal_sessions without the mfa_failures column; every other table as
    today's models make it (6c changed none of them). Review PY8: this used to
    be today's schema minus the three tables - its portal_sessions already had
    mfa_failures, so an upgrade that needed the column before _patch_schema
    adds it passed here and would stop a real portal's first start."""
    url = f"sqlite:///{(tmp_path / name).as_posix()}"
    eng = create_engine(url, future=True)
    Base.metadata.create_all(eng, tables=[t for t in Base.metadata.sorted_tables
                                          if t.name not in ("portal_sessions", *SIX_C_TABLES)])
    with eng.begin() as c:
        for ddl in PRE_6C_SESSIONS:
            c.exec_driver_sql(ddl)
        _session(c, "e1", "employee", "u1")
        _session(c, "a1", "admin", "pa-boss")
        _session(c, "e0", "employee", "u0")                    # ended before: keeps its reason
        c.execute(text("UPDATE portal_sessions SET revoked_at = :at, revoked_reason = 'signed_out' "
                       "WHERE id = 'e0'"), {"at": NOW.isoformat()})
    monkeypatch.setattr(dbm, "engine", eng)
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    return eng


def test_the_first_start_with_two_step_ends_every_employee_session_once(tmp_path, monkeypatch):
    """On portal_sessions as it really was (review PY8): the employees'
    running sessions end once, the administrators' stay, an ended one keeps
    its reason - and the sign-in's try count is added, every earlier row at 0."""
    eng = _older_portal(tmp_path, monkeypatch)
    assert "mfa_failures" not in _columns(eng)
    dbm.init_db()
    assert _ended(eng) == {"e1": sessions.TWO_STEP_REQUIRED, "a1": None, "e0": "signed_out"}
    assert all(inspect(eng).has_table(t) for t in SIX_C_TABLES)
    with eng.connect() as c:
        tries = dict(c.execute(text("SELECT id, mfa_failures FROM portal_sessions")).all())
    assert tries == {"e1": 0, "a1": 0, "e0": 0}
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
    assert "mfa_failures" not in _columns(eng)
    monkeypatch.setattr(Base.metadata, "create_all", real)
    dbm.init_db()
    assert inspect(eng).has_table("portal_user_totp")
    assert "mfa_failures" in _columns(eng)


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
