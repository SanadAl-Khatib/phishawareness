"""campaign recipient binding

Binds landing-page beacon events to a GoPhish recipient (audit C2) and
records real campaigns' recipients (H11):

* campaign_targets.gophish_rid - GoPhish's random per-recipient id, the only
  key the public beacon may identify someone by;
* one target per (campaign, employee), and one owner per (tenant, rid);
* beacon_pending - beacon events for a rid GoPhish hasn't reported yet,
  applied when it does (kept a day at most, capped per tenant).

Idempotent: anything already present (e.g. a database built by create_all
after this change) is left alone.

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
PENDING_INDEX = "ix_beacon_pending_tenant_rid"


def upgrade() -> None:
    # app/ is on sys.path via migrations/env.py
    from app.db.maintenance import dedupe_campaign_targets
    bind = op.get_bind()
    insp = sa.inspect(bind)
    cols = {c["name"] for c in insp.get_columns("campaign_targets")}
    uniques = {uc["name"] for uc in insp.get_unique_constraints("campaign_targets")}
    if PAIR_UNIQUE not in uniques:
        dedupe_campaign_targets(bind)
    with op.batch_alter_table("campaign_targets") as batch:
        if "gophish_rid" not in cols:
            batch.add_column(sa.Column("gophish_rid", sa.String(64), nullable=True))
        if PAIR_UNIQUE not in uniques:
            batch.create_unique_constraint(PAIR_UNIQUE, ["campaign_id", "employee_id"])
        if RID_UNIQUE not in uniques:
            batch.create_unique_constraint(RID_UNIQUE, ["tenant_id", "gophish_rid"])

    if "beacon_pending" not in insp.get_table_names():
        op.create_table(
            "beacon_pending",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
            sa.Column("gophish_rid", sa.String(64), nullable=False),
            sa.Column("events", sa.JSON(), nullable=False),
            sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(PENDING_INDEX, "beacon_pending", ["tenant_id", "gophish_rid"])


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if "beacon_pending" in insp.get_table_names():
        op.drop_index(PENDING_INDEX, table_name="beacon_pending")
        op.drop_table("beacon_pending")
    uniques = {uc["name"] for uc in insp.get_unique_constraints("campaign_targets")}
    cols = {c["name"] for c in insp.get_columns("campaign_targets")}
    with op.batch_alter_table("campaign_targets") as batch:
        if RID_UNIQUE in uniques:
            batch.drop_constraint(RID_UNIQUE, type_="unique")
        if PAIR_UNIQUE in uniques:
            batch.drop_constraint(PAIR_UNIQUE, type_="unique")
        if "gophish_rid" in cols:
            batch.drop_column("gophish_rid")
