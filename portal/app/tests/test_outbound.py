"""
Regression tests for the ticketing webhook's destination (audit finding H8,
portal side).

An admin types the webhook URL, and the portal POSTs every escalation to it
- with the configured auth header - and stores up to 300 bytes of the
answer for the admin to read: a server-side request forgery probe into the
network the portal runs in (cloud metadata, internal services).
"""
import ipaddress

import pytest

from app import outbound
from app.config import settings
from app.tests.conftest import auth


@pytest.mark.parametrize("url", [
    "https://tickets.example/hook", "https://8.8.8.8/hook", "http://jira.example:8080/x"])
def test_public_hosts_are_allowed(url):
    assert outbound.check_webhook_url(url) == url


@pytest.mark.parametrize("url", [
    "http://127.0.0.1:8000/api", "http://localhost/x", "http://169.254.169.254/latest",
    "http://10.0.0.5/hook", "http://[::1]/x", "file:///etc/passwd", "https://"])
def test_internal_addresses_are_refused(url):
    with pytest.raises(outbound.HostNotAllowed):
        outbound.check_webhook_url(url)


def test_a_name_for_an_internal_address_is_refused_unless_listed(monkeypatch):
    monkeypatch.setattr(outbound, "_addresses",
                        lambda host: {ipaddress.ip_address("10.1.2.3")})
    with pytest.raises(outbound.HostNotAllowed):
        outbound.check_webhook_url("https://jira.corp.example/hook")
    monkeypatch.setattr(settings, "TICKET_HOST_ALLOWLIST", ".corp.example")
    assert outbound.check_webhook_url("https://jira.corp.example/hook")


def _admin(client):
    r = client.post("/api/portal/admin/auth/login", json={"email": "a@acme.test", "password": "x"})
    return r.json()["access_token"]


def test_the_config_refuses_an_internal_webhook(client, fake_pa):
    tok = _admin(client)
    r = client.put("/api/portal/admin/ticket-config", headers=auth(tok),
                   json={"enabled": True, "webhook_url": "http://127.0.0.1:8000/api"})
    assert r.status_code == 400 and "PORTAL_TICKET_HOST_ALLOWLIST" in r.json()["detail"]


def test_a_stored_internal_webhook_is_never_called(client, fake_pa, monkeypatch):
    import app.db as dbm
    from app import models as m
    from app import ticket
    db = dbm.SessionLocal()
    try:
        cfg = db.query(m.TicketConfig).filter_by(id="singleton").first() or m.TicketConfig(id="singleton")
        cfg.enabled, cfg.webhook_url = True, "http://169.254.169.254/latest"
        db.merge(cfg)
        db.commit()
        monkeypatch.setattr(ticket.httpx, "post", lambda *a, **k: pytest.fail("posted"))
        out = ticket.send_test(db)
        assert out["ok"] is False and "allowlist" in out["reason"]
    finally:
        db.close()


def test_redirects_are_never_followed(client, fake_pa, monkeypatch):
    from app import ticket
    seen = {}

    class R:
        status_code, text = 201, "ok"
    monkeypatch.setattr(ticket.httpx, "post", lambda url, **kw: seen.update(kw) or R())
    tok = _admin(client)
    client.put("/api/portal/admin/ticket-config", headers=auth(tok),
               json={"enabled": True, "webhook_url": "https://tickets.example/hook"})
    client.post("/api/portal/admin/ticket-config/test", headers=auth(tok))
    assert seen.get("follow_redirects") is False


def test_a_name_that_does_not_resolve_is_refused_unless_listed(monkeypatch):
    # behind an HTTP proxy the proxy would resolve it - maybe to an internal host
    monkeypatch.setattr(outbound, "_addresses", lambda host: set())
    with pytest.raises(outbound.HostNotAllowed):
        outbound.check_webhook_url("https://jira.internal.example/hook")
    monkeypatch.setattr(settings, "TICKET_HOST_ALLOWLIST", "jira.internal.example")
    assert outbound.check_webhook_url("https://jira.internal.example/hook")


def test_the_webhook_ignores_proxy_settings(client, fake_pa, monkeypatch):
    from app import ticket
    seen = {}

    class R:
        status_code, text = 201, "ok"
    monkeypatch.setattr(ticket.httpx, "post", lambda url, **kw: seen.update(kw) or R())
    tok = _admin(client)
    client.put("/api/portal/admin/ticket-config", headers=auth(tok),
               json={"enabled": True, "webhook_url": "https://tickets.example/hook"})
    client.post("/api/portal/admin/ticket-config/test", headers=auth(tok))
    assert seen.get("trust_env") is False



def test_a_non_ascii_host_is_checked_as_the_request_will_send_it(monkeypatch):
    # getaddrinfo (IDNA 2003) and httpx (IDNA 2008) spell some names
    # differently; the check must resolve the name httpx will connect to
    def answer(host):
        internal = host.startswith("xn--")
        return {ipaddress.ip_address("10.0.0.9" if internal else "93.184.216.34")}
    monkeypatch.setattr(outbound, "_addresses", answer)
    with pytest.raises(outbound.HostNotAllowed):
        outbound.check_webhook_url("http://stra\u00dfe.example/hook")


def test_nat64_addresses_are_judged_by_the_address_inside(monkeypatch):
    with pytest.raises(outbound.HostNotAllowed):
        outbound.check_webhook_url("http://[64:ff9b::a9fe:a9fe]/latest")
