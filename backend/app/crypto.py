"""
Encryption at rest for secret columns (Tenant.webhook_secret, ingest_token,
gophish_api_key, entra_client_secret, ldap_bind_password).

These were plaintext String columns - "write-only" only in the sense that
the API never echoes them back, but the raw value sat unencrypted in the
database. `EncryptedSecret` is a SQLAlchemy TypeDecorator that makes this
transparent: application code reads and writes plain strings exactly as
before (no call site changes needed anywhere in integrations/ or
api/manage/), while the column itself only ever stores Fernet
ciphertext.

Fernet (symmetric, authenticated) is used rather than a bespoke scheme
because it's a reviewed, standard construction with no configuration
footguns (fixed algorithm, built-in integrity check, key rotation via
MultiFernet - ENCRYPTION_OLD_KEYS + scripts/rotate_encryption_key.py, audit
H16) - appropriate for "protect this at rest without
standing up a secrets manager," which is the stated scope here (see
SECURITY.md).
"""

from __future__ import annotations

import sqlalchemy as sa
from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from app.config import settings

# Every Fernet token is base64(version_byte=0x80 || ...), and that leading
# byte always encodes to this fixed 6-character prefix - a reliable, well-
# known way to tell "already encrypted" from "still plaintext" without a
# separate marker column. https://github.com/fernet/spec (token format).
_ENCRYPTED_PREFIX = "gAAAAA"


class CryptoError(Exception):
    pass


def _fernet() -> MultiFernet:
    """Encrypts with ENCRYPTION_KEY; also decrypts with every key listed in
    ENCRYPTION_OLD_KEYS, so the key can be rotated without breaking stored
    secrets (audit H16). `reencrypt_all` then moves them to the new key."""
    keys = [("ENCRYPTION_KEY", settings.ENCRYPTION_KEY)] + [
        ("ENCRYPTION_OLD_KEYS", k.strip())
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
    of the database could save another organisation's encrypted secret as
    their own and have the server open it (the final security review,
    critic-1; N3770). None/empty pass through unchanged (nothing to
    protect)."""
    if not value:
        return value
    return _fernet().encrypt(value.encode()).decode()


def encrypt_stored(raw: str | None) -> str | None:
    """A value read from its column as it is stored, encrypted unless it is
    already: for a migration, which may meet both - never for a value a
    request brings (N3770). Only a real token passes through: a text that
    merely starts like one is encrypted as any other (review of H16)."""
    if looks_encrypted(raw):
        try:
            _fernet().decrypt(raw.encode())
            return raw
        except InvalidToken:
            pass
    return encrypt(raw)


def decrypt(value: str | None) -> str | None:
    """Decrypt a stored secret back to plaintext. None/empty pass through.
    A value that doesn't look encrypted is returned as-is - this is what
    lets a legacy plaintext row (from before its column was migrated to
    EncryptedSecret) keep working until it's next re-saved, instead of
    hard-failing on old data."""
    if not value:
        return value
    if not looks_encrypted(value):
        return value
    try:
        return _fernet().decrypt(value.encode()).decode()
    except InvalidToken as e:
        raise CryptoError(
            "failed to decrypt a stored secret - ENCRYPTION_KEY may have "
            "changed since it was saved") from e


def _secret_columns(conn):
    """(table, [secret columns]) for every EncryptedSecret column THIS
    database has: it may be older than today's models (the one-click
    install re-keys a database before its first start on new code migrates
    it - Phase 5d), or have no tables yet."""
    from app.db import models  # noqa: F401  (registers every table on Base)
    from app.db.base import Base
    found = sa.inspect(conn)
    tables = set(found.get_table_names())
    for table in Base.metadata.sorted_tables:
        if table.name not in tables:
            continue
        has = {c["name"] for c in found.get_columns(table.name)}
        cols = [c.name for c in table.columns
                if isinstance(c.type, EncryptedSecret) and c.name in has]
        if cols:
            yield table.name, cols


def unreadable(conn) -> list[str]:
    """Every stored secret that ENCRYPTION_KEY ALONE does not open (the old
    keys ignored), and any still in plaintext, as "table.column (id x)" -
    after a re-encryption this must be empty before the old key goes."""
    current = Fernet(settings.ENCRYPTION_KEY.encode())
    left = []
    for table, cols in _secret_columns(conn):
        rows = conn.execute(sa.text(f"SELECT id, {', '.join(cols)} FROM {table}")).mappings().all()
        for row in rows:
            for col in cols:
                value = row[col]
                if not value:
                    continue
                try:
                    current.decrypt(value.encode())         # plaintext fails here too
                except InvalidToken:
                    left.append(f"{table}.{col} (id {row['id']})")
    return left


def reencrypt_all(conn) -> int:
    """Re-encrypt every stored secret under the current ENCRYPTION_KEY (and
    encrypt any legacy plaintext), reading the raw column values so nothing
    passes through application code. Returns how many values changed; run it
    after adding the old key to ENCRYPTION_OLD_KEYS, then drop the old key.
    See scripts/rotate_encryption_key.py."""
    f = _fernet()
    current = Fernet(settings.ENCRYPTION_KEY.encode())
    changed = 0
    for table_name, cols in _secret_columns(conn):
        rows = conn.execute(sa.text(
            f"SELECT id, {', '.join(cols)} FROM {table_name}")).mappings().all()
        for row in rows:
            for col in cols:
                value = row[col]
                if not value:
                    continue
                if not looks_encrypted(value):
                    new = current.encrypt(value.encode()).decode()
                else:
                    try:
                        current.decrypt(value.encode())
                        continue                        # already under the current key
                    except InvalidToken:
                        pass
                    try:
                        new = f.rotate(value.encode()).decode()
                    except InvalidToken as e:
                        raise CryptoError(
                            f"{table_name}.{col} (id {row['id']}) was saved under a key that "
                            "is neither ENCRYPTION_KEY nor listed in ENCRYPTION_OLD_KEYS; "
                            "nothing was changed") from e
                # only if unchanged since read: a secret replaced meanwhile
                # (already under the current key) must not be put back
                done = conn.execute(sa.text(
                    f"UPDATE {table_name} SET {col} = :v WHERE id = :id AND {col} = :old"),
                    {"v": new, "id": row["id"], "old": value}).rowcount
                changed += done
    return changed


class EncryptedSecret(TypeDecorator):
    """A Text column that transparently encrypts on write and decrypts on
    read. Application code never sees ciphertext."""
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return encrypt(value)

    def process_result_value(self, value, dialect):
        return decrypt(value)
