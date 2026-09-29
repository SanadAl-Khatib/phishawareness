"""Alembic environment, wired to the app's models and settings."""

import os
import sys
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.config import settings  # noqa: E402
from app.db import maintenance, models  # noqa: F401,E402  (models: registers the tables)
from app.db.base import Base  # noqa: E402
from app.db.types import render_migration_item  # noqa: E402

config = context.config
if "connection" not in config.attributes:
    # configparser reads `%` as interpolation: an URL-encoded password
    # (p%40ss) would stop the command with the whole URL in the error.
    # Startup (app.db.migrate) passes its own connection and needs no URL.
    config.set_main_option("sqlalchemy.url", settings.DATABASE_URL.replace("%", "%%"))

# Alembic's own logging setup is for the command line: at app startup
# (app.db.migrate passes a connection) it would replace the root logger's
# handlers and levels.
if config.config_file_name is not None and "connection" not in config.attributes:
    # never silence loggers that already exist (the app's, when Alembic runs
    # in-process, e.g. from a script or a test)
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(url=url, target_metadata=target_metadata,
                      literal_binds=True, dialect_opts={"paramstyle": "named"},
                      render_as_batch=True, render_item=render_migration_item)
    with context.begin_transaction():
        context.run_migrations()


def _run_on(connection) -> None:
    sqlite = connection.dialect.name == "sqlite"
    if sqlite:
        # Batch migrations rebuild a table by copy, drop and rename; with
        # foreign keys enforced (app.db.base) dropping a referenced table
        # fails. SQLite only accepts this outside a transaction.
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        connection.commit()
    try:
        context.configure(connection=connection, target_metadata=target_metadata,
                          render_as_batch=True, render_item=render_migration_item)
        with context.begin_transaction():
            # Postgres: no statement time limit, lock waits bounded (a no-op
            # on SQLite) - the same limits as the ensure_* steps
            maintenance.ddl_limits(connection)
            context.run_migrations()
    finally:
        if sqlite:
            # a connection handed in by app.db.migrate goes back to the app's
            # pool: it must enforce foreign keys again
            connection.commit()
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")
            connection.commit()


def run_migrations_online() -> None:
    connection = config.attributes.get("connection")
    if connection is not None:        # startup (app.db.migrate) passes its own
        _run_on(connection)
        return
    from app.db.migrate import migration_lock
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    # the command line (USE_ALEMBIC=1) waits for a starting instance's
    # migration like a second instance would (startup holds the lock itself)
    with connectable.connect() as connection, migration_lock(connection):
        _run_on(connection)


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
