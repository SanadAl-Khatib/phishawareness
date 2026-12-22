"""the AI provider: a new row starts with Claude Sonnet 5.5

Phase 9c, F-a (the user's answer of 20 December 2026, after the key sitting: "Sonnet 5.5"; design call N3535).
Only the default of ai_provider.model changes, claude-opus-5-5 -> claude-sonnet-5-5: the model a row made without
one starts with. No row changes: an install whose provider is saved keeps its model, whichever it is.

SQLite cannot change a column's default in place: Alembic's batch rebuilds the table there (one row at most), each
value copied as it is stored - the key's bytes too, never decrypted. No other table refers to it. Postgres: one
ALTER COLUMN ... SET DEFAULT.

downgrade(): the default is claude-opus-5-5 again; no row changes - the version before offers both models. A row
saved with Claude Opus 5.6 or Sonnet 5.6 (offered since e1f862c) keeps that too: the version before offers neither, so
another is to be chosen there before the next save.

Revision ID: a2b3c4d5e6f7
Revises: f0a1b2c3d4e5
Create Date: 2026-12-22
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'a2b3c4d5e6f7'
down_revision: Union[str, Sequence[str], None] = 'f0a1b2c3d4e5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _start_with(model: str) -> None:
    with op.batch_alter_table("ai_provider") as batch:
        batch.alter_column("model", existing_type=sa.String(length=64), existing_nullable=False,
                           server_default=model)


def upgrade() -> None:
    _start_with("claude-sonnet-5-5")


def downgrade() -> None:
    _start_with("claude-opus-5-5")
