"""
Regression tests for the portal's rate limits (audit finding M14, portal side).

Rate limiting was off unless configured, even in production, and covered
only the sign-in endpoints - not the lesson heartbeat or exam answers,
which a script can hammer.
"""
import pytest
from fastapi.testclient import TestClient

from app import middleware
from app.config import settings
from app.main import app
from app.tests.accounts import employee, sign_in
from app.tests.conftest import auth


@pytest.fixture(autouse=True)
def _fresh():
    middleware._reset()
    yield
    middleware._reset()


def test_rate_limiting_is_on_by_default_in_production(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", None)
    monkeypatch.setattr(settings, "ENV", "production")
    assert settings.rate_limit() == 60
    monkeypatch.setattr(settings, "ENV", "development")
    assert settings.rate_limit() == 0
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 5)
    assert settings.rate_limit() == 5


@pytest.mark.parametrize(("env", "limit"), [
    ("production", 60), ("staging", 60), ("qa", 60), ("prodution", 60), ("", 60),
    ("development", 0), ("dev", 0), ("local", 0), ("test", 0)])
def test_only_a_named_development_environment_has_no_limit(client, monkeypatch, env, limit):
    """PORTAL_ENV=staging, or a mistyped production, had none (the final security review, critic-5; N3768)."""
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", None)
    monkeypatch.setattr(settings, "ENV", env)
    assert settings.rate_limit() == limit
    codes = [client.post("/api/portal/auth/login", json={"email": 1}).status_code for _ in range(61)]
    assert codes == [422] * 60 + [429 if limit else 422]


def _employee(client, fake_pa, email):
    tok = employee(client, fake_pa, email)["session"]
    aid = client.get("/api/portal/assignments", headers=auth(tok)).json()[0]["id"]
    return tok, aid


def test_heartbeats_are_limited_per_person_not_per_address(client, fake_pa, monkeypatch):
    # an office behind one NAT address shares an IP; each person gets a budget
    a_tok, a_aid = _employee(client, fake_pa, "a@acme.test")
    b_tok, b_aid = _employee(client, fake_pa, "b@acme.test")
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 3)
    hb = "/api/portal/assignments/{}/heartbeat"
    a = [client.post(hb.format(a_aid), headers=auth(a_tok)).status_code for _ in range(4)]
    assert 429 not in a[:3] and a[3] == 429
    assert client.post(hb.format(b_aid), headers=auth(b_tok)).status_code != 429
    exam = client.post(f"/api/portal/assignments/{a_aid}/exam", headers=auth(a_tok),
                       json={"answers": []})
    assert exam.status_code == 429                      # the same person's budget


def test_sign_in_has_its_own_budget(client, fake_pa, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 2)
    codes = [client.post("/api/portal/auth/login", json={"email": "x@y.z", "password": "n"})
             .status_code for _ in range(3)]
    assert codes == [401, 401, 429]


def test_idle_entries_are_forgotten():
    middleware._hits.update({("login", f"10.0.0.{i}"): [0.0] for i in range(20)})
    middleware._prune(now=1_000.0)
    assert not middleware._hits


def test_the_training_budget_follows_the_person_not_the_session(client, fake_pa, monkeypatch):
    """Signing in again (a new session, the old one ended) buys no fresh
    budget: it is the person's."""
    tok, aid = _employee(client, fake_pa, "c@acme.test")
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 3)
    hb = f"/api/portal/assignments/{aid}/heartbeat"
    codes = [client.post(hb, json={"seconds": 0}, headers={"Authorization": h}).status_code
             for h in (f"Bearer {tok}", f"bearer {tok}")]
    again = sign_in(client, "c@acme.test")["session"]
    codes += [client.post(hb, json={"seconds": 0}, headers={"Authorization": h}).status_code
              for h in (f"BEARER {again}", f"Bearer {again}")]
    assert codes == [200, 200, 200, 429]


def test_a_token_that_opens_no_session_counts_against_the_address(client, fake_pa, monkeypatch):
    """An ended or made-up token gets no person's budget - the caller's
    address pays (and the request is refused anyway)."""
    tok, aid = _employee(client, fake_pa, "d@acme.test")
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 2)
    hb = f"/api/portal/assignments/{aid}/heartbeat"
    junk = [client.post(hb, json={"seconds": 0}, headers=auth("pps_" + "x" * 43)).status_code
            for _ in range(3)]
    assert junk == [401, 401, 429]
    # it was the address's budget: the same address without any token is out too
    assert TestClient(app).post(hb, json={"seconds": 0}).status_code == 429
    assert client.post(hb, json={"seconds": 0}, headers=auth(tok)).status_code == 200  # her budget
