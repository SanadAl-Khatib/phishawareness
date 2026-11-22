"""trusted countries: the lookup service's days

Phase 7b, step 3b (design calls N208, N254 onward). One new table - no change
to an existing one:

* country_lookup_days - one row per day (UTC): how many questions were sent
  to the lookup service, and how many could not be asked. The daily cap reads
  it, right across processes and restarts (each count is an UPDATE that adds
  one); the daily summary will. The cleanup deletes rows older than 90 days.

downgrade(): drops the table - the counts are gone; nothing else changes.

Revision ID: a5b6c7d8e9f0
Revises: f4a5b6c7d8e9
Create Date: 2026-11-15
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'a5b6c7d8e9f0'
down_revision: Union[str, Sequence[str], None] = 'f4a5b6c7d8e9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "country_lookup_days",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("asked", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("not_asked", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.PrimaryKeyConstraint("day"),
    )


def downgrade() -> None:
    op.drop_table("country_lookup_days")
