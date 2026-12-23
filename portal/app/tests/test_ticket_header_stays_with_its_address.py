"""The final security review's po-app-5: the ticketing webhook could be pointed at another server and the
stored auth header, which no screen ever shows, went there with the next ticket ("Send test ticket" was
enough). Nothing recorded who had done it; SECURITY.md said such changes are audit-logged.

The header goes with the scheme, host and port it was saved for. A change of the webhook, the PhishAwareness
connection or the policy's numbers is on the portal's record, with the administrator's address."""
import pytest
from sqlalchemy import text

import app.db as dbm
from app import models as m
from app.config import settings
from app.tests.accounts import admin_sign_in
from app.tests.conftest import auth, set_setting
from app.tests.drip import head
from app.tests.test_ticket_call_bounded import Host

TICKETING = "/api/portal/admin/ticket-config"
SETTINGS = "/api/portal/admin/settings"
HOOK = "https://tickets.example/services/T0-secret-path"
SECRET = "Bearer the-real-ticket-secret"
BOSS = "boss@acme.test"


@pytest.fixture
def boss(client, fake_pa):
    return auth(admin_sign_in(client, BOSS)["session"])


def _save(client, h, url, **more):
    """What the Ticketing form sends: the header's value only when it was typed."""
    return client.put(TICKETING, headers=h, json={"enabled": True, "webhook_url": url, "system_label": "Jira",
                                                  "auth_header_name": "Authorization", **more})


def _stored():
    with dbm.SessionLocal() as db:
        c = db.query(m.TicketConfig).one()
        return c.webhook_url, c.auth_header_value


def _records(action=None) -> list[m.PortalAuditLog]:
    with dbm.SessionLocal() as db:
        rows = db.query(m.PortalAuditLog).order_by(text("rowid")).all()          # as they were written
        return [r for r in rows if action in (None, r.action)]


# --- the header ------------------------------------------------------------------------------
@pytest.mark.parametrize("url", ["https://evil.example/hook", "http://tickets.example/hook",
                                 "https://tickets.example:8443/hook", "https://x.tickets.example/hook"])
def test_another_address_does_not_get_the_stored_header(client, boss, url):
    assert _save(client, boss, HOOK, auth_header_value=SECRET).status_code == 200
    r = _save(client, boss, url)
    assert r.status_code == 200, r.text
    assert (r.json()["auth_header_set"], r.json()["auth_header_dropped"]) == (False, True)
    assert _stored() == (url, None)


def test_an_emptied_address_drops_it_too(client, boss):
    """Else "" saved first and the new address second would carry it there."""
    _save(client, boss, HOOK, auth_header_value=SECRET)
    assert _save(client, boss, "").json()["auth_header_dropped"] is True
    _save(client, boss, "https://evil.example/hook")
    assert _stored() == ("https://evil.example/hook", None)


def test_a_header_kept_without_an_address_is_not_given_to_a_new_one(client, boss):
    """A row from before the rule: the address emptied, the header still stored."""
    with dbm.SessionLocal() as db:
        db.merge(m.TicketConfig(id="singleton", auth_header_name="Authorization", auth_header_value=SECRET))
        db.commit()
    assert _save(client, boss, "https://evil.example/hook").json()["auth_header_set"] is False


@pytest.mark.parametrize("url", ["https://tickets.example/another/path?x=1", "HTTPS://Tickets.Example:443/hook",
                                 HOOK])
def test_the_same_server_keeps_it(client, boss, url):
    _save(client, boss, HOOK, auth_header_value=SECRET)
    r = _save(client, boss, url)
    assert (r.json()["auth_header_set"], r.json()["auth_header_dropped"]) == (True, False)
    assert _stored() == (url, SECRET)


def test_a_new_value_typed_with_the_new_address_is_kept(client, boss):
    _save(client, boss, HOOK, auth_header_value=SECRET)
    r = _save(client, boss, "https://new.example/hook", auth_header_value="Bearer new")
    assert (r.json()["auth_header_set"], r.json()["auth_header_dropped"]) == (True, False)
    assert _stored() == ("https://new.example/hook", "Bearer new")


def test_the_new_server_never_sees_it(client, boss, monkeypatch):
    """The review's own case: two servers on one host, a port apart."""
    monkeypatch.setattr(settings, "TICKET_HOST_ALLOWLIST", "127.0.0.1")
    with Host(head(2) + b"ok") as own, Host(head(2) + b"ok") as other:
        _save(client, boss, own.url, auth_header_value=SECRET)
        assert client.post(TICKETING + "/test", headers=boss).json()["ok"] is True
        _save(client, boss, other.url)
        assert client.post(TICKETING + "/test", headers=boss).json()["ok"] is True
        assert SECRET.encode() in own.request
        assert other.request and b"authorization" not in other.request.lower()


# --- the record ------------------------------------------------------------------------------
def test_a_change_of_the_webhook_is_on_record(client, boss):
    _save(client, boss, HOOK, auth_header_value=SECRET)
    _save(client, boss, "https://evil.example:8443/services/T0-secret-path")
    first, second = _records("ticketing_changed")
    assert (first.actor_email, first.subject_id, first.subject_email) == (BOSS, None, None)
    assert first.ip and first.actor_id == "pa-" + BOSS
    assert first.detail == {"changed": ["enabled", "webhook_url", "auth_header_name", "auth_header"],
                            "address": "https://tickets.example", "address_before": None,
                            "auth_header": "set"}
    assert second.detail == {"changed": ["webhook_url", "auth_header"],
                             "address": "https://evil.example:8443", "address_before": "https://tickets.example",
                             "auth_header": "dropped"}
    # neither the header nor the address's path, where some systems keep their secret
    assert not [r for r in _records() if "secret" in str(r.detail)]


def test_a_save_that_changes_nothing_is_not_on_record(client, boss):
    _save(client, boss, HOOK, auth_header_value=SECRET)
    _save(client, boss, HOOK)
    _save(client, boss, f"  {HOOK} ", auth_header_value=SECRET)            # the same value typed again
    assert len(_records()) == 1


def test_a_refused_save_is_not_on_record(client, boss):
    assert _save(client, boss, "http://127.0.0.1/x").status_code == 400
    assert _save(client, boss, HOOK, auth_header_name="no name").status_code == 422
    assert _records() == [] and _stored() == (None, None)


def test_a_change_of_the_policy_numbers_is_on_record(client, boss):
    body = {"onboarding_floor": 40, "inperson_after_days": 30}              # 35 and 30 until now
    assert client.put(SETTINGS, json=body, headers=boss).status_code == 200
    assert client.put(SETTINGS, json=body, headers=boss).status_code == 200  # again: nothing changed
    [row] = _records("settings_changed")
    assert row.actor_email == BOSS and row.detail == {
        "changed": ["onboarding_floor"], "onboarding_floor": 40, "onboarding_floor_before": 35}


def test_a_change_of_the_connection_is_on_record_without_the_token(client, boss):
    set_setting(pa_service_token="old-token")
    own = client.get(SETTINGS, headers=boss).json()["pa_base_url"]
    refused = client.put(SETTINGS, headers=boss, json={"pa_base_url": "https://pa.example.test"})
    assert refused.status_code == 403 and _records() == []                  # no code: nothing changed
    r = client.put(SETTINGS, headers=boss, json={"pa_base_url": "https://pa.example.test/", "code": "123456",
                                                 "pa_service_token": "new-token", "inperson_after_days": 9})
    assert r.status_code == 200, r.text
    [row] = _records("settings_changed")
    assert row.detail == {"changed": ["pa_base_url", "pa_service_token", "inperson_after_days"],
                          "pa_base_url": "https://pa.example.test", "pa_base_url_before": own,
                          "inperson_after_days": 9, "inperson_after_days_before": 30}
    assert "token" not in str(row.detail).replace("pa_service_token", "")


def test_an_unreadable_token_typed_again_is_on_record(client, fake_pa, monkeypatch):
    from cryptography.fernet import Fernet
    set_setting(pa_service_token="svc-token")
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", Fernet.generate_key().decode())
    h = auth(admin_sign_in(client, BOSS)["session"])
    r = client.put(SETTINGS, headers=h, json={"pa_service_token": "svc-token", "code": "123456"})
    assert r.status_code == 200, r.text
    assert _records("settings_changed")[0].detail == {"changed": ["pa_service_token"]}


def test_the_activity_list_shows_who_did_it(client, boss):
    _save(client, boss, HOOK, auth_header_value=SECRET)
    [row] = client.get("/api/portal/admin/activity", headers=boss).json()
    assert (row["action"], row["actor_email"], row["subject_email"]) == ("ticketing_changed", BOSS, None)
    assert SECRET not in str(row)


def test_a_change_and_its_record_are_kept_together(client, boss, monkeypatch):
    """One transaction: a change whose record cannot be written is not made."""
    from sqlalchemy import event

    def refuse(mapper, connection, target):
        raise RuntimeError("the record cannot be written")
    event.listen(m.PortalAuditLog, "before_insert", refuse)
    try:
        with pytest.raises(RuntimeError):
            _save(client, boss, HOOK, auth_header_value=SECRET)
    finally:
        event.remove(m.PortalAuditLog, "before_insert", refuse)
    assert _stored() == (None, None)
