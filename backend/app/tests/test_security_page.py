"""A person's own Security page (Phase 7a; design calls N9, N11, N17, N38-N42 and
the user's Gate 1 answers Q2, Q3).

* GET /api/v1/security: the person's running sign-ins in each app (this one
  marked), their unfinished sign-ins (the password typed, the code not yet),
  the devices of the last 90 days, the completed sign-ins of the last 90 days
  and what the sign-in watch noticed in that time (newest 100 each). Only their
  own - nothing of anyone else's.
* End a running sign-in of another app or an unfinished one (`ended_by_owner`),
  forget a device (its next sign-in is a new device again). This sign-in is
  ended by signing out. No code asked (N11): these only take access away.
* "This wasn't me" (N9 + Q3): every sign-in and unfinished sign-in ends
  (`reported`), the password stops working (the owner sets a new one with a
  1-hour link sent at once), every device is forgotten, the unused recovery
  codes are cancelled - the authenticator app stays. The person and their
  administrators are told (high risk - Q2); on the record and the "To review"
  list. The "forgot password" page works for such an account.
* By cookie, every change needs the session's CSRF value.
"""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.accounts import sign_in_watch
from app.db import models as m
from app.mail import mailer
from app.main import app
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import link_token, make_user, password_step, recovery_codes_for, sent_mail
from app.tests.test_sign_in_watch import (
    ALERT,
    AWAY,
    CHROME,
    NOTICE,
    _browser,
    _code,
    _events,
    _org,
    _portal,
    _second_step,
    _sign_in,
    _subjects,
)

tid, clock = watch.tid, watch.clock      # its fixtures: an organisation with a portal token, a set clock
A = "/api/v1/auth"
S = "/api/v1/security"
NEW_PASSWORD = "copper-lantern-meadow-58"
SET_ASIDE = "The link works once. Your old password no longer works. Use the link above to choose a new one."


def _post(browser, url, csrf=True, **kw):
    headers = {"X-CSRF-Token": browser.cookies.get("pa_csrf")} if csrf else {}
    return browser.post(url, headers=headers, **kw)


def _page(browser):
    r = browser.get(S)
    assert r.status_code == 200, r.text
    return r.json()


def _rows(model, user, **where):
    with base.SessionLocal() as s:
        return s.query(model).filter_by(user_id=user["id"], **where).all()


def _set_cookies(r) -> dict[str, str]:
    return {line.split("=", 1)[0]: line.lower() for line in r.headers.get_list("set-cookie")}


def _resets(email):
    assert mailer.wait_until_sent()
    return [mail for mail in sent_mail(email) if mail["subject"] == "Reset your PhishAwareness password"]


# --- what the page lists -----------------------------------------------------------------------
def test_the_page_lists_the_persons_sign_ins_devices_and_events(tid, clock):
    admin = make_user(tid, "org_admin")
    browser = _browser()
    _sign_in(admin, clock, browser)
    clock[0] += timedelta(minutes=1)
    _portal(admin, clock, tid=tid, device="")                        # the portal's admin pages, AWAY
    elsewhere = _browser(ua=CHROME, ip=AWAY)
    password_step(elsewhere, admin["email"], admin["password"])      # unfinished: no code yet
    page = _page(browser)
    assert sorted((s["app"], s["this_one"], s["browser"], s["network"]) for s in page["sessions"]) == [
        ("console", True, "Firefox on Windows", "203.0.113.0/24"),
        ("portal_admin", False, "Firefox on Windows", "198.51.100.0/24")]
    assert [(u["app"], u["browser"], u["network"]) for u in page["unfinished"]] == [
        ("console", "Chrome on Windows", "198.51.100.0/24")]
    assert sorted((d["app"], d["browser"], d["network"]) for d in page["devices"]) == [
        ("console", "Firefox on Windows", "203.0.113.0/24"),
        ("portal_admin", "Firefox on Windows", "198.51.100.0/24")]
    assert [(i["app"], i["network"], i["ended"]) for i in page["sign_ins"]] == [
        ("portal_admin", "198.51.100.0/24", None), ("console", "203.0.113.0/24", None)]  # newest first
    # the portal's; elsewhere's - written at the same moment (the test's clock): newest first
    # orders them by nothing (FX11's kind IN read them in another order)
    assert sorted(e["kind"] for e in page["events"]) == ["new_device", "unfinished"]
    for listed in (page["sessions"], page["unfinished"], page["devices"]):
        assert all(row["id"] for row in listed)
    assert "hash" not in str(page)


def test_the_page_shows_only_the_persons_own(tid, clock):
    me, other = make_user(tid, "operator"), make_user(tid, "operator")
    _sign_in(other, clock, _browser(ip=AWAY))
    mine = _browser()
    _sign_in(me, clock, mine)
    page = _page(mine)
    assert len(page["sessions"]) == 1 and page["sessions"][0]["this_one"]
    assert [d["network"] for d in page["devices"]] == ["203.0.113.0/24"]
    assert len(page["sign_ins"]) == 1 and page["events"] == []


def test_ended_sign_ins_say_why_and_only_90_days_are_listed(tid, clock):
    user = make_user(tid, "operator")
    _sign_in(user, clock, _browser(ip=AWAY))                         # 91 days before: not listed
    clock[0] += timedelta(days=91)
    _sign_in(user, clock, _browser())
    clock[0] += timedelta(minutes=1)
    browser = _browser()
    _sign_in(user, clock, browser)                                   # ends the one before: elsewhere
    assert [i["ended"] for i in _page(browser)["sign_ins"]] == [None, "signed_in_elsewhere"]


def test_a_sign_in_whose_time_ran_out_is_not_running(tid, clock):
    admin = make_user(tid, "org_admin")
    _portal(admin, clock, tid=tid)                                   # its last request: now
    clock[0] += timedelta(minutes=25)
    browser = _browser()
    _sign_in(admin, clock, browser)
    clock[0] += timedelta(minutes=10)                                # the portal's: 35 minutes idle
    page = _page(browser)
    assert [s["app"] for s in page["sessions"]] == ["console"]
    assert [(i["app"], i["ended"]) for i in page["sign_ins"]] == [("console", None), ("portal_admin", "idle")]


def test_devices_and_events_of_the_last_90_days_only(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    old = clock[0] - timedelta(days=91)
    with base.SessionLocal() as s:
        s.add(m.Device(user_id=user["id"], app=m.SessionApp.console, cookie_hash="0" * 64,
                       ua_family="Chrome on Windows", first_seen_at=old, last_seen_at=old))
        s.add(m.SignInEvent(user_id=user["id"], app=m.SessionApp.console, kind=m.SignInEventKind.new_device,
                            created_at=old))
        s.commit()
    page = _page(browser)
    assert [d["browser"] for d in page["devices"]] == ["Firefox on Windows"]
    assert page["events"] == []


def test_the_lists_hold_the_newest_100(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    with base.SessionLocal() as s:
        for i in range(105):
            s.add(m.SignInEvent(user_id=user["id"], app=m.SessionApp.console,
                                kind=m.SignInEventKind.new_network, ip_prefix=f"10.0.{i}.0/24",
                                created_at=clock[0] - timedelta(minutes=i)))
        s.add(m.SignInEvent(user_id=user["id"], app=m.SessionApp.console, kind=m.SignInEventKind.new_device,
                            created_at=clock[0] - timedelta(days=91)))
        s.commit()
    events = _page(browser)["events"]
    assert len(events) == 100
    assert events[0]["network"] == "10.0.0.0/24" and events[-1]["network"] == "10.0.99.0/24"


def test_the_page_needs_a_session(tid):
    r = TestClient(app).get(S)
    assert (r.status_code, r.json()["code"]) == (401, "signed_out")


# --- end a sign-in, forget a device ------------------------------------------------------------
def test_end_the_other_apps_sign_in(tid, clock):
    admin = make_user(tid, "org_admin")
    browser = _browser()
    _sign_in(admin, clock, browser)
    token = _portal(admin, clock, tid=tid).json()["session_token"]
    portal = next(s for s in _page(browser)["sessions"] if s["app"] == "portal_admin")
    r = _post(browser, f"{S}/sessions/{portal['id']}/end")
    assert (r.status_code, r.json()) == (200, {"status": "ended"})
    r = TestClient(app).get(f"{A}/portal-session", headers={"Authorization": f"Bearer {token}"})
    assert (r.status_code, r.json()["code"]) == (401, "ended_by_owner")
    assert [s["app"] for s in _page(browser)["sessions"]] == ["console"]
    with base.SessionLocal() as s:
        row = s.query(m.AuditLog).filter_by(actor=admin["email"], action="session_ended_by_owner").one()
        assert row.detail == {"app": "portal_admin", "stage": "active"}


def test_end_an_unfinished_sign_in(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    elsewhere = _browser(ua=CHROME, ip=AWAY)
    first = password_step(elsewhere, user["email"], user["password"])
    unfinished = _page(browser)["unfinished"][0]
    assert _post(browser, f"{S}/sessions/{unfinished['id']}/end").json() == {"status": "ended"}
    r = elsewhere.post(f"{A}/login/code", headers=_second_step(elsewhere, first),
                       json={"code": _code(user["totp_secret"], clock)})
    assert r.json()["code"] == "start_again"
    assert _page(browser)["unfinished"] == []


def test_this_sign_in_is_ended_by_signing_out(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    this_one = _page(browser)["sessions"][0]
    r = _post(browser, f"{S}/sessions/{this_one['id']}/end")
    assert (r.status_code, r.json()) == (409, {"detail": "That is this sign-in - sign out to end it."})
    assert browser.get(f"{A}/session").status_code == 200


def test_nobody_ends_or_forgets_what_is_not_theirs(tid, clock):
    me, other = make_user(tid, "org_admin"), make_user(tid, "org_admin")
    theirs = _browser(ip=AWAY)
    _sign_in(other, clock, theirs)
    their_session, their_device = _page(theirs)["sessions"][0], _page(theirs)["devices"][0]
    mine = _browser()
    _sign_in(me, clock, mine)
    for url in (f"{S}/sessions/{their_session['id']}/end", f"{S}/devices/{their_device['id']}/forget",
                f"{S}/sessions/not-a-session/end", f"{S}/devices/not-a-device/forget"):
        r = _post(mine, url)
        assert r.status_code == 404, (url, r.text)
    assert theirs.get(f"{A}/session").status_code == 200
    assert len(_rows(m.Device, other)) == 1


def test_an_ended_sign_in_cannot_be_ended_again(tid, clock):
    admin = make_user(tid, "org_admin")
    browser = _browser()
    _sign_in(admin, clock, browser)
    _portal(admin, clock, tid=tid)
    portal = next(s for s in _page(browser)["sessions"] if s["app"] == "portal_admin")
    _post(browser, f"{S}/sessions/{portal['id']}/end")
    assert _post(browser, f"{S}/sessions/{portal['id']}/end").status_code == 404


def test_forget_a_device(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    device = _page(browser)["devices"][0]
    r = _post(browser, f"{S}/devices/{device['id']}/forget")
    assert (r.status_code, r.json()) == (200, {"status": "forgotten"})
    assert _page(browser)["devices"] == [] and _rows(m.Device, user) == []
    with base.SessionLocal() as s:
        assert s.query(m.AuditLog).filter_by(actor=user["email"], action="device_forgotten").one().detail == {
            "app": "console", "browser": "Firefox on Windows"}
    clock[0] += timedelta(hours=1)
    _sign_in(user, clock, browser)                    # the same browser is a new device again
    assert _subjects(user["email"]) == [NOTICE + sign_in_watch.NEW_DEVICE]


@pytest.mark.parametrize("path", ["sessions/x/end", "devices/x/forget", "wasnt-me"])
def test_every_change_needs_the_csrf_value(tid, clock, path):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    r = _post(browser, f"{S}/{path}", csrf=False)
    assert r.status_code == 403 and "code" not in r.json()
    assert browser.get(f"{A}/session").status_code == 200


# --- "This wasn't me" ----------------------------------------------------------------------------
def test_this_wasnt_me_ends_everything_and_sends_a_reset_link(tid, clock):
    people = _org(tid)
    victim = people["admin"]
    browser = _browser()
    _sign_in(victim, clock, browser)
    token = _portal(victim, clock, tid=tid).json()["session_token"]
    elsewhere = _browser(ua=CHROME, ip=AWAY)
    password_step(elsewhere, victim["email"], victim["password"])
    recovery_codes_for(victim, 3)
    with base.SessionLocal() as s:                                   # one of them was used
        s.query(m.RecoveryCode).filter_by(user_id=victim["id"]).first().used_at = clock[0]
        s.commit()
    r = _post(browser, f"{S}/wasnt-me")
    assert (r.status_code, r.json()) == (200, {"status": "reported", "link": "sent"})
    cookies = _set_cookies(r)
    assert "max-age=0" in cookies["pa_session"] and "max-age=0" in cookies["pa_csrf"]
    with base.SessionLocal() as s:
        rows = s.query(m.AuthSession).filter_by(user_id=victim["id"]).all()
        assert all(row.revoked_at is not None for row in rows)
        assert {(row.app.value, row.stage.value) for row in rows if row.revoked_reason == "reported"} == {
            ("console", "active"), ("portal_admin", "active"), ("console", "pending")}
        assert s.get(m.User, victim["id"]).password_hash == "!reset-by-owner"
        assert s.query(m.UserTotp).filter_by(user_id=victim["id"]).one().confirmed_at is not None  # kept
        link = s.query(m.AccountLink).filter_by(user_id=victim["id"], created_by="wasnt_me").one()
        assert link.purpose == m.LinkPurpose.reset and link.used_at is None
        assert link.expires_at - link.created_at == timedelta(hours=1)
        assert s.query(m.AuditLog).filter_by(actor=victim["email"], action="wasnt_me").count() == 1
    assert [row.used_at is not None for row in _rows(m.RecoveryCode, victim)] == [True]   # cancelled
    assert _rows(m.Device, victim) == []
    r = TestClient(app).get(f"{A}/portal-session", headers={"Authorization": f"Bearer {token}"})
    assert r.json()["code"] == "reported"
    assert browser.get(f"{A}/session").status_code == 401
    assert ("wasnt_me", "console", True, True) in _events(victim)
    assert len(_resets(victim["email"])) == 1
    assert NOTICE + sign_in_watch.WASNT_ME in _subjects(victim["email"])
    for admin in ("admin2", "boss"):                                 # an org admin's own: + the super admin
        assert _subjects(people[admin]["email"]) == [ALERT + sign_in_watch.WASNT_ME_ADMIN]


def test_after_this_wasnt_me_the_old_password_opens_nothing(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    _post(browser, f"{S}/wasnt-me")
    r = _browser().post(f"{A}/login", data={"username": user["email"], "password": user["password"]})
    assert r.status_code == 401


def test_the_reset_link_lets_the_owner_back_in_with_the_same_app(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    _post(browser, f"{S}/wasnt-me")
    r = TestClient(app).post("/api/v1/account/link/complete",
                             json={"token": link_token(_resets(user["email"])[0]), "password": NEW_PASSWORD})
    assert r.status_code == 200, r.text
    clock[0] += timedelta(minutes=1)
    _sign_in({**user, "password": NEW_PASSWORD}, clock, browser)     # the same authenticator
    assert NOTICE + sign_in_watch.NEW_DEVICE in _subjects(user["email"])   # every browser is new again


def test_the_reset_email_says_the_old_password_no_longer_works(tid, clock):
    """The 7a browser check's D1: the password is already set aside - the email must not say
    "ignore this email: your password stays as it is" (ignored, the account stays locked out)."""
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    _post(browser, f"{S}/wasnt-me")
    [reset] = _resets(user["email"])
    assert SET_ASIDE in reset["body"]
    # G2-F 4: it opens with why it came - nobody "asked to reset" anything
    assert reset["body"].startswith("Hello,\n\nYou said a sign-in to your PhishAwareness account wasn't you."
                                    "\n\n")
    assert "asked to reset" not in reset["body"]
    assert "ignore this email" not in reset["body"] and "stays as it is" not in reset["body"]


def test_forgot_password_works_for_an_account_reset_by_its_owner(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    _post(browser, f"{S}/wasnt-me")
    before = len(_resets(user["email"]))
    assert TestClient(app).post("/api/v1/account/forgot", json={"email": user["email"]}).status_code == 202
    assert len(_resets(user["email"])) == before + 1


def test_forgot_password_still_refuses_an_account_locked_by_a_downgrade(tid, clock):
    user = make_user(tid, "operator")
    with base.SessionLocal() as s:
        s.get(m.User, user["id"]).password_hash = "!locked-by-downgrade"
        s.commit()
    TestClient(app).post("/api/v1/account/forgot", json={"email": user["email"]})
    assert _resets(user["email"]) == []


def test_a_super_admins_own_report_tells_nobody_else(tid, clock):
    people = _org(tid)
    browser = _browser()
    _sign_in(people["boss"], clock, browser)
    assert _post(browser, f"{S}/wasnt-me").status_code == 200
    for admin in ("admin", "admin2"):
        assert _subjects(people[admin]["email"]) == []
