"""'Forgot password?' for employees (Phase 5c) - the backend's design: one
answer whatever the address, the work in the background, a 1 h reset link,
never ending a link already in someone's mailbox, a per-address limit."""
import threading

import pytest

import app.db as dbm
from app import models as m
from app import security
from app.accounts import links, signup
from app.config import settings
from app.mail import mailer, outbox
from app.tests.accounts import make_employee, sign_in

FORGOT = "/api/portal/auth/forgot"
PORTAL = "https://portal.example.test"
NEW = "Lantern-Orchid-Quarry-58"
# N120: how a reset email closes for an account whose password is set aside ("This wasn't me")
SET_ASIDE = "Your old password no longer works. Use the link above to choose a new one."
STAYS = "If you did not ask for this, ignore this email: your password stays as it is."


@pytest.fixture(autouse=True)
def mail_env(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "ENV", "development")
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    monkeypatch.setattr(settings, "MAIL_OUTBOX_DIR", str(tmp_path / "outbox"))
    monkeypatch.setattr(settings, "PORTAL_URL", PORTAL)
    monkeypatch.setattr(signup, "_noticed", {})


def _forgot(client, email):
    r = client.post(FORGOT, json={"email": email})
    assert signup.wait_until_done(10) and mailer.wait_until_sent(10)
    return r


def _mail():
    return [outbox.read(x["id"]) for x in outbox.list_messages()]


def _token(mail):
    return mail["body"].split(f"{PORTAL}/#link=")[1].split()[0]


def _links():
    db = dbm.SessionLocal()
    try:
        return db.query(m.AccountLink).all()
    finally:
        db.close()


def _set(uid, **values):
    db = dbm.SessionLocal()
    try:
        u = db.get(m.PortalUser, uid)
        for k, v in values.items():
            setattr(u, k, v)
        db.commit()
    finally:
        db.close()


def test_an_account_gets_a_reset_link_that_sets_a_new_password(client, fake_pa):
    uid = make_employee(fake_pa, "ann@acme.test")
    assert _forgot(client, "Ann@Acme.test ").status_code == 202
    [mail] = _mail()
    assert mail["to"] == "ann@acme.test" and "Reset" in mail["subject"]
    [link] = _links()
    assert link.purpose == m.LINK_RESET and link.user_id == uid
    r = client.post("/api/portal/account/link/complete",
                    json={"token": _token(mail), "password": NEW})
    assert r.status_code == 200 and sign_in(client, "ann@acme.test", NEW)


def test_an_account_set_aside_is_told_its_old_password_no_longer_works(client, fake_pa):
    """N120 (the 7a browser check's D1): after "This wasn't me" the password opens nothing
    (security.RESET_BY_OWNER) - its reset email must not say the password stays as it is;
    another account's email stays as it was."""
    ann = make_employee(fake_pa, "ann@acme.test")
    make_employee(fake_pa, "bob@acme.test")
    _set(ann, password_hash=security.RESET_BY_OWNER)
    assert _forgot(client, "ann@acme.test").status_code == 202
    assert _forgot(client, "bob@acme.test").status_code == 202
    bodies = {mail["to"]: mail["body"] for mail in _mail()}
    assert SET_ASIDE in bodies["ann@acme.test"] and "ignore this email" not in bodies["ann@acme.test"]
    assert STAYS in bodies["bob@acme.test"] and SET_ASIDE not in bodies["bob@acme.test"]
    asked = "Hello,\n\nSomeone asked to reset the password of your Awareness Portal account.\n\n"   # G2-F 4
    assert bodies["ann@acme.test"].startswith(asked) and bodies["bob@acme.test"].startswith(asked)


def test_every_address_gets_the_same_answer(client, fake_pa):
    make_employee(fake_pa, "ann@acme.test")
    closed = make_employee(fake_pa, "gone@acme.test")
    _set(closed, status=m.STATUS_DEPARTED)
    old = make_employee(fake_pa, "old@acme.test")
    _set(old, confirmed_at=None)
    answers = {(r.status_code, r.text) for r in (
        _forgot(client, "ann@acme.test"), _forgot(client, "nobody@acme.test"),
        _forgot(client, "gone@acme.test"), _forgot(client, "old@acme.test"),
        _forgot(client, "not an address"))}
    assert len(answers) == 1
    status, text = answers.pop()
    assert status == 202 and "1 hour" in text


@pytest.mark.parametrize("case", ["unknown", "closed", "malformed"])
def test_no_account_no_email(client, fake_pa, monkeypatch, case):
    if case == "closed":
        _set(make_employee(fake_pa, "ann@acme.test"), status=m.STATUS_DEPARTED)
    logged = []
    monkeypatch.setattr(signup.log, "info", lambda *a, **k: logged.append(a[0] % a[1:]))
    _forgot(client, "ann@acme" if case == "malformed" else "ann@acme.test")
    assert _mail() == [] and _links() == []
    assert logged and all("ann@" not in line for line in logged)          # masked
    assert all(line.startswith("forgot password: ") for line in logged)   # RF5


def test_an_old_account_is_sent_its_confirmation_instead(client, fake_pa, monkeypatch):
    """Gate 1 Q1: the confirmation link also sets a new password - a reset
    would confirm nothing about the address's owner being on the roster."""
    uid = make_employee(fake_pa, "old@acme.test")
    _set(uid, confirmed_at=None)
    _forgot(client, "old@acme.test")
    [link] = _links()
    assert link.purpose == m.LINK_CONFIRM and link.user_id == uid
    [mail] = _mail()
    assert "asked for" in mail["body"] and "signed in" not in mail["body"]   # RF5
    fake_pa.emps["old@acme.test"]["active"] = False
    logged = []
    monkeypatch.setattr(signup.log, "info", lambda *a, **k: logged.append(a[0] % a[1:]))
    _forgot(client, "old@acme.test")
    assert len(_links()) == 1                    # off the roster: nothing more
    assert logged and all(line.startswith("forgot password: ") for line in logged)


def test_asking_again_never_ends_the_link_already_sent(client, fake_pa):
    make_employee(fake_pa, "ann@acme.test")
    _forgot(client, "ann@acme.test")
    first = _token(_mail()[0])
    _forgot(client, "ann@acme.test")
    assert client.post("/api/portal/account/link/inspect",
                       json={"token": first}).status_code == 200


def test_three_links_an_hour_per_address(client, fake_pa):
    make_employee(fake_pa, "ann@acme.test")
    for _ in range(4):
        _forgot(client, "ann@acme.test")
    assert len(_links()) == 3 and len(_mail()) == 3


def test_the_work_runs_on_the_background_worker(client, fake_pa, monkeypatch):
    make_employee(fake_pa, "ann@acme.test")
    seen = []
    real = links.issue
    monkeypatch.setattr(links, "issue",
                        lambda *a, **k: seen.append(threading.current_thread().name)
                        or real(*a, **k))
    _forgot(client, "ann@acme.test")
    assert seen == ["signup-worker"]


def test_forgot_shares_the_sign_in_budget(client, monkeypatch):
    from app import middleware
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 1)
    middleware._reset()
    codes = [client.post(FORGOT, json={"email": "a@acme.test"}).status_code for _ in range(2)]
    middleware._reset()
    assert signup.wait_until_done(10)
    assert codes == [202, 429]


def test_a_refused_body_does_not_echo_it(client):
    r = client.post(FORGOT, json={"email": "e" * 400})
    assert r.status_code == 422 and "eeee" not in r.text
