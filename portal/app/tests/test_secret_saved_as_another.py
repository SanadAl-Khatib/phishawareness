"""A stored secret's own text, saved as another secret, stays a text (the final security review, critic-1;
design call N3770) - the portal's side; the backend's: backend/app/tests/test_secret_saved_as_another.py. The
model used to store a value that opened under this server's key as it was given, so an administrator who held
a copy of portal.db could save the portal's service token, or an employee's two-step key, as the ticket
webhook's header: the portal opened it and sent it, in clear, to the address the same administrator named.
What the application saves is always encrypted now; only the step at the start, which reads the stored values
themselves, asks whether one is encrypted already."""
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import text

import app.db as dbm
from app import crypto
from app import models as m
from app.config import settings
from app.db import Base

from .accounts import admin_sign_in
from .conftest import auth

TOKEN = "the-organisations-portal-service-token"


def _columns():
    return [c for table in Base.metadata.sorted_tables for c in table.columns
            if isinstance(c.type, crypto.EncryptedSecret)]


def _raw(column, table):
    with dbm.engine.connect() as c:
        return c.execute(text(f"SELECT {column} FROM {table} WHERE id = 'singleton'")).scalar()


@pytest.fixture
def stolen():
    """What portal.db holds of the portal's service token."""
    with dbm.SessionLocal() as db:
        db.get(m.Setting, "singleton").pa_service_token = TOKEN
        db.commit()
    stored = _raw("pa_service_token", "settings")
    assert crypto.decrypt(stored) == TOKEN
    return stored


def _header():
    with dbm.SessionLocal() as db:
        return db.query(m.TicketConfig.auth_header_value).filter_by(id="singleton").scalar()


def test_the_portals_own_token_is_never_opened_as_the_webhooks_header(client, fake_pa, stolen):
    tok = admin_sign_in(client, "a@acme.test")["session"]
    r = client.put("/api/portal/admin/ticket-config", headers=auth(tok), json={
        "enabled": True, "webhook_url": "https://mine.example/x", "auth_header_name": "X-A",
        "auth_header_value": stolen})
    assert r.status_code == 200, r.text
    assert _header() == stolen                      # what goes out: the text they typed, not the token
    assert _raw("auth_header_value", "ticket_config") != stolen


@pytest.mark.parametrize("column", _columns(), ids=str)
def test_every_secret_column_encrypts_what_it_is_given(column):
    stored = crypto.encrypt("an-employees-two-step-key")
    kept = column.type.process_bind_param(stored, None)
    assert kept != stored and crypto.decrypt(kept) == stored


def test_a_value_under_an_old_key_is_a_text_too(monkeypatch):
    old = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", old)
    stored = Fernet(old.encode()).encrypt(TOKEN.encode()).decode()
    assert crypto.decrypt(stored) == TOKEN
    assert crypto.decrypt(crypto.encrypt(stored)) == stored


def test_a_start_and_a_key_rotation_keep_it_a_text(stolen, monkeypatch):
    with dbm.SessionLocal() as db:
        db.get(m.TicketConfig, "singleton").auth_header_value = stolen
        db.commit()
        before = _raw("auth_header_value", "ticket_config")
        crypto.ensure_secrets_encrypted(db)                     # as main.py does at every start
        assert _raw("auth_header_value", "ticket_config") == before
        old, new = settings.ENCRYPTION_KEY, Fernet.generate_key().decode()
        monkeypatch.setattr(settings, "ENCRYPTION_KEY", new)
        monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", old)
        assert crypto.reencrypt_all(db) == 2
        db.commit()
        assert crypto.reencrypt_all(db) == 0 and crypto.unreadable(db) == []
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", "")
    assert _header() == stolen
    with dbm.SessionLocal() as db:
        assert db.query(m.Setting.pa_service_token).scalar() == TOKEN
