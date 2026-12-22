"""One odd character is a wrong signature or a wrong token, never a 500 (the final security review, be-data-6
and critic-6). hmac.compare_digest takes no text beyond ASCII and a lone surrogate cannot be encoded: an
organisation with a secret of its own answered 500 where every other one, and one that does not exist,
answered 401 - so anyone could ask which organisations there are (audit M14 forbids it) and fill the log with
tracebacks."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.config import settings
from app.db import models as m
from app.main import app

HOOK = "/api/v1/integrations/gophish/webhook?tenant_id={}"
BEACON = "/api/v1/integrations/beacon/events?tenant_id={}"
ODD = [chr(0xe9), chr(0xff), "0" * 63 + chr(0xe9)]
LONE = [r"\ud800", r"\udce9", r"\udfff", "abc" + r"\udc80"]          # as JSON writes them


@pytest.fixture
def ids(fresh_db, monkeypatch):
    """An organisation with a webhook secret and a beacon token, one with neither, one that is not there."""
    monkeypatch.setattr(settings, "ENV", "production")
    with base.SessionLocal() as s:
        own, bare = m.Tenant(name="Own", webhook_secret="hook", ingest_token="token"), m.Tenant(name="Bare")
        s.add_all([own, bare])
        s.commit()
        return own.id, bare.id, "11111111-2222-4333-8444-555555555555"


def _answers(ids, ask) -> list:
    client = TestClient(app, raise_server_exceptions=False)
    return [(r.status_code, r.text) for r in (ask(client, tid) for tid in ids)]


@pytest.mark.parametrize("odd", ODD, ids=ascii)
def test_a_webhook_signature_beyond_ascii_is_a_wrong_one(ids, odd):
    said = _answers(ids, lambda client, tid: client.post(
        HOOK.format(tid), content=b"{}", headers={"X-Gophish-Signature": b"sha256=" + odd.encode("latin-1")}))
    assert said == [(401, '{"detail":"invalid GoPhish webhook signature"}')] * 3


@pytest.mark.parametrize("odd", [*LONE, r"\u00e9"])
def test_a_beacon_token_that_cannot_be_encoded_is_a_wrong_one(ids, odd):
    said = _answers(ids, lambda client, tid: client.post(
        BEACON.format(tid), content='{"token": "%s", "rid": "abc", "events": [{"type": "clicked"}]}' % odd,
        headers={"Content-Type": "application/json"}))
    assert {status for status, _ in said} == {401} and len({text for _, text in said}) == 1


def test_the_right_ones_still_pass(ids):
    import hashlib
    import hmac
    client = TestClient(app)
    body = b'{"message": "Error Sending Email"}'
    signed = hmac.new(b"hook", body, hashlib.sha256).hexdigest()
    r = client.post(HOOK.format(ids[0]), content=body, headers={"X-Gophish-Signature": f"sha256={signed}"})
    assert (r.status_code, r.json()["status"]) == (200, "ignored")
    r = client.post(BEACON.format(ids[0]), json={"token": "token", "rid": "abc",
                                                 "events": [{"type": "clicked"}]})
    assert r.status_code == 202
