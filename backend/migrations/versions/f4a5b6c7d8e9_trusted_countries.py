"""trusted countries: an organisation's setting, allowances, the day trust, remembered lookups

Phase 7b (design calls N185, N188, N191, N204, N209, N212). New tables and one
new nullable column - no batch-alter of a table (SQLite would rebuild it):

* sign_in_countries - an organisation's setting, one row per organisation
  (no row = Off): the mode (off / alert / block), the trusted countries (ISO
  codes), the organisation's time zone (IANA), the second source's tick box,
  who saved it and when. Deleted with the organisation.
* sign_in_allowances - "Allow until <date>" given to a person after a blocked
  sign-in: the scope ("listed" with its countries, or "any"), until when, who
  gave it and when, who removed it and when, and the "To review" entry it was
  given on - which the 90-day cleanup may delete first (SET NULL). Deleted
  with the account. ix_sign_in_allowances_active: a person's allowances not
  removed, by their end.
* devices.trusted_until - a right code on a network inside a trusted country
  trusts the device until the end of that day (N188).
* network_countries - what the lookup service answered for a network (/24,
  /48), remembered for a day (N204); the cleanup deletes rows older than 7 days.

The sign-in events' kinds are plain strings (VARCHAR(30), no check): the new
kinds come with the code that writes them.

downgrade(): drops the three tables and the column - the settings, the
allowances, the day trust and the remembered answers are gone; every account,
device and event stays.

Revision ID: f4a5b6c7d8e9
Revises: e3f4a5b6c7d8
Create Date: 2026-11-14
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'f4a5b6c7d8e9'
down_revision: Union[str, Sequence[str], None] = 'e3f4a5b6c7d8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# frozen here (not imported) so this revision never changes meaning
ACTIVE = "removed_at IS NULL"


def upgrade() -> None:
    op.create_table(
        "sign_in_countries",
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("mode", sa.Enum("off", "alert", "block", name="countrymode", native_enum=False, length=10),
                  nullable=False),
        sa.Column("countries", sa.JSON(), nullable=False),
        sa.Column("time_zone", sa.String(length=64), nullable=True),
        sa.Column("second_source", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by", sa.String(length=200), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("tenant_id"),
    )
    op.create_table(
        "sign_in_allowances",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("scope", sa.Enum("listed", "any", name="allowancescope", native_enum=False, length=10),
                  nullable=False),
        sa.Column("countries", sa.JSON(), nullable=True),
        sa.Column("until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("granted_by", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("removed_by", sa.String(length=200), nullable=True),
        sa.Column("event_id", sa.String(length=36), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["event_id"], ["sign_in_events.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_sign_in_allowances_active", "sign_in_allowances", ["user_id", "until"], unique=False,
                    sqlite_where=sa.text(ACTIVE), postgresql_where=sa.text(ACTIVE))
    op.create_index("ix_sign_in_allowances_event_id", "sign_in_allowances", ["event_id"], unique=False)
    op.add_column("devices", sa.Column("trusted_until", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "network_countries",
        sa.Column("network", sa.String(length=50), nullable=False),
        sa.Column("country", sa.String(length=2), nullable=True),
        sa.Column("flag", sa.String(length=20), nullable=True),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("network"),
    )
    op.create_index("ix_network_countries_answered_at", "network_countries", ["answered_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_network_countries_answered_at", table_name="network_countries")
    op.drop_table("network_countries")
    with op.batch_alter_table("devices") as batch:
        batch.drop_column("trusted_until")
    op.drop_index("ix_sign_in_allowances_event_id", table_name="sign_in_allowances")
    op.drop_index("ix_sign_in_allowances_active", table_name="sign_in_allowances")
    op.drop_table("sign_in_allowances")
    op.drop_table("sign_in_countries")
