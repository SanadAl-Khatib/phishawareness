"""Every completed sign-in passes ONE place (Phase 6b review FX19 / C2):
routes_auth._signed_in - the console's code step and its set-up, and the
portal admin's /auth/verify - with the session it made, whose address and
browser are the person's own (also when the portal forwards them). What that
place returns is mailed only once the sign-in is committed, and never for
one that was not. Phase 7's look at the device and the network goes there.

And sessions.completed_sign_ins never lists a sign-in that only got as far
as the password: its row records an address and a browser too, and whoever
only knew the password must not count as a device the account signed in from.
"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

import app.db.base as base
from app.accounts import mfa, sessions, totp
from app.api import routes_auth, two_step
from app.db import models as m
from app.mail import mailer, templates
from app.main import app
from app.tests.accounts import make_user, password_step, recovery_codes_for, sent_mail, step_headers

A = "/api/v1/auth"
FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:131.0) Gecko/20100101 Firefox/131.0"
HOME, ADMINS = "203.0.113.9", "198.51.100.23"
PORTAL_TOKEN = "portal-service-token-0123456789abcdef"


@pytest.fixture
def tid(fresh_db, dev_mail):
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Northwind", portal_service_token=PORTAL_TOKEN)
        s.add(tenant)
        s.commit()
        return tenant.id


@pytest.fixture
def clock(monkeypatch):
    now = [datetime(2026, 10, 10, 9, 0, 15, tzinfo=timezone.utc)]
    monkeypatch.setattr(sessions, "_now", lambda: now[0])
    monkeypatch.setattr(mfa, "_now", lambda: now[0])
    monkeypatch.setattr(totp, "_time", lambda: now[0].timestamp())
    return now


def _browser(**kw):
    return TestClient(app, client=(HOME, 4567), headers={"User-Agent": FIREFOX}, **kw)


def _code(secret, clock):
    clock[0] += timedelta(seconds=30)
    return totp.code_at(secret, totp.step_at())


def _by_code(user, clock, browser=None, code=None):
    """The console's sign-in: the password, then the code."""
    browser = browser or _browser()
    step = step_headers(password_step(browser, user["email"], user["password"]))
    return browser.post(f"{A}/login/code", headers=step,
                        json={"code": code or _code(user["totp_secret"], clock)})


def _by_set_up(user, clock, browser=None):
    """The console's first sign-in of an account without an authenticator."""
    browser = browser or _browser()
    step = step_headers(password_step(browser, user["email"], user["password"]))
    secret = browser.post(f"{A}/totp/start", headers=step).json()["secret"].replace(" ", "")
    return browser.post(f"{A}/totp/confirm", headers=step, json={"code": _code(secret, clock)})


def _by_portal(user, clock, tid, portal=None, code=None):
    """The portal SERVER signs its admin in, forwarding the admin's own address."""
    portal = portal or TestClient(app)
    return portal.post(f"{A}/verify", headers={
        "X-Portal-Token": PORTAL_TOKEN, "X-Portal-Tenant": tid, "X-Portal-Client-IP": ADMINS,
        "X-Portal-Client-UA": FIREFOX}, data={
        "username": user["email"], "password": user["password"],
        "code": code or _code(user["totp_secret"], clock)})


def _session(user):
    """`user`'s one running session: (id, app, address)."""
    with base.SessionLocal() as s:
        row = s.query(m.AuthSession).filter_by(user_id=user["id"], stage=m.SessionStage.active,
                                               revoked_at=None).one()
        return row.id, row.app.value, row.ip


WAYS = {"the code step": ("console", HOME, mfa.BY_APP),
        "the set-up": ("console", HOME, None),
        "the portal's admin sign-in": ("portal_admin", ADMINS, mfa.BY_APP)}


def _sign_in(way, tid, clock, **kw):
    if way == "the code step":
        user = make_user(tid, "org_admin")
        return user, _by_code(user, clock, **kw)
    if way == "the set-up":
        user = make_user(tid, "org_admin", two_step=False)
        return user, _by_set_up(user, clock, **kw)
    user = make_user(tid, "org_admin")
    return user, _by_portal(user, clock, tid, **kw)


@pytest.fixture
def passed(monkeypatch):
    """What passed the one place: (email, session id, its stage, app, the session's address, how)."""
    seen = []
    real = getattr(routes_auth, "_signed_in", None)

    def spy(db, user, session, app, how=None, device=None, tracked=True, **more):
        seen.append((user.email, session.id, session.stage, app, session.ip, how))
        return real(db, user, session, app, how, device, tracked, **more) if real else ([], None)
    monkeypatch.setattr(routes_auth, "_signed_in", spy, raising=False)
    return seen


@pytest.mark.parametrize("way", WAYS)
def test_every_completed_sign_in_passes_the_one_place(tid, clock, passed, way):
    app_name, address, how = WAYS[way]
    user, r = _sign_in(way, tid, clock)
    assert r.status_code == 200, r.text
    session_id, session_app, session_ip = _session(user)
    assert (session_app, session_ip) == (app_name, address)
    assert passed == [(user["email"], session_id, m.SessionStage.active, app_name, address, how)]
    # ... and only a recovery code is told as one: nothing on the record, nothing mailed
    with base.SessionLocal() as s:
        assert s.query(m.AuditLog).filter_by(action="recovery_code_used").count() == 0
    assert mailer.wait_until_sent() and sent_mail(user["email"]) == []


def test_it_is_told_how_when_a_recovery_code_signed_in(tid, clock, passed):
    for sign_in in (_by_code, lambda user, clock, code: _by_portal(user, clock, tid, code=code)):
        user = make_user(tid, "org_admin")
        assert sign_in(user, clock, code=recovery_codes_for(user)[0]).status_code == 200
    assert [seen[3:] for seen in passed] == [("console", HOME, mfa.BY_RECOVERY_CODE),
                                             ("portal_admin", ADMINS, mfa.BY_RECOVERY_CODE)]


def test_a_sign_in_that_was_refused_does_not_pass_it(tid, clock, passed):
    user = make_user(tid, "org_admin")
    assert _by_code(user, clock, code="000000").status_code == 401
    assert _by_portal(user, clock, tid, code="000000").status_code == 401
    step = step_headers(password_step(_browser(), user["email"], user["password"]))      # the password alone
    assert step and passed == []


def _notice(user):
    return templates.security_notice(user.email, headline="Someone signed in", facts=[("Where", "here")])


def _returns_a_notice(db, user, session, app, how=None, device=None, tracked=True, **more):
    """A stand-in for the one place: one notice, no device cookie."""
    return [_notice(user)], None


@pytest.mark.parametrize("way", WAYS)
def test_what_it_returns_is_mailed_once_the_sign_in_is_committed(tid, clock, monkeypatch, way):
    sent = []

    def notify(*mails):
        """Another connection, at the moment of mailing: is the session there?"""
        with base.SessionLocal() as other:
            running = other.query(m.AuthSession).filter_by(stage=m.SessionStage.active,
                                                           revoked_at=None).count()
        sent.extend((mail.to, mail.subject, running) for mail in mails)
    monkeypatch.setattr(two_step, "notify", notify)
    monkeypatch.setattr(routes_auth, "_signed_in",
                        _returns_a_notice, raising=False)
    user, r = _sign_in(way, tid, clock)
    assert r.status_code == 200, r.text
    assert sent == [(user["email"], "PhishAwareness security notice: Someone signed in", 1)]


@pytest.mark.parametrize("way", WAYS)
def test_nothing_is_mailed_for_a_sign_in_that_was_not_committed(tid, clock, monkeypatch, way):
    sent = []
    monkeypatch.setattr(two_step, "notify", lambda *mails: sent.extend(mails))
    monkeypatch.setattr(routes_auth, "_signed_in",
                        _returns_a_notice, raising=False)
    commit = Session.commit

    def full_disk(self):
        """The commit that would make a session fails (the first session of this database)."""
        if self.query(m.AuthSession).filter_by(stage=m.SessionStage.active).count():
            raise OperationalError("COMMIT", {}, Exception("database or disk is full"))
        return commit(self)
    monkeypatch.setattr(Session, "commit", full_disk)
    quiet = {"browser": _browser(raise_server_exceptions=False)} if way != "the portal's admin sign-in" else {
        "portal": TestClient(app, raise_server_exceptions=False)}
    user, r = _sign_in(way, tid, clock, **quiet)
    assert r.status_code == 500
    assert sent == []
    with base.SessionLocal() as s:
        assert s.query(m.AuthSession).filter_by(user_id=user["id"], stage=m.SessionStage.active).count() == 0


def test_every_notice_is_queued_and_one_that_cannot_be_stops_neither_the_rest_nor_the_request(
        tid, monkeypatch):
    def notice(what):
        return templates.security_notice("op@acme.test", headline=what, facts=[("Where", "here")])
    queued = []

    def enqueue(mail):
        if mail.subject.endswith("first"):
            raise mailer.MailError("the outbox cannot be written")
        queued.append(mail.subject.rsplit(" ", 1)[-1])
    monkeypatch.setattr(mailer, "enqueue", enqueue)
    two_step.notify(None, notice("the first"), None, notice("the second"), notice("the third"))
    assert queued == ["second", "third"]
    two_step.notify()                                       # nothing to say: nothing happens
    assert queued == ["second", "third"]


# --- which sign-ins count as "signed in from here before" ----------------------------
def test_completed_sign_ins_never_list_a_password_alone(tid, clock):
    user = make_user(tid, "org_admin")
    newcomer = make_user(tid, "operator", two_step=False)
    password_step(_browser(), user["email"], user["password"])            # a pending sign-in, with an address
    password_step(_browser(), newcomer["email"], newcomer["password"])    # one at the set-up step
    with base.SessionLocal() as s:
        assert s.query(m.AuthSession).filter(m.AuthSession.ip == HOME).count() == 2
        assert sessions.completed_sign_ins(s, user["id"]) == []
        assert sessions.completed_sign_ins(s, newcomer["id"]) == []

    assert _by_code(user, clock).status_code == 200
    first = _session(user)[0]
    clock[0] += timedelta(minutes=1)
    assert _by_code(user, clock).status_code == 200            # the newest wins: the first has ended
    second = _session(user)[0]
    clock[0] += timedelta(minutes=1)
    assert _by_portal(user, clock, tid).status_code == 200
    with base.SessionLocal() as s:
        every = sessions.completed_sign_ins(s, user["id"])
        assert [(row.app.value, row.ip) for row in every] == [
            ("portal_admin", ADMINS), ("console", HOME), ("console", HOME)]       # newest first
        assert [row.id for row in every[1:]] == [second, first]
        assert every[2].revoked_reason == sessions.SIGNED_IN_ELSEWHERE            # ended ones count too
        console = sessions.completed_sign_ins(s, user["id"], app=m.SessionApp.console)
        assert [row.id for row in console] == [second, first]
        assert sessions.completed_sign_ins(s, newcomer["id"]) == []               # somebody else's never
