"""An employee's own Security page (Phase 7a; design calls N17, N38-N40 - the backend's
api/routes_security.py, its test_security_page.py, for the portal): what signed in to
their account, from where, what the sign-in watch noticed - and what they can do.

* GET /api/portal/security: the running sign-in (this one), the unfinished ones (the
  password typed, the code not yet), the devices of the last 90 days, the completed
  sign-ins of that time (and why each ended), the sign-in watch's events and - a list
  of its own, so they never crowd those out - the wrong passwords typed for the
  account, per minute: the newest 100 of each. Ids are row ids, never a token or hash.
* End an unfinished sign-in (`ended_by_owner`, on the record); this sign-in ends by
  signing out (409). Forget a device: its next sign-in is a new device again - and no
  first sign-in is quiet for 90 days after (N40). Anything not the employee's, not
  live or unknown: the same 404. No code is asked (N11): these only take access away.
"""
import uuid
from datetime import timedelta

import pytest

import app.db as dbm
from app import models as m
from app import security
from app.tests import test_employee_sign_in_watch as w
from app.tests.accounts import admin_sign_in, password_step

mail_env, clock, ann = w.mail_env, w.clock, w.ann
ANN, CHROME, FIREFOX = w.ANN, w.CHROME, w.FIREFOX
HOME, CAFE, HOME_NET, CAFE_NET = w.HOME, w.CAFE, w.HOME_NET, w.CAFE_NET
_browser, _sign_in, _events, _told = w._browser, w._sign_in, w._events, w._told

PAGE = "/api/portal/security"
NEW_DEVICE = w.NEW_DEVICE
NOT_FOUND = "No such sign-in or device of yours is still there."


def _post(browser, path):
    csrf = browser.cookies.get(security.EMPLOYEE_CSRF_COOKIE)
    return browser.post(path, headers={security.CSRF_HEADER: csrf})


def _page(browser) -> dict:
    r = browser.get(PAGE)
    assert r.status_code == 200, r.text
    return r.json()


def _actions(user_id, action) -> list:
    with dbm.SessionLocal() as db:
        return [row.detail for row in db.query(m.PortalAuditLog).filter_by(subject_id=user_id, action=action)]


def _devices(user_id) -> list[m.PortalDevice]:
    with dbm.SessionLocal() as db:
        return (db.query(m.PortalDevice).filter_by(user_id=user_id)
                .order_by(m.PortalDevice.first_seen_at).all())


# --- the page ---------------------------------------------------------------------------------
def test_the_page_lists_this_sign_in_its_devices_sign_ins_and_events(ann, clock):
    _sign_in(_browser())
    clock.advance(minutes=1)
    chrome = _browser(ua=CHROME)
    _sign_in(chrome)                                       # a new device - the first sign-in ends
    page = _page(chrome)
    [this] = page["sessions"]
    assert (this["this_one"], this["browser"], this["network"]) == (True, "Chrome on Windows", HOME_NET)
    assert page["unfinished"] == []
    assert [d["browser"] for d in page["devices"]] == ["Chrome on Windows", "Firefox on Windows"]
    assert [(s["browser"], s["ended"]) for s in page["sign_ins"]] == [
        ("Chrome on Windows", None), ("Firefox on Windows", "signed_in_elsewhere")]
    assert [(e["kind"], e["browser"], e["count"]) for e in page["events"]] == [
        ("new_device", "Chrome on Windows", 1)]
    assert page["wrong_passwords"] == []
    text = str(page)
    assert "hash" not in text and "pps_" not in text and "pad_" not in text      # ids only


def test_an_unfinished_sign_in_is_listed_and_can_be_ended(ann):
    mine = _browser()
    _sign_in(mine)
    elsewhere = _browser(ip=CAFE, ua=CHROME)
    step = password_step(elsewhere, ANN)                     # the password, not the code
    [unfinished] = _page(mine)["unfinished"]
    assert (unfinished["browser"], unfinished["network"]) == ("Chrome on Windows", CAFE_NET)
    r = _post(mine, f"{PAGE}/sessions/{unfinished['id']}/end")
    assert (r.status_code, r.json()) == (200, {"status": "ended"})
    with dbm.SessionLocal() as db:
        assert db.get(m.PortalSession, unfinished["id"]).revoked_reason == "ended_by_owner"
    assert _actions(ann, "session_ended_by_owner") == [{"stage": "pending"}]
    code = elsewhere.post("/api/portal/auth/login/code", json={"code": "123456"},
                          headers=w.step_headers(step))
    assert code.json()["code"] == "start_again"                     # that sign-in is over
    assert _page(mine)["unfinished"] == []


def test_this_sign_in_ends_by_signing_out(ann):
    mine = _browser()
    _sign_in(mine)
    [this] = _page(mine)["sessions"]
    r = _post(mine, f"{PAGE}/sessions/{this['id']}/end")
    assert r.status_code == 409 and "sign out" in r.json()["detail"]
    assert _page(mine)["sessions"][0]["id"] == this["id"]


def test_a_sign_in_not_hers_ended_or_unknown_is_the_same_404(fake_pa, ann, clock):
    bob_id = w.make_employee(fake_pa, "bob@acme.test")
    assert password_step(_browser(ua=CHROME), "bob@acme.test").status_code == 200
    with dbm.SessionLocal() as db:
        bobs = db.query(m.PortalSession).filter_by(subject=bob_id).one().id
    first = _browser()
    _sign_in(first)
    old = _page(first)["sessions"][0]["id"]
    clock.advance(minutes=1)
    mine = _browser()
    _sign_in(mine)                                          # the first one ended
    for session_id in (bobs, old, str(uuid.uuid4())):
        r = _post(mine, f"{PAGE}/sessions/{session_id}/end")
        assert (r.status_code, r.json()["detail"]) == (404, NOT_FOUND)
    with dbm.SessionLocal() as db:
        assert db.get(m.PortalSession, bobs).revoked_at is None
    page = _page(mine)                                      # Bob's sign-in is not on her page
    assert page["unfinished"] == [] and [s["id"] for s in page["sessions"]] != [bobs]


def test_an_unfinished_sign_in_that_ran_out_is_not_listed(ann, clock):
    mine = _browser()
    _sign_in(mine)
    password_step(_browser(ip=CAFE, ua=CHROME), ANN)
    assert len(_page(mine)["unfinished"]) == 1
    clock.advance(minutes=6)                                # the code's 5 minutes are over
    assert _page(mine)["unfinished"] == []


# --- devices --------------------------------------------------------------------------------------
def test_a_device_can_be_forgotten_and_is_a_new_device_again(ann, clock):
    firefox = _browser()
    _sign_in(firefox)
    clock.advance(minutes=1)
    chrome = _browser(ua=CHROME)
    _sign_in(chrome)                                         # told: a new device
    [old, _new] = _devices(ann)
    r = _post(chrome, f"{PAGE}/devices/{old.id}/forget")
    assert (r.status_code, r.json()) == (200, {"status": "forgotten"})
    assert [d.ua_family for d in _devices(ann)] == ["Chrome on Windows"]
    assert _actions(ann, "device_forgotten") == [{"browser": "Firefox on Windows"}]
    [forgotten] = _events(ann, "device_forgotten")
    assert (forgotten.ua_family, forgotten.ip_prefix) == ("Firefox on Windows", HOME_NET)
    assert (forgotten.notified_at, forgotten.listed_at, forgotten.admins_after) == (None, None, None)
    clock.advance(minutes=1)
    _sign_in(firefox)                                         # its cookie matches nothing now
    assert _told() == [NEW_DEVICE, NEW_DEVICE]


def test_forgetting_the_last_device_does_not_make_the_next_sign_in_quiet(ann, clock):
    """N40: else the upgrade day's quiet sign-in (no device yet, this browser
    and network known) would let a forgotten browser back in unheard."""
    browser = _browser()
    _sign_in(browser)
    [device] = _devices(ann)
    assert _post(browser, f"{PAGE}/devices/{device.id}/forget").status_code == 200
    clock.advance(minutes=1)
    _sign_in(_browser())                                     # the same browser and network, no cookie
    assert _told() == [NEW_DEVICE]


@pytest.mark.parametrize("kind", ["device_forgotten", "wasnt_me"])
@pytest.mark.parametrize("days, quiet", [(89, False), (91, True)])
def test_a_device_forgotten_long_ago_no_longer_counts(ann, clock, kind, days, quiet):
    _sign_in(_browser())
    w._forget_devices()                                      # as before Phase 7a: no device yet
    with dbm.SessionLocal() as db:
        db.add(m.PortalSignInEvent(user_id=ann, kind=kind, created_at=clock.t - timedelta(days=days)))
        db.commit()
    clock.advance(minutes=1)
    _sign_in(_browser())                                     # the upgrade day - unless one was forgotten
    assert _told() == ([] if quiet else [NEW_DEVICE])


def test_a_device_not_hers_or_unknown_is_the_same_404(fake_pa, ann):
    w.make_employee(fake_pa, "bob@acme.test")
    _sign_in(_browser(ua=CHROME), "bob@acme.test")
    with dbm.SessionLocal() as db:
        bobs = db.query(m.PortalDevice).one().id
    mine = _browser()
    _sign_in(mine)
    for device_id in (bobs, str(uuid.uuid4())):
        r = _post(mine, f"{PAGE}/devices/{device_id}/forget")
        assert (r.status_code, r.json()["detail"]) == (404, NOT_FOUND)
    with dbm.SessionLocal() as db:
        assert db.get(m.PortalDevice, bobs) is not None
    assert [d["browser"] for d in _page(mine)["devices"]] == ["Firefox on Windows"]   # not Bob's


# --- what is listed ---------------------------------------------------------------------------------
def test_only_the_last_90_days_are_listed(ann, clock):
    browser = _browser()
    _sign_in(browser)
    with dbm.SessionLocal() as db:
        long_ago = clock.t - timedelta(days=91)
        db.add(m.PortalSignInEvent(user_id=ann, kind="new_network", created_at=long_ago))
        db.add(m.PortalDevice(user_id=ann, cookie_hash="0" * 64, ua_family="Edge on Windows",
                              first_seen_at=long_ago, last_seen_at=long_ago))
        db.commit()
    page = _page(browser)
    assert page["events"] == [] and [d["browser"] for d in page["devices"]] == ["Firefox on Windows"]


def test_wrong_passwords_have_a_list_of_their_own(ann, clock):
    browser = _browser()
    _sign_in(browser)
    with dbm.SessionLocal() as db:
        db.add(m.PortalSignInEvent(user_id=ann, kind="wrong_password", count=7, ua_family="Edge on Windows",
                                   ip_prefix=CAFE_NET, created_at=clock.t))
        db.commit()
    page = _page(browser)
    assert page["events"] == []
    assert [(x["browser"], x["network"], x["count"]) for x in page["wrong_passwords"]] == [
        ("Edge on Windows", CAFE_NET, 7)]


@pytest.mark.parametrize("who", ["nobody", "an administrator"])
def test_the_page_needs_an_employee_session(fake_pa, who):
    browser = _browser()
    if who == "an administrator":
        admin_sign_in(browser)
    r = browser.get(PAGE)
    assert r.status_code == 401


def test_the_other_parts_of_the_page_answer_too(ann):
    """The page answers with every list, even when they are empty."""
    browser = _browser()
    _sign_in(browser)
    assert set(_page(browser)) == {"sessions", "unfinished", "devices", "sign_ins", "events",
                                   "wrong_passwords"}
