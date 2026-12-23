"""The final security review's po-app-4: a header value or a service token that holds a character no header
can carry (a line break, a vertical tab pasted with it) is refused by the HTTP library - and its refusal names
the whole value, the character escaped, so no search for the secret finds it in the text. That text went into
the ticket log (which operators read), the server log and a sync's answer.

Two halves, both needed: such a value is refused where it is saved, and no error text of a request that could
not be built is ever repeated - a value may have been saved before, or come from the environment."""
import logging

import pytest
from sqlalchemy import create_engine

import app.db as dbm
from app import models as m
from app import pa_client as pa
from app import remediation as rem
from app import ticket
from app.config import settings
from app.tests.accounts import admin_sign_in, make_employee
from app.tests.conftest import auth, set_setting
from app.tests.drip import Drip, head

SETTINGS = "/api/portal/admin/settings"
TICKETING = "/api/portal/admin/ticket-config"
HOOK = "https://tickets.example/hook"
LF, VT, DEL, TAB = chr(10), chr(11), chr(127), chr(9)
SECRET = "s3cret-value"
_REAL_GET = pa.get_by_email                                    # before fake_pa replaces it


def _admin(client):
    return auth(admin_sign_in(client)["session"])


def _header():
    with dbm.SessionLocal() as db:
        c = db.query(m.TicketConfig).one()
        return c.auth_header_name, c.auth_header_value, c.webhook_url


# --- where it is saved -----------------------------------------------------------------------
@pytest.mark.parametrize("bad", [LF, VT, TAB, DEL, chr(0xe9), chr(0x4e2d), chr(0x2026)])
def test_a_header_value_no_header_can_carry_is_refused(client, fake_pa, bad):
    h = _admin(client)
    form = {"enabled": True, "webhook_url": HOOK, "auth_header_name": "Authorization"}
    saved = client.put(TICKETING, headers=h, json={**form, "auth_header_value": "Bearer ok"})
    assert saved.status_code == 200
    r = client.put(TICKETING, headers=h, json={**form, "webhook_url": "https://other.example/x",
                                               "auth_header_value": f"Bearer {SECRET}{bad}x"})
    assert r.status_code == 422 and isinstance(r.json()["detail"], str), r.text
    assert SECRET not in r.text
    assert _header() == ("Authorization", "Bearer ok", HOOK)                 # nothing of the save is kept


@pytest.mark.parametrize("bad", ["X Key", "X:Key", "X-K" + LF + "ey", "X-K" + chr(0xe9) + "y", "(X)"])
def test_a_name_that_is_no_header_name_is_refused(client, fake_pa, bad):
    h = _admin(client)
    r = client.put(TICKETING, headers=h, json={"enabled": True, "webhook_url": HOOK, "auth_header_name": bad,
                                               "auth_header_value": SECRET})
    assert r.status_code == 422 and SECRET not in r.text
    assert _header() == (None, None, None)


@pytest.mark.parametrize("name,value", [("X-Api-Key", "abc 123!~"), ("authorization", "Basic YTpi=="),
                                        (" X_Token.1 ", "  trimmed" + LF)])
def test_an_ordinary_header_is_saved_as_before(client, fake_pa, name, value):
    h = _admin(client)
    r = client.put(TICKETING, headers=h, json={"enabled": True, "webhook_url": HOOK, "auth_header_name": name,
                                               "auth_header_value": value})
    assert r.status_code == 200, r.text
    assert _header()[:2] == (name.strip(), value.strip())


@pytest.mark.parametrize("bad", [LF, VT, DEL, chr(0xe9)])
def test_a_service_token_no_header_can_carry_is_refused_before_a_code_is_asked(client, fake_pa, bad):
    h = _admin(client)
    r = client.put(SETTINGS, headers=h, json={"pa_service_token": f"{SECRET}{bad}x", "code": "123456"})
    assert r.status_code == 422 and SECRET not in r.text
    assert fake_pa.step_ups == []                                            # no code spent on it
    with dbm.SessionLocal() as db:
        assert db.query(m.Setting).one().pa_service_token is None


# --- where it is used (saved before the check, or from the environment) ----------------------
@pytest.fixture
def server(monkeypatch):
    """A webhook - or a PhishAwareness - of the test's own on this machine."""
    monkeypatch.setattr(settings, "TICKET_HOST_ALLOWLIST", "127.0.0.1")
    with Drip(head(2) + b"ok") as drip:
        yield drip


def _said(caplog) -> str:
    return " | ".join(r.getMessage() + str(r.exc_info or "") for r in caplog.records)


@pytest.mark.parametrize("bad", [LF, VT, chr(0xe9)])
def test_a_ticket_never_names_the_header_value(client, fake_pa, server, monkeypatch, caplog, bad):
    monkeypatch.setattr(logging.getLogger("app"), "propagate", True)
    make_employee(fake_pa, "ann@acme.test")
    with dbm.SessionLocal() as db:
        db.merge(m.TicketConfig(id="singleton", enabled=True, webhook_url=server.url,
                                auth_header_name="X-Key", auth_header_value=f"{SECRET}{bad}x"))
        db.commit()
    with dbm.SessionLocal() as db:
        user = db.query(m.PortalUser).one()
        assert rem._escalate_inperson(db, user, 40, pa_flagged=True) is False
    shown = client.get("/api/portal/admin/tickets", headers=_admin(client))
    [row] = shown.json()
    assert row["ok"] is False and row["response_snippet"].startswith("error: ")
    assert "header" in row["response_snippet"]                               # what to put right
    assert SECRET not in shown.text and SECRET not in _said(caplog)


@pytest.mark.parametrize("bad", [LF, VT])
def test_a_call_to_phishawareness_never_names_the_token(client, fake_pa, server, monkeypatch, caplog, bad):
    monkeypatch.setattr(logging.getLogger("app"), "propagate", True)
    monkeypatch.setattr(pa, "get_by_email", _REAL_GET)
    make_employee(fake_pa, "ann@acme.test")
    set_setting(pa_base_url=server.url.rstrip("/"), pa_tenant_id="T1", pa_service_token=f"{SECRET}{bad}x")
    with dbm.SessionLocal() as db:
        with pytest.raises(pa.PAError) as caught:
            pa.get_by_email(db, "ann@acme.test")
        out = rem.sync_all(db)
    exc = caught.value
    for text in (str(exc), str(exc.detail), pa.describe(exc), str(out), _said(caplog)):
        assert SECRET not in text, text
    assert "LocalProtocolError" in pa.describe(exc) and exc.sent is False


def test_an_administrators_sign_in_never_names_the_token(server, monkeypatch, caplog):
    monkeypatch.setattr(logging.getLogger("app"), "propagate", True)
    service = pa.PAConn(server.url, "T1", f"{SECRET}{VT}x")
    with pytest.raises(pa.PAUnavailable) as caught:
        pa.login_verify(server.url, "a@acme.test", "pw", client_ip="198.51.100.7", service=service, code="1")
    assert SECRET not in _said(caplog) and "LocalProtocolError" in _said(caplog)
    assert caught.value.__cause__ is None and caught.value.__suppress_context__     # nor a chained traceback


def test_a_failure_of_the_network_keeps_its_words(monkeypatch):
    """What an administrator needs to put a connection right stays: only a request that could not be built is
    named by its kind alone."""
    import httpx
    assert pa.failure_text(httpx.ConnectError("[Errno 111] Connection refused")) == (
        "ConnectError: [Errno 111] Connection refused")
    assert pa.failure_text(httpx.ReadTimeout("timed out")) == "ReadTimeout: timed out"
    assert pa.failure_text(httpx.InvalidURL("Invalid port: 's3cret'")) == "InvalidURL"
    assert "s3cret" not in pa.failure_text(httpx.LocalProtocolError("Illegal header value b's3cret'"))
    assert pa.failure_text(TypeError("s3cret is not JSON serializable")) == "TypeError"


# --- the rows from before ---------------------------------------------------------------------
def test_a_start_takes_the_secret_out_of_earlier_ticket_rows(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'old_portal.db'}"
    old = create_engine(url, future=True)
    monkeypatch.setattr(dbm, "engine", old)
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    dbm.init_db()
    kept = ["error: timed out", "created: Illegal header value is a phrase here", "ok"]
    with old.begin() as conn:
        for i, said in enumerate([f"error: Illegal header value b'Bearer {SECRET}" + chr(92) + "x0bx'",
                                  f"error: Illegal header name b'{SECRET} y'", *kept]):
            conn.exec_driver_sql("INSERT INTO ticket_log (id, event, ok, response_snippet, created_at) "
                                 "VALUES (?, 'test', 0, ?, '2026-12-01 00:00:00')", (f"t{i}", said))
    for _ in range(2):                                                       # a second start changes nothing
        dbm.init_db()
        with old.begin() as conn:
            rows = [r[0] for r in conn.exec_driver_sql("SELECT response_snippet FROM ticket_log ORDER BY id")]
        assert rows[2:] == kept
        assert all(SECRET not in r and r.startswith("error: ") for r in rows[:2])
    assert ticket.NOT_KEPT not in rows
    old.dispose()
