"""Bring the database schema to the newest Alembic revision at startup
(Phase 4b-2): schema changes live in one place - the migrations.

* An empty database, or one Alembic already manages: `upgrade head`.
* A database built by the old create_all startup (tables, no
  alembic_version): converted once - the frozen ensure_* helpers bring it
  to the schema of LEGACY_BASELINE, which is stamped, then `upgrade head`
  applies anything newer.

On Postgres a session advisory lock keeps two instances that start at the
same time from migrating together; the second waits, then finds nothing
to do. USE_ALEMBIC=1 skips all of this (an operator runs Alembic).
"""
from __future__ import annotations

import logging
from pathlib import Path

import sqlalchemy as sa
from alembic import command
from alembic.config import Config

log = logging.getLogger(__name__)

BACKEND = Path(__file__).resolve().parents[2]
# The head when the create_all startup path was retired: the ensure_* helpers
# produce exactly this schema, and only these tables.
LEGACY_BASELINE = "b4c5d6e7f8a9"
LEGACY_TABLES = ("tenants", "company_profiles", "company_events", "employees", "campaigns",
                 "campaign_targets", "beacon_pending", "interaction_events", "campaign_scores",
                 "employee_scores", "users", "audit_log")
_ADVISORY_KEY = 7_154_302_981          # arbitrary, fixed: "phishawareness schema"


def alembic_config(connection) -> Config:
    """An Alembic config that runs on `connection` (migrations/env.py)."""
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    cfg.attributes["connection"] = connection
    return cfg


def _convert_legacy(engine) -> None:
    from app.db import maintenance as mt
    from app.db import models  # noqa: F401  (registers the tables on Base.metadata)
    from app.db.base import Base
    Base.metadata.create_all(bind=engine,
                             tables=[Base.metadata.tables[t] for t in LEGACY_TABLES])
    for step in (mt.ensure_roster_integrity, mt.ensure_recipient_binding,
                 mt.ensure_score_cache_unique, mt.ensure_audit_tenant_fk,
                 mt.ensure_employee_lifecycle, mt.ensure_no_redundant_indexes):
        step(engine)


def migrate_to_head(engine=None) -> str:
    """Run at startup. Returns what it did: "upgraded" or "converted"."""
    if engine is None:
        from app.db import base
        engine = base.engine
    postgres = engine.dialect.name == "postgresql"
    with engine.connect() as conn:
        if postgres:
            conn.execute(sa.text("SELECT pg_advisory_lock(:k)"), {"k": _ADVISORY_KEY})
            conn.commit()
        try:
            tables = set(sa.inspect(conn).get_table_names())
            legacy = bool(tables) and "alembic_version" not in tables
            conn.commit()                  # end the read: the conversion writes elsewhere
            cfg = alembic_config(conn)
            if legacy:
                log.warning("database has no migration history: bringing it to revision %s "
                            "and stamping it (once)", LEGACY_BASELINE)
                _convert_legacy(engine)
                command.stamp(cfg, LEGACY_BASELINE)
            command.upgrade(cfg, "head")
            conn.commit()
        finally:
            if postgres:
                conn.execute(sa.text("SELECT pg_advisory_unlock(:k)"), {"k": _ADVISORY_KEY})
                conn.commit()
    return "converted" if legacy else "upgraded"
