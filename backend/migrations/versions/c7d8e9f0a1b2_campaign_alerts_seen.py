"""Campaign alerts: what each account has seen, kept on the server

Phase 8, the user's answer of 30 Nov (N1404: Campaign alerts' "seen" is
remembered on the server, per account; design calls N1650, N1655). One new
table and its two indexes - no batch-alter of a table:

* campaign_alerts_seen - one row per account and campaign (the primary key):
  the campaign's `submitted` figure as the campaigns read serves it to that
  account, at the last opening of Campaign alerts that showed it. No row:
  nothing seen. `tenant_id`: the campaign's organisation. Each key cascades:
  the rows go with their account, their campaign and their organisation.
  ix_campaign_alerts_seen_campaign_id and ix_campaign_alerts_seen_tenant_id:
  the campaign's and the organisation's cascade search by them (the
  account's uses the primary key's first column).

downgrade(): drops the indexes and the table - what each account has seen is
gone; every account, campaign and organisation stays.

Revision ID: c7d8e9f0a1b2
Revises: b6c7d8e9f0a1
Create Date: 2026-12-04
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'c7d8e9f0a1b2'
down_revision: Union[str, Sequence[str], None] = 'b6c7d8e9f0a1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "campaign_alerts_seen",
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("campaign_id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("seen", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["campaign_id"], ["campaigns.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "campaign_id"),
    )
    op.create_index("ix_campaign_alerts_seen_campaign_id", "campaign_alerts_seen", ["campaign_id"], unique=False)
    op.create_index("ix_campaign_alerts_seen_tenant_id", "campaign_alerts_seen", ["tenant_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_campaign_alerts_seen_tenant_id", table_name="campaign_alerts_seen")
    op.drop_index("ix_campaign_alerts_seen_campaign_id", table_name="campaign_alerts_seen")
    op.drop_table("campaign_alerts_seen")
