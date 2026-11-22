"""The keys the portal starts with (Phase 5d, audit N8). A value published
with PhishAwareness - the development defaults, the .env.example
placeholders - is never this install's own: anyone who can reach the portal
could forge a portal-admin sign-in with it, work out the exam answer order
offline, or open a copied database. Outside development (any PORTAL_ENV not
on the development allow-list, not only production) the portal refuses to
start on one, or on a PORTAL_SECRET_KEY shorter than 32 characters; in
development it starts and says so loudly, naming the setting and the fix,
never the value."""
import os
import subprocess
import sys
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from app import main
from app.config import settings

PORTAL = Path(__file__).resolve().parents[2]
DEV_SECRET = "dev-portal-secret-change-me"
DEV_FERNET = "JtPEm73SDlQUbkhEOtyiUrb5csd-3OTetBCSIGjvGPM="
STRONG = "a-real-deployment-key-0123456789abcdef"
OWN = Fernet.generate_key().decode()
OTHER = Fernet.generate_key().decode()
_KEYS = ("PORTAL_SECRET_KEY", "PORTAL_ENCRYPTION_KEY", "PORTAL_ENCRYPTION_OLD_KEYS",
         "PORTAL_ENV", "ENV")


def _start(**env):
    """Import app.main in a fresh interpreter - where the refusal lives."""
    run_env = {k: v for k, v in os.environ.items() if k not in _KEYS}
    run_env.update({"PORTAL_DATABASE_URL": "sqlite://", **env})
    assert run_env["PORTAL_USE_DOTENV"] == "0"              # never a developer's portal/.env
    return subprocess.run([sys.executable, "-c", "import app.main"], env=run_env, cwd=PORTAL,
                          capture_output=True, text=True, timeout=120)


def _refused(run, *names):
    assert run.returncode != 0, run.stderr
    said = run.stderr.strip().splitlines()[-1]
    assert said.startswith("RuntimeError:") and "make_local_secrets.py" in said
    problem = said.split("Give this install")[0]           # not the fix, which names both
    for name in names:
        assert name in problem
    for value in (DEV_SECRET, DEV_FERNET, "change-me-to", "replace-with-", STRONG, OWN, OTHER):
        assert value not in run.stderr                      # never the value itself
    return said


@pytest.mark.parametrize("env", ["production", "staging", "qa", "prodution", ""])
def test_outside_development_the_published_signing_key_is_refused(env):
    said = _refused(_start(PORTAL_ENV=env, PORTAL_SECRET_KEY=DEV_SECRET,
                           PORTAL_ENCRYPTION_KEY=OWN), "PORTAL_SECRET_KEY")
    assert "PORTAL_ENCRYPTION_KEY" not in said.split("Give this install")[0]   # the problem, not the fix


def test_the_shared_env_setting_counts_too():
    """PORTAL_ENV falls back to ENV (one setting for both apps)."""
    said = _refused(_start(ENV="production", PORTAL_SECRET_KEY=DEV_SECRET,
                           PORTAL_ENCRYPTION_KEY=OWN), "PORTAL_SECRET_KEY")
    assert said.startswith("RuntimeError: ENV='production'")     # the variable that was set


@pytest.mark.parametrize(("keys", "named"), [
    ({"PORTAL_SECRET_KEY": "change-me-to-a-long-random-string", "PORTAL_ENCRYPTION_KEY": OWN},
     ["PORTAL_SECRET_KEY"]),
    ({"PORTAL_SECRET_KEY": STRONG, "PORTAL_ENCRYPTION_KEY": DEV_FERNET}, ["PORTAL_ENCRYPTION_KEY"]),
    ({"PORTAL_SECRET_KEY": STRONG, "PORTAL_ENCRYPTION_KEY": "replace-with-a-generated-fernet-key"},
     ["PORTAL_ENCRYPTION_KEY"]),
    ({"PORTAL_SECRET_KEY": STRONG, "PORTAL_ENCRYPTION_KEY": OWN,
      "PORTAL_ENCRYPTION_OLD_KEYS": f"{OTHER}, {DEV_FERNET}"}, ["PORTAL_ENCRYPTION_OLD_KEYS"]),
    ({"PORTAL_SECRET_KEY": " change-me-to-a-long-random-string ",
      "PORTAL_ENCRYPTION_KEY": f"{DEV_FERNET}\t"},
     ["PORTAL_SECRET_KEY", "PORTAL_ENCRYPTION_KEY"]),
])
def test_production_refuses_every_published_key(keys, named):
    _refused(_start(PORTAL_ENV="production", **keys), *named)


BACKEND_DEV_FERNET = "FXPBSe4qk56uo9FnmzrI6wqXj4YjnEdOKHeJiipZqiM="


@pytest.mark.parametrize(("keys", "named"), [
    # published with PhishAwareness for the other app (review SEC-F3)
    ({"PORTAL_SECRET_KEY": "replace-with-64-random-hex-chars", "PORTAL_ENCRYPTION_KEY": OWN},
     ["PORTAL_SECRET_KEY"]),
    ({"PORTAL_SECRET_KEY": "dev-only-change-me", "PORTAL_ENCRYPTION_KEY": OWN}, ["PORTAL_SECRET_KEY"]),
    ({"PORTAL_SECRET_KEY": STRONG, "PORTAL_ENCRYPTION_KEY": BACKEND_DEV_FERNET},
     ["PORTAL_ENCRYPTION_KEY"]),
    ({"PORTAL_SECRET_KEY": STRONG, "PORTAL_ENCRYPTION_KEY": DEV_FERNET.replace("-", "+")},
     ["PORTAL_ENCRYPTION_KEY"]),
])
def test_every_value_published_with_phishawareness_is_refused(keys, named):
    said = _refused(_start(PORTAL_ENV="production", **keys), *named)
    assert "published" in said


def test_the_built_in_encryption_key_is_refused_when_none_is_set():
    _refused(_start(PORTAL_ENV="production", PORTAL_SECRET_KEY=STRONG), "PORTAL_ENCRYPTION_KEY")


def test_outside_development_a_short_signing_key_is_refused():
    said = _refused(_start(PORTAL_ENV="staging", PORTAL_SECRET_KEY="k" * 31,
                           PORTAL_ENCRYPTION_KEY=OWN), "PORTAL_SECRET_KEY")
    assert "shorter than 32" in said
    assert _start(PORTAL_ENV="staging", PORTAL_SECRET_KEY="k" * 32,
                  PORTAL_ENCRYPTION_KEY=OWN).returncode == 0


def test_an_install_with_its_own_keys_starts_anywhere():
    for env in ("production", "staging"):
        run = _start(PORTAL_ENV=env, PORTAL_SECRET_KEY=STRONG, PORTAL_ENCRYPTION_KEY=OWN,
                     PORTAL_ENCRYPTION_OLD_KEYS=OTHER)
        assert run.returncode == 0, run.stderr


@pytest.mark.parametrize("env", ["development", "dev", "local", "test"])
def test_development_starts_on_the_published_keys(env):
    run = _start(PORTAL_ENV=env)                            # the built-in defaults
    assert run.returncode == 0, run.stderr


# --- the warning in development ------------------------------------------------
def _warnings(monkeypatch):
    said = []
    monkeypatch.setattr(main.log, "warning", lambda *a, **k: said.append(a[0] % a[1:]))
    return said


def test_development_on_a_published_key_warns_loudly(monkeypatch):
    said = _warnings(monkeypatch)
    monkeypatch.setattr(settings, "ENV", "development")
    monkeypatch.setattr(settings, "SECRET_KEY", DEV_SECRET)
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", DEV_FERNET)
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", "")
    main.log_key_configuration()
    assert len(said) == 1
    assert "PORTAL_SECRET_KEY, PORTAL_ENCRYPTION_KEY" in said[0]
    assert "make_local_secrets.py" in said[0]
    assert DEV_SECRET not in said[0] and DEV_FERNET not in said[0]


def test_own_keys_give_no_warning(monkeypatch):
    said = _warnings(monkeypatch)
    monkeypatch.setattr(settings, "SECRET_KEY", STRONG)
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", OWN)
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", OTHER)
    main.log_key_configuration()
    assert said == []


def test_the_warning_is_given_at_every_start(monkeypatch):
    """The real lifespan (the suite's in-memory database)."""
    from fastapi.testclient import TestClient
    said = _warnings(monkeypatch)
    monkeypatch.setattr(settings, "SECRET_KEY", STRONG)
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", OWN)
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", DEV_FERNET)
    with TestClient(main.app):
        pass
    assert [s for s in said if "PORTAL_ENCRYPTION_OLD_KEYS" in s]


def test_the_warning_names_only_the_risk_the_keys_carry(monkeypatch):
    """An old-key list still holding the development key exposes copied
    databases - not sign-ins (review CR-L2)."""
    said = _warnings(monkeypatch)
    monkeypatch.setattr(settings, "SECRET_KEY", STRONG)
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", OWN)
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", DEV_FERNET)
    main.log_key_configuration()
    assert len(said) == 1 and "copied database" in said[0] and "sign-in" not in said[0]
