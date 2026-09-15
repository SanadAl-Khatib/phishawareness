"""SQLAlchemy engine/session for the portal's own database."""
from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from app.config import settings

_connect_args = (
    {"check_same_thread": False}
    if settings.DATABASE_URL.startswith("sqlite") else {}
)

engine = create_engine(
    settings.DATABASE_URL, connect_args=_connect_args, future=True)
SessionLocal = sessionmaker(
    bind=engine, autoflush=False, autocommit=False, future=True)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from app import models  # noqa: F401  (register mappers)
    Base.metadata.create_all(bind=engine)
    _patch_schema()


def _patch_schema() -> None:
    """create_all() only creates TABLES that don't exist yet - it never adds
    a column to a table that's already on disk. This patches in columns
    added to the model after a table already existed (currently just
    Setting.pa_service_token, replacing the old pa_service_email/
    pa_service_password), so an existing portal.db doesn't need to be
    deleted when the schema grows. SQLite-only (its ALTER TABLE ADD COLUMN
    needs no batch/rebuild dance); a non-SQLite deployment needs a real
    migration tool, which is out of scope for this self-contained service."""
    if not settings.DATABASE_URL.startswith("sqlite"):
        return
    with engine.begin() as conn:
        cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(settings)")}
        if "pa_service_token" not in cols:
            conn.exec_driver_sql("ALTER TABLE settings ADD COLUMN pa_service_token TEXT")
