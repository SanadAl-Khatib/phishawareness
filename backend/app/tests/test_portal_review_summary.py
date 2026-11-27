"""The portal's daily summary for its administrators (Phase 7b, step 10 item 1; design
calls N200, N20, N184, N208, N127; N378 onward): POST
/api/v1/tenants/{tenant_id}/portal/review-summary, with the organisation's own portal
service token. The portal does not know its administrators (N83): it sends numbers and
flags only - how many employee entries are new on its Activity page, how many of them
are high risk, about how many employees; no country data at the portal; how often its
own lookup service could not be asked yesterday - and PhishAwareness words ONE email
per administrator, with no link, to the organisation's active organisation
administrators (the active super administrator(s) when it has none). Once a day per
organisation (its record of the day, under the organisation's lock): another within
the day is `throttled` - not sent, not on the record. On the record first, mailed
before the answer; nobody reached: off the record again, 503 - the portal tries again.
Only the mail transport is replaced."""
from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.api import routes_portal
from app.db import models as m
from app.mail import mailer, templates
from app.main import app
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import make_user, sent_mail
from app.tests.test_sign_in_watch import PORTAL_TOKEN

tid, clock = watch.tid, watch.clock      # their fixtures: Northwind with a portal token, a set clock
SUMMARY = "/api/v1/tenants/{}/portal/review-summary"
ONE, TWO, ROOT, OPS = "one@northwind.test", "two@northwind.test", "root@example.test", "ops@northwind.test"
OTHER_TOKEN = "contoso-portal-token-0123456789abcdef"
NO_LINKS = ("This summary has no links on purpose: PhishAwareness never puts links in security notices, so a "
            "message like this one that asks you to click something is not from us.")


def _say(tenant_id, token=PORTAL_TOKEN, **body):
    headers = {} if token is None else {"X-Portal-Token": token}
    return TestClient(app).post(SUMMARY.format(tenant_id), headers=headers, json=body)


def _mails(email) -> list[tuple[str, str]]:
    assert mailer.wait_until_sent()
    return [(x["subject"], x["body"]) for x in reversed(sent_mail(email))]


def _records(tenant_id) -> list[dict]:
    with base.SessionLocal() as s:
        return [r.detail for r in s.query(m.AuditLog).filter_by(tenant_id=tenant_id,
                                                                action=routes_portal.SUMMARY_ACTION)]


@pytest.fixture
def admins(tid):
    make_user(tid, "org_admin", email=ONE)
    make_user(tid, "org_admin", email=TWO)
    make_user(None, "super_admin", email=ROOT)
    make_user(tid, "operator", email=OPS)
    return tid


def _contoso() -> str:
    with base.SessionLocal() as s:
        other = m.Tenant(name="Contoso", portal_service_token=OTHER_TOKEN)
        s.add(other)
        s.commit()
        return other.id


def test_each_administrator_hears_how_much_waits_on_the_portal(admins, clock):
    r = _say(admins, entries=5, high=2, employees=3)
    assert (r.status_code, r.json()) == (200, {"status": "sent", "admins": 2})
    for who in (ONE, TWO):
        [(subject, body)] = _mails(who)
        assert subject == templates.PORTAL_REVIEW_SUBJECT
        assert body.startswith("Organisation: Northwind\n\nNew on the portal's Activity page since the last "
                               "summary: 5 entries about 3 employees - 2 of them high risk.\n\n")
        assert ("Open the portal's admin pages yourself - type their address or use your own bookmark, not a "
                "link in an email - and look under Activity: each entry says what happened, and you mark it "
                "reviewed there.") in body
        assert NO_LINKS in body and "://" not in body
    assert _mails(ROOT) == [] and _mails(OPS) == []
    assert _records(admins) == [{"entries": 5, "high": 2, "employees": 3, "no_country_data": False,
                                 "not_asked": 0, "no_lookup_service": False, "admins": 2}]     # FX22's flag


def test_one_entry_is_said_so(admins, clock):
    assert _say(admins, entries=1, employees=1).status_code == 200
    [(_, body)] = _mails(ONE)
    assert "since the last summary: 1 entry about 1 employee - 0 of them high risk." in body


def test_with_no_organisation_administrator_the_super_administrator_hears_it(tid, clock):
    make_user(None, "super_admin", email=ROOT)
    make_user(tid, "operator", email=OPS)
    assert _say(tid, entries=1, employees=1).json() == {"status": "sent", "admins": 1}
    assert len(_mails(ROOT)) == 1 and _mails(OPS) == []


def test_once_a_day_for_the_organisation(admins, clock):
    assert _say(admins, entries=1, employees=1).json()["status"] == "sent"
    clock[0] += timedelta(hours=22, minutes=59)
    assert _say(admins, entries=2, employees=1).json() == {"status": "throttled", "admins": 0}
    assert len(_mails(ONE)) == 1 and len(_records(admins)) == 1
    clock[0] += timedelta(minutes=1, seconds=1)                       # 23 hours after the first
    assert _say(admins, entries=2, employees=1).json()["status"] == "sent"
    assert len(_mails(ONE)) == 2 and len(_records(admins)) == 2


def test_another_organisations_summary_is_its_own(admins, clock):
    contoso = _contoso()
    make_user(contoso, "org_admin", email="cara@contoso.test")
    assert _say(contoso, token=OTHER_TOKEN, entries=1, employees=1).json()["status"] == "sent"
    assert _say(admins, entries=1, employees=1).json()["status"] == "sent"
    [(_, theirs)], [(_, ours)] = _mails("cara@contoso.test"), _mails(ONE)
    assert theirs.startswith("Organisation: Contoso\n\n") and ours.startswith("Organisation: Northwind\n\n")


def test_the_organisations_name_is_made_link_free(admins, clock):
    with base.SessionLocal() as s:
        s.get(m.Tenant, admins).name = "Northwind https://evil.example"
        s.commit()
    assert _say(admins, entries=1, employees=1).status_code == 200
    [(_, body)] = _mails(ONE)
    assert body.startswith("Organisation: Northwind https[:]//evil[.]example\n\n") and "://" not in body


def test_the_portals_lines_alone_have_their_own_subject_and_closing(admins, clock):
    assert _say(admins, no_country_data=True, not_asked=3).json()["status"] == "sent"
    [(subject, body)] = _mails(ONE)
    assert subject == templates.PORTAL_COUNTRIES_SUBJECT
    missed = ("The portal's lookup service could not be asked 3 times yesterday - those sign-ins and "
              "signed-in sessions were checked with the registry files only.")
    assert body.startswith(f"Organisation: Northwind\n\n{routes_portal.PORTAL_NO_COUNTRY_DATA}\n\n{missed}")
    assert "Activity page" not in body
    assert ("The trusted countries are set in PhishAwareness: open it yourself - type its address or use "
            "your own bookmark, not a link in an email - and look at the sign-in countries under Manage, "
            "then Settings.") in body
    assert _records(admins)[0]["no_country_data"] is True and _records(admins)[0]["not_asked"] == 3


@pytest.mark.parametrize("times, said", [(1_000_000, "at least 1000000 times"), (999_999, "999999 times")])
def test_at_the_bound_the_portals_misses_are_said_as_at_least(admins, clock, times, said):
    """P5 (N429): the portal sends at most the bound (more is refused, with the whole summary) - so the bound
    may stand for more."""
    assert _say(admins, not_asked=times).json()["status"] == "sent"
    [(_, body)] = _mails(ONE)
    assert (f"The portal's lookup service could not be asked {said} yesterday - those sign-ins and signed-in "
            "sessions were checked with the registry files only.") in body


def test_the_lines_follow_the_entries_and_one_time_is_said_so(admins, clock):
    assert _say(admins, entries=2, high=1, employees=2, not_asked=1).json()["status"] == "sent"
    [(subject, body)] = _mails(ONE)
    assert subject == templates.PORTAL_REVIEW_SUBJECT
    entries = body.index("New on the portal's Activity page")
    line = body.index("The portal's lookup service could not be asked 1 time yesterday")
    closing = body.index("Open the portal's admin pages yourself")
    assert entries < line < closing and routes_portal.PORTAL_NO_COUNTRY_DATA not in body


def test_nobody_reached_is_off_the_record_and_the_portal_tries_again(admins, clock, monkeypatch):
    real = mailer.send

    def refused(mail):
        raise mailer.MailDeliveryError("the mail server refused it")

    monkeypatch.setattr(mailer, "send", refused)
    r = _say(admins, entries=1, employees=1)
    assert (r.status_code, r.json()["detail"]) == (503, routes_portal.NOT_SENT) and _records(admins) == []
    monkeypatch.setattr(mailer, "send", real)
    assert _say(admins, entries=1, employees=1).json() == {"status": "sent", "admins": 2}


def test_one_refused_administrator_does_not_stop_the_others(admins, clock, monkeypatch):
    real = mailer.send

    def some(mail):
        if mail.to == ONE:
            raise mailer.MailDeliveryError("the mail server refused it")
        return real(mail)

    monkeypatch.setattr(mailer, "send", some)
    assert _say(admins, entries=1, employees=1).json() == {"status": "sent", "admins": 1}
    assert len(_records(admins)) == 1 and len(_mails(TWO)) == 1


@pytest.mark.parametrize("token", [None, "not-the-token", OTHER_TOKEN])
def test_only_the_organisations_own_token(admins, clock, token):
    _contoso()
    assert _say(admins, token=token, entries=1, employees=1).status_code == 401
    assert _records(admins) == [] and _mails(ONE) == []


def test_no_such_organisation_is_a_404(admins, clock):
    r = _say("no-such-organisation", entries=1, employees=1)
    assert (r.status_code, r.json()["detail"]) == (404, "tenant not found")


def test_with_nobody_to_tell_it_stays_on_the_record(tid, clock):
    """No active organisation or super administrator: nothing to send - the
    record stays (N346), so the portal is done with it for the day."""
    make_user(tid, "operator", email=OPS)
    assert _say(tid, entries=1, employees=1).json() == {"status": "sent", "admins": 0}
    assert [r["admins"] for r in _records(tid)] == [0] and _mails(OPS) == []
    assert _say(tid, entries=1, employees=1).json() == {"status": "throttled", "admins": 0}


@pytest.mark.parametrize("body", [
    {}, {"entries": 0, "employees": 0}, {"entries": -1, "employees": 0}, {"entries": 1, "employees": 0},
    {"entries": 1, "employees": 2}, {"entries": 1, "employees": 1, "high": 2},
    {"entries": 100_001, "employees": 1}, {"not_asked": -1}, {"not_asked": 1_000_001},
    {"entries": "5", "employees": 1}, {"no_country_data": "yes"}, {"entries": 1.5, "employees": 1},
    {"entries": 1, "employees": 1, "note": "open https://example.test now"},
], ids=["nothing", "nothing-zero", "negative", "no-employee", "more-employees", "more-high", "too-many",
        "negative-misses", "too-many-misses", "a-string", "a-word-for-a-flag", "a-fraction", "free-text"])
def test_what_is_not_the_portals_word_is_refused(admins, clock, body):
    assert _say(admins, **body).status_code == 422
    assert _records(admins) == [] and _mails(ONE) == []


def test_it_is_in_the_openapi_description():
    spec = app.openapi()
    assert "/api/v1/tenants/{tenant_id}/portal/review-summary" in spec["paths"]
    assert set(spec["components"]["schemas"]["PortalSummaryIn"]["properties"]) == {
        "entries", "high", "employees", "no_country_data", "not_asked", "no_lookup_service"}     # FX22


def summaries_at_once(tenant_id, monkeypatch, n=2, seconds=0.4):
    """`n` summaries of the organisation at the same moment, each on its own
    client; their statuses, sorted. Each waits `seconds` inside the
    organisation's lock, after its check - so the others reach the lock while
    it is held (test_postgres.py runs it on Postgres)."""
    import time
    from concurrent.futures import ThreadPoolExecutor
    real = routes_portal._said_today

    def slow(*args, **kwargs):
        found = real(*args, **kwargs)
        time.sleep(seconds)
        return found
    monkeypatch.setattr(routes_portal, "_said_today", slow)
    clients = [TestClient(app, raise_server_exceptions=False) for _ in range(n)]
    with ThreadPoolExecutor(max_workers=n) as pool:
        return sorted(pool.map(lambda client: client.post(
            SUMMARY.format(tenant_id), headers={"X-Portal-Token": PORTAL_TOKEN},
            json={"entries": 1, "employees": 1}).json().get("status"), clients))


def test_two_summaries_at_once_send_one(admins, clock, monkeypatch):
    assert summaries_at_once(admins, monkeypatch) == ["sent", "throttled"]
    assert len(_records(admins)) == 1 and len(_mails(ONE)) == 1
