"""Portal settings for the Phase 5c account work: the environment allow-list,
the portal's own address for emailed links, and the portal's OWN mail and
password settings (decision E - never the backend's)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.config import settings


def test_env_is_read_without_surrounding_spaces(monkeypatch):
    monkeypatch.setattr(settings, "ENV", " Production ")
    assert settings.is_production() and not settings.is_development()
    monkeypatch.setattr(settings, "ENV", "Development\n")
    assert settings.is_development() and not settings.is_production()


@pytest.mark.parametrize("env", ["development", "dev", "local", "test", " DEV "])
def test_development_is_an_explicit_name(monkeypatch, env):
    monkeypatch.setattr(settings, "ENV", env)
    assert settings.is_development()


@pytest.mark.parametrize("env", ["staging", "production", "prod", "", "qa", "developer"])
def test_anything_else_is_not_development(monkeypatch, env):
    """An allow-list: development-only conveniences that expose data (the
    mail outbox and its viewer) never switch on for "staging" or a typo."""
    monkeypatch.setattr(settings, "ENV", env)
    assert not settings.is_development()


@pytest.mark.parametrize("env", ["staging", "production", "prod", "", "qa", "prodution"])
def test_any_page_may_ask_the_portal_only_in_development(monkeypatch, env):
    """PORTAL_CORS_ORIGINS=* opens the portal's answers to every page on the web: taken in a named development
    environment alone, by the same allow-list (N3768). An origin named there counts everywhere, and the
    default is none."""
    monkeypatch.setattr(settings, "CORS_ORIGINS", " * ")
    monkeypatch.setattr(settings, "ENV", env)
    assert settings.cors_list() == []
    monkeypatch.setattr(settings, "ENV", "development")
    assert settings.cors_list() == ["*"]
    for each in (env, "development"):
        monkeypatch.setattr(settings, "ENV", each)
        monkeypatch.setattr(settings, "CORS_ORIGINS", "https://portal.example.test, https://b.example.test")
        assert settings.cors_list() == ["https://portal.example.test", "https://b.example.test"]
        monkeypatch.setattr(settings, "CORS_ORIGINS", "")
        assert settings.cors_list() == []


def _settings_in_a_fresh_interpreter(extra: dict) -> dict:
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("PORTAL_", "SMTP_")) and k != "ENV"}
    env.update({"PORTAL_USE_DOTENV": "0", "PORTAL_DATABASE_URL": "sqlite://", **extra})
    assert env["PORTAL_USE_DOTENV"] == "0"                  # never a developer's portal/.env
    code =("import json; from app.config import settings as s; print(json.dumps({k: getattr(s, k) "
            "for k in ('ENV', 'PORTAL_URL', 'SMTP_HOST', 'SMTP_TLS', 'SMTP_PORT', 'SMTP_CA_FILE', "
            "'SMTP_USER', 'SMTP_PASSWORD', 'SMTP_FROM', 'MAIL_OUTBOX_DIR', 'DEV_OUTBOX_VIEWER', "
            "'PASSWORD_BREACH_CHECK')}))")
    r = subprocess.run([sys.executable, "-c", code], env=env, cwd=Path(__file__).parents[2],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_the_portal_reads_its_own_mail_and_password_settings():
    got = _settings_in_a_fresh_interpreter({
        "PORTAL_URL": " https://portal.acme.test ", "PORTAL_SMTP_HOST": " smtp.acme.test ",
        "PORTAL_SMTP_TLS": "SSL", "PORTAL_SMTP_PORT": "2465", "PORTAL_SMTP_CA_FILE": "ca.pem",
        "PORTAL_SMTP_USER": "portal", "PORTAL_SMTP_PASSWORD": "pw",
        "PORTAL_SMTP_FROM": " Portal <no-reply@acme.test> ",
        "PORTAL_MAIL_OUTBOX_DIR": "out", "PORTAL_DEV_OUTBOX_VIEWER": "1",
        "PORTAL_PASSWORD_BREACH_CHECK": " Local "})
    assert got == {"ENV": "development", "PORTAL_URL": "https://portal.acme.test",
                   "SMTP_HOST": "smtp.acme.test", "SMTP_TLS": "ssl", "SMTP_PORT": 2465,
                   "SMTP_CA_FILE": "ca.pem", "SMTP_USER": "portal", "SMTP_PASSWORD": "pw",
                   "SMTP_FROM": "Portal <no-reply@acme.test>", "MAIL_OUTBOX_DIR": "out",
                   "DEV_OUTBOX_VIEWER": True, "PASSWORD_BREACH_CHECK": "local"}


def test_the_backends_mail_settings_are_never_used():
    """Decision E: the portal has its own SMTP settings - a backend SMTP_HOST
    in the same environment must not make the portal send through it."""
    got = _settings_in_a_fresh_interpreter({"SMTP_HOST": "backend-smtp.acme.test",
                                            "SMTP_USER": "backend", "SMTP_PASSWORD": "x"})
    assert got["SMTP_HOST"] == "" and got["SMTP_USER"] == "" and got["SMTP_PASSWORD"] == ""


def test_defaults():
    got = _settings_in_a_fresh_interpreter({})
    assert got["PORTAL_URL"] == "http://localhost:8100"
    assert got["SMTP_TLS"] == "starttls" and got["SMTP_PORT"] is None
    assert got["DEV_OUTBOX_VIEWER"] is False and got["PASSWORD_BREACH_CHECK"] == "hibp"
    assert Path(got["MAIL_OUTBOX_DIR"]) == Path(__file__).parents[2] / "mail_outbox"
