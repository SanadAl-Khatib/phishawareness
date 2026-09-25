"""
Regression tests for abuse limits on the public and login endpoints
(audit findings M14 and H13).

M14: rate limiting was off unless configured, even in production; a login
for an unknown email answered faster than a wrong password (no hash was
computed), revealing which accounts exist; the webhook and beacon said
"tenant not found" before checking the caller, revealing which tenant ids
exist; and in production every tenant could still be authenticated with the
SHARED server-wide webhook secret / beacon token - so one organisation's
GoPhish could post events into another's.
"""
import hashlib
import hmac
import json
import os

os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

import app.db.base as base
base.engine = create_engine(
    "sqlite://", connect_args={"check_same_thread": False},
    poolclass=StaticPool, future=True)
base.SessionLocal.configure(bind=base.engine)

from app.main import app  # noqa: E402
from app.api import ratelimit  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import models as m  # noqa: E402
from app.db.base import init_db  # noqa: E402

WEBHOOK = "/api/v1/integrations/gophish/webhook?tenant_id={}"
BEACON = "/api/v1/integrations/beacon/events?tenant_id={}"
SHARED_SECRET, SHARED_TOKEN = "shared-webhook-secret", "shared-beacon-token"


@pytest.fixture(scope="module")
def client():
    init_db()
    return TestClient(app)


@pytest.fixture(autouse=True)
def shared_ingest_credentials(monkeypatch):
    monkeypatch.setattr(settings, "GOPHISH_WEBHOOK_SECRET", SHARED_SECRET)
    monkeypatch.setattr(settings, "BEACON_INGEST_TOKEN", SHARED_TOKEN)
    ratelimit._reset()
    yield
    ratelimit._reset()


def _tenant(client, **secrets):
    tid = client.post("/api/v1/seed/synthetic",
                      json={"n_employees": 3, "n_campaigns": 1, "seed": 4}).json()["tenant_id"]
    if secrets:
        with Session(base.engine) as s:
            t = s.get(m.Tenant, tid)
            for k, v in secrets.items():
                setattr(t, k, v)
            s.commit()
    return tid


def _webhook(client, tid, secret):
    body = json.dumps({"campaign_id": 1, "email": "a@b.c", "message": "Email Opened",
                       "time": "2027-01-01T00:00:00Z"}).encode()
    sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return client.post(WEBHOOK.format(tid), content=body,
                       headers={"X-Gophish-Signature": sig, "Content-Type": "application/json"})


def _beacon(client, tid, token):
    return client.post(BEACON.format(tid), json={"token": token, "rid": "r1",
                                                 "events": [{"type": "clicked"}]})


# --- unknown tenants look like bad credentials ----------------------------
def test_an_unknown_tenant_is_answered_like_a_bad_signature(client):
    tid = _tenant(client)
    wrong = _webhook(client, tid, "not-the-secret")
    unknown = _webhook(client, "no-such-tenant", SHARED_SECRET)
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json() == wrong.json()
    wrong = _beacon(client, tid, "not-the-token")
    unknown = _beacon(client, "no-such-tenant", SHARED_TOKEN)
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json() == wrong.json()


# --- the shared secret/token in production --------------------------------
def test_in_production_a_shared_install_needs_per_tenant_credentials(client, monkeypatch):
    shared_only = _tenant(client)
    own = _tenant(client, webhook_secret="own-secret", ingest_token="own-token")
    monkeypatch.setattr(settings, "ENV", "production")
    assert _webhook(client, shared_only, SHARED_SECRET).status_code == 401
    assert _beacon(client, shared_only, SHARED_TOKEN).status_code == 401
    assert _webhook(client, own, "own-secret").status_code == 200
    assert _beacon(client, own, "own-token").status_code == 202
    assert _webhook(client, own, SHARED_SECRET).status_code == 401   # own replaces shared


def test_outside_production_the_shared_credentials_still_work(client):
    tid = _tenant(client)
    assert _webhook(client, tid, SHARED_SECRET).status_code == 200
    assert _beacon(client, tid, SHARED_TOKEN).status_code == 202


# --- rate limiting --------------------------------------------------------
def test_rate_limiting_is_on_by_default_in_production(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", None)
    monkeypatch.setattr(settings, "ENV", "production")
    assert settings.rate_limit() == 60
    monkeypatch.setattr(settings, "ENV", "development")
    assert settings.rate_limit() == 0
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 7)
    assert settings.rate_limit() == 7                  # an explicit value always wins


def test_the_signed_webhook_is_not_rate_limited(client, monkeypatch):
    # GoPhish posts every event from one address; a per-IP cap would drop
    # real events in a busy campaign. The webhook is signed; the beacon is not.
    tid = _tenant(client)
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 2)
    assert [_webhook(client, tid, SHARED_SECRET).status_code for _ in range(4)] == [200] * 4
    assert 429 in [_beacon(client, tid, SHARED_TOKEN).status_code for _ in range(4)]


# --- login timing ----------------------------------------------------------
def test_an_unknown_email_costs_a_password_hash_too(client, monkeypatch):
    from app.api import routes_auth
    calls = []
    real = routes_auth.verify_password
    monkeypatch.setattr(routes_auth, "verify_password",
                        lambda pw, stored: calls.append(stored) or real(pw, stored))
    r = client.post("/api/v1/auth/login", data={"username": "nobody@nowhere.io",
                                                "password": "guess"})
    assert r.status_code == 401 and len(calls) == 1 and calls[0].startswith("pbkdf2$")


# --- H13: synthetic seeding ------------------------------------------------
@pytest.mark.parametrize("body", [
    {"n_employees": 0}, {"n_employees": 100_000}, {"n_campaigns": 0},
    {"n_campaigns": 10_000}, {"tenant_name": ""}, {"tenant_name": "x" * 201}])
def test_synthetic_seeding_is_bounded(client, body):
    assert client.post("/api/v1/seed/synthetic", json=body).status_code == 422


def test_synthetic_seeding_is_off_in_production(client, monkeypatch):
    monkeypatch.setattr(settings, "ENV", "production")
    assert client.post("/api/v1/seed/synthetic", json={}).status_code == 403
