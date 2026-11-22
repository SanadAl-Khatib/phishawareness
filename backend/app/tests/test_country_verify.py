"""Alert and Block at the portal administrators' sign-in, /verify (Phase 7b,
step 4 item 4: N193; design calls N288 onward). The same helper as the
console's (routes_auth._countries), once the password and the code are right
and before the session is issued. The network judged: the forwarded one when
the organisation's portal token proves it; else the CALLER's own address -
while the session, the events and the alerts still record no network (N124).
Only the client's address, the clock and the mail transport are replaced; the
country data is the made-up sample (2.1.2.0/24 France, 3.200.1.0/24 the US)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app import countries
from app.accounts import devices, sessions, sign_in_watch
from app.countries import parse
from app.db import models as m
from app.mail import mailer
from app.main import app
from app.tests.accounts import code_for, make_user, recovery_codes_for, sent_mail

K = m.SignInEventKind
VERIFY = "/api/v1/auth/verify"
SAMPLE = Path(__file__).parent / "fixtures" / "delegated-sample.txt"
FR, US, OFFICE = "2.1.2.9", "3.200.1.7", "10.1.2.3"
NOW = datetime(2026, 11, 12, 10, 0, tzinfo=timezone.utc)
PARIS_MIDNIGHT = datetime(2026, 11, 12, 23, 0, tzinfo=timezone.utc)
TOKEN = "portal-service-token-0123456789abcdef"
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
        tenant = m.Tenant(name="Northwind", portal_service_token=TOKEN)
        s.add(tenant)
        s.commit()
        tid = tenant.id
    return {"tid": tid, "boss": make_user(tid, "org_admin", email="boss@northwind.test"),
            "boss2": make_user(tid, "org_admin", email="boss2@northwind.test"),
            "root": make_user(None, "super_admin", email="root@example.test"),
            "amy": make_user(tid, "operator", email="amy@northwind.test")}


def _set(tid, mode, countries_=("FR", "DE")):
    with base.SessionLocal() as s:
        s.merge(m.SignInCountries(tenant_id=tid, mode=m.CountryMode(mode), countries=list(countries_),
                                  time_zone="Europe/Paris"))
        s.commit()


def _allow(user):
    with base.SessionLocal() as s:
        s.add(m.SignInAllowance(user_id=user["id"], scope=m.AllowanceScope.any, until=NOW + timedelta(days=7),
                                granted_by="boss@northwind.test", created_at=NOW))
        s.commit()


def _verify(user, *, caller="10.0.0.5", forwarded=None, token=TOKEN, device="", code=None):
    """The portal SERVER at `caller` calls /verify; `forwarded`: the admin's address it forwards
    (with `token` - the organisation's own proves it)."""
    headers = {"User-Agent": "portal/1"}
    if forwarded is not None:
        headers.update({"X-Portal-Token": token, "X-Portal-Tenant": user["tid"],
                        "X-Portal-Client-IP": forwarded, "X-Portal-Client-UA": FIREFOX,
                        "X-Portal-Client-Device": device})
    form = {"username": user["email"], "password": user["password"],
            "code": code or code_for(user["totp_secret"])}
    return TestClient(app, client=(caller, 50000)).post(VERIFY, data=form, headers=headers)


def _who(org, name):
    return {**org[name], "tid": org["tid"]}


def _events(user):
    with base.SessionLocal() as s:
        return [(r.kind, r.app, r.ip_prefix, r.detail, r.listed_at is not None)
                for r in s.query(m.SignInEvent).filter_by(user_id=user["id"])
                if r.kind in (K.outside_country, K.blocked_country)]


def _portal_sessions(user):
    with base.SessionLocal() as s:
        return [(r.ip_prefix, r.revoked_reason) for r in
                s.query(m.AuthSession).filter_by(user_id=user["id"], app=m.SessionApp.portal_admin)]


def _mail(to=None):
    assert mailer.wait_until_sent()
    return sent_mail(to)


# --- as today -----------------------------------------------------------------------------------
def test_without_a_setting_it_goes_on_as_today(org):
    amy = _who(org, "amy")
    assert _verify(amy, forwarded=US).status_code == 200
    assert _events(amy) == []


def test_without_country_data_it_goes_on_as_today(org, monkeypatch):
    _set(org["tid"], "block")
    monkeypatch.setattr(countries, "_table", None)
    amy = _who(org, "amy")
    assert _verify(amy, forwarded=US).status_code == 200
    assert _events(amy) == []


def test_the_super_administrator_is_never_checked(org):
    _set(org["tid"], "block")
    root = _who(org, "root")
    assert _verify(root, forwarded=US).status_code == 200


def test_a_wrong_code_is_answered_as_today(org):
    _set(org["tid"], "block")
    amy = _who(org, "amy")
    r = _verify(amy, forwarded=US, code="000000")
    assert (r.status_code, r.json()["detail"]) == (401, "incorrect email, password or code")
    assert _events(amy) == []


# --- the forwarded network, proved ---------------------------------------------------------------
def test_block_refuses_a_forwarded_network_outside(org):
    _set(org["tid"], "block")
    amy = _who(org, "amy")
    r = _verify(amy, forwarded=US)
    assert (r.status_code, r.json()) == (403, {"detail": NEEDS, "code": "needs_approval"})
    assert _portal_sessions(amy) == []                                 # no session issued
    assert _events(amy) == [(K.blocked_country, m.SessionApp.portal_admin, "3.200.1.0/24",
                             {"country": "US", "outside": ["US"], "admins": True}, True)]
    owner = _mail("amy@northwind.test")
    assert [x["subject"] for x in owner] == ["PhishAwareness security notice: " + sign_in_watch.BLOCKED]
    assert "Signing in to: the portal's admin pages\n" in owner[0]["body"]
    assert "Browser: Firefox on Windows\n" in owner[0]["body"]
    assert len(_mail("boss@northwind.test")) == 1


def test_alert_lets_a_forwarded_network_outside_in_and_puts_it_on_record(org):
    _set(org["tid"], "alert")
    amy = _who(org, "amy")
    assert _verify(amy, forwarded=US).status_code == 200
    assert _portal_sessions(amy) == [("3.200.1.0/24", None)]
    assert _events(amy) == [(K.outside_country, m.SessionApp.portal_admin, "3.200.1.0/24",
                             {"country": "US", "outside": ["US"], "admins": True}, True)]


def test_an_allowance_lets_it_in_quietly(org):
    _set(org["tid"], "block")
    amy = _who(org, "amy")
    _allow(amy)
    assert _verify(amy, forwarded=US).status_code == 200
    assert _events(amy)[0][3] == {"country": "US", "outside": ["US"], "allowed": True}


def test_inside_trusts_the_forwarded_device_until_midnight(org):
    _set(org["tid"], "block")
    amy = _who(org, "amy")
    r = _verify(amy, forwarded=FR)
    assert r.status_code == 200
    with base.SessionLocal() as s:
        row = devices.find(s, amy["id"], m.SessionApp.portal_admin, r.json()["device"])
        assert row.trusted_until.astimezone(timezone.utc) == PARIS_MIDNIGHT


def test_a_forwarded_network_inside_passes_whatever_the_callers(org):
    _set(org["tid"], "block")
    amy = _who(org, "amy")
    assert _verify(amy, caller=US, forwarded=FR).status_code == 200


# --- not proved: the caller's own address is judged (N193), no network recorded (N124) -----------------
@pytest.mark.parametrize("token", [None, "wrong-token-0123456789abcdef0123"])
def test_unproved_the_callers_own_address_is_judged(org, token):
    _set(org["tid"], "block")
    amy = _who(org, "amy")
    r = _verify(amy, caller=US, forwarded=FR if token else None, token=token or TOKEN)
    assert (r.status_code, r.json()["code"]) == (403, "needs_approval")
    assert _events(amy) == [(K.blocked_country, m.SessionApp.portal_admin, None,
                             {"country": "US", "outside": ["US"], "admins": True}, True)]
    body = _mail("amy@northwind.test")[0]["body"]
    assert "Network: unknown\n" in body and "3[.]200" not in body


def test_unproved_from_a_caller_inside_it_goes_on_with_no_network(org):
    _set(org["tid"], "block")
    amy = _who(org, "amy")
    assert _verify(amy, caller=OFFICE).status_code == 200
    assert _portal_sessions(amy) == [(None, None)]
    assert _events(amy) == []


def test_unproved_under_alert_the_event_records_no_network(org):
    _set(org["tid"], "alert")
    amy = _who(org, "amy")
    assert _verify(amy, caller=US).status_code == 200
    assert _portal_sessions(amy) == [(None, None)]
    assert _events(amy) == [(K.outside_country, m.SessionApp.portal_admin, None,
                             {"country": "US", "outside": ["US"], "admins": True}, True)]


def test_a_blocked_recovery_code_is_used_up_and_told(org):
    _set(org["tid"], "block")
    amy = _who(org, "amy")
    codes = recovery_codes_for(amy)
    assert _verify(amy, forwarded=US, code=codes[0]).status_code == 403
    assert _verify(amy, forwarded=FR, code=codes[0]).status_code == 401      # used up
    spent = [x["body"] for x in _mail("amy@northwind.test")      # FX17 (F4, N434): words of its own
             if x["subject"].endswith("A recovery code was used up on a sign-in that was stopped")]
    assert len(spent) == 1
    assert ("Tried to sign in to: the portal's admin pages\nBrowser: Firefox on Windows\n"
            "Network: 3[.]200[.]1[.]0/24\n") in spent[0]
    assert sign_in_watch.BLOCKED_IF_YOU in spent[0] and "there is nothing to do" not in spent[0]
    with base.SessionLocal() as s:
        [row] = s.query(m.AuditLog).filter_by(action="recovery_code_used").all()
        assert row.detail == {"app": "portal_admin", "left": 9, "stopped": True}


# --- every blocked sign-in is on record (step 4 review, item 0 of step 5) ---------------------------------
def _blocked_mail(to):
    return [x for x in _mail(to) if x["subject"].endswith(sign_in_watch.BLOCKED)
            or x["subject"].endswith(sign_in_watch.BLOCKED_ADMIN)]


@pytest.mark.parametrize("how", ["proved", "no_token", "wrong_token"])
def test_every_blocked_sign_in_is_put_on_record(org, clock, how):
    """/verify has no unfinished sign-in, so its event has no session: the once-check (two writers of ONE
    session) must not make a later attempt from the same network - or, unproved, from any - unrecorded and
    untold, while its 403 says "Your administrators have been told"."""
    _set(org["tid"], "block")
    amy = _who(org, "amy")

    def attempt():
        if how == "proved":
            return _verify(amy, forwarded=US)
        return _verify(amy, caller=US, forwarded=FR if how == "wrong_token" else None,
                       token="wrong-token-0123456789abcdef0123" if how == "wrong_token" else TOKEN)

    assert attempt().json()["code"] == "needs_approval"
    clock[0] += timedelta(minutes=5)
    assert attempt().json()["code"] == "needs_approval"
    assert [e[0] for e in _events(amy)] == [K.blocked_country, K.blocked_country]
    assert len(_blocked_mail("amy@northwind.test")) == 1          # the second: on record, inside the hour
    assert len(_blocked_mail("boss@northwind.test")) == 1
    clock[0] += sign_in_watch.BLOCKED_EVERY + timedelta(minutes=2)
    assert attempt().json()["code"] == "needs_approval"
    assert [e[0] for e in _events(amy)] == [K.blocked_country] * 3
    assert len(_blocked_mail("amy@northwind.test")) == 2          # past the hour: told again
    assert len(_blocked_mail("boss@northwind.test")) == 2
