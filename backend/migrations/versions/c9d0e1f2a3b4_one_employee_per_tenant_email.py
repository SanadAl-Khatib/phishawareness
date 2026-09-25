"""one employee per tenant email

Makes (tenant_id, email) unique on employees (audit H10), after trimming and
lower-casing every stored email and merging duplicates into the OLDEST
record - see app/db/maintenance.py for exactly what a merge does; each one is
written to the tenant's audit log. Also adds a composite (tenant_id,
external_ref) index on campaigns, the pair every GoPhish webhook, sync and
beacon lookup filters on.

Idempotent: a constraint or index that already exists (e.g. a database built
by create_all after this change) is left alone.

The merge is one-way: downgrade() drops the constraint and the index, but a
merged person cannot be split back apart.

Revision ID: c9d0e1f2a3b4
Revises: b8c9d0e1f2a3
Create Date: 2026-09-25

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c9d0e1f2a3b4'
down_revision: Union[str, Sequence[str], None] = 'b8c9d0e1f2a3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

EMAIL_UNIQUE = "uq_employees_tenant_email"
CAMPAIGN_REF_INDEX = "ix_campaigns_tenant_external_ref"


def upgrade() -> None:
    # app/ is on sys.path via migrations/env.py
    from app.db.maintenance import (
        employee_email_is_unique, merge_duplicate_employees, normalise_employee_emails,
    )
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not employee_email_is_unique(insp):
        normalise_employee_emails(bind)
        merge_duplicate_employees(bind)
        with op.batch_alter_table("employees") as batch:
            batch.create_unique_constraint(EMAIL_UNIQUE, ["tenant_id", "email"])
    if CAMPAIGN_REF_INDEX not in {ix["name"] for ix in insp.get_indexes("campaigns")}:
        op.create_index(CAMPAIGN_REF_INDEX, "campaigns", ["tenant_id", "external_ref"])


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if CAMPAIGN_REF_INDEX in {ix["name"] for ix in insp.get_indexes("campaigns")}:
        op.drop_index(CAMPAIGN_REF_INDEX, table_name="campaigns")
    if EMAIL_UNIQUE in {uc["name"] for uc in insp.get_unique_constraints("employees")}:
        with op.batch_alter_table("employees") as batch:
            batch.drop_constraint(EMAIL_UNIQUE, type_="unique")
    elif EMAIL_UNIQUE in {ix["name"] for ix in insp.get_indexes("employees")}:
        op.drop_index(EMAIL_UNIQUE, table_name="employees")
