"""Phase 6c step 1: the key machinery walks every row of every secret column.

Before 6c the walk was a hand list of two singleton rows (settings,
ticket_config), so 6a-2's `portal_sessions.backend_token` - one per signed-in
administrator - was never moved to a new key: a key rotation signed every
portal admin out, and 6c's authenticator keys (one per employee) would have
been left behind the same way. The walk now comes from the models, like the
backend's (backend/app/crypto.py `_secret_columns`): every EncryptedSecret
column of every table this database has, every row by its id.
"""
import pytest
import sqlalchemy as sa
from cryptography.fernet import Fernet

from app import crypto, models  # noqa: F401  (models: registers every table on Base)
from app.config import settings
from app.crypto import EncryptedSecret
from app.db import Base

OLD, NEW = Fernet.generate_key().decode(), Fernet.generate_key().decode()
STRAY = Fernet.generate_key().decode()          # neither the current key nor a listed old one


@pytest.fixture
def keys(monkeypatch):
    """The install's new key, with the key the secrets were saved under still
    listed as an old one - as make_local_secrets.py writes .env."""
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", NEW)
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", OLD)


def _under(key, value):
    return Fernet(key.encode()).encrypt(value.encode()).decode()


def _opens(key, token):
    return Fernet(key.encode()).decrypt(token.encode()).decode()


def _db(tmp_path, name="rows.db"):
    eng = sa.create_engine(f"sqlite:///{(tmp_path / name).as_posix()}", future=True)
    Base.metadata.create_all(eng)
    return eng


def _admin_session(eng, sid, backend_token):
    with eng.begin() as c:
        c.execute(sa.text(
            "INSERT INTO portal_sessions (id, kind, subject, stage, token_hash, created_at, "
            "last_seen_at, expires_at, backend_token) VALUES (:id, 'admin', :subject, "
            "'active', :hash, '2026-01-01 00:00:00', '2026-01-01 00:00:00', "
            "'2026-01-01 08:00:00', :v)"),
            {"id": sid, "subject": f"pa-{sid}", "hash": f"h-{sid}", "v": backend_token})


def _session_token(eng, sid):
    with eng.connect() as c:
        return c.execute(sa.text("SELECT backend_token FROM portal_sessions WHERE id = :id"),
                         {"id": sid}).scalar()


def _secret_columns_of_the_models():
    return sorted((t.name, c.name) for t in Base.metadata.sorted_tables
                  for c in t.columns if isinstance(c.type, EncryptedSecret))


def test_every_row_of_a_secret_column_is_reencrypted(tmp_path, keys):
    eng = _db(tmp_path)
    for sid in ("s1", "s2", "s3"):
        _admin_session(eng, sid, _under(OLD, f"backend-{sid}"))
    with sa.orm.Session(eng) as db:
        assert crypto.reencrypt_all(db) == 3
        assert crypto.unreadable(db) == []
        db.commit()
    for sid in ("s1", "s2", "s3"):
        assert _opens(NEW, _session_token(eng, sid)) == f"backend-{sid}"


def test_unreadable_names_each_row_by_its_id(tmp_path, keys):
    eng = _db(tmp_path)
    _admin_session(eng, "s1", _under(OLD, "a"))
    _admin_session(eng, "s2", _under(NEW, "b"))
    _admin_session(eng, "s3", "plain")
    with eng.begin() as c:
        c.execute(sa.text("INSERT INTO settings (id, pa_service_token, updated_at) "
                          "VALUES ('singleton', :v, '2026-01-01 00:00:00')"), {"v": _under(OLD, "svc")})
    with sa.orm.Session(eng) as db:
        assert sorted(crypto.unreadable(db)) == [
            "portal_sessions.backend_token (id s1)",
            "portal_sessions.backend_token (id s3)",
            "settings.pa_service_token (id singleton)"]


def test_the_backfill_encrypts_plaintext_in_every_row(tmp_path, keys):
    eng = _db(tmp_path)
    _admin_session(eng, "s1", "plain-1")
    _admin_session(eng, "s2", "plain-2")
    _admin_session(eng, "s3", _under(OLD, "kept"))
    before = _session_token(eng, "s3")
    with sa.orm.Session(eng) as db:
        crypto.ensure_secrets_encrypted(db)
    for sid in ("s1", "s2"):
        raw = _session_token(eng, sid)
        assert crypto.looks_encrypted(raw)
        assert _opens(NEW, raw) == f"plain-{sid[1]}"
    assert _session_token(eng, "s3") == before          # a backfill, not a rotation


def test_the_backfill_writes_nothing_once_every_value_is_encrypted(tmp_path, keys):
    """It runs at every start: an encrypted value is never written again."""
    eng = _db(tmp_path)
    _admin_session(eng, "s1", "plain-1")
    _admin_session(eng, "s2", _under(OLD, "kept"))
    with sa.orm.Session(eng) as db:
        crypto.ensure_secrets_encrypted(db)          # the first start encrypts s1
    writes = []

    @sa.event.listens_for(eng, "before_cursor_execute")
    def _seen(conn, cursor, statement, *_):
        if statement.lstrip().upper().startswith("UPDATE"):
            writes.append(statement)
    with sa.orm.Session(eng) as db:
        crypto.ensure_secrets_encrypted(db)          # the next start
    assert writes == []


def test_a_row_under_an_unknown_key_is_named_and_nothing_is_changed(tmp_path, keys):
    eng = _db(tmp_path)
    _admin_session(eng, "s1", _under(OLD, "a"))
    _admin_session(eng, "s2", _under(STRAY, "b"))
    before = _session_token(eng, "s1")
    with sa.orm.Session(eng) as db:
        with pytest.raises(crypto.CryptoError, match=r"portal_sessions\.backend_token \(id s2\)"):
            crypto.reencrypt_all(db)
        db.rollback()
    assert _session_token(eng, "s1") == before


def test_a_secret_replaced_meanwhile_is_never_put_back(tmp_path, keys, monkeypatch):
    """Only a value unchanged since it was read is written - per row: an admin
    session signed in again while the rotation runs keeps its new token."""
    eng = _db(tmp_path)
    for sid in ("s1", "s2", "s3"):
        _admin_session(eng, sid, _under(OLD, f"backend-{sid}"))
    fresh = _under(NEW, "fresh")
    real = crypto._fernet

    class Racing:
        def __init__(self):
            self.f, self.raced = real(), False

        def rotate(self, token):
            if not self.raced:
                self.raced = True
                with eng.begin() as c:
                    c.execute(sa.text("UPDATE portal_sessions SET backend_token = :v "
                                      "WHERE id = 's2'"), {"v": fresh})
            return self.f.rotate(token)

        def __getattr__(self, name):
            return getattr(self.f, name)
    monkeypatch.setattr(crypto, "_fernet", Racing)
    with sa.orm.Session(eng) as db:
        assert crypto.reencrypt_all(db) == 2
        db.commit()
    assert _session_token(eng, "s2") == fresh
    for sid in ("s1", "s3"):
        assert _opens(NEW, _session_token(eng, sid)) == f"backend-{sid}"


def test_every_encrypted_column_of_the_models_is_walked(tmp_path, keys):
    """The walk comes from the models, not a hand list: a secret column added
    later (6c: the employees' authenticator keys) is moved to a new key
    without anyone remembering to list it. A database with only each table's
    id and secret columns (an older one is like that) - plaintext in all."""
    columns = _secret_columns_of_the_models()
    assert ("portal_sessions", "backend_token") in columns
    eng = sa.create_engine(f"sqlite:///{(tmp_path / 'minimal.db').as_posix()}", future=True)
    tables: dict[str, list[str]] = {}
    for t, c in columns:
        tables.setdefault(t, []).append(c)
    with eng.begin() as conn:
        for t, cols in tables.items():
            conn.execute(sa.text(f"CREATE TABLE {t} (id VARCHAR(36) PRIMARY KEY, "
                                 + ", ".join(f"{c} TEXT" for c in cols) + ")"))
            conn.execute(sa.text(f"INSERT INTO {t} (id, {', '.join(cols)}) VALUES ('r1', "
                                 + ", ".join(f":{c}" for c in cols) + ")"),
                         {c: f"plain-{t}-{c}" for c in cols})
    with sa.orm.Session(eng) as db:
        assert sorted(crypto.unreadable(db)) == [f"{t}.{c} (id r1)" for t, c in columns]
        assert crypto.reencrypt_all(db) == len(columns)
        assert crypto.unreadable(db) == []
