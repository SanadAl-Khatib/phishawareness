"""A saved secret goes to the address it was saved for and to no other (the final security review, be-data-10;
design call N3782). An administrator who never knew the GoPhish key, or somebody at an open session, typed
another address and left the key's field empty: the server kept the key and sent it there at once. The same
with the directory account's password, which an LDAP bind sends in clear.

When the scheme, the host or the port changes and no new secret comes with it, the saved one is dropped, and
the answer asks for it again."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.config import settings
from app.db import models as m
from app.integrations import gophish_sync, ldap_dir
from app.main import app
from app.tests.accounts import headers_for

GP, LDAP = "gophish", "ldap"
SAID = {GP: "Enter the API key again: the saved one was for the address before this one, and is gone.",
        LDAP: "Enter the bind password again: the saved one was for the address before this one, and is "
              "gone."}


@pytest.fixture
def org(fresh_db, monkeypatch):
    monkeypatch.setattr(settings, "INTEGRATION_HOST_ALLOWLIST", ".corp.test")
    monkeypatch.setattr(settings, "GOPHISH_API_URL", "https://server.corp.test:3333")
    monkeypatch.setattr("app.integrations.outbound._addresses", lambda host: set())
    with base.SessionLocal() as s:
        t = m.Tenant(name="Acme", gophish_base_url="https://gp.corp.test", gophish_api_key="the-key",
                     ldap_uri="ldaps://dc.corp.test", ldap_bind_dn="cn=r", ldap_bind_password="the-password",
                     ldap_base_dn="dc=test")
        s.add_all([t, m.Tenant(name="Beside it")])
        s.commit()
        return t.id


@pytest.fixture
def sent(monkeypatch):
    """Where each secret went: [(address, secret)]."""
    seen = []
    monkeypatch.setattr(gophish_sync, "_get", lambda url, key, path, verify: (
        seen.append((url, key)) or {"total": 0, "campaigns": []}))
    monkeypatch.setattr(ldap_dir, "_entries",
                        lambda uri, dn, pw, *a, **kw: seen.append((uri, pw)) or [])
    return seen


def _save(org, which, body) -> dict:
    client = TestClient(app)
    auth = headers_for(client, org)
    r = client.post(f"/api/v1/tenants/{org}/manage/integration/{which}/config", headers=auth, json=body)
    assert r.status_code == 200, r.text
    client.get(f"/api/v1/tenants/{org}/manage/integration/{which}/status", headers=auth)
    return r.json()


def _held(org) -> tuple:
    with base.SessionLocal() as s:
        return s.query(m.Tenant.gophish_api_key, m.Tenant.ldap_bind_password).filter_by(id=org).one()


@pytest.mark.parametrize("which, field, moved", [
    (GP, "base_url", "https://thief.corp.test"), (GP, "base_url", "http://gp.corp.test"),
    (GP, "base_url", "https://gp.corp.test:8443"),
    (GP, "base_url", ""),                                       # the server-wide address, from here on
    (LDAP, "uri", "ldap://dc.corp.test"), (LDAP, "uri", "ldaps://thief.corp.test"),
    (LDAP, "uri", "ldaps://dc.corp.test:1636")])
def test_a_moved_address_drops_the_secret_and_nothing_is_sent(org, sent, which, field, moved):
    said = _save(org, which, {field: moved})
    key, password = _held(org)
    assert (key, password) == ((None, "the-password") if which == GP else ("the-key", None))
    assert said["error"] == SAID[which]
    assert said["api_key_set" if which == GP else "bind_password_set"] is False
    assert sent == []


@pytest.mark.parametrize("which, before, after", [
    (GP, "https://gp.corp.test:3333", "http://gp.corp.test:3333"),
    (LDAP, "ldaps://dc.corp.test:636", "ldap://dc.corp.test:636")])
def test_the_scheme_alone_moves_it_where_the_port_is_written_out(org, sent, which, before, after):
    """GoPhish's own port is 3333 with either scheme: the key would go there in clear."""
    column, field = ("gophish_base_url", "base_url") if which == GP else ("ldap_uri", "uri")
    with base.SessionLocal() as s:
        setattr(s.get(m.Tenant, org), column, before)
        s.commit()
    assert _save(org, which, {field: after})["error"] == SAID[which]
    assert _held(org)[which == LDAP] is None and sent == []


@pytest.mark.parametrize("which, body", [
    (GP, {"base_url": "https://new.corp.test", "api_key": "a-new-key"}),
    (LDAP, {"uri": "ldaps://new.corp.test", "bind_password": "a-new-password"})])
def test_a_new_secret_that_comes_with_it_is_kept(org, sent, which, body):
    address, secret = body.values()
    _save(org, which, body)
    assert set(sent) == {(address, secret)}


@pytest.mark.parametrize("which, field, same", [
    (GP, "base_url", "https://gp.corp.test/"), (GP, "base_url", "https://GP.corp.test:443/gophish"),
    (LDAP, "uri", "LDAPS://dc.corp.test:636")])
def test_the_same_server_written_otherwise_keeps_it(org, sent, which, field, same):
    said = _save(org, which, {field: same})
    assert said.get("error") != SAID[which] and _held(org) == ("the-key", "the-password")
    assert {secret for _, secret in sent} == {"the-key" if which == GP else "the-password"}


@pytest.mark.parametrize("which, body", [(GP, {"verify_tls": True}), (LDAP, {"base_dn": "dc=new"}),
                                         (GP, {"base_url": "https://gp.corp.test"})])
def test_a_save_that_moves_nothing_keeps_it(org, sent, which, body):
    _save(org, which, body)
    assert _held(org) == ("the-key", "the-password")


def test_a_key_of_its_own_on_the_server_wide_address_is_kept_only_there(org, sent):
    """An organisation with a key and no address uses the server-wide address: that one is what a new address
    is compared with."""
    with base.SessionLocal() as s:
        s.get(m.Tenant, org).gophish_base_url = None
        s.commit()
    _save(org, GP, {"base_url": "https://server.corp.test:3333"})
    assert _held(org)[0] == "the-key"
    _save(org, GP, {"base_url": "https://thief.corp.test"})
    assert _held(org)[0] is None
    assert {url for url, _ in sent} == {"https://server.corp.test:3333"}


def test_a_secret_saved_before_any_address_goes_to_none_it_was_not_saved_for(org, sent):
    """The one case in two steps that worked before: password first, address after. The password was saved for
    no address, so it is asked for again."""
    with base.SessionLocal() as s:
        s.get(m.Tenant, org).ldap_uri = None
        s.commit()
    said = _save(org, LDAP, {"uri": "ldaps://dc.corp.test"})
    assert _held(org)[1] is None and said["error"] == SAID[LDAP] and sent == []


def test_where_no_secret_was_saved_nothing_is_said_of_one(org, sent):
    with base.SessionLocal() as s:
        t = s.get(m.Tenant, org)
        t.gophish_api_key, t.ldap_bind_password = None, None
        s.commit()
    assert _save(org, GP, {"base_url": "https://new.corp.test"})["error"] != SAID[GP]
    assert _save(org, LDAP, {"uri": "ldaps://new.corp.test"}).get("error") is None


@pytest.mark.parametrize("which, column, body", [
    (GP, "gophish_api_key", {"base_url": "https://thief.corp.test"}),
    (LDAP, "ldap_bind_password", {"uri": "ldaps://thief.corp.test"})])
def test_a_secret_this_server_cannot_read_is_dropped_too(org, sent, which, column, body):
    from app.tests.lost_key_cases import lose
    lose(org, (column,))
    assert _save(org, which, body)["error"] == SAID[which]
    assert _held(org)[which == LDAP] is None


def test_the_audit_row_says_it(org, sent):
    _save(org, GP, {"base_url": "https://new.corp.test"})
    _save(org, LDAP, {"uri": "ldaps://new.corp.test"})
    with base.SessionLocal() as s:
        rows = {a.action: a.detail for a in s.query(m.AuditLog).filter_by(tenant_id=org)}
    assert (rows["set_gophish_config"]["api_key_set"], rows["set_gophish_config"]["api_key_dropped"]) == (
        False, True)
    assert (rows["set_ldap_config"]["password_set"], rows["set_ldap_config"]["password_dropped"]) == (
        False, True)
