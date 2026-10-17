"""two-step sign-in: a waiting secret waits half an hour and takes five wrong codes

Phase 6b review S2. The new app's key (replacing an authenticator) waited for
the session's whole life and took any number of wrong codes. user_totp gains:

* pending_since - since when the secret waits (it waits mfa.WAITS_FOR);
* pending_misses - the wrong codes it took (it takes mfa.TRIES_PER_SIGN_IN).

A secret that waits at the upgrade gets no start: it waits no longer (the
next "Change authenticator app", or the next sign-in's set-up, shows a new
one). Nothing else changes.

downgrade(): drops the two columns - a waiting secret then waits as before.

Revision ID: c1d2e3f4a5b6
Revises: b0c1d2e3f4a5
Create Date: 2026-10-17
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'c1d2e3f4a5b6'
down_revision: Union[str, Sequence[str], None] = 'b0c1d2e3f4a5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("user_totp", sa.Column("pending_since", sa.DateTime(timezone=True), nullable=True))
    op.add_column("user_totp", sa.Column("pending_misses", sa.Integer(), nullable=False,
                                         server_default="0"))


def downgrade() -> None:
    with op.batch_alter_table("user_totp") as batch:
        batch.drop_column("pending_misses")
        batch.drop_column("pending_since")
