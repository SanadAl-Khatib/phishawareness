"""unique score cache

One cached score per employee and per (campaign, employee) (audit H14): two
overlapping recomputes could each delete only the rows they saw and both
insert, leaving duplicates that dashboards read at random. Older databases
are de-duplicated first, keeping the newest row (the cache is rebuilt by the
next recompute anyway).

Unique INDEXES under the same names as the models and
app/db/maintenance.ensure_score_cache_unique() (the create_all startup path).
Idempotent: anything already present is left alone.

Revision ID: e1f2a3b4c5d6
Revises: d0e1f2a3b4c5
Create Date: 2026-09-26

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'e1f2a3b4c5d6'
down_revision: Union[str, Sequence[str], None] = 'd0e1f2a3b4c5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # app/ is on sys.path via migrations/env.py
    from app.db.maintenance import SCORE_CACHE_UNIQUE, dedupe_score_cache, unique_column_sets
    bind = op.get_bind()
    insp = sa.inspect(bind)
    for table, name, key in SCORE_CACHE_UNIQUE:
        if key not in unique_column_sets(insp, table):
            dedupe_score_cache(bind, table, key)
            op.create_index(name, table, list(key), unique=True)


def downgrade() -> None:
    from app.db.maintenance import SCORE_CACHE_UNIQUE
    insp = sa.inspect(op.get_bind())
    for table, name, _ in SCORE_CACHE_UNIQUE:
        if name in {ix["name"] for ix in insp.get_indexes(table)}:
            op.drop_index(name, table_name=table)
