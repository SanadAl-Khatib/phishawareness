""""Allow until" on a blocked entry of "To review" (Phase 7b, step 6 item 1:
N191, N212, N213; design calls N329 onward).

An administrator who may act on an account's entry (the list's own rule) can
let that person sign in from outside the trusted countries until a date of
the organisation's own days (today to today + 30): "these" countries (the
entry's own `outside`), "chosen" ones (1 to 30 codes), or "any" - which needs
the administrator's own code. One transaction: the allowance, the entry
marked reviewed, the record; the emails after it - the owner always, the
other administrators when the allowance is wider than the entry. Nobody
approves themselves. Only the client's address, the clock and the mail
transport are replaced; the country data is the made-up sample (2.x France,
3.x the US, 1.0.16.x Japan)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app import countries
from app.accounts import sessions, sign_in_watch
from app.api import routes_review
from app.countries import parse
from app.db import models as m
from app.main import app
from app.tests.accounts import LOGIN_CODE, code_for, login, make_user, password_step, sent_mail, step_headers
from app.tests.test_country_verify import SAMPLE
from app.tests.test_session_networks import _from

K = m.SignInEventKind
FR, US, TOKYO = "2.1.2.9", "3.200.1.7", "1.0.17.3"
NOW = datetime(2026, 11, 12, 10, 0, tzinfo=timezone.utc)       # 11:00 in Paris
TODAY = date(2026, 11, 12)
FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:131.0) Gecko/20100101 Firefox/131.0"
NOTICE, ALERT = "PhishAwareness security notice: ", "PhishAwareness security alert: "


@pytest.fixture
def org(fresh_db, dev_mail, monkeypatch):
    monkeypatch.setattr(countries, "_table", None)
    countries.install(parse(SAMPLE.read_text(encoding="ascii").splitlines()))
    monkeypatch.setattr(sessions, "_now", lambda: NOW)
    with base.SessionLocal() as s:
        mine, other = m.Tenant(name="Northwind"), m.Tenant(name="Southwind")
        s.add_all([mine, other])
        s.commit()
        tid, other_id = mine.id, other.id
    with base.SessionLocal() as s:
        s.add(m.SignInCountries(tenant_id=tid, mode=m.CountryMode.block, countries=["FR", "DE"],
                                time_zone="Europe/Paris"))
        s.commit()
    return {"tid": tid, "boss": make_user(tid, "org_admin", email="boss@northwind.test"),
            "boss2": make_user(tid, "org_admin", email="boss2@northwind.test"),
            "root": make_user(None, "super_admin", email="root@example.test"),
            "amy": make_user(tid, "operator", email="amy@northwind.test"),
            "elsewhere": make_user(other_id, "org_admin", email="boss@southwind.test")}


def _browser(ip):
    return TestClient(app, client=(ip, 50000), headers={"User-Agent": FIREFOX})


def _sign_in(user, ip):
    browser = _browser(ip)
    first = password_step(browser, user["email"], user["password"])
    assert first.status_code == 200, first.text
    return browser, browser.post(LOGIN_CODE, json={"code": code_for(user["totp_secret"])},
                                 headers=step_headers(first))


def _blocked(user, ip=US):
    """A sign-in of `user` stopped by Block: the id of its "To review" entry."""
    _, done = _sign_in(user, ip)
    assert (done.status_code, done.json()["code"]) == (403, "needs_approval")
    with base.SessionLocal() as s:
        return s.query(m.SignInEvent).filter_by(user_id=user["id"], kind=K.blocked_country) \
            .order_by(m.SignInEvent.created_at.desc()).first().id


def _allow(admin, entry, ip=FR, fresh_code=False, **body):
    """`fresh_code`: the administrator's code now - taken after the sign-in's own."""
    client = _browser(ip)
    auth = {"Authorization": f"Bearer {login(client, admin)}"}
    if fresh_code:
        body["code"] = code_for(admin["totp_secret"])
    until = str(TODAY + timedelta(days=7))
    return client.post(f"/api/v1/review/{entry}/allow", json={"until": until, **body}, headers=auth)


def _allowances(user):
    with base.SessionLocal() as s:
        return [(a.scope.value, a.countries, a.until.astimezone(timezone.utc), a.granted_by, a.event_id)
                for a in s.query(m.SignInAllowance).filter_by(user_id=user["id"])]


def _entry(entry):
    with base.SessionLocal() as s:
        row = s.get(m.SignInEvent, entry)
        return row.reviewed_by, row.review_note


def _audit():
    with base.SessionLocal() as s:
        return [(a.actor, a.detail) for a in s.query(m.AuditLog).filter_by(action="sign_in_allowed")]


def _bodies(to):
    from app.mail import mailer
    assert mailer.wait_until_sent()
    return [(x["subject"], x["body"]) for x in sent_mail(to)]


END_OF_19TH = datetime(2026, 11, 19, 23, 0, tzinfo=timezone.utc)      # midnight in Paris


# --- "these countries only" ----------------------------------------------------------------------------
def test_these_countries_lets_the_next_sign_in_and_a_running_session_through(org):
    amy = org["amy"]
    entry = _blocked(amy)
    r = _allow(org["boss"], entry, scope="these", note="on a trip to Boston")
    assert r.status_code == 200, r.text
    assert r.json()["allowance"]["scope"] == "listed" and r.json()["allowance"]["countries"] == ["US"]
    assert _allowances(amy) == [("listed", ["US"], END_OF_19TH, "boss@northwind.test", entry)]
    assert _entry(entry) == ("boss@northwind.test", "on a trip to Boston")              # reviewed, as by hand
    assert _audit() == [("boss@northwind.test", {"account": "amy@northwind.test", "scope": "listed",
                                                 "countries": ["US"], "until": "2026-11-19", "note": True})]
    [(subject, body)] = [x for x in _bodies("amy@northwind.test") if routes_review.ALLOWED in x[0]]
    assert subject == NOTICE + routes_review.ALLOWED
    assert "Allowed: from United States (US) until the end of 19 November 2026\n" in body
    assert "Allowed by: boss@northwind[.]test\n" in body                               # facts are defanged
    assert [s for s, _ in _bodies("boss2@northwind.test") if routes_review.WIDER_ADMIN in s] == []
    _, done = _sign_in(amy, US)
    assert done.status_code == 200                                                     # Block lets it through
    home, done = _sign_in(amy, FR)
    r = _from(home, US).get("/api/v1/auth/session")
    assert r.status_code == 200                       # on to N19 as today: her sign-in made the US known


def test_under_alert_an_allowance_changes_nothing(org):
    amy = org["amy"]
    assert _allow(org["boss"], _blocked(amy), scope="these").status_code == 200
    with base.SessionLocal() as s:
        s.get(m.SignInCountries, org["tid"]).mode = m.CountryMode.alert
        s.commit()
    _, done = _sign_in(amy, US)
    assert done.status_code == 200
    with base.SessionLocal() as s:
        rows = s.query(m.SignInEvent).filter_by(user_id=amy["id"], kind=K.outside_country).all()
        details = [e.detail for e in rows]
    assert len(details) == 1 and "allowed" not in details[0]                          # on record, told


def test_these_covers_an_unknown_country_when_the_entry_was_unknown(org):
    amy = org["amy"]
    entry = _blocked(amy, "9.9.9.9")                                                   # in no block
    assert _allow(org["boss"], entry, scope="these").status_code == 200
    assert _allowances(amy)[0][:2] == ("listed", ["unknown"])
    assert _sign_in(amy, "9.9.9.9")[1].status_code == 200


# --- "chosen countries" -------------------------------------------------------------------------------
def test_chosen_countries_wider_than_the_entry_tell_the_other_administrators(org):
    amy = org["amy"]
    entry = _blocked(amy)
    r = _allow(org["boss"], entry, scope="chosen", countries=["US", "JP"])
    assert r.status_code == 200, r.text
    assert _allowances(amy)[0][:2] == ("listed", ["US", "JP"])
    said = ("boss@northwind[.]test allowed amy@northwind[.]test to sign in from United States (US) and Japan "
            "(JP) until the end of 19 November 2026")
    for to in ("boss2@northwind.test", "root@example.test"):
        [(subject, body)] = [x for x in _bodies(to) if routes_review.WIDER_ADMIN in x[0]]
        assert subject == ALERT + routes_review.WIDER_ADMIN and f"What: {said}\n" in body
    assert [x for x in _bodies("boss@northwind.test") if routes_review.WIDER_ADMIN in x[0]] == []  # the giver
    assert _sign_in(amy, TOKYO)[1].status_code == 200


def test_an_administrator_allowed_wider_is_not_told_as_one_of_the_others(org):
    """N333 (the main session's reading of item 1): the super administrator
    allows an organisation administrator wider than the entry - that person
    has the owner's notice, never the administrators' alert about themselves;
    the giver none either."""
    entry = _blocked(org["boss"])
    assert _allow(org["root"], entry, scope="chosen", countries=["US", "JP"]).status_code == 200
    mine = _bodies("boss@northwind.test")
    assert [s for s, _ in mine if routes_review.WIDER_ADMIN in s] == []
    assert [s for s, _ in mine if routes_review.ALLOWED in s] == [NOTICE + routes_review.ALLOWED]
    [(_, body)] = [x for x in _bodies("boss2@northwind.test") if routes_review.WIDER_ADMIN in x[0]]
    assert "What: root@example[.]test allowed boss@northwind[.]test to sign in from" in body
    assert [x for x in _bodies("root@example.test") if routes_review.WIDER_ADMIN in x[0]] == []


def test_chosen_countries_within_the_entry_tell_no_administrator(org):
    entry = _blocked(org["amy"])
    assert _allow(org["boss"], entry, scope="chosen", countries=["US"]).status_code == 200
    assert [x for x in _bodies("boss2@northwind.test") if routes_review.WIDER_ADMIN in x[0]] == []


@pytest.mark.parametrize("body", [
    {"scope": "chosen"}, {"scope": "chosen", "countries": []}, {"scope": "chosen", "countries": ["unknown"]},
    {"scope": "chosen", "countries": ["XX"]}, {"scope": "chosen", "countries": ["US", "US"]},
    {"scope": "chosen", "countries": ["AD", "AE", "AF", "AG", "AI", "AL", "AM", "AO", "AQ", "AR", "AS", "AT",
                                      "AU", "AW", "AX", "AZ", "BA", "BB", "BD", "BE", "BF", "BG", "BH", "BI",
                                      "BJ", "BL", "BM", "BN", "BO", "BQ", "BR"]},
    {"scope": "these", "countries": ["US"]}, {"scope": "any", "countries": ["US"]}, {"scope": "everywhere"},
], ids=["no-list", "empty", "unknown", "not-a-code", "twice", "thirty-one", "these-with-a-list",
        "any-with-a-list", "no-such-scope"])
def test_a_list_that_breaks_a_rule_is_refused_and_nothing_is_kept(org, body):
    entry = _blocked(org["amy"])
    assert _allow(org["boss"], entry, **body).status_code == 422
    assert _allowances(org["amy"]) == [] and _entry(entry) == (None, None)


@pytest.mark.parametrize("days, ok", [(-1, False), (0, True), (30, True), (31, False)])
def test_the_date_is_from_the_organisations_today_to_thirty_days_on(org, days, ok):
    entry = _blocked(org["amy"])
    r = _allow(org["boss"], entry, scope="these", until=str(TODAY + timedelta(days=days)))
    assert r.status_code == (200 if ok else 422), r.text
    if not ok:
        assert r.json()["detail"] == routes_review.BAD_DATE and _allowances(org["amy"]) == []


def test_today_is_the_organisations_own(org, monkeypatch):
    monkeypatch.setattr(sessions, "_now", lambda: datetime(2026, 11, 12, 23, 30, tzinfo=timezone.utc))
    entry = _blocked(org["amy"])                                     # 00:30 on the 13th in Paris
    r = _allow(org["boss"], entry, scope="these", until="2026-11-12")
    assert (r.status_code, r.json()["detail"]) == (422, routes_review.BAD_DATE)
    assert _allow(org["boss"], entry, scope="these", until="2026-12-13").status_code == 200


# --- "all countries" needs the administrator's own code ---------------------------------------------------
def test_any_country_needs_the_administrators_own_code_and_a_wrong_one_counts(org):
    entry = _blocked(org["amy"])
    for code in (None, "000000"):
        r = _allow(org["boss"], entry, scope="any", **({} if code is None else {"code": code}))
        assert (r.status_code, r.json()["code"]) == (403, "wrong_code")
    with base.SessionLocal() as s:
        assert s.query(m.UserTotp).filter_by(user_id=org["boss"]["id"]).one().failed_count == 2
        assert [a.detail for a in s.query(m.AuditLog).filter_by(action="step_up_refused")] == [
            {"at": "allow_any", "account": "amy@northwind.test"}] * 2
    assert _allowances(org["amy"]) == [] and _entry(entry) == (None, None)
    r = _allow(org["boss"], entry, scope="any", fresh_code=True)
    assert r.status_code == 200, r.text
    assert _allowances(org["amy"])[0][:2] == ("any", None)
    [(_, body)] = [x for x in _bodies("boss2@northwind.test") if routes_review.WIDER_ADMIN in x[0]]
    assert "to sign in from any country until the end of 19 November 2026" in body
    [(_, body)] = [x for x in _bodies("amy@northwind.test") if routes_review.ALLOWED in x[0]]
    assert "Allowed: from any country until the end of 19 November 2026\n" in body


# --- who may give it, on which entry ---------------------------------------------------------------------
def test_nobody_approves_themselves(org):
    entry = _blocked(org["boss"])
    r = _allow(org["boss"], entry, scope="these")
    assert (r.status_code, r.json()["detail"]) == (403, routes_review.OWN_ENTRY)
    assert _allow(org["root"], entry, scope="these").status_code == 200                 # another's: yes


def test_only_a_blocked_entry_of_ones_own_accounts_is_allowed(org):
    entry = _blocked(org["amy"])
    assert _allow(org["elsewhere"], entry, ip="5.1.1.9", scope="these").status_code == 404
    assert _allow(org["boss"], "no-such-entry", scope="these").status_code == 404
    with base.SessionLocal() as s:                                                     # another kind of entry
        other = sign_in_watch._event(s, org["amy"]["id"], m.SessionApp.console, K.different_browser,
                                     session_id=None, family=None, network=None, now=NOW, listed=True)
        s.commit()
        other_id = other.id
    assert _allow(org["boss"], other_id, scope="these").status_code == 404
    assert _allowances(org["amy"]) == []


@pytest.mark.parametrize("role", ["operator", "dept_viewer"])
def test_operators_and_viewers_cannot(org, role):
    entry = _blocked(org["amy"])
    assert _allow(make_user(org["tid"], role), entry, scope="these").status_code == 403


def test_an_entry_reviewed_already_keeps_its_review(org):
    entry = _blocked(org["amy"])
    client = _browser(FR)
    auth = {"Authorization": f"Bearer {login(client, org['boss2'])}"}
    r = client.post(f"/api/v1/review/{entry}/reviewed", json={"note": "seen"}, headers=auth)
    assert r.status_code == 200
    assert _allow(org["boss"], entry, scope="these").status_code == 200
    assert _entry(entry) == ("boss2@northwind.test", "seen")


def test_chosen_countries_may_carry_the_entrys_own_code_outside_the_names_table(org):
    """FX3, N424: the network's code is one the names table does not hold (a later registries' file, or
    the lookup service); the entry's own may be chosen - no other such code."""
    lines = SAMPLE.read_text(encoding="ascii").replace("|US|ipv4|3.0.0.0|", "|QZ|ipv4|3.0.0.0|").splitlines()
    countries.install(parse(lines))
    amy = org["amy"]
    entry = _blocked(amy)
    refused = _allow(org["boss"], entry, scope="chosen", countries=["QY", "JP"])
    assert refused.status_code == 422 and _allowances(amy) == []
    r = _allow(org["boss"], entry, scope="chosen", countries=["QZ", "JP"])
    assert r.status_code == 200, r.text
    assert _allowances(amy)[0][:2] == ("listed", ["QZ", "JP"])
    assert refused.json() == {"detail": "not a country code: QY"}
