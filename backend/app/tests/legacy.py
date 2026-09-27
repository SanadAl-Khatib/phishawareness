"""The old create_all startup, frozen at LEGACY_BASELINE - for tests that
build a database "as the app booted it before startup ran Alembic".

init_db() creates tables from TODAY's models, so a database built with it and
then migrated would receive tables and columns that a later migration creates
again ("table already exists"). Tests of old databases build them here, from
app.db.legacy_schema (or from the frozen DDL fixtures), never with init_db().
"""
from app.db import legacy_schema
from app.db.maintenance import (
    ensure_audit_tenant_fk,
    ensure_employee_lifecycle,
    ensure_no_redundant_indexes,
    ensure_recipient_binding,
    ensure_roster_integrity,
    ensure_score_cache_unique,
)


def boot_like_the_old_startup(bind) -> None:
    """What init_db() did while LEGACY_BASELINE was the newest schema: create
    the missing tables, then run the ensure_* steps in the same order."""
    legacy_schema.metadata.create_all(bind=bind)
    ensure_roster_integrity(bind)
    ensure_recipient_binding(bind)
    ensure_score_cache_unique(bind)
    ensure_audit_tenant_fk(bind)
    ensure_employee_lifecycle(bind)
    ensure_no_redundant_indexes(bind)
