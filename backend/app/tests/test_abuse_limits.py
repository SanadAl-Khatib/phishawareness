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

from app.api import ratelimit  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import models as m  # noqa: E402
from app.db.base import init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.tests.accounts import seed_headers  # noqa: E402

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
    tid = client.post("/api/v1/seed/synthetic", headers=seed_headers(),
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


def test_each_endpoint_group_has_its_own_budget(client, monkeypatch):
    # GoPhish posts every event from one address and a landing page fires
    # several beacons per visit, often from employees sharing one NAT
    # address - so those budgets are 50x and 10x the login one.
    tid = _tenant(client)
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 1)
    beacons = [_beacon(client, tid, SHARED_TOKEN).status_code for _ in range(11)]
    assert beacons[:10] == [202] * 10 and beacons[10] == 429
    assert [_webhook(client, tid, SHARED_SECRET).status_code for _ in range(12)] == [200] * 12
    login = [client.post("/api/v1/auth/login", data={"username": "x@y.z", "password": "n"})
             .status_code for _ in range(2)]
    assert login == [401, 429]                         # its own bucket, not the beacon's


def test_idle_addresses_are_forgotten():
    ratelimit._hits.update({("login", f"10.0.{i // 250}.{i % 250}"): [0.0] for i in range(20)})
    ratelimit._prune(now=1_000.0)
    assert not ratelimit._hits


def test_an_oversized_webhook_body_is_refused_unread(client):
    tid = _tenant(client)
    big = b'{"x": "' + b"a" * 300_000 + b'"}'
    r = client.post(WEBHOOK.format(tid), content=big, headers={"Content-Type": "application/json"})
    assert r.status_code == 413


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
    assert client.post("/api/v1/seed/synthetic", headers=seed_headers(), json=body).status_code == 422


@pytest.mark.parametrize("env", ["production", "staging", "prod", ""])
def test_synthetic_seeding_exists_only_in_development(client, monkeypatch, env):
    # an ALLOW-list (settings.is_development): staging and anything else too;
    # even the super administrator gets a plain 404
    monkeypatch.setattr(settings, "ENV", env)
    for headers in (seed_headers(), {}):
        assert client.post("/api/v1/seed/synthetic", headers=headers,
                           json={}).status_code == 404


def test_synthetic_seeding_is_the_super_admins(client):
    from app.tests.accounts import headers_for
    r = client.post("/api/v1/seed/synthetic", json={})                  # no login
    assert r.status_code == 401
    tenant = client.post("/api/v1/seed/synthetic", headers=seed_headers(),
                         json={"n_employees": 2, "n_campaigns": 1}).json()["tenant_id"]
    for role in ("org_admin", "operator", "dept_viewer"):
        r = client.post("/api/v1/seed/synthetic", headers=headers_for(TestClient(app), tenant, role),
                        json={})
        assert r.status_code == 403, role


def test_setup_and_the_account_pages_share_the_login_budget(client, monkeypatch):
    # guessing setup codes, trying links and asking for resets all draw on the
    # same per-address budget as signing in (Phase 5b-1)
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 5)
    ratelimit._reset()
    answers = [
        client.post("/api/v1/setup", json={"code": "2222-2222-2222-2222", "email": "a@b.test"}),
        client.get("/api/v1/setup/status"),
        client.post("/api/v1/account/link/inspect", json={"token": "Z" * 43}),
        client.post("/api/v1/account/forgot", json={"email": "a@b.test"}),
        client.post("/api/v1/auth/login", data={"username": "x@y.z", "password": "n"}),
    ]
    assert 429 not in [r.status_code for r in answers]
    for request in (lambda: client.post("/api/v1/account/link/complete",
                                        json={"token": "Z" * 43, "password": "x"}),
                    lambda: client.post("/api/v1/setup", json={"code": "x", "email": "a@b.test"}),
                    lambda: client.post("/api/v1/auth/login",
                                        data={"username": "x@y.z", "password": "n"})):
        assert request().status_code == 429
    assert client.get("/health").status_code == 200           # nothing else is limited


def test_preflights_are_free_and_a_429_carries_the_usual_headers(client, monkeypatch):
    """Review FA-L6: the limiter was the OUTERMOST middleware - CORS preflights
    used up the login budget, and its 429 had neither the CORS nor the
    security headers, so a console on another origin saw a CORS error
    instead of "rate limit exceeded"."""
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 2)
    ratelimit._reset()
    origin = "http://localhost:5173"                       # an allowed dev origin
    preflight = {"Origin": origin, "Access-Control-Request-Method": "POST"}
    for _ in range(5):
        assert client.options("/api/v1/auth/login", headers=preflight).status_code == 200
        # an OPTIONS that is no preflight reaches the limiter - and is no attempt either
        assert client.options("/api/v1/auth/login").status_code == 405

    def login():
        return client.post("/api/v1/auth/login", data={"username": "x@y.z", "password": "n"},
                           headers={"Origin": origin})
    answers = [login() for _ in range(3)]
    assert [r.status_code for r in answers] == [401, 401, 429]
    limited = answers[-1]
    assert limited.headers.get("access-control-allow-origin") == origin
    assert limited.headers.get("x-content-type-options") == "nosniff"
