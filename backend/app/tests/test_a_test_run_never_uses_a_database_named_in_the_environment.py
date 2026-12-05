"""A backend test run never uses a database named in the environment (Phase 8, review S56c-1, the
manager's call N1831): the tests' conftest sets DATABASE_URL to the shared in-memory database whatever
the shell holds, as the portal's sets PORTAL_DATABASE_URL. With a default only (D-NEW-2's setdefault),
an exported DATABASE_URL decided the run's database - and the administrators' guide has the real
database's URL exported in backend/ for the migrations: the first module pytest collects imports the
application without setting the URL, the settings read it then, and every test that uses the
application's engine wrote tables, organisations and accounts with the published test password into
it. The Postgres-only tests take theirs from TEST_POSTGRES_URL, on an engine of their own."""
import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]

# a module that imports the application before anything sets DATABASE_URL - as 127 of the suite's do
FIRST_MODULE = '''
import app.db.base as base
from app.config import settings


def test_the_run_meets_the_in_memory_database():
    assert settings.DATABASE_URL == "sqlite://"
    assert base.engine.url.render_as_string(hide_password=False) == "sqlite://"
'''


def test_a_database_named_in_the_environment_never_reaches_a_test_run(tmp_path):
    """A test run whose shell exported DATABASE_URL (a file here) meets the in-memory database, and
    nothing is written to the file named: the conftest is loaded before any test module, as in every
    run (here as a plugin, beside a first module of its own)."""
    mine = tmp_path / "mine.db"
    (tmp_path / "test_first.py").write_text(FIRST_MODULE, encoding="utf-8")
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{mine.as_posix()}"}
    r = subprocess.run([sys.executable, "-m", "pytest", str(tmp_path / "test_first.py"), "-q",
                        "-p", "app.tests.conftest", "-p", "no:cacheprovider",
                        f"--basetemp={tmp_path / 'run'}"],
                       cwd=BACKEND, env=env, capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    assert not mine.exists()
