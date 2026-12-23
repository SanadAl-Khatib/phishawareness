"""A campaign's age counts from GoPhish's launch, wherever its number is set (the final security review,
be-data-4 and py-2): the cases on SQLite and Postgres are in gophish_date_cases.py, the rest is here.

By hand (scoring/constants.py): an open, a click and a submitted form are 2 + 15 + 30 = 47 deep, in a Tier 2
campaign 47 x 1.3 = 61.1 on the day. 365 days later its weight is 0.5 ** (365.125 / 180) = 0.2451, and the
only campaign's HRS is 61.1 x 0.2451 = 15.0, Low."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

pytest.register_assert_rewrite("app.tests.gophish_date_cases")

import app.db.base as base  # noqa: E402
from app.db import models as m  # noqa: E402
from app.integrations import gophish_sync  # noqa: E402
from app.tests import gophish_date_cases as cases  # noqa: E402
from app.tests.accounts import own_code  # noqa: E402
from app.tests.gophish_date_cases import FAILED, GO_UNSET, NOW, OLD, Org, as_kept, listed, stamp  # noqa: E402

LAUNCH = {"name": "Later", "template": "T", "page": "P", "smtp": "S", "group": "G", "url": "https://x.test",
          "tier": 1, "attack_vector": "link_only", "authorized": True}
NEW = {"name": "Made in Manage", "tier": 2, "attack_vector": "credential_harvest", "status": "running"}


@pytest.fixture(autouse=True)
def _own_database(fresh_db):
    pass


@pytest.mark.parametrize("case", cases.CASES, ids=lambda case: case.__name__)
def test_a_sync_dates_campaigns_by_their_launch(case):
    case()


def _scores(org) -> list:
    org.auth = cases.headers_for(org.client, org.tid)
    org.ask("POST", "/recompute")
    with base.SessionLocal() as s:
        return [(round(r.hrs, 1), r.hrs_band)
                for r in s.query(m.EmployeeScoreRow).filter_by(tenant_id=org.tid)]


# --- the scores: what the review measured ------------------------------------------------------------------
@pytest.mark.parametrize("before", ["never linked", "made in Manage", "linked before, dated today"])
def test_an_old_failure_is_scored_by_its_age(before):
    """The review's three ways in: each gave 61.1 High on the day of the sync."""
    org = Org(listed(1, events=FAILED))
    if before == "made in Manage":
        org.ask("POST", "/manage/campaigns", {**NEW, "external_ref": "1"}, 201)
    elif before != "never linked":
        org.campaign("1")
    org.sync()
    assert _scores(org) == [(15.0, "Low")]


def test_a_correction_is_on_the_audit_trail():
    """The scores of people who failed long ago go down once: the trail says why."""
    org = Org(listed(1), listed(2))
    org.campaign("1")
    org.sync()
    org.sync()
    with base.SessionLocal() as s:
        rows = s.query(m.AuditLog).filter_by(tenant_id=org.tid, action="sync_gophish").order_by(
            m.AuditLog.created_at).all()
    assert [row.detail.get("campaigns_redated") for row in rows] == [1, None]


@pytest.mark.parametrize("by", ["the sync", "the link route", "Manage's edit", "a launch"])
def test_an_old_failure_stays_old_whatever_its_number_names_now(by):
    """15.0 Low before; with the number's new launch as its date it was 61.1 High, wherever the number was
    set (fable-1 of the check of the fixes; N3862). What came of another launch is nobody's old failure."""
    org = Org(listed(1, events=FAILED))
    org.sync()
    [cid] = _ids(org)
    if by == "the sync":
        org.campaigns = [listed(1, NOW, NOW, rid="new", email="bob@acme.test")]
        org.sync()
    elif by == "a launch":              # the new GoPhish gives our launch the number 1 again
        org.launched = {"id": 1, "status": "In progress", "results": [], "launch_date": stamp(NOW),
                        "created_date": stamp(NOW)}
        org.ask("POST", "/manage/integration/gophish/campaigns/launch", LAUNCH)
    else:
        org.campaigns.append(listed(2, NOW, NOW))
        if by == "the link route":
            org.ask("POST", f"/campaigns/{cid}/link", {"external_ref": "2"})
        else:
            org.ask("PATCH", f"/manage/campaigns/{cid}", {"external_ref": "2"})
    # by a sync or a launch, the number goes to a campaign of its own (N3960)
    assert org.dates() == ({None: as_kept(OLD), "1": as_kept(NOW)} if by in ("the sync", "a launch")
                           else {"2": as_kept(OLD)})
    scores = _scores(org)
    assert (15.0, "Low") in scores and {band for _, band in scores} == {"Low"}


def _ids(org) -> list[str]:
    with base.SessionLocal() as s:
        return [c.id for c in s.query(m.Campaign).filter_by(tenant_id=org.tid)]


# --- which time it is --------------------------------------------------------------------------------------
LATER = NOW + timedelta(days=9)


@pytest.mark.parametrize("launch, created, dated", [
    (OLD, OLD, OLD),
    (LATER, NOW, LATER),                                        # planned: the day it goes out
    (OLD, NOW - timedelta(days=30), NOW - timedelta(days=30)),  # typed in the past: sent once it was made
    (GO_UNSET, OLD, OLD), ("", OLD, OLD), ("yesterday", OLD, OLD), (None, OLD, OLD), (OLD, GO_UNSET, OLD),
    ("0001-01-01T00:00:00+14:00", OLD, OLD),                    # before year 1 in UTC
    ("9999-12-31T23:59:59-05:00", OLD, OLD), (7, OLD, OLD)])
def test_the_date_is_the_launch_and_never_an_unset_time(launch, created, dated):
    org = Org(listed(1, launch, created))
    org.sync()
    assert org.dates() == {"1": as_kept(dated)}


def test_a_new_link_without_a_readable_time_is_dated_by_its_first_event():
    org = Org(listed(1, GO_UNSET, None, events=(("Clicked Link", OLD + timedelta(days=1)),
                                                ("Email Sent", OLD))))
    org.sync()
    assert org.dates() == {"1": as_kept(OLD)}


def test_a_link_of_before_without_a_readable_time_keeps_its_date():
    then = NOW - timedelta(days=40)
    org = Org(listed(1, GO_UNSET, None, events=FAILED))
    org.campaign("1", then)
    assert org.sync()["campaigns_redated"] == 0
    assert org.dates() == {"1": then}


def test_an_event_without_a_readable_time_gets_its_campaigns():
    """It got the moment of each sync, so every sync stored it once more."""
    org = Org(listed(1, events=(("Clicked Link", "soon"),)))
    org.sync()
    org.sync()
    with base.SessionLocal() as s:
        assert [e.occurred_at for e in s.query(m.InteractionEvent).filter_by(tenant_id=org.tid)] == [
            as_kept(OLD)]


# --- wherever the number is set ----------------------------------------------------------------------------
def test_a_campaign_made_in_manage_is_dated_at_once():
    org = Org(listed(1))
    made = org.ask("POST", "/manage/campaigns", {**NEW, "external_ref": "1"}, 201)
    assert datetime.fromisoformat(made["created_at"]) == as_kept(OLD)
    assert org.dates() == {"1": as_kept(OLD)}


def test_an_edit_of_the_number_dates_it_and_no_other_edit_does():
    org = Org(listed(1), listed(2, LATER, NOW))
    cid = org.campaign(None)
    path = f"/manage/campaigns/{cid}"
    org.ask("PATCH", path, {"external_ref": "1"})
    assert org.dates() == {"1": as_kept(OLD)}
    org.ask("PATCH", path, {"external_ref": "2"})
    assert org.dates() == {"2": as_kept(LATER)}
    with base.SessionLocal() as s:
        s.get(m.Campaign, cid).created_at = NOW
        s.commit()
    org.ask("PATCH", path, {"external_ref": "2", "name": "Renamed"})    # the number it has already
    assert org.dates() == {"2": NOW}
    org.ask("PATCH", path, {"external_ref": ""})                        # unlinked: the date stays
    assert org.dates() == {"": NOW}


def test_the_link_route_dates_it():
    org = Org(listed(1))
    cid = org.campaign(None)
    org.ask("POST", f"/campaigns/{cid}/link", {"external_ref": "1"})
    assert org.dates() == {"1": as_kept(OLD)}


def test_a_link_nobody_could_check_keeps_its_date_until_a_sync_reads_it():
    """An install with one organisation and no GoPhish connection yet may link a number unseen."""
    org = Org(listed(1))
    with base.SessionLocal() as s:
        s.get(m.Tenant, org.tid).gophish_api_key = None
        s.commit()
    cid = org.campaign(None)
    org.ask("POST", f"/campaigns/{cid}/link", {"external_ref": "1"})
    assert org.dates() == {"1": NOW}
    with base.SessionLocal() as s:
        s.get(m.Tenant, org.tid).gophish_api_key = "k"
        s.commit()
    org.sync()
    assert org.dates() == {"1": as_kept(OLD)}


@pytest.mark.parametrize("sync_was_quicker", [False, True])
def test_a_launch_planned_for_later_is_dated_the_day_it_goes_out(sync_was_quicker):
    org = Org()
    org.launched = {"id": 9, "status": "Queued", "launch_date": stamp(LATER), "created_date": stamp(NOW),
                    "results": []}
    if sync_was_quicker:
        org.campaign("9")
    org.ask("POST", "/manage/integration/gophish/campaigns/launch", {**LAUNCH, "launch_date": stamp(LATER)})
    assert org.dates() == {"9": as_kept(LATER)}


def test_a_planned_campaign_moves_no_score_before_it_goes_out():
    """Its age is 0 until then, and it has no event."""
    org = Org(listed(1, events=FAILED), listed(2, LATER, NOW))
    org.sync()
    assert _scores(org) == [(15.0, "Low")]


def test_a_local_runs_date_is_never_a_syncs():
    """Its age counts from its send (N3660), and it has no GoPhish number: a sync finds nothing of it. (A
    GoPhish that lists a campaign without an id is none: test_gophish_campaigns_one_at_a_time.py.)"""
    org = Org(listed(1))
    cid = org.campaign(None)
    with base.SessionLocal() as s:
        s.add(m.SimRun(campaign_id=cid, tenant_id=org.tid, created_by="x", sent_at=NOW))
        s.commit()
    org.sync()
    with base.SessionLocal() as s:
        assert s.get(m.Campaign, cid).created_at == NOW


def test_the_launch_says_the_time_in_utc():
    assert gophish_sync.launched_at({"launch_date": "2026-03-01T01:30:00+03:00"}) == datetime(
        2026, 2, 28, 22, 30, tzinfo=timezone.utc)


def test_the_guides_way_out_of_a_number_that_names_another_campaign_now():
    """docs/GoPhish_Integration.md, "When GoPhish was set up anew", for a campaign whose recipients have no
    ids: the call that links, with an empty number and a service token (it named a PATCH that no service token
    may send). GoPhish's campaign gets one of its own."""
    text = " ".join((Path(__file__).resolve().parents[3] / "docs/GoPhish_Integration.md")
                    .read_text(encoding="utf-8").split())
    assert ("take the number off it: send the call that links (above) for the old campaign with "
            "`{\"external_ref\": \"\"}`. Then press **Sync now**: GoPhish's campaign gets one of its own. "
            "What earlier syncs stored on the old campaign stays there and counts in both") in text
    org = Org(listed(1, events=FAILED))
    org.sync()
    with base.SessionLocal() as s:
        [ours] = s.query(m.Campaign.id).filter_by(tenant_id=org.tid).one()
        s.query(m.CampaignTarget).filter_by(campaign_id=ours).update({"gophish_rid": None})
        s.commit()
    recent = NOW - timedelta(hours=2)
    org.campaigns = [listed(1, recent, recent, [("Clicked Link", recent)], rid="new")]
    assert org.sync()["campaigns_date_kept"] == 1
    person, org.auth = org.auth, cases.headers_for(org.client, org.tid)
    token = org.ask("POST", "/manage/service-tokens", {"name": "link", "scopes": ["campaigns:link"],
                                                       "code": own_code(org.auth)}, 201)["token"]
    org.auth = {"Authorization": f"Bearer {token}"}
    org.ask("PATCH", f"/manage/campaigns/{ours}", {"external_ref": ""}, 403)
    org.ask("POST", f"/campaigns/{ours}/link", {"external_ref": ""})
    org.auth = person
    out = org.sync()
    assert (out["campaigns_date_kept"], out["events_ingested"]) == (0, 1)
    assert org.dates() == {"": as_kept(OLD), "1": as_kept(recent)}
    with base.SessionLocal() as s:              # Ann's new click counts in both
        clicks = s.query(m.InteractionEvent.campaign_id).filter(
            m.InteractionEvent.tenant_id == org.tid, m.InteractionEvent.occurred_at > OLD + timedelta(days=1))
        assert len(set(clicks)) == 2
