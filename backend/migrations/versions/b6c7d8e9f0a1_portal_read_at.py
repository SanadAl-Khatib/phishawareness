"""trusted countries: when the portal last read the setting; the allowances' foreign key index

Phase 7b review fixes FX18 and FX27 (design calls N501, N510-N511). One new
nullable column and one index - no batch-alter of a table on upgrade:

* sign_in_countries.portal_read_at - when the organisation's portal last read
  its setting (the portal's proved GET notes it, at most once a minute, and
  always the first read after a change). NULL: no read noted - every row the
  upgrade finds.
* ix_sign_in_allowances_user_id (user_id) - the account's foreign key (ON
  DELETE CASCADE) had only the partial index of the active allowances, which
  a foreign-key search cannot use: SQLite read the whole table at every
  sessions.lock_person, and deleting an account scanned it on both databases.

downgrade(): drops the index and the column - the noted reads are gone; every
setting and allowance stays.

Revision ID: b6c7d8e9f0a1
Revises: a5b6c7d8e9f0
Create Date: 2026-11-23
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'b6c7d8e9f0a1'
down_revision: Union[str, Sequence[str], None] = 'a5b6c7d8e9f0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("sign_in_countries", sa.Column("portal_read_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_sign_in_allowances_user_id", "sign_in_allowances", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_sign_in_allowances_user_id", table_name="sign_in_allowances")
    with op.batch_alter_table("sign_in_countries") as batch:
        batch.drop_column("portal_read_at")
