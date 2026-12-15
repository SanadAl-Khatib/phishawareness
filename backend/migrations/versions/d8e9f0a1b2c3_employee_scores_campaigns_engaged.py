"""the stored scores: how many of a person's scored campaigns they engaged with

Phase 9b's fix pass (the manager's N2926 - its F2; the user's answer 6 at Gate 1, "Count failures, this
round"): the portal's sync takes a fresh phishing failure as a rise in the person's count of campaigns
ENGAGED with - a click or deeper. That count is now stored with the scores at each recompute, so it is of the
same moment as campaigns_scored, the HRS and the band. Counted from the events whenever the signal was
served, an engagement not yet in the stored scores went into the portal's kept count at an account's first
sync, and the next sync never saw the count rise. One new nullable column - no batch-alter of a table on
upgrade:

* employee_scores.campaigns_engaged - of the person's scored campaigns, those with at least one engaging
  event (scoring.constants.ENGAGEMENT_EVENTS). NULL - not known - in every row the upgrade finds, until the
  organisation's next recompute (Recompute, the portal's floor write or the nightly step): the portal's sync
  then goes by campaigns_scored, as before (N2921).

downgrade(): drops the column - the counts are gone; every stored score stays.

Revision ID: d8e9f0a1b2c3
Revises: c7d8e9f0a1b2
Create Date: 2026-12-15
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'd8e9f0a1b2c3'
down_revision: Union[str, Sequence[str], None] = 'c7d8e9f0a1b2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("employee_scores", sa.Column("campaigns_engaged", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("employee_scores") as batch:
        batch.drop_column("campaigns_engaged")
