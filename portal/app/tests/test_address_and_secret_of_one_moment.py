"""GitHub's Postgres job, 23 December: what a call needs - an address, and the secret saved for it - was read
one after the other, and a save between the two sent the new address's secret to the address before it (the
backend's outbound.before_call). The portal did the same with its connection to PhishAwareness and with
the ticketing webhook; there the webhook's name is looked up between the two, which can take seconds.

Both are read in one statement now, and of two administrators' saves at once the later one stands whole
(N4040, N4041). On a database FILE, with a connection for each request as in production (conftest.file_db)."""
import threading
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

import app.db as dbm
from app import models as m
from app import pa_client as pa
from app import routes_admin, ticket
from app.main import app
from app.tests.accounts import admin_sign_in
from app.tests.conftest import auth

pytestmark = pytest.mark.usefixtures("file_db")

X, Y = "https://x.example", "https://y.example"
BOSS = "boss@acme.test"


def _hook(host: str, secret: str) -> None:
    """The webhook saved: `host`, with its own header."""
    with dbm.SessionLocal() as db:
        c = db.query(m.TicketConfig).one_or_none() or m.TicketConfig(id="singleton")
        c.enabled, c.webhook_url = True, host
        c.auth_header_name, c.auth_header_value = "Authorization", secret
        db.add(c)
        db.commit()


def _connection(host: str, token: str) -> None:
    with dbm.SessionLocal() as db:
        s = db.query(m.Setting).one_or_none() or m.Setting(id="singleton")
        s.pa_base_url, s.pa_service_token = host, token
        db.add(s)
        db.commit()


def _before(parts: tuple, act):
    """`act()` once, right before the first statement that holds each of `parts`; whether it ran, its end."""
    done = []

    def hook(conn, cursor, statement, parameters, context, executemany):
        if not done and all(part in statement for part in parts):
            done.append(True)
            act()
    event.listen(dbm.engine, "before_cursor_execute", hook)
    return done, lambda: event.remove(dbm.engine, "before_cursor_execute", hook)


def _meanwhile(do):
    """`do` in a thread of its own, until it ends or has waited a second at the lock the paused one holds."""
    said = {}
    other = threading.Thread(target=lambda: said.update(answer=do()))

    def act():
        other.start()
        other.join(1.0)
    return act, lambda: (other.join(40), said["answer"])[1]


# --- what a call needs -----------------------------------------------------------------------
def test_the_connection_is_of_one_moment():
    _connection(X, "token of x")
    with dbm.SessionLocal() as db:
        row = db.query(m.Setting).one()                             # the request holds the row, read before
        assert row.pa_base_url == X
        _connection(Y, "token of y")
        conn = pa.resolve_conn(db)
    assert (conn.base_url, conn.token) == (Y, "token of y")


def test_a_ticket_goes_with_the_header_of_its_own_address(monkeypatch):
    _hook(X, "of x")
    sent = []

    def looked_up(url):             # as long as the name is looked up, another administrator saves
        _hook(Y, "of y")

    def post(url, json, headers):
        sent.append((url, headers.get("Authorization")))
        return SimpleNamespace(status_code=200, text="")
    monkeypatch.setattr(ticket, "check_webhook_url", looked_up)
    monkeypatch.setattr(ticket, "_post", post)
    with dbm.SessionLocal() as db:
        assert ticket.send_test(db)["ok"] is True
    assert sent == [(X, "of x")]


# --- two saves at once -----------------------------------------------------------------------
@pytest.fixture
def boss(client, fake_pa):
    return auth(admin_sign_in(client, BOSS)["session"])


def _save_hook(h, host, secret):
    return TestClient(app).put("/api/portal/admin/ticket-config", headers=h, json={
        "enabled": True, "webhook_url": host, "system_label": "Jira", "auth_header_name": "Authorization",
        "auth_header_value": secret}).status_code


def _stored_hook():
    with dbm.SessionLocal() as db:
        c = db.query(m.TicketConfig).one()
        return c.webhook_url, c.auth_header_value


def test_a_webhook_saved_while_a_name_is_looked_up_keeps_its_own_header(boss, monkeypatch):
    """The first saves x, the address on record, with a new header; the second y with its own while x is
    looked up. The first ends last, so x stands, with x's header."""
    _hook(X, "of x")
    act, answer = _meanwhile(lambda: _save_hook(boss, Y, "of y"))
    looked_up = []

    def names(url):
        if not looked_up:
            looked_up.append(url)
            act()
    monkeypatch.setattr(routes_admin, "check_webhook_url", names)
    assert _save_hook(boss, X, "new of x") == 200 and answer() == 200
    assert _stored_hook() == (X, "new of x")


def test_a_webhook_about_to_be_written_is_waited_for(boss, monkeypatch):
    """The first moves to y and is about to write; the second saves x, the address it still finds on record,
    with a new header. It waits, and stands whole: never y with x's header."""
    _hook(X, "of x")
    monkeypatch.setattr(routes_admin, "check_webhook_url", lambda url: None)
    act, answer = _meanwhile(lambda: _save_hook(boss, X, "new of x"))
    done, stop = _before(("UPDATE ticket_config SET", "webhook_url"), act)
    try:
        assert _save_hook(boss, Y, "of y") == 200 and answer() == 200 and done
    finally:
        stop()
    assert _stored_hook() == (X, "new of x")


def _save_connection(h, shown, **change):
    """What the Settings form sends: the connection as shown, and the change."""
    return TestClient(app).put("/api/portal/admin/settings", headers=h, json={
        "pa_base_url": shown["pa_base_url"], "pa_tenant_id": shown["pa_tenant_id"], **change})


def _stored_connection():
    with dbm.SessionLocal() as db:
        s = db.query(m.Setting).one()
        return s.pa_base_url, s.pa_service_token


@pytest.fixture
def shown(client, boss):
    return client.get("/api/portal/admin/settings", headers=boss).json()


def test_a_connection_about_to_be_written_is_waited_for(boss, shown):
    """The first moves the portal to y and is about to write; the second saves the address on record with a
    new token. It waits, and stands whole: the token of here never goes to y."""
    here = shown["pa_base_url"]
    _connection(here, "of here")
    act, answer = _meanwhile(
        lambda: _save_connection(boss, shown, pa_service_token="new of here", code="123456"))
    done, stop = _before(("UPDATE settings SET", "pa_base_url"), act)
    try:
        first = _save_connection(boss, shown, pa_base_url=Y, pa_service_token="of y", code="123456")
        assert first.status_code == 200 and answer().status_code == 200 and done
    finally:
        stop()
    assert _stored_connection() == (here, "new of here")


def test_a_save_of_the_policy_never_moves_the_connection_back_without_a_code(boss, shown):
    """The form sends the connection as it shows it with every save. Another administrator moved it meanwhile,
    with a code: this save, which had none to give, is asked for one - it moves nothing back."""
    here = shown["pa_base_url"]
    _connection(here, "of here")
    act, answer = _meanwhile(lambda: _connection(Y, "of y"))
    done, stop = _before(("UPDATE settings SET", "settings.id"), act)           # right before it holds the row
    try:
        r = _save_connection(boss, shown, inperson_after_days=37)
        answer()
    finally:
        stop()
    assert done and (r.status_code, r.json()["code"]) == (403, "code_needed"), r.text
    assert _stored_connection() == (Y, "of y")
