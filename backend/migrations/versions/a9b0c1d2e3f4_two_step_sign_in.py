"""two-step sign-in: authenticator secrets and recovery codes

Phase 6b (decision "2FA": an authenticator app is required for every
account; Gate 1 Q4):

* user_totp - at most one row per person: the secret shared with their
  authenticator app (encrypted by the application, like every stored
  secret), one waiting to be confirmed and the sign-in it was shown to, the
  last step a code was used for (each code works once), and the wrong-code
  counters. Deleted with the account.
* recovery_codes - a person's single-use recovery codes, as SHA-256 only.
  Deleted with the account.
* Every sign-in still running was made with a password alone: it ends here
  (finished or not, console and portal), so everyone signs in again and sets
  two-step sign-in up. The operator is told; the install's audit log says
  how many. One whose time was already up keeps its row as it is and is not
  counted.

downgrade(): drops both tables - two-step sign-in is off again, and the
sign-ins of that moment go on.

Revision ID: a9b0c1d2e3f4
Revises: f8a9b0c1d2e3
Create Date: 2026-10-10
"""
import logging
import uuid
from datetime import datetime, timezone
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'a9b0c1d2e3f4'
down_revision: Union[str, Sequence[str], None] = 'f8a9b0c1d2e3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

log = logging.getLogger("phishawareness.migrations")

# frozen here (not imported from the application) so this revision never
# changes meaning
_auth_sessions = sa.table(
    "auth_sessions",
    sa.column("revoked_at", sa.DateTime(timezone=True)), sa.column("revoked_reason", sa.String),
    sa.column("expires_at", sa.DateTime(timezone=True)),
)
_audit_log = sa.table(
    "audit_log",
    sa.column("id", sa.String), sa.column("tenant_id", sa.String),
    sa.column("actor", sa.String), sa.column("action", sa.String),
    sa.column("detail", sa.JSON), sa.column("created_at", sa.DateTime(timezone=True)),
)


def _end_running_sign_ins() -> None:
    now = datetime.now(timezone.utc)
    # only those still running: one whose time is up keeps its row as it is,
    # and is not counted (review P7)
    ended = op.get_bind().execute(
        _auth_sessions.update().where(_auth_sessions.c.revoked_at.is_(None),
                                      _auth_sessions.c.expires_at > now)
        .values(revoked_at=now, revoked_reason="signed_out")).rowcount
    if not ended:
        return
    op.get_bind().execute(_audit_log.insert().values(
        id=str(uuid.uuid4()), tenant_id=None, actor="system:migration",
        action="end_sign_ins_for_two_step", detail={"count": ended}, created_at=now))
    log.warning("two-step sign-in: ended %d sign-in(s) made with a password alone - everyone "
                "signs in again and sets it up", ended)


def upgrade() -> None:
    op.create_table(
        "user_totp",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("secret", sa.Text(), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_step", sa.BigInteger(), nullable=True),
        sa.Column("pending_secret", sa.Text(), nullable=True),
        sa.Column("pending_session_id", sa.String(length=36), nullable=True),
        sa.Column("failed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_since", sa.DateTime(timezone=True), nullable=True),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("uq_user_totp_user_id", "user_totp", ["user_id"], unique=True)
    op.create_table(
        "recovery_codes",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("uq_recovery_codes_user_code", "recovery_codes", ["user_id", "code_hash"],
                    unique=True)
    _end_running_sign_ins()


def downgrade() -> None:
    op.drop_index("uq_recovery_codes_user_code", table_name="recovery_codes")
    op.drop_table("recovery_codes")
    op.drop_index("uq_user_totp_user_id", table_name="user_totp")
    op.drop_table("user_totp")
