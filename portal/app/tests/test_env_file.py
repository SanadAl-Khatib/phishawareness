"""The portal reads portal/.env the backend's way (python-dotenv; a variable
already set wins) - scripts/make_local_secrets.py writes this install's
portal keys there - and the test suite never does: PORTAL_USE_DOTENV=0 skips
the file (Phase 5d, N8)."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

PORTAL = Path(__file__).resolve().parents[2]

# replaces only the file read itself (python-dotenv), never the real .env
_PROBE = ("import dotenv; seen = []; "
          "dotenv.load_dotenv = lambda path, *a, **k: seen.append((str(path), k.get('override', False))); "
          "import app.config; print(seen)")


def _files_read(**env):
    run_env = {k: v for k, v in os.environ.items() if k != "PORTAL_USE_DOTENV"}
    run_env.update(env)
    r = subprocess.run([sys.executable, "-c", _PROBE], env=run_env, cwd=PORTAL,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def test_the_portal_reads_its_own_env_file_without_overriding_set_variables():
    assert _files_read() == str([(str(PORTAL / ".env"), False)])


@pytest.mark.parametrize("off", ["0", "false", "no", "off", " FALSE "])
def test_portal_use_dotenv_off_reads_no_file(off):
    assert _files_read(PORTAL_USE_DOTENV=off) == "[]"


def test_the_test_suite_switches_the_env_file_off():
    """conftest sets it before any app module is imported, and every
    subprocess a test starts inherits it."""
    assert os.environ["PORTAL_USE_DOTENV"] == "0"


def test_the_portal_declares_python_dotenv_itself():
    """The portal has its own lock (CI installs only that one): the package
    it now imports is a DIRECT dependency (not only uvicorn[standard]'s),
    locked at the backend's version."""
    direct = (PORTAL / "requirements.in").read_text(encoding="utf-8").split("\n")
    assert "python-dotenv" in [ln.split("#")[0].strip() for ln in direct]
    lock = (PORTAL / "requirements.txt").read_text(encoding="utf-8")
    backend = (PORTAL.parent / "backend" / "requirements.txt").read_text(encoding="utf-8")
    pin = [ln for ln in backend.split("\n") if ln.startswith("python-dotenv==")]
    assert len(pin) == 1 and pin[0] in lock.split("\n")


def test_the_key_generator_knows_the_portals_published_values():
    """backend/scripts/make_local_secrets.py keeps its own copy (it imports
    neither app): a published value must count as missing there."""
    import importlib.util

    from app.config import settings
    path = PORTAL.parent / "backend" / "scripts" / "make_local_secrets.py"
    spec = importlib.util.spec_from_file_location("make_local_secrets_for_portal", path)
    gen = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = gen
    spec.loader.exec_module(gen)
    portal = [a for a in gen.APPS if a.name == "portal"][0]
    assert portal.published_secrets == settings.PUBLISHED_SECRETS          # equal (CR-L1)
    assert portal.published_encryption_keys == settings.PUBLISHED_ENCRYPTION_KEYS
    assert settings._DEV_SECRET in portal.published_secrets
    assert settings._DEV_ENCRYPTION_KEY in portal.published_encryption_keys
    assert portal.dev_encryption_key == settings._DEV_ENCRYPTION_KEY
    assert (portal.secret_var, portal.encryption_var, portal.old_keys_var) == (
        "PORTAL_SECRET_KEY", "PORTAL_ENCRYPTION_KEY", "PORTAL_ENCRYPTION_OLD_KEYS")
