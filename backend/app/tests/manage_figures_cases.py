"""Manage -> Campaigns' figures of each campaign (Phase 9c, D3 - decision 27 (1); the manager's call N3328),
shared by the SQLite tests (test_manage_campaign_figures.py) and test_postgres.py. Each case makes its own
organisation (Postgres's database is shared and outlives a run).

By hand, the organisation's events (Ann and Cy in Finance, Bo in Sales):
* Winter - GoPhish's: Ann sent twice (a campaign sent again) and Bo once; Ann opened once, clicked twice,
  and her page's dwell came three times (40 s, 70 s, 95 s: a dwell is kept when it beats the longest one);
  Bo's dwell once. Sent 2 (people). Events: 1 open + 2 clicks + 2 people with a dwell = 5.
* Spring - Ann again, a dwell twice; nobody's send is on record, so nobody can say how many were sent it: sent
  None (never a 0 for people who were plainly sent it - the tenth adversarial check's sends-2), events 1.
* Launched - Ann and Bo are its recipients, and nothing was told of anyone: sent None, events 0.
* Autumn - Cy sent, and nothing else of anyone's. Sent 1, events 0.
* Summer - nothing, and nobody is its recipient. Sent 0, events 0.

For Finance's viewer (Ann and Cy): Winter sent 1, events 1 + 2 + 1 = 4; Spring, Launched and Autumn as above;
Summer reached none of their people, so it is not listed."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

import app.db.base as base
from app.db import models as m
from app.main import app
from app.tests.accounts import headers_for

T = datetime(2026, 11, 20, 9, 0, tzinfo=timezone.utc)
PEOPLE = {"Ann": "Finance", "Bo": "Sales", "Cy": "Finance"}
EVENTS = {"Winter": [("Ann", "sent"), ("Ann", "sent"), ("Bo", "sent"), ("Ann", "opened"),
                     ("Ann", "clicked"), ("Ann", "clicked"),
                     ("Ann", "dwell"), ("Ann", "dwell"), ("Ann", "dwell"), ("Bo", "dwell")],
          "Spring": [("Ann", "dwell"), ("Ann", "dwell")], "Autumn": [("Cy", "sent")], "Summer": [],
          "Launched": []}
RECIPIENTS = {"Launched": ["Ann", "Bo"]}
# {campaign: (events, sent)} - the module's docstring
FIGURES = {"Winter": (5, 2), "Spring": (1, None), "Launched": (0, None), "Autumn": (0, 1), "Summer": (0, 0)}
FINANCES = {"Winter": (4, 1), "Spring": (1, None), "Launched": (0, None), "Autumn": (0, 1)}


def organisation() -> dict:
    """The organisation above: its id and each campaign's and person's, by name."""
    mark = uuid.uuid4().hex[:8]
    with base.SessionLocal() as s:
        tenant = m.Tenant(name=f"Figures {mark}")
        s.add(tenant)
        s.flush()
        people = {name: m.Employee(tenant_id=tenant.id, full_name=name, email=f"{name}.{mark}@acme.example",
                                   department=department, job_title="Clerk")
                  for name, department in PEOPLE.items()}
        campaigns = {name: m.Campaign(tenant_id=tenant.id, name=name, tier=1,
                                      attack_vector=m.AttackVector.credential_harvest,
                                      status=m.CampaignStatus.running) for name in EVENTS}
        s.add_all([*people.values(), *campaigns.values()])
        s.flush()
        s.add_all(m.InteractionEvent(tenant_id=tenant.id, campaign_id=campaigns[name].id,
                                     employee_id=people[who].id, event_type=m.EventType(kind),
                                     value=40.0 + n if kind == "dwell" else None,
                                     occurred_at=T + timedelta(minutes=n),
                                     event_metadata={"source": "beacon" if kind == "dwell" else "gophish"})
                  for name, told in EVENTS.items() for n, (who, kind) in enumerate(told))
        s.add_all(m.CampaignTarget(tenant_id=tenant.id, campaign_id=campaigns[name].id, effective_tier=1,
                                   employee_id=people[who].id,
                                   assigned_vector=m.AttackVector.credential_harvest)
                  for name, theirs in RECIPIENTS.items() for who in theirs)
        s.commit()
        return {"tid": tenant.id, **{name: c.id for name, c in campaigns.items()},
                **{name: e.id for name, e in people.items()}}


def figures(client: TestClient, tid: str, headers: dict) -> dict:
    """Manage's list: {campaign: (events, sent)}."""
    r = client.get(f"/api/v1/tenants/{tid}/manage/campaigns", headers=headers)
    assert r.status_code == 200, r.text
    return {c["name"]: (c["events"], c["sent"]) for c in r.json()}


def the_list_counts_sends_apart_and_a_persons_dwell_once() -> None:
    client, org, other = TestClient(app), organisation(), organisation()
    assert figures(client, org["tid"], headers_for(client, org["tid"], "operator")) == FIGURES
    # the other organisation's rows are its own
    assert figures(client, other["tid"], headers_for(client, other["tid"], "operator")) == FIGURES


def a_department_viewers_figures_are_of_their_people() -> None:
    client, org = TestClient(app), organisation()
    viewer = headers_for(client, org["tid"], "dept_viewer", department_scope="Finance")
    assert figures(client, org["tid"], viewer) == FINANCES


def an_edits_answer_counts_as_the_list() -> None:
    client, org = TestClient(app), organisation()
    operator = headers_for(client, org["tid"], "operator")
    path = f"/api/v1/tenants/{org['tid']}/manage/campaigns"
    for name, want in FIGURES.items():
        r = client.patch(f"{path}/{org[name]}", json={"name": name}, headers=operator)
        assert (r.status_code, r.json()["events"], r.json()["sent"]) == (200, *want), r.text
    r = client.post(path, json={"name": "New", "tier": 1, "attack_vector": "link_only"}, headers=operator)
    assert (r.status_code, r.json()["events"], r.json()["sent"]) == (201, 0, 0), r.text


CASES = [the_list_counts_sends_apart_and_a_persons_dwell_once,
         a_department_viewers_figures_are_of_their_people, an_edits_answer_counts_as_the_list]
