"""accounts: invitations, email confirmation, one-time links, setup code

Phase 5b-1 (audit N6, M13, L8; decisions C, F, H):

* users.status - invited | active | disabled; the accounts that exist now
  become active (the column's database default);
* users.confirmed_at - when a setup/invite link proved the address; NULL
  for accounts made before email confirmation existed;
* users.password_hash becomes nullable - an invited account has none until
  its link sets one (and can never sign in without one);
* account_links - single-use, expiring links (setup / invite / reset); only
  the SHA-256 of the token is stored; unique token_hash index and a
  (user_id, purpose) index; deleted with their user;
* setup_codes - at most one row: the hash of the first-run (or recovery)
  code printed on the server console;
* DATA (decision F): the demo logins (@demo.local - their passwords were
  published in the README and on the console's sign-in page) are deleted;
  the count and the addresses go to the install-wide audit log.

downgrade(): the old schema cannot hold an account without a password or a
disabled one - accounts without a password are deleted, the other
not-active ones get a password hash that nothing matches (so a disabled
account never becomes usable again); both are audit-logged. Upgrading again
keeps those locked accounts DISABLED (not active through the column default:
a super administrator replaced by a recovery must not come back).

Revision ID: c5d6e7f8a9b0
Revises: b4c5d6e7f8a9
Create Date: 2026-09-27
"""
import logging
import uuid
from datetime import datetime, timezone
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'c5d6e7f8a9b0'
down_revision: Union[str, Sequence[str], None] = 'b4c5d6e7f8a9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# The app's namespace (app.logging_config): at startup its handler prints to
# the server console - Alembic's own logger has only a NullHandler there, so
# an operator would never see what this data step did; under the alembic
# command line the record reaches the root handler alembic.ini sets up.
log = logging.getLogger("phishawareness.migrations")

DEMO_DOMAIN = "@demo.local"
# verify_password() refuses anything that is not "pbkdf2$rounds$salt$key"
LOCKED_HASH = "!locked-by-downgrade"

# frozen here (not imported) so this revision never changes meaning
_audit_log = sa.table(
    "audit_log",
    sa.column("id", sa.String), sa.column("tenant_id", sa.String),
    sa.column("actor", sa.String), sa.column("action", sa.String),
    sa.column("detail", sa.JSON), sa.column("created_at", sa.DateTime(timezone=True)),
)


def _fail_fast() -> str | None:
    # ALTER TABLE users needs an exclusive lock: on Postgres, give up after
    # 5 s instead of queueing every sign-in behind a long transaction (rerun
    # the upgrade); it rolls back as a whole. Returns the limit in force
    # before, for _restore.
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return None
    before = bind.exec_driver_sql("SHOW lock_timeout").scalar()
    op.execute("SET LOCAL lock_timeout = '5s'")
    return before


def _restore(before: str | None) -> None:
    # later migrations in the same transaction keep their own limit
    if before is not None:
        op.get_bind().execute(sa.text("SELECT set_config('lock_timeout', :v, true)"),
                              {"v": before})


def _audit(action: str, detail: dict) -> None:
    op.get_bind().execute(_audit_log.insert().values(
        id=str(uuid.uuid4()), tenant_id=None, actor="system:migration", action=action,
        detail=detail, created_at=datetime.now(timezone.utc)))


def _remove_demo_accounts() -> None:
    # In Python, not SQL lower()/LIKE, so every database matches exactly the
    # same addresses (a LIKE pattern would also treat "_" as a wildcard).
    bind = op.get_bind()
    demo = [(uid, email) for uid, email in bind.execute(sa.text("SELECT id, email FROM users"))
            if email.strip().lower().endswith(DEMO_DOMAIN)]
    if not demo:
        return
    for uid, _email in demo:
        bind.execute(sa.text("DELETE FROM users WHERE id = :id"), {"id": uid})
    emails = sorted(email for _uid, email in demo)
    _audit("remove_demo_accounts", {"count": len(emails), "emails": emails})
    log.warning("removed %d demo login(s) (@demo.local, published passwords)", len(emails))


def _keep_locked_accounts_disabled() -> None:
    # accounts an earlier downgrade() locked were disabled (or not yet set up)
    bind = op.get_bind()
    locked = sorted(email for (email,) in bind.execute(
        sa.text("SELECT email FROM users WHERE password_hash = :h"), {"h": LOCKED_HASH}))
    if not locked:
        return
    bind.execute(sa.text("UPDATE users SET status = 'disabled' WHERE password_hash = :h"),
                 {"h": LOCKED_HASH})
    _audit("keep_locked_accounts_disabled", {"emails": locked})
    log.warning("%d account(s) locked by an earlier downgrade stay disabled", len(locked))


def upgrade() -> None:
    before = _fail_fast()
    with op.batch_alter_table("users") as batch:
        batch.alter_column("password_hash", existing_type=sa.String(length=255),
                           nullable=True)
        batch.add_column(sa.Column(
            "status", sa.Enum("invited", "active", "disabled", name="userstatus",
                              native_enum=False, length=20),
            nullable=False, server_default="active"))
        batch.add_column(sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "account_links",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("purpose", sa.Enum("setup", "invite", "reset", name="linkpurpose",
                                     native_enum=False, length=20), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("created_by", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("uq_account_links_token_hash", "account_links", ["token_hash"],
                    unique=True)
    op.create_index("ix_account_links_user_purpose", "account_links",
                    ["user_id", "purpose"], unique=False)
    op.create_table(
        "setup_codes",
        sa.Column("id", sa.String(length=16), nullable=False),
        sa.Column("purpose", sa.Enum("first_run", "recovery", name="setuppurpose",
                                     native_enum=False, length=20), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failed_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.PrimaryKeyConstraint("id"),
    )
    _keep_locked_accounts_disabled()
    _remove_demo_accounts()
    _restore(before)


def downgrade() -> None:
    before = _fail_fast()
    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT id, email, status, password_hash FROM users")).all()
    removed = sorted(r.email for r in rows if r.password_hash is None)
    locked = sorted(r.email for r in rows
                    if r.password_hash is not None and r.status != "active")
    for r in rows:
        if r.password_hash is None:
            bind.execute(sa.text("DELETE FROM users WHERE id = :id"), {"id": r.id})
        elif r.status != "active":
            bind.execute(sa.text("UPDATE users SET password_hash = :h WHERE id = :id"),
                         {"h": LOCKED_HASH, "id": r.id})
    if removed or locked:
        _audit("downgrade_accounts", {"removed_without_password": removed, "locked": locked})
        log.warning("downgrade: removed %d account(s) without a password, locked %d",
                    len(removed), len(locked))
    op.drop_table("setup_codes")
    op.drop_index("ix_account_links_user_purpose", table_name="account_links")
    op.drop_index("uq_account_links_token_hash", table_name="account_links")
    op.drop_table("account_links")
    with op.batch_alter_table("users") as batch:
        batch.drop_column("confirmed_at")
        batch.drop_column("status")
        batch.alter_column("password_hash", existing_type=sa.String(length=255),
                           nullable=False)
    _restore(before)
