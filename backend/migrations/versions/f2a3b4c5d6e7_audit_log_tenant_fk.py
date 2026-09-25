"""audit log tenant foreign key

audit_log.tenant_id becomes a foreign key to tenants (audit L6). Rows naming
a tenant that no longer exists keep their entry but lose the dangling id.
The same key app/db/maintenance.ensure_audit_tenant_fk() adds on the
create_all startup path. Idempotent.

Revision ID: f2a3b4c5d6e7
Revises: e1f2a3b4c5d6
Create Date: 2026-09-26

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'f2a3b4c5d6e7'
down_revision: Union[str, Sequence[str], None] = 'e1f2a3b4c5d6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # app/ is on sys.path via migrations/env.py
    from app.db.maintenance import add_audit_tenant_fk, audit_tenant_fk_missing
    bind = op.get_bind()
    if audit_tenant_fk_missing(sa.inspect(bind)):
        add_audit_tenant_fk(bind)


def downgrade() -> None:
    from app.db.models import AUDIT_TENANT_FK
    if not any(fk["name"] == AUDIT_TENANT_FK
               for fk in sa.inspect(op.get_bind()).get_foreign_keys("audit_log")):
        return
    with op.batch_alter_table("audit_log") as batch:
        batch.drop_constraint(AUDIT_TENANT_FK, type_="foreignkey")
