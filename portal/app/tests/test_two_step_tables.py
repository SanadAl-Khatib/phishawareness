"""Phase 6c step 2: the portal's two-step tables - portal_user_totp,
portal_recovery_codes, portal_audit_log - as the portal's own code needs them
(what app/accounts/mfa.py does with them is test_portal_mfa.py's).
"""
from datetime import datetime, timezone

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

import app.db as dbm
from app import crypto
from app import models as m
from app.accounts import mfa, totp
from app.config import settings

T = datetime(2026, 10, 21, 9, 0, 15, tzinfo=timezone.utc)


def _employee(s, email):
    u = m.PortalUser(email=email, full_name="Pat P", password_hash="x", confirmed_at=T)
    s.add(u)
    s.commit()
    return u.id


def _set_up(s, user_id, session="s-enrol"):
    secret = mfa.begin(s, user_id, session)
    mfa.confirm(s, user_id, session, totp.code_at(secret, totp.step_at(T.timestamp())), now=T)
    s.commit()
    return secret


def _count(c, table, user_id):
    return c.execute(text(f"SELECT count(*) FROM {table} WHERE user_id = :u"), {"u": user_id}).scalar()


def test_an_employees_authenticator_and_codes_go_with_the_account_and_the_record_stays():
    with dbm.SessionLocal() as s:
        alice, bob = _employee(s, "alice@acme.test"), _employee(s, "bob@acme.test")
        _set_up(s, alice)
        _set_up(s, bob)
        s.add(m.PortalAuditLog(action="reset_two_step", subject_id=alice,
                               subject_email="alice@acme.test", detail={"by": "admin"}))
        s.commit()
        s.delete(s.get(m.PortalUser, alice))
        s.commit()
    with dbm.engine.connect() as c:
        assert _count(c, "portal_user_totp", alice) == 0
        assert _count(c, "portal_recovery_codes", alice) == 0
        assert _count(c, "portal_user_totp", bob) == 1
        assert _count(c, "portal_recovery_codes", bob) == 10
        kept = c.execute(text("SELECT subject_id, subject_email, detail FROM portal_audit_log")).one()
    assert kept[0] == alice and kept[1] == "alice@acme.test" and "admin" in kept[2]


def test_a_portal_db_from_before_6c_gains_the_sign_ins_try_count(tmp_path, monkeypatch):
    """portal_sessions as the 6a-2 build made it has no mfa_failures: the next
    start adds it (db._patch_schema), every earlier row at 0 - and a second
    start changes nothing."""
    from sqlalchemy import create_engine
    url = f"sqlite:///{(tmp_path / 'old.db').as_posix()}"
    old = create_engine(url, future=True)
    with old.begin() as c:
        c.exec_driver_sql("CREATE TABLE settings (id TEXT PRIMARY KEY, pa_service_token TEXT)")
        c.exec_driver_sql("CREATE TABLE portal_sessions (id VARCHAR(36) PRIMARY KEY, "
                          "kind VARCHAR(20), subject VARCHAR(64), stage VARCHAR(20))")
        c.exec_driver_sql("INSERT INTO portal_sessions VALUES ('s1', 'employee', 'u1', 'active')")
    monkeypatch.setattr(dbm, "engine", old)
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    dbm._patch_schema()
    dbm._patch_schema()
    with old.connect() as c:
        assert c.exec_driver_sql("SELECT mfa_failures FROM portal_sessions").scalar() == 0
        c.exec_driver_sql("INSERT INTO portal_sessions (id, kind, subject, stage) "
                          "VALUES ('s2', 'employee', 'u1', 'pending')")
        assert c.exec_driver_sql(
            "SELECT mfa_failures FROM portal_sessions WHERE id = 's2'").scalar() == 0


def test_one_authenticator_row_per_employee():
    with dbm.SessionLocal() as s:
        alice = _employee(s, "alice@acme.test")
        s.add_all([m.PortalUserTotp(user_id=alice), m.PortalUserTotp(user_id=alice)])
        with pytest.raises(IntegrityError):
            s.commit()


def test_a_recovery_code_is_kept_once_per_employee():
    """(employee, hash) is unique - "one conditional UPDATE marks it used"
    relies on there being one row to mark."""
    with dbm.SessionLocal() as s:
        alice, bob = _employee(s, "alice@acme.test"), _employee(s, "bob@acme.test")
        s.add_all([m.PortalRecoveryCode(user_id=alice, code_hash="a" * 64),
                   m.PortalRecoveryCode(user_id=bob, code_hash="a" * 64)])
        s.commit()                                   # another employee's: fine
        s.add(m.PortalRecoveryCode(user_id=alice, code_hash="a" * 64))
        with pytest.raises(IntegrityError):
            s.commit()


def test_the_authenticator_secrets_are_stored_encrypted():
    with dbm.SessionLocal() as s:
        alice = _employee(s, "alice@acme.test")
        secret = _set_up(s, alice)
        waiting = mfa.begin(s, alice, "s-replace", replace=True)
        s.commit()
    with dbm.engine.connect() as c:
        stored, pending = c.execute(text(
            "SELECT secret, pending_secret FROM portal_user_totp WHERE user_id = :u"), {"u": alice}).one()
    for raw, clear in ((stored, secret), (pending, waiting)):
        assert crypto.looks_encrypted(raw) and clear not in raw
        assert Fernet(settings.ENCRYPTION_KEY.encode()).decrypt(raw.encode()).decode() == clear


def test_a_key_rotation_moves_both_of_an_employees_secrets(monkeypatch):
    """Two secret columns in one row: each is moved, by itself."""
    with dbm.SessionLocal() as s:
        alice = _employee(s, "alice@acme.test")
        secret = _set_up(s, alice)
        waiting = mfa.begin(s, alice, "s-replace", replace=True)
        s.commit()
    old, new = settings.ENCRYPTION_KEY, Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", new)
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", old)
    with dbm.SessionLocal() as s:
        assert crypto.reencrypt_all(s) == 2
        assert crypto.unreadable(s) == []
        s.commit()
    with dbm.engine.connect() as c:
        stored, pending = c.execute(text(
            "SELECT secret, pending_secret FROM portal_user_totp WHERE user_id = :u"), {"u": alice}).one()
    assert Fernet(new.encode()).decrypt(stored.encode()).decode() == secret
    assert Fernet(new.encode()).decrypt(pending.encode()).decode() == waiting
