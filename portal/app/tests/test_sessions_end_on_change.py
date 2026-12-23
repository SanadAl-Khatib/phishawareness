"""An employee's sessions end when the account changes under them (audit
N9, the portal half of H1; Phase 6a-2): a completed reset or confirmation
link sets a new password - every browser signed in with the old one is
signed out at once (it stayed signed in for up to 12 hours before); and the
sync marking someone as having left the organisation ends their sessions.
A link merely ASKED for ends nothing - anyone may ask for one.
"""
import pytest
from fastapi.testclient import TestClient

import app.db as dbm
from app import models as m
from app import remediation as rem
from app.accounts import links, signup
from app.config import settings
from app.mail import mailer
from app.main import app
from app.tests.accounts import choose_password, make_employee, password_step, sign_in
from app.tests.conftest import auth

pytestmark = pytest.mark.usefixtures("file_db")
NEW = "Lantern-Orchid-Quarry-58"


@pytest.fixture(autouse=True)
def mail_env(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "ENV", "development")
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    monkeypatch.setattr(settings, "MAIL_OUTBOX_DIR", str(tmp_path / "outbox"))
    monkeypatch.setattr(signup, "_noticed", {})


def _link(uid, email, purpose):
    db = dbm.SessionLocal()
    try:
        token, _ = links.issue(db, email, purpose, user_id=uid)
        db.commit()
        return token
    finally:
        db.close()


def _code(token):
    r = TestClient(app).get("/api/portal/me", headers=auth(token))
    return r.status_code, (r.json().get("code") if r.status_code == 401 else None)


@pytest.mark.parametrize("purpose", [m.LINK_RESET, m.LINK_CONFIRM])
def test_a_new_password_from_a_link_signs_every_browser_out(client, fake_pa, purpose):
    uid = make_employee(fake_pa, "ann@acme.test")
    here = sign_in(client, "ann@acme.test")["session"]
    token = _link(uid, "ann@acme.test", purpose)
    make_employee(fake_pa, "bob@acme.test")
    bob = sign_in(TestClient(app), "bob@acme.test")["session"]
    done = TestClient(app).post("/api/portal/account/link/complete",
                                json={"token": token, "password": NEW})
    assert done.status_code == 200, done.text
    assert _code(here) == (401, "password_changed")
    assert _code(bob) == (200, None)                       # nobody else's
    fresh = sign_in(TestClient(app), "ann@acme.test", NEW)["session"]
    assert _code(fresh) == (200, None)


def test_a_link_that_is_only_asked_for_ends_nothing(client, fake_pa):
    """Anyone may type an address into "Forgot password?"."""
    make_employee(fake_pa, "ann@acme.test")
    here = sign_in(client, "ann@acme.test")["session"]
    assert TestClient(app).post("/api/portal/auth/forgot",
                                json={"email": "ann@acme.test"}).status_code == 202
    assert signup.wait_until_done(10) and mailer.wait_until_sent(10)
    assert _code(here) == (200, None)


def test_a_refused_new_password_ends_nothing(client, fake_pa):
    uid = make_employee(fake_pa, "ann@acme.test")
    here = sign_in(client, "ann@acme.test")["session"]
    token = _link(uid, "ann@acme.test", m.LINK_RESET)
    weak = TestClient(app).post("/api/portal/account/link/complete",
                                json={"token": token, "password": "short"})
    assert weak.status_code == 422
    assert _code(here) == (200, None)


def test_leaving_the_organisation_signs_the_employee_out(client, fake_pa):
    make_employee(fake_pa, "ann@acme.test")
    make_employee(fake_pa, "bob@acme.test")
    ann = sign_in(client, "ann@acme.test")["session"]
    bob = sign_in(TestClient(app), "bob@acme.test")["session"]
    fake_pa.emps["ann@acme.test"]["active"] = False
    db = dbm.SessionLocal()
    try:
        rem.sync_all(db)
    finally:
        db.close()
    assert _code(ann) == (401, "removed")
    assert _code(bob) == (200, None)
    # back on the roster: the account opens again - for whoever reads the mailbox now, not for the old
    # password: the staff record may have gone to somebody new (the final review's po-app-2)
    fake_pa.emps["ann@acme.test"]["active"] = True
    db = dbm.SessionLocal()
    try:
        rem.sync_all(db)
    finally:
        db.close()
    assert _code(ann) == (401, "removed")
    assert password_step(TestClient(app), "ann@acme.test").status_code == 401
    choose_password(TestClient(app), "ann@acme.test", NEW)
    assert _code(sign_in(TestClient(app), "ann@acme.test", NEW)["session"]) == (200, None)
