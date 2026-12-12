"""The portal tells of an "Allow until" WIDER than its entry (Phase 7b, step 7 item 5;
design calls N213, N374): POST /api/v1/auth/portal-session/allowed. An administrator
on the portal's Activity review allowed an employee to sign in to the portal from more
countries than the stopped sign-in came from ("any", or a listed country the entry did
not have). The portal does not know the organisation's administrators' addresses
(N83), so it says it here with the giving admin's own portal session token: the giver
is this session's account, never the portal's word. This server words it and tells
the organisation's other active administrators and the active super administrator(s)
- never the giver, never an administrator whose address is the employee's - on the
record first, the emails after the commit. The body is closed: the organisation (an
organisation administrator's own), the employee's address, the scope and its codes,
the last day, the countries the sign-in was stopped from. Only the mail transport is
replaced; the `admin` fixture holds the app's clock at the moment its test runs."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

import app.db.base as base
from app.accounts import sessions
from app.api import routes_auth, routes_portal
from app.db import models as m
from app.mail import mailer
from app.main import app
from app.tests import test_portal_step_up as step_up
from app.tests import test_portal_verify as verify
from app.tests.accounts import make_user, sent_mail

portal, acme = step_up.portal, step_up.tid               # their fixtures
ALLOWED = "/api/v1/auth/portal-session/allowed"
ALERT = "PhishAwareness security alert: "
ANN = "ann@acme.test"
WHAT_TO_DO = ("What to do: if it should not be, remove it: on the portal's admin pages, open Activity, then "
              "Allowed - it is on the employee's stopped sign-in.\n")


# No date here is read at import (chat 59: a run collected before a midnight UTC and called after it sent
# yesterday's "past today + 31" - by then today + 31, taken): each is the app's today when it is asked.
def _today() -> date:
    """The app's today - UTC, by the clock the endpoint reads (`sessions._now`) - when it is asked."""
    return sessions._now().date()


def _until(days: int = 7) -> date:
    """The last day `days` on from the app's today (before it, if negative)."""
    return _today() + timedelta(days=days)


def _on(days: int):
    """An `until` for a parametrize list: `days` on from the app's today, read by `_body` at the request -
    never when the list is made, at collection."""
    return lambda: _until(days).isoformat()


def _day(until: date) -> str:
    """A last day as the alert writes it."""
    return f"{until.day} {until.strftime('%B %Y')}"


@pytest.fixture
def admin(portal, acme, dev_mail, monkeypatch):
    """An org admin of Acme signed in to the portal, through the portal: (the admin, the Bearer header).
    The app's clock is held for the test from the moment it runs (as test_allow_until's `org`): the test's
    dates and the endpoint's today are one day, whatever midnight passes meanwhile, and a repeated telling
    is the same widening."""
    now = sessions._now()
    monkeypatch.setattr(sessions, "_now", lambda: now)
    user = make_user(acme, "org_admin")
    return user, _signed_in(portal, user, acme)


def _body(acme, **change) -> dict:
    """The portal's telling; its last day the app's today + 7 unless `change` names one (an `_on` is read
    here, at the request)."""
    body = {"organisation": acme, "employee": ANN, "scope": "listed", "countries": ["US", "JP"],
            "until": _until().isoformat(), "stopped_from": ["US"], **change}
    if callable(body["until"]):
        body["until"] = body["until"]()
    return body


def _tell(portal, h, acme, **change):
    return portal.post(ALLOWED, json=_body(acme, **change), headers=h)


def _alerts(email) -> list[tuple[str, str]]:
    assert mailer.wait_until_sent()
    return [(x["subject"], x["body"]) for x in sent_mail(email) if x["subject"].startswith(ALERT)]


def _records() -> list[tuple]:
    with base.SessionLocal() as s:
        return [(r.tenant_id, r.actor, r.detail)
                for r in s.query(m.AuditLog).filter_by(action="portal_sign_in_allowed")]


def _signed_in(portal, user, tid, *, proved=True) -> dict:
    """`user` signed in at /verify - by default THROUGH the organisation `tid`'s portal: its forwarding
    proved by the organisation's portal service token, so the session has the admin's network (FX1:
    only such a session may tell of an allowance or a network). `proved=False`: as anyone may call
    /verify - no forwarding, no network."""
    if proved:
        verify._portal_token(tid)
    r = portal.post(step_up.VERIFY, data={"username": user["email"], "password": user["password"],
                                          "code": step_up.code_for(user["totp_secret"])},
                    headers=verify._forwarded(tid) if proved else {})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['session_token']}"}


def _defanged(email: str) -> str:
    return email.replace(".", "[.]")


def test_the_other_administrators_hear_who_allowed_whom_from_where(portal, acme, admin):
    boss, h = admin
    make_user(acme, "org_admin", email="boss2@acme.test")
    make_user(None, "super_admin", email="root@example.test")
    r = _tell(portal, h, acme)
    assert (r.status_code, r.json()) == (200, {"status": "ok"})
    for to in ("boss2@acme.test", "root@example.test"):
        [(subject, body)] = _alerts(to)
        assert subject == ALERT + routes_auth.PORTAL_WIDER
        for line in ("Employee: ann@acme[.]test\n", "Organisation: Acme\n",
                     f"Allowed by: {_defanged(boss['email'])}\n",
                     "Allowed from: United States (US) and Japan (JP)\n",
                     f"Until: the end of {_day(_until())}\n", "Stopped from: United States (US)\n",
                     WHAT_TO_DO):
            assert line in body, (line, body)
    assert _alerts(boss["email"]) == []                                       # never the giver
    assert _records() == [(acme, boss["email"], {
        "employee": ANN, "scope": "listed", "countries": ["US", "JP"], "until": _until().isoformat(),
        "stopped_from": ["US"], "admins": 2})]


def test_any_country_is_said_so(portal, acme, admin):
    _, h = admin
    make_user(acme, "org_admin", email="boss2@acme.test")
    assert _tell(portal, h, acme, scope="any", countries=None, stopped_from=["unknown"]).status_code == 200
    [(_, body)] = _alerts("boss2@acme.test")
    assert "Allowed from: any country\n" in body and "Stopped from: an unknown country\n" in body


def test_an_administrator_whose_address_is_the_employees_is_not_told(portal, acme, admin):
    """N333's rule for the portal: that person had the employee's own notice from the portal."""
    _, h = admin
    make_user(acme, "org_admin", email=ANN)
    make_user(acme, "org_admin", email="boss2@acme.test")
    assert _tell(portal, h, acme, employee="  Ann@Acme.test ").status_code == 200
    assert _alerts(ANN) == [] and len(_alerts("boss2@acme.test")) == 1
    assert _records()[0][2]["employee"] == ANN and _records()[0][2]["admins"] == 1


def test_a_super_administrator_names_the_organisation_the_portal_serves(portal, acme, dev_mail):
    boss = make_user(acme, "org_admin", email="boss@acme.test")
    root = make_user(None, "super_admin", email="root@example.test")
    make_user(None, "super_admin", email="root2@example.test")
    assert _tell(portal, _signed_in(portal, root, acme), acme).status_code == 200
    assert len(_alerts(boss["email"])) == 1 and len(_alerts("root2@example.test")) == 1
    assert _alerts(root["email"]) == []
    assert _records()[0][:2] == (acme, root["email"])


def _other_organisation() -> str:
    with base.SessionLocal() as s:
        other = m.Tenant(name="Other")
        s.add(other)
        s.commit()
        return other.id


def test_who_may_say_it(portal, acme, admin):
    _, h = admin
    make_user(acme, "org_admin", email="boss2@acme.test")
    other = _other_organisation()
    refused = (403, routes_auth.NOT_THIS_ORGANISATION)
    r = _tell(portal, h, other)
    assert (r.status_code, r.json()["detail"]) == refused                        # not their organisation
    operator = make_user(acme, "operator")
    r = _tell(portal, _signed_in(portal, operator, acme), acme)
    assert (r.status_code, r.json()["detail"]) == refused
    root = make_user(None, "super_admin", email="root@example.test")
    assert _tell(portal, _signed_in(portal, root, acme), "no-such-organisation").status_code == 404
    assert _records() == [] and _alerts("boss2@acme.test") == []


@pytest.mark.parametrize("token", [None, "pas_not-a-session-token"])
def test_only_a_live_portal_admin_session_may_say_it(portal, acme, admin, token):
    h = {} if token is None else {"Authorization": f"Bearer {token}"}
    assert _tell(portal, h, acme).status_code == 401 and _records() == []


THIRTY_ONE = ["AD", "AE", "AF", "AG", "AI", "AL", "AM", "AO", "AQ", "AR", "AS", "AT", "AU", "AW", "AX", "AZ",
              "BA", "BB", "BD", "BE", "BF", "BG", "BH", "BI", "BJ", "BL", "BM", "BN", "BO", "BQ", "BR"]


@pytest.mark.parametrize("change", [
    {"countries": ["US"]},                                   # not wider than the stopped sign-in
    {"countries": ["US"], "stopped_from": ["US", "FR"]},
    {"scope": "any"},                                        # any with a list
    {"countries": None}, {"countries": []},
    {"countries": ["XX"]}, {"countries": ["us"]}, {"countries": ["unknown"]}, {"countries": ["JP", "JP"]},
    {"countries": THIRTY_ONE},
    {"stopped_from": []}, {"stopped_from": ["X1"]}, {"stopped_from": ["US", "US"]},
    {"countries": ["unknown", "JP"], "stopped_from": ["unknown"]},     # an unknown country is never chosen
    {"stopped_from": ["US", "FR", "DE"]},
    {"employee": "ann"}, {"employee": "ann@acme.test, bob@acme.test"},
    {"employee": "ann@acme.test\nBcc: x@y.z"},
    {"scope": "everywhere", "countries": None},
    {"until": _on(32)},                                      # past today + 31
    {"until": _on(-2)},                                      # before yesterday
    {"organisation": ""},
], ids=["within", "within-two", "any-with-a-list", "no-list", "empty", "neither-listed-nor-the-entrys",
        "lower-case", "unknown",
        "twice", "thirty-one", "stopped-from-none", "stopped-from-not-a-code", "stopped-from-twice",
        "unknown-of-the-entry",
        "stopped-from-three", "not-an-address", "two-addresses", "a-header", "no-such-scope", "too-late",
        "too-early", "no-organisation"])
def test_what_is_not_the_portals_word_is_refused(portal, acme, admin, change):
    _, h = admin
    make_user(acme, "org_admin", email="boss2@acme.test")
    assert _tell(portal, h, acme, **change).status_code == 422
    assert _records() == [] and _alerts("boss2@acme.test") == []


@pytest.mark.parametrize("days", [-1, 31], ids=["yesterday", "thirty-one-on"])
def test_the_first_and_the_last_day_the_portal_may_name_are_taken(portal, acme, admin, days):
    """The bounds' inner side (chat 59; `[too-early]` and `[too-late]` are their outer side): an
    organisation's today is within a day of UTC's, so the app's yesterday and its today + 31 are still the
    portal's word."""
    _, h = admin
    make_user(acme, "org_admin", email="boss2@acme.test")
    assert _tell(portal, h, acme, until=_on(days)).json() == {"status": "ok"}
    [(_, body)] = _alerts("boss2@acme.test")
    assert f"Until: the end of {_day(_until(days))}\n" in body


# --- bounded as N12 is (FX1 - the late security review's S1 and the silent-failure review's F2; N422) -------
def _aged(**ago):
    """Every record of a widening told so far, as if told `ago` earlier (the clock's stand-in)."""
    with base.SessionLocal() as s:
        for r in s.query(m.AuditLog).filter_by(action="portal_sign_in_allowed"):
            r.created_at = r.created_at - timedelta(**ago)
        s.commit()


def test_a_session_no_portal_proved_may_not_say_it(portal, acme, dev_mail):
    """Anyone with an administrator's password and one code may call /verify themselves: that session has
    no network (N124), and it tells of no allowance."""
    boss = make_user(acme, "org_admin")
    make_user(acme, "org_admin", email="boss2@acme.test")
    r = _tell(portal, _signed_in(portal, boss, acme, proved=False), acme)
    assert (r.status_code, r.json().get("detail")) == (403, routes_auth.NOT_THROUGH_THE_PORTAL)
    assert _records() == [] and _alerts("boss2@acme.test") == []


def test_the_same_widening_within_the_hour_is_throttled_and_the_portal_keeps_it(portal, acme, admin):
    _, h = admin
    make_user(acme, "org_admin", email="boss2@acme.test")
    assert _tell(portal, h, acme).json() == {"status": "ok"}
    for change in ({}, {"countries": ["JP", "US"]}):                    # the same countries, in another order
        r = _tell(portal, h, acme, **change)
        assert (r.status_code, r.json()) == (200, {"status": "throttled"})
    assert len(_records()) == 1 and len(_alerts("boss2@acme.test")) == 1          # not told again
    for change in ({"countries": ["US", "CA"]}, {"until": _until(8).isoformat()},
                   {"employee": "bob@acme.test"}, {"scope": "any", "countries": None}):
        assert _tell(portal, h, acme, **change).json() == {"status": "ok"}       # another widening: told
    _aged(minutes=61)
    assert _tell(portal, h, acme).json() == {"status": "ok"}                     # past the hour: told again
    assert len(_records()) == 6 and len(_alerts("boss2@acme.test")) == 6


def test_another_administrators_same_widening_is_told(portal, acme, admin):
    boss, h = admin
    other = make_user(acme, "org_admin", email="boss2@acme.test")
    assert _tell(portal, h, acme).json() == {"status": "ok"}
    assert _tell(portal, _signed_in(portal, other, acme), acme).json() == {"status": "ok"}
    assert len(_alerts("boss2@acme.test")) == 1 and len(_alerts(boss["email"])) == 1


def test_a_loop_of_widenings_sends_a_bounded_number_of_emails(portal, acme, admin):
    _, h = admin
    make_user(acme, "org_admin", email="boss2@acme.test")
    said = [_tell(portal, h, acme, employee=f"e{n}@acme.test") for n in range(routes_auth.WIDER_A_DAY + 3)]
    assert [r.json()["status"] for r in said[:routes_auth.WIDER_A_DAY]] == ["ok"] * routes_auth.WIDER_A_DAY
    for r in said[routes_auth.WIDER_A_DAY:]:                    # past the cap: not told, not to be kept
        assert (r.status_code, r.json()) == (429, {"detail": routes_auth.WIDER_DAY_FULL, "code": "day_full"})
    assert len(_records()) == routes_auth.WIDER_A_DAY
    assert len(_alerts("boss2@acme.test")) == routes_auth.WIDER_A_DAY
    r = _tell(portal, h, acme, employee="e0@acme.test")        # told within the hour: kept, whatever the cap
    assert (r.status_code, r.json()) == (200, {"status": "throttled"})
    _aged(hours=23, minutes=59)
    assert _tell(portal, h, acme, employee="new@acme.test").status_code == 429     # still within the day
    _aged(minutes=2)
    assert _tell(portal, h, acme, employee="new@acme.test").json() == {"status": "ok"}
    assert len(_alerts("boss2@acme.test")) == routes_auth.WIDER_A_DAY + 1


def test_no_administrator_emailed_is_no_widening_told(portal, acme, admin, monkeypatch):
    """N127, as N12: the alerts go before the answer; none sent - off the record again and 503, and the
    portal keeps nothing (its "not told"). One administrator reached counts."""
    _, h = admin
    make_user(acme, "org_admin", email="boss2@acme.test")
    make_user(None, "super_admin", email="root@example.test")
    real = mailer.send

    def refused(mail):
        raise mailer.MailDeliveryError("the mail server refused it")

    monkeypatch.setattr(mailer, "send", refused)
    r = _tell(portal, h, acme)
    assert (r.status_code, r.json().get("detail")) == (503, routes_portal.NOT_SENT) and _records() == []

    def some(mail):
        if mail.to == "root@example.test":
            raise mailer.MailDeliveryError("the mail server refused it")
        return real(mail)

    monkeypatch.setattr(mailer, "send", some)
    assert _tell(portal, h, acme).json() == {"status": "ok"}                   # not throttled: off the record
    assert len(_records()) == 1 and len(_alerts("boss2@acme.test")) == 1


def widenings_at_once(tid, h, monkeypatch, n=2, seconds=0.4) -> list[str]:
    """`n` tells of one widening at the same moment, each on its own client; their statuses, sorted. Each
    waits `seconds` inside the organisation's lock, after its read - so the others reach the lock while it
    is held (test_postgres.py runs it on Postgres)."""
    import time
    from concurrent.futures import ThreadPoolExecutor

    from fastapi.testclient import TestClient
    real = routes_auth._widened

    def slow(*args, **kwargs):
        found = real(*args, **kwargs)
        time.sleep(seconds)
        return found
    monkeypatch.setattr(routes_auth, "_widened", slow)
    until = _until().isoformat()            # read once: every telling names one last day - one widening
    clients = [TestClient(app, raise_server_exceptions=False) for _ in range(n)]
    with ThreadPoolExecutor(max_workers=n) as pool:
        return sorted(pool.map(lambda client: _tell(client, h, tid, until=until).json().get("status"),
                               clients))


def test_two_tells_of_one_widening_at_once_tell_it_once(portal, acme, admin, monkeypatch):
    _, h = admin
    make_user(acme, "org_admin", email="boss2@acme.test")
    assert widenings_at_once(acme, h, monkeypatch) == ["ok", "throttled"]
    assert len(_records()) == 1 and len(_alerts("boss2@acme.test")) == 1


def test_it_is_in_the_openapi_description():
    spec = app.openapi()
    assert "/api/v1/auth/portal-session/allowed" in spec["paths"]
    assert set(spec["components"]["schemas"]["PortalAllowedIn"]["properties"]) == {
        "organisation", "employee", "scope", "countries", "until", "stopped_from", "again"}     # FX80
    answers = spec["paths"]["/api/v1/auth/portal-session/allowed"]["post"]["responses"]
    assert "day_full" in answers["429"]["description"] and "portal" in answers["403"]["description"]
    assert spec["components"]["schemas"]["PortalAllowedOut"]["properties"]["status"]["enum"] == [
        "ok", "throttled"]


def test_the_entrys_own_code_outside_the_names_table_is_taken(portal, acme, admin):
    """FX3, N424: the sign-in was stopped from a code the names table does not hold; allowing it, and
    more, is told."""
    _, h = admin
    make_user(acme, "org_admin", email="boss2@acme.test")
    r = _tell(portal, h, acme, countries=["QZ", "JP"], stopped_from=["QZ"])
    assert (r.status_code, r.json()) == (200, {"status": "ok"})
    [(_, body)] = _alerts("boss2@acme.test")
    assert "Allowed from: QZ and Japan (JP)\n" in body and "Stopped from: QZ\n" in body
