"""A launch GoPhish took and never answered is said and on record (the final security review, be-data-9;
design call N3781). When the connection broke after GoPhish had the request, the operator read "Internal
Server Error", nothing was on record, and the natural next step - launching again - emailed everybody twice.

What decides is the stage it broke at: before the request was sent, today's words; after, a sentence that the
campaign may have gone out, and an audit row with who, the tier and the vector."""
from __future__ import annotations

import json
import socket
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.db import models as m
from app.integrations import outbound
from app.main import app
from app.tests.accounts import headers_for

GP = "/api/v1/tenants/{}/manage/integration/gophish"
LAUNCH = {"name": "Spring", "template": "T", "page": "P", "smtp": "S", "group": "G", "url": "https://x.test",
          "tier": 3, "attack_vector": "link_only", "authorized": True}
MAY = ("GoPhish did not confirm this launch - Tier 3, link_only -, and it may have gone out. Do not launch "
       "it again before an administrator's Sync now shows whether it did. Sync now gives it Tier 2, "
       "credential_harvest: change that to Tier 3, link_only through the API afterwards - the console's "
       "Campaigns page cannot.")


@contextmanager
def _gophish(answer):
    """A GoPhish of the test's own: lists nothing, and does `answer(handler)` with a launch. Gives the
    launches it had."""
    launches = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.say(200, b"[]")

        def do_POST(self):
            launches.append(json.loads(self.rfile.read(int(self.headers["content-length"]))))
            answer(self)

        def say(self, status, body, length=None):
            self.send_response(status)
            self.send_header("Content-Length", str(len(body) if length is None else length))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{httpd.server_port}", launches
    finally:
        httpd.shutdown()
        httpd.server_close()


@pytest.fixture
def org(fresh_db):
    with base.SessionLocal() as s:
        t = m.Tenant(name="Acme", gophish_api_key="k")
        s.add(t)
        s.commit()
        return t.id


def _launch(tid, url, **more):
    with base.SessionLocal() as s:
        s.get(m.Tenant, tid).gophish_base_url = url
        s.commit()
    client = TestClient(app, raise_server_exceptions=False)
    auth = headers_for(client, tid, "operator")
    return client.post(GP.format(tid) + "/campaigns/launch", headers=auth, json={**LAUNCH, **more})


def _on_record(tid) -> tuple:
    with base.SessionLocal() as s:
        return ([(a.actor.split(".")[0], a.detail) for a in s.query(m.AuditLog).filter_by(
                    tenant_id=tid, action="gophish_launch_campaign")],
                s.query(m.Campaign).filter_by(tenant_id=tid).count())


def _slow(handler):
    threading.Event().wait(2)


BROKEN = {"it goes away": lambda h: h.connection.shutdown(socket.SHUT_RDWR),
          "half an answer": lambda h: h.say(200, b'{"id": 5, "na', length=500),
          "a page": lambda h: h.say(200, b"<html>"), "a list": lambda h: h.say(200, b"[]"),
          "an empty body": lambda h: h.say(200, b""), "no campaign": lambda h: h.say(200, b"{}"),
          "a proxy's own words": lambda h: h.say(200, b'{"message": "ok"}'),
          "no number": lambda h: h.say(200, b'{"id": 0, "name": "Spring"}'),
          "a proxy lost it": lambda h: h.say(502, b"bad gateway"),
          "a proxy waited too long": lambda h: h.say(504, b""), "no answer in time": _slow}


@pytest.mark.parametrize("how", BROKEN)
def test_a_launch_gophish_took_and_did_not_confirm(org, monkeypatch, how):
    if how == "no answer in time":
        monkeypatch.setattr(outbound, "ANSWER_S", 0.5)
    with _gophish(BROKEN[how]) as (url, launches):
        r = _launch(org, url)
    assert len(launches) == 1
    assert (r.status_code, r.json()) == (502, {"detail": MAY})
    assert _on_record(org) == ([("operator", {
        "name": "Spring", "gophish_id": None, "template": "T", "page": "P", "group": "G", "authorized": True,
        "password_capture_warning": False, "confirmed": False, "tier": 3, "attack_vector": "link_only"})], 0)


def test_one_launched_as_a_sync_records_it_needs_no_more_words(org):
    with _gophish(BROKEN["it goes away"]) as (url, _):
        r = _launch(org, url, tier=2, attack_vector="credential_harvest")
    assert r.json()["detail"] == (
        "GoPhish did not confirm this launch - Tier 2, credential_harvest -, and it may have gone out. Do "
        "not launch it again before an administrator's Sync now shows whether it did.")


def test_one_that_was_never_sent_keeps_todays_words(org):
    with socket.create_server(("127.0.0.1", 0)) as taken:
        url = f"http://127.0.0.1:{taken.getsockname()[1]}"
    r = _launch(org, url)                                       # nobody listens there any more
    assert r.status_code == 502 and "cannot reach GoPhish" in r.json()["detail"]
    assert _on_record(org) == ([], 0)


@pytest.mark.parametrize("status", [400, 404, 500])
def test_one_gophish_refused_keeps_its_words(org, status):
    with _gophish(lambda h: h.say(status, b'{"message": "Template not found"}')) as (url, _):
        r = _launch(org, url)
    assert (r.status_code, r.json()["detail"]) == (
        502, f"GoPhish: GoPhish API error {status}: Template not found")
    assert _on_record(org) == ([], 0)


def test_it_is_said_even_when_the_audit_row_cannot_be_written(org, monkeypatch):
    from sqlalchemy.exc import OperationalError

    from app.api.manage import gophish

    def busy(*a, **kw):
        raise OperationalError("INSERT", {}, Exception("database is locked"))
    logged = []
    monkeypatch.setattr(gophish, "_audit", busy)
    monkeypatch.setattr(gophish.log, "error", lambda msg, *a: logged.append(msg % a))
    with _gophish(BROKEN["it goes away"]) as (url, _):
        r = _launch(org, url)
    assert (r.status_code, r.json()) == (502, {"detail": MAY})
    [line] = logged
    assert "Tier 3, link_only" in line and org in line


# --- an address that cannot be asked -----------------------------------------------------------------------
@pytest.mark.parametrize("typed", ["http://127.0.0.1:9/a b", "http://127.0.0.1 :9", "http://127.0.0.1:9/\x7f",
                                   "http://127.0.0.1:9/a\nb"])
def test_an_address_with_a_space_or_a_line_break_is_refused_at_the_save(org, typed):
    """It was saved, and every GoPhish page answered 500 from then on."""
    client = TestClient(app, raise_server_exceptions=False)
    r = client.post(GP.format(org) + "/config", headers=headers_for(client, org), json={"base_url": typed})
    assert r.status_code == 400 and "space" in r.json()["detail"]


def test_one_saved_before_is_a_sentence(org):
    with base.SessionLocal() as s:
        s.get(m.Tenant, org).gophish_base_url = "http://127.0.0.1:9/a b"
        s.commit()
    client = TestClient(app, raise_server_exceptions=False)
    r = client.get(GP.format(org) + "/status", headers=headers_for(client, org))
    assert r.status_code == 200 and "enter them again" in r.json()["error"]


def test_spaces_round_an_address_are_trimmed_as_before(org):
    client = TestClient(app)
    r = client.post(GP.format(org) + "/config", headers=headers_for(client, org),
                    json={"base_url": " http://127.0.0.1:9\n"})
    assert r.status_code == 200 and r.json()["base_url"] == "http://127.0.0.1:9"
