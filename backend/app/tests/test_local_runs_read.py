"""Phase 9c, R1 (PLAN_PHASE9C_BUILD.md section 7; decision 42 (1); SR-05): an organisation's local runs read -
GET /api/v1/tenants/{tid}/sim/runs, its list, and GET .../sim/runs/{id}, one run (`Run`, as the create
answers it).

The list's row is {id, name, tier, vector, status, people (how many), created_at, sent_at}, newest first, in a
fixed number of queries whatever the number of runs; it holds the organisation's local runs only - never a
campaign that is not one, never another organisation's. One run is found by its id AND the organisation in
the path: another organisation's run, or a campaign that is not a local run, is 404 (tenancy - another
organisation's ids 404, section 12). The managers only: a department viewer gets 403 (decision 42 (1)). No
read carries a rid (decision 20: the rid is the traced link's).
"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

import app.db.base as base
from app.api import sim_runs
from app.db import models as m
from app.main import app
from app.tests.local_runs import organisation, person, runs_path, signed_in

ROW_FIELDS = {"id", "name", "tier", "vector", "status", "people", "created_at", "sent_at"}
T0 = datetime(2026, 12, 19, 9, 0, tzinfo=timezone.utc)


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


@pytest.fixture
def acme(fresh_db):
    return organisation("Acme")


@pytest.fixture
def operator(acme):
    return signed_in(acme, "operator")


@pytest.fixture
def clock(monkeypatch):
    now = [T0]
    monkeypatch.setattr(sim_runs, "_now", lambda: now[0])
    return now


def _make(client, tenant_id, auth, name="Spring check", **kw):
    body = {"name": name, "tier": 2, "vector": "credential_harvest", **kw}
    r = client.post(runs_path(tenant_id), headers=auth, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _rids():
    with base.SessionLocal() as s:
        return [t.gophish_rid for t in s.query(m.CampaignTarget)]


def _plain_campaign(tenant_id):
    """A campaign that is not a local run - as Manage or a GoPhish link makes one."""
    with base.SessionLocal() as s:
        c = m.Campaign(tenant_id=tenant_id, name="GoPhish spring", tier=1,
                       attack_vector=m.AttackVector.credential_harvest)
        s.add(c)
        s.commit()
        return c.id


def _selects(fn):
    n = [0]

    def _one(_conn, _cur, statement, *_a, **_k):
        if statement.lstrip().upper().startswith("SELECT"):
            n[0] += 1
    event.listen(base.engine, "before_cursor_execute", _one)
    try:
        fn()
    finally:
        event.remove(base.engine, "before_cursor_execute", _one)
    return n[0]


# --- the list ------------------------------------------------------------------------------------------
def test_the_list_names_each_local_run_newest_first_with_how_many_people_it_has(client, acme, operator,
                                                                                 clock):
    auth, _ = operator
    older = _make(client, acme, auth, name="Older", employee_ids=[person(acme), person(acme)])
    clock[0] = T0 + timedelta(minutes=5)
    for _ in range(3):
        person(acme, department="Sales")
    newer = _make(client, acme, auth, name="Newer", department="Sales", vector="link_only", tier=1)
    r = client.get(runs_path(acme), headers=auth)
    assert r.status_code == 200, r.text
    assert all(set(row) == ROW_FIELDS for row in r.json())
    assert r.json() == [
        {"id": newer["id"], "name": "Newer", "tier": 1, "vector": "link_only", "status": "draft", "people": 3,
         "created_at": newer["created_at"], "sent_at": None},
        {"id": older["id"], "name": "Older", "tier": 2, "vector": "credential_harvest", "status": "draft",
         "people": 2, "created_at": older["created_at"], "sent_at": None}]
    assert datetime.fromisoformat(r.json()[0]["created_at"]) == T0 + timedelta(minutes=5)


def test_the_list_holds_this_organisations_local_runs_only(client, acme, operator):
    bolt = organisation("Bolt")
    _make(client, bolt, signed_in(bolt, "operator")[0], employee_ids=[person(bolt)])
    _plain_campaign(acme)
    ours = _make(client, acme, operator[0], employee_ids=[person(acme)])
    r = client.get(runs_path(acme), headers=operator[0])
    assert [row["id"] for row in r.json()] == [ours["id"]]


def test_an_organisation_without_runs_lists_none(client, acme, operator):
    r = client.get(runs_path(acme), headers=operator[0])
    assert (r.status_code, r.json()) == (200, [])


def test_the_list_costs_the_same_for_more_runs(client, acme, operator):
    auth, _ = operator

    def read():
        r = client.get(runs_path(acme), headers=auth)
        assert r.status_code == 200, r.text
        return r

    _make(client, acme, auth, employee_ids=[person(acme)])
    one = _selects(read)
    for _ in range(3):
        _make(client, acme, auth, employee_ids=[person(acme), person(acme)])
    assert _selects(read) == one


# --- one run -------------------------------------------------------------------------------------------
def test_one_run_reads_as_the_create_answered_it(client, acme, operator):
    made = _make(client, acme, operator[0], tier=3, employee_ids=[person(acme, "Bo"), person(acme, "Al")])
    r = client.get(runs_path(acme, f"/{made['id']}"), headers=operator[0])
    assert (r.status_code, r.json()) == (200, made)


def test_one_run_lists_its_own_people_only(client, acme, operator):
    """Two runs of the same people: each lists them once, with its own tier."""
    ann, bob = person(acme, "Ann"), person(acme, "Bob")
    first = _make(client, acme, operator[0], tier=1, employee_ids=[ann, bob])
    _make(client, acme, operator[0], tier=2, employee_ids=[ann, bob])
    r = client.get(runs_path(acme, f"/{first['id']}"), headers=operator[0])
    assert [(p["employee_id"], p["effective_tier"]) for p in r.json()["people"]] == [(ann, 1), (bob, 1)]


def test_another_organisations_run_is_not_found(client, acme, operator):
    bolt = organisation("Bolt")
    theirs = _make(client, bolt, signed_in(bolt, "operator")[0], employee_ids=[person(bolt)])
    r = client.get(runs_path(acme, f"/{theirs['id']}"), headers=operator[0])
    assert (r.status_code, r.json()) == (404, {"detail": sim_runs.RUN_NOT_FOUND})
    boss, _ = signed_in(None, "super_admin")          # the super admin too: the run is Bolt's, not Acme's
    assert client.get(runs_path(acme, f"/{theirs['id']}"), headers=boss).status_code == 404
    assert client.get(runs_path(bolt, f"/{theirs['id']}"), headers=boss).status_code == 200


def test_a_campaign_that_is_not_a_local_run_is_not_found(client, acme, operator):
    r = client.get(runs_path(acme, f"/{_plain_campaign(acme)}"), headers=operator[0])
    assert (r.status_code, r.json()) == (404, {"detail": sim_runs.RUN_NOT_FOUND})


def test_no_read_carries_a_rid(client, acme, operator):
    made = _make(client, acme, operator[0], employee_ids=[person(acme) for _ in range(3)])
    answers = [client.get(runs_path(acme), headers=operator[0]),
               client.get(runs_path(acme, f"/{made['id']}"), headers=operator[0])]
    rids = _rids()
    assert len(rids) == 3
    for answer in answers:
        assert answer.status_code == 200
        assert not any(rid in answer.text for rid in rids)


# --- who may -------------------------------------------------------------------------------------------
@pytest.mark.parametrize("role", ["org_admin", "operator", "super_admin"])
def test_the_managers_may_read_the_runs(client, acme, operator, role):
    made = _make(client, acme, operator[0], employee_ids=[person(acme)])
    auth, _ = signed_in(None if role == "super_admin" else acme, role)
    assert client.get(runs_path(acme), headers=auth).status_code == 200
    assert client.get(runs_path(acme, f"/{made['id']}"), headers=auth).status_code == 200


def test_a_department_viewer_reads_no_run(client, acme, operator):
    made = _make(client, acme, operator[0], employee_ids=[person(acme)])     # in the viewer's Finance
    auth, _ = signed_in(acme, "dept_viewer")
    assert client.get(runs_path(acme), headers=auth).status_code == 403
    assert client.get(runs_path(acme, f"/{made['id']}"), headers=auth).status_code == 403


def test_signed_out_and_another_organisations_manager_read_nothing(client, acme, operator):
    made = _make(client, acme, operator[0], employee_ids=[person(acme)])
    stranger, _ = signed_in(organisation("Bolt"), "org_admin")
    for path in (runs_path(acme), runs_path(acme, f"/{made['id']}")):
        assert client.get(path).status_code == 401
        assert client.get(path, headers=stranger).status_code == 403


def test_the_list_of_an_organisation_that_does_not_exist_is_not_found(client, fresh_db):
    auth, _ = signed_in(None, "super_admin")
    r = client.get(runs_path("no-such-organisation"), headers=auth)
    assert (r.status_code, r.json()) == (404, {"detail": "tenant not found"})
