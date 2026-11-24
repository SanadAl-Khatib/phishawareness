""""Allow until" on the portal's Activity review (Phase 7b, step 7 item 5; design calls
N191, N212-N214, N372 onward - the backend's test_allow_until.py and
test_allowance_remove.py, for the portal's employees).

* POST /api/portal/admin/activity/review/{entry}/allow - on a listed blocked entry
  (blocked_country), by the portal's organisation administrators: the employee may
  sign in from outside the trusted countries - `these` that were outside at the entry,
  `chosen` ones, or `any` (with the administrator's own code, checked by PhishAwareness
  as the reset's: `at` "allow_any") - until the end of a date of the organisation's
  own days (today to +30). One transaction - the allowance, the entry reviewed as by
  hand (a review given stays), the portal's audit row - then the employee's email.
  Nobody approves themselves (the employee's address is the administrator's: 403).
* WIDER than the entry (`any`, or a chosen country the entry did not have): the
  organisation's other administrators must hear of it (N213), and only PhishAwareness
  knows them (N83) - it is told FIRST, with the administrator's own session (N374):
  not told, nothing is kept.
* POST .../allowances/{id}/remove: from the next sign-in or request it lets nothing
  through; the employee is told; nobody else (N338).
* The list: each entry carries its active allowances (N214) and where its network was
  (N339's twin); `state=allowed` lists the entries an allowance is active on.
The real routes run; PhishAwareness is the fake of conftest.py; only the client's
address, the clocks and the mail transport are replaced.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

import app.db as dbm
from app import models as m
from app import pa_client as pa
from app import routes_admin, security
from app.main import app
from app.tests import test_employee_session_countries as s
from app.tests import test_employee_sign_in_countries as c
from app.tests.accounts import admin_sign_in
from app.tests.test_admin_activity_review import _event

mail_env, table, clock, people = c.mail_env, c.table, c.clock, c.people          # their fixtures
ANN, BOSS, BOSS2 = c.ANN, "boss@acme.test", "boss2@acme.test"
REVIEW = "/api/portal/admin/activity/review"
TODAY = date(2026, 11, 12)                             # c.NOW, in Paris too
UNTIL = "2026-11-19"
END_OF_19TH = datetime(2026, 11, 19, 23, 0, tzinfo=timezone.utc)      # the next midnight in Paris
TOKYO = "1.0.16.10"
NOTICE = "Awareness Portal security notice: "
US = {"code": "US", "name": "United States (US)"}
THIRTY_ONE = ["AD", "AE", "AF", "AG", "AI", "AL", "AM", "AO", "AQ", "AR", "AS", "AT", "AU", "AW", "AX", "AZ",
              "BA", "BB", "BD", "BE", "BF", "BG", "BH", "BI", "BJ", "BL", "BM", "BN", "BO", "BQ", "BR"]


def _blocked(ip=c.US_IP) -> str:
    """Block on (France and Germany trusted, Paris time); ann's sign-in from `ip` is stopped: its entry."""
    c._set("block")
    _, _, r = c._code_step(ip)
    assert (r.status_code, r.json().get("code")) == (403, "needs_approval"), r.text
    with dbm.SessionLocal() as db:
        return (db.query(m.PortalSignInEvent).filter_by(kind="blocked_country")
                .order_by(m.PortalSignInEvent.created_at.desc()).first().id)


def _admin(fake_pa, email=BOSS, role="org_admin", ip=c.FR_IP) -> TestClient:
    fake_pa.roles[email] = role
    browser = TestClient(app, client=(ip, 50000), headers={"user-agent": c.FIREFOX})
    admin_sign_in(browser, email)
    return browser


def _csrf(browser) -> dict:
    return {security.CSRF_HEADER: browser.cookies.get(security.ADMIN_CSRF_COOKIE)}


def _allow(browser, entry, **body):
    return browser.post(f"{REVIEW}/{entry}/allow", json={"scope": "these", "until": UNTIL, **body},
                        headers=_csrf(browser))


def _remove(browser, allowance_id):
    return browser.post(f"{REVIEW}/allowances/{allowance_id}/remove", headers=_csrf(browser))


def _allowances(email=ANN) -> list[tuple]:
    with dbm.SessionLocal() as db:
        rows = (db.query(m.PortalSignInAllowance).filter_by(user_id=c._id(email))
                .order_by(m.PortalSignInAllowance.created_at).all())
        return [(r.scope, r.countries, r.until.astimezone(timezone.utc) if r.until.tzinfo else
                 r.until.replace(tzinfo=timezone.utc), r.granted_by, r.event_id, r.removed_by) for r in rows]


def _entry(entry_id) -> tuple:
    with dbm.SessionLocal() as db:
        row = db.get(m.PortalSignInEvent, entry_id)
        return row.reviewed_by, row.review_note


def _records(action) -> list[tuple]:
    with dbm.SessionLocal() as db:
        return [(r.actor_email, r.subject_email, r.detail)
                for r in db.query(m.PortalAuditLog).filter_by(action=action).order_by(m.PortalAuditLog.at)]


def _notices(headline, email=ANN) -> list[tuple[str, str]]:
    return [x for x in c._mails(email) if x[0] == NOTICE + headline]


def _organisation() -> str:
    with dbm.SessionLocal() as db:
        return pa.resolve_conn(db).tenant_id


# --- "these countries only" --------------------------------------------------------------------------
def test_these_countries_let_her_next_sign_in_and_her_running_session_through(fake_pa, people):
    entry = _blocked()
    boss = _admin(fake_pa)
    r = _allow(boss, entry, note="  on a trip to Boston ")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "allowed"
    given = r.json()["allowance"]
    assert (given["scope"], given["countries"], given["granted_by"]) == ("listed", ["US"], BOSS)
    assert datetime.fromisoformat(given["until"]) == END_OF_19TH
    assert _allowances() == [("listed", ["US"], END_OF_19TH, BOSS, entry, None)]
    assert _entry(entry) == (BOSS, "on a trip to Boston")                              # reviewed, as by hand
    assert _records("sign_in_allowed") == [(BOSS, ANN, {"scope": "listed", "countries": ["US"],
                                                        "until": UNTIL, "note": True})]
    [(_, body)] = _notices(routes_admin.ALLOWED)
    assert "Allowed: from United States (US) until the end of 19 November 2026\n" in body
    assert "Allowed by: boss@acme[.]test\n" in body                                    # facts are defanged
    assert fake_pa.allowed_told == [] and fake_pa.step_ups == []                       # narrow: nobody else
    running = s._signed_in()
    assert s._said(s._from(running, c.US_IP).get(s.SESSION)) == s.PAUSED_401          # on to N19, as today
    assert c._code_step(c.US_IP)[2].status_code == 200                                # Block lets it through


def test_under_alert_an_allowance_changes_nothing(fake_pa, people):
    assert _allow(_admin(fake_pa), _blocked()).status_code == 200
    c._set("alert")
    assert c._code_step(c.US_IP)[2].status_code == 200
    [detail] = [d for kind, d, _, _ in c._events() if kind == "outside_country"]
    assert "allowed" not in detail                                                    # on record, told


def test_these_cover_an_unknown_country_when_the_entry_was_unknown(fake_pa, people):
    entry = _blocked(c.UNLISTED_IP)                                                   # in no block
    assert _allow(_admin(fake_pa), entry).status_code == 200
    assert _allowances()[0][:2] == ("listed", ["unknown"])
    assert c._code_step(c.UNLISTED_IP)[2].status_code == 200


# --- "chosen countries" ----------------------------------------------------------------------------------
def test_chosen_countries_wider_than_the_entry_are_told_through_phishawareness_first(fake_pa, people):
    entry = _blocked()
    boss = _admin(fake_pa)
    token = fake_pa.last_token
    r = _allow(boss, entry, scope="chosen", countries=["US", "JP"])
    assert r.status_code == 200, r.text
    assert _allowances()[0][:2] == ("listed", ["US", "JP"])
    assert fake_pa.allowed_told == [{"token": token, "organisation": _organisation(), "employee": ANN,
                                     "scope": "listed", "countries": ["US", "JP"],
                                     "until": date(2026, 11, 19), "stopped_from": ["US"]}]
    assert fake_pa.step_ups == []                                                     # no code for a list
    assert c._code_step(TOKYO)[2].status_code == 200


def test_chosen_countries_within_the_entry_are_not_told(fake_pa, people):
    assert _allow(_admin(fake_pa), _blocked(), scope="chosen", countries=["US"]).status_code == 200
    assert fake_pa.allowed_told == []


@pytest.mark.parametrize("body", [
    {"scope": "chosen"}, {"scope": "chosen", "countries": []}, {"scope": "chosen", "countries": ["unknown"]},
    {"scope": "chosen", "countries": ["XX"]}, {"scope": "chosen", "countries": ["US", "US"]},
    {"scope": "chosen", "countries": THIRTY_ONE}, {"scope": "these", "countries": ["US"]},
    {"scope": "any", "countries": ["US"], "code": "123456"}, {"scope": "everywhere"}, {"scope": "any"},
    {"note": "x" * 501}, {"until": "soon"},
], ids=["no-list", "empty", "unknown", "not-a-code", "twice", "thirty-one", "these-with-a-list",
        "any-with-a-list", "no-such-scope", "any-without-a-code", "a-long-note", "not-a-date"])
def test_a_body_that_breaks_a_rule_is_refused_and_nothing_is_kept(fake_pa, people, body):
    entry = _blocked()
    assert _allow(_admin(fake_pa), entry, **body).status_code == 422
    assert _allowances() == [] and _entry(entry) == (None, None)
    assert fake_pa.step_ups == [] and fake_pa.allowed_told == []


@pytest.mark.parametrize("days, ok", [(-1, False), (0, True), (30, True), (31, False)])
def test_the_date_is_from_the_organisations_today_to_thirty_days_on(fake_pa, people, days, ok):
    entry = _blocked()
    r = _allow(_admin(fake_pa), entry, until=str(TODAY + timedelta(days=days)))
    assert r.status_code == (200 if ok else 422), r.text
    if not ok:
        assert r.json()["detail"] == routes_admin.BAD_DATE and _allowances() == []


def test_today_is_the_organisations_own(fake_pa, people, clock):
    entry = _blocked()
    clock[0] = datetime(2026, 11, 12, 23, 30, tzinfo=timezone.utc)             # 00:30 on the 13th in Paris
    boss = _admin(fake_pa)
    r = _allow(boss, entry, until="2026-11-12")
    assert (r.status_code, r.json()["detail"]) == (422, routes_admin.BAD_DATE)
    assert _allow(boss, entry, until="2026-12-13").status_code == 200
    assert _allowances()[0][2] == datetime(2026, 12, 13, 23, 0, tzinfo=timezone.utc)


# --- "all countries" needs the administrator's own code ---------------------------------------------------
def test_any_country_needs_the_administrators_own_code_through_phishawareness(fake_pa, people):
    entry = _blocked()
    boss = _admin(fake_pa)
    token = fake_pa.last_token
    r = _allow(boss, entry, scope="any", code="000000")
    assert (r.status_code, r.json()["code"]) == (403, "wrong_code")
    assert _allowances() == [] and _entry(entry) == (None, None) and fake_pa.allowed_told == []
    r = _allow(boss, entry, scope="any", code="123456")
    assert r.status_code == 200, r.text
    assert fake_pa.step_ups == [(token, "000000", ANN), (token, "123456", ANN)]
    assert fake_pa.step_up_ats == ["allow_any", "allow_any"]
    assert _allowances()[0][:2] == ("any", None)
    [told] = fake_pa.allowed_told
    assert (told["scope"], told["countries"], told["stopped_from"]) == ("any", None, ["US"])
    [(_, body)] = _notices(routes_admin.ALLOWED)
    assert "Allowed: from any country until the end of 19 November 2026\n" in body
    assert c._code_step(TOKYO)[2].status_code == 200


@pytest.mark.parametrize("scope", ["chosen", "any"])
def test_phishawareness_not_told_keeps_nothing(fake_pa, people, scope):
    entry = _blocked()
    boss = _admin(fake_pa)
    fake_pa.allowed_refusal = pa.PAUnavailable("PhishAwareness is unavailable")
    body = {"countries": ["US", "JP"]} if scope == "chosen" else {"code": "123456"}
    r = _allow(boss, entry, scope=scope, **body)
    said = routes_admin.ALLOW_UNAVAILABLE if scope == "chosen" else routes_admin.ALLOW_UNAVAILABLE_CODE
    assert (r.status_code, r.json()["detail"]) == (503, said)
    assert _allowances() == [] and _entry(entry) == (None, None) and _records("sign_in_allowed") == []
    assert _notices(routes_admin.ALLOWED) == []


@pytest.mark.parametrize("scope", ["chosen", "any"])
def test_phishawareness_with_its_day_of_wider_allowances_full_keeps_nothing_and_says(fake_pa, people, scope):
    """FX1 (N422 (b)): PhishAwareness tells at most so many wider allowances an organisation a day; past
    that it does not tell this one, and an allowance nobody heard of is not kept (N374)."""
    entry = _blocked()
    boss = _admin(fake_pa)
    fake_pa.allowed_refusal = pa.PAError("full", status=429, code=pa.DAY_FULL)
    body = {"countries": ["US", "JP"]} if scope == "chosen" else {"code": "123456"}
    r = _allow(boss, entry, scope=scope, **body)
    said = routes_admin.ALLOW_DAY_FULL_CODE if scope == "any" else routes_admin.ALLOW_DAY_FULL   # FX46, RF2
    assert (r.status_code, r.json()["detail"]) == (429, said)
    assert _allowances() == [] and _entry(entry) == (None, None) and _records("sign_in_allowed") == []
    assert _notices(routes_admin.ALLOWED) == []


def test_a_session_phishawareness_has_ended_ends_here_and_keeps_nothing(fake_pa, people):
    entry = _blocked()
    boss = _admin(fake_pa)
    fake_pa.allowed_refusal = pa.PASessionEnded("signed_out")
    r = _allow(boss, entry, scope="chosen", countries=["US", "JP"])
    assert (r.status_code, r.json()["code"]) == (401, "signed_out")
    assert _allowances() == [] and _entry(entry) == (None, None)
    with dbm.SessionLocal() as db:
        row = db.query(m.PortalSession).filter_by(kind="admin").one()
        assert row.revoked_reason == "signed_out"


# --- who may give it, on which entry ---------------------------------------------------------------------
def test_nobody_approves_themselves(fake_pa, people):
    entry = _blocked()
    r = _allow(_admin(fake_pa, email="Ann@Acme.test"), entry)
    assert (r.status_code, r.json()["detail"]) == (403, routes_admin.OWN_ENTRY)
    assert _allowances() == [] and _entry(entry) == (None, None)
    assert _allow(_admin(fake_pa), entry).status_code == 200                          # another's: yes


def test_only_a_listed_blocked_entry_is_allowed(fake_pa, people):
    _blocked()
    boss = _admin(fake_pa)
    ann = c._id(ANN)
    for entry in (_event(ann, "different_browser"), _event(ann, "blocked_country", listed=False), "no-such"):
        r = _allow(boss, entry)
        assert (r.status_code, r.json()["detail"]) == (404, routes_admin.NOT_TO_REVIEW)
    assert _allowances() == []


def test_an_operator_cannot(fake_pa, people):
    entry = _blocked()
    assert _allow(_admin(fake_pa, email="ops2@acme.test", role="operator"), entry).status_code == 403
    assert _allowances() == []


def test_an_entry_reviewed_already_keeps_its_review(fake_pa, people):
    entry = _blocked()
    boss2 = _admin(fake_pa, email=BOSS2)
    reviewed = boss2.post(f"{REVIEW}/{entry}/reviewed", json={"note": "seen"}, headers=_csrf(boss2))
    assert reviewed.status_code == 200
    assert _allow(_admin(fake_pa), entry).status_code == 200
    assert _entry(entry) == (BOSS2, "seen")


# --- where an active allowance shows (N214) ---------------------------------------------------------------
def test_the_entry_carries_its_active_allowances_and_where_it_was(fake_pa, people):
    entry = _blocked()
    boss = _admin(fake_pa)
    given = _allow(boss, entry).json()["allowance"]
    assert boss.get(REVIEW).json()["entries"] == []                                  # reviewed by it
    [shown] = boss.get(f"{REVIEW}?state=reviewed").json()["entries"]
    assert shown["allowances"] == [given]
    assert shown["country"] == {"files": US, "lookup": None, "outside": [US]}
    assert [e["id"] for e in boss.get(f"{REVIEW}?state=allowed").json()["entries"]] == [entry]
    other = _event(c._id(ANN), "different_browser")
    [listed] = boss.get(REVIEW).json()["entries"]
    assert (listed["id"], listed["allowances"]) == (other, [])


def test_another_kinds_entry_says_where_its_network_is_now(fake_pa, people):
    with dbm.SessionLocal() as db:
        row = m.PortalSignInEvent(user_id=c._id(ANN), kind="different_browser", created_at=c.NOW,
                                  listed_at=c.NOW, ip_prefix="2.1.2.0/24", ua_family="Firefox on Windows")
        db.add(row)
        db.commit()
        entry = row.id
    [shown] = _admin(fake_pa).get(REVIEW).json()["entries"]
    assert (shown["id"], shown["country"]) == (entry, {"files": {"code": "FR", "name": "France (FR)"},
                                                       "lookup": None, "outside": []})


def test_an_old_entry_is_listed_as_allowed_while_its_allowance_is_active(fake_pa, people):
    entry = _blocked()
    boss = _admin(fake_pa)
    given = _allow(boss, entry).json()["allowance"]
    with dbm.SessionLocal() as db:
        db.get(m.PortalSignInEvent, entry).created_at = c.NOW - timedelta(days=91)
        db.commit()
    assert boss.get(f"{REVIEW}?state=reviewed").json()["entries"] == []
    [shown] = boss.get(f"{REVIEW}?state=allowed").json()["entries"]
    assert (shown["id"], shown["allowances"]) == (entry, [given])


# --- Remove -----------------------------------------------------------------------------------------------
def test_remove_ends_it_at_once_and_only_she_is_told(fake_pa, people):
    entry = _blocked()
    given = _allow(_admin(fake_pa), entry).json()["allowance"]
    running = s._signed_in()
    boss2 = _admin(fake_pa, email=BOSS2)
    r = _remove(boss2, given["id"])
    assert (r.status_code, r.json()) == (200, {"status": "removed"})
    assert _allowances()[0][5] == BOSS2
    assert _records("sign_in_allowance_removed") == [(BOSS2, ANN, {"scope": "listed", "countries": ["US"],
                                                                   "until": UNTIL, "given_by": BOSS})]
    [(_, body)] = _notices(routes_admin.WITHDRAWN)
    assert "Was allowed: from United States (US) until the end of 19 November 2026\n" in body
    assert "Withdrawn by: boss2@acme[.]test\n" in body
    assert fake_pa.allowed_told == []                                                 # a removal narrows
    assert s._said(s._from(running, c.US_IP).get(s.SESSION)) == s.OUTSIDE_401
    _, _, again = c._code_step(c.US_IP)
    assert (again.status_code, again.json()["code"]) == (403, "needs_approval")
    assert (_remove(boss2, given["id"]).status_code, _allowances()[0][5]) == (404, BOSS2)    # once
    assert boss2.get(f"{REVIEW}?state=allowed").json()["entries"] == []
    assert [e["allowances"] for e in boss2.get(f"{REVIEW}?state=reviewed").json()["entries"]] == [[]]


def test_the_day_said_at_a_removal_is_the_organisations_own(fake_pa, people):
    entry = _blocked()
    c._set("block", time_zone="America/New_York")
    boss = _admin(fake_pa)
    given = _allow(boss, entry).json()["allowance"]
    assert _allowances()[0][2] == datetime(2026, 11, 20, 5, 0, tzinfo=timezone.utc)
    assert _remove(boss, given["id"]).status_code == 200
    [(_, body)] = _notices(routes_admin.WITHDRAWN)
    assert "Was allowed: from United States (US) until the end of 19 November 2026\n" in body
    assert _records("sign_in_allowance_removed")[0][2]["until"] == UNTIL


def test_what_is_not_active_is_the_same_404(fake_pa, people, clock):
    entry = _blocked()
    given = _allow(_admin(fake_pa), entry).json()["allowance"]
    clock[0] = END_OF_19TH                                                            # it has run out
    boss = _admin(fake_pa)
    for allowance_id in (given["id"], "no-such-allowance"):
        r = _remove(boss, allowance_id)
        assert (r.status_code, r.json()["detail"]) == (404, routes_admin.NO_ALLOWANCE)
    assert _records("sign_in_allowance_removed") == []


def test_an_operator_cannot_remove(fake_pa, people):
    given = _allow(_admin(fake_pa), _blocked()).json()["allowance"]
    r = _remove(_admin(fake_pa, email="ops2@acme.test", role="operator"), given["id"])
    assert r.status_code == 403 and _allowances()[0][5] is None


# --- the call that tells PhishAwareness (pa_client.portal_allowed) --------------------------------------
class _Answer:
    def __init__(self, status, body=None):
        self.status_code, self._body = status, body

    def json(self):
        if self._body is None:
            raise ValueError("not JSON")
        return self._body


def test_phishawareness_is_told_with_the_admins_own_session(monkeypatch):
    sent = []
    answers = [_Answer(200, {"status": "ok"}), _Answer(401, {"code": "access_changed"}), _Answer(500), None]

    def post(url, **kw):
        sent.append((url, kw["json"], kw["headers"]))
        answer = answers.pop(0)
        if answer is None:
            raise httpx.ConnectError("no route")
        return answer

    monkeypatch.setattr(pa.httpx, "post", post)
    words = {"organisation": "T1", "employee": ANN, "scope": "listed", "countries": ["US", "JP"],
             "until": date(2026, 11, 19), "stopped_from": ["US"]}
    pa.portal_allowed("https://pa.test/", "pas_token", True, **words)
    assert sent == [("https://pa.test/api/v1/auth/portal-session/allowed",
                     {**words, "until": "2026-11-19", "again": False},                   # FX80
                     {"Authorization": "Bearer pas_token"})]
    with pytest.raises(pa.PASessionEnded) as ended:
        pa.portal_allowed("https://pa.test", "pas_token", True, **words)
    assert ended.value.code == "access_changed"
    for _ in range(2):                                         # an error status, no answer at all
        with pytest.raises(pa.PAUnavailable):
            pa.portal_allowed("https://pa.test", "pas_token", True, **words)


def test_phishawareness_says_throttled_or_its_day_is_full(monkeypatch):
    """FX1 (N422): `throttled` - its administrators were told of exactly this within the hour - is told,
    and the portal keeps it; a 429 `day_full` is not told; a 429 without that code is no answer."""
    answers = [_Answer(200, {"status": "throttled"}), _Answer(429, {"detail": "full", "code": "day_full"}),
               _Answer(429, {"detail": "Too many attempts"}), _Answer(429)]
    monkeypatch.setattr(pa.httpx, "post", lambda url, **kw: answers.pop(0))
    words = {"organisation": "T1", "employee": ANN, "scope": "any", "countries": None,
             "until": date(2026, 11, 19), "stopped_from": ["US"]}
    assert pa.portal_allowed("https://pa.test", "pas_token", True, **words) is None
    with pytest.raises(pa.PAError) as full:
        pa.portal_allowed("https://pa.test", "pas_token", True, **words)
    assert (full.value.status, full.value.code) == (429, pa.DAY_FULL)
    assert not isinstance(full.value, pa.PAUnavailable)
    for _ in range(2):
        with pytest.raises(pa.PAUnavailable):
            pa.portal_allowed("https://pa.test", "pas_token", True, **words)


def test_chosen_countries_may_carry_the_entrys_own_code_outside_the_names_table(fake_pa, people):
    """FX3, N424: the network's code is one the names table does not hold (a later registries' file, or
    the lookup service); the entry's own may be chosen - no other such code - and PhishAwareness is told."""
    from app import countries
    from app.countries import parse
    sample = c.SAMPLE.read_text(encoding="ascii")
    countries.install(parse(sample.replace("|US|ipv4|3.0.0.0|", "|QZ|ipv4|3.0.0.0|").splitlines()))
    entry = _blocked()
    boss = _admin(fake_pa)
    refused = _allow(boss, entry, scope="chosen", countries=["QY", "JP"])
    assert refused.status_code == 422 and _allowances() == [] and fake_pa.allowed_told == []
    r = _allow(boss, entry, scope="chosen", countries=["QZ", "JP"])
    assert r.status_code == 200, r.text
    assert _allowances()[0][:2] == ("listed", ["QZ", "JP"])
    assert [(x["countries"], x["stopped_from"]) for x in fake_pa.allowed_told] == [(["QZ", "JP"], ["QZ"])]
    assert refused.json() == {"detail": "not a country code: QY"}
