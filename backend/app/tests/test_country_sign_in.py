"""Alert and Block at the console's sign-in, by the registries' files (Phase 7b,
step 4 item 3: N188-N191, N212; design calls N280 onward). Once the password AND
the code are right, and before the sign-in becomes a session, ONE helper
(routes_auth._countries) decides for login_code and totp_confirm: inside - on,
and the device is trusted until the end of the day; outside with Alert - on, on
record; outside with Block and an allowance - on, on the Security page; outside
with Block and none - refused (403 needs_approval), the code used, the sign-in
ended. The real routes run; only the client's address, the clock and the mail
transport (the dev outbox) are replaced. The country data is the made-up sample
of test_countries.py (2.1.2.0/24 France, 5.1.4.0/24 Germany, 3.200.1.0/24 the
US); nothing is asked outside."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app import countries
from app.accounts import mfa, sessions, sign_in_watch
from app.accounts import trusted_countries as tc
from app.api import routes_auth
from app.api.security import PENDING_COOKIE, cookie_name
from app.config import settings
from app.countries import parse
from app.db import models as m
from app.mail import mailer
from app.main import app
from app.tests.accounts import (
    LOGIN_CODE,
    TOTP_CONFIRM,
    TOTP_START,
    code_for,
    make_user,
    password_step,
    recovery_codes_for,
    sent_mail,
    step_headers,
)

K = m.SignInEventKind
SAMPLE = Path(__file__).parent / "fixtures" / "delegated-sample.txt"
FR, US, UNLISTED, OFFICE = "2.1.2.9", "3.200.1.7", "9.9.9.9", "10.1.2.3"
NOW = datetime(2026, 11, 12, 10, 0, tzinfo=timezone.utc)         # two days after the sample's date
PARIS_MIDNIGHT = datetime(2026, 11, 12, 23, 0, tzinfo=timezone.utc)
FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:131.0) Gecko/20100101 Firefox/131.0"
NEEDS = ("This sign-in is from outside the countries your organisation trusts. An administrator must approve "
         "it. Your administrators have been told - sign in again once they have approved it.")


@pytest.fixture
def table(monkeypatch):
    monkeypatch.setattr(countries, "_table", None)
    countries.install(parse(SAMPLE.read_text(encoding="ascii").splitlines()))


@pytest.fixture
def clock(monkeypatch):
    now = [NOW]
    monkeypatch.setattr(sessions, "_now", lambda: now[0])
    return now


@pytest.fixture
def org(fresh_db, dev_mail, table, clock):
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Northwind")
        s.add(tenant)
        s.commit()
        tid = tenant.id
    return {"tid": tid, "boss": make_user(tid, "org_admin", email="boss@northwind.test"),
            "boss2": make_user(tid, "org_admin", email="boss2@northwind.test"),
            "root": make_user(None, "super_admin", email="root@example.test"),
            "amy": make_user(tid, "operator", email="amy@northwind.test"),
            "new": make_user(tid, "operator", email="new@northwind.test", two_step=False)}


def _set(tid, mode, countries_=("FR", "DE"), time_zone="Europe/Paris"):
    with base.SessionLocal() as s:
        s.merge(m.SignInCountries(tenant_id=tid, mode=m.CountryMode(mode), countries=list(countries_),
                                  time_zone=time_zone))
        s.commit()


def _allow(user, scope="any", countries_=None, until=NOW + timedelta(days=7), removed=False):
    with base.SessionLocal() as s:
        s.add(m.SignInAllowance(user_id=user["id"], scope=m.AllowanceScope(scope), countries=countries_,
                                until=until, granted_by="boss@northwind.test", created_at=NOW,
                                removed_at=NOW if removed else None))
        s.commit()


def _browser(ip):
    return TestClient(app, client=(ip, 50000), headers={"User-Agent": FIREFOX})


def _code_step(user, ip, code=None):
    """The password, then the code: (the browser, the password step's answer, the code step's)."""
    browser = _browser(ip)
    first = password_step(browser, user["email"], user["password"])
    assert first.status_code == 200, first.text
    code = code or code_for(user["totp_secret"])
    return browser, first, browser.post(LOGIN_CODE, json={"code": code}, headers=step_headers(first))


def _set_up_step(user, ip):
    """The password, then setting two-step sign-in up."""
    browser = _browser(ip)
    first = password_step(browser, user["email"], user["password"])
    assert first.status_code == 200 and first.json()["next"] == "set_up", first.text
    begun = browser.post(TOTP_START, headers=step_headers(first))
    assert begun.status_code == 200, begun.text
    code = code_for(begun.json()["secret"].replace(" ", ""))
    return browser, first, browser.post(TOTP_CONFIRM, json={"code": code}, headers=step_headers(first))


STEPS = {"code": _code_step, "set_up": _set_up_step}
WHO = {"code": "amy", "set_up": "new"}


def _events(user):
    with base.SessionLocal() as s:
        rows = s.query(m.SignInEvent).filter_by(user_id=user["id"]).order_by(m.SignInEvent.created_at).all()
        return [(r.kind, r.detail, r.listed_at is not None) for r in rows
                if r.kind in (K.outside_country, K.blocked_country)]


def _trusted(user):
    with base.SessionLocal() as s:
        return [d.trusted_until.astimezone(timezone.utc) if d.trusted_until else None
                for d in s.query(m.Device).filter_by(user_id=user["id"])]


def _mail(to=None):
    assert mailer.wait_until_sent()
    return sent_mail(to)


def _sign_ins(user):
    with base.SessionLocal() as s:
        return [(r.stage.value, r.revoked_reason) for r in
                s.query(m.AuthSession).filter_by(user_id=user["id"]).order_by(m.AuthSession.created_at)]


# --- Off, no organisation, no data: as today -------------------------------------------------------
@pytest.mark.parametrize("step", STEPS)
def test_without_a_setting_every_sign_in_goes_on_as_today(org, step):
    who = org[WHO[step]]
    _, _, done = STEPS[step](who, US)
    assert done.status_code == 200, done.text
    assert _events(who) == [] and _trusted(who) == [None]


@pytest.mark.parametrize("step", STEPS)
def test_a_setting_saved_off_goes_on_as_today(org, step):
    _set(org["tid"], "off", ())
    who = org[WHO[step]]
    assert STEPS[step](who, US)[2].status_code == 200
    assert _events(who) == [] and _trusted(who) == [None]


@pytest.mark.parametrize("step", STEPS)
def test_the_install_switch_off_goes_on_as_today(org, step, monkeypatch):
    _set(org["tid"], "block")
    monkeypatch.setattr(settings, "SIGN_IN_COUNTRIES", "off")
    who = org[WHO[step]]
    assert STEPS[step](who, US)[2].status_code == 200
    assert _events(who) == [] and _trusted(who) == [None]


def test_the_super_administrator_is_never_checked(org):
    _set(org["tid"], "block")
    assert _code_step(org["root"], US)[2].status_code == 200
    assert _events(org["root"]) == [] and _trusted(org["root"]) == [None]


@pytest.mark.parametrize("step", STEPS)
def test_without_country_data_the_check_is_skipped(org, step, monkeypatch):
    _set(org["tid"], "block")
    monkeypatch.setattr(countries, "_table", None)
    who = org[WHO[step]]
    assert STEPS[step](who, US)[2].status_code == 200
    assert _events(who) == [] and _trusted(who) == [None]
    assert _mail(who["email"]) == []


# --- inside: on, and the device trusted until the end of the day (N188) --------------------------------
@pytest.mark.parametrize("step", STEPS)
@pytest.mark.parametrize("mode", ["alert", "block"])
def test_inside_goes_on_and_trusts_the_device_until_midnight(org, step, mode):
    _set(org["tid"], mode)
    who = org[WHO[step]]
    assert STEPS[step](who, FR)[2].status_code == 200
    assert _events(who) == [] and _trusted(who) == [PARIS_MIDNIGHT]


def test_a_private_network_is_inside(org):
    _set(org["tid"], "block")
    assert _code_step(org["amy"], OFFICE)[2].status_code == 200
    assert _trusted(org["amy"]) == [PARIS_MIDNIGHT]


def test_no_address_trusts_nothing(org):
    _set(org["tid"], "block")
    browser = TestClient(app)                                # "testclient": no network
    first = password_step(browser, org["amy"]["email"], org["amy"]["password"])
    done = browser.post(LOGIN_CODE, json={"code": code_for(org["amy"]["totp_secret"])},
                        headers=step_headers(first))
    assert done.status_code == 200
    assert _events(org["amy"]) == [] and _trusted(org["amy"]) == [None]


@pytest.mark.parametrize("now, end", [
    (datetime(2026, 11, 12, 22, 59, tzinfo=timezone.utc), datetime(2026, 11, 12, 23, 0, tzinfo=timezone.utc)),
    (datetime(2026, 11, 12, 23, 0, tzinfo=timezone.utc), datetime(2026, 11, 13, 23, 0, tzinfo=timezone.utc)),
    (datetime(2026, 11, 12, 23, 30, tzinfo=timezone.utc), datetime(2026, 11, 13, 23, 0, tzinfo=timezone.utc)),
])
def test_the_day_ends_at_midnight_in_the_organisations_time_zone(org, clock, now, end):
    _set(org["tid"], "alert")
    clock[0] = now
    assert _code_step(org["amy"], FR)[2].status_code == 200
    assert _trusted(org["amy"]) == [end]


def test_the_organisations_own_time_zone_is_used(org):
    _set(org["tid"], "alert", time_zone="Asia/Tokyo")
    assert _code_step(org["amy"], FR)[2].status_code == 200
    assert _trusted(org["amy"]) == [datetime(2026, 11, 12, 15, 0, tzinfo=timezone.utc)]


# --- outside with Alert: on, and on record (N189) ----------------------------------------------------
@pytest.mark.parametrize("step", STEPS)
def test_alert_lets_it_in_and_puts_it_on_record(org, step):
    _set(org["tid"], "alert")
    who = org[WHO[step]]
    done = STEPS[step](who, US)[2]
    assert done.status_code == 200, done.text
    assert _events(who) == [(K.outside_country, {"country": "US", "outside": ["US"], "admins": True}, True)]
    assert _trusted(who) == [None]                           # no day trust abroad
    assert [x["subject"] for x in _mail(who["email"])] == [
        "PhishAwareness security notice: " + sign_in_watch.OUTSIDE]
    assert len(_mail("boss@northwind.test")) == 1


def test_alerts_event_names_the_session_it_made(org):
    _set(org["tid"], "alert")
    _code_step(org["amy"], US)
    with base.SessionLocal() as s:
        event = s.query(m.SignInEvent).filter_by(kind=K.outside_country).one()
        session = s.get(m.AuthSession, event.session_id)
        assert session.stage == m.SessionStage.active and session.ip_prefix == "3.200.1.0/24"


def test_an_unknown_country_is_outside(org):
    _set(org["tid"], "alert")
    assert _code_step(org["amy"], UNLISTED)[2].status_code == 200
    assert _events(org["amy"])[0][1]["country"] == "unknown"


def test_alert_folds_the_new_device_email(org):
    _set(org["tid"], "alert")
    _code_step(org["amy"], FR)                               # the first sign-in: quiet
    _code_step(org["amy"], US)                               # a new browser (no cookie kept) abroad
    mails = _mail("amy@northwind.test")
    assert [x["subject"] for x in mails] == ["PhishAwareness security notice: " + sign_in_watch.OUTSIDE]
    assert "New device: yes" in mails[0]["body"]


# --- outside with Block (N190) -------------------------------------------------------------------
@pytest.mark.parametrize("step", STEPS)
def test_block_refuses_with_the_sentence(org, step):
    _set(org["tid"], "block")
    who = org[WHO[step]]
    _, _, done = STEPS[step](who, US)
    assert (done.status_code, done.json()) == (403, {"detail": NEEDS, "code": "needs_approval"})
    assert routes_auth.NEEDS_APPROVAL == NEEDS
    for trusted in ("France", "FR", "Germany", "DE"):         # S1: whoever typed the code learns no country
        assert trusted not in done.text
    assert _sign_ins(who) == [("pending" if step == "code" else "enrol", sessions.OUTSIDE_COUNTRY)]
    assert _events(who) == [(K.blocked_country, {"country": "US", "outside": ["US"], "admins": True}, True)]
    assert [x["subject"] for x in _mail(who["email"])] == [
        "PhishAwareness security notice: " + sign_in_watch.BLOCKED]
    assert sorted(x["to"] for x in _mail() if x["to"] != who["email"]) == [
        "boss2@northwind.test", "boss@northwind.test"]


@pytest.mark.parametrize("step", STEPS)
def test_a_blocked_sign_in_forgets_its_cookies_and_is_over(org, step):
    _set(org["tid"], "block")
    browser, first, done = STEPS[step](org[WHO[step]], US)
    pending = cookie_name(PENDING_COOKIE) + "="
    cleared = [c for c in done.headers.get_list("set-cookie") if c.startswith(pending)]
    assert cleared and "Max-Age=0" in cleared[0]
    again = browser.get("/api/v1/auth/login/state", headers=step_headers(first))
    assert again.status_code == 401 and again.json()["code"] == "start_again"


def test_the_code_of_a_blocked_sign_in_cannot_be_used_again(org):
    _set(org["tid"], "block")
    code = code_for(org["amy"]["totp_secret"])
    assert _code_step(org["amy"], US, code)[2].status_code == 403
    _set(org["tid"], "off", ())
    again = _code_step(org["amy"], FR, code)[2]
    assert again.status_code == 401 and again.json()["code"] == "wrong_code"


def test_a_blocked_sign_in_keeps_the_owners_running_session(org):
    _set(org["tid"], "block")
    home, _, done = _code_step(org["amy"], FR)
    assert done.status_code == 200
    assert _code_step(org["amy"], US)[2].status_code == 403
    assert home.get("/api/v1/auth/session").status_code == 200
    assert [r for r in _sign_ins(org["amy"]) if r[0] == "active"] == [("active", None)]


def test_a_blocked_sign_in_is_not_told_again_as_stopped_part_way(org):
    _set(org["tid"], "block")
    _code_step(org["amy"], US)
    with base.SessionLocal() as s:
        assert s.query(m.SignInEvent).filter_by(user_id=org["amy"]["id"], kind=K.unfinished).count() == 0


def test_a_blocked_set_up_does_not_set_two_step_up(org):
    _set(org["tid"], "block")
    assert _set_up_step(org["new"], US)[2].status_code == 403
    with base.SessionLocal() as s:
        assert not mfa.is_set_up(s, org["new"]["id"])
        assert s.query(m.RecoveryCode).filter_by(user_id=org["new"]["id"]).count() == 0
        assert s.query(m.AuditLog).filter_by(action="two_step_set_up").count() == 0
    _set(org["tid"], "off", ())
    assert _set_up_step(org["new"], FR)[2].status_code == 200     # set up again, from home


def test_a_blocked_recovery_code_is_used_up_and_told(org):
    _set(org["tid"], "block")
    codes = recovery_codes_for(org["amy"])
    assert _code_step(org["amy"], US, codes[0])[2].status_code == 403
    with base.SessionLocal() as s:
        assert mfa.recovery_codes_left(s, org["amy"]["id"]) == 9
    mails = _mail("amy@northwind.test")
    assert sorted(x["subject"] for x in mails) == sorted([      # FX17 (F4, N434): words of its own
        "PhishAwareness security notice: " + sign_in_watch.BLOCKED,
        "PhishAwareness security notice: A recovery code was used up on a sign-in that was stopped"])
    spent = [x["body"] for x in mails if x["subject"].endswith("on a sign-in that was stopped")][0]
    assert ("Tried to sign in to: the console\nBrowser: Firefox on Windows\nNetwork: 3[.]200[.]1[.]0/24\n"
            "Recovery codes left: 9\n") in spent
    assert sign_in_watch.BLOCKED_IF_YOU in spent and "there is nothing to do" not in spent
    with base.SessionLocal() as s:
        [row] = s.query(m.AuditLog).filter_by(action="recovery_code_used").all()
        assert row.detail == {"app": "console", "left": 9, "stopped": True}


@pytest.mark.parametrize("password_from, code_from, status", [(FR, US, 403), (US, FR, 200)])
def test_the_network_that_typed_the_code_decides(org, password_from, code_from, status):
    _set(org["tid"], "block")
    first = password_step(_browser(password_from), org["amy"]["email"], org["amy"]["password"])
    done = _browser(code_from).post(LOGIN_CODE, json={"code": code_for(org["amy"]["totp_secret"])},
                                    headers=step_headers(first))
    assert done.status_code == status, done.text


def test_a_blocked_sign_in_is_recorded_with_the_browser_and_network_that_typed_the_code(org):
    _set(org["tid"], "block")
    _code_step(org["amy"], US)
    with base.SessionLocal() as s:
        event = s.query(m.SignInEvent).filter_by(kind=K.blocked_country).one()
        assert (event.ua_family, event.ip_prefix) == ("Firefox on Windows", "3.200.1.0/24")
        sign_in = s.query(m.AuthSession).filter_by(user_id=org["amy"]["id"]).one()
        assert event.session_id == sign_in.id and sign_in.revoked_reason == sessions.OUTSIDE_COUNTRY
    assert "Browser: Firefox on Windows\n" in _mail("amy@northwind.test")[0]["body"]


def test_a_wrong_code_from_outside_is_answered_as_today(org):
    _set(org["tid"], "block")
    _, _, done = _code_step(org["amy"], US, "000000")
    assert done.status_code == 401 and done.json()["code"] == "wrong_code"
    assert _events(org["amy"]) == []


# --- outside with Block and an allowance (N212) ---------------------------------------------------
@pytest.mark.parametrize("step", STEPS)
def test_an_allowance_for_any_country_lets_it_in_quietly(org, step):
    _set(org["tid"], "block")
    who = org[WHO[step]]
    _allow(who)
    assert STEPS[step](who, US)[2].status_code == 200
    assert _events(who) == [(K.outside_country, {"country": "US", "outside": ["US"], "allowed": True}, False)]
    assert _mail() == [] and _trusted(who) == [None]


@pytest.mark.parametrize("countries_, status", [(["US"], 200), (["US", "JP"], 200), (["JP"], 403), ([], 403)])
def test_a_listed_allowance_covers_its_countries_only(org, countries_, status):
    _set(org["tid"], "block")
    _allow(org["amy"], "listed", countries_)
    assert _code_step(org["amy"], US)[2].status_code == status


@pytest.mark.parametrize("kw", [{"until": NOW - timedelta(seconds=1)}, {"until": NOW}, {"removed": True}])
def test_an_allowance_ended_or_removed_covers_nothing(org, kw):
    _set(org["tid"], "block")
    _allow(org["amy"], **kw)
    assert _code_step(org["amy"], US)[2].status_code == 403


def test_another_persons_allowance_covers_nothing(org):
    _set(org["tid"], "block")
    _allow(org["boss"])
    assert _code_step(org["amy"], US)[2].status_code == 403


@pytest.mark.parametrize("countries_, covered", [(["US"], False), (["JP"], False), (["US", "JP"], True),
                                                (["JP", "US", "FR"], True)])
def test_a_listed_allowance_must_hold_every_country_that_was_outside(org, countries_, covered):
    _allow(org["amy"], "listed", countries_)
    with base.SessionLocal() as s:
        assert tc.covered(s, org["amy"]["id"], ("US", "JP"), NOW) is covered


def test_one_of_several_allowances_is_enough(org):
    _set(org["tid"], "block")
    _allow(org["amy"], "listed", ["JP"])
    _allow(org["amy"], "listed", ["US"])
    assert _code_step(org["amy"], US)[2].status_code == 200


def test_an_allowance_under_alert_changes_nothing(org):
    _set(org["tid"], "alert")
    _allow(org["amy"])
    assert _code_step(org["amy"], US)[2].status_code == 200
    assert _events(org["amy"])[0][2] is True                    # listed, mailed
