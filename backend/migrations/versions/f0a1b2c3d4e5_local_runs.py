"""local runs: the runs, their drafts and each person's email

Phase 9c, S2 (PLAN_PHASE9C_BUILD.md section 3, migration 2; decisions 1, 2, 4, 6, 20, 34, 44; the user's yes
to N3123; SR-08, SR-17, BD-22; design calls N3133-N3135). Three new tables and their indexes - no change to an
existing table (a local run's rid reuses campaign_targets.gophish_rid, decision 20):

* sim_runs - what marks a campaign as a local run: one row a campaign, gone with it. The department of a
  department run; who created, sent, halted and completed it and when; the run's one draft in flight
  (drafting_since). ix_sim_runs_tenant_id: an organisation's runs.
* ai_drafts - a run's drafts: the kind (main or tier2_fallback), tier and vector; the provider (anthropic or
  simulated) and the status (ready, refused, failed, approved); the models asked and served, the usage per
  attempt and the cost; the stop reason, a refusal's category, an error's kind, the time it took; the gated
  content; the events used; the draft it was kept from (emptied if that one goes) and its date; who made and
  approved it and when. Gone with the run's campaign. ix_ai_drafts_campaign_id, ix_ai_drafts_tenant_id,
  ix_ai_drafts_kept_from_id: the run's drafts, the organisation's approved ones, the copies of one.
* sim_messages - each person's email of a run: the From line, the subject and the body (our frame's parts);
  its draft (emptied if that one goes); when it was sent. One a person and run
  (uq_sim_messages_campaign_employee). Gone with the run's campaign, its target or its person;
  ix_sim_messages_target_id, ix_sim_messages_employee_id, ix_sim_messages_draft_id: their cascades.

downgrade(): FIRST sets campaign_targets.gophish_rid to NULL for the targets of every local run (forget_rids's
rule, app/integrations/recipients.py): the earlier version's beacon records for any rid it knows, whatever the
campaign's status, so an old run's links would record again (SR-17). Then drops the three tables and their
indexes - the runs, drafts and emails are gone; the runs' campaigns, their targets and their events stay, as
ordinary campaigns of the earlier version; nothing else changes.

Revision ID: f0a1b2c3d4e5 Revises: e9f0a1b2c3d4 Create Date: 2026-12-19
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'f0a1b2c3d4e5'
down_revision: Union[str, Sequence[str], None] = 'e9f0a1b2c3d4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

VECTORS = ("link_only", "credential_harvest", "attachment_download", "chatbot", "mixed")   # frozen: models.AttackVector


def upgrade() -> None:
    op.create_table(
        "sim_runs",
        sa.Column("campaign_id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("department", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=200), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sent_by", sa.String(length=200), nullable=True),
        sa.Column("halted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("halted_by", sa.String(length=200), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_by", sa.String(length=200), nullable=True),
        sa.Column("drafting_since", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["campaign_id"], ["campaigns.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.PrimaryKeyConstraint("campaign_id"),
    )
    op.create_index("ix_sim_runs_tenant_id", "sim_runs", ["tenant_id"], unique=False)
    op.create_table(
        "ai_drafts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("campaign_id", sa.String(length=36), nullable=False),
        sa.Column("kind", sa.Enum("main", "tier2_fallback", name="draftkind", native_enum=False, length=20),
                  nullable=False),
        sa.Column("tier", sa.Integer(), nullable=False),
        sa.Column("vector", sa.Enum(*VECTORS, name="attackvector", native_enum=False, length=30), nullable=False),
        sa.Column("provider", sa.Enum("anthropic", "simulated", name="draftprovider", native_enum=False,
                                      length=20), nullable=False),
        sa.Column("status", sa.Enum("ready", "refused", "failed", "approved", name="draftstatus",
                                    native_enum=False, length=20), nullable=False),
        sa.Column("model_asked", sa.String(length=64), nullable=True),
        sa.Column("model_served", sa.String(length=64), nullable=True),
        sa.Column("usage", sa.JSON(), nullable=True),
        sa.Column("cost_micro_usd", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("stop_reason", sa.String(length=40), nullable=True),
        sa.Column("refusal_category", sa.String(length=40), nullable=True),
        sa.Column("error_kind", sa.String(length=40), nullable=True),
        sa.Column("elapsed_ms", sa.Integer(), nullable=True),
        sa.Column("content", sa.JSON(), nullable=True),
        sa.Column("events_used", sa.JSON(), nullable=False),
        sa.Column("kept_from_id", sa.String(length=36), nullable=True),
        sa.Column("kept_from_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=200), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by", sa.String(length=200), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.ForeignKeyConstraint(["campaign_id"], ["campaigns.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["kept_from_id"], ["ai_drafts.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ai_drafts_campaign_id", "ai_drafts", ["campaign_id"], unique=False)
    op.create_index("ix_ai_drafts_tenant_id", "ai_drafts", ["tenant_id"], unique=False)
    op.create_index("ix_ai_drafts_kept_from_id", "ai_drafts", ["kept_from_id"], unique=False)
    op.create_table(
        "sim_messages",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("campaign_id", sa.String(length=36), nullable=False),
        sa.Column("target_id", sa.String(length=36), nullable=False),
        sa.Column("employee_id", sa.String(length=36), nullable=False),
        sa.Column("draft_id", sa.String(length=36), nullable=True),
        sa.Column("sender_name", sa.String(length=200), nullable=False),
        sa.Column("sender_address", sa.String(length=200), nullable=False),
        sa.Column("subject", sa.String(length=200), nullable=False),
        sa.Column("body", sa.JSON(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.ForeignKeyConstraint(["campaign_id"], ["campaigns.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["target_id"], ["campaign_targets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["draft_id"], ["ai_drafts.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("uq_sim_messages_campaign_employee", "sim_messages", ["campaign_id", "employee_id"],
                    unique=True)
    op.create_index("ix_sim_messages_target_id", "sim_messages", ["target_id"], unique=False)
    op.create_index("ix_sim_messages_employee_id", "sim_messages", ["employee_id"], unique=False)
    op.create_index("ix_sim_messages_draft_id", "sim_messages", ["draft_id"], unique=False)


def downgrade() -> None:
    # SR-17: the local runs' rids first (forget_rids's rule) - while sim_runs still says which runs are local
    op.execute(sa.text("UPDATE campaign_targets SET gophish_rid = NULL "
                       "WHERE campaign_id IN (SELECT campaign_id FROM sim_runs)"))
    op.drop_index("ix_sim_messages_draft_id", table_name="sim_messages")
    op.drop_index("ix_sim_messages_employee_id", table_name="sim_messages")
    op.drop_index("ix_sim_messages_target_id", table_name="sim_messages")
    op.drop_index("uq_sim_messages_campaign_employee", table_name="sim_messages")
    op.drop_table("sim_messages")
    op.drop_index("ix_ai_drafts_kept_from_id", table_name="ai_drafts")
    op.drop_index("ix_ai_drafts_tenant_id", table_name="ai_drafts")
    op.drop_index("ix_ai_drafts_campaign_id", table_name="ai_drafts")
    op.drop_table("ai_drafts")
    op.drop_index("ix_sim_runs_tenant_id", table_name="sim_runs")
    op.drop_table("sim_runs")
