"""auth sessions: server-side sign-in sessions; which sign-in wrote an audit row

Phase 6a-1 (audit H1; decision "Sessions (Phase 6)"):

* auth_sessions - one row per sign-in. The raw token exists only in the
  browser's cookie; the row keeps HMAC-SHA256(SECRET_KEY, token), so a copy
  of the database cannot sign anyone in and a new SECRET_KEY ends every
  session. A partial unique index allows each person at most ONE active,
  unrevoked session per app (console | portal_admin): the database itself
  enforces "the newest sign-in wins". Deleted with their user.
* audit_log.session_id / ip / user_agent - which sign-in wrote the row.
  session_id has NO foreign key, so old sessions can be deleted (90-day
  retention, Phase 7) without touching the audit history.

Leaves users (and its lower(email) index) alone. downgrade(): drops the
table and the three columns - on SQLite a batch rebuild of audit_log, which
keeps its tenant foreign key, its index and every row.

Revision ID: e7f8a9b0c1d2
Revises: d6e7f8a9b0c1
Create Date: 2026-10-08
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'e7f8a9b0c1d2'
down_revision: Union[str, Sequence[str], None] = 'd6e7f8a9b0c1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# frozen here (not imported) so this revision never changes meaning
ACTIVE = "stage = 'active' AND revoked_at IS NULL"


def _fail_fast() -> str | None:
    # ALTER TABLE audit_log needs an exclusive lock: on Postgres, give up
    # after 5 s instead of queueing every audited change behind a long
    # transaction (rerun the upgrade); returns the limit in force before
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


def upgrade() -> None:
    before = _fail_fast()
    op.create_table(
        "auth_sessions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("app", sa.Enum("console", "portal_admin", name="sessionapp",
                                 native_enum=False, length=20), nullable=False),
        sa.Column("stage", sa.Enum("pending", "enrol", "active", name="sessionstage",
                                   native_enum=False, length=20), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ip", sa.String(length=45), nullable=True),
        sa.Column("ua", sa.String(length=300), nullable=True),
        sa.Column("ua_family", sa.String(length=60), nullable=True),
        sa.Column("ip_prefix", sa.String(length=50), nullable=True),
        sa.Column("mfa_failures", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_reason", sa.String(length=30), nullable=True),
        sa.Column("replaced_by", sa.String(length=36), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("uq_auth_sessions_token_hash", "auth_sessions", ["token_hash"],
                    unique=True)
    op.create_index("ix_auth_sessions_user_app", "auth_sessions", ["user_id", "app"],
                    unique=False)
    op.create_index("uq_auth_sessions_one_active", "auth_sessions", ["user_id", "app"],
                    unique=True, sqlite_where=sa.text(ACTIVE), postgresql_where=sa.text(ACTIVE))
    op.add_column("audit_log", sa.Column("session_id", sa.String(length=36), nullable=True))
    op.add_column("audit_log", sa.Column("ip", sa.String(length=45), nullable=True))
    op.add_column("audit_log", sa.Column("user_agent", sa.String(length=300), nullable=True))
    _restore(before)


def downgrade() -> None:
    before = _fail_fast()
    with op.batch_alter_table("audit_log") as batch:
        batch.drop_column("user_agent")
        batch.drop_column("ip")
        batch.drop_column("session_id")
    op.drop_index("uq_auth_sessions_one_active", table_name="auth_sessions")
    op.drop_index("ix_auth_sessions_user_app", table_name="auth_sessions")
    op.drop_index("uq_auth_sessions_token_hash", table_name="auth_sessions")
    op.drop_table("auth_sessions")
    _restore(before)
