"""Phase 9c, D2 - GoPhish's "Email Sent" is a send (PLAN_PHASE9C_BUILD.md section 9; decisions 26 (1) and 28
(1); GATE1_PHASE9C.md section 5): the webhook and the sync record it as EventType.sent - who was sent the
campaign, and when - where both dropped it before ("no scoring signal"). The first sync after the upgrade
back-fills the sends of past campaigns, each at its own time; a second one stores nothing twice, and
neither does a sync of a send the webhook brought. "Error Sending Email" is no send; the events API and its
CSV still take none (26 (1)).

The engine's rule is D1's (test_ignored_campaigns.py): a campaign whose only events are sends moves nothing
in the HRS and counts in the Susceptibility Index as a 0 once 7 days have passed since its send - held here
end to end, once from a delivery and once from a sync.

By hand (scoring/constants.py): Winter, a Tier 1 credential harvest Ann clicked - depth 15; r 15 (HRS), 21
(SI) - is 180 days old a week after the send S: weight 0.5. Spring, sent at S and ignored, is 7 days old
then: weight 0.5 ** (7 / 180) = 0.9734. HRS 15 x 0.5 / max(0.5, 1) = 7.5, Low, whatever was sent (scored,
Spring would make the average 7.5 / 1.4734 = 5.1); SI 21 x 0.5 = 10.5 before, 10.5 / (0.5 + 0.9734) = 7.1
once Spring counts."""
from __future__ import annotations

import io
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.db import models as m
from app.integrations import gophish_sync, gophish_webhook
from app.main import app
from app.scoring import service
from app.tests.accounts import headers_for

UTC = timezone.utc
S = datetime(2026, 11, 2, 9, 0, 0, 123456, tzinfo=UTC)     # GoPhish's send of Spring to Ann
WEEK = timedelta(days=7)
WINTER = S + WEEK - timedelta(days=180)
ANN, BO = "ann.gp@acme.example", "bo.gp@acme.example"


class _Clock(datetime):
    """The scoring service's clock (Recompute scores "now")."""
    at = S

    @classmethod
    def now(cls, tz=None):
        return cls.at.astimezone(tz) if tz is not None else cls.at.replace(tzinfo=None)


@pytest.fixture
def client(fresh_db, monkeypatch):
    monkeypatch.setattr(service, "datetime", _Clock)
    monkeypatch.setattr(_Clock, "at", S)
    return TestClient(app)


def _stamp(at: datetime) -> str:
    return at.isoformat().replace("+00:00", "Z")


def _organisation() -> dict:
    """Ann and Bo; Winter (GoPhish's 901), which Ann clicked at its date; Spring (GoPhish's 902), dated S,
    with nothing of anyone's. Their ids, by name."""
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Acme")
        s.add(tenant)
        s.flush()
        people = [m.Employee(tenant_id=tenant.id, full_name=name, email=email, department="Finance",
                             job_title="Clerk") for name, email in (("Ann", ANN), ("Bo", BO))]
        campaigns = [m.Campaign(tenant_id=tenant.id, name=name, tier=1, external_ref=ref, created_at=at,
                                attack_vector=m.AttackVector.credential_harvest,
                                status=m.CampaignStatus.running)
                     for name, ref, at in (("Winter", "901", WINTER), ("Spring", "902", S))]
        s.add_all(people + campaigns)
        s.flush()
        s.add(m.InteractionEvent(tenant_id=tenant.id, campaign_id=campaigns[0].id, employee_id=people[0].id,
                                 event_type=m.EventType.clicked, occurred_at=WINTER,
                                 event_metadata={"source": "gophish"}))
        s.commit()
        return {"tid": tenant.id, "Ann": people[0].id, "Bo": people[1].id, "Winter": campaigns[0].id,
                "Spring": campaigns[1].id}


def _deliver(client, org: dict, message: str = "Email Sent", *, email: str = ANN, at: datetime = S,
             campaign: int = 902, details="") -> dict:
    """A webhook of GoPhish's - an "Email Sent" carries no details, so no rid: its person is known by their
    address."""
    r = client.post(f"/api/v1/integrations/gophish/webhook?tenant_id={org['tid']}",
                    json={"campaign_id": campaign, "email": email, "message": message, "time": _stamp(at),
                          "details": details})
    assert r.status_code == 200, r.text
    return r.json()


def _sync(client, org: dict, monkeypatch, *campaigns: dict) -> tuple:
    """Sync now, GoPhish listing `campaigns`: the events ingested and those already known."""
    monkeypatch.setattr(gophish_sync, "list_campaigns", lambda tenant: list(campaigns))
    r = client.post(f"/api/v1/tenants/{org['tid']}/manage/integration/gophish/sync",
                    headers=headers_for(client, org["tid"], "operator"))
    assert r.status_code == 200, r.text
    return r.json()["events_ingested"], r.json()["skipped_existing"]


def _listed(gid: int, *timeline: tuple, people=((ANN, "rid-ann"), (BO, "rid-bo"))) -> dict:
    """A campaign as GoPhish lists it: its recipients with their rids, and its timeline - which opens with
    "Campaign Created", nobody's."""
    return {"id": gid, "name": f"GoPhish {gid}", "status": "Completed",
            "results": [{"id": rid, "email": email, "first_name": "P"} for email, rid in people],
            "timeline": [{"email": "", "message": "Campaign Created", "time": _stamp(S - WEEK)}]
            + [{"email": email, "message": message, "time": _stamp(at), "details": ""}
               for email, message, at in timeline]}


def _events(org: dict, name: str) -> list[tuple]:
    """A campaign's events: (whose, kind, when, their source, GoPhish's own word), oldest first."""
    who = {org["Ann"]: "Ann", org["Bo"]: "Bo"}
    e = m.InteractionEvent
    with base.SessionLocal() as s:
        return [(who[r.employee_id], r.event_type.value, r.occurred_at, r.event_metadata["source"],
                 r.event_metadata.get("gophish_event"))
                for r in s.query(e).filter_by(campaign_id=org[name]).order_by(e.occurred_at, e.employee_id)]


# --- the webhook -------------------------------------------------------------------------------------------
def test_a_delivered_email_sent_is_recorded_as_a_send(client):
    org = _organisation()
    got = _deliver(client, org)
    assert got == {"status": "recorded", "event_type": "sent", "campaign_id": org["Spring"],
                   "employee_id": org["Ann"]}
    assert _events(org, "Spring") == [("Ann", "sent", S, "gophish", "Email Sent")]
    assert _deliver(client, org)["status"] == "duplicate"                       # GoPhish's retry
    assert len(_events(org, "Spring")) == 1
    with base.SessionLocal() as s:
        # she is one of its recipients from now on - her rid comes with the sync, the launch or a click
        assert [(t.employee_id, t.gophish_rid) for t in
                s.query(m.CampaignTarget).filter_by(campaign_id=org["Spring"])] == [(org["Ann"], None)]
        assert [a.detail for a in s.query(m.AuditLog).filter_by(tenant_id=org["tid"],
                                                                action="ingest_gophish_event")] == [
            {"event": "sent", "campaign": org["Spring"], "employee": org["Ann"]}]


@pytest.mark.parametrize("message", ["Error Sending Email", "Proxied request", "Campaign Created"])
def test_what_is_no_send_is_still_only_acknowledged(client, message):
    org = _organisation()
    assert _deliver(client, org, message)["status"] == "ignored"
    assert _events(org, "Spring") == []


# --- the sync ----------------------------------------------------------------------------------------------
def test_the_first_sync_back_fills_past_sends_and_a_second_stores_nothing_twice(client, monkeypatch):
    """Winter as 9b left it: Ann's click stored, nobody's send. GoPhish's timeline holds both sends (Bo's an
    hour after Ann's), an error before Bo's, and the click."""
    org = _organisation()
    first, second = WINTER - timedelta(hours=2), WINTER - timedelta(hours=1)
    winter = _listed(901, (ANN, "Email Sent", first), (BO, "Error Sending Email", first),
                     (BO, "Email Sent", second), (ANN, "Clicked Link", WINTER))
    assert _sync(client, org, monkeypatch, winter) == (2, 1)
    want = [("Ann", "sent", first, "gophish", "Email Sent"), ("Bo", "sent", second, "gophish", "Email Sent"),
            ("Ann", "clicked", WINTER, "gophish", None)]
    assert _events(org, "Winter") == want
    assert _sync(client, org, monkeypatch, winter) == (0, 3)
    assert _events(org, "Winter") == want


def test_a_send_told_by_both_is_stored_once(client, monkeypatch):
    org = _organisation()
    assert _deliver(client, org)["status"] == "recorded"
    spring = _listed(902, (ANN, "Email Sent", S), (BO, "Email Sent", S))
    assert _sync(client, org, monkeypatch, spring) == (1, 1)                    # Bo's is new
    assert _deliver(client, org, email=BO)["status"] == "duplicate"
    assert sorted(e[:3] for e in _events(org, "Spring")) == [("Ann", "sent", S), ("Bo", "sent", S)]


def test_the_two_maps_name_the_same_events():
    """The webhook's map and the sync's: GoPhish's word -> ours, the same five in both; what the webhook only
    acknowledges is in neither's words."""
    told = {word: kind for word, kind in gophish_webhook.EVENT_MAP.items() if kind is not None}
    assert told == gophish_sync._EVENT_MAP == {
        "Email Sent": "sent", "Email Opened": "opened", "Clicked Link": "clicked",
        "Submitted Data": "submitted", "Email Reported": "reported"}


def test_the_sync_answers_each_campaigns_sends_beside_its_other_figures():
    """The figures GoPhish's own timeline holds (the sync's details, the console's GoPhish list)."""
    spring = _listed(902, (ANN, "Email Sent", S), (BO, "Email Sent", S), (ANN, "Email Opened", S),
                     (BO, "Error Sending Email", S))
    assert gophish_sync._stats(spring) == {"sent": 2, "opened": 1, "clicked": 0, "submitted": 0,
                                           "reported": 0}


# --- the events API still takes none (decision 26 (1)) ------------------------------------------------------
def test_the_events_api_and_its_csv_take_no_send(client):
    org = _organisation()
    auth = headers_for(client, org["tid"], "operator")
    row = {"campaign_id": org["Spring"], "employee_id": org["Ann"], "event_type": "sent"}
    r = client.post(f"/api/v1/tenants/{org['tid']}/events", headers=auth, json={"events": [row]})
    assert r.status_code == 422, r.text
    csv = "campaign_id,employee_id,event_type\n" + ",".join(row.values()) + "\n"
    r = client.post(f"/api/v1/tenants/{org['tid']}/events/csv", headers=auth,
                    files={"file": ("events.csv", io.BytesIO(csv.encode()), "text/csv")})
    assert (r.status_code, r.json()["ingested"], r.json()["rejected"]) == (200, 0, 1), r.text
    assert _events(org, "Spring") == []


# --- end to end: a send moves no HRS, and lowers the SI only after 7 days -----------------------------------
def _ann(client, org: dict, at: datetime) -> tuple:
    """Recompute with the clock at `at`: Ann's stored scores - HRS, band, organisation risk, campaigns scored
    and engaged, SI, summary - and whose campaign rows are stored."""
    _Clock.at = at
    r = client.post(f"/api/v1/tenants/{org['tid']}/recompute", headers=headers_for(client, org["tid"]))
    assert r.status_code == 200, r.text
    with base.SessionLocal() as s:
        e = s.query(m.EmployeeScoreRow).filter_by(employee_id=org["Ann"]).one()
        rows = [(c.campaign_id, c.employee_id) for c in s.query(m.CampaignScoreRow)]
    assert rows == [(org["Winter"], org["Ann"])]                                # never one for a send alone
    return (e.hrs, e.hrs_band, e.org_risk, e.campaigns_scored, e.campaigns_engaged, e.susceptibility_index,
            e.summary)


@pytest.mark.parametrize("told_by", ["a delivery", "a sync"])
def test_gophishs_send_moves_no_hrs_and_lowers_the_si_only_after_7_days(client, monkeypatch, told_by):
    org = _organisation()
    moments = (S + timedelta(days=1), S + WEEK - timedelta(seconds=1), S + WEEK)
    before = [_ann(client, org, at) for at in moments]                          # Spring not told yet
    if told_by == "a delivery":
        assert _deliver(client, org)["event_type"] == "sent"
    else:
        spring = _listed(902, (ANN, "Email Sent", S), people=((ANN, "rid-ann"),))
        assert _sync(client, org, monkeypatch, spring) == (1, 0)
    after = [_ann(client, org, at) for at in moments]
    assert after[:2] == before[:2]                                     # within the week: nothing moves
    assert before[2][:6] == (7.5, "Low", 7.5, 1, 1, 10.5)
    assert after[2][:6] == (7.5, "Low", 7.5, 1, 1, 7.1)
    assert after[2][6] == ("HRS 7.5/100 (Low); susceptibility 7/100 across 1 campaign(s) and 1 ignored. "
                           "Most damaging: Tier-1 credential_harvest (depth 15).")


def test_a_send_of_someone_who_then_acted_is_no_ignored_campaign(client):
    """Ann's click on Spring makes it a scored campaign, whatever came first: two campaigns scored, none
    ignored."""
    org = _organisation()
    _deliver(client, org)
    _deliver(client, org, "Clicked Link", at=S + timedelta(hours=1), details=json.dumps(
        {"payload": {"rid": ["rid-ann"]}}))
    _Clock.at = S + WEEK
    r = client.post(f"/api/v1/tenants/{org['tid']}/recompute", headers=headers_for(client, org["tid"]))
    assert r.status_code == 200, r.text
    with base.SessionLocal() as s:
        e = s.query(m.EmployeeScoreRow).filter_by(employee_id=org["Ann"]).one()
    assert (e.campaigns_scored, e.campaigns_engaged, "ignored" in e.summary) == (2, 2, False)
