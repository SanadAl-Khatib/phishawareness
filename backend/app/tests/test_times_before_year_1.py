"""A time that no database keeps is a refusal, never a 500 (the final security review, be-data-11 and
critic-9; design call N3780). "0001-01-01T00:00:00+14:00", some programs' empty date with a local offset,
reads as a time and falls before year 1 in UTC: the conversion failed when the row was written. One such row
lost a whole events file, and the one in a campaign's planned time answered "Internal Server Error"."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.db import models as m
from app.main import app
from app.tests.accounts import headers_for

OUT_OF_REACH = ["0001-01-01T00:00:00+14:00", "0001-01-01T00:00:00+00:01", "9999-12-31T23:59:59-05:00"]
GOOD = "2026-12-01T12:00:00+03:00"


@pytest.fixture
def org(fresh_db):
    """(the organisation, a campaign, a person, a client whose errors are answers, an operator)"""
    with base.SessionLocal() as s:
        t = m.Tenant(name="Acme")
        s.add(t)
        s.flush()
        c = m.Campaign(tenant_id=t.id, name="C", tier=1, attack_vector=m.AttackVector.link_only,
                       external_ref="5")
        e = m.Employee(tenant_id=t.id, full_name="Ann", email="ann@acme.example", department="IT",
                       job_title="Clerk")
        s.add_all([c, e])
        s.commit()
        ids = t.id, c.id, e.id
    client = TestClient(app, raise_server_exceptions=False)
    return *ids, client, headers_for(client, ids[0], "operator")


def _events() -> list:
    with base.SessionLocal() as s:
        return [e.occurred_at for e in s.query(m.InteractionEvent).order_by(m.InteractionEvent.occurred_at)]


@pytest.mark.parametrize("odd", OUT_OF_REACH)
def test_a_row_of_an_events_file_is_counted_and_the_others_stored(org, odd):
    tid, cid, eid, client, auth = org
    times = (GOOD, odd, "soon", GOOD.replace("12-01", "12-02"))
    rows = "".join(f"{cid},{eid},clicked,{at}\n" for at in times)
    r = client.post(f"/api/v1/tenants/{tid}/events/csv", headers=auth,
                    files={"file": ("e.csv", "campaign_id,employee_id,event_type,occurred_at\n" + rows)})
    assert (r.status_code, r.json()) == (200, {"ingested": 2, "rejected": 2, "tenant_id": tid})
    assert _events() == [datetime(2026, 12, day, 9, tzinfo=timezone.utc) for day in (1, 2)]


@pytest.mark.parametrize("odd", OUT_OF_REACH)
def test_an_event_a_campaigns_plan_and_its_edit_are_refused_by_their_field(org, odd):
    tid, cid, eid, client, auth = org
    event = {"campaign_id": cid, "employee_id": eid, "event_type": "clicked"}
    asked = [("POST", f"/api/v1/tenants/{tid}/events", {"events": [event, {**event, "occurred_at": odd}]},
              "occurred_at"),
             ("POST", f"/api/v1/tenants/{tid}/manage/campaigns",
              {"name": "New", "tier": 1, "attack_vector": "link_only", "scheduled_at": odd}, "scheduled_at"),
             ("PATCH", f"/api/v1/tenants/{tid}/manage/campaigns/{cid}", {"scheduled_at": odd},
              "scheduled_at")]
    for method, path, body, field in asked:
        r = client.request(method, path, headers=auth, json=body)
        assert r.status_code == 422, (path, r.status_code, r.text)
        [said] = r.json()["detail"]
        assert said["loc"][-1] == field and "year" in said["msg"]
    assert _events() == []


def test_an_ordinary_time_is_kept_as_before(org):
    """In UTC; one without an offset is UTC already."""
    tid, cid, eid, client, auth = org
    event = {"campaign_id": cid, "employee_id": eid, "event_type": "clicked"}
    r = client.post(f"/api/v1/tenants/{tid}/events", headers=auth, json={"events": [
        {**event, "occurred_at": GOOD}, {**event, "occurred_at": "2026-12-01T10:00:00"}]})
    assert r.json()["ingested"] == 2
    assert _events() == [datetime(2026, 12, 1, hour, tzinfo=timezone.utc) for hour in (9, 10)]
    r = client.patch(f"/api/v1/tenants/{tid}/manage/campaigns/{cid}", headers=auth,
                     json={"scheduled_at": GOOD})
    assert datetime.fromisoformat(r.json()["scheduled_at"]) == datetime(2026, 12, 1, 9, tzinfo=timezone.utc)


@pytest.mark.parametrize("odd", OUT_OF_REACH)
def test_a_webhook_with_such_a_time_is_recorded_as_one_without(org, odd):
    tid, _, _, client, _ = org
    before = datetime.now(timezone.utc)
    r = client.post(f"/api/v1/integrations/gophish/webhook?tenant_id={tid}", json={
        "campaign_id": 5, "email": "ann@acme.example", "message": "Clicked Link", "time": odd, "details": ""})
    assert (r.status_code, r.json().get("status")) == (200, "recorded"), r.text
    [at] = _events()
    assert before <= at <= datetime.now(timezone.utc)
