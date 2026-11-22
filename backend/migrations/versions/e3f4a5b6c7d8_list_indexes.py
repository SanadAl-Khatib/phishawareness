"""indexes for N12's alert throttle and the "To review" list

Phase 7a review DB2 and DB5 (FX10, FX11). Two indexes, no table change:

* ix_audit_log_tenant_action_created (tenant_id, action, created_at) - N12's
  throttle reads an organisation's portal security alerts of the last day:
  before, ix_audit_log_tenant_id read the organisation's whole audit log
  (it is never cleaned) under the organisation's lock.
* ix_sign_in_events_listed (created_at) WHERE listed_at IS NOT NULL - the
  "To review" list, open or reviewed, newest first: before, the reviewed
  list read every event of 90 days (wrong passwords included) until 100 of
  the administrator's matched.

On Postgres every lock is waited for 5 s at most (the audit log's index
blocks its writes while it is built): rerun the upgrade if it gives up.

downgrade(): drops the two indexes - nothing recorded is lost.

Revision ID: e3f4a5b6c7d8
Revises: d2e3f4a5b6c7
Create Date: 2026-11-11
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'e3f4a5b6c7d8'
down_revision: Union[str, Sequence[str], None] = 'd2e3f4a5b6c7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# frozen here (not imported) so this revision never changes meaning
LISTED = "listed_at IS NOT NULL"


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
    op.create_index("ix_audit_log_tenant_action_created", "audit_log",
                    ["tenant_id", "action", "created_at"], unique=False)
    op.create_index("ix_sign_in_events_listed", "sign_in_events", ["created_at"], unique=False,
                    sqlite_where=sa.text(LISTED), postgresql_where=sa.text(LISTED))
    _restore(before)


def downgrade() -> None:
    before = _fail_fast()
    op.drop_index("ix_sign_in_events_listed", table_name="sign_in_events")
    op.drop_index("ix_audit_log_tenant_action_created", table_name="audit_log")
    _restore(before)
