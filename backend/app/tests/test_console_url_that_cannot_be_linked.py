"""CONSOLE_URL is where the emailed account links lead. One that is not https outside development, or is
no full address at all, is refused by the mail templates - and first-run set-up, an invitation, a new
organisation and a reset link answered that with a plain 500 (chat 75, H-3; design call N3842). Now: a 503
that names the setting, and nothing is saved. "This wasn't me" had committed the report by then: it stands,
and the answer, the log and the administrators' list say that the link was not sent, as for any other
failure of the mail."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

import app.db.base as base
from app.accounts import setup
from app.api.security import RESET_BY_OWNER
from app.config import settings
from app.db import models as m
from app.main import app
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import login, make_user, own_code
from app.tests.test_security_page import S, _post
from app.tests.test_sign_in_watch import _browser, _events, _sign_in

tid, clock = watch.tid, watch.clock      # their fixtures

SAYS = ("could not be sent: CONSOLE_URL in the server's settings must be the console's full address, "
        "https:// outside development.")
# (ENV, CONSOLE_URL): http outside development; an address without its http(s):// anywhere
WRONG = [("production", "http://console.example.test"), ("staging", "http://localhost:5173"),
         ("development", "console.example.test")]


def _rows():
    with base.SessionLocal() as s:
        return {t.name: s.execute(select(t).order_by(*t.primary_key)).all()
                for t in (row.__table__ for row in (m.Tenant, m.User, m.AccountLink, m.AuditLog,
                                                    m.SetupCode))}


@pytest.fixture(params=WRONG, ids=lambda pair: " ".join(pair))
def wrong_address(request, monkeypatch):
    def use():
        env, address = request.param
        monkeypatch.setattr(settings, "ENV", env)
        monkeypatch.setattr(settings, "CONSOLE_URL", address)
    return use


@pytest.mark.parametrize("what", ["invite", "resend", "reset", "organisation"])
def test_the_answer_names_the_setting_and_nothing_is_saved(fresh_db, dev_mail, wrong_address, what,
                                                           monkeypatch):
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Northwind Traders")
        s.add(tenant)
        s.commit()
        users = f"/api/v1/tenants/{tenant.id}/manage/users"
    root = make_user(None, "super_admin", email="root@pa.test")
    ann = make_user(tenant.id, "operator", email="ann@northwind.test")
    client = TestClient(app)
    h = {"Authorization": f"Bearer {login(client, root)}"}
    bob = client.post(users, headers=h, json={"email": "bob@northwind.test", "role": "operator",
                                              "code": own_code(h)}).json()["id"]
    mails = len(list(dev_mail.glob("*.eml")))
    wrong_address()
    if not settings.is_development():       # with a mail server: the 503 names a missing one first (N3908)
        monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.test")
        monkeypatch.setattr(settings, "SMTP_FROM", "pa@example.test")
    before = _rows()
    url, body, said, undone = {
        "invite": (users, {"email": "eve@northwind.test", "role": "operator", "code": own_code(h)},
                   "The invitation", "Nothing was created."),
        "resend": (f"{users}/{bob}/resend-invite", None, "The invitation",
                   "The earlier invitation still works."),
        "reset": (f"{users}/{ann['id']}/reset-password", None, "The reset email",
                  "Any earlier reset link still works."),
        "organisation": ("/api/v1/organisations",
                         {"name": "Fabrikam", "admin_email": "boss@fabrikam.test", "code": own_code(h)},
                         "The administrator's invitation", "Nothing was created."),
    }[what]
    r = client.post(url, headers=h, json=body)
    assert (r.status_code, r.json()) == (503, {"detail": f"{said} {SAYS} {undone}"})
    assert _rows() == before
    assert len(list(dev_mail.glob("*.eml"))) == mails


def test_a_first_start_says_it_too_and_the_earlier_link_still_works(fresh_db, dev_mail, wrong_address,
                                                                    monkeypatch):
    said = []
    monkeypatch.setattr(setup, "announce", lambda code, purpose: said.append(code))
    setup.on_startup()
    client = TestClient(app)
    first = {"code": said[0], "email": "owner@acme.test"}
    assert client.post("/api/v1/setup", json=first).status_code == 202
    before = _rows()
    wrong_address()
    r = client.post("/api/v1/setup", json={**first, "email": "other@acme.test"})
    assert (r.status_code, r.json()) == (503, {
        "detail": f"The confirmation email {SAYS} Nothing was created."})
    assert _rows() == before                       # the first address and its link too


@pytest.mark.parametrize("wrong_address", WRONG[1:], indirect=True)     # production: other cookie names
def test_this_wasnt_me_stands_and_says_that_the_link_was_not_sent(tid, clock, wrong_address, caplog):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    wrong_address()
    r = _post(browser, f"{S}/wasnt-me")
    assert (r.status_code, r.json()) == (200, {"status": "reported", "link": "not_sent"})
    with base.SessionLocal() as s:
        assert all(row.revoked_at is not None
                   for row in s.query(m.AuthSession).filter_by(user_id=user["id"]))
        assert s.get(m.User, user["id"]).password_hash == RESET_BY_OWNER
    assert ("wasnt_me_mail_failed", "console", False, True) in _events(user)     # on the administrators' list
    assert any("reset link was not sent" in rec.getMessage() and "CONSOLE_URL" in rec.getMessage()
               for rec in caplog.records)
