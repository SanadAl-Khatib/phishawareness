"""the AI provider: the install's Claude key, the organisations allowed, the day counts

Phase 9c, S1 (PLAN_PHASE9C_BUILD.md section 3, migration 1; decisions 5, 7, 13, 37; SR-08, SR-12; design calls
N3130-N3132). Three new tables - no change to an existing one:

* ai_provider - ONE row for the whole install, its id always "install" (models.AI_PROVIDER_ROW): a second first
  save meets the primary key. The provider (anthropic); the model (claude-opus-5-5 at first); the super admin's
  Claude key, encrypted like every secret column (TEXT; models.py maps it deferred with raiseload), who set it and
  when; the three caps - people per run (10), drafts a day (50), US cents a day (500); who saved last and when; the
  last Test (when, whether it answered, how long, with which model, a status word); the install's two Claude calls
  in flight (call_slot_a_at, call_slot_b_at: free when empty or older than 5 minutes).
* ai_provider_tenants - an organisation the super admin allowed to draft with Claude; who ticked it and when.
  Deleted with the organisation.
* ai_days - one row a UTC day: the drafts counted, the settled cost and the worst cases reserved for the calls in
  flight, in millionths of a US dollar. The upkeep's cleanup deletes rows older than 90 days.

downgrade(): drops the three tables - the key, the ticks and the counts are gone - WITHOUT reading the key (no
decryption: a key saved under another ENCRYPTION_KEY never stops the way back); every organisation, account,
campaign and score stays.

Revision ID: e9f0a1b2c3d4
Revises: d8e9f0a1b2c3
Create Date: 2026-12-19
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'e9f0a1b2c3d4'
down_revision: Union[str, Sequence[str], None] = 'd8e9f0a1b2c3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ai_provider",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("provider", sa.Enum("anthropic", name="aiproviderkind", native_enum=False, length=20),
                  nullable=False, server_default="anthropic"),
        sa.Column("model", sa.String(length=64), nullable=False, server_default="claude-opus-5-5"),
        sa.Column("api_key", sa.Text(), nullable=True),
        sa.Column("key_set_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("key_set_by", sa.String(length=200), nullable=True),
        sa.Column("per_run_cap", sa.Integer(), nullable=False, server_default=sa.text("10")),
        sa.Column("daily_draft_cap", sa.Integer(), nullable=False, server_default=sa.text("50")),
        sa.Column("daily_cost_cap_cents", sa.Integer(), nullable=False, server_default=sa.text("500")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by", sa.String(length=200), nullable=True),
        sa.Column("last_test_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_test_ok", sa.Boolean(), nullable=True),
        sa.Column("last_test_ms", sa.Integer(), nullable=True),
        sa.Column("last_test_model", sa.String(length=64), nullable=True),
        sa.Column("last_test_detail", sa.String(length=120), nullable=True),
        sa.Column("call_slot_a_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("call_slot_b_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "ai_provider_tenants",
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("ticked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ticked_by", sa.String(length=200), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("tenant_id"),
    )
    op.create_table(
        "ai_days",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("drafts", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("cost_micro_usd", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("reserved_micro_usd", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.PrimaryKeyConstraint("day"),
    )


def downgrade() -> None:
    op.drop_table("ai_days")
    op.drop_table("ai_provider_tenants")
    op.drop_table("ai_provider")
