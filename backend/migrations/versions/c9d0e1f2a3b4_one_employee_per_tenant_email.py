"""one employee per tenant email

Makes (tenant_id, email) unique on employees (audit H10), after trimming and
lower-casing every stored email and merging duplicates into the OLDEST
record - see app/db/maintenance.py for exactly what a merge does; each one is
written to the tenant's audit log. Also adds a composite (tenant_id,
external_ref) index on campaigns, the pair every GoPhish webhook, sync and
beacon lookup filters on.

The uniqueness is a unique INDEX, not a constraint - the same object the
models declare and app/db/maintenance.ensure_roster_integrity() builds for
databases created without Alembic, so a database can move between the two
paths without drifting or colliding on the name.

Idempotent: anything already present is left alone. The merge is one-way:
downgrade() drops the index, but a merged person cannot be split back apart.

Revision ID: c9d0e1f2a3b4
Revises: b8c9d0e1f2a3
Create Date: 2026-09-25

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'c9d0e1f2a3b4'
down_revision: Union[str, Sequence[str], None] = 'b8c9d0e1f2a3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

EMAIL_UNIQUE = "uq_employees_tenant_email"
CAMPAIGN_REF_INDEX = "ix_campaigns_tenant_external_ref"


def _index_names(insp, table):
    return {ix["name"] for ix in insp.get_indexes(table)}


def upgrade() -> None:
    # app/ is on sys.path via migrations/env.py
    from app.db.maintenance import (
        employee_email_is_unique,
        merge_duplicate_employees,
        normalise_employee_emails,
    )
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not employee_email_is_unique(insp):
        normalise_employee_emails(bind)
        merge_duplicate_employees(bind)
        op.create_index(EMAIL_UNIQUE, "employees", ["tenant_id", "email"], unique=True)
    if CAMPAIGN_REF_INDEX not in _index_names(insp, "campaigns"):
        op.create_index(CAMPAIGN_REF_INDEX, "campaigns", ["tenant_id", "external_ref"])


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if CAMPAIGN_REF_INDEX in _index_names(insp, "campaigns"):
        op.drop_index(CAMPAIGN_REF_INDEX, table_name="campaigns")
    if EMAIL_UNIQUE in _index_names(insp, "employees"):
        op.drop_index(EMAIL_UNIQUE, table_name="employees")
