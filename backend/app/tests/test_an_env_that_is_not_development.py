"""Only a named development environment is lenient (the final security review, docs-1 and critic-5; design
call N3768).

The start treats every ENV that is not on development's list as an install people can reach: it refuses the
published keys, sends no mail to the outbox. Four checks and the sign-in limit asked "is it exactly
production?" - so under ENV=staging, or a mistyped "prodution", the webhook and the beacon took unsigned
events, one shared secret served every organisation, a campaign was linked to a GoPhish number nobody could
check, and passwords could be tried without a limit. They ask the start's question now. The cookies, HSTS and
/docs still ask for production itself: a staging server on plain http could not sign anybody in otherwise.
"""
import hashlib
import hmac
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.api import ratelimit
from app.config import settings
from app.db import models as m
from app.integrations import gophish_admin
from app.main import app
from app.tenancy import shared_credential_allowed

STRICT = ["production", "prod", "staging", "qa", "prodution", "developments", ""]
LENIENT = ["development", "dev", "local", "test", " Development "]
SECRET, TOKEN = "shared-webhook-secret", "shared-beacon-token"


@pytest.fixture
def org(fresh_db, monkeypatch):
    """An organisation with a person, a campaign and a sent simulation, and no secret of its own."""
    monkeypatch.setattr(settings, "GOPHISH_WEBHOOK_SECRET", "")
    monkeypatch.setattr(settings, "BEACON_INGEST_TOKEN", "")
    ratelimit._reset()
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Northwind")
        s.add(tenant)
        s.flush()
        ann = m.Employee(tenant_id=tenant.id, full_name="Ann", email="ann@northwind.test", department="Sales",
                         job_title="Clerk")
        campaign = m.Campaign(tenant_id=tenant.id, name="Winter", tier=1, external_ref="7",
                              attack_vector=m.AttackVector.credential_harvest)
        s.add_all([ann, campaign])
        s.flush()
        s.add(m.CampaignTarget(tenant_id=tenant.id, campaign_id=campaign.id, employee_id=ann.id,
                               assigned_vector=m.AttackVector.credential_harvest, effective_tier=1,
                               gophish_rid="rid7"))
        s.commit()
        yield tenant.id
    ratelimit._reset()


def _second_organisation():
    with base.SessionLocal() as s:
        s.add(m.Tenant(name="Contoso"))
        s.commit()


def _webhook(tid, secret=None):
    body = json.dumps({"campaign_id": 7, "email": "ann@northwind.test", "message": "Submitted Data",
                       "time": "2026-12-01T00:00:00Z"}).encode()
    signed = ({"X-Gophish-Signature": "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()}
              if secret else {})
    return TestClient(app).post(f"/api/v1/integrations/gophish/webhook?tenant_id={tid}", content=body,
                                headers={"Content-Type": "application/json", **signed}).status_code


def _beacon(tid, token=None):
    return TestClient(app).post(f"/api/v1/integrations/beacon/events?tenant_id={tid}", json={
        "token": token, "rid": "rid7", "events": [{"type": "dwell", "seconds": 60}]}).status_code


def _stored():
    with base.SessionLocal() as s:
        return s.query(m.InteractionEvent).count()


@pytest.mark.parametrize("env", STRICT)
def test_no_unsigned_event_is_taken(org, monkeypatch, env):
    monkeypatch.setattr(settings, "ENV", env)
    assert (_webhook(org), _beacon(org), _stored()) == (401, 401, 0)


@pytest.mark.parametrize("env", LENIENT)
def test_development_still_takes_them(org, monkeypatch, env):
    monkeypatch.setattr(settings, "ENV", env)
    assert (_webhook(org), _beacon(org)) == (200, 202)
    assert _stored() == 2


@pytest.mark.parametrize("env", ["staging", "production"])
def test_the_servers_own_secret_serves_one_organisation_alone(org, monkeypatch, env):
    monkeypatch.setattr(settings, "GOPHISH_WEBHOOK_SECRET", SECRET)
    monkeypatch.setattr(settings, "BEACON_INGEST_TOKEN", TOKEN)
    monkeypatch.setattr(settings, "ENV", env)
    assert (_webhook(org, SECRET), _beacon(org, TOKEN)) == (200, 202)          # the only one: as before
    _second_organisation()
    assert (_webhook(org, SECRET), _beacon(org, TOKEN)) == (401, 401)
    monkeypatch.setattr(settings, "ENV", "development")
    assert (_webhook(org, SECRET), _beacon(org, TOKEN)) == (200, 202)
    with base.SessionLocal() as s:
        assert shared_credential_allowed(s.get(m.Tenant, org)) is True


@pytest.mark.parametrize(("env", "refused"), [("staging", True), ("production", True),
                                              ("development", False)])
def test_a_link_nobody_can_check_is_refused_when_there_are_others(org, monkeypatch, env, refused):
    monkeypatch.setattr(settings, "GOPHISH_API_KEY", "")
    monkeypatch.setattr(settings, "ENV", env)
    with base.SessionLocal() as s:
        tenant = s.get(m.Tenant, org)
        assert gophish_admin.link_check(tenant, "7").problem is None            # alone: as before
        s.rollback()
        _second_organisation()
        problem = gophish_admin.link_check(s.get(m.Tenant, org), "7").problem
    assert (problem[0] if problem else None) == (409 if refused else None)


@pytest.mark.parametrize("env", STRICT)
def test_the_sign_in_limit_is_on(monkeypatch, env):
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", None)
    monkeypatch.setattr(settings, "ENV", env)
    assert settings.rate_limit() == 60


@pytest.mark.parametrize("env", LENIENT)
def test_the_sign_in_limit_is_off_in_development_unless_set(monkeypatch, env):
    monkeypatch.setattr(settings, "ENV", env)
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", None)
    assert settings.rate_limit() == 0
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 7)
    assert settings.rate_limit() == 7


def test_the_61st_wrong_password_on_staging_is_refused(org, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", None)
    monkeypatch.setattr(settings, "ENV", "staging")
    from app.api import routes_auth
    monkeypatch.setattr(routes_auth, "verify_password", lambda typed, stored: False)      # not 61 slow hashes
    caller = TestClient(app)
    codes = [caller.post("/api/v1/auth/login", data={"username": "x@y.test", "password": "n"}).status_code
             for _ in range(61)]
    assert codes == [401] * 60 + [429]


def test_the_example_files_say_which_environments_are_strict():
    """An operator reads the default there: it is on unless ENV names a development environment."""
    def said(name):
        text = (Path(__file__).resolve().parents[3] / name).read_text(encoding="utf-8")
        return " ".join(text.replace("\n#", " ").split())
    for name in ("backend/.env.example", "portal/.env.example"):
        assert "off in development alone; 0 disables it everywhere" in said(name), name
        assert "off elsewhere" not in said(name), name
    assert ("Any ENV but a development one (development, dev, local or test) turns rate limiting on"
            in said("backend/.env.example"))
    assert "Anything but development refuses development keys, turns on rate limiting" in said(".env.example")


def test_what_still_asks_for_production_itself(monkeypatch):
    """A staging server on plain http could keep neither a Secure cookie nor HSTS (SECURITY.md says so)."""
    from app.api.security import cookie_name
    monkeypatch.setattr(settings, "ENV", "staging")
    assert cookie_name("pa_session") == "pa_session"
    assert "strict-transport-security" not in TestClient(app).get("/health").headers
