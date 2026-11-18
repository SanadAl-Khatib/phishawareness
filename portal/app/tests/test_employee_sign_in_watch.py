"""The sign-in watch for employees (Phase 7a; N2-N4, N7, N14, N25-N27, Q2, Q4 b) -
the backend's rules (backend app/accounts/sign_in_watch.py), for the portal.

A completed sign-in from a browser without the employee's device cookie is a
NEW DEVICE - told by email, at most once a day per browser; a known device on
a network none of their sign-ins used in 90 days is a NEW NETWORK - at most
one email a day per account; both at once: one email. The account's first
sign-in is quiet, and so is the upgrade day (no device yet, but this browser
and network signed in before). The employee's device cookie from ANOTHER
browser was copied: a fresh cookie, the sign-in stands, the employee is told
at once and their administrators will be (the event waits for PhishAwareness
- `admins_after`, N12). The password right, then too many wrong codes: told
at once, at most once an hour, on the administrators' list. A lock: told
once per lock, on the list, for the administrators too. Every one is a row of
portal_sign_in_events: the throttles read the rows, not memory.
"""
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.db as dbm
from app import models as m
from app import security, sessions
from app.accounts import mfa
from app.accounts import sign_in_watch as watch
from app.config import settings
from app.mail import mailer, outbox
from app.main import app
from app.tests.accounts import code_for, make_employee, password_step, secret_of, sign_in, step_headers

FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:131.0) Gecko/20100101 Firefox/131.0"
CHROME = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
          "Chrome/130.0.0.0 Safari/537.36")
EDGE = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/130.0.0.0 Safari/537.36 Edg/130.0.0.0")
SAFARI_IPHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 "
                 "(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1")
SAFARI_MAC = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) "
              "Version/17.5 Safari/605.1.15")
HOME, CAFE = "198.51.100.7", "203.0.113.9"
HOME_NET, CAFE_NET = "198.51.100.0/24", "203.0.113.0/24"
ANN = "ann@acme.test"
CODE = "/api/portal/auth/login/code"
NEW_DEVICE = "Your account was signed in from a new device"
NEW_NETWORK = "Your account was signed in from a new network"
COPIED = "Your account was signed in with a device cookie copied from another browser"
TRIES = "Your password was typed, then too many wrong codes"
LOCKED = "Code checks for your account are locked after too many wrong codes"
# every employee notice's closing names the portal's Security page (Gate 2 J2, N178)
CLOSING = ("If this was you, there is nothing to do. If it was not, open the Awareness Portal yourself - "
           "type its address or use your own bookmark, not a link in an email - go to its Security page, "
           "and tell your administrator.\n\n")


@pytest.fixture(autouse=True)
def mail_env(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "ENV", "development")
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    monkeypatch.setattr(settings, "MAIL_OUTBOX_DIR", str(tmp_path / "outbox"))


class _Clock:
    def __init__(self):
        self.t = datetime.now(timezone.utc)

    def __call__(self):
        return self.t

    def advance(self, **kw):
        self.t += timedelta(**kw)


@pytest.fixture
def clock(monkeypatch):
    """The sessions' clock - and the code checks' (their lock windows follow it)."""
    c = _Clock()
    monkeypatch.setattr(sessions, "_now", c)
    monkeypatch.setattr(mfa, "_now", c)
    return c


@pytest.fixture
def ann(fake_pa):
    return make_employee(fake_pa, ANN)


def _browser(ip=HOME, ua=FIREFOX, cookie=None) -> TestClient:
    b = TestClient(app, client=(ip, 1), headers={"user-agent": ua})
    if cookie is not None:
        b.cookies.set(security.DEVICE_COOKIE, cookie)
    return b


def _sign_in(browser, email=ANN):
    """Both steps; the code step's answer. The browser keeps its cookies."""
    step = password_step(browser, email)
    assert step.status_code == 200, step.text
    r = browser.post(CODE, headers=step_headers(step), json={"code": code_for(secret_of(email))})
    assert r.status_code == 200, r.text
    return r


def _wrong_codes(browser, n, email=ANN):
    """One sign-in, then `n` wrong codes; the last answer."""
    step = password_step(browser, email)
    for _ in range(n):
        r = browser.post(CODE, headers=step_headers(step), json={"code": "000000"})
    return r


def _told(email=ANN) -> list[str]:
    """The headlines of the security notices `email` was sent, in order."""
    assert mailer.wait_until_sent(10)
    mails = [outbox.read(x["id"]) for x in outbox.list_messages()]
    return sorted(x["subject"].split("security notice: ", 1)[1] for x in mails
                  if x["to"] == email and "security notice: " in x["subject"])


def _mail(headline, email=ANN) -> str:
    assert mailer.wait_until_sent(10)
    [body] = [x["body"] for x in (outbox.read(y["id"]) for y in outbox.list_messages())
              if x["to"] == email and x["subject"].endswith(headline)]
    return body


def _events(user_id, kind=None) -> list[m.PortalSignInEvent]:
    with dbm.SessionLocal() as db:
        q = db.query(m.PortalSignInEvent).filter_by(user_id=user_id)
        if kind is not None:
            q = q.filter_by(kind=kind)
        return q.order_by(m.PortalSignInEvent.created_at).all()


def _latest_session_id(user_id) -> str:
    with dbm.SessionLocal() as db:
        return (db.query(m.PortalSession.id).filter_by(subject=user_id, stage="active")
                .order_by(m.PortalSession.created_at.desc()).first())[0]


def _device_rows() -> int:
    with dbm.SessionLocal() as db:
        return db.query(m.PortalDevice).count()


def _forget_devices():
    """As before Phase 7a: sign-ins, but no device rows yet."""
    with dbm.SessionLocal() as db:
        db.query(m.PortalDevice).delete()
        db.commit()


def _defanged(network: str) -> str:
    """As the notices write an address: no dot a mail program could make a link of."""
    return network.replace(".", "[.]")


def _device(r) -> str:
    return r.cookies[security.DEVICE_COOKIE]


# --- a completed sign-in -------------------------------------------------------------
def test_the_first_sign_in_of_an_account_is_quiet(ann):
    _sign_in(_browser())
    assert _told() == [] and _events(ann) == []


def test_a_known_device_is_quiet(ann):
    home = _browser()
    _sign_in(home)
    _sign_in(home)                                     # it kept its cookie
    assert _told() == [] and _events(ann) == []


def test_a_new_browser_is_a_new_device_and_the_employee_is_told(ann):
    _sign_in(_browser())
    _sign_in(_browser(ua=CHROME))                      # another browser, the same network
    assert _told() == [NEW_DEVICE]
    body = _mail(NEW_DEVICE)
    assert "Browser: Chrome on Windows" in body and f"Network: {_defanged(HOME_NET)}" in body
    assert "New network" not in body and "http" not in body       # no link, ever
    assert CLOSING in body                                        # Gate 2 J2 (N178)
    [event] = _events(ann)
    assert (event.kind, event.ua_family, event.ip_prefix) == ("new_device", "Chrome on Windows", HOME_NET)
    assert event.notified_at is not None and event.listed_at is None and event.admins_after is None
    assert event.session_id == _latest_session_id(ann) and event.count == 1


def test_a_known_device_on_a_new_network_is_told(ann):
    home = _browser()
    device = _device(_sign_in(home))
    _sign_in(_browser(ip=CAFE, cookie=device))
    assert _told() == [NEW_NETWORK]
    assert f"Network: {_defanged(CAFE_NET)}" in _mail(NEW_NETWORK)
    [event] = _events(ann)
    assert (event.kind, event.ip_prefix, event.listed_at, event.admins_after) == (
        "new_network", "203.0.113.0/24", None, None)


def test_a_new_device_on_a_new_network_is_one_email(ann):
    _sign_in(_browser())
    _sign_in(_browser(ip=CAFE, ua=CHROME))
    assert _told() == [NEW_DEVICE]
    assert "New network: yes" in _mail(NEW_DEVICE)
    [event] = _events(ann)
    assert event.kind == "new_device" and event.detail == {"new_network": True}


def test_a_network_any_sign_in_used_in_90_days_is_not_new(ann, clock):
    home = _browser()
    device = _device(_sign_in(home))
    _sign_in(_browser(ip=CAFE, cookie=device))         # new: told
    clock.advance(days=89)
    _sign_in(_browser(ip=CAFE, cookie=device))         # used 89 days ago: known
    clock.advance(days=91)
    _sign_in(_browser(ip=HOME, cookie=device))         # last used 180 days ago: new again
    assert [e.ip_prefix for e in _events(ann, "new_network")] == ["203.0.113.0/24", "198.51.100.0/24"]


def test_new_device_emails_come_once_a_day_per_browser(ann, clock):
    _sign_in(_browser())
    clock.advance(seconds=1)
    _sign_in(_browser(ua=CHROME))                      # told
    clock.advance(hours=23)
    _sign_in(_browser(ua=CHROME))                      # a browser that keeps no cookie: not again today
    clock.advance(seconds=1)
    _sign_in(_browser(ua=EDGE))                        # another browser: told
    clock.advance(hours=1)
    _sign_in(_browser(ua=CHROME))                      # a day after the first: told again
    assert len(_events(ann, "new_device")) == 4        # every one on the Security page
    assert [e.notified_at is not None for e in _events(ann, "new_device")] == [True, False, True, True]
    assert _told() == [NEW_DEVICE] * 3


def test_new_network_emails_come_once_a_day_per_account(ann, clock):
    device = _device(_sign_in(_browser()))
    clock.advance(seconds=1)
    _sign_in(_browser(ip=CAFE, cookie=device))         # told
    clock.advance(hours=23)
    _sign_in(_browser(ip="192.0.2.5", cookie=device))  # another new network, the same day: listed only
    clock.advance(hours=1, seconds=1)
    _sign_in(_browser(ip="100.64.0.1", cookie=device))  # a day after the first: told again
    assert [e.notified_at is not None for e in _events(ann, "new_network")] == [True, False, True]
    assert _told() == [NEW_NETWORK] * 2


def test_a_copied_device_cookie_is_high_risk(ann):
    device = _device(_sign_in(_browser()))
    r = _sign_in(_browser(ip=CAFE, ua=CHROME, cookie=device))   # the sign-in stands (both steps passed)
    fresh = _device(r)
    assert fresh != device and fresh.startswith("pad_")         # the copy gets a cookie of its own
    assert _told() == [COPIED]
    body = _mail(COPIED)
    assert "Browser: Chrome on Windows" in body and "copied" in body
    [event] = _events(ann)
    assert event.kind == "copied_device" and event.detail == {"new_network": True}
    assert event.notified_at is not None and event.listed_at is not None
    assert event.admins_after == event.created_at and event.admins_told_at is None   # PhishAwareness: next


def test_after_a_copy_the_fresh_cookie_is_the_copys_device(ann):
    device = _device(_sign_in(_browser()))
    fresh = _device(_sign_in(_browser(ua=CHROME, cookie=device)))
    _sign_in(_browser(ua=CHROME, cookie=fresh))                 # that browser, again: known now
    _sign_in(_browser(cookie=device))                           # the owner's browser: still theirs
    assert [e.kind for e in _events(ann)] == ["copied_device"]


def test_a_desktop_site_switch_is_the_same_browser(ann):
    device = _device(_sign_in(_browser(ua=SAFARI_IPHONE)))
    r = _sign_in(_browser(ua=SAFARI_MAC, cookie=device))        # "Request desktop website"
    assert _device(r) == device and _events(ann) == [] and _told() == []


def test_the_upgrade_day_is_quiet(ann):
    """N3: sign-ins from before the device cookie - the first one with it,
    from a browser and network that signed in before, is no news."""
    _sign_in(_browser())
    _forget_devices()
    _sign_in(_browser())                               # no cookie: but known browser + network
    assert _told() == [] and _events(ann) == []
    assert _device_rows() == 1                         # recorded all the same


def test_the_upgrade_day_is_not_quiet_for_a_stranger(ann):
    _sign_in(_browser())
    _forget_devices()
    _sign_in(_browser(ip=CAFE))                        # the same browser, another network
    assert _told() == [NEW_DEVICE]


def test_the_upgrade_day_looks_back_90_days_only(ann, clock):
    _sign_in(_browser())
    _forget_devices()
    clock.advance(days=91)
    _sign_in(_browser())
    assert _told() == [NEW_DEVICE]


def test_once_the_employee_has_a_device_a_cookieless_browser_is_new(ann):
    _sign_in(_browser())                               # their first device
    _sign_in(_browser())                               # the same browser + network, its cookie lost
    assert _told() == [NEW_DEVICE]


# --- the password right, then too many wrong codes ---------------------------------------
def test_too_many_wrong_codes_tell_the_employee_at_once(ann):
    r = _wrong_codes(_browser(ip=CAFE, ua=CHROME), 5)
    assert r.status_code == 401 and r.json()["code"] == "start_again"
    assert _told() == [TRIES]
    body = _mail(TRIES)
    assert "Browser: Chrome on Windows" in body and f"Network: {_defanged(CAFE_NET)}" in body
    assert "knows your password" in body
    [event] = _events(ann)
    assert (event.kind, event.detail, event.ip_prefix) == ("tries_used_up", {"step": "code"}, CAFE_NET)
    assert event.notified_at is not None and event.listed_at is not None
    assert event.admins_after is None                  # on their list, not high risk


def test_four_wrong_codes_tell_nothing(ann):
    _wrong_codes(_browser(), 4)
    # nothing now: the sign-in is unfinished - the upkeep job tells it later (Phase 7a, N7)
    assert _told() == [] and [e.kind for e in _events(ann)] == ["unfinished"]


def test_tries_used_up_emails_come_once_an_hour(ann, clock):
    _wrong_codes(_browser(), 5)
    clock.advance(minutes=16)                          # past the lock's 15-minute window
    _wrong_codes(_browser(), 5)                        # the same hour: listed, not mailed
    clock.advance(minutes=45)
    _wrong_codes(_browser(), 5)                        # an hour after the first: told again
    assert [e.notified_at is not None for e in _events(ann, "tries_used_up")] == [True, False, True]
    assert all(e.listed_at is not None for e in _events(ann, "tries_used_up"))
    assert _told() == [TRIES, TRIES]


# --- a lock -----------------------------------------------------------------------------
def test_a_lock_tells_the_employee_and_waits_for_the_administrators(ann):
    _wrong_codes(_browser(), 5)
    r = _wrong_codes(_browser(ip=CAFE, ua=CHROME), 5)            # the tenth wrong code locks
    assert r.status_code == 429 and r.json()["code"] == "locked"
    assert LOCKED in _told()
    body = _mail(LOCKED)
    assert "While: signing in to the portal" in body and "Locked until: " in body
    assert "Browser: Chrome on Windows" in body and f"Network: {_defanged(CAFE_NET)}" in body
    [event] = _events(ann, "code_lock")
    assert event.detail["at"] == "sign_in" and event.detail["until"]
    assert event.notified_at is not None and event.listed_at is not None
    assert event.admins_after == event.created_at and event.admins_told_at is None


def test_a_check_while_locked_tells_nothing_more(ann):
    _wrong_codes(_browser(), 5)
    _wrong_codes(_browser(), 5)
    r = _wrong_codes(_browser(), 1)
    assert r.status_code == 429
    assert len(_events(ann, "code_lock")) == 1 and _told().count(LOCKED) == 1


def test_a_lock_at_a_change_is_told_too(ann):
    browser = _browser()
    sign_in(browser, ANN)
    csrf = {security.CSRF_HEADER: browser.cookies.get(security.EMPLOYEE_CSRF_COOKIE)}
    for _ in range(10):
        r = browser.post("/api/portal/two-step/recovery-codes", json={"code": "000000"}, headers=csrf)
    assert r.status_code == 429
    assert "While: a change that asked for the account's code" in _mail(LOCKED)
    [event] = _events(ann, "code_lock")
    assert event.detail["at"] == "recovery_codes" and event.ip_prefix == "198.51.100.0/24"


# --- the contract with PhishAwareness ---------------------------------------------------
def test_the_high_risk_kinds_are_the_ones_phishawareness_takes():
    """N12: the backend's alert endpoint takes a closed list of kinds - the
    portal's high-risk events must be exactly those (read from its source:
    both packages are `app`)."""
    src = (Path(__file__).resolve().parents[3] / "backend" / "app" / "api" /
           "routes_portal.py").read_text(encoding="utf-8")
    taken = set()
    for name in ("EmployeeAlertKind", "CountryAlertKind"):           # Q2's five, 7b's two (N347)
        literal = re.search(name + r" = Literal\[([^\]]+)\]", src).group(1)
        taken |= set(re.findall(r'"([a-z_]+)"', literal))
    assert taken == watch.HIGH_RISK


# --- what each rule looks at ------------------------------------------------------------
@pytest.mark.parametrize("a, b, same", [
    ("Chrome on Windows", "Chrome on Windows", True),
    ("Safari on iOS", "Safari on macOS", True),            # "Request desktop website"
    ("Chrome on Android", "Chrome on Linux", True),        # ... on an Android phone
    ("Chrome on Windows", "Chrome on macOS", False),
    ("Chrome on Windows", "Edge on Windows", False),
    ("Chrome on Linux", "Chrome on Android", True),
    (None, None, True),                                    # no User-Agent matches only none
    (None, "Chrome on Windows", False),
    ("Chrome on Windows", None, False),
])
def test_what_counts_as_the_same_browser(a, b, same):
    assert sessions.same_browser(a, b) is same


def test_the_first_sign_in_is_quiet_whoever_signed_in_before(fake_pa, ann):
    make_employee(fake_pa, "bob@acme.test")
    _sign_in(_browser(), "bob@acme.test")
    _sign_in(_browser(ip=CAFE, ua=CHROME))             # Ann's first: nobody else's sign-ins count
    assert _told() == [] and _events(ann) == []


def test_the_upgrade_day_is_not_quiet_for_another_browser(ann):
    _sign_in(_browser())
    _forget_devices()
    _sign_in(_browser(ua=CHROME))                      # the same network, another browser
    assert _told() == [NEW_DEVICE]


def test_the_upgrade_day_does_not_look_at_other_employees_devices(fake_pa, ann):
    _sign_in(_browser())
    _forget_devices()
    make_employee(fake_pa, "bob@acme.test")
    _sign_in(_browser(ip=CAFE, ua=CHROME), "bob@acme.test")     # Bob has a device now
    _sign_in(_browser())                                        # Ann has none: still her upgrade day
    assert _told() == []


def test_new_network_emails_are_per_account_not_per_device(ann, clock):
    firefox = _device(_sign_in(_browser()))
    clock.advance(seconds=1)
    chrome = _device(_sign_in(_browser(ua=CHROME)))    # her second device (told: new device)
    clock.advance(seconds=1)
    _sign_in(_browser(ip=CAFE, cookie=firefox))        # told: new network
    clock.advance(seconds=1)
    _sign_in(_browser(ip="192.0.2.5", ua=CHROME, cookie=chrome))   # the other device, the same day
    assert [e.notified_at is not None for e in _events(ann, "new_network")] == [True, False]
    assert _told() == [NEW_DEVICE, NEW_NETWORK]        # one kind does not hold the other back


def test_the_throttles_are_each_employees_own(fake_pa, ann):
    make_employee(fake_pa, "bob@acme.test")
    _sign_in(_browser(), "bob@acme.test")
    _sign_in(_browser(ua=CHROME), "bob@acme.test")     # Bob is told of a new device
    _sign_in(_browser())
    _sign_in(_browser(ua=CHROME))                      # ... and so is Ann, the same hour
    assert _told("bob@acme.test") == [NEW_DEVICE] and _told() == [NEW_DEVICE]


def test_without_an_address_the_upgrade_day_is_not_quiet(ann):
    """No network to compare (no client address): nothing proves it is the
    same place, so it is a new device."""
    _sign_in(_browser(ip="testclient"))
    _forget_devices()
    _sign_in(_browser(ip="testclient"))
    assert _told() == [NEW_DEVICE]
