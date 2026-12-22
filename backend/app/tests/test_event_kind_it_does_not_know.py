"""The MLE review's M3 (Phase 9b, chat 65; the manager's N3005): an event of a kind this version does not
know is left out, as if it were not there, wherever the events are read - and nothing fails.

The events' kind column is Enum(EventType, native_enum=False, length=30) (db/models.py): a VARCHAR on SQLite
and on Postgres with no database check, so a row of any kind can be stored, and SQLAlchemy raises
LookupError when it reads a value that is no EventType member. Phase 9c adds a new kind, "sent" (GoPhish's
"Email Sent" and 9c's own sending), with no migration (GATE1_PHASE9B.md 4.4): a rollback of the code from 9c
to 9b that keeps the database failed every reader of the column for every organisation holding such a row
- its scoring (Recompute, the nightly step, the portal's floor write, the trends), the GoPhish sync's
dedupe, the campaigns' funnel and Campaign alerts' mark, the integration panel - and the readers that count
rows in the database counted it (Manage's events per campaign, a department viewer's campaigns).

Two organisations hold the same people, campaigns and events; one of them, "Newer", holds six rows of kinds
this version does not know as well - five "bounced" and one "error_sending", both made up (since Phase 9c's
D1 this version knows "sent", the kind this test took until then: design call N3270) - written with SQL (a
Core insert binds the kind as given; EventType has no such member, so the model cannot write one). Each
reader's answer for it is the other organisation's, and the figures are derived by hand. The rows sit where
counting them would show: a campaign that holds only such a row for a person (Ann's Summer, Bo's Spring,
Cy's only row) would be a campaign scored - Ann's HRS diluted, campaigns_scored raised - and a department
viewer's campaign; every count of rows would rise; the panel's last event would be an hour later. Said once:
a WARNING naming the organisation and each kind with its count, at most once a day per organisation (N3012).

The checks are functions: each test runs one on a pair of its own (a database file of the test's own), and
every_case_at_once runs them all on one pair - also on Postgres (test_postgres.py)."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, insert, select, text

import app.db.base as base
from app.accounts import upkeep
from app.api import routes_dashboard
from app.config import settings
from app.db import models as m
from app.main import app
from app.scoring import service
from app.scoring.service import load_tenant_inputs, score_tenant_from_db
from app.tests.accounts import headers_for
from app.tests.test_upkeep_failure_names import _Heard

REPO = Path(__file__).resolve().parents[3]              # the repository: its documents
T = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)   # the campaigns' date, their known events', the scores'
LATER = T + timedelta(hours=1)                          # the unknown rows': after every known event
TOKEN = "portal-service-token-kinds-0123456789abcdef"    # test values, not secrets
SECRET = "webhook-secret-kinds-0123456789abcdef"
ANN, BO, CY = "ann@kinds.test", "bo@kinds.test", "cy@kinds.test"   # the same addresses in both organisations
DEPARTMENT = {ANN: "Finance", BO: "Finance", CY: "Sales"}
CAMPAIGNS = ("Winter", "Spring", "Summer")     # tier 1, a credential harvest, sent at T; Winter linked
GOPHISH_ID = "901"                             # Winter's campaign in GoPhish
# (person, campaign, kind, the source it came from) - the same in both organisations
KNOWN = ((ANN, "Winter", "clicked", "gophish"), (ANN, "Spring", "clicked", "beacon"),
         (ANN, "Spring", "submitted", "beacon"), (BO, "Winter", "reported", "gophish"))
# ... and in "Newer" only, at LATER: kinds no EventType holds
UNKNOWN = ((ANN, "Winter", "bounced", "gophish"), (ANN, "Spring", "bounced", "gophish"),
           (ANN, "Summer", "bounced", "gophish"), (BO, "Winter", "bounced", "gophish"),
           (CY, "Summer", "bounced", "gophish"), (BO, "Spring", "error_sending", None))
UNKNOWN_COUNTS = {"bounced": 5, "error_sending": 1}

# By hand (scoring/constants.py; engine.score_campaign, score_employee), the server's default blend of alpha
# 0.5 (the organisations set no override); every campaign sent and scored at T weighs 1 (no decay); a
# credential harvest reaches depth 2 + 15 + 5 + 5 + 10 + 30 = 67:
# * Ann clicked Winter: depth 15 - risk 15 x 1.0 = 15.0 (severity), 15 x 1.4 = 21.0 (susceptibility),
#   penetration 15/67 = 0.224; she clicked Spring and submitted: depth 15 + 30 = 45 - risk 45.0 and 63.0,
#   penetration 0.672. Average (15 + 45) / 2 = 30.0, peak 45.0: 0.5 x 45.0 + 0.5 x 30.0 = 37.5 - Moderate (25
#   to 49); susceptibility (21 + 63) / 2 = 42.0; org risk 37.5 x 1.0 (no seniority); 2 campaigns scored, both
#   engaged. Her Summer holds only a "bounced": counted, a third campaign scored at risk 0 - 32.5 and 28.0.
# * Bo only reported Winter: the protective credit, risk -10.0 on 1 of weight - clamped at 0: 0.0, Low; 1
#   campaign scored, none engaged. His Spring holds only an "error_sending": counted, 2 campaigns scored.
# * Cy has no known event: "No campaigns scored yet." - 0.0, Low; counted, his Summer's "bounced" would be 1.
EXPECTED = {ANN: (37.5, "Moderate", 42.0, 37.5, 2, 2), BO: (0.0, "Low", 0.0, 0.0, 1, 0),
            CY: (0.0, "Low", 0.0, 0.0, 0, 0)}
SUMMARIES = {ANN: "HRS 37.5/100 (Moderate); susceptibility 42/100 across 2 campaign(s). Most damaging: "
                  "Tier-1 credential_harvest (depth 45).",
             BO: "HRS 0.0/100 (Low); susceptibility 0/100 across 1 campaign(s). Most damaging: Tier-1 "
                 "credential_harvest (depth 0).",
             CY: "No campaigns scored yet."}
# (campaign, person): (depth, severity risk, susceptibility risk, penetration, reported, breached, reasons)
CAMPAIGN_SCORES = {
    ("Winter", ANN): (15.0, 15.0, 21.0, 0.224, False, False, ["clicked the link"]),
    ("Spring", ANN): (45.0, 45.0, 63.0, 0.672, False, False, ["clicked the link", "submitted the fake form"]),
    ("Winter", BO): (0.0, -10.0, 0.0, 0.0, True, False,
                     ["reported the simulation without engaging with it (protective)"]),
}


# --- the two organisations ---------------------------------------------------------------------------------
def _organisation(name: str) -> dict:
    """An organisation with the people, campaigns and KNOWN events above. Its ids: {"tid", each campaign's
    name, each person's address}."""
    with base.SessionLocal() as s:
        tenant = m.Tenant(name=name, portal_service_token=TOKEN, webhook_secret=SECRET)
        s.add(tenant)
        s.flush()
        campaigns = {title: m.Campaign(tenant_id=tenant.id, name=title, tier=1,
                                       attack_vector=m.AttackVector.credential_harvest,
                                       status=m.CampaignStatus.completed, created_at=T,
                                       external_ref=GOPHISH_ID if title == "Winter" else None)
                     for title in CAMPAIGNS}
        people = {email: m.Employee(tenant_id=tenant.id, full_name=email.split("@")[0].title(), email=email,
                                    department=DEPARTMENT[email], job_title="Clerk") for email in DEPARTMENT}
        s.add_all([*campaigns.values(), *people.values()])
        s.flush()
        for email, title, kind, source in KNOWN:
            s.add(m.InteractionEvent(tenant_id=tenant.id, campaign_id=campaigns[title].id,
                                     employee_id=people[email].id, event_type=m.EventType(kind),
                                     occurred_at=T, event_metadata={"source": source}))
        s.commit()
        return {"tid": tenant.id, **{title: c.id for title, c in campaigns.items()},
                **{email: p.id for email, p in people.items()}}


def _written_by_a_newer_version(org: dict) -> None:
    """The UNKNOWN rows - straight into the table, as a newer version wrote them. The premise, checked: the
    model cannot load them (the column's enum), and they are stored as given."""
    with base.SessionLocal() as s:
        s.execute(insert(m.InteractionEvent), [
            {"id": str(uuid.uuid4()), "tenant_id": org["tid"], "campaign_id": org[title],
             "employee_id": org[email], "event_type": kind, "occurred_at": LATER,
             "event_metadata": {"source": source} if source else None}
            for email, title, kind, source in UNKNOWN])
        s.commit()
    with base.SessionLocal() as s, pytest.raises(LookupError):
        s.scalars(select(m.InteractionEvent).where(m.InteractionEvent.tenant_id == org["tid"])).all()
    assert _unknown_rows(org) == UNKNOWN_COUNTS


def _unknown_rows(org: dict) -> dict:
    """The organisation's rows of kinds no EventType holds, by kind - read as stored text."""
    known = {k.value for k in m.EventType}
    with base.SessionLocal() as s:
        rows = s.execute(text("SELECT event_type, COUNT(*) FROM interaction_events WHERE tenant_id = :t "
                              "GROUP BY event_type"), {"t": org["tid"]}).all()
    return {kind: n for kind, n in rows if kind not in known}


def _pair(monkeypatch) -> tuple[dict, dict]:
    """(the organisation without such rows, the one with them). The server's default scoring pinned (the
    blend, alpha 0.5); no organisation said to hold such rows yet."""
    monkeypatch.setattr(settings, "HRS_AGGREGATION", "blend")
    monkeypatch.setattr(settings, "HRS_BLEND_ALPHA", 0.5)
    monkeypatch.setattr(service, "_unknown_said", {}, raising=False)    # raising=False: none before M3's fix
    known, newer = _organisation("Known"), _organisation("Newer")
    _written_by_a_newer_version(newer)
    return known, newer


@pytest.fixture
def pair(fresh_db, monkeypatch):
    return _pair(monkeypatch)


@pytest.fixture
def client(pair):
    return TestClient(app)


class _AtT(datetime):
    """A clock at T: the scoring service's (Recompute and the floor write score "now"; the warning's day) and
    the trends' dates."""
    @classmethod
    def now(cls, tz=None):
        return T.astimezone(tz) if tz is not None else T.replace(tzinfo=None)


def _at_t(monkeypatch) -> None:
    monkeypatch.setattr(service, "datetime", _AtT)
    monkeypatch.setattr(routes_dashboard, "datetime", _AtT)


def _address(org: dict) -> dict:
    """{a person's id: their address}."""
    return {org[email]: email for email in DEPARTMENT}


def _figures(org: dict, employee_scores: dict) -> dict:
    """{address: (hrs, band, susceptibility, org risk, campaigns scored, campaigns engaged)}."""
    address = _address(org)
    return {address[eid]: (es.hrs, es.hrs_band, es.susceptibility_index, es.org_risk, es.campaigns_scored,
                           es.campaigns_engaged) for eid, es in employee_scores.items()}


def _stored(org: dict) -> dict:
    """Everything the organisation's stored scores say - all but each row's id, organisation and computed_at
    - by the person's address and the campaign's name."""
    e, c = m.EmployeeScoreRow, m.CampaignScoreRow
    address, name = _address(org), {org[title]: title for title in CAMPAIGNS}
    with base.SessionLocal() as s:
        people = {address[r.employee_id]: (r.hrs, r.hrs_band, r.susceptibility_index, r.org_risk,
                                           r.campaigns_scored, r.campaigns_engaged, r.summary)
                  for r in s.scalars(select(e).where(e.tenant_id == org["tid"]))}
        campaigns = {(name[r.campaign_id], address[r.employee_id]): (
            r.compromise_depth, r.campaign_risk_severity, r.campaign_risk_susceptibility, r.penetration_ratio,
            r.reported, r.breached, r.reasons) for r in s.scalars(select(c).where(c.tenant_id == org["tid"]))}
    return {"people": people, "campaigns": campaigns}


def _as_derived(stored: dict) -> bool:
    return (stored["campaigns"] == CAMPAIGN_SCORES
            and {email: row[:6] for email, row in stored["people"].items()} == EXPECTED
            and {email: row[6] for email, row in stored["people"].items()} == SUMMARIES)


def _get(client, path: str, headers: dict):
    r = client.get(path, headers=headers)
    assert r.status_code == 200, (path, r.text)
    return r.json()


# --- the checks ---------------------------------------------------------------------------------------------
def scored_as_without(known: dict, newer: dict) -> None:
    """The scoring read (score_tenant_from_db: Recompute's, the floor write's; load_tenant_inputs: the nightly
    step's and the trends')."""
    for org in (known, newer):
        with base.SessionLocal() as s:
            employee_scores, campaign_scores = score_tenant_from_db(s, org["tid"], as_of=T)
        assert _figures(org, employee_scores) == EXPECTED
        name, address = {org[title]: title for title in CAMPAIGNS}, _address(org)
        assert {(name[cs.campaign_id], address[eid]): (
            cs.compromise_depth, cs.campaign_risk_severity, cs.campaign_risk_susceptibility,
            cs.penetration_ratio, cs.reported, cs.breached, cs.reasons)
            for eid, cs in campaign_scores} == CAMPAIGN_SCORES
        assert {address[eid]: es.summary for eid, es in employee_scores.items()} == SUMMARIES


def recompute_as_without(client, known: dict, newer: dict) -> None:
    """POST recompute - its answer and what it stores (the clock at T); the export of the stored scores."""
    exports = []
    for org in (known, newer):
        auth = headers_for(client, org["tid"], "org_admin")
        r = client.post(f"/api/v1/tenants/{org['tid']}/recompute", headers=auth)
        # by hand: Ann, Bo and Cy scored; three campaigns of theirs with known events (Ann's two, Bo's Winter)
        assert (r.status_code, r.json()) == (200, {"tenant_id": org["tid"], "employees_scored": 3,
                                                   "campaign_scores": 3}), r.text
        assert _as_derived(_stored(org))
        r = client.get(f"/api/v1/tenants/{org['tid']}/manage/export/employees.csv", headers=auth)
        assert r.status_code == 200, r.text
        exports.append(r.text)
    assert exports[0] == exports[1]
    assert "Ann,ann@kinds.test,Finance,Clerk,,37.5,Moderate,42.0,37.5,2" in exports[1]


def nightly_as_without(known: dict, newer: dict) -> None:
    """upkeep.recompute_organisation, as the nightly step calls it for each organisation: the scores and the
    organisation's audit row of the night."""
    night = T - timedelta(hours=1)                   # a night's boundary at or before the moment
    assert [upkeep.recompute_organisation(org["tid"], night, T) for org in (known, newer)] == [True, True]
    a = m.AuditLog
    for org in (known, newer):
        assert _as_derived(_stored(org))
        with base.SessionLocal() as s:
            details = s.scalars(select(a.detail).where(a.tenant_id == org["tid"], a.action == upkeep.NIGHTLY,
                                                       a.created_at >= night)).all()
        assert [(d["employees_scored"], d["campaign_scores"]) for d in details] == [(3, 3)]


def floor_write_as_without(client, known: dict, newer: dict) -> None:
    """The portal's floor write for Cy (it recomputes the whole organisation; the clock at T): its answer -
    his signal - and what it stores. By hand: his HRS 0.0 is held at the floor 35.0 - Moderate, org risk
    35.0; no campaign scored (his Summer's "bounced" would be one)."""
    answers = []
    for org in (known, newer):
        r = client.post(f"/api/v1/tenants/{org['tid']}/portal/employees/{org[CY]}/risk-floor",
                        json={"value": 35}, headers={"X-Portal-Token": TOKEN})
        assert r.status_code == 200, r.text
        answer = r.json()
        assert (answer["hrs"], answer["hrs_band"], answer["susceptibility_index"], answer["org_risk"],
                answer["campaigns_scored"], answer["campaigns_engaged"], answer["risk_floor"]) == (
            35.0, "Moderate", 0.0, 35.0, 0, 0, 35.0)
        answers.append({k: v for k, v in answer.items() if k not in ("employee_id", "organisation")})
        people = _stored(org)["people"]
        assert people[CY][:6] == (35.0, "Moderate", 0.0, 35.0, 0, 0)
        assert {email: row[:6] for email, row in people.items() if email != CY} == {
            email: row for email, row in EXPECTED.items() if email != CY}
    assert answers[0] == answers[1]


def _stamp(at: datetime) -> str:
    return at.isoformat().replace("+00:00", "Z")


def _gophish(tenant) -> list:
    """GoPhish's answer for Winter (its campaign 901): Ann was sent it and opened it - both new
    (Phase 9c, D2: "Email Sent" is a send) - and clicked: the click stored already, at the same moment."""
    return [{"id": int(GOPHISH_ID), "name": "Winter", "status": "Completed",
             "results": [{"email": ANN, "first_name": "Ann", "last_name": "Kinds", "position": "Clerk"}],
             "timeline": [{"email": ANN, "message": "Email Sent", "time": _stamp(T - timedelta(minutes=2))},
                          {"email": ANN, "message": "Email Opened", "time": _stamp(T - timedelta(minutes=1))},
                          {"email": ANN, "message": "Clicked Link", "time": _stamp(T)}]}]


def gophish_as_without(client, known: dict, newer: dict, monkeypatch) -> None:
    """The GoPhish sync of Winter (its dedupe reads what the campaign holds): the send and the open ingested,
    the click found stored already; then the same click by the webhook - a duplicate (its dedupe asks for one
    known kind). The newer version's rows stay as they are."""
    monkeypatch.setattr("app.integrations.gophish_sync.list_campaigns", _gophish)
    answers = []
    for org in (known, newer):
        r = client.post(f"/api/v1/tenants/{org['tid']}/manage/integration/gophish/sync",
                        headers=headers_for(client, org["tid"], "operator"))
        assert r.status_code == 200, r.text
        answers.append(r.json())
        body = json.dumps({"campaign_id": GOPHISH_ID, "email": ANN, "message": "Clicked Link",
                           "time": _stamp(T)}).encode()
        signature = "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
        r = client.post(f"/api/v1/integrations/gophish/webhook?tenant_id={org['tid']}", content=body,
                        headers={"X-Gophish-Signature": signature, "Content-Type": "application/json"})
        assert (r.status_code, r.json()["status"], r.json()["event_type"]) == (200, "duplicate", "clicked")
    assert answers[0] == answers[1]
    assert (answers[1]["campaigns_synced"], answers[1]["events_ingested"], answers[1]["skipped_existing"],
            answers[1]["employees_created"]) == (1, 2, 1, 0)
    assert _unknown_rows(newer) == UNKNOWN_COUNTS


def funnel_as_without(client, known: dict, newer: dict) -> None:
    """The campaigns read (the Overview's funnel: each campaign's people per kind) and Campaign alerts' mark,
    which is held to the same figures - before any recompute (no stored depth yet)."""
    zero = {"targets": 0, "opened": 0, "clicked": 0, "submitted": 0, "downloaded": 0, "reported": 0,
            "mean_depth": 0, "seen": 0, "department": None, "tier": 1, "vector": "credential_harvest"}
    # by hand: Winter - Ann clicked, Bo reported; Spring - Ann clicked and submitted; Summer - nobody
    derived = {"Winter": {**zero, "clicked": 1, "reported": 1},
               "Spring": {**zero, "clicked": 1, "submitted": 1}, "Summer": zero}
    for org in (known, newer):
        auth = headers_for(client, org["tid"], "org_admin")
        path = f"/api/v1/tenants/{org['tid']}/dashboard/campaigns"
        assert {c["name"]: {k: c[k] for k in zero} for c in _get(client, path, auth)} == derived
        shown = [{"campaign_id": org[title], "submitted": 1} for title in ("Spring", "Summer")]
        r = client.post(f"{path}/seen", json={"campaigns": shown}, headers=auth)
        assert r.status_code == 200, r.text
        # the mark: the smaller of the figure shown (1) and the read's own - Spring's 1, Summer's 0
        seen = {c["name"]: c["seen"] for c in _get(client, path, auth)}
        assert seen == {"Winter": 0, "Spring": 1, "Summer": 0}


def panel_as_without(client, known: dict, newer: dict) -> None:
    """The integration panel (Manage -> Integration): the events by source and kind, the last one's time."""
    at = _stamp(T)
    for org in (known, newer):
        j = _get(client, f"/api/v1/tenants/{org['tid']}/manage/integration/status",
                 headers_for(client, org["tid"], "org_admin"))
        sources = {x["source"]: (x["total_events"], x["events_24h"], x["last_event_at"], x["event_types"])
                   for x in j["sources"]}
        assert sources == {"gophish": (2, 0, at, {"clicked": 1, "reported": 1}),
                           "beacon": (2, 0, at, {"clicked": 1, "submitted": 1})}
        assert (j["other_events"], j["last_event_at"], j["total_campaigns"], j["linked_campaigns"]) == (
            0, at, 3, 1)


def manage_counts_as_without(client, known: dict, newer: dict) -> None:
    """Manage's campaigns: the events of each (the list), and of one in an update's answer."""
    for org in (known, newer):
        auth = headers_for(client, org["tid"], "org_admin")
        base_path = f"/api/v1/tenants/{org['tid']}/manage/campaigns"
        listed = {c["name"]: c["events"] for c in _get(client, base_path, auth)}
        assert listed == {"Winter": 2, "Spring": 2, "Summer": 0}
        r = client.patch(f"{base_path}/{org['Summer']}", json={"name": "Summer"}, headers=auth)
        assert (r.status_code, r.json()["events"]) == (200, 0), r.text


def department_viewers_as_without(client, known: dict, newer: dict) -> None:
    """A department viewer's campaigns - those an event of their people (or a target) is in: the campaigns
    read, Manage's list and the summary's count. Finance's people have known events in Winter and Spring;
    Sales' Cy none - his rows in Summer are of the newer version's kinds only."""
    for org in (known, newer):
        for department, theirs in (("Finance", ["Spring", "Winter"]), ("Sales", [])):
            viewer = headers_for(client, org["tid"], "dept_viewer", department_scope=department)
            prefix = f"/api/v1/tenants/{org['tid']}"
            dash = sorted(c["name"] for c in _get(client, f"{prefix}/dashboard/campaigns", viewer))
            manage = sorted(c["name"] for c in _get(client, f"{prefix}/manage/campaigns", viewer))
            count = _get(client, f"{prefix}/dashboard/summary", viewer)["campaigns"]
            assert (dash, manage, count) == (theirs, theirs, len(theirs)), department


def trends_as_without(client, known: dict, newer: dict) -> None:
    """The organisation's trend and a person's (the clock at T: two points, a week apart). By hand: a week
    before T nothing had happened - each of the three 0.0; at T Ann's 37.5 - the mean 12.5, nobody High or
    Critical."""
    week_before, day = (T - timedelta(days=7)).date().isoformat(), T.date().isoformat()
    for org in (known, newer):
        auth = headers_for(client, org["tid"], "org_admin")
        prefix = f"/api/v1/tenants/{org['tid']}/dashboard"
        assert _get(client, f"{prefix}/trend?weeks=2&step_days=7", auth)["points"] == [
            {"date": week_before, "mean_hrs": 0.0, "high_or_critical": 0, "n": 3},
            {"date": day, "mean_hrs": 12.5, "high_or_critical": 0, "n": 3}]
        assert _get(client, f"{prefix}/employees/{org[ANN]}/trend?weeks=2&step_days=7", auth)["points"] == [
            {"date": week_before, "hrs": 0.0, "hrs_band": "Low", "susceptibility_index": 0.0},
            {"date": day, "hrs": 37.5, "hrs_band": "Moderate", "susceptibility_index": 42.0}]


def said_line(org: dict) -> str:
    """The warning, as said for "Newer": its id, how many rows, each kind with its count - no address."""
    return (f"scoring: organisation {org['tid']} holds 6 event(s) of kinds this version does not know "
            "('bounced': 5, 'error_sending': 1) - left out of its scores and of every count and list, as if "
            "they were not there (a newer version's, read after going back to this one?); said at most once "
            "a day")


def every_case_at_once(client, monkeypatch) -> None:
    """Every check on one pair, the reads before the writes (the clock at T throughout): also run on Postgres
    (test_postgres.py) - a VARCHAR there too. Said once, for "Newer" only."""
    _at_t(monkeypatch)
    said = _Heard()
    monkeypatch.setattr(service, "log", said)
    known, newer = _pair(monkeypatch)
    scored_as_without(known, newer)
    funnel_as_without(client, known, newer)
    panel_as_without(client, known, newer)
    manage_counts_as_without(client, known, newer)
    department_viewers_as_without(client, known, newer)
    trends_as_without(client, known, newer)
    recompute_as_without(client, known, newer)
    nightly_as_without(known, newer)
    floor_write_as_without(client, known, newer)
    gophish_as_without(client, known, newer, monkeypatch)
    assert said.records == [("WARNING", said_line(newer), None)]


# --- the tests ----------------------------------------------------------------------------------------------
def test_the_scoring_read_leaves_them_out(pair):
    scored_as_without(*pair)


def test_recompute_stores_the_scores_as_without_them(client, pair, monkeypatch):
    _at_t(monkeypatch)
    recompute_as_without(client, *pair)


def test_the_nightly_step_stores_the_scores_as_without_them(pair):
    nightly_as_without(*pair)


def test_the_nightly_step_as_the_job_runs_it_stores_both_organisations(pair, monkeypatch):
    """Job._nightly: both organisations of the night stored (the step's count), no failure said. The job
    started a day before T: in its first FIRST_DAILY the step does nothing (N3003 - test_nightly_catch_up_
    waits.py), and a job started now (December, the real clock) would hold every run at T, 1 December."""
    heard = _Heard()
    monkeypatch.setattr(upkeep, "log", heard)
    monkeypatch.setattr(upkeep, "_failures", {})
    monkeypatch.setattr(settings, "NIGHTLY_RECOMPUTE", True)
    monkeypatch.setattr(settings, "NIGHTLY_RECOMPUTE_AT", "02:00")
    assert upkeep.Job(zone=timezone.utc, started=T - timedelta(days=1))._nightly(T) == 2
    assert [r for r in heard.records if r[0] != "INFO"] == []
    for org in pair:
        assert _as_derived(_stored(org))


def test_the_portals_floor_write_answers_as_without_them(client, pair, monkeypatch):
    _at_t(monkeypatch)
    floor_write_as_without(client, *pair)


def test_the_gophish_sync_of_its_campaign_works(client, pair, monkeypatch):
    gophish_as_without(client, *pair, monkeypatch)


def test_the_campaigns_funnel_and_alerts_mark_count_as_without_them(client, pair):
    funnel_as_without(client, *pair)


def test_the_integration_panel_counts_as_without_them(client, pair):
    panel_as_without(client, *pair)


def test_manages_events_per_campaign_leave_them_out(client, pair):
    manage_counts_as_without(client, *pair)


def test_manages_count_by_campaign_takes_its_conditions_by_keyword_only(pair):
    """The second review's R4: the conditions of Manage's count per campaign (manage/campaigns.py
    _counts_by_campaign) are keyword-only - they followed an optional positional `people`, so one given on its
    own was taken for the people (employee_id IN (<a condition>): refused, a 500). By hand, "Newer"'s rows
    (KNOWN and UNKNOWN above) per campaign: of the kinds this version knows, Winter 2 (Ann's click, Bo's
    report), Spring 2 (Ann's click and submission), Summer none - not listed; Ann's alone, Winter 1 and Spring
    2; with no condition every row counts - Winter 4 (and Ann's and Bo's "bounced"), Spring 4 (and Ann's
    "bounced", Bo's "error_sending"), Summer 2 (Ann's and Cy's "bounced")."""
    from app.api.manage.campaigns import _counts_by_campaign
    _, newer = pair
    name = {newer[title]: title for title in CAMPAIGNS}
    ev, known = m.InteractionEvent, m.known_event_kinds()
    with base.SessionLocal() as s:
        counted = [{name[c]: n for c, n in got.items()} for got in (
            _counts_by_campaign(s, ev, newer["tid"], where=(known,)),
            _counts_by_campaign(s, ev, newer["tid"], [newer[ANN]], where=(known,)),
            _counts_by_campaign(s, ev, newer["tid"]))]
        with pytest.raises(TypeError):
            _counts_by_campaign(s, ev, newer["tid"], None, known)
    assert counted == [{"Winter": 2, "Spring": 2}, {"Winter": 1, "Spring": 2},
                       {"Winter": 4, "Spring": 4, "Summer": 2}]


def test_they_make_no_campaign_a_department_viewers(client, pair):
    department_viewers_as_without(client, *pair)


def test_the_trends_leave_them_out(client, pair, monkeypatch):
    _at_t(monkeypatch)
    trends_as_without(client, *pair)


class _Clock(datetime):
    """The scoring service's clock, moved by the test (the warning's day)."""
    at = T

    @classmethod
    def now(cls, tz=None):
        return cls.at.astimezone(tz) if tz is not None else cls.at.replace(tzinfo=None)


@contextmanager
def _looked_for():
    """The organisation of each query sent meanwhile that looks for kinds this version does not know (its
    first parameter: the organisation's id)."""
    seen = []

    def note(conn, cursor, statement, parameters, context, executemany):
        if "interaction_events" in statement and "NOT IN" in statement:
            seen.append(parameters[0])
    event.listen(base.engine, "before_cursor_execute", note)
    try:
        yield seen
    finally:
        event.remove(base.engine, "before_cursor_execute", note)


def _read(org, people=None):
    with base.SessionLocal() as s:
        load_tenant_inputs(s, org["tid"], people)


def test_it_is_said_once_a_day_naming_the_organisation_and_each_kinds_count(pair, monkeypatch):
    """A WARNING by the scoring read of a whole organisation (Recompute's, the nightly step's, the floor
    write's): at its first such read, then at most once a day while the rows are there - never for an
    organisation without them, never by a read of some of its people (a trend's). Looked for at each whole
    read until it is said - not again within its day."""
    known, newer = pair
    said = _Heard()
    monkeypatch.setattr(service, "log", said)
    monkeypatch.setattr(_Clock, "at", T)
    monkeypatch.setattr(service, "datetime", _Clock)
    read = _read
    with _looked_for() as looked:
        for at in (T, T + timedelta(hours=23, minutes=59)):     # within the day: once
            _Clock.at = at
            read(known)
            read(newer)
    assert said.records == [("WARNING", said_line(newer), None)]
    assert looked == [known["tid"], newer["tid"], known["tid"]]
    _Clock.at = T + timedelta(days=1)
    read(newer, [newer[ANN], newer[CY]])                     # some of its people only: nothing said
    read(known)
    assert len(said.records) == 1
    read(newer)                                              # a day after its line: said again
    assert said.records == [("WARNING", said_line(newer), None)] * 2
    assert all("@" not in line for _, line, _ in said.records)


def test_two_reads_at_once_say_it_once(pair, monkeypatch):
    """Two whole reads of the organisation at the same moment (the nightly step and a Recompute): both have
    looked and found the rows before either says them - one line."""
    _, newer = pair
    said = _Heard()
    monkeypatch.setattr(service, "log", said)
    both_looked, real = threading.Barrier(2, timeout=10), service.unknown_event_kinds

    def looked_then_wait(session, tenant_id):
        found = real(session, tenant_id)
        both_looked.wait()
        return found
    monkeypatch.setattr(service, "unknown_event_kinds", looked_then_wait)
    with ThreadPoolExecutor(2) as pool:
        for done in [pool.submit(_read, newer) for _ in range(2)]:
            done.result()
    assert said.records == [("WARNING", said_line(newer), None)]


def test_a_kind_is_said_on_one_line_whatever_it_holds(fresh_db, monkeypatch):
    """A stored kind is text from outside this version: a line break in it cannot forge the next log line
    (one_line, N2108's rule) - quoted, its unprintable characters as "?"."""
    said = _Heard()
    monkeypatch.setattr(service, "log", said)
    monkeypatch.setattr(service, "_unknown_said", {}, raising=False)
    org = _organisation("Odd")
    with base.SessionLocal() as s:
        s.execute(insert(m.InteractionEvent).values(
            id=str(uuid.uuid4()), tenant_id=org["tid"], campaign_id=org["Winter"], employee_id=org[ANN],
            event_type="bounced\nupkeep: a forged line", occurred_at=LATER))
        s.commit()
    with base.SessionLocal() as s:
        score_tenant_from_db(s, org["tid"], as_of=T)
    [(level, line, _)] = said.records
    assert (level, "\n" in line) == ("WARNING", False)
    assert "holds 1 event(s) of kinds this version does not know ('bounced?upkeep: a forged line': 1)" in line


class _Kept(logging.Handler):
    """Every record that reaches the logger it is added to."""

    def __init__(self):
        super().__init__(logging.WARNING)
        self.records = []

    def emit(self, record):
        self.records.append(record)


def test_the_warning_reaches_the_backends_log_stream(pair):
    """On the `phishawareness` logger (app/logging_config.py: its handler, with the time, the level and the
    logger's name), as the backend's other lines - not Python's last-resort handler (review S56c-5's rule;
    N3013)."""
    known, newer = pair
    stream, kept = logging.getLogger("phishawareness"), _Kept()
    stream.addHandler(kept)
    try:
        with base.SessionLocal() as s:
            score_tenant_from_db(s, newer["tid"], as_of=T)
    finally:
        stream.removeHandler(kept)
    assert [(r.name, r.levelname, r.getMessage()) for r in kept.records] == [
        ("phishawareness.service", "WARNING", said_line(newer))]


def test_a_campaign_or_a_person_deleted_takes_their_rows_of_such_kinds_too(client, pair):
    """Not a read (N3011): Manage's deletes remove every row of the campaign or the person - these too, else
    the foreign key would refuse the delete. (They went through before as well: the bulk delete loads no
    row.)"""
    _, newer = pair
    auth = headers_for(client, newer["tid"], "org_admin")
    prefix = f"/api/v1/tenants/{newer['tid']}/manage"
    assert client.delete(f"{prefix}/campaigns/{newer['Summer']}", headers=auth).status_code == 200
    assert _unknown_rows(newer) == {"bounced": 3, "error_sending": 1}     # Ann's and Cy's Summer gone
    assert client.delete(f"{prefix}/employees/{newer[BO]}", headers=auth).status_code == 200
    assert _unknown_rows(newer) == {"bounced": 2}                         # Bo's two gone: Ann's two stay


def test_every_case_at_once(fresh_db, monkeypatch):
    every_case_at_once(TestClient(app), monkeypatch)


def test_the_administrators_guide_names_the_warning():
    """The kinds builder's found item (N3010-N3012): docs/Administration.md, where it says how a score is
    combined, says that events of a kind this version does not know are left out, and names the warning -
    its words and its day as the code has them (service.UNKNOWN_SAID_EVERY; the line's own format, which
    said_line above holds to what is said)."""
    guide = " ".join((REPO / "docs" / "Administration.md").read_text(encoding="utf-8").split())
    start = guide.index("## Score calibration (HRS aggregation)")
    section = guide[start:guide.index("## Serving the console")]
    assert service.UNKNOWN_SAID_EVERY == timedelta(days=1)
    assert ("Events of a kind this version does not know - a newer version's, read after going back to this "
            "one - are left out of every score, count and list, as if they were not there: a campaign in "
            "which a person has only such events is not scored for them, and nothing fails. When an "
            "organisation's scores are recomputed (**Recompute**, the nightly recompute, the portal's floor "
            "write), the server log says so in a WARNING - at most once a day per organisation, by each "
            "server process: `scoring: organisation ... holds N event(s) of kinds this version does not know "
            "(...)`, each kind with its count; never a person or a secret.") in section
    code = (REPO / "backend" / "app" / "scoring" / "service.py").read_text(encoding="utf-8")
    assert '"scoring: organisation %s holds %d event(s) of kinds this version does not know (%s) - "' in code
