"""employee lifecycle

People who leave the directory are marked inactive instead of lingering in
scores and targeting forever, and are matched by the directory's own stable
id so a changed email updates the same record (audit M6):

* employees.active (NOT NULL, default true) and employees.deactivated_at;
* employees.directory_id (Entra object id / AD objectGUID), unique per
  tenant (a unique INDEX, like the other uniqueness rules).

The same objects app/db/maintenance.ensure_employee_lifecycle() adds on the
create_all startup path. Idempotent.

Revision ID: a3b4c5d6e7f8
Revises: f2a3b4c5d6e7
Create Date: 2026-09-26

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a3b4c5d6e7f8'
down_revision: Union[str, Sequence[str], None] = 'f2a3b4c5d6e7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INDEX = "uq_employees_tenant_directory_id"


def upgrade() -> None:
    # app/ is on sys.path via migrations/env.py
    from app.db.maintenance import unique_column_sets
    insp = sa.inspect(op.get_bind())
    cols = {c["name"] for c in insp.get_columns("employees")}
    with op.batch_alter_table("employees") as batch:
        if "active" not in cols:
            batch.add_column(sa.Column("active", sa.Boolean(), nullable=False,
                                       server_default=sa.true()))
        if "deactivated_at" not in cols:
            batch.add_column(sa.Column("deactivated_at", sa.DateTime(timezone=True),
                                       nullable=True))
        if "directory_id" not in cols:
            batch.add_column(sa.Column("directory_id", sa.String(100), nullable=True))
    if ("tenant_id", "directory_id") not in unique_column_sets(sa.inspect(op.get_bind()),
                                                               "employees"):
        op.create_index(INDEX, "employees", ["tenant_id", "directory_id"], unique=True)


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if INDEX in {ix["name"] for ix in insp.get_indexes("employees")}:
        op.drop_index(INDEX, table_name="employees")
    cols = {c["name"] for c in insp.get_columns("employees")}
    with op.batch_alter_table("employees") as batch:
        for name in ("directory_id", "deactivated_at", "active"):
            if name in cols:
                batch.drop_column(name)
