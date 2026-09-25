"""campaign recipient binding

Binds landing-page beacon events to a GoPhish recipient (audit C2) and
records real campaigns' recipients (H11):

* campaign_targets.gophish_rid - GoPhish's random per-recipient id, the only
  key the public beacon may identify someone by;
* one target per (campaign, employee), and one owner per (tenant, rid);
* beacon_pending - beacon events for a rid GoPhish hasn't reported yet,
  applied when it does (kept a day at most, capped per tenant);
* ix_interaction_events_dedupe - the "stored already?" lookup every
  ingestion path makes (M4).

Uniqueness is expressed as unique INDEXES, matching the models and
app/db/maintenance.ensure_recipient_binding() (the create_all startup path),
so a database can move between the two without drifting or colliding.

Idempotent: anything already present is left alone.

Revision ID: d0e1f2a3b4c5
Revises: c9d0e1f2a3b4
Create Date: 2026-09-25

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd0e1f2a3b4c5'
down_revision: Union[str, Sequence[str], None] = 'c9d0e1f2a3b4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

PAIR_UNIQUE = "uq_campaign_targets_campaign_employee"
RID_UNIQUE = "uq_campaign_targets_tenant_rid"
DEDUPE_INDEX = "ix_interaction_events_dedupe"
PENDING_RID_INDEX = "ix_beacon_pending_tenant_rid"
PENDING_AGE_INDEX = "ix_beacon_pending_tenant_received"


def _index_names(insp, table):
    return {ix["name"] for ix in insp.get_indexes(table)}


def upgrade() -> None:
    # app/ is on sys.path via migrations/env.py
    from app.db.maintenance import dedupe_campaign_targets, unique_column_sets
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if "gophish_rid" not in {c["name"] for c in insp.get_columns("campaign_targets")}:
        op.add_column("campaign_targets", sa.Column("gophish_rid", sa.String(64), nullable=True))
    unique = unique_column_sets(insp, "campaign_targets")
    if ("campaign_id", "employee_id") not in unique:
        dedupe_campaign_targets(bind)
        op.create_index(PAIR_UNIQUE, "campaign_targets", ["campaign_id", "employee_id"],
                        unique=True)
    if ("tenant_id", "gophish_rid") not in unique:
        op.create_index(RID_UNIQUE, "campaign_targets", ["tenant_id", "gophish_rid"],
                        unique=True)
    if DEDUPE_INDEX not in _index_names(insp, "interaction_events"):
        op.create_index(DEDUPE_INDEX, "interaction_events",
                        ["campaign_id", "employee_id", "event_type", "occurred_at"])

    if "beacon_pending" not in insp.get_table_names():
        op.create_table(
            "beacon_pending",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
            sa.Column("gophish_rid", sa.String(64), nullable=False),
            sa.Column("events", sa.JSON(), nullable=False),
            sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(PENDING_RID_INDEX, "beacon_pending", ["tenant_id", "gophish_rid"])
        op.create_index(PENDING_AGE_INDEX, "beacon_pending", ["tenant_id", "received_at"])


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if "beacon_pending" in insp.get_table_names():
        op.drop_table("beacon_pending")            # drops its indexes with it
    if DEDUPE_INDEX in _index_names(insp, "interaction_events"):
        op.drop_index(DEDUPE_INDEX, table_name="interaction_events")
    for name in (RID_UNIQUE, PAIR_UNIQUE):
        if name in _index_names(insp, "campaign_targets"):
            op.drop_index(name, table_name="campaign_targets")
    if "gophish_rid" in {c["name"] for c in insp.get_columns("campaign_targets")}:
        with op.batch_alter_table("campaign_targets") as batch:
            batch.drop_column("gophish_rid")
