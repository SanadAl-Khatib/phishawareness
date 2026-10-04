"""Production-hardening tests: CORS lockdown, SECRET_KEY guard, rate limiting."""
import os

os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

import app.db.base as base

base.engine = create_engine(
    "sqlite://", connect_args={"check_same_thread": False},
    poolclass=StaticPool, future=True)
base.SessionLocal.configure(bind=base.engine)

from app.api import ratelimit  # noqa: E402
from app.config import settings  # noqa: E402
from app.db.base import init_db  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    init_db()
    return TestClient(app)


def test_cors_not_wildcard():
    origins = settings.cors_origins_list()
    assert "*" not in origins
    assert "http://localhost:5173" in origins


def test_secret_guard_helpers(monkeypatch):
    # a published secret must be flagged (main.py refuses it outside development)
    monkeypatch.setattr(settings, "SECRET_KEY", settings._DEV_SECRET)
    assert "SECRET_KEY" in settings.published_keys()
    monkeypatch.setattr(settings, "SECRET_KEY", "a-real-deployment-key-0123456789abcdef")
    assert "SECRET_KEY" not in settings.published_keys()
    assert isinstance(settings.is_production(), bool)


def test_cors_allows_configured_origin(client):
    r = client.get("/health", headers={"Origin": "http://localhost:5173"})
    assert r.status_code == 200
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_cors_blocks_unlisted_origin(client):
    r = client.get("/health", headers={"Origin": "http://evil.example"})
    assert r.headers.get("access-control-allow-origin") is None


def test_rate_limit_returns_429(client, monkeypatch):
    ratelimit._reset()
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 3)
    try:
        codes = [client.post("/api/v1/auth/login",
                             data={"username": "x@y.z", "password": "nope"}).status_code
                 for _ in range(5)]
        assert codes[0] != 429          # first requests get through
        assert codes.count(429) >= 1    # later ones are throttled
    finally:
        ratelimit._reset()
        monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 0)


def test_rate_limit_disabled_by_default(client):
    ratelimit._reset()
    codes = [client.post("/api/v1/auth/login",
                         data={"username": "x@y.z", "password": "nope"}).status_code
             for _ in range(8)]
    assert 429 not in codes  # disabled (limit 0) -> never throttles


def _import_main(**env):
    """Import app.main in a fresh interpreter with the given environment."""
    import os
    import subprocess
    import sys
    from pathlib import Path
    run_env = {k: v for k, v in os.environ.items() if k not in ("SECRET_KEY", "ENCRYPTION_KEY")}
    run_env.update({"DATABASE_URL": "sqlite://", **env})
    return subprocess.run([sys.executable, "-c", "import app.main"], env=run_env,
                          cwd=Path(__file__).parents[2], capture_output=True, text=True,
                          timeout=120)


def test_production_refuses_to_start_on_the_development_keys():
    """Security review: the fail-fast in main.py itself, not only the helper."""
    from cryptography.fernet import Fernet
    r = _import_main(ENV="production", SECRET_KEY=settings._DEV_SECRET)
    assert r.returncode != 0 and "SECRET_KEY, ENCRYPTION_KEY hold a value published" in r.stderr
    r = _import_main(ENV="production", SECRET_KEY="a-real-deployment-key-0123456789abcdef",
                     ENCRYPTION_KEY=settings._DEV_ENCRYPTION_KEY)
    assert r.returncode != 0 and "ENCRYPTION_KEY holds a value published" in r.stderr
    r = _import_main(ENV="production", SECRET_KEY="a-real-deployment-key-0123456789abcdef",
                     ENCRYPTION_KEY=Fernet.generate_key().decode())
    assert "published" not in r.stderr


@pytest.mark.parametrize(("env", "hidden"), [("production", True), ("staging", True),
                                            ("development", False)])
def test_database_errors_show_no_values_outside_development(monkeypatch, env, hidden):
    """Review SF-L6: SQLAlchemy puts the bound values of a failed statement
    (email addresses among them) into the error and so into the log."""
    from sqlalchemy import create_engine, text

    from app.db import base
    monkeypatch.setattr(settings, "ENV", env)
    opts = base.engine_options("sqlite://")
    assert opts["hide_parameters"] is hidden
    eng = create_engine("sqlite://", **opts)
    try:
        with eng.connect() as c, pytest.raises(Exception) as caught:
            c.execute(text("SELECT email FROM nowhere WHERE email = :e"), {"e": "ann@acme.test"})
    finally:
        eng.dispose()
    assert ("ann@acme.test" in str(caught.value)) is not hidden
