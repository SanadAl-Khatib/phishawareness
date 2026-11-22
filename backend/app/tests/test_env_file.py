"""The backend reads backend/.env (python-dotenv; a variable already set
wins), and the test suites never do: a developer's .env - the keys
make_local_secrets.py generates, a real DATABASE_URL - must not reach a test
(Phase 5d, N8). USE_DOTENV=0 skips the file."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]

# replaces only the file read itself (python-dotenv), never the real .env
_PROBE = ("import dotenv; seen = []; "
          "dotenv.load_dotenv = lambda path, *a, **k: seen.append((str(path), k.get('override', False))); "
          "import app.config; print(seen)")


def _files_read(**env):
    run_env = {k: v for k, v in os.environ.items() if k != "USE_DOTENV"}
    run_env.update(env)
    r = subprocess.run([sys.executable, "-c", _PROBE], env=run_env, cwd=BACKEND,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def test_the_backend_reads_its_own_env_file_without_overriding_set_variables():
    assert _files_read() == str([(str(BACKEND / ".env"), False)])


@pytest.mark.parametrize("off", ["0", "false", "no", "off", " FALSE "])
def test_use_dotenv_off_reads_no_file(off):
    assert _files_read(USE_DOTENV=off) == "[]"


def test_the_test_suite_switches_the_env_file_off():
    """conftest sets it before any app module is imported, and every
    subprocess a test starts inherits it."""
    assert os.environ["USE_DOTENV"] == "0"
