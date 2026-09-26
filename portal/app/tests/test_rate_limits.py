"""
Regression tests for the portal's rate limits (audit finding M14, portal side).

Rate limiting was off unless configured, even in production, and covered
only the sign-in endpoints - not the lesson heartbeat or exam answers,
which a script can hammer.
"""
import pytest

from app import middleware
from app.config import settings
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


def _employee(client, email):
    r = client.post("/api/portal/auth/register", json={
        "email": email, "password": "secret1", "full_name": "E", "department": "D",
        "job_title": "J"})
    assert r.status_code == 200, r.text
    tok = r.json()["access_token"]
    aid = client.get("/api/portal/assignments", headers=auth(tok)).json()[0]["id"]
    return tok, aid


def test_heartbeats_are_limited_per_person_not_per_address(client, fake_pa, monkeypatch):
    # an office behind one NAT address shares an IP; each person gets a budget
    a_tok, a_aid = _employee(client, "a@acme.test")
    b_tok, b_aid = _employee(client, "b@acme.test")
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


def test_the_training_budget_follows_the_person_not_the_token_string(client, fake_pa, monkeypatch):
    tok, aid = _employee(client, "c@acme.test")
    again = client.post("/api/portal/auth/login", json={"email": "c@acme.test",
                                                        "password": "secret1"}).json()["access_token"]
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 3)
    hb = f"/api/portal/assignments/{aid}/heartbeat"
    codes = [client.post(hb, headers={"Authorization": h}).status_code for h in (
        f"Bearer {tok}", f"bearer {tok}", f"BEARER {again}", f"Bearer {again}")]
    assert codes[3] == 429
