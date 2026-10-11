"""two-step sign-in: wrong codes counted over a day, and locks that get longer

Phase 6b review S1 (the user's decision of 2026-10-11). Ten wrong codes in
fifteen minutes lock an account's code checks - nine every quarter of an hour
never did. user_totp gains:

* failed_day_count / failed_day_since - the same count over a day: a guesser
  who stays under the quick count is locked too.
* lock_level - how many locks have followed each other within a day of the
  last one's end (`locked_until`, which is kept once the lock is over): each
  lasts longer than the one before.

Every account starts at zero: what was counted before the upgrade stays as it
is, and a lock that is running goes on to its end.

downgrade(): drops the three columns - the quick count and its fifteen-minute
lock work as before.

Revision ID: b0c1d2e3f4a5
Revises: a9b0c1d2e3f4
Create Date: 2026-10-11
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'b0c1d2e3f4a5'
down_revision: Union[str, Sequence[str], None] = 'a9b0c1d2e3f4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("user_totp", sa.Column("failed_day_count", sa.Integer(), nullable=False,
                                         server_default="0"))
    op.add_column("user_totp", sa.Column("failed_day_since", sa.DateTime(timezone=True),
                                         nullable=True))
    op.add_column("user_totp", sa.Column("lock_level", sa.Integer(), nullable=False,
                                         server_default="0"))


def downgrade() -> None:
    with op.batch_alter_table("user_totp") as batch:
        batch.drop_column("lock_level")
        batch.drop_column("failed_day_since")
        batch.drop_column("failed_day_count")
