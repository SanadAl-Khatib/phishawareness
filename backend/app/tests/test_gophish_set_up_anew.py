"""The number of an old campaign that a GoPhish set up anew gives to another one (people-1, people-2 of the
check of batch K; N3960 to N3963): the cases on SQLite and Postgres are in gophish_set_up_anew_cases.py, the
rest is here."""
from __future__ import annotations

from datetime import timedelta

import pytest

pytest.register_assert_rewrite("app.tests.gophish_set_up_anew_cases")

import app.db.base as base  # noqa: E402
from app.db import models as m  # noqa: E402
from app.tests import gophish_set_up_anew_cases as cases  # noqa: E402
from app.tests.accounts import headers_for  # noqa: E402
from app.tests.gophish_date_cases import NOW, RECENT, Org, listed  # noqa: E402

FAILS = (("Email Sent", RECENT), ("Clicked Link", RECENT), ("Submitted Data", RECENT))


@pytest.fixture(autouse=True)
def _own_database(fresh_db):
    pass


@pytest.mark.parametrize("case", cases.CASES, ids=lambda case: case.__name__)
def test_a_gophish_set_up_anew(case):
    case()


def _scores(org: Org) -> dict:
    org.auth = headers_for(org.client, org.tid)
    org.ask("POST", "/recompute")
    with base.SessionLocal() as s:
        return {email: (round(row.hrs, 1), row.hrs_band, row.campaigns_scored) for email, row in s.query(
            m.Employee.email, m.EmployeeScoreRow).join(
                m.EmployeeScoreRow, m.EmployeeScoreRow.employee_id == m.Employee.id).filter(
                    m.Employee.tenant_id == org.tid)}


@pytest.mark.parametrize("by", ["the sync", "a launch"])
def test_the_scores_are_those_of_a_gophish_that_went_on_counting(by):
    """The number 1 again, or the number 2: Bob fails the new campaign and Ann reports it. With the old number
    his failure was dated a year ago, and her report stood on her old failure."""
    came = {}
    for number in (1, 2):
        org, _ = cases.synced()
        one = listed(number, RECENT, RECENT, FAILS, rid="new-bob", email=cases.BOB)
        ann = listed(number, RECENT, RECENT, (("Email Sent", RECENT), ("Email Reported", RECENT)),
                     rid="new-ann")
        one["results"] += ann["results"]
        one["timeline"] += ann["timeline"]
        if by == "a launch":
            org.launched = {k: one[k] for k in ("id", "status", "results", "launch_date", "created_date")}
            org.ask("POST", "/manage/integration/gophish/campaigns/launch",
                    {**cases.LAUNCH, "tier": 2, "attack_vector": "credential_harvest"})
        org.campaigns = [one]
        org.sync()
        came[number] = _scores(org)
    assert came[1] == came[2]
    assert came[1][cases.BOB] == (58.5, "High", 1)


def test_the_log_names_the_old_campaign_and_the_number(caplog):
    org, ours = cases.synced()
    org.campaigns = [cases.anew()]
    org.sync()
    [new] = set(cases.record(org)) - {ours}
    assert [r.getMessage() for r in caplog.records if ours in r.getMessage()] == [
        f"gophish: the number 1 is taken off campaign {ours} in tenant {org.tid}: in GoPhish it is another "
        f"campaign's now, here {new}"]


@pytest.mark.parametrize("why", ["no ids", "within a day"])
def test_a_number_taken_off_by_the_call_comes_back_by_the_guides_two_calls(why):
    """Off the newer campaign, then onto the old one. The old GoPhish's sync alone would make the old campaign
    a second time, or store it on the newer one (edges-3 of the check of the mends)."""
    at = NOW - timedelta(hours=9)
    org = Org(listed(1, at, at, (("Clicked Link", at),))) if why == "within a day" else cases.synced()[0]
    org.sync()
    [ours], theirs = cases.record(org), org.campaigns
    if why == "no ids":
        with base.SessionLocal() as s:
            s.query(m.CampaignTarget).filter_by(tenant_id=org.tid).update({"gophish_rid": None})
            s.commit()
    org.ask("POST", f"/campaigns/{ours}/link", {"external_ref": ""})
    org.campaigns = [cases.anew()]
    org.sync()
    before = cases.record(org)
    [new] = set(before) - {ours}
    org.campaigns = theirs
    org.ask("POST", f"/campaigns/{new}/link", {"external_ref": ""})
    org.ask("POST", f"/campaigns/{ours}/link", {"external_ref": "1"})
    out = org.sync()
    now = cases.record(org)
    assert (now[ours]["number"], now[ours]["people"], now[new]["number"]) == ("1", {cases.ANN: "r1-1"}, "")
    for one in (ours, new):
        assert {**now[one], "number": None, "people": 0} == {**before[one], "number": None, "people": 0}
    assert (len(now), out["events_ingested"], out["campaigns_redated"]) == (2, 0, 0)


def test_an_answer_that_lists_nobody_says_nothing_of_the_number():
    org, ours = cases.synced()
    org.campaigns = [{**listed(1, RECENT, RECENT), "results": []}]
    out = org.sync()
    assert (out["campaigns_unlinked"], out["campaigns_date_kept"]) == (0, 1)
    assert cases.record(org)[ours]["number"] == "1"


def test_a_webhook_never_puts_another_rid_on_a_recipient():
    """GoPhish gives a person one rid a campaign: an event with another one is another campaign's, or no event
    of GoPhish's at all. It took the rid off the person, and the landing page's signals were lost."""
    org, ours = cases.synced()
    before = cases.record(org)
    assert cases.tell(org, "Clicked Link", cases.ANN, "made-up") == {"status": "unmapped",
                                                                     "reasons": ["another_rid"]}
    assert cases.record(org) == before
    assert cases.audited(org, "ingest_gophish_event_unmapped") == [("gophish-webhook", {
        "campaign_ref": "1", "email": cases.ANN, "message": "Clicked Link", "reasons": ["another_rid"]})]


def test_a_webhook_does_not_reach_a_local_run_by_its_rid():
    """The rid leads to its campaign (N4024), but a local run's is ours and no GoPhish tells of it: signed by
    whoever has the webhook secret, it would put events on a run."""
    org, _ = cases.synced()
    run = org.campaign(None)
    with base.SessionLocal() as s:
        ann = s.query(m.Employee.id).filter_by(tenant_id=org.tid, email=cases.ANN).scalar()
        s.add(m.SimRun(campaign_id=run, tenant_id=org.tid, created_by="x"))
        s.add(m.CampaignTarget(tenant_id=org.tid, campaign_id=run, employee_id=ann, gophish_rid="our-own",
                               assigned_vector=m.AttackVector.credential_harvest, effective_tier=2))
        s.commit()
    before = cases.record(org)
    for number, reason in ((1, "another_rid"), (9, "campaign_not_linked")):
        assert cases.tell(org, "Clicked Link", cases.ANN, "our-own", number=number)["reasons"] == [reason]
    assert cases.record(org) == before


@pytest.mark.parametrize("made", [NOW - timedelta(days=30), NOW], ids=["long before", "the same day"])
def test_one_with_a_made_up_rid_of_a_test_and_nothing_older_keeps_its_number(made):
    """Somebody tried the webhook with a rid of their own before the first sync: no event is older than
    GoPhish's launch, so the campaign made in Manage stays linked, with its tier. The same for one made after
    the launch, while GoPhish could not be asked for its date."""
    org = Org(listed(1, RECENT, RECENT, cases.NEW))
    ours = org.campaign("1", made)
    assert cases.tell(org, "Clicked Link", cases.ANN, "made-up")["status"] == "recorded"
    assert org.sync()["campaigns_unlinked"] == 0
    assert (list(cases.record(org)), cases.record(org)[ours]["people"]) == ([ours], {cases.ANN: "r1-1"})
