""""This wasn't me" when its reset link cannot be sent (Phase 7a review SF2, FX27;
design calls N41, N42, N128).

The report is committed first and stands whatever the mail does: every sign-in
ended, the password set aside, the devices forgotten. The link is then sent at
once, in the request (not queued), so the answer can say whether it went:
{"status": "reported", "link": "sent" | "not_sent"}. A link that was not sent
leaves a `wasnt_me_mail_failed` event on the administrators' "To review" list -
the account waits for a new password and its owner has no way to choose one
until an administrator sends a reset - and a line in the log.
"""
import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

import app.db.base as base
from app.api.security import RESET_BY_OWNER
from app.db import models as m
from app.mail import mailer, outbox
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import make_user
from app.tests.test_security_page import S, _post, _resets
from app.tests.test_sign_in_watch import _browser, _events, _sign_in

tid, clock = watch.tid, watch.clock      # their fixtures


@pytest.fixture
def broken_outbox(monkeypatch):
    """The mail transport fails (the dev outbox: a full disk)."""
    def save(msg):
        raise OSError("No space left on device")
    monkeypatch.setattr(outbox, "save", save)


def test_a_sent_link_says_so(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    r = _post(browser, f"{S}/wasnt-me")
    assert (r.status_code, r.json()) == (200, {"status": "reported", "link": "sent"})
    assert len(_resets(user["email"])) == 1
    assert "wasnt_me_mail_failed" not in [kind for kind, *_ in _events(user)]


def test_a_link_that_cannot_be_sent_leaves_the_report_standing(tid, clock, broken_outbox, caplog):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    r = _post(browser, f"{S}/wasnt-me")
    assert (r.status_code, r.json()) == (200, {"status": "reported", "link": "not_sent"})
    assert mailer.wait_until_sent()
    with base.SessionLocal() as s:                                  # the report stands
        assert all(row.revoked_at is not None for row in s.query(m.AuthSession).filter_by(user_id=user["id"]))
        assert s.get(m.User, user["id"]).password_hash == RESET_BY_OWNER
        assert s.query(m.Device).filter_by(user_id=user["id"]).count() == 0
        assert s.query(m.AuditLog).filter_by(actor=user["email"], action="wasnt_me").count() == 1
    assert ("wasnt_me_mail_failed", "console", False, True) in _events(user)       # on the list, not mailed
    with base.SessionLocal() as s:                                  # said from the sign-in the report names
        e = m.SignInEvent
        sign_ins = {kind: sid for kind, sid in s.query(e.kind, e.session_id).filter(e.user_id == user["id"])}
    K = m.SignInEventKind
    assert sign_ins[K.wasnt_me_mail_failed] == sign_ins[K.wasnt_me] is not None
    assert any("reset link" in rec.getMessage() and "not sent" in rec.getMessage() for rec in caplog.records)


def test_the_list_says_the_link_was_not_sent(tid, clock, broken_outbox):
    """The administrators' "To review" list carries it (their way to help)."""
    from app.tests.test_review_list import _admin_browser, _entries
    user = make_user(tid, "operator")
    admin = make_user(tid, "org_admin")
    browser = _browser()
    _sign_in(user, clock, browser)
    _post(browser, f"{S}/wasnt-me")
    entries = {e["kind"]: e for e in _entries(_admin_browser(admin, clock)) if e["account"] == user["email"]}
    failed, report = entries["wasnt_me_mail_failed"], entries["wasnt_me"]
    assert (failed["high"], report["high"]) == (False, True)
    assert (failed["app"], failed["browser"], failed["network"]) == (
        "console", report["browser"], report["network"])
    assert failed["browser"] and failed["network"]                   # the sign-in it was said from


def test_the_answer_says_not_sent_even_when_its_entry_cannot_be_written(tid, clock, broken_outbox, caplog,
                                                                        monkeypatch):
    """The database refuses the entry too: the answer still says the link was
    not sent (never a 500 after the report was committed), the log says both."""
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    commit = Session.commit

    def full_disk(self):
        if any(isinstance(row, m.SignInEvent) and row.kind == m.SignInEventKind.wasnt_me_mail_failed
               for row in self.new):
            raise OperationalError("COMMIT", {}, Exception("database or disk is full"))
        return commit(self)
    monkeypatch.setattr(Session, "commit", full_disk)
    r = _post(browser, f"{S}/wasnt-me")
    assert (r.status_code, r.json()) == (200, {"status": "reported", "link": "not_sent"})
    assert "wasnt_me_mail_failed" not in [kind for kind, *_ in _events(user)]
    with base.SessionLocal() as s:
        assert s.get(m.User, user["id"]).password_hash == RESET_BY_OWNER        # the report stands
    assert any("could not be written" in rec.getMessage() for rec in caplog.records)
