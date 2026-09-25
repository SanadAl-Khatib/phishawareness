"""SQLAlchemy engine, session factory, and declarative base.

Works against Postgres (production, via Docker) and SQLite (tests/local).
We avoid Postgres-only column types so the same models run on both.
"""

from __future__ import annotations

import sqlite3

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    pass


@event.listens_for(Engine, "connect")
def _sqlite_foreign_keys(dbapi_conn, _record):
    """SQLite ignores FOREIGN KEY clauses unless each connection turns them
    on (audit H15); Postgres always enforces them. Registered on every
    Engine so test and migration engines behave the same way."""
    if isinstance(dbapi_conn, sqlite3.Connection):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()


_connect_args = {}
if settings.DATABASE_URL.startswith("sqlite"):
    _connect_args = {"check_same_thread": False}

engine = create_engine(
    settings.DATABASE_URL,
    connect_args=_connect_args,
    pool_pre_ping=True,
    future=True,
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db():
    """FastAPI dependency: yields a session and always closes it."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db(bind=None):
    """Create all tables. In production, prefer Alembic migrations; this is
    used for the SQLite dev/test path and first-run bootstrap.

    create_all() only ever creates missing TABLES, so a constraint added to a
    model never reaches a table that already exists; ensure_roster_integrity()
    applies the one-employee-per-email rule (merging any duplicates into the
    oldest record first) to such databases, and is a no-op afterwards."""
    from app.db import models  # noqa: F401  (ensure models are imported)
    from app.db.maintenance import (
        ensure_recipient_binding, ensure_roster_integrity, ensure_score_cache_unique)
    bind = bind or engine
    Base.metadata.create_all(bind=bind)
    ensure_roster_integrity(bind)
    ensure_recipient_binding(bind)
    ensure_score_cache_unique(bind)
