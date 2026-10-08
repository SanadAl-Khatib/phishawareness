"""service tokens: what the organisation's scripts sign in with

Phase 6a-1 (Gate 1 Q4; decision "Sessions": scripts use service tokens, never
a person's session):

* service_tokens - one organisation, a name, named scopes (JSON list), a
  fixed expiry, last use, revocation. Only the SHA-256 of the raw token is
  stored (unique). Deleted with their organisation.

downgrade(): drops the table (the tokens stop working).

Revision ID: f8a9b0c1d2e3
Revises: e7f8a9b0c1d2
Create Date: 2026-10-08
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'f8a9b0c1d2e3'
down_revision: Union[str, Sequence[str], None] = 'e7f8a9b0c1d2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "service_tokens",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("scopes", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("uq_service_tokens_token_hash", "service_tokens", ["token_hash"],
                    unique=True)
    op.create_index("ix_service_tokens_tenant_id", "service_tokens", ["tenant_id"],
                    unique=False)


def downgrade() -> None:
    op.drop_index("ix_service_tokens_tenant_id", table_name="service_tokens")
    op.drop_index("uq_service_tokens_token_hash", table_name="service_tokens")
    op.drop_table("service_tokens")
