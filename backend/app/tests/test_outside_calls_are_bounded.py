"""One organisation's slow GoPhish or directory never holds the others up (the final security review,
be-data-3; design calls N3771 and N3772). Reproduced: fifteen status requests of one organisation, waiting on
a GoPhish that sent one byte every five seconds, held all fifteen database connections, and every other
organisation's request failed with a 500 after thirty seconds.

A route reads what its call needs, gives its database connection back, and only then asks - from the look-up
of the host's name on. The answer has one deadline and one size, GoPhish's, an LDAP server's and
Microsoft's."""
from __future__ import annotations

import gc
import io
import ipaddress
import json
import socket
import threading
import time
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.config import settings
from app.db import models as m
from app.integrations import entra, gophish_admin, gophish_sync, ldap_dir, outbound
from app.main import app
from app.tests.accounts import headers_for
from app.tests.drip import Drip, head

GP, ENTRA, LDAP = "/integration/gophish", "/integration/entra", "/integration/ldap"
LAUNCH = {"name": "Spring", "template": "T", "page": "P", "smtp": "S", "group": "G", "url": "https://x.test",
          "authorized": True}
# every route of Manage that asks a service of the organisation's own, and what it is sent
ROUTES = [
    ("GET", f"{GP}/status", None), ("GET", f"{GP}/campaigns", None), ("POST", f"{GP}/sync", None),
    ("POST", f"{GP}/config", {"verify_tls": True}), ("GET", f"{GP}/templates", None),
    ("GET", f"{GP}/pages", None), ("GET", f"{GP}/smtp", None), ("GET", f"{GP}/groups", None),
    ("POST", f"{GP}/groups/from-roster", {"name": "Everybody"}), ("POST", f"{GP}/campaigns/launch", LAUNCH),
    ("POST", f"{GP}/campaigns/71/complete", None), ("DELETE", f"{GP}/campaigns/71", None),
    ("POST", "/campaigns", {"name": "New", "tier": 1, "attack_vector": "link_only", "external_ref": "72"}),
    ("PATCH", "/campaigns/{campaign}", {"external_ref": "73"}),
    ("GET", f"{ENTRA}/status", None), ("GET", f"{ENTRA}/preview", None), ("POST", f"{ENTRA}/sync", None),
    ("GET", f"{LDAP}/status", None), ("GET", f"{LDAP}/preview", None), ("POST", f"{LDAP}/sync", None),
    # an address: its name is looked up before it is saved (N3868)
    ("POST", f"{GP}/config", {"base_url": "https://gp.corp.test", "api_key": "k"}),
    ("POST", f"{LDAP}/config", {"uri": "ldaps://dc.corp.test", "bind_password": "pw"}),
]
LINK = ("POST", "/campaigns/{campaign}/link", {"external_ref": "74"})        # outside Manage


@pytest.fixture
def org(fresh_db, monkeypatch):
    """An organisation with its own GoPhish, Entra and LDAP, one person, and a campaign linked to number 71 -
    beside another organisation, so that every connection asks whether it is alone. (its id, the
    campaign's)"""
    monkeypatch.setattr(settings, "INTEGRATION_HOST_ALLOWLIST", ".corp.test")
    with base.SessionLocal() as s:
        t = m.Tenant(name="Slow", gophish_base_url="https://gp.corp.test", gophish_api_key="k",
                     entra_tenant_id="acme.test", entra_client_id="c", entra_client_secret="s",
                     ldap_uri="ldaps://dc.corp.test", ldap_bind_dn="cn=r", ldap_bind_password="pw",
                     ldap_base_dn="dc=test")
        s.add_all([t, m.Tenant(name="Beside it")])
        s.flush()
        c = m.Campaign(tenant_id=t.id, name="Linked", tier=1, attack_vector=m.AttackVector.link_only,
                       external_ref="71")
        s.add_all([c, m.Employee(tenant_id=t.id, full_name="Ann", email="ann@acme.test", department="F",
                                 job_title="C")])
        s.commit()
        return t.id, c.id


@pytest.fixture
def asked(monkeypatch):
    """The services, and the names' look-up: each notes how many database connections are out while it is
    asked, and that another request can have one then. Gives [(what, how many)]."""
    seen = []

    def noted(what):
        seen.append((what, base.engine.pool.checkedout()))
        with base.SessionLocal() as other:                      # another organisation's request, meanwhile
            assert other.query(m.Tenant.id).count() == 2

    def gophish(req, timeout, verify):
        path = req.full_url.removeprefix("https://gp.corp.test")
        noted(f"{req.get_method()} {path}")
        answer = {"id": 99, "status": "In progress"}
        if path == "/api/campaigns/summary":        # two, so that the sync asks for one after storing another
            answer = {"total": 2, "campaigns": [{"id": 71, "name": "Linked"}, {"id": 75, "name": "Another"}]}
        elif path.endswith("/") and req.get_method() == "GET":      # a list; the launch's group has Ann in it
            group = {"id": 1, "name": "G", "targets": [{"email": "ann@acme.test"}]}
            answer = [group] if "groups" in path else []
        return io.BytesIO(json.dumps(answer).encode())

    def names(host):
        noted(f"name {host}")
        return {ipaddress.ip_address("10.1.2.3")}
    monkeypatch.setattr(outbound, "open_url", gophish)
    monkeypatch.setattr(outbound, "_addresses", names)
    monkeypatch.setattr(entra, "_http", lambda req, what: noted(what) or {"access_token": "t", "value": []})
    monkeypatch.setattr(ldap_dir, "_entries", lambda *a, **kw: noted("LDAP") or [])
    return seen


@pytest.mark.parametrize("method, path, body", [*ROUTES, LINK], ids=lambda x: x if isinstance(x, str) else "")
def test_no_database_connection_is_held_while_a_service_is_asked(org, one_connection_pool, asked, method,
                                                                 path, body):
    tid, campaign = org
    client = TestClient(app)
    auth = headers_for(client, tid)
    asked.clear()
    manage = "" if (method, path, body) == LINK else "/manage"
    r = client.request(method, f"/api/v1/tenants/{tid}{manage}{path.format(campaign=campaign)}", headers=auth,
                       json=body)
    assert r.status_code in (200, 201), r.text
    assert asked and [held for _, held in asked if held] == [], asked


def test_the_launchs_every_question_is_among_them(org, one_connection_pool, asked):
    """The launch asks the database who of the group has left, between its questions to GoPhish: each of
    those is asked with no connection held."""
    tid, _ = org
    client = TestClient(app)
    auth = headers_for(client, tid)
    asked.clear()
    client.post(f"/api/v1/tenants/{tid}/manage{GP}/campaigns/launch", headers=auth, json=LAUNCH)
    assert [(what, held) for what, held in asked if not what.startswith("name")] == [
        ("GET /api/pages/", 0), ("GET /api/groups/", 0), ("POST /api/campaigns/", 0)]


# --- what was read before the call -------------------------------------------------------------------------
def test_a_secret_that_was_not_read_is_never_taken_for_none(org):
    """The plain values a call goes out with: a secret nobody asked for is an error of ours, not "none set" -
    the server-wide key would be used in its place."""
    with base.SessionLocal() as s:
        caller = outbound.before_call(s, s.get(m.Tenant, org[0]), "gophish_api_key")
    assert (caller.gophish_api_key, caller.ldap_uri, caller.id) == ("k", "ldaps://dc.corp.test", org[0])
    with pytest.raises(RuntimeError, match="ldap_bind_password"):
        ldap_dir.connection(caller)


# --- one deadline, one size --------------------------------------------------------------------------------
@pytest.fixture
def short(monkeypatch):
    """A whole answer may take half a second and hold 2,000 bytes."""
    monkeypatch.setattr(outbound, "ANSWER_S", 0.5)
    monkeypatch.setattr(outbound, "ANSWER_BYTES", 2000)


def _took(call):
    start = time.monotonic()
    with pytest.raises(gophish_sync.GoPhishError) as refused:
        call()
    return time.monotonic() - start, str(refused.value)


ASK = pytest.mark.parametrize("ask", [
    lambda url: gophish_sync._get(url, "k", "/api/campaigns/", False),
    lambda url: gophish_admin._request(url, "k", "GET", "/api/pages/", None, False)],
    ids=["the sync", "a control"])


@ASK
@pytest.mark.parametrize("slow", ["the status line", "the body", "an error's body"])
def test_a_gophish_that_drips_is_cut_off_at_the_deadline(short, ask, slow):
    at_once, dripped = {"the status line": (b"", head(20) + b"[]"), "the body": (head(1000), b" " * 1000),
                        "an error's body": (head(1000, status="500 Broken"), b" " * 1000)}[slow]
    with Drip(at_once, dripped) as server:
        took, said = _took(lambda: ask(server.url.rstrip("/")))
    assert took < 2.5                                                     # Drip itself gives up after 4 s
    assert ("API error 500" if slow == "an error's body" else "GoPhish did not answer in time") in said


@ASK
def test_an_answer_above_the_size_is_refused(short, ask):
    with Drip(head(2000) + b"[" + b" " * 1998 + b"]") as server:
        assert ask(server.url.rstrip("/")) == []                         # just as large as it may be
    with Drip(head(2001) + b"[" + b" " * 1999 + b"]") as server:
        _, said = _took(lambda: ask(server.url.rstrip("/")))
    assert "larger than" in said


# --- LDAP: a server of the test's own, speaking just enough of it ------------------------------------------
def _ber(tag, *parts):
    body = b"".join(parts)
    size = bytes([len(body)]) if len(body) < 128 else b"\x82" + len(body).to_bytes(2, "big")
    return bytes([tag]) + size + body


def _done(tag):
    return _ber(tag, b"\x0a\x01\x00", b"\x04\x00", b"\x04\x00")        # success, no name, no words


def _person(mail):
    return _ber(0x64, _ber(4, b"cn=x"), _ber(0x30, _ber(0x30, _ber(4, b"mail"), _ber(0x31, _ber(4, mail)))))


@contextmanager
def _ldap_server(*answers, every=0.05, ended=None):
    """Takes one connection; to the n-th request it sends the n-th of `answers`: the LDAP operations whole, or
    - raw bytes - one byte at a time, `every` seconds apart (0: at once), until the client goes. `ended`: set
    once the client has ended the connection after the last of them."""
    listener = socket.create_server(("127.0.0.1", 0))
    listener.settimeout(5)
    gone = threading.Event()

    def serve():
        try:
            conn, _ = listener.accept()
            with conn:
                conn.settimeout(5)
                for answer in answers:
                    request = conn.recv(4096)
                    if isinstance(answer, bytes):
                        for i in range(len(answer) if every else 1):
                            if gone.is_set():
                                return
                            conn.sendall(answer[i:i + 1] if every else answer)
                            time.sleep(every)
                    else:
                        message = request[request.index(b"\x02\x01"):][:3]           # its number, sent back
                        conn.sendall(b"".join(_ber(0x30, message, op) for op in answer))
                if ended is not None:
                    while conn.recv(4096):          # its unbind, then the end
                        pass
                    ended.set()
        except OSError:
            return
    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        yield f"ldap://127.0.0.1:{listener.getsockname()[1]}"
    finally:
        gone.set()
        listener.close()
        thread.join(6)


def _search(uri):
    return ldap_dir._entries(uri, "cn=reader", "pw", "dc=test", "(objectClass=*)")


BOUND = [_done(0x61)]


def test_a_directory_that_answers_is_read_as_before():
    with _ldap_server(BOUND, [_person(b"ann@corp.test"), _person(b"bo@corp.test"), _done(0x65)]) as uri:
        assert sorted(row["mail"] for row in _search(uri)) == ["ann@corp.test", "bo@corp.test"]


def test_a_directory_that_refuses_the_bind_is_said():
    refused = _ber(0x61, b"\x0a\x01\x31", b"\x04\x00", b"\x04\x00")           # invalidCredentials (49)
    with (_ldap_server([refused]) as uri,
          pytest.raises(ldap_dir.LdapError, match="cannot bind.*invalidCredentials")):
        _search(uri)


@pytest.mark.parametrize("how", ["refused", "it breaks"])
def test_a_bind_that_fails_leaves_no_connection_open(monkeypatch, how):
    """out-7 of the check of the fixes (N3869): it stayed open until Python's collector happened to run, and a
    wrong password tried again and again left one after the other at the domain controller."""
    import ldap3
    answers = [[_ber(0x61, b"\x0a\x01\x31", b"\x04\x00", b"\x04\x00")]]
    if how == "it breaks":
        def breaks(*a, **kw):
            raise RuntimeError("broke")
        monkeypatch.setattr(ldap3.Connection, "bind", breaks)
        answers = []
    ended = threading.Event()
    gc.collect()
    gc.disable()
    try:
        with _ldap_server(*answers, ended=ended) as uri:
            with pytest.raises(ldap_dir.LdapError) as failed:
                _search(uri)
            assert ended.wait(3), "the server still waits for the end of the connection"
        assert {"refused": "invalidCredentials", "it breaks": "broke"}[how] in str(failed.value)
    finally:
        gc.enable()


# the first bytes of a message of 1,048,576 bytes, whose rest comes a byte at a time
ENDLESS = b"\x30\x84\x00\x10\x00\x00" + b"\x00" * 1000


@pytest.mark.parametrize("answers", [(ENDLESS,), (BOUND, ENDLESS)], ids=["at the bind", "at the search"])
def test_a_directory_that_drips_is_cut_off_at_the_deadline(short, answers):
    start = time.monotonic()
    with _ldap_server(*answers) as uri, pytest.raises(ldap_dir.LdapError, match="longer than|timed out"):
        _search(uri)
    assert time.monotonic() - start < 3


def test_a_directorys_answer_above_the_size_is_refused(short):
    with (_ldap_server(BOUND, b"\x30\x84\x00\x10\x00\x00" + b"\x00" * 4000, every=0) as uri,
          pytest.raises(ldap_dir.LdapError, match="larger than")):
        _search(uri)
