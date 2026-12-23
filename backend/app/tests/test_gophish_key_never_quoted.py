"""A GoPhish API key is never shown in an error (the final security review, be-data-8; design call N3781). A
key saved with a line break in its middle, from a wrapped line of a terminal, cannot be sent as a header, and
Python's refusal quotes the whole of it. That sentence was passed on: to every operator who opened the GoPhish
page, and to the server's log at each launch. SECURITY.md says that these secrets are never shown again and
never logged."""
from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.db import models as m
from app.integrations import gophish_admin, gophish_sync
from app.logging_config import LOGGER_NAME
from app.main import app
from app.tests.accounts import headers_for

GP = "/api/v1/tenants/{}/manage/integration/gophish"
HALF, REST = "0a1b2c3d4e5f", "5e4d3c2b1a0f"
LAUNCH = {"name": "Spring", "template": "T", "page": "P", "smtp": "S", "group": "G", "url": "https://x.test",
          "authorized": True}


@pytest.fixture
def org(fresh_db):
    with base.SessionLocal() as s:
        t = m.Tenant(name="Acme", gophish_base_url="http://127.0.0.1:9", gophish_api_key="before")
        s.add(t)
        s.commit()
        return t.id


def _key(tid):
    with base.SessionLocal() as s:
        return s.query(m.Tenant.gophish_api_key).filter_by(id=tid).scalar()


@pytest.mark.parametrize("between", ["\n", "\r\n", "\t", *map(chr, (0x7f, 0x2019, 0xe9, 0x200b))],
                         ids=["a line break", "a Windows line break", "a tab", "DEL", "a curly quote",
                              "an accent", "a zero-width space"])
def test_a_key_that_cannot_be_sent_is_refused_at_the_save(org, between):
    client = TestClient(app)
    r = client.post(GP.format(org) + "/config", headers=headers_for(client, org),
                    json={"api_key": HALF + between + REST})
    assert r.status_code == 400 and "copy it again" in r.json()["detail"]
    assert HALF not in r.text and REST not in r.text
    assert _key(org) == "before"


def test_a_key_with_a_line_break_at_its_end_is_saved_without_it(org):
    client = TestClient(app)
    r = client.post(GP.format(org) + "/config", headers=headers_for(client, org),
                    json={"api_key": f" {HALF}{REST}\n"})
    assert r.status_code == 200 and _key(org) == HALF + REST


@pytest.mark.parametrize("between", ["\n", chr(0x2019)], ids=["a line break", "a curly quote"])
def test_one_saved_before_is_in_no_answer_and_no_log_line(org, between, caplog):
    with base.SessionLocal() as s:
        s.get(m.Tenant, org).gophish_api_key = HALF + between + REST
        s.commit()
    lines = []

    class Keep(logging.Handler):
        def emit(self, record):
            lines.append(self.format(record))
    keep, log = Keep(logging.DEBUG), logging.getLogger(LOGGER_NAME)
    of_route = logging.getLogger("app.api.manage.gophish")
    for logger in (log, of_route):
        logger.addHandler(keep)
    client = TestClient(app, raise_server_exceptions=False)
    try:
        auth = headers_for(client, org, "operator")
        answers = [client.get(GP.format(org) + "/status", headers=auth),
                   *(client.get(GP.format(org) + f"/{what}", headers=auth)
                     for what in ("campaigns", "templates", "pages", "smtp", "groups")),
                   client.post(GP.format(org) + "/campaigns/launch", headers=auth, json=LAUNCH)]
    finally:
        for logger in (log, of_route):
            logger.removeHandler(keep)
    assert [r.status_code for r in answers] == [200, 502, 502, 502, 502, 502, 502]
    assert "enter them again" in answers[0].json()["error"]
    assert "enter them again" in answers[1].json()["detail"]
    for said in [r.text for r in answers] + lines:
        assert HALF not in said and REST not in said, said


@pytest.mark.parametrize("body", [b"<html>a router's page", b"\xff\xfe", b"[" * 100_000],
                         ids=["a page", "no text", "brackets without end"])
def test_an_answer_that_is_not_gophishs_says_so(body):
    """Told apart from a key that cannot be sent: a wrong address is what it most often means."""
    from app.tests.drip import Drip, head
    for ask in (lambda url: gophish_sync._get(url, "k", "/api/campaigns/", False),
                lambda url: gophish_admin._request(url, "k", "GET", "/api/pages/", None, False)):
        with Drip(head(len(body)) + body) as server:
            with pytest.raises(gophish_sync.GoPhishError, match="could not be read") as said:
                ask(server.url.rstrip("/"))
        assert "router" not in str(said.value)
