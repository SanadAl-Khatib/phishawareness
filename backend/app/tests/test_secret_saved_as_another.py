"""A stored secret's own text, saved as another secret, stays a text (the final security review, critic-1;
design call N3770). Someone who holds a copy of the database has the encrypted values, not the key. The model
used to store a value that opened under this server's key as it was given - "already encrypted" -, so an
organisation's administrator could save another organisation's encrypted value as their own GoPhish API key:
the server opened it at the next read and sent it, in clear, to the GoPhish the same administrator named.

What the application saves is always encrypted now; only what reads the stored values themselves - the
migration of the first secret columns, the portal's step at its start - asks whether one is encrypted
already."""
from __future__ import annotations

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import text

import app.db.base as base
from app import crypto
from app.config import settings
from app.db import models as m
from app.integrations import outbound
from app.main import app
from app.tests.accounts import headers_for

VICTIMS = "Victims-LDAP-Passw0rd!"


def _columns():
    """Every column that holds a secret, the Claude key's own type among them."""
    return [c for table in base.Base.metadata.sorted_tables for c in table.columns
            if isinstance(c.type, crypto.EncryptedSecret)]


@pytest.fixture
def two(fresh_db, monkeypatch):
    """Two organisations of one install: the first with its LDAP password saved, the second with nothing.
    Gives (what the database holds of the first one's password, the second one's id)."""
    monkeypatch.setattr(settings, "INTEGRATION_HOST_ALLOWLIST", "mine.test")
    with base.SessionLocal() as s:
        victim = m.Tenant(name="Victim", ldap_bind_password=VICTIMS)
        other = m.Tenant(name="Other")
        s.add_all([victim, other])
        s.commit()
        ids = victim.id, other.id
    with fresh_db.connect() as c:
        stored = c.execute(text("SELECT ldap_bind_password FROM tenants WHERE id = :i"),
                           {"i": ids[0]}).scalar()
    assert crypto.decrypt(stored) == VICTIMS                # what the probe's thief copied
    return stored, ids[1]


def _saved(eng, tid):
    with eng.connect() as c:
        return c.execute(text("SELECT gophish_api_key FROM tenants WHERE id = :i"), {"i": tid}).scalar()


def _read(tid):
    with base.SessionLocal() as s:
        return s.query(m.Tenant.gophish_api_key).filter_by(id=tid).scalar()


def test_another_organisations_stored_secret_is_never_opened_for_its_thief(two, fresh_db, monkeypatch):
    stolen, tid = two
    sent = []

    def asked(req, timeout, verify):
        sent.append(req.get_header("Authorization"))
        raise TimeoutError("timed out")
    monkeypatch.setattr(outbound, "open_url", asked)
    client = TestClient(app)
    r = client.post(f"/api/v1/tenants/{tid}/manage/integration/gophish/config",
                    headers=headers_for(client, tid),
                    json={"base_url": "https://mine.test", "api_key": stolen})
    assert r.status_code == 200, r.text
    assert sent == [f"Bearer {stolen}"]         # the text they typed; it was "Bearer Victims-LDAP-Passw0rd!"
    assert _saved(fresh_db, tid) != stolen and crypto.decrypt(_saved(fresh_db, tid)) == stolen
    assert _read(tid) == stolen


@pytest.mark.parametrize("column", _columns(), ids=str)
def test_every_secret_column_encrypts_what_it_is_given(column):
    """Also a value under a key of ENCRYPTION_OLD_KEYS, which opens as well."""
    stored = crypto.encrypt(VICTIMS)
    kept = column.type.process_bind_param(stored, None)
    assert kept != stored and crypto.decrypt(kept) == stored


def test_a_value_under_an_old_key_is_a_text_too(monkeypatch):
    old = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", old)
    stored = Fernet(old.encode()).encrypt(VICTIMS.encode()).decode()
    assert crypto.decrypt(stored) == VICTIMS
    assert crypto.decrypt(crypto.encrypt(stored)) == stored


def test_a_key_rotation_keeps_it_a_text(two, fresh_db, monkeypatch):
    """The rotation opens what is stored once, never what is inside: the text the thief typed, under the new
    key - and the first organisation's password is its password still."""
    stolen, tid = two
    with base.SessionLocal() as s:
        s.get(m.Tenant, tid).gophish_api_key = stolen
        s.commit()
    old, new = settings.ENCRYPTION_KEY, Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", new)
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", old)
    with fresh_db.begin() as c:
        assert crypto.reencrypt_all(c) == 2
        assert crypto.reencrypt_all(c) == 0 and crypto.unreadable(c) == []
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", "")
    assert _read(tid) == stolen
    with base.SessionLocal() as s:
        assert s.query(m.Tenant.ldap_bind_password).filter_by(name="Victim").scalar() == VICTIMS


def test_only_a_stored_value_may_be_encrypted_already():
    """crypto.encrypt_stored, for what reads the stored values themselves: one of this server's own is left, a
    text of before the columns were encrypted is encrypted - one that only begins like an encrypted one
    too."""
    own = crypto.encrypt("a-value")
    assert crypto.encrypt_stored(own) == own
    for plain in ("plain-old-secret", "gAAAAAthis-is-not-a-token"):
        kept = crypto.encrypt_stored(plain)
        assert kept != plain and crypto.decrypt(kept) == plain
    assert crypto.encrypt_stored(None) is None and crypto.encrypt_stored("") == ""
