"""The final security review's po-auth-3 = po-app-9: the PhishAwareness service token or the ticketing header
saved under a PORTAL_ENCRYPTION_KEY this server does not have any more (portal/.env lost, the folder moved to
another PC, a restored portal.db). The portal did not start - the start loads both singleton rows, and each
load decrypted the secret in it - and, while it ran, every administrator's request was a 500. So the token
could not be typed again: Settings needs a running portal.

Now both columns are read only where one is used, and an unreadable one is a state of its own: never "none
set", never the token of the environment in its place, said where somebody looks - and typed again in
Settings.
"""
import logging

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import event

import app.db as dbm
from app import models as m
from app import pa_client as pa
from app import remediation as rem
from app import ticket
from app.config import settings
from app.main import app
from app.tests.accounts import admin_sign_in, make_employee
from app.tests.conftest import auth, set_setting

SETTINGS = "/api/portal/admin/settings"
TICKETING = "/api/portal/admin/ticket-config"
HOOK = "https://tickets.example/hook"
_REAL_TEST, _REAL_GET = pa.test_connection, pa.get_by_email        # before fake_pa replaces them


def _lose_the_key(monkeypatch) -> None:
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", "")


def _raw(table: str, column: str):
    with dbm.SessionLocal() as db:
        return db.connection().exec_driver_sql(f"SELECT {column} FROM {table}").scalar()


@pytest.fixture
def lost(client, fake_pa, monkeypatch):
    """Both secrets saved, then the key lost."""
    set_setting(pa_base_url="https://pa.acme.test", pa_tenant_id="T1", pa_service_token="svc-token")
    with dbm.SessionLocal() as db:
        db.merge(m.TicketConfig(id="singleton", enabled=True, webhook_url=HOOK,
                                auth_header_name="Authorization", auth_header_value="Bearer s3cret"))
        db.commit()
    _lose_the_key(monkeypatch)


def _admin(client):
    return auth(admin_sign_in(client)["session"])


@pytest.mark.parametrize("which", ["token", "header"])
def test_the_portal_starts(file_db, monkeypatch, which):
    if which == "token":
        set_setting(pa_service_token="svc-token")
    else:
        with dbm.SessionLocal() as db:
            db.merge(m.TicketConfig(id="singleton", auth_header_name="X-Key", auth_header_value="s3cret"))
            db.commit()
    _lose_the_key(monkeypatch)
    with TestClient(app) as started:               # the lifespan: init_db, ensure_seed, the encryption step
        assert started.get("/health").status_code == 200


def test_a_load_of_either_row_reads_no_secret():
    sql = []

    def statement(conn, cursor, text, *rest):
        sql.append(text)
    event.listen(dbm.engine, "before_cursor_execute", statement)
    try:
        with dbm.SessionLocal() as db:
            assert rem.ensure_setting(db).id == "singleton"
            assert db.query(m.TicketConfig).one().id == "singleton"
    finally:
        event.remove(dbm.engine, "before_cursor_execute", statement)
    assert any("FROM settings" in s for s in sql) and any("FROM ticket_config" in s for s in sql)
    assert not [s for s in sql if "pa_service_token" in s or "auth_header_value" in s]


def test_an_administrator_signs_in_and_every_settings_page_answers(client, lost):
    h = _admin(client)
    shown = client.get(SETTINGS, headers=h)
    assert shown.status_code == 200, shown.text
    assert shown.json()["pa_service_token_set"] is False and shown.json()["pa_service_token_unreadable"]
    tickets = client.get(TICKETING, headers=h)
    assert tickets.status_code == 200, tickets.text
    assert (tickets.json()["auth_header_set"], tickets.json()["auth_header_unreadable"]) == (False, True)
    for page in ("overview", "employees", "modules", "policies", "tickets", "activity", "sign-in-countries"):
        assert client.get(f"/api/portal/admin/{page}", headers=h).status_code == 200, page


def test_a_readable_secret_is_never_called_unreadable(client, fake_pa):
    set_setting(pa_service_token="svc-token")
    h = _admin(client)
    assert client.get(SETTINGS, headers=h).json()["pa_service_token_unreadable"] is False
    assert client.get(TICKETING, headers=h).json()["auth_header_unreadable"] is False


def test_the_token_is_typed_again_in_settings(client, lost, fake_pa):
    h = _admin(client)
    # a new token is a change of the connection: the administrator's own code (P10)
    asked = client.put(SETTINGS, json={"pa_service_token": "new-token"}, headers=h)
    assert asked.json()["code"] == "code_needed"
    r = client.put(SETTINGS, json={"pa_service_token": "new-token", "code": "123456"}, headers=h)
    assert r.status_code == 200, r.text
    assert (r.json()["pa_service_token_set"], r.json()["pa_service_token_unreadable"]) == (True, False)
    with dbm.SessionLocal() as db:
        assert pa.resolve_conn(db).token == "new-token"


def test_another_setting_is_saved_and_the_unreadable_token_stays_as_it_is(client, lost, fake_pa):
    """The old key put back opens it again: nothing overwrites it but a new token."""
    kept, h = _raw("settings", "pa_service_token"), _admin(client)
    shown = client.get(SETTINGS, headers=h).json()
    r = client.put(SETTINGS, headers=h, json={"pa_base_url": shown["pa_base_url"], "pa_tenant_id": "T1",
                                              "onboarding_floor": 35, "inperson_after_days": 41})
    assert r.status_code == 200, r.text                  # no code asked: the connection is as it was
    assert r.json()["inperson_after_days"] == 41 and fake_pa.step_ups == []
    assert _raw("settings", "pa_service_token") == kept


def test_an_emptied_token_field_is_a_change_of_the_connection(client, lost, fake_pa, monkeypatch):
    """"" takes the stored token away, and the environment's is used: another connection - a code."""
    monkeypatch.setattr(settings, "PA_SERVICE_TOKEN", "")
    h = _admin(client)
    assert client.put(SETTINGS, json={"pa_service_token": ""}, headers=h).json()["code"] == "code_needed"


def test_the_environments_token_does_not_stand_in_for_it(lost, monkeypatch):
    monkeypatch.setattr(settings, "PA_SERVICE_TOKEN", "the-boot-value")
    with dbm.SessionLocal() as db:
        conn = pa.resolve_conn(db)
    assert (conn.token, conn.unreadable) == ("", True)
    assert (conn.base_url, conn.tenant_id) == ("https://pa.acme.test", "T1")


def test_test_connection_and_a_sync_say_what_is_wrong(client, lost, fake_pa, monkeypatch, caplog):
    make_employee(fake_pa, "ann@acme.test")
    monkeypatch.setattr(pa, "test_connection", _REAL_TEST)
    monkeypatch.setattr(pa, "get_by_email", _REAL_GET)
    h = _admin(client)
    said = client.post(SETTINGS + "/test", headers=h).json()
    assert (said["ok"], said["token_set"]) == (False, False)
    assert "cannot be read" in said["error"] and "PORTAL_ENCRYPTION_KEY" in said["error"]
    monkeypatch.setattr(logging.getLogger("app"), "propagate", True)
    r = client.post("/api/portal/admin/sync", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["unreachable"] == 1
    [line] = {x.getMessage() for x in caplog.records if x.getMessage().startswith("sync: PhishAwareness")}
    assert "not configured: the stored service token cannot be read" in line


def test_a_ticket_without_its_header_is_not_sent(client, lost, monkeypatch):
    """The header is what the ticketing system knows the portal by: sent without it, the person's data would
    go out to be refused. The attempt is in the ticket log, with the reason."""
    monkeypatch.setattr(ticket.httpx, "post", lambda *a, **k: pytest.fail("sent"))
    with dbm.SessionLocal() as db:
        out = ticket.send_test(db)
        assert out["ok"] is False and "cannot be read" in out["reason"]
        row = db.query(m.TicketLog).one()
        assert (row.ok, row.status_code) == (False, None) and "PORTAL_ENCRYPTION_KEY" in row.response_snippet


def test_the_header_is_typed_again_on_the_ticketing_page(client, lost, monkeypatch):
    kept, h = _raw("ticket_config", "auth_header_value"), _admin(client)
    form = {"enabled": True, "webhook_url": HOOK, "auth_header_name": "Authorization"}
    r = client.put(TICKETING, headers=h, json={**form, "system_label": "Desk"})
    assert r.status_code == 200, r.text
    assert (r.json()["system_label"], r.json()["auth_header_unreadable"]) == ("Desk", True)
    assert _raw("ticket_config", "auth_header_value") == kept               # left blank: left alone
    r = client.put(TICKETING, headers=h, json={**form, "auth_header_value": "Bearer new"})
    assert (r.json()["auth_header_set"], r.json()["auth_header_unreadable"]) == (True, False)
    with dbm.SessionLocal() as db:
        assert db.query(m.TicketConfig).one().auth_header_value == "Bearer new"
