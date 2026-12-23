""""This wasn't me" on an employee's Security page (Phase 7a; design calls N9, N11, N41 and
the user's Gate 1 answer Q3 - the backend's, for the portal).

POST /api/portal/security/wasnt-me takes every way in away, in one transaction under
the employee's lock: every sign-in and unfinished sign-in ends (`reported`), the
password stops working (security.RESET_BY_OWNER - it costs the one hash and opens
nothing), every device is forgotten, the unused recovery codes are cancelled (used ones
stay as records), earlier reset links stop working and a new one-hour reset link goes to
the account's address. The authenticator app stays (Q3: a reset of it too would let a
mailbox alone take the account). High risk: on the administrators' list and in the
outbox for PhishAwareness (N12); the employee is told; on the record. The answer clears
the session cookies. No code is asked (N11).
"""
from datetime import timedelta

import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

import app.db as dbm
from app import models as m
from app import security
from app.accounts import links, signup
from app.config import settings
from app.mail import mailer, outbox
from app.tests import test_employee_sign_in_watch as w
from app.tests.accounts import PASSWORD, password_step, recovery_codes_for

mail_env, clock, ann = w.mail_env, w.clock, w.ann
ANN, CHROME, CAFE, HOME_NET = w.ANN, w.CHROME, w.CAFE, w.HOME_NET
_browser, _sign_in, _events, _told = w._browser, w._sign_in, w._events, w._told

WASNT_ME = "/api/portal/security/wasnt-me"
CODE = "/api/portal/auth/login/code"
COMPLETE = "/api/portal/account/link/complete"
PORTAL = "https://portal.example.test"
NEW = "Lantern-Orchid-Quarry-58"
HEADLINE = "You said a sign-in to your account wasn't you - it waits for a new password"
SET_ASIDE = "The link works once. Your old password no longer works. Use the link above to choose a new one."


@pytest.fixture(autouse=True)
def portal_url(monkeypatch):
    monkeypatch.setattr(settings, "PORTAL_URL", PORTAL)
    monkeypatch.setattr(signup, "_noticed", {})


def _press(browser):
    csrf = browser.cookies.get(security.EMPLOYEE_CSRF_COOKIE)
    return browser.post(WASNT_ME, headers={security.CSRF_HEADER: csrf})


def _mails(to=ANN) -> list[dict]:
    assert mailer.wait_until_sent(10)
    return [x for x in (outbox.read(y["id"]) for y in outbox.list_messages()) if x["to"] == to]


def _resets(to=ANN) -> list[dict]:
    return [x for x in _mails(to) if "Reset" in x["subject"]]


def _reset_token(mail) -> str:
    return mail["body"].split(f"{PORTAL}/#link=")[1].split()[0]


def _sessions(user_id) -> list[m.PortalSession]:
    with dbm.SessionLocal() as db:
        return db.query(m.PortalSession).filter_by(subject=user_id).all()


def _user(user_id) -> m.PortalUser:
    with dbm.SessionLocal() as db:
        return db.get(m.PortalUser, user_id)


def test_it_takes_every_way_in_away(ann, clock):
    _sign_in(_browser())                                         # her first device
    codes = recovery_codes_for(ann, 3)
    clock.advance(minutes=1)
    browser = _browser(ua=CHROME)                                # her second - by a recovery code
    step = password_step(browser, ANN)
    assert browser.post(CODE, headers=w.step_headers(step), json={"code": codes[0]}).status_code == 200
    password_step(_browser(ip=CAFE), ANN)                        # someone's half sign-in, live
    r = _press(browser)
    assert (r.status_code, r.json()) == (200, {"status": "reported", "link": "sent"})
    assert f"{security.EMPLOYEE_SESSION_COOKIE}=" in r.headers.get("set-cookie", "")     # cleared
    assert [s for s in _sessions(ann) if s.revoked_at is None] == []
    assert sum(s.revoked_reason == "reported" for s in _sessions(ann)) == 2     # this one + the half one
    assert _user(ann).password_hash == security.RESET_BY_OWNER
    with dbm.SessionLocal() as db:
        assert db.query(m.PortalDevice).filter_by(user_id=ann).count() == 0
        left = db.query(m.PortalRecoveryCode).filter_by(user_id=ann).all()
        assert [code.used_at is not None for code in left] == [True]          # the used one stays
        assert db.query(m.PortalUserTotp).filter_by(user_id=ann).one().confirmed_at is not None   # Q3
        [record] = db.query(m.PortalAuditLog).filter_by(subject_id=ann, action="wasnt_me").all()
        assert record.detail == {"sessions_ended": 2, "devices_forgotten": 2, "recovery_codes_cancelled": 2}
    [event] = _events(ann, "wasnt_me")
    assert (event.ua_family, event.ip_prefix) == ("Chrome on Windows", HOME_NET)
    assert event.notified_at is not None and event.listed_at is not None
    assert event.admins_after == event.created_at and event.admins_told_at is None   # the outbox (N12)


def test_the_employee_is_told_and_gets_a_one_hour_reset_link(ann):
    browser = _browser()
    _sign_in(browser)
    _press(browser)
    [reset] = _resets()
    assert f"{PORTAL}/#link=" in reset["body"]
    with dbm.SessionLocal() as db:
        [link] = db.query(m.AccountLink).filter_by(user_id=ann, purpose=m.LINK_RESET).all()
        assert link.expires_at - link.created_at == timedelta(hours=links.TTL_HOURS[m.LINK_RESET]) \
            == timedelta(hours=1)
    assert HEADLINE in _told()
    [notice] = [x["body"] for x in _mails() if x["subject"].endswith(HEADLINE)]
    assert "administrators are told\n" in notice and "authenticator app" in notice and "http" not in notice
    # Gate 2 J2 (N178): the closing names the portal's Security page
    assert ("If it was not, open the Awareness Portal yourself - type its address or use your own bookmark, "
            "not a link in an email - go to its Security page, and tell your administrator.\n\n") in notice


def test_the_reset_email_says_the_old_password_no_longer_works(ann):
    """The 7a browser check's D1: the password is already set aside - the email must not say
    "ignore this email: your password stays as it is" (ignored, the account stays locked out)."""
    browser = _browser()
    _sign_in(browser)
    _press(browser)
    [reset] = _resets()
    assert SET_ASIDE in reset["body"]
    # G2-F 4: it opens with why it came - nobody "asked to reset" anything
    assert reset["body"].startswith("Hello,\n\nYou said a sign-in to your Awareness Portal account wasn't "
                                    "you.\n\n")
    assert "asked to reset" not in reset["body"]
    assert "ignore this email" not in reset["body"] and "stays as it is" not in reset["body"]


def test_the_password_no_longer_signs_in_and_the_session_says_why(ann):
    browser = _browser()
    _sign_in(browser)
    token = browser.cookies.get(security.EMPLOYEE_SESSION_COOKIE)
    _press(browser)
    r = password_step(_browser(), ANN, PASSWORD)
    assert (r.status_code, r.json()) == (401, {"detail": "incorrect email or password"})
    again = _browser()
    again.cookies.set(security.EMPLOYEE_SESSION_COOKIE, token)
    r = again.get("/api/portal/auth/session")
    assert (r.status_code, r.json()["code"]) == (401, "reported")
    assert r.json()["detail"] == security.ENDED_SENTENCES["reported"] and r.json()["detail"].endswith(".")


def test_the_reset_link_sets_a_new_password_and_the_next_sign_in_is_a_new_device(client, ann, clock):
    browser = _browser()
    _sign_in(browser)
    _press(browser)
    [reset] = _resets()
    done = client.post(COMPLETE, json={"token": _reset_token(reset), "password": NEW})
    assert done.status_code == 200, done.text
    clock.advance(minutes=1)
    step = password_step(browser, ANN, NEW)                      # the same browser: its device is forgotten
    assert step.status_code == 200
    r = browser.post(CODE, headers=w.step_headers(step), json={"code": w.code_for(w.secret_of(ANN))})
    assert r.status_code == 200
    assert w.NEW_DEVICE in _told()                                # no quiet first sign-in (N40)


def test_earlier_reset_links_stop_working(client, ann):
    client.post("/api/portal/auth/forgot", json={"email": ANN})
    assert signup.wait_until_done(10)
    [earlier] = _resets()
    browser = _browser()
    _sign_in(browser)
    _press(browser)
    r = client.post(COMPLETE, json={"token": _reset_token(earlier), "password": NEW})
    assert r.status_code >= 400
    assert _user(ann).password_hash == security.RESET_BY_OWNER


def test_nothing_changes_and_nothing_is_mailed_when_it_is_not_committed(ann, monkeypatch):
    browser = _browser()
    _sign_in(browser)
    commit = Session.commit

    def full_disk(self):
        if any(isinstance(row, m.PortalSignInEvent) and row.kind == "wasnt_me" for row in self.new):
            raise OperationalError("COMMIT", {}, Exception("database or disk is full"))
        return commit(self)
    monkeypatch.setattr(Session, "commit", full_disk)
    with pytest.raises(OperationalError):
        _press(browser)
    assert _user(ann).password_hash != security.RESET_BY_OWNER
    assert all(s.revoked_reason != "reported" for s in _sessions(ann))
    assert _mails() == []


def test_it_needs_the_csrf_value(ann):
    browser = _browser()
    _sign_in(browser)
    assert browser.post(WASNT_ME).status_code == 403
    assert _user(ann).password_hash != security.RESET_BY_OWNER


def test_every_notice_fact_fits_the_template():
    """The template cuts a fact's value at 200 characters: the watch's fixed
    sentences must fit whole (the tail of a cut one was lost - found here)."""
    from app.accounts import sign_in_watch as watch
    facts = [value for name, value in vars(watch).items()
             if name.startswith("_") and isinstance(value, tuple) and len(value) == 2
             and all(isinstance(part, str) for part in value)]
    assert len(facts) >= 8
    assert [label for label, text in facts if len(text) > 200 or len(label) > 40] == []


def test_another_employee_is_not_touched(fake_pa, ann):
    bob = w.make_employee(fake_pa, "bob@acme.test")
    bobs = _browser(ua=CHROME)
    _sign_in(bobs, "bob@acme.test")
    browser = _browser()
    _sign_in(browser)
    _press(browser)
    assert bobs.get("/api/portal/auth/session").status_code == 200
    assert _user(bob).password_hash != security.RESET_BY_OWNER
    assert _resets("bob@acme.test") == []
    with dbm.SessionLocal() as db:
        assert db.query(m.PortalDevice).filter_by(user_id=bob).count() == 1          # his device stays


# --- the reset link cannot be sent (review SF2, FX27; N128) -----------------------------------
def test_a_sent_link_says_so(ann):
    browser = _browser()
    _sign_in(browser)
    r = _press(browser)
    assert (r.status_code, r.json()) == (200, {"status": "reported", "link": "sent"})
    assert len(_resets()) == 1
    assert _events(ann, "wasnt_me_mail_failed") == []


def test_a_link_that_cannot_be_sent_leaves_the_report_standing(ann, monkeypatch, caplog):
    browser = _browser(ua=CHROME)
    _sign_in(browser)

    def save(msg):                                               # the mail transport fails: a full disk
        raise OSError("No space left on device")
    monkeypatch.setattr(outbox, "save", save)
    r = _press(browser)
    assert (r.status_code, r.json()) == (200, {"status": "reported", "link": "not_sent"})
    assert mailer.wait_until_sent(10)
    assert [s for s in _sessions(ann) if s.revoked_at is None] == []            # the report stands
    assert _user(ann).password_hash == security.RESET_BY_OWNER
    with dbm.SessionLocal() as db:
        assert db.query(m.PortalDevice).filter_by(user_id=ann).count() == 0
        assert db.query(m.PortalAuditLog).filter_by(subject_id=ann, action="wasnt_me").count() == 1
    [event] = _events(ann, "wasnt_me_mail_failed")                 # on the administrators' list
    assert event.listed_at is not None and event.notified_at is None and event.admins_after is None
    assert (event.ua_family, event.ip_prefix) == ("Chrome on Windows", HOME_NET)
    assert event.session_id == [s.id for s in _sessions(ann) if s.revoked_reason == "reported"][0]
    assert any("reset link" in rec.getMessage() and "not sent" in rec.getMessage() for rec in caplog.records)


@pytest.mark.parametrize("env,address", [("staging", "http://portal.example.test"),
                                         ("development", "portal.example.test")])
def test_a_portal_url_that_cannot_be_linked_is_a_link_not_sent(ann, monkeypatch, caplog, env, address):
    """Chat 75, H-3 (N3842): the templates refuse such a link, and the email was written after the commit
    but outside the try that sends it: a plain 500, and nothing told the administrators."""
    browser = _browser()
    _sign_in(browser)
    monkeypatch.setattr(settings, "ENV", env)
    monkeypatch.setattr(settings, "PORTAL_URL", address)
    r = _press(browser)
    assert (r.status_code, r.json()) == (200, {"status": "reported", "link": "not_sent"})
    assert _user(ann).password_hash == security.RESET_BY_OWNER                 # the report stands
    assert [s for s in _sessions(ann) if s.revoked_at is None] == []
    assert len(_events(ann, "wasnt_me_mail_failed")) == 1
    assert any("reset link was not sent" in rec.getMessage() and "PORTAL_URL" in rec.getMessage()
               for rec in caplog.records)


def test_the_answer_says_not_sent_even_when_its_entry_cannot_be_written(ann, monkeypatch, caplog):
    """The database refuses the entry too: the answer still says the link was not
    sent (never a 500 after the report was committed), the log says both."""
    browser = _browser()
    _sign_in(browser)
    monkeypatch.setattr(outbox, "save", lambda msg: (_ for _ in ()).throw(OSError("No space left on device")))
    commit = Session.commit

    def full_disk(self):
        if any(isinstance(row, m.PortalSignInEvent) and row.kind == "wasnt_me_mail_failed"
               for row in self.new):
            raise OperationalError("COMMIT", {}, Exception("database or disk is full"))
        return commit(self)
    monkeypatch.setattr(Session, "commit", full_disk)
    r = _press(browser)
    assert (r.status_code, r.json()) == (200, {"status": "reported", "link": "not_sent"})
    assert _events(ann, "wasnt_me_mail_failed") == []
    assert _user(ann).password_hash == security.RESET_BY_OWNER                 # the report stands
    assert any("could not be written" in rec.getMessage() for rec in caplog.records)
