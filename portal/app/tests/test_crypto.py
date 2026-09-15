"""
Portal encryption-at-rest tests: the pure encrypt/decrypt helpers, an
ORM-level round trip through Setting/TicketConfig, and the
ensure_secrets_encrypted() startup backfill (which the `client` fixture
never exercises, since conftest.py's client skips the app lifespan).
"""
from sqlalchemy import text

import app.db as dbm
from app import crypto
from app import models as m


def test_encrypt_decrypt_round_trip():
    ct = crypto.encrypt("super-secret-value")
    assert ct != "super-secret-value"
    assert crypto.looks_encrypted(ct)
    assert crypto.decrypt(ct) == "super-secret-value"


def test_encrypt_is_idempotent():
    ct = crypto.encrypt("a-value")
    assert crypto.encrypt(ct) == ct


def test_decrypt_passes_through_legacy_plaintext():
    assert crypto.decrypt("plain-old-secret") == "plain-old-secret"


def test_none_and_empty_pass_through():
    assert crypto.encrypt(None) is None
    assert crypto.encrypt("") == ""
    assert crypto.decrypt(None) is None
    assert crypto.decrypt("") == ""


def test_decrypt_tampered_token_raises():
    ct = crypto.encrypt("value")
    tampered = ct[:-4] + "abcd"
    try:
        crypto.decrypt(tampered)
        assert False, "expected CryptoError"
    except crypto.CryptoError:
        pass


def test_setting_and_ticketconfig_round_trip_through_orm():
    s = dbm.SessionLocal()
    try:
        setting = m.Setting(id="singleton", pa_service_token="pa-token-123")
        ticket = m.TicketConfig(id="singleton", auth_header_value="Bearer tok-456")
        s.merge(setting)
        s.merge(ticket)
        s.commit()
    finally:
        s.close()

    # a textual query bypasses EncryptedSecret's process_result_value, so
    # this sees exactly what's stored on disk
    with dbm.engine.connect() as conn:
        raw_token = conn.execute(
            text("SELECT pa_service_token FROM settings WHERE id='singleton'")
        ).scalar()
        raw_hdr = conn.execute(
            text("SELECT auth_header_value FROM ticket_config WHERE id='singleton'")
        ).scalar()
    assert raw_token != "pa-token-123" and raw_token.startswith("gAAAAA")
    assert raw_hdr != "Bearer tok-456" and raw_hdr.startswith("gAAAAA")

    s2 = dbm.SessionLocal()
    try:
        setting2 = s2.query(m.Setting).filter_by(id="singleton").first()
        ticket2 = s2.query(m.TicketConfig).filter_by(id="singleton").first()
        assert setting2.pa_service_token == "pa-token-123"
        assert ticket2.auth_header_value == "Bearer tok-456"
    finally:
        s2.close()


def test_ensure_secrets_encrypted_backfills_legacy_plaintext():
    """Simulates a pre-existing portal.db with plaintext secrets (as if
    written before these columns used EncryptedSecret) by inserting via raw
    SQL, bypassing the ORM's encrypt-on-write entirely."""
    # ensure_seed() (run by the autouse _reset_db fixture) already creates
    # the empty singleton rows, matching how they'd exist in a real
    # pre-existing portal.db - so this is an UPDATE, not an INSERT.
    with dbm.engine.begin() as conn:
        conn.execute(text(
            "UPDATE settings SET pa_service_token = 'legacy-plaintext-token' "
            "WHERE id = 'singleton'"))
        conn.execute(text(
            "UPDATE ticket_config SET auth_header_value = 'legacy-plaintext-hdr' "
            "WHERE id = 'singleton'"))

    s = dbm.SessionLocal()
    try:
        crypto.ensure_secrets_encrypted(s)
    finally:
        s.close()

    with dbm.engine.connect() as conn:
        raw_token = conn.execute(
            text("SELECT pa_service_token FROM settings WHERE id='singleton'")
        ).scalar()
        raw_hdr = conn.execute(
            text("SELECT auth_header_value FROM ticket_config WHERE id='singleton'")
        ).scalar()
    assert raw_token != "legacy-plaintext-token" and raw_token.startswith("gAAAAA")
    assert raw_hdr != "legacy-plaintext-hdr" and raw_hdr.startswith("gAAAAA")

    # decrypts back correctly through the ORM
    s2 = dbm.SessionLocal()
    try:
        setting = s2.query(m.Setting).filter_by(id="singleton").first()
        ticket = s2.query(m.TicketConfig).filter_by(id="singleton").first()
        assert setting.pa_service_token == "legacy-plaintext-token"
        assert ticket.auth_header_value == "legacy-plaintext-hdr"
    finally:
        s2.close()

    # idempotent: running it again doesn't error and leaves values decryptable
    s3 = dbm.SessionLocal()
    try:
        crypto.ensure_secrets_encrypted(s3)
        setting = s3.query(m.Setting).filter_by(id="singleton").first()
        assert setting.pa_service_token == "legacy-plaintext-token"
    finally:
        s3.close()
