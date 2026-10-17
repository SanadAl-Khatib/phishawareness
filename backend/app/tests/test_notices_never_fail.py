"""A security notice never fails the request it reports (Phase 6b review FX23
/ P4). The notice goes out AFTER the commit: when queuing it failed with
anything but a MailError, the request answered 500 although everything had
happened - the session was live but its cookies never reached the browser,
a recovery code was spent, ten new recovery codes were made and never shown.
Whatever goes wrong with the mail is logged; the answer is the one the
change earned.
"""
import logging
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.accounts import mfa, sessions, totp
from app.api import two_step
from app.db import models as m
from app.mail import mailer, templates
from app.main import app
from app.tests.accounts import make_user, password_step, recovery_codes_for, sign_in, step_headers

A = "/api/v1/auth"


@pytest.fixture
def world(fresh_db, dev_mail, monkeypatch):
    """An organisation, its administrator and an operator - and a clock."""
    now = [datetime(2026, 10, 10, 9, 0, 15, tzinfo=timezone.utc)]
    monkeypatch.setattr(sessions, "_now", lambda: now[0])
    monkeypatch.setattr(mfa, "_now", lambda: now[0])
    monkeypatch.setattr(totp, "_time", lambda: now[0].timestamp())
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Northwind")
        s.add(tenant)
        s.commit()
        tid = tenant.id
    return {"tid": tid, "now": now, "boss": make_user(tid, "org_admin"), "op": make_user(tid, "operator")}


def _browser():
    return TestClient(app, raise_server_exceptions=False)


def _signed_in(world, who):
    world["now"][0] += timedelta(seconds=30)
    browser = _browser()
    sign_in(browser, world[who]["email"], world[who]["password"])
    return browser


def _code(world, secret):
    world["now"][0] += timedelta(seconds=30)
    return totp.code_at(secret, totp.step_at())


def _post(browser, url, code):
    return browser.post(url, json={"code": code}, headers={"X-CSRF-Token": browser.cookies["pa_csrf"]})


@pytest.fixture
def broken_mail(monkeypatch, caplog):
    """From now on nothing can be queued - and not with a MailError."""
    def enqueue(mail):
        raise RuntimeError("the mail thread is gone")
    monkeypatch.setattr(mailer, "enqueue", enqueue)
    caplog.set_level(logging.WARNING)
    return caplog


def _logged(caplog):
    return [r.getMessage() for r in caplog.records if "not queued" in r.getMessage()]


def test_a_notice_that_fails_for_another_reason_keeps_no_other_back_and_leaves_its_traceback(
        monkeypatch, caplog):
    def notice(what):
        return templates.security_notice("op@acme.test", headline=what, facts=[("Where", "here")])
    queued = []

    def enqueue(mail):
        if mail.subject.endswith("first"):
            raise RuntimeError("the mail thread is gone")
        queued.append(mail.subject.rsplit(" ", 1)[-1])
    monkeypatch.setattr(mailer, "enqueue", enqueue)
    caplog.set_level(logging.WARNING)
    two_step.notify(notice("the first"), notice("the second"))
    assert queued == ["second"]
    [record] = [r for r in caplog.records if "not queued" in r.getMessage()]
    assert record.exc_info and record.levelno == logging.ERROR     # a fault, not a mail server away


def test_a_sign_in_with_a_recovery_code_still_signs_in(world, broken_mail):
    op, browser = world["op"], _browser()
    code = recovery_codes_for(op)[0]
    step = step_headers(password_step(browser, op["email"], op["password"]))
    r = browser.post(f"{A}/login/code", headers=step, json={"code": code})
    assert r.status_code == 200 and "pa_session" in r.cookies
    assert browser.get(f"{A}/session").json()["email"] == op["email"]
    assert len(_logged(broken_mail)) == 1 and "the mail thread is gone" in _logged(broken_mail)[0]


def test_the_portals_sign_in_with_a_recovery_code_still_answers(world, broken_mail):
    boss = world["boss"]
    r = _browser().post(f"{A}/verify", data={"username": boss["email"], "password": boss["password"],
                                             "code": recovery_codes_for(boss)[0]})
    assert r.status_code == 200 and r.json()["session_token"]
    assert len(_logged(broken_mail)) == 1


def test_new_recovery_codes_are_still_shown(world, request):
    browser = _signed_in(world, "op")
    caplog = request.getfixturevalue("broken_mail")
    r = _post(browser, f"{A}/two-step/recovery-codes", _code(world, world["op"]["totp_secret"]))
    assert r.status_code == 200 and len(r.json()["recovery_codes"]) == 10
    assert len(_logged(caplog)) == 1


def test_a_new_authenticator_is_still_set_up_and_its_codes_shown(world, request):
    op = world["op"]
    spare = recovery_codes_for(op)[0]
    browser = _signed_in(world, "op")
    caplog = request.getfixturevalue("broken_mail")
    begun = _post(browser, f"{A}/two-step/replace/start", spare)     # a recovery code: a notice of its own
    assert begun.status_code == 200
    new = begun.json()["secret"].replace(" ", "")
    r = _post(browser, f"{A}/two-step/replace/confirm", _code(world, new))
    assert r.status_code == 200 and len(r.json()["recovery_codes"]) == 10
    assert len(_logged(caplog)) == 2


def test_a_reset_still_answers(world, request):
    browser = _signed_in(world, "boss")
    caplog = request.getfixturevalue("broken_mail")
    url = f"/api/v1/tenants/{world['tid']}/manage/users/{world['op']['id']}/reset-two-step"
    r = _post(browser, url, _code(world, world["boss"]["totp_secret"]))
    assert (r.status_code, r.json()) == (200, {"reset": world["op"]["id"]})
    with base.SessionLocal() as s:
        assert not mfa.is_set_up(s, world["op"]["id"])
    assert len(_logged(caplog)) == 1
