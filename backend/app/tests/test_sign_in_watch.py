"""The sign-in watch (Phase 7a; design calls N1-N7, N13, N14, N22 and the user's
Gate 1 answers Q1, Q2, Q4 (b)): what a completed sign-in, too many wrong codes and a
lock tell the person - and, when it is high risk, their administrators.

* A completed sign-in gives its browser the device cookie (renewed every time) and
  is recorded as that person's device in that app. The account's first sign-in, and
  - the upgrade day (N3) - the first one from a browser and network that signed in
  before, are quiet.
* A new device: an email, at most one a day per person, app and browser. A known
  device on a network the account has not used for 90 days: an email, at most one
  a day per account (Q4 b). Both at once: ONE email.
* A known device cookie from another browser (copied): a fresh cookie, the sign-in
  stands, the person AND their administrators are told at once; the event waits
  on the administrators' "To review" list (high risk - Q2).
* The password right, then too many wrong codes: the person is told at once (at
  most once an hour per app), and it waits on the list. A lock of the account's
  code checks: the person and their administrators are told, once per lock.
* Who else hears of a high-risk event (N13 + N22): the organisation's other active
  organisation administrators; for an organisation administrator's own account the
  super administrator too; when nobody else would hear it, the super
  administrator; a super administrator's own - nobody else.
* The portal's admin sign-in (N5): the portal forwards its device cookie's value,
  proved by its service token; the answer says what the portal sets. No header (an
  older portal): only the network is looked at.
Every email waits for the commit: nothing is mailed for what rolled back.
"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

import app.db.base as base
from app.accounts import devices, mfa, sessions, sign_in_watch, totp
from app.db import models as m
from app.mail import mailer
from app.main import app
from app.tests.accounts import make_user, password_step, sent_mail, step_headers

A = "/api/v1/auth"
FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:131.0) Gecko/20100101 Firefox/131.0"
CHROME = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
          "Chrome/130.0.0.0 Safari/537.36")
IPHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
          "Version/18.0 Mobile/15E148 Safari/604.1")
IOS_DESKTOP_SITE = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
                    "(KHTML, like Gecko) Version/18.0 Safari/605.1.15")
HOME, HOME_TOO, AWAY, TRAVEL, FAR = "203.0.113.9", "203.0.113.77", "198.51.100.23", "192.0.2.10", "100.64.7.7"
PORTAL_TOKEN = "portal-service-token-0123456789abcdef"
NOTICE, ALERT = "PhishAwareness security notice: ", "PhishAwareness security alert: "


@pytest.fixture
def tid(fresh_db, dev_mail):
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Northwind", portal_service_token=PORTAL_TOKEN)
        s.add(tenant)
        s.commit()
        return tenant.id


@pytest.fixture
def clock(monkeypatch):
    now = [datetime(2026, 10, 23, 9, 0, 15, tzinfo=timezone.utc)]
    monkeypatch.setattr(sessions, "_now", lambda: now[0])
    monkeypatch.setattr(mfa, "_now", lambda: now[0])
    monkeypatch.setattr(totp, "_time", lambda: now[0].timestamp())
    return now


def _browser(ua=FIREFOX, ip=HOME, device=None, **kw):
    browser = TestClient(app, client=(ip, 4567), headers={"User-Agent": ua}, **kw)
    if device is not None:
        browser.cookies.set("pa_device", device)
    return browser


def _code(secret, clock):
    clock[0] += timedelta(seconds=30)
    return totp.code_at(secret, totp.step_at())


def _second_step(browser, first) -> dict:
    """The unfinished sign-in's headers - and this browser's device cookie (an
    explicit Cookie header leaves the client's cookie jar out)."""
    headers = step_headers(first)
    device = browser.cookies.get("pa_device")
    if device:
        headers["Cookie"] += f"; pa_device={device}"
    return headers


def _sign_in(user, clock, browser, code=None):
    """The console's sign-in: the password, then the code - 200 expected."""
    headers = _second_step(browser, password_step(browser, user["email"], user["password"]))
    r = browser.post(f"{A}/login/code", headers=headers,
                     json={"code": code or _code(user["totp_secret"], clock)})
    assert r.status_code == 200, r.text
    return r


def _wrong_codes(user, browser, n):
    """A sign-in with the right password and `n` wrong codes; the last answer."""
    headers = _second_step(browser, password_step(browser, user["email"], user["password"]))
    for _ in range(n):
        r = browser.post(f"{A}/login/code", headers=headers, json={"code": "000000"})
    return r


def _portal(user, clock, ip=AWAY, ua=FIREFOX, device=None, token=PORTAL_TOKEN, code=None, tid=None):
    """The portal SERVER signs its admin in, forwarding the admin's address,
    browser and (when given) device cookie value."""
    headers = {"X-Portal-Token": token, "X-Portal-Tenant": tid, "X-Portal-Client-IP": ip,
               "X-Portal-Client-UA": ua}
    if device is not None:
        headers["X-Portal-Client-Device"] = device
    return TestClient(app).post(f"{A}/verify", headers=headers, data={
        "username": user["email"], "password": user["password"],
        "code": code or _code(user["totp_secret"], clock)})


def _subjects(email):
    assert mailer.wait_until_sent()
    return [mail["subject"] for mail in sent_mail(email)]


def _bodies(email):
    assert mailer.wait_until_sent()
    return [mail["body"] for mail in sent_mail(email)]


def _events(user):
    """(kind, app, mailed, listed) of the person's events, oldest first."""
    with base.SessionLocal() as s:
        rows = s.query(m.SignInEvent).filter_by(user_id=user["id"]).order_by(m.SignInEvent.created_at).all()
        return [(row.kind.value, row.app.value, row.notified_at is not None, row.listed_at is not None)
                for row in rows]


DELAYED = {"unfinished", "bad_code", "network_paused"}       # the upkeep job tells these later, if at all


def _told(user):
    """_events without those the upkeep job tells later (test_delayed_emails.py)."""
    return [event for event in _events(user) if event[0] not in DELAYED]


def _devices(user, app_name="console"):
    with base.SessionLocal() as s:
        return [(row.ua_family, row.ip_prefix) for row in s.query(m.Device).filter_by(
            user_id=user["id"], app=m.SessionApp(app_name)).order_by(m.Device.first_seen_at)]


# --- devices and networks at the console ---------------------------------------------------
def test_the_accounts_first_sign_in_is_quiet_and_gives_its_browser_a_device_cookie(tid, clock):
    user = make_user(tid, "org_admin")
    browser = _browser()
    r = _sign_in(user, clock, browser)
    value = r.cookies.get("pa_device")
    assert devices.well_formed(value) == value
    assert _devices(user) == [("Firefox on Windows", "203.0.113.0/24")]
    assert _subjects(user["email"]) == [] and _events(user) == []


def test_the_first_sign_in_that_sets_up_two_step_is_quiet_too(tid, clock):
    user = make_user(tid, "org_admin", two_step=False)
    browser = _browser()
    headers = _second_step(browser, password_step(browser, user["email"], user["password"]))
    secret = browser.post(f"{A}/totp/start", headers=headers).json()["secret"].replace(" ", "")
    r = browser.post(f"{A}/totp/confirm", headers=headers, json={"code": _code(secret, clock)})
    assert r.status_code == 200, r.text
    assert devices.well_formed(r.cookies.get("pa_device"))
    assert _devices(user) == [("Firefox on Windows", "203.0.113.0/24")]
    assert _subjects(user["email"]) == [] and _events(user) == []


def test_the_same_browser_again_is_quiet_and_its_cookie_is_renewed(tid, clock):
    user = make_user(tid, "org_admin")
    browser = _browser()
    value = _sign_in(user, clock, browser).cookies.get("pa_device")
    clock[0] += timedelta(days=2)
    again = _sign_in(user, clock, _browser(ip=HOME_TOO, device=value))      # the same /24
    assert again.cookies.get("pa_device") == value                          # renewed, not replaced
    with base.SessionLocal() as s:
        [row] = s.query(m.Device).filter_by(user_id=user["id"]).all()
        assert row.last_seen_at.replace(tzinfo=timezone.utc) == clock[0]
    assert _subjects(user["email"]) == [] and _events(user) == []


def test_a_browser_without_the_cookie_is_a_new_device(tid, clock):
    user = make_user(tid, "org_admin")
    _sign_in(user, clock, _browser())
    clock[0] += timedelta(hours=1)
    r = _sign_in(user, clock, _browser(ua=CHROME))
    assert devices.well_formed(r.cookies.get("pa_device"))
    assert _subjects(user["email"]) == [NOTICE + sign_in_watch.NEW_DEVICE]
    [body] = _bodies(user["email"])
    assert "Browser: Chrome on Windows" in body and "the console" in body
    assert "New network" not in body
    assert _events(user) == [("new_device", "console", True, False)]
    assert len(_devices(user)) == 2


def test_the_new_device_email_comes_once_a_day_per_browser(tid, clock):
    user = make_user(tid, "org_admin")
    _sign_in(user, clock, _browser())
    for ua in (CHROME, CHROME, FIREFOX):          # cookies cleared each time
        clock[0] += timedelta(hours=1)
        _sign_in(user, clock, _browser(ua=ua))
    assert _subjects(user["email"]) == [NOTICE + sign_in_watch.NEW_DEVICE] * 2     # Chrome once, Firefox
    assert [e[2] for e in _events(user)] == [True, False, True]        # the second Chrome: not mailed
    clock[0] += timedelta(hours=24)
    _sign_in(user, clock, _browser(ua=CHROME))
    assert _subjects(user["email"]) == [NOTICE + sign_in_watch.NEW_DEVICE] * 3


def test_a_new_device_on_a_new_network_is_one_email(tid, clock):
    user = make_user(tid, "org_admin")
    _sign_in(user, clock, _browser())
    clock[0] += timedelta(hours=1)
    _sign_in(user, clock, _browser(ua=CHROME, ip=AWAY))
    assert _subjects(user["email"]) == [NOTICE + sign_in_watch.NEW_DEVICE]
    [body] = _bodies(user["email"])
    assert "Network: 198[.]51[.]100[.]0/24" in body and "New network: yes" in body
    assert _events(user) == [("new_device", "console", True, False)]


def test_a_known_device_on_a_new_network(tid, clock):
    user = make_user(tid, "org_admin")
    value = _sign_in(user, clock, _browser()).cookies.get("pa_device")
    clock[0] += timedelta(hours=1)
    _sign_in(user, clock, _browser(ip=AWAY, device=value))
    assert _subjects(user["email"]) == [NOTICE + sign_in_watch.NEW_NETWORK]
    assert "Network: 198[.]51[.]100[.]0/24" in _bodies(user["email"])[0]
    assert _events(user) == [("new_network", "console", True, False)]


def test_the_new_network_email_comes_once_a_day_per_account(tid, clock):
    user = make_user(tid, "org_admin")
    value = _sign_in(user, clock, _browser()).cookies.get("pa_device")
    for ip in (AWAY, TRAVEL):
        clock[0] += timedelta(hours=1)
        _sign_in(user, clock, _browser(ip=ip, device=value))
    clock[0] += timedelta(hours=1)
    assert _portal(user, clock, ip=FAR, tid=tid).status_code == 200      # another app, the same account
    assert _subjects(user["email"]) == [NOTICE + sign_in_watch.NEW_NETWORK]
    assert _events(user) == [("new_network", "console", True, False),
                             ("new_network", "console", False, False),
                             ("new_network", "portal_admin", False, False)]
    clock[0] += timedelta(hours=24)
    _sign_in(user, clock, _browser(ip="100.64.99.1", device=value))
    assert _subjects(user["email"]) == [NOTICE + sign_in_watch.NEW_NETWORK] * 2


def test_a_network_not_used_for_90_days_is_new_again(tid, clock):
    user = make_user(tid, "org_admin")
    value = _sign_in(user, clock, _browser()).cookies.get("pa_device")
    clock[0] += timedelta(hours=1)
    _sign_in(user, clock, _browser(ip=AWAY, device=value))                       # new: told
    clock[0] += timedelta(days=89, hours=23)
    _sign_in(user, clock, _browser(ip=AWAY, device=value))                       # used 89.99 days ago
    assert [e[0] for e in _events(user)] == ["new_network"]
    clock[0] += timedelta(days=90, minutes=1)
    _sign_in(user, clock, _browser(ip=AWAY, device=value))                       # 90 days and a minute
    assert [e[0] for e in _events(user)] == ["new_network", "new_network"]
    assert _subjects(user["email"]) == [NOTICE + sign_in_watch.NEW_NETWORK] * 2


def _forget_devices(user):
    """As on the upgrade day: sign-ins on record, but no device yet."""
    with base.SessionLocal() as s:
        s.query(m.Device).filter_by(user_id=user["id"]).delete()
        s.commit()


@pytest.mark.parametrize("ua, ip, told", [
    (FIREFOX, HOME_TOO, False),          # the browser and network that signed in before: quiet
    (FIREFOX, AWAY, True),               # the same browser, another network
    (CHROME, HOME, True),                # another browser, the same network
])
def test_the_upgrade_day_is_quiet_for_a_browser_and_network_that_signed_in_before(tid, clock, ua, ip, told):
    user = make_user(tid, "org_admin")
    _sign_in(user, clock, _browser())
    _forget_devices(user)
    clock[0] += timedelta(days=3)
    r = _sign_in(user, clock, _browser(ua=ua, ip=ip))
    assert devices.well_formed(r.cookies.get("pa_device"))
    assert len(_devices(user)) == 1
    assert _subjects(user["email"]) == ([NOTICE + sign_in_watch.NEW_DEVICE] if told else [])


def test_the_upgrade_day_looks_back_90_days_only(tid, clock):
    user = make_user(tid, "org_admin")
    _sign_in(user, clock, _browser())
    _forget_devices(user)
    clock[0] += timedelta(days=90, minutes=1)
    _sign_in(user, clock, _browser())
    assert _subjects(user["email"]) == [NOTICE + sign_in_watch.NEW_DEVICE]


@pytest.mark.parametrize("cookie", ["pad_tooshort", "pas_" + "a" * 22, "pad_" + "a" * 21 + "!"])
def test_a_cookie_that_is_no_device_cookie_is_replaced(tid, clock, cookie):
    user = make_user(tid, "org_admin")
    _sign_in(user, clock, _browser())
    clock[0] += timedelta(hours=1)
    value = _sign_in(user, clock, _browser(device=cookie)).cookies.get("pa_device")
    assert value != cookie and devices.well_formed(value) == value
    assert _subjects(user["email"]) == [NOTICE + sign_in_watch.NEW_DEVICE]


def test_another_persons_device_cookie_is_kept_on_a_shared_computer(tid, clock):
    ann, bob = make_user(tid, "org_admin"), make_user(tid, "operator")
    shared = _sign_in(ann, clock, _browser()).cookies.get("pa_device")
    clock[0] += timedelta(minutes=5)
    assert _sign_in(bob, clock, _browser(device=shared)).cookies.get("pa_device") == shared
    with base.SessionLocal() as s:
        assert {row.user_id for row in s.query(m.Device).filter_by(
            cookie_hash=devices.hash_value(shared))} == {ann["id"], bob["id"]}
    assert _subjects(bob["email"]) == []                      # his first sign-in


def test_a_desktop_site_switch_is_the_same_device(tid, clock):
    user = make_user(tid, "org_admin")
    value = _sign_in(user, clock, _browser(ua=IPHONE)).cookies.get("pa_device")
    clock[0] += timedelta(hours=1)
    again = _sign_in(user, clock, _browser(ua=IOS_DESKTOP_SITE, device=value))
    assert value and again.cookies.get("pa_device") == value
    assert _subjects(user["email"]) == [] and _events(user) == []


# --- a device cookie from another browser (copied) ------------------------------------------
def _org(tid):
    """An organisation's people: two active organisation administrators, a
    disabled and an invited one, an operator; another organisation's
    administrator; the super administrator and a disabled one."""
    people = {"admin": make_user(tid, "org_admin"), "admin2": make_user(tid, "org_admin"),
              "gone": make_user(tid, "org_admin"), "invited": make_user(tid, "org_admin"),
              "operator": make_user(tid, "operator"), "boss": make_user(None, "super_admin"),
              "old_boss": make_user(None, "super_admin")}
    with base.SessionLocal() as s:
        other = m.Tenant(name="Contoso")
        s.add(other)
        s.commit()
        other_id = other.id
    people["foreign"] = make_user(other_id, "org_admin")
    with base.SessionLocal() as s:
        for name, status in (("gone", m.UserStatus.disabled), ("invited", m.UserStatus.invited),
                             ("old_boss", m.UserStatus.disabled)):
            s.get(m.User, people[name]["id"]).status = status
        s.commit()
    return people


def test_a_known_device_cookie_from_another_browser_was_copied(tid, clock):
    people = _org(tid)
    victim = people["operator"]
    value = _sign_in(victim, clock, _browser()).cookies.get("pa_device")
    clock[0] += timedelta(hours=1)
    r = _sign_in(victim, clock, _browser(ua=CHROME, ip=AWAY, device=value))      # the sign-in stands
    fresh = r.cookies.get("pa_device")
    assert fresh != value and devices.well_formed(fresh) == fresh
    assert _devices(victim) == [("Firefox on Windows", "203.0.113.0/24"),
                                ("Chrome on Windows", "198.51.100.0/24")]
    assert _events(victim) == [("copied_device", "console", True, True)]          # mailed and listed
    assert _subjects(victim["email"]) == [NOTICE + sign_in_watch.COPIED]
    for admin in ("admin", "admin2"):
        assert _subjects(people[admin]["email"]) == [ALERT + sign_in_watch.COPIED_ADMIN]
        body = _bodies(people[admin]["email"])[0]
        assert f"Account: {victim['email']}".replace(".", "[.]") in body and "Chrome on Windows" in body
    for nobody in ("gone", "invited", "foreign", "boss", "old_boss"):
        assert _subjects(people[nobody]["email"]) == []


def test_who_else_hears_of_a_high_risk_event(tid, clock):
    people = _org(tid)
    with base.SessionLocal() as s:
        lonely = m.Tenant(name="Fabrikam")
        s.add(lonely)
        s.commit()
        lonely_id = lonely.id
    alone = make_user(lonely_id, "operator")
    boss2 = make_user(None, "super_admin")          # one is the rule; a second changes nothing below
    with base.SessionLocal() as s:
        def told(who):
            return sorted(sign_in_watch.admins_to_tell(s, s.get(m.User, who["id"])))
        emails = {name: person["email"] for name, person in people.items()}
        bosses = [emails["boss"], boss2["email"]]
        assert told(people["operator"]) == sorted([emails["admin"], emails["admin2"]])
        assert told(people["admin"]) == sorted([emails["admin2"], *bosses])           # + the super admin
        assert told(people["boss"]) == []                                            # their own: nobody else
        assert told(alone) == sorted(bosses)                           # nobody else would hear it


# --- the portal's administrators (N5) --------------------------------------------------------
def test_the_portal_admins_device_cookie_goes_through_the_portal(tid, clock):
    user = make_user(tid, "org_admin")
    r = _portal(user, clock, device="", tid=tid)                 # the browser has none yet
    assert r.status_code == 200, r.text
    value = r.json()["device"]
    assert devices.well_formed(value) == value
    assert _devices(user, "portal_admin") == [("Firefox on Windows", "198.51.100.0/24")]
    clock[0] += timedelta(hours=1)
    assert _portal(user, clock, device=value, tid=tid).json()["device"] == value
    clock[0] += timedelta(hours=1)
    fresh = _portal(user, clock, device="", tid=tid).json()["device"]        # cookies cleared
    assert fresh != value
    assert _subjects(user["email"]) == [NOTICE + sign_in_watch.NEW_DEVICE]
    assert "the portal's admin pages" in _bodies(user["email"])[0]


def test_the_portals_copied_device(tid, clock):
    user = make_user(tid, "org_admin")
    value = _portal(user, clock, device="", tid=tid).json()["device"]
    clock[0] += timedelta(hours=1)
    fresh = _portal(user, clock, device=value, ua=CHROME, tid=tid).json()["device"]
    assert fresh != value
    assert _events(user) == [("copied_device", "portal_admin", True, True)]
    assert _subjects(user["email"]) == [NOTICE + sign_in_watch.COPIED]


def test_a_device_value_without_the_portals_proof_is_ignored(tid, clock):
    user = make_user(tid, "org_admin")
    r = _portal(user, clock, device=devices.new_value(), token="not-the-token", tid=tid)
    assert r.status_code == 200 and r.json()["device"] is None
    assert _devices(user, "portal_admin") == []


def test_an_older_portal_sends_no_device_and_only_the_network_is_looked_at(tid, clock):
    user = make_user(tid, "org_admin")
    assert _portal(user, clock, tid=tid).json()["device"] is None
    clock[0] += timedelta(hours=1)
    assert _portal(user, clock, ip=TRAVEL, ua=CHROME, tid=tid).json()["device"] is None
    assert _devices(user, "portal_admin") == []
    assert _events(user) == [("new_network", "portal_admin", True, False)]
    assert _subjects(user["email"]) == [NOTICE + sign_in_watch.NEW_NETWORK]


# --- the password right, then too many wrong codes; a lock --------------------------------------
def test_too_many_wrong_codes_after_the_password_are_told_at_once(tid, clock):
    people = _org(tid)
    user = people["operator"]
    r = _wrong_codes(user, _browser(), mfa.TRIES_PER_SIGN_IN)
    assert r.status_code == 401 and r.json()["code"] == "start_again"
    assert _events(user) == [("tries_used_up", "console", True, True)]
    assert _subjects(user["email"]) == [NOTICE + sign_in_watch.TRIES_USED_UP]
    body = _bodies(user["email"])[0]
    assert "the code from the authenticator app" in body and "Firefox on Windows" in body
    assert _subjects(people["admin"]["email"]) == []              # on the list, no alert


def test_the_tries_email_comes_once_an_hour(tid, clock):
    user = make_user(tid, "operator")
    for _ in range(2):
        clock[0] += timedelta(minutes=20)
        _wrong_codes(user, _browser(), mfa.TRIES_PER_SIGN_IN)
    assert [e[2] for e in _events(user)] == [True, False]
    clock[0] += timedelta(hours=1)
    _wrong_codes(user, _browser(), mfa.TRIES_PER_SIGN_IN)
    assert _subjects(user["email"]) == [NOTICE + sign_in_watch.TRIES_USED_UP] * 2


def test_an_email_of_another_kind_holds_none_back(tid, clock):
    user = make_user(tid, "operator")
    value = _sign_in(user, clock, _browser()).cookies.get("pa_device")
    clock[0] += timedelta(minutes=5)
    _wrong_codes(user, _browser(), mfa.TRIES_PER_SIGN_IN)                  # told: too many wrong codes
    clock[0] += timedelta(minutes=5)
    _sign_in(user, clock, _browser(ip=AWAY, device=value))                  # told: a new network too
    assert _subjects(user["email"]) == [NOTICE + sign_in_watch.NEW_NETWORK,
                                        NOTICE + sign_in_watch.TRIES_USED_UP]


def test_too_many_wrong_codes_while_setting_up(tid, clock):
    user = make_user(tid, "operator", two_step=False)
    browser = _browser()
    headers = _second_step(browser, password_step(browser, user["email"], user["password"]))
    assert browser.post(f"{A}/totp/start", headers=headers).status_code == 200
    for _ in range(mfa.TRIES_PER_SIGN_IN):
        r = browser.post(f"{A}/totp/confirm", headers=headers, json={"code": "000000"})
    assert r.status_code == 401
    assert _subjects(user["email"]) == [NOTICE + sign_in_watch.TRIES_USED_UP]
    assert "setting up two-step sign-in" in _bodies(user["email"])[0]


def test_a_lock_is_told_to_the_person_and_their_administrators_once(tid, clock):
    people = _org(tid)
    user = people["operator"]
    _wrong_codes(user, _browser(), mfa.TRIES_PER_SIGN_IN)                  # 5 on the account: used up
    clock[0] += timedelta(minutes=1)
    r = _wrong_codes(user, _browser(ip=AWAY), mfa.TRIES_PER_SIGN_IN)        # the 10th locks
    assert r.status_code == 429
    clock[0] += timedelta(minutes=1)
    _wrong_codes(user, _browser(ip=AWAY), 2)                                # while locked: nothing new
    assert [e[0] for e in _told(user)] == ["tries_used_up", "code_lock"]
    assert _told(user)[1] == ("code_lock", "console", True, True)
    assert _subjects(user["email"]) == [NOTICE + sign_in_watch.LOCKED, NOTICE + sign_in_watch.TRIES_USED_UP]
    lock_mail = _bodies(user["email"])[0]
    assert "signing in to the console" in lock_mail and "198[.]51[.]100[.]0/24" in lock_mail
    assert "Locked until: 2026-10-23 09:" in lock_mail
    for admin in ("admin", "admin2"):
        assert _subjects(people[admin]["email"]) == [ALERT + sign_in_watch.LOCKED_ADMIN]
    assert _subjects(people["boss"]["email"]) == []


def test_a_lock_at_the_portals_admin_sign_in(tid, clock):
    people = _org(tid)
    user = people["admin"]
    for _ in range(mfa.LOCK_AFTER):
        r = _portal(user, clock, code="000000", tid=tid)
    assert r.status_code == 401
    assert _told(user) == [("code_lock", "portal_admin", True, True)]
    assert _subjects(user["email"]) == [NOTICE + sign_in_watch.LOCKED]
    body = _bodies(user["email"])[0]
    assert "While: signing in to the portal's admin pages" in body
    assert "198[.]51[.]100[.]0/24" in body                                              # the admin's own
    assert _subjects(people["admin2"]["email"]) == [ALERT + sign_in_watch.LOCKED_ADMIN]
    assert _subjects(people["boss"]["email"]) == [ALERT + sign_in_watch.LOCKED_ADMIN]   # an org admin's


@pytest.mark.parametrize("route", ["new recovery codes", "a new authenticator", "an admin's reset",
                                   "the portal's step-up"])
def test_a_lock_at_a_step_up(tid, clock, route):
    """Every route that asks a signed-in person for their code tells a lock
    it causes - from the person's own browser and network."""
    people = _org(tid)
    user = people["operator"] if route in ("new recovery codes", "a new authenticator") else people["admin"]
    if route == "the portal's step-up":
        token = _portal(user, clock, tid=tid).json()["session_token"]

        def attempt():
            return TestClient(app).post(f"{A}/portal-session/step-up",
                                        json={"code": "000000", "at": "connection"},
                                        headers={"Authorization": f"Bearer {token}"})
    else:
        browser = _browser()
        _sign_in(user, clock, browser)
        csrf = {"X-CSRF-Token": browser.cookies.get("pa_csrf")}
        path = {"new recovery codes": f"{A}/two-step/recovery-codes",
                "a new authenticator": f"{A}/two-step/replace/start",
                "an admin's reset": f"/api/v1/tenants/{tid}/manage/users/{people['operator']['id']}"
                                    "/reset-two-step"}[route]

        def attempt():
            return browser.post(path, headers=csrf, json={"code": "000000"})
    for _ in range(mfa.LOCK_AFTER):
        r = attempt()
    assert r.status_code == 429, r.text
    portal = route == "the portal's step-up"
    assert _events(user) == [("code_lock", "portal_admin" if portal else "console", True, True)]
    assert _subjects(user["email"]) == [NOTICE + sign_in_watch.LOCKED]
    body = _bodies(user["email"])[0]
    assert ("a change on the portal's admin pages that asked" if portal
            else "a change that asked for the account's code") in body
    assert ("198[.]51[.]100[.]0/24" if portal else "203[.]0[.]113[.]0/24") in body
    for name in (["admin"] if user is people["operator"] else ["admin2", "boss"]):
        assert _subjects(people[name]["email"]) == [ALERT + sign_in_watch.LOCKED_ADMIN]


def test_setting_two_step_up_again_from_a_known_browser_is_quiet(tid, clock):
    user = make_user(tid, "operator")
    value = _sign_in(user, clock, _browser()).cookies.get("pa_device")
    with base.SessionLocal() as s:                          # an administrator reset it
        mfa.reset(s, user["id"])
        s.commit()
    clock[0] += timedelta(hours=1)
    again = _browser(device=value)
    headers = _second_step(again, password_step(again, user["email"], user["password"]))
    secret = again.post(f"{A}/totp/start", headers=headers).json()["secret"].replace(" ", "")
    r = again.post(f"{A}/totp/confirm", headers=headers, json={"code": _code(secret, clock)})
    assert r.status_code == 200 and r.cookies.get("pa_device") == value
    assert _subjects(user["email"]) == [] and _events(user) == []


def test_a_new_device_is_told_once_a_day_per_app(tid, clock):
    user = make_user(tid, "org_admin")
    _sign_in(user, clock, _browser())                                        # the first: quiet
    clock[0] += timedelta(hours=1)
    _sign_in(user, clock, _browser(ua=CHROME))                               # a new device at the console
    clock[0] += timedelta(hours=1)
    assert _portal(user, clock, ua=CHROME, device="", tid=tid).status_code == 200      # ... and at the portal
    assert _subjects(user["email"]) == [NOTICE + sign_in_watch.NEW_DEVICE] * 2


# --- nothing is mailed for what rolled back --------------------------------------------------
def _commit_fails_with(kind, monkeypatch):
    commit = Session.commit

    def full_disk(self):
        """The commit that would write the first event of `kind` fails (the
        app's sessions do not autoflush: pending rows or flushed ones)."""
        if (any(isinstance(row, m.SignInEvent) and row.kind == kind for row in self.new)
                or self.query(m.SignInEvent).filter_by(kind=kind).count()):
            raise OperationalError("COMMIT", {}, Exception("database or disk is full"))
        return commit(self)
    monkeypatch.setattr(Session, "commit", full_disk)


def test_nothing_is_mailed_for_a_sign_in_that_was_not_committed(tid, clock, monkeypatch):
    user = make_user(tid, "org_admin")
    _sign_in(user, clock, _browser())
    _commit_fails_with(m.SignInEventKind.new_device, monkeypatch)
    clock[0] += timedelta(hours=1)
    browser = _browser(ua=CHROME, raise_server_exceptions=False)
    headers = _second_step(browser, password_step(browser, user["email"], user["password"]))
    r = browser.post(f"{A}/login/code", headers=headers, json={"code": _code(user["totp_secret"], clock)})
    assert r.status_code == 500 and "pa_device" not in r.cookies
    assert _subjects(user["email"]) == [] and _told(user) == []


def test_nothing_is_mailed_for_a_lock_that_was_not_committed(tid, clock, monkeypatch):
    user = make_user(tid, "operator")
    _commit_fails_with(m.SignInEventKind.code_lock, monkeypatch)
    for _ in range(mfa.LOCK_AFTER):
        r = TestClient(app, raise_server_exceptions=False).post(f"{A}/verify", data={
            "username": user["email"], "password": user["password"], "code": "000000"})
    assert r.status_code == 500
    assert _subjects(user["email"]) == [] and _told(user) == []
