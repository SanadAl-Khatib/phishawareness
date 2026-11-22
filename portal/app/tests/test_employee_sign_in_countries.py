"""Alert and Block at an employee's sign-in (Phase 7b, step 7 item 3; design calls
N188-N191, N205, N212, N324; N354 onward) - the backend's rules (its
test_country_sign_in.py), for the portal.

Once the password AND the code are right, and before the sign-in becomes a
session, ONE helper (routes_employee._countries) decides for login_code and
totp_confirm, by the setting the portal keeps (accounts/trusted_countries.py)
and the registries' files (with the lookup's remembered answer when ticked):
inside - on, and the device is trusted until the end of the organisation's
day; outside with Alert - on, on record, the employee told, the
administrators told through PhishAwareness (the outbox, N12); outside with
Block and an allowance that covers it - on, on the Security page only;
outside with Block and none - refused (403 needs_approval, a sentence that
names no country - S1), the code used, the sign-in ended, the employee and
the administrators told. The real routes run; only the client's address, the
clocks and the mail transport (the dev outbox) are replaced. The country data
is the made-up sample of test_countries.py (2.1.2.0/24 France, 5.1.4.0/24
Germany, 3.200.1.0/24 the US); nothing is asked outside.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

import app.db as dbm
from app import countries, sessions, upkeep
from app import models as m
from app.accounts import devices, mfa, sign_in_watch
from app.config import settings
from app.countries import parse
from app.mail import mailer, outbox
from app.main import app
from app.security import PENDING_COOKIE, cookie_name
from app.tests import test_employee_sign_in_watch as w
from app.tests.accounts import (
    code_for,
    make_employee,
    password_step,
    recovery_codes_for,
    secret_of,
    step_headers,
)
from app.tests.conftest import set_setting
from app.tests.test_employee_alert_outbox import _Answer, _PhishAwareness

mail_env = w.mail_env                                  # that module's fixture: the dev outbox
SAMPLE = Path(__file__).parent / "fixtures" / "delegated-sample.txt"
NOW = datetime(2026, 11, 12, 10, 0, tzinfo=timezone.utc)          # two days after the sample's date
PARIS_MIDNIGHT = datetime(2026, 11, 12, 23, 0, tzinfo=timezone.utc)
FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:131.0) Gecko/20100101 Firefox/131.0"
CHROME = w.CHROME
ANN, NEW = "ann@acme.test", "new@acme.test"
FR_IP, DE_IP, US_IP, UNLISTED_IP, OFFICE_IP = "2.1.2.10", "5.1.4.10", "3.200.1.10", "9.9.9.10", "10.1.2.10"
US_NET = "3.200.1.0/24"
CODE = "/api/portal/auth/login/code"
TOTP_START, TOTP_CONFIRM = "/api/portal/auth/totp/start", "/api/portal/auth/totp/confirm"
NEEDS = ("This sign-in is from outside the countries your organisation trusts. An administrator must approve "
         "it. Your administrators have been told - sign in again once they have approved it.")
OUTSIDE = "Your account was signed in from outside the countries your organisation trusts"
BLOCKED = "A sign-in to your account was stopped: it came from outside the countries your organisation trusts"
BLOCKED_IF_YOU = ("If this was you, an administrator of your organisation must allow sign-ins from there "
                  "first - your administrators have been told. Sign in again once they have allowed it.")
KINDS = ("outside_country", "blocked_country")


@pytest.fixture
def table(monkeypatch):
    monkeypatch.setattr(countries, "_table", None)
    countries.install(parse(SAMPLE.read_text(encoding="ascii").splitlines()))


@pytest.fixture
def clock(monkeypatch):
    now = [NOW]
    monkeypatch.setattr(sessions, "_now", lambda: now[0])
    monkeypatch.setattr(mfa, "_now", lambda: now[0])
    return now


@pytest.fixture
def people(fake_pa, table, clock):
    return {"ann": make_employee(fake_pa, ANN), "new": make_employee(fake_pa, NEW, two_step=False),
            "bob": make_employee(fake_pa, "bob@acme.test")}


def _set(mode, codes=("FR", "DE"), time_zone="Europe/Paris", second=False):
    set_setting(sign_in_countries={"mode": mode, "countries": list(codes), "time_zone": time_zone,
                                   "second_source": second})


def _allow(user_id, scope="any", codes=None, until=NOW + timedelta(days=7), removed=False):
    with dbm.SessionLocal() as db:
        db.add(m.PortalSignInAllowance(user_id=user_id, scope=scope, countries=codes, until=until,
                                       granted_by="boss@acme.test", created_at=NOW,
                                       removed_at=NOW if removed else None))
        db.commit()


def _browser(ip, ua=FIREFOX):
    return TestClient(app, client=(ip, 50000), headers={"user-agent": ua})


def _code_step(ip, email=ANN, code=None, ua=FIREFOX, browser=None):
    """The password, then the code: (the browser, the password step's answer, the code step's)."""
    browser = browser or _browser(ip, ua)
    first = password_step(browser, email)
    assert first.status_code == 200, first.text
    return browser, first, browser.post(CODE, json={"code": code or code_for(secret_of(email))},
                                        headers=step_headers(first))


def _set_up_step(ip, email=NEW):
    browser = _browser(ip)
    first = password_step(browser, email)
    assert first.status_code == 200 and first.json()["next"] == "set_up", first.text
    begun = browser.post(TOTP_START, headers=step_headers(first))
    assert begun.status_code == 200, begun.text
    code = code_for(begun.json()["secret"].replace(" ", ""))
    return browser, first, browser.post(TOTP_CONFIRM, json={"code": code}, headers=step_headers(first))


STEPS = {"code": (_code_step, ANN), "set_up": (_set_up_step, NEW)}


def _step(step, ip):
    run, email = STEPS[step]
    return run(ip, email=email)


def _id(email):
    with dbm.SessionLocal() as db:
        return db.query(m.PortalUser).filter_by(email=email).one().id


def _events(email=ANN):
    with dbm.SessionLocal() as db:
        rows = (db.query(m.PortalSignInEvent).filter_by(user_id=_id(email))
                .order_by(m.PortalSignInEvent.created_at).all())
        return [(r.kind, r.detail, r.listed_at is not None, r.admins_after is not None) for r in rows
                if r.kind in KINDS]


def _trusted(email=ANN):
    with dbm.SessionLocal() as db:
        return [d.trusted_until.astimezone(timezone.utc) if d.trusted_until else None
                for d in db.query(m.PortalDevice).filter_by(user_id=_id(email))]


def _sign_ins(email=ANN):
    with dbm.SessionLocal() as db:
        return [(r.stage, r.revoked_reason) for r in db.query(m.PortalSession).filter_by(subject=_id(email))
                .order_by(m.PortalSession.created_at)]


def _mails(email=ANN):
    assert mailer.wait_until_sent(10)
    return [(x["subject"], x["body"]) for x in (outbox.read(y["id"]) for y in outbox.list_messages())
            if x["to"] == email]


def _headlines(email=ANN):
    return sorted(subject.split("security notice: ", 1)[1] for subject, _ in _mails(email)
                  if "security notice: " in subject)


def _body(headline, email=ANN):
    [body] = [body for subject, body in _mails(email) if subject.endswith(headline)]
    return body


# --- Off, no data: as today --------------------------------------------------------------------------
@pytest.mark.parametrize("step", STEPS)
def test_without_a_copy_of_the_setting_every_sign_in_goes_on_as_today(people, step):
    _, _, r = _step(step, US_IP)
    assert r.status_code == 200, r.text
    assert _events(STEPS[step][1]) == [] and _trusted(STEPS[step][1]) == [None]


@pytest.mark.parametrize("step", STEPS)
@pytest.mark.parametrize("off", ["the setting", "this install"])
def test_a_setting_off_or_this_install_switched_off_goes_on_as_today(people, step, off, monkeypatch):
    if off == "the setting":
        _set("off")
    else:
        _set("block")
        monkeypatch.setattr(settings, "SIGN_IN_COUNTRIES", "off")
    assert _step(step, US_IP)[2].status_code == 200
    assert _events(STEPS[step][1]) == [] and _trusted(STEPS[step][1]) == [None]


def test_without_country_data_the_check_is_skipped(people, monkeypatch):
    _set("block")
    monkeypatch.setattr(countries, "_table", None)
    assert _code_step(US_IP)[2].status_code == 200
    assert _events() == [] and _trusted() == [None]


# --- inside ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("step", STEPS)
@pytest.mark.parametrize("mode", ["alert", "block"])
def test_inside_goes_on_and_trusts_the_device_until_midnight(people, step, mode):
    _set(mode)
    assert _step(step, FR_IP)[2].status_code == 200
    assert _events(STEPS[step][1]) == [] and _trusted(STEPS[step][1]) == [PARIS_MIDNIGHT]


def test_a_private_network_is_inside(people):
    _set("block")
    assert _code_step(OFFICE_IP)[2].status_code == 200
    assert _trusted() == [PARIS_MIDNIGHT]


@pytest.mark.parametrize("now, zone, end", [
    (datetime(2026, 11, 12, 22, 59, tzinfo=timezone.utc), "Europe/Paris", PARIS_MIDNIGHT),
    (datetime(2026, 11, 12, 23, 0, tzinfo=timezone.utc), "Europe/Paris", PARIS_MIDNIGHT + timedelta(days=1)),
    (NOW, "Asia/Amman", datetime(2026, 11, 12, 21, 0, tzinfo=timezone.utc)),
    (NOW, None, datetime(2026, 11, 13, 0, 0, tzinfo=timezone.utc)),                   # none: UTC
    (NOW, "Mars/Olympus_Mons", datetime(2026, 11, 13, 0, 0, tzinfo=timezone.utc)),    # unknown here: UTC
])
def test_the_day_ends_at_midnight_in_the_organisations_time_zone(people, clock, now, zone, end):
    clock[0] = now
    _set("block", time_zone=zone)
    assert _code_step(FR_IP)[2].status_code == 200
    assert _trusted() == [end]


# --- Alert ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("step", STEPS)
def test_alert_lets_it_in_puts_it_on_record_and_tells(people, step):
    _set("alert")
    assert _step(step, US_IP)[2].status_code == 200
    email = STEPS[step][1]
    [(kind, detail, listed, queued)] = _events(email)
    assert (kind, detail, listed, queued) == ("outside_country", {"country": "US", "outside": ["US"],
                                                                   "admins": True}, True, True)
    assert _headlines(email) == [OUTSIDE] and _trusted(email) == [None]
    body = _body(OUTSIDE, email)
    assert "From: United States (US)" in body and "Trusted countries: France (FR) and Germany (DE)" in body
    assert "If this was you, there is nothing to do." in body


def test_alerts_event_names_the_session_it_made(people):
    _set("alert")
    _code_step(US_IP)
    with dbm.SessionLocal() as db:
        event = db.query(m.PortalSignInEvent).filter_by(kind="outside_country").one()
        session = db.query(m.PortalSession).filter_by(subject=_id(ANN), stage=sessions.ACTIVE).one()
    assert (event.session_id, event.ip_prefix, event.ua_family) == (session.id, US_NET, "Firefox on Windows")


def test_an_unknown_country_is_outside(people):
    _set("alert")
    _code_step(UNLISTED_IP)
    [(_, detail, _, _)] = _events()
    assert detail["country"] == "unknown" and detail["outside"] == ["unknown"]
    assert "From: an unknown country" in _body(OUTSIDE)


def test_alert_folds_the_new_device_email(people):
    _set("alert")
    _code_step(FR_IP)                                   # the account's first sign-in: quiet
    _code_step(US_IP, ua=CHROME)                        # another browser, from outside
    assert _headlines() == [OUTSIDE]
    assert "New device: yes - this browser had not signed in to your account before" in _body(OUTSIDE)


def test_alert_tells_once_a_day_per_country(people, clock):
    _set("alert")
    us = _browser(US_IP)                                # one browser: its device cookie kept
    _code_step(US_IP, browser=us)
    _code_step(US_IP, browser=us)
    clock[0] = NOW + timedelta(hours=1)
    _code_step(UNLISTED_IP)                             # another country: told
    assert [(e[0], e[3]) for e in _events()] == [("outside_country", True), ("outside_country", False),
                                                 ("outside_country", True)]
    assert _headlines() == [OUTSIDE, OUTSIDE]
    clock[0] = NOW + timedelta(hours=2)                 # the same country within the day: not told
    _code_step(US_IP, browser=us)
    assert _headlines() == [OUTSIDE, OUTSIDE] and _events()[-1][3] is False
    clock[0] = NOW + timedelta(hours=24, minutes=1)
    _code_step(US_IP, browser=us)
    assert _headlines() == [OUTSIDE] * 3 and _events()[-1][3] is True


# --- Block ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("step", STEPS)
def test_block_refuses_with_a_sentence_that_names_no_country(people, step):
    _set("block")
    browser, _, r = _step(step, US_IP)
    assert (r.status_code, r.json()["code"], r.json()["detail"]) == (403, "needs_approval", NEEDS)
    email = STEPS[step][1]
    assert _sign_ins(email) == [(sessions.PENDING if step == "code" else sessions.ENROL,
                                 sessions.OUTSIDE_COUNTRY)]
    [(kind, detail, listed, queued)] = _events(email)
    assert (kind, detail, listed, queued) == ("blocked_country", {"country": "US", "outside": ["US"],
                                                                   "admins": True}, True, True)
    assert _headlines(email) == [BLOCKED]
    body = _body(BLOCKED, email)
    assert BLOCKED_IF_YOU in body and "From: United States (US)" in body
    assert browser.cookies.get(cookie_name(PENDING_COOKIE)) is None                   # forgotten


def test_a_blocked_sign_in_cannot_use_its_code_again(people):
    _set("block")
    code = code_for(secret_of(ANN))
    _code_step(US_IP, code=code)
    _set("off")
    r = _code_step(FR_IP, code=code)[2]
    assert r.status_code == 401 and r.json()["code"] == "wrong_code"


def test_a_blocked_sign_in_keeps_the_running_session_at_home(people):
    _set("block")
    home = _code_step(FR_IP)[0]
    _code_step(US_IP)
    assert home.get("/api/portal/auth/session").status_code == 200


def test_a_blocked_sign_in_is_not_told_again_as_stopped_part_way(people):
    _set("block")
    _code_step(US_IP)
    with dbm.SessionLocal() as db:
        assert db.query(m.PortalSignInEvent).filter_by(kind="unfinished").count() == 0


def test_a_blocked_set_up_leaves_no_authenticator(people):
    _set("block")
    _set_up_step(US_IP)
    assert secret_of(NEW) is None
    _set("off")
    r = password_step(_browser(FR_IP), NEW)
    assert r.json()["next"] == "set_up"


def test_a_blocked_recovery_code_is_used_up_and_told(people):
    _set("block")
    [code, *_] = recovery_codes_for(_id(ANN))
    assert _code_step(US_IP, code=code)[2].status_code == 403
    stopped = "A recovery code was used up on a sign-in that was stopped"     # FX17 (F4, N434)
    assert _headlines() == sorted([BLOCKED, stopped])
    spent = _body(stopped)
    assert "Recovery codes left: 9" in spent
    assert BLOCKED_IF_YOU in spent and "there is nothing to do" not in spent
    with dbm.SessionLocal() as db:
        [row] = db.query(m.PortalAuditLog).filter_by(action="recovery_code_used").all()
        assert row.detail == {"left": 9, "stopped": True}
    _set("off")
    assert _code_step(FR_IP, code=code)[2].status_code == 401


@pytest.mark.parametrize("password_from, code_from, status", [(FR_IP, US_IP, 403), (US_IP, FR_IP, 200)])
def test_the_network_that_typed_the_code_decides(people, password_from, code_from, status):
    _set("block")
    browser = _browser(password_from)
    first = password_step(browser, ANN)
    second = TestClient(app, client=(code_from, 50000), headers={"user-agent": FIREFOX},
                        cookies=browser.cookies)
    r = second.post(CODE, json={"code": code_for(secret_of(ANN))}, headers=step_headers(first))
    assert r.status_code == status


def test_a_wrong_code_from_outside_is_answered_as_today(people):
    _set("block")
    r = _code_step(US_IP, code="000000")[2]
    assert (r.status_code, r.json()["code"]) == (401, "wrong_code")
    assert _events() == [] and _headlines() == []


def test_block_tells_once_an_hour_per_country(people, clock):
    _set("block")
    _code_step(US_IP)
    _code_step(US_IP)
    assert [e[3] for e in _events()] == [True, False] and _headlines() == [BLOCKED]
    clock[0] = NOW + timedelta(hours=1, minutes=1)
    _code_step(US_IP)
    assert _headlines() == [BLOCKED, BLOCKED] and _events()[-1][3] is True


# --- allowances ---------------------------------------------------------------------------------------
def test_an_allowance_for_any_country_lets_it_in_quietly(people):
    _set("block")
    _allow(_id(ANN))
    assert _code_step(US_IP)[2].status_code == 200
    [(kind, detail, listed, queued)] = _events()
    assert (kind, detail, listed, queued) == ("outside_country", {"country": "US", "outside": ["US"],
                                                                   "allowed": True}, False, False)
    assert _headlines() == [] and _trusted() == [None]


@pytest.mark.parametrize("codes, status", [(["US"], 200), (["US", "JO"], 200), (["JO"], 403)])
def test_a_listed_allowance_covers_its_countries_only(people, codes, status):
    _set("block")
    _allow(_id(ANN), "listed", codes)
    assert _code_step(US_IP)[2].status_code == status


@pytest.mark.parametrize("kw", [{"until": NOW}, {"removed": True}])
def test_an_allowance_ended_or_removed_covers_nothing(people, kw):
    _set("block")
    _allow(_id(ANN), **kw)
    assert _code_step(US_IP)[2].status_code == 403


def test_another_employees_allowance_covers_nothing(people):
    _set("block")
    _allow(people["bob"])
    assert _code_step(US_IP)[2].status_code == 403


def test_an_allowance_under_alert_changes_nothing(people):
    _set("alert")
    _allow(_id(ANN))
    _code_step(US_IP)
    assert [e[0] for e in _events()] == ["outside_country"] and _headlines() == [OUTSIDE]


# --- the administrators hear of it through PhishAwareness (N12) --------------------------------------
def test_the_outbox_says_where_the_network_is(people, monkeypatch):
    fake = _PhishAwareness()
    monkeypatch.setattr(httpx, "request", fake)
    set_setting(pa_base_url="https://pa.example", pa_service_token="svc-token", pa_tenant_id="T1")
    _set("block")
    _code_step(US_IP)
    _set("alert")
    _code_step(UNLISTED_IP)
    assert upkeep.tell_administrators(NOW + timedelta(seconds=1)) == 2
    sent = sorted((c["body"]["kind"], c["body"]["country"], "second" in c["body"]) for c in fake.calls)
    assert sent == [("blocked_country", "US", False), ("outside_country", "unknown", False)]
    assert {c["body"]["email"] for c in fake.calls} == {ANN}


@pytest.mark.parametrize("why, told", [("day", False), ("hour", True), (None, True)])
def test_a_country_alert_its_day_budget_stopped_is_queued_again(people, clock, monkeypatch, why, told):
    """FX2 (the late python review's P1 with S2; N423 (c)): PhishAwareness's day budget of the country
    kinds was spent - the alert is done with, but no administrator heard of it, so its event's `admins`
    mark is taken back and the next sign-in from that country is queued for them again. Throttled within
    the hour - or by an older PhishAwareness that says no why: they heard of it, the mark stays."""
    fake = _PhishAwareness()
    fake.answer = _Answer(200, {"status": "throttled", "admins": 0, **({"why": why} if why else {})})
    monkeypatch.setattr(httpx, "request", fake)
    set_setting(pa_base_url="https://pa.example", pa_service_token="svc-token", pa_tenant_id="T1")
    _set("alert")
    us = _browser(US_IP)                                # one browser: its device cookie kept
    _code_step(US_IP, browser=us)
    assert upkeep.tell_administrators(NOW + timedelta(seconds=1)) == 1
    assert ("admins" in _events()[0][1]) is told
    clock[0] = NOW + timedelta(hours=2)                 # the same country, within Alert's day
    _code_step(US_IP, browser=us)
    assert _events()[-1][3] is (not told)               # queued for the administrators again - or not


def test_the_high_risk_kinds_include_the_country_ones():
    assert {"outside_country", "blocked_country"} <= sign_in_watch.HIGH_RISK
    assert {"outside_country", "blocked_country"} <= set(sign_in_watch.EVENT_KINDS)


def test_the_outbox_names_the_lookups_answer_too(people, monkeypatch):
    fake = _PhishAwareness()
    monkeypatch.setattr(httpx, "request", fake)
    set_setting(pa_base_url="https://pa.example", pa_service_token="svc-token", pa_tenant_id="T1")
    with dbm.SessionLocal() as db:
        db.add(m.PortalSignInEvent(user_id=_id(ANN), kind="outside_country", created_at=NOW, admins_after=NOW,
                                   ip_prefix="2.1.2.0/24", listed_at=NOW,
                                   detail={"country": "FR", "second": "DE", "outside": ["DE"],
                                           "admins": True}))
        db.commit()
    assert upkeep.tell_administrators(NOW + timedelta(seconds=1)) == 1
    [call] = fake.calls
    assert (call["body"]["country"], call["body"]["second"]) == ("FR", "DE")


def test_where_the_network_is_for_the_outbox():
    assert upkeep._where_of("blocked_country", None) == {"country": "unknown"}
    assert upkeep._where_of("outside_country", {"country": "FR", "second": "DE"}) == {"country": "FR",
                                                                                     "second": "DE"}
    assert upkeep._where_of("copied_device", {"country": "FR"}) == {}


def test_a_day_trust_goes_to_a_device_of_this_browser_only(people):
    value, ann, bob = devices.new_value(), _id(ANN), people["bob"]   # (the test DB is one connection)
    with dbm.SessionLocal() as db:
        devices.remember(db, ann, value, family="Firefox on Windows", network=None, now=NOW)
        assert devices.trust(db, ann, value, PARIS_MIDNIGHT, family="Chrome on Windows") is False
        assert devices.trust(db, bob, value, PARIS_MIDNIGHT, family="Firefox on Windows") is False
        assert devices.trust(db, ann, value, PARIS_MIDNIGHT, family="Firefox on Windows") is True
        db.commit()
    assert _trusted() == [PARIS_MIDNIGHT]


def test_no_address_at_all_is_inside_and_trusts_nothing(people, caplog):
    _set("block")
    browser = TestClient(app, client=None, headers={"user-agent": FIREFOX})
    assert _code_step(None, browser=browser)[2].status_code == 200
    assert _events() == [] and _trusted() == [None]
    assert any("no client address" in r.getMessage() for r in caplog.records)
