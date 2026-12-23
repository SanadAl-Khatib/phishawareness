"""Phase 9c, R7 (PLAN_PHASE9C_BUILD.md section 7; N3124; SR-01, TR-04): the events API (POST
/api/v1/tenants/{tid}/events - which takes event_metadata from the caller) and its CSV (.../events/csv)
count an event for a local run's campaign as rejected, whatever the run's state, and store nothing of it:
a local run's events come only from the landing route, the beacon, the inbox's open and report, and the
send. A batch's other events are stored as before, and the audit row counts the rejected ones.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func

import app.db.base as base
from app.accounts import service_tokens
from app.db import models as m
from app.main import app
from app.tests.local_runs import make_run, organisation, person, runs_path, sent_run, signed_in

EVENTS = "/api/v1/tenants/{}/events"


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


@pytest.fixture
def acme(fresh_db):
    return organisation("Acme")


@pytest.fixture
def operator(acme):
    return signed_in(acme, "operator")[0]


def _token(tid, scopes=("events:write",)):
    with base.SessionLocal() as s:
        token, _ = service_tokens.issue(s, tid, "the import script", list(scopes),
                                        created_by="admin@acme.example")
        s.commit()
    return {"Authorization": f"Bearer {token}"}


def _run(client, tid, auth, state):
    """A local run of one person in `state` - made (draft), sent (running), sent then halted or completed:
    (its id, its person's id)."""
    ann = person(tid, "Ann Lee")
    if state == "draft":
        return make_run(client, tid, auth, [ann])["id"], ann
    run = sent_run(client, tid, auth, [ann])
    if state != "running":
        how = "halt" if state == "halted" else "complete"
        assert client.post(runs_path(tid, f"/{run['id']}/{how}"), headers=auth).status_code == 200
    return run["id"], ann


def _campaign(client, tid, auth) -> str:
    """A campaign of Manage's - not a local run."""
    r = client.post(f"/api/v1/tenants/{tid}/manage/campaigns", headers=auth,
                    json={"name": "Autumn", "tier": 2, "attack_vector": "credential_harvest"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _events(campaign_id):
    """The campaign's events: (kind, its metadata's source) each, sorted."""
    with base.SessionLocal() as s:
        return sorted((e.event_type.value, (e.event_metadata or {}).get("source"))
                      for e in s.query(m.InteractionEvent).filter_by(campaign_id=campaign_id))


def _audit(action):
    with base.SessionLocal() as s:
        rows = s.query(m.AuditLog).filter_by(action=action).order_by(m.AuditLog.created_at)
        return [a.detail for a in rows]


def _batch(*events):
    return {"events": [{"campaign_id": cid, "employee_id": eid, "event_type": kind,
                        "event_metadata": {"source": "landing"}} for cid, eid, kind in events]}


def _csv(*rows):
    lines = ["campaign_id,employee_id,event_type"] + [",".join(row) for row in rows]
    return {"file": ("events.csv", ("\n".join(lines) + "\n").encode(), "text/csv")}


# --- the events API -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("state", ["draft", "running", "halted", "completed"])
def test_an_events_tokens_events_for_a_local_run_are_rejected(client, acme, operator, state):
    """Even an event that says it came from the landing route ("source": "landing")."""
    run_id, ann = _run(client, acme, operator, state)
    before = _events(run_id)
    r = client.post(EVENTS.format(acme), headers=_token(acme),
                    json=_batch((run_id, ann, "clicked"), (run_id, ann, "submitted"),
                                (run_id, ann, "reported")))
    assert r.status_code == 200, r.text
    assert r.json() == {"ingested": 0, "rejected": 3, "tenant_id": acme}
    assert _events(run_id) == before
    assert _audit("ingest_events") == [{"count": 0, "rejected": 3}]


@pytest.mark.parametrize("who", ["org_admin", "operator"])
def test_a_console_accounts_events_for_a_local_run_are_rejected_too(client, acme, operator, who):
    run_id, ann = _run(client, acme, operator, "running")
    before = _events(run_id)
    r = client.post(EVENTS.format(acme), headers=signed_in(acme, who)[0],
                    json=_batch((run_id, ann, "clicked")))
    assert (r.status_code, r.json()) == (200, {"ingested": 0, "rejected": 1, "tenant_id": acme})
    assert _events(run_id) == before


def test_a_batchs_other_events_are_stored_as_before(client, acme, operator):
    run_id, ann = _run(client, acme, operator, "running")
    other = _campaign(client, acme, operator)
    bob = person(acme, "Bob Ray")
    before = _events(run_id)
    r = client.post(EVENTS.format(acme), headers=_token(acme),
                    json=_batch((other, bob, "clicked"), (run_id, ann, "clicked"), (other, ann, "opened")))
    assert r.json() == {"ingested": 2, "rejected": 1, "tenant_id": acme}
    assert _events(run_id) == before
    assert _events(other) == [("clicked", "landing"), ("opened", "landing")]
    assert _audit("ingest_events") == [{"count": 2, "rejected": 1}]


# --- its CSV ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("state", ["draft", "running", "halted", "completed"])
def test_a_csv_row_for_a_local_run_is_rejected(client, acme, operator, state):
    run_id, ann = _run(client, acme, operator, state)
    other = _campaign(client, acme, operator)
    before = _events(run_id)
    r = client.post(f"{EVENTS.format(acme)}/csv", headers=_token(acme),
                    files=_csv((run_id, ann, "clicked"), (other, ann, "clicked"), (run_id, ann, "submitted")))
    assert r.status_code == 200, r.text
    assert r.json() == {"ingested": 1, "rejected": 2, "tenant_id": acme}
    assert _events(run_id) == before
    assert _events(other) == [("clicked", None)]
    assert _audit("ingest_csv") == [{"ingested": 1, "rejected": 2}]


def test_another_organisations_local_run_is_rejected_as_before(client, acme, operator):
    """Tenancy first, as before: another organisation's run is not this one's campaign either."""
    contoso = organisation("Contoso")
    run_id, ann = _run(client, contoso, signed_in(contoso, "operator")[0], "running")
    before = _events(run_id)
    r = client.post(EVENTS.format(acme), headers=_token(acme), json=_batch((run_id, ann, "clicked")))
    assert r.json() == {"ingested": 0, "rejected": 1, "tenant_id": acme}
    assert _events(run_id) == before


@pytest.mark.parametrize("path", ["json", "csv"])
def test_another_organisations_campaign_is_rejected_as_before(client, acme, operator, path):
    contoso = organisation("Contoso")
    theirs = _campaign(client, contoso, signed_in(contoso, "operator")[0])
    ann = person(acme, "Ann Lee")
    if path == "json":
        r = client.post(EVENTS.format(acme), headers=_token(acme), json=_batch((theirs, ann, "clicked")))
    else:
        r = client.post(f"{EVENTS.format(acme)}/csv", headers=_token(acme),
                        files=_csv((theirs, ann, "clicked")))
    assert r.json() == {"ingested": 0, "rejected": 1, "tenant_id": acme}
    assert _events(theirs) == []


def test_the_run_still_records_from_its_own_landing_route(client, acme, operator):
    """What the events API may not do, the run's own link still does: a click from the landing route."""
    run_id, ann = _run(client, acme, operator, "running")
    with base.SessionLocal() as s:
        rid = s.query(m.CampaignTarget.gophish_rid).filter_by(campaign_id=run_id, employee_id=ann).scalar()
    landing = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000))
    r = landing.get(f"/sim/l?rid={rid}")
    assert r.status_code == 200, r.text
    with base.SessionLocal() as s:
        clicks = s.query(func.count(m.InteractionEvent.id)).filter_by(
            campaign_id=run_id, event_type=m.EventType.clicked).scalar()
    assert clicks == 1
