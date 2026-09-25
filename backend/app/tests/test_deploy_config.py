"""
Regression tests for the docker-compose deployment file (audit finding H7).

It hard-coded ENV=development (so production safeguards never engaged),
never forwarded ENCRYPTION_KEY or the webhook/beacon secrets (the public
development Fernet key encrypted every stored secret), and published
Postgres - with phish/phish credentials - on every network interface.
"""
from pathlib import Path

import yaml

COMPOSE = Path(__file__).resolve().parents[3] / "docker-compose.yml"


def _services():
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]


def test_env_is_not_forced_to_development():
    env = _services()["backend"]["environment"]
    assert env["ENV"] == "${ENV:-development}"          # .env decides


def test_secrets_are_forwarded_without_insecure_defaults():
    env = _services()["backend"]["environment"]
    for required in ("SECRET_KEY", "ENCRYPTION_KEY"):
        assert env[required].startswith("${" + required + ":?"), required
    for optional in ("GOPHISH_WEBHOOK_SECRET", "BEACON_INGEST_TOKEN", "ENCRYPTION_OLD_KEYS"):
        assert env[optional] == "${" + optional + ":-}", optional
    text = COMPOSE.read_text(encoding="utf-8")
    assert "dev-only-change-me" not in text and "phish:phish" not in text


def test_postgres_credentials_come_from_env_and_stay_local():
    db = _services()["db"]
    assert db["environment"]["POSTGRES_PASSWORD"].startswith("${POSTGRES_PASSWORD:?")
    assert db["ports"] == ["127.0.0.1:5432:5432"]
    url = _services()["backend"]["environment"]["DATABASE_URL"]
    assert "${POSTGRES_PASSWORD:?" in url and "${POSTGRES_USER" in url


def test_the_api_is_local_by_default_and_proxy_aware():
    backend = _services()["backend"]
    assert backend["ports"] == ["${API_BIND:-127.0.0.1}:8000:8000"]
    assert backend["environment"]["FORWARDED_ALLOW_IPS"] == "${FORWARDED_ALLOW_IPS:-127.0.0.1}"
