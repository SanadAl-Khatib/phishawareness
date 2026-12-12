"""The portal on Postgres (PORTAL_DATABASE_URL may name one): a NUL character (0x00) in a request's
text never reaches it (Phase 8, review S56-2, N1806) - psycopg2 refuses a str holding a NUL with a
ValueError, a 500, and the employees' sign-in looks the address up before any account is known. The
cases of test_nul_refused.py, on Postgres.

Run only with TEST_POSTGRES_URL set, as the backend's test_postgres.py - a throwaway database (its
name ends in _ci or _test); the portal's tables are made in a schema of their own there, dropped at
the end. CI's postgres job runs it after the backend's (N1810):

    TEST_POSTGRES_URL=postgresql+psycopg2://... pytest app/tests/test_nul_refused_on_postgres.py
"""
import os

import pytest

PG = os.environ.get("TEST_POSTGRES_URL")
if not PG:
    pytest.skip("TEST_POSTGRES_URL is not set (CI's Postgres job)", allow_module_level=True)

from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

import app.db as dbm  # noqa: E402
from app.tests import nul_cases  # noqa: E402

SCHEMA = "portal_nul_ci"


@pytest.fixture(scope="module", autouse=True)
def _postgres():
    """The portal on Postgres for this module only - its tables in a schema of their own (the autouse
    _reset_db makes them for each test, as on SQLite) - then the shared engine put back and the schema
    dropped."""
    name = make_url(PG).database or ""
    if not name.endswith(("_ci", "_test")):
        pytest.fail(f"refusing to run against database {name!r}: TEST_POSTGRES_URL must name a "
                    "throwaway database ending in _ci or _test")
    owner = create_engine(PG, future=True)
    with owner.begin() as c:
        c.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
        c.execute(text(f"CREATE SCHEMA {SCHEMA}"))
    old_engine, old_bind = dbm.engine, dbm.SessionLocal.kw.get("bind")
    dbm.engine = create_engine(PG, connect_args={"options": f"-c search_path={SCHEMA}"}, future=True)
    dbm.SessionLocal.configure(bind=dbm.engine)
    try:
        yield
    finally:
        dbm.engine.dispose()
        dbm.engine = old_engine
        dbm.SessionLocal.configure(bind=old_bind)
        with owner.begin() as c:
            c.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
        owner.dispose()


def test_the_database_is_postgres():
    assert dbm.engine.dialect.name == "postgresql"


@pytest.mark.parametrize("case", nul_cases.ENGINE, ids=lambda case: case.__name__)
def test_the_engine_gives_no_text_with_a_nul_to_postgres(case):
    case()


@pytest.mark.parametrize("case", nul_cases.THROUGH_THE_APP, ids=lambda case: case.__name__)
def test_a_request_whose_text_holds_a_nul_is_refused_on_postgres(fake_pa, case):
    case()
