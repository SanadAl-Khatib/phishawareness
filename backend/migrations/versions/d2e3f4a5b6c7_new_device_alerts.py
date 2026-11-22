"""new-device alerts: devices, sign-in events, the networks a session was confirmed on

Phase 7a (design calls N1-N20). New tables only - no batch-alter of users or
auth_sessions (SQLite would rebuild them and drop uq_users_email_lower and
the partial one-active-session index):

* devices - the browsers a person completed a sign-in from, one row per
  person, app and device cookie (only the cookie's SHA-256). Deleted with
  the account.
* sign_in_events - what the sign-in watch noticed (a new device or network,
  a copied device cookie, too many wrong codes, a lock ...): where from,
  whether and when it was mailed, put into the administrators' daily
  summary, listed for them to review, and reviewed - by whom, with a note.
  session_id names the sign-in without a foreign key (sessions are deleted
  after 90 days, like the audit log's). Deleted with the account.
* session_networks - the networks (/24, /48) a running session was asked
  about or confirmed on with a code, and the wrong codes typed from each.
  Deleted with the session.
* ix_audit_log_session_id - the super administrator's visit note looks audit
  rows up by session (oversight._noted_before: whether this sign-in already
  noted opening an organisation - asked once per sign-in, organisation and
  process).

On Postgres every lock is waited for 5 s at most (the audit log's index
blocks its writes while it is built): rerun the upgrade if it gives up.

downgrade(): drops the three tables and the index - what they recorded is
gone; every account, session and audit row stays.

Revision ID: d2e3f4a5b6c7
Revises: c1d2e3f4a5b6
Create Date: 2026-10-23
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'd2e3f4a5b6c7'
down_revision: Union[str, Sequence[str], None] = 'c1d2e3f4a5b6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# frozen here (not imported) so this revision never changes meaning
DUE = "notified_at IS NULL AND notify_after IS NOT NULL"
TO_REVIEW = "listed_at IS NOT NULL AND reviewed_at IS NULL"


def _app():
    return sa.Enum("console", "portal_admin", name="sessionapp", native_enum=False, length=20)


def _fail_fast() -> str | None:
    # CREATE INDEX on audit_log blocks its writes while it is built: on
    # Postgres, give up after 5 s instead of queueing every audited change
    # behind a long transaction (rerun the upgrade); returns the limit in
    # force before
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
        "devices",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("app", _app(), nullable=False),
        sa.Column("cookie_hash", sa.String(length=64), nullable=False),
        sa.Column("ua_family", sa.String(length=60), nullable=True),
        sa.Column("ip_prefix", sa.String(length=50), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("uq_devices_user_app_cookie", "devices", ["user_id", "app", "cookie_hash"],
                    unique=True)
    op.create_index("ix_devices_last_seen_at", "devices", ["last_seen_at"], unique=False)
    op.create_table(
        "sign_in_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("app", _app(), nullable=False),
        sa.Column("kind", sa.String(length=30), nullable=False),
        sa.Column("session_id", sa.String(length=36), nullable=True),
        sa.Column("ua_family", sa.String(length=60), nullable=True),
        sa.Column("ip_prefix", sa.String(length=50), nullable=True),
        sa.Column("count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("detail", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("notify_after", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("summarised_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("listed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by", sa.String(length=200), nullable=True),
        sa.Column("review_note", sa.String(length=500), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_sign_in_events_user_kind", "sign_in_events", ["user_id", "kind", "created_at"],
                    unique=False)
    op.create_index("ix_sign_in_events_created_at", "sign_in_events", ["created_at"], unique=False)
    op.create_index("ix_sign_in_events_due", "sign_in_events", ["notify_after"], unique=False,
                    sqlite_where=sa.text(DUE), postgresql_where=sa.text(DUE))
    op.create_index("ix_sign_in_events_to_review", "sign_in_events", ["listed_at"], unique=False,
                    sqlite_where=sa.text(TO_REVIEW), postgresql_where=sa.text(TO_REVIEW))
    op.create_table(
        "session_networks",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("session_id", sa.String(length=36), nullable=False),
        sa.Column("ip_prefix", sa.String(length=50), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("misses", sa.Integer(), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(["session_id"], ["auth_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("uq_session_networks_session_prefix", "session_networks",
                    ["session_id", "ip_prefix"], unique=True)
    op.create_index("ix_audit_log_session_id", "audit_log", ["session_id"], unique=False)
    _restore(before)


def downgrade() -> None:
    before = _fail_fast()
    op.drop_index("ix_audit_log_session_id", table_name="audit_log")
    op.drop_index("uq_session_networks_session_prefix", table_name="session_networks")
    op.drop_table("session_networks")
    op.drop_index("ix_sign_in_events_to_review", table_name="sign_in_events")
    op.drop_index("ix_sign_in_events_due", table_name="sign_in_events")
    op.drop_index("ix_sign_in_events_created_at", table_name="sign_in_events")
    op.drop_index("ix_sign_in_events_user_kind", table_name="sign_in_events")
    op.drop_table("sign_in_events")
    op.drop_index("ix_devices_last_seen_at", table_name="devices")
    op.drop_index("uq_devices_user_app_cookie", table_name="devices")
    op.drop_table("devices")
    _restore(before)
