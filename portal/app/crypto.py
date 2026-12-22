"""
Encryption at rest for the portal's own secret columns - every
EncryptedSecret column of the models (Setting.pa_service_token,
TicketConfig.auth_header_value, PortalSession.backend_token, ...), every row.

Mirrors backend/app/crypto.py exactly (same TypeDecorator approach, same
Fernet choice) - the two services are separate deployable codebases (see
PORTAL_GUIDE.md - own database, own venv-compatible requirements.txt) so
this is intentionally a small, self-contained duplicate rather than a
cross-service import.

The portal has no Alembic (schema is managed by Base.metadata.create_all()
on every boot, see app/db.py:init_db). `ensure_secrets_encrypted()` is the
portal's equivalent of the backend's data-migration: an idempotent startup
step (called from main.py's lifespan, right alongside the existing
ensure_seed()) that backfills any legacy plaintext value left over from
before these columns used EncryptedSecret.
"""

from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from sqlalchemy import String, Text, column, inspect, select, table, update
from sqlalchemy.types import TypeDecorator

from app.config import settings

_ENCRYPTED_PREFIX = "gAAAAA"  # see backend/app/crypto.py for why this is reliable


class CryptoError(Exception):
    pass


def _fernet() -> MultiFernet:
    """Encrypts with PORTAL_ENCRYPTION_KEY; also decrypts with every key in
    PORTAL_ENCRYPTION_OLD_KEYS, so the key can be rotated (audit H16)."""
    keys = [("PORTAL_ENCRYPTION_KEY", settings.ENCRYPTION_KEY)] + [
        ("PORTAL_ENCRYPTION_OLD_KEYS", k.strip())
        for k in (settings.ENCRYPTION_OLD_KEYS or "").split(",") if k.strip()]
    fernets = []
    for name, key in keys:
        try:
            fernets.append(Fernet(key.encode()))
        except ValueError as e:
            raise CryptoError(f"{name} holds a value that is not a Fernet key") from e
    return MultiFernet(fernets)


def looks_encrypted(value: str | None) -> bool:
    return bool(value) and value.startswith(_ENCRYPTED_PREFIX)


def encrypt(value: str | None) -> str | None:
    """Encrypt a secret for storage - always: also a text that is itself one
    of our own tokens. Such a one was stored as given, so whoever held a copy
    of portal.db could have another secret of it opened and sent as their
    own (the final security review, critic-1; N3770)."""
    if not value:
        return value
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str | None) -> str | None:
    if not value:
        return value
    if not looks_encrypted(value):
        return value
    try:
        return _fernet().decrypt(value.encode()).decode()
    except InvalidToken as e:
        raise CryptoError(
            "failed to decrypt a stored secret - PORTAL_ENCRYPTION_KEY may "
            "have changed since it was saved") from e


class EncryptedSecret(TypeDecorator):
    """A Text column that transparently encrypts on write and decrypts on
    read. Application code never sees ciphertext."""
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return encrypt(value)

    def process_result_value(self, value, dialect):
        return decrypt(value)


def _secret_columns(db):
    """(table, [secret columns]) for every EncryptedSecret column THIS
    database has, walked from the models (Phase 6c) - so a secret column added
    later is moved to a new key without being listed anywhere. A portal.db is
    brought up to date (_patch_schema) only at its next start, and the
    one-click install re-keys it before that (Phase 5d) - or it may have no
    tables yet. The table is a Core table()/column() construct (not
    string-built SQL) that bypasses EncryptedSecret's own transparent
    decryption, so the stored bytes are seen as they are."""
    from app import models  # noqa: F401  (registers every table on Base)
    from app.db import Base
    found = inspect(db.connection())
    tables = set(found.get_table_names())
    for model_table in Base.metadata.sorted_tables:
        if model_table.name not in tables:
            continue
        has = {c["name"] for c in found.get_columns(model_table.name)}
        cols = [c.name for c in model_table.columns
                if isinstance(c.type, EncryptedSecret) and c.name in has]
        if cols:
            yield table(model_table.name, column("id", String),
                        *(column(c, Text) for c in cols)), cols


def _rows(db, tbl, cols):
    """(row id, column, stored value) for every secret set in the table -
    one per row: an administrator's session each, an employee's key each."""
    for row in db.execute(select(tbl.c.id, *(tbl.c[c] for c in cols))).all():
        for col in cols:
            raw = row._mapping[col]
            if raw:
                yield row.id, col, raw


def ensure_secrets_encrypted(db) -> None:
    """Backfill: encrypt any legacy plaintext secret left over from before
    its column used EncryptedSecret. Safe to call on every boot - a value
    that's already encrypted is left untouched, so this never writes
    anything after the first successful run for a given value."""
    changed = False
    for tbl, cols in _secret_columns(db):
        for row_id, col, raw in _rows(db, tbl, cols):
            if not looks_encrypted(raw):
                db.execute(update(tbl).where(tbl.c.id == row_id).values({col: encrypt(raw)}))
                changed = True
    if changed:
        db.commit()


def unreadable(db) -> list[str]:
    """Every stored secret that PORTAL_ENCRYPTION_KEY ALONE does not open
    (the old keys ignored), and any still in plaintext, as "table.column
    (id x)" - after a re-encryption this must be empty before the old key
    goes."""
    current = Fernet(settings.ENCRYPTION_KEY.encode())
    left = []
    for tbl, cols in _secret_columns(db):
        for row_id, col, raw in _rows(db, tbl, cols):
            try:
                current.decrypt(raw.encode())                   # plaintext fails here too
            except InvalidToken:
                left.append(f"{tbl.name}.{col} (id {row_id})")
    return left


def reencrypt_all(db) -> int:
    """Re-encrypt every stored secret under the current key (encrypting any
    legacy plaintext), from the raw stored values; the caller commits. A
    value no configured key opens raises CryptoError. Updates only a value
    that is unchanged since read, so a secret replaced meanwhile stays."""
    f = _fernet()
    current = Fernet(settings.ENCRYPTION_KEY.encode())
    changed = 0
    for tbl, cols in _secret_columns(db):
        for row_id, col, raw in _rows(db, tbl, cols):
            if not looks_encrypted(raw):
                new = current.encrypt(raw.encode()).decode()
            else:
                try:
                    current.decrypt(raw.encode())
                    continue
                except InvalidToken:
                    pass
                try:
                    new = f.rotate(raw.encode()).decode()
                except InvalidToken as e:
                    raise CryptoError(
                        f"{tbl.name}.{col} (id {row_id}) was saved under a key that is neither "
                        "PORTAL_ENCRYPTION_KEY nor in PORTAL_ENCRYPTION_OLD_KEYS") from e
            changed += db.execute(update(tbl).where(tbl.c.id == row_id, tbl.c[col] == raw)
                                  .values({col: new})).rowcount
    return changed
