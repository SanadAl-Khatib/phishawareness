"""
Encryption-at-rest tests: the pure encrypt/decrypt helpers, and an ORM-level
round trip proving Tenant's secret columns transparently encrypt on write
and decrypt on read through EncryptedSecret.
"""
import os

os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

import app.db.base as base

base.engine = create_engine(
    "sqlite://", connect_args={"check_same_thread": False},
    poolclass=StaticPool, future=True)
base.SessionLocal.configure(bind=base.engine)

from app import crypto  # noqa: E402
from app.db import models as m  # noqa: E402
from app.db.base import init_db  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _db():
    init_db()


def test_encrypt_decrypt_round_trip():
    ct = crypto.encrypt("super-secret-value")
    assert ct != "super-secret-value"
    assert crypto.looks_encrypted(ct)
    assert crypto.decrypt(ct) == "super-secret-value"


def test_encrypt_always_encrypts():
    ct = crypto.encrypt("a-value")
    assert crypto.decrypt(crypto.encrypt(ct)) == ct     # a text like any other (N3770)


def test_decrypt_passes_through_legacy_plaintext():
    """A value from before this column was migrated to EncryptedSecret must
    keep working (returned as-is) rather than raising."""
    assert crypto.decrypt("plain-old-secret") == "plain-old-secret"


def test_none_and_empty_pass_through():
    assert crypto.encrypt(None) is None
    assert crypto.encrypt("") == ""
    assert crypto.decrypt(None) is None
    assert crypto.decrypt("") == ""


def test_decrypt_tampered_token_raises():
    ct = crypto.encrypt("value")
    tampered = ct[:-4] + "abcd"  # corrupt the trailing HMAC/ciphertext bytes
    with pytest.raises(crypto.CryptoError):
        crypto.decrypt(tampered)


def test_tenant_secret_columns_round_trip_through_orm():
    """The whole point: application code (api/manage/, gophish_sync.py,
    etc.) reads/writes plain strings on Tenant.*, never touching crypto.py
    directly - only the raw DB row should ever contain ciphertext."""
    s = base.SessionLocal()
    try:
        t = m.Tenant(
            name="Crypto Test Co",
            webhook_secret="wh-abc123",
            ingest_token="ing-def456",
            gophish_api_key="gp-key-789",
            entra_client_secret="entra-secret",
            ldap_bind_password="ldap-pw",
        )
        s.add(t)
        s.commit()
        tid = t.id
    finally:
        s.close()

    # A textual query (not bound to the typed Column objects) bypasses
    # EncryptedSecret.process_result_value entirely, so this sees exactly
    # the bytes actually stored on disk - querying through the mapped Table
    # or ORM would decrypt transparently even here, which isn't the point.
    with base.engine.connect() as conn:
        raw = conn.execute(
            text("SELECT webhook_secret, gophish_api_key FROM tenants WHERE id = :id"),
            {"id": tid}).fetchone()
    assert raw.webhook_secret != "wh-abc123"
    assert raw.webhook_secret.startswith("gAAAAA")
    assert raw.gophish_api_key.startswith("gAAAAA")

    # a fresh session/query decrypts transparently back to plaintext
    s2 = base.SessionLocal()
    try:
        t2 = s2.query(m.Tenant).filter_by(id=tid).first()
        assert t2.webhook_secret == "wh-abc123"
        assert t2.ingest_token == "ing-def456"
        assert t2.gophish_api_key == "gp-key-789"
        assert t2.entra_client_secret == "entra-secret"
        assert t2.ldap_bind_password == "ldap-pw"
    finally:
        s2.close()


# --- key rotation (audit H16) ----------------------------------------------
from cryptography.fernet import Fernet  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.config import settings  # noqa: E402


def _raw(tid):
    with base.engine.connect() as c:
        return c.execute(text("SELECT gophish_api_key, webhook_secret FROM tenants "
                              "WHERE id = :id"), {"id": tid}).one()


def test_a_rotated_key_still_reads_secrets_saved_under_the_old_one(monkeypatch):
    old, new = settings.ENCRYPTION_KEY, Fernet.generate_key().decode()
    with Session(base.engine) as s:
        t = m.Tenant(name="Rotating", gophish_api_key="gp-old-key", webhook_secret="wh-old")
        s.add(t)
        s.commit()
        tid = t.id
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", new)
    with Session(base.engine) as s, pytest.raises(crypto.CryptoError):
        _ = s.get(m.Tenant, tid).gophish_api_key        # old key forgotten: unreadable
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", old)
    with Session(base.engine) as s:
        t = s.get(m.Tenant, tid)
        assert (t.gophish_api_key, t.webhook_secret) == ("gp-old-key", "wh-old")
        t.webhook_secret = "wh-new"                     # new writes use the new key
        s.commit()
    assert Fernet(new.encode()).decrypt(_raw(tid).webhook_secret.encode()) == b"wh-new"
    with Session(base.engine) as s:                     # keep the next tests' keys apart
        s.delete(s.get(m.Tenant, tid))
        s.commit()


def test_reencrypting_moves_every_secret_to_the_current_key(monkeypatch):
    old, new = settings.ENCRYPTION_KEY, Fernet.generate_key().decode()
    with Session(base.engine) as s:
        t = m.Tenant(name="Re-keyed", gophish_api_key="gp-key", ldap_bind_password="ldap-pw")
        s.add(t)
        s.commit()
        tid = t.id
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", new)
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", old)
    with base.engine.begin() as c:
        assert crypto.reencrypt_all(c) >= 2
    with base.engine.begin() as c:
        assert crypto.reencrypt_all(c) == 0             # nothing left under an old key
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", "")
    with Session(base.engine) as s:
        t = s.get(m.Tenant, tid)
        assert (t.gophish_api_key, t.ldap_bind_password) == ("gp-key", "ldap-pw")


def test_reencrypting_refuses_a_secret_no_configured_key_opens(monkeypatch):
    stranger = Fernet(Fernet.generate_key()).encrypt(b"lost").decode()
    with Session(base.engine) as s:
        t = m.Tenant(name="Unknown key", gophish_api_key="gp-fine")
        s.add(t)
        s.commit()
        tid = t.id
    before = _raw(tid)
    with base.engine.begin() as c:
        c.execute(text("UPDATE tenants SET webhook_secret = :v WHERE id = :id"),
                  {"v": stranger, "id": tid})
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", settings.ENCRYPTION_KEY)
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", Fernet.generate_key().decode())
    with pytest.raises(crypto.CryptoError, match="tenants.webhook_secret"):
        with base.engine.begin() as c:
            crypto.reencrypt_all(c)
    assert _raw(tid).gophish_api_key == before.gophish_api_key     # rolled back
    with base.engine.begin() as c:
        c.execute(text("DELETE FROM tenants WHERE id = :id"), {"id": tid})


def test_a_malformed_old_key_is_reported_clearly(monkeypatch):
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", "not-a-fernet-key")
    with pytest.raises(crypto.CryptoError, match="ENCRYPTION_OLD_KEYS"):
        crypto.encrypt("x")


def test_the_rotation_script_rekeys_a_database(tmp_path):
    import subprocess
    import sys
    from pathlib import Path
    backend = Path(__file__).resolve().parents[2]
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    url = f"sqlite:///{(tmp_path / 'rekey.db').as_posix()}"
    eng = create_engine(url, future=True)
    base.Base.metadata.create_all(eng)
    with eng.begin() as c:
        c.execute(text("INSERT INTO tenants (id, name, created_at, gophish_api_key) "
                       "VALUES ('t1', 'T', '2026-01-01 00:00:00', :k)"),
                  {"k": Fernet(old.encode()).encrypt(b"gp-secret").decode()})
    env = {**os.environ, "DATABASE_URL": url, "ENCRYPTION_KEY": new,
           "ENCRYPTION_OLD_KEYS": old}
    run = subprocess.run([sys.executable, "scripts/rotate_encryption_key.py"], cwd=backend,
                         env=env, capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    assert "re-encrypted 1 stored secret" in run.stdout
    with eng.connect() as c:
        stored = c.execute(text("SELECT gophish_api_key FROM tenants")).scalar()
    assert Fernet(new.encode()).decrypt(stored.encode()) == b"gp-secret"


# --- review follow-ups -------------------------------------------------------
def test_a_value_that_only_looks_encrypted_is_still_encrypted(monkeypatch):
    planted = "gAAAAAthis-is-not-a-token"          # typed by a tenant admin
    with Session(base.engine) as s:
        t = m.Tenant(name="Planted", gophish_api_key=planted)
        s.add(t)
        s.commit()
        tid = t.id
    assert _raw(tid).gophish_api_key != planted     # stored encrypted
    with Session(base.engine) as s:
        assert s.get(m.Tenant, tid).gophish_api_key == planted     # and reads back
    assert crypto.decrypt(crypto.encrypt(planted)) == planted
    with base.engine.begin() as c:
        c.execute(text("DELETE FROM tenants WHERE id = :id"), {"id": tid})


def test_rotation_never_restores_a_secret_replaced_meanwhile(tmp_path, monkeypatch):
    eng = create_engine(f"sqlite:///{(tmp_path / 'race.db').as_posix()}", future=True)
    base.Base.metadata.create_all(eng)
    with Session(eng) as s:
        s.add(m.Tenant(id="t1", name="Racing", gophish_api_key="leaked-key"))
        s.commit()
    old, new = settings.ENCRYPTION_KEY, Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", new)
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", old)
    real = crypto._fernet

    class Racing:
        """An admin replaces the leaked key while the rotation runs."""
        def __init__(self):
            self.f = real()

        def rotate(self, token):
            with Session(eng) as s2:
                s2.get(m.Tenant, "t1").gophish_api_key = "fresh-key"
                s2.commit()
            return self.f.rotate(token)

        def __getattr__(self, name):
            return getattr(self.f, name)
    monkeypatch.setattr(crypto, "_fernet", Racing)
    with eng.begin() as c:
        crypto.reencrypt_all(c)
    monkeypatch.setattr(crypto, "_fernet", real)
    with Session(eng) as s:
        assert s.get(m.Tenant, "t1").gophish_api_key == "fresh-key"
