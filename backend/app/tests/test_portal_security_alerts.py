"""The employees' high-risk alerts (Phase 7a; design calls N12, N13, N22, N61-N66 and
the user's Gate 1 answer Q2): the organisation's portal tells PhishAwareness, and
PhishAwareness tells the organisation's administrators.

* POST /api/v1/tenants/{tenant_id}/portal/security-alerts, with that
  organisation's own portal service token: one of a CLOSED list of kinds (Q2's
  five), the employee's address - an active employee on this organisation's
  roster, else 422 with the code `not_on_roster` and nothing sent (the one
  refusal the portal gives an alert up for - review PY1) - their browser and
  network, and when it happened (a time ahead of this clock is told as now).
* PhishAwareness words the email itself and sends it to the organisation's
  active organisation administrators - nobody else; when there is none, to the
  super administrator (N22). No link. Mailed only after the record is
  committed.
* At most one per organisation, employee and kind an hour, and ALERTS_A_DAY per
  organisation a day (a stolen service token cannot flood the administrators):
  more is `throttled` - not sent, not on the record; the portal is done with it.
"""
from datetime import timedelta
from typing import get_args

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

import app.db.base as base
from app.accounts import sign_in_watch
from app.api import routes_portal
from app.db import models as m
from app.mail import mailer
from app.main import app
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import make_user, sent_mail
from app.tests.test_sign_in_watch import ALERT, PORTAL_TOKEN, _org

tid, clock = watch.tid, watch.clock      # their fixtures: Northwind with a portal token, a set clock
RITA, OMAR, GONE = "rita.lane@northwind.test", "omar.diaz@northwind.test", "lee.gone@northwind.test"
# Q2's five: the high-risk kinds but Phase 7b's two country kinds - those are on the closed list too
# (step 6, N341), told with where the network is: app/tests/test_portal_countries.py
COUNTRY_KINDS = {"outside_country", "blocked_country"}
KINDS = sorted(kind.value for kind in sign_in_watch.HIGH_RISK if kind.value not in COUNTRY_KINDS)
OTHER_TOKEN = "contoso-portal-token-0123456789abcdef"


def _employees(tenant_id, *people):
    with base.SessionLocal() as s:
        for email, active in people:
            s.add(m.Employee(tenant_id=tenant_id, full_name=email.split("@")[0], email=email,
                             department="Finance", job_title="Analyst", active=active))
        s.commit()


@pytest.fixture
def roster(tid):
    _employees(tid, (RITA, True), (OMAR, True), (GONE, False))
    return tid


def _alert(tenant_id, email=RITA, kind="copied_device", token=PORTAL_TOKEN, client=None, **extra):
    body = {"kind": kind, "email": email, "browser": "Chrome on Windows", "network": "198.51.100.0/24",
            **extra}
    headers = {} if token is None else {"X-Portal-Token": token}
    return (client or TestClient(app)).post(f"/api/v1/tenants/{tenant_id}/portal/security-alerts",
                                            headers=headers, json=body)


def _alerts(email):
    """The security alerts `email` was sent: subjects, oldest first."""
    assert mailer.wait_until_sent()
    return [mail["subject"] for mail in reversed(sent_mail(email)) if mail["subject"].startswith(ALERT)]


def _audited(tenant_id):
    with base.SessionLocal() as s:
        rows = (s.query(m.AuditLog).filter_by(tenant_id=tenant_id, action=routes_portal.ALERT_ACTION)
                .order_by(m.AuditLog.created_at).all())
        return [(row.actor, row.detail["email"], row.detail["kind"], row.detail["admins"]) for row in rows]


def _contoso(people):
    """The other organisation (its administrator is people["foreign"]): a portal
    token of its own and an employee."""
    with base.SessionLocal() as s:
        other = s.get(m.User, people["foreign"]["id"]).tenant_id
        s.get(m.Tenant, other).portal_service_token = OTHER_TOKEN
        s.commit()
    _employees(other, ("sam.reed@contoso.test", True))
    return other


# --- who is told, of what ---------------------------------------------------------------------------
def test_an_employees_high_risk_event_goes_to_the_organisations_active_administrators(roster, clock):
    people = _org(roster)
    r = _alert(roster, email="  Rita.Lane@Northwind.TEST ")
    assert (r.status_code, r.json()) == (200, {"status": "sent", "admins": 2})
    for name in ("admin", "admin2"):
        assert _alerts(people[name]["email"]) == [ALERT + routes_portal.EMPLOYEE_ALERTS["copied_device"]]
    for nobody in ("gone", "invited", "operator", "boss", "old_boss", "foreign"):
        assert _alerts(people[nobody]["email"]) == []
    assert _audited(roster) == [("portal-service", RITA, "copied_device", 2)]


def test_the_closed_list_is_q2s_five_and_the_two_country_kinds_each_worded_on_its_own():
    kinds = sorted([*KINDS, *COUNTRY_KINDS])
    assert sorted(get_args(routes_portal.AlertKind)) == kinds
    # 7a's contract with the portal (its test reads EmployeeAlertKind) stays Q2's five (N347)
    assert sorted(get_args(routes_portal.EmployeeAlertKind)) == KINDS
    assert sorted(get_args(routes_portal.CountryAlertKind)) == sorted(COUNTRY_KINDS)
    assert sorted(routes_portal.EMPLOYEE_ALERTS) == kinds
    assert len(set(routes_portal.EMPLOYEE_ALERTS.values())) == len(kinds)


@pytest.mark.parametrize("kind", KINDS)
def test_each_kind_is_told_in_its_own_words(roster, clock, kind):
    people = _org(roster)
    assert _alert(roster, kind=kind).status_code == 200
    assert _alerts(people["admin"]["email"]) == [ALERT + routes_portal.EMPLOYEE_ALERTS[kind]]


def test_the_email_names_the_employee_organisation_browser_network_and_when_with_no_link(roster, clock):
    people = _org(roster)
    _alert(roster, at="2026-10-23T08:55:00Z")
    assert mailer.wait_until_sent()
    body = sent_mail(people["admin"]["email"])[0]["body"]
    assert RITA.replace(".", "[.]") in body and "Northwind" in body and "Chrome on Windows" in body
    assert "198[.]51[.]100[.]0/24" in body and "2026-10-23 08:55 UTC" in body
    assert "http" not in body and "Activity" in body


def test_without_when_it_is_told_as_now(roster, clock):
    people = _org(roster)
    _alert(roster)
    assert mailer.wait_until_sent()
    assert f"{clock[0]:%Y-%m-%d %H:%M} UTC" in sent_mail(people["admin"]["email"])[0]["body"]


def test_with_no_organisation_administrator_the_super_administrator_is_told(roster, clock):
    boss, operator = make_user(None, "super_admin"), make_user(roster, "operator")
    old_boss, gone = make_user(None, "super_admin"), make_user(roster, "org_admin")
    with base.SessionLocal() as s:
        for person in (old_boss, gone):
            s.get(m.User, person["id"]).status = m.UserStatus.disabled
        s.commit()
    assert _alert(roster).json() == {"status": "sent", "admins": 1}
    assert len(_alerts(boss["email"])) == 1
    for nobody in (operator, old_boss, gone):
        assert _alerts(nobody["email"]) == []


def test_with_no_administrator_at_all_it_is_done_with(roster, clock):
    """Nobody to tell (no active administrator, no super administrator): nothing to send -
    done, on the record; not a 503 the portal would try again for ever (FX26)."""
    assert _alert(roster).json() == {"status": "sent", "admins": 0}
    assert _audited(roster) == [("portal-service", RITA, "copied_device", 0)]


# --- what is refused ------------------------------------------------------------------------------------
@pytest.mark.parametrize("kind", ["new_device", "tries_used_up", "unfinished", "anything"])
def test_only_the_five_high_risk_kinds_are_taken(roster, clock, kind):
    people = _org(roster)
    r = _alert(roster, kind=kind)
    assert r.status_code == 422 and "code" not in r.json()          # not the roster's: the portal tries again
    assert _alerts(people["admin"]["email"]) == [] and _audited(roster) == []


@pytest.mark.parametrize("email", ["stranger@northwind.test", GONE, "sam.reed@contoso.test"])
def test_only_an_active_employee_on_this_organisations_roster(roster, clock, email):
    """The one refusal the portal gives an alert up for (review PY1): it says so in a code."""
    people = _org(roster)
    _contoso(people)
    r = _alert(roster, email=email)
    assert (r.status_code, r.json()) == (422, {"detail": routes_portal.NOT_ON_ROSTER,
                                               "code": "not_on_roster"})
    assert _alerts(people["admin"]["email"]) == [] and _audited(roster) == []


@pytest.mark.parametrize("token", [None, "", "wrong-token", OTHER_TOKEN])
def test_only_this_organisations_own_portal_token(roster, clock, token):
    people = _org(roster)
    _contoso(people)
    assert _alert(roster, token=token).status_code == 401
    assert _alerts(people["admin"]["email"]) == [] and _audited(roster) == []


@pytest.mark.parametrize("field, value", [("browser", "x" * 61), ("network", "x" * 51),
                                          ("email", "x" * 190 + "@northwind.test")])
def test_overlong_values_are_refused(roster, clock, field, value):
    _org(roster)
    assert _alert(roster, **{field: value}).status_code == 422
    assert _audited(roster) == []


@pytest.mark.parametrize("ahead", [timedelta(minutes=3), timedelta(minutes=10)])
def test_when_it_happened_ahead_of_this_clock_is_told_as_now(roster, clock, ahead):
    """Review PY1: the portal's clock may run ahead of this one (two hosts) - its alert is
    told, as happening now: `at` is only shown (before: refused beyond 5 minutes, and the
    portal gave the alert up)."""
    people = _org(roster)
    r = _alert(roster, at=(clock[0] + ahead).isoformat())
    assert (r.status_code, r.json()) == (200, {"status": "sent", "admins": 2})
    assert mailer.wait_until_sent()
    assert f"{clock[0]:%Y-%m-%d %H:%M} UTC" in sent_mail(people["admin"]["email"])[0]["body"]
    with base.SessionLocal() as s:
        [row] = s.query(m.AuditLog).filter_by(tenant_id=roster, action=routes_portal.ALERT_ACTION).all()
        assert row.detail["at"] == clock[0].isoformat()


# --- how often -------------------------------------------------------------------------------------------
def test_one_per_employee_and_kind_an_hour(roster, clock):
    people = _org(roster)
    assert _alert(roster).json()["status"] == "sent"
    clock[0] += routes_portal.ALERT_EVERY - timedelta(seconds=1)
    assert _alert(roster).json() == {"status": "throttled", "admins": 0, "why": "hour"}
    assert _alert(roster, kind="code_lock").json()["status"] == "sent"       # another kind
    assert _alert(roster, email=OMAR).json()["status"] == "sent"             # another employee
    clock[0] += timedelta(seconds=2)
    assert _alert(roster).json()["status"] == "sent"                          # an hour later
    assert len(_alerts(people["admin"]["email"])) == 4
    assert len(_audited(roster)) == 4                                         # not the throttled one


def test_at_most_alerts_a_day_per_organisation(roster, clock, monkeypatch):
    people = _org(roster)
    other = _contoso(people)
    monkeypatch.setattr(routes_portal, "ALERTS_A_DAY", 3)
    for kind in KINDS[:3]:
        assert _alert(roster, kind=kind).json()["status"] == "sent"
    assert _alert(roster, kind=KINDS[3]).json() == {"status": "throttled", "admins": 0, "why": "day"}
    assert _alert(other, email="sam.reed@contoso.test", token=OTHER_TOKEN).json()["status"] == "sent"
    clock[0] += timedelta(days=1)
    assert _alert(roster, kind=KINDS[3]).json()["status"] == "sent"
    assert len(_alerts(people["admin"]["email"])) == 4


def alerts_at_once(tenant_id, monkeypatch, n=2, seconds=0.4):
    """`n` alerts about one employee and kind at the same moment, each on its
    own client; their statuses, sorted. Each waits `seconds` inside the
    organisation's lock, after its check - so the others reach the lock while
    it is held (test_postgres.py runs it on Postgres)."""
    import time
    from concurrent.futures import ThreadPoolExecutor
    real = routes_portal._throttled

    def slow(*args, **kwargs):
        found = real(*args, **kwargs)
        time.sleep(seconds)
        return found
    monkeypatch.setattr(routes_portal, "_throttled", slow)
    clients = [TestClient(app, raise_server_exceptions=False) for _ in range(n)]
    with ThreadPoolExecutor(max_workers=n) as pool:
        return sorted(pool.map(lambda client: _alert(tenant_id, client=client).json().get("status"), clients))


def test_two_alerts_at_once_send_one(roster, clock, monkeypatch):
    people = _org(roster)
    assert alerts_at_once(roster, monkeypatch) == ["sent", "throttled"]
    assert len(_audited(roster)) == 1 and len(_alerts(people["admin"]["email"])) == 1


def test_nothing_is_mailed_when_the_record_is_not_committed(roster, clock, monkeypatch):
    people = _org(roster)

    def full_disk(self):
        raise OperationalError("COMMIT", {}, Exception("disk I/O error"))
    monkeypatch.setattr(Session, "commit", full_disk)
    assert _alert(roster, client=TestClient(app, raise_server_exceptions=False)).status_code >= 500
    assert _alerts(people["admin"]["email"]) == []


@pytest.mark.parametrize("token", ["tökén".encode("utf-8"), (PORTAL_TOKEN + "é").encode("utf-8"),
                                   "€".encode("utf-8") * 12])
def test_a_portal_token_with_letters_beyond_ascii_is_refused_not_a_server_error(roster, clock, token):
    """Review S4 (FX9): the token check compares bytes - a header with letters
    beyond ASCII (an HTTP header may carry any byte) is a wrong token: 401, not 500."""
    people = _org(roster)
    r = _alert(roster, token=token, client=TestClient(app, raise_server_exceptions=False))
    assert r.status_code == 401
    assert r.json() == {"detail": "invalid or missing portal service token"}
    assert _alerts(people["admin"]["email"]) == [] and _audited(roster) == []


def test_the_right_token_still_opens_the_door_after_the_byte_compare(roster, clock):
    """The same check, its other side: the organisation's own token is let in."""
    people = _org(roster)
    assert _alert(roster, token=PORTAL_TOKEN.encode("ascii")).status_code == 200
    assert len(_audited(roster)) == 1 and people
