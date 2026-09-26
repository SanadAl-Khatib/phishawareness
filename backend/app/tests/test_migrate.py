"""
Startup schema management (Phase 4b-2): the app brings any database to the
newest migration - an empty one, one Alembic manages, and (once) one built
by the old create_all startup - so schema changes live in migrations only.
"""
import os

os.environ["DATABASE_URL"] = "sqlite://"

from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.pool import StaticPool

import app.db.base as base
from app.db.migrate import LEGACY_TABLES, alembic_config, migrate_to_head


def _engine(tmp_path, **kw):
    return create_engine(f"sqlite:///{tmp_path / 'app.db'}", **kw)


def _revision(eng):
    with eng.connect() as c:
        return c.execute(text("SELECT version_num FROM alembic_version")).scalar()


def _head():
    return ScriptDirectory.from_config(alembic_config(None)).get_current_head()


def _no_drift(eng):
    with eng.connect() as c:
        command.check(alembic_config(c))          # raises on any difference from the models


def test_an_empty_database_is_migrated_to_head(tmp_path):
    eng = _engine(tmp_path)
    assert migrate_to_head(eng) == "upgraded"
    assert _revision(eng) == _head()
    _no_drift(eng)
    assert migrate_to_head(eng) == "upgraded" and _revision(eng) == _head()


def test_a_create_all_database_is_converted_once_and_keeps_its_data(tmp_path):
    eng = _engine(tmp_path)
    base.init_db(eng)                              # the old startup path
    with eng.begin() as c:
        c.execute(text("INSERT INTO tenants (id, name, created_at) "
                       "VALUES ('t-legacy', 'Legacy', '2026-01-01 00:00:00.000000')"))
    assert "alembic_version" not in inspect(eng).get_table_names()
    assert migrate_to_head(eng) == "converted"
    assert _revision(eng) == _head()
    _no_drift(eng)
    with eng.connect() as c:
        assert c.execute(text("SELECT name FROM tenants WHERE id = 't-legacy'")).scalar() == "Legacy"
    assert migrate_to_head(eng) == "upgraded"      # converted only once


def test_a_managed_database_is_upgraded(tmp_path):
    eng = _engine(tmp_path)
    with eng.connect() as c:
        command.upgrade(alembic_config(c), "a3b4c5d6e7f8")
        c.commit()
    assert migrate_to_head(eng) == "upgraded"
    assert _revision(eng) == _head()
    _no_drift(eng)


def test_foreign_keys_stay_enforced_on_the_connection_it_used(tmp_path):
    """env.py turns SQLite foreign keys off for batch table rebuilds; the
    app's pooled connection must get them back."""
    eng = _engine(tmp_path, poolclass=StaticPool)  # one connection, reused
    migrate_to_head(eng)
    with eng.connect() as c:
        assert c.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1


def test_the_legacy_conversion_knows_every_baseline_table():
    assert set(LEGACY_TABLES) <= set(base.Base.metadata.tables)


def test_startup_migrates_the_database(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app.config import settings
    from app.main import app
    eng = _engine(tmp_path)
    monkeypatch.setattr(base, "engine", eng)
    monkeypatch.setattr(settings, "USE_ALEMBIC", False)
    with TestClient(app):                           # runs the lifespan
        pass
    assert _revision(eng) == _head()
