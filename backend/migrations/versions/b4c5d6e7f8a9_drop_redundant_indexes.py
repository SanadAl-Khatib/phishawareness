"""drop redundant single-column indexes

Each of these only repeated the leading column of a composite or unique
index on the same table (database review, done in Phase 4b-2):

    ix_employees_tenant_id           uq_employees_tenant_email
    ix_campaigns_tenant_id           ix_campaigns_tenant_external_ref
    ix_campaign_targets_campaign_id  uq_campaign_targets_campaign_employee
    ix_campaign_targets_tenant_id    uq_campaign_targets_tenant_rid
    ix_campaign_scores_campaign_id   uq_campaign_scores_campaign_employee
    ix_employee_scores_tenant_id     uq_employee_scores_tenant_employee
    ix_interaction_events_campaign_id  ix_interaction_events_dedupe

app/db/maintenance.ensure_no_redundant_indexes() does the same on the
create_all startup path. Idempotent both ways.

Revision ID: b4c5d6e7f8a9
Revises: a3b4c5d6e7f8
Create Date: 2026-09-26
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'b4c5d6e7f8a9'
down_revision: Union[str, Sequence[str], None] = 'a3b4c5d6e7f8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# frozen here (not imported) so this revision never changes meaning
INDEXES = {
    "ix_employees_tenant_id": ("employees", "tenant_id"),
    "ix_campaigns_tenant_id": ("campaigns", "tenant_id"),
    "ix_campaign_targets_campaign_id": ("campaign_targets", "campaign_id"),
    "ix_campaign_targets_tenant_id": ("campaign_targets", "tenant_id"),
    "ix_campaign_scores_campaign_id": ("campaign_scores", "campaign_id"),
    "ix_employee_scores_tenant_id": ("employee_scores", "tenant_id"),
    "ix_interaction_events_campaign_id": ("interaction_events", "campaign_id"),
}


def _present(table: str) -> set[str]:
    return {ix["name"] for ix in sa.inspect(op.get_bind()).get_indexes(table)}


def _fail_fast() -> str | None:
    # DROP/CREATE INDEX needs an exclusive lock on busy tables: on Postgres,
    # give up after 5 s instead of queueing every query behind a long
    # transaction (rerun the upgrade); it rolls back as a whole. Returns the
    # limit in force before, for _restore.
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
    for name, (table, _column) in INDEXES.items():
        if name in _present(table):
            op.drop_index(name, table_name=table)
    _restore(before)


def downgrade() -> None:
    before = _fail_fast()
    for name, (table, column) in INDEXES.items():
        if name not in _present(table):
            op.create_index(name, table, [column], unique=False)
    _restore(before)
