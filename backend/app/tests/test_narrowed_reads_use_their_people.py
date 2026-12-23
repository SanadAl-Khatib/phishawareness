"""Phase 9c, chat 72 - a read already narrowed to people or to a campaign never searches by the organisation
alone (the fourteenth adversarial check's backend-1; the manager's N3661).

SQLite plans without statistics (the application never runs ANALYZE), and of the terms a read gives it, it
took the index that starts with tenant_id: a poll of an open run - ten people - walked every target and every
event of the organisation - 4 to 5 seconds at 12,000 people. The organisation stays a condition of each of
these reads, and is no longer a term an index may be searched by (db/narrowed.py).

Held on the statements these reads really send: captured as the engine gives them to the driver, with their
values, and put to EXPLAIN QUERY PLAN. A plan here depends on the schema alone - there are no statistics -, so
it is the one a large organisation gets.

And the statements of Manage's two deletes and a draft's read of its run's department (chat 73, I-b: the last
check's py-1, N3725): a person's delete walked the organisation's targets four times, its events and its
scores once each, with the database's write lock held - every other writer, a sign-in's too, waited for it.
Whose rows a delete may take: delete_own_rows_cases.
"""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, inspect, select
from sqlalchemy.dialects import postgresql, sqlite

import app.db.base as base
from app.ai import prompt
from app.db import models as m
from app.db.narrowed import of_tenant
from app.main import app
from app.scoring.service import load_tenant_inputs
from app.tests.local_runs import organisation, person, runs_path, sent_run, signed_in

EVENTS, TARGETS, PEOPLE, SCORES = "interaction_events", "campaign_targets", "employees", "campaign_scores"
STEP = re.compile(r"(SEARCH|SCAN) (\w+)(?: USING (?:COVERING )?INDEX \w+)?(?: \((.*)\))?")


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


def _event(tid, campaign_id, who, kind, value=None):
    with base.SessionLocal() as s:
        s.add(m.InteractionEvent(tenant_id=tid, campaign_id=campaign_id, employee_id=who, value=value,
                                 event_type=m.EventType(kind)))
        s.commit()


@pytest.fixture
def run(client):
    """A sent run of two, one of whom clicked, stored by a Recompute: (the organisation, the operator's
    header, the run's id, the two)."""
    tid = organisation()
    people = [person(tid, "Ann Lee"), person(tid, "Bob Ray")]
    auth, _ = signed_in(tid, "operator")
    run_id = sent_run(client, tid, auth, people)["id"]
    _event(tid, run_id, people[0], "clicked")
    assert client.post(f"/api/v1/tenants/{tid}/recompute", headers=auth).status_code == 200
    return tid, auth, run_id, people


def _selects(act, kinds=("SELECT",)):
    """The SELECTs `act` sends - or the statements of `kinds` -, with their values, as the driver is given
    them."""
    seen = []

    def before(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith(kinds):
            seen.append((statement, parameters))

    event.listen(base.engine, "before_cursor_execute", before)
    try:
        act()
    finally:
        event.remove(base.engine, "before_cursor_execute", before)
    return seen


def _steps(selects):
    """Every table step of their plans: (the table, its terms - "" for a scan of the whole table)."""
    found = []
    with base.engine.connect() as c:
        assert not inspect(c).has_table("sqlite_stat1")                # no statistics, as an install has none
        for statement, values in selects:
            for row in c.exec_driver_sql("EXPLAIN QUERY PLAN " + statement, values):
                step = STEP.match(row[3])
                if step:
                    found.append((step[2], step[3] or ""))
    return found


def _get(client, auth, path):
    r = client.get(path, headers=auth)
    assert r.status_code == 200, r.text
    return r.json()


READS = {      # each read, and the tables it reads narrowed to its people or its campaign
    "the trace": ("/sim/runs/{run}/trace", {EVENTS, TARGETS, PEOPLE}),
    "the run's explanation": ("/sim/runs/{run}/explanation", {EVENTS, TARGETS, PEOPLE}),
    "the run": ("/sim/runs/{run}", {TARGETS, PEOPLE}),
    "the list of runs": ("/sim/runs", {TARGETS}),                       # to the runs' own campaigns
    "a person's explanation": ("/dashboard/employees/{who}/explanation", {EVENTS, TARGETS, PEOPLE}),
    "the score ahead": ("/dashboard/employees/{who}/explanation?as_of_days=30", {EVENTS, TARGETS, PEOPLE}),
    "the person": ("/dashboard/employees/{who}", {TARGETS, PEOPLE, SCORES}),
    # its own check of who may be seen reads the organisation's people: not one of the narrowed reads
    "a person's trend": ("/dashboard/employees/{who}/trend", {EVENTS, TARGETS}),
}


@pytest.mark.parametrize("read", READS)
def test_no_narrowed_read_searches_by_the_organisation_alone(client, run, read):
    tid, auth, run_id, people = run
    path, tables = READS[read]
    url = f"/api/v1/tenants/{tid}" + path.format(run=run_id, who=people[0])
    steps = [step for step in _steps(_selects(lambda: _get(client, auth, url))) if step[0] in tables]
    assert {table for table, _ in steps} == tables                     # it reads each of them
    assert [step for step in steps if step[1] in ("", "tenant_id=?")] == []


# each delete, and the tables it takes from; the runs' rows and messages go by the database's cascades, whose
# steps SQLite's plan of a DELETE names too
DELETES = {
    "a person's": ("/employees/{who}", {EVENTS, TARGETS, SCORES, "employee_scores", PEOPLE, "sim_messages"}),
    "a campaign's": ("/campaigns/{run}", {EVENTS, TARGETS, SCORES, "campaigns", "sim_messages", "sim_runs"}),
}


@pytest.mark.parametrize("which", DELETES)
def test_no_statement_of_a_delete_searches_by_the_organisation_alone(client, run, which):
    """The select that holds the targets, sent three times, and each DELETE."""
    tid, auth, run_id, people = run
    path, tables = DELETES[which]
    url = f"/api/v1/tenants/{tid}/manage" + path.format(run=run_id, who=people[0])

    def delete():
        assert client.delete(url, headers=auth).status_code == 200
    sent = _selects(delete, ("SELECT", "DELETE"))
    steps = [step for step in _steps(sent) if step[0] in tables]
    assert {table for table, _ in steps} == tables
    assert [step for step in steps if step[1] in ("", "tenant_id=?")] == []


def test_a_drafts_department_is_read_by_its_run(run):
    """The people of a run whose people were picked (prompt._shared_department)."""
    tid, _, run_id, _ = run
    with base.SessionLocal() as s:
        steps = _steps(_selects(lambda: prompt.context_for_run(s, tid, run_id)))
    steps = [step for step in steps if step[0] in (TARGETS, PEOPLE, "campaigns", "sim_runs")]
    assert {table for table, _ in steps} == {TARGETS, PEOPLE, "campaigns", "sim_runs"}
    assert [step for step in steps if step[1] in ("", "tenant_id=?")] == []


def test_a_drafts_department_is_its_own_peoples_alone(run):
    """Beta's row that names Acme's run, and Acme's that names Beta's person: neither is one of its people."""
    tid, _, run_id, _ = run
    beta = organisation("Beta")
    for of, who in ((beta, person(tid, "Cy Dunn", department="Sales")),
                    (tid, person(beta, "Di Eve", department="Legal"))):
        with base.SessionLocal() as s:
            s.add(m.CampaignTarget(tenant_id=of, campaign_id=run_id, employee_id=who, effective_tier=2,
                                   assigned_vector=m.AttackVector.credential_harvest))
            s.commit()
            assert prompt.context_for_run(s, tid, run_id).department == "Finance"


def test_the_whole_organisations_read_keeps_its_plan(run):
    """A Recompute's load is every person of the organisation: by the organisation's index, as before."""
    tid, *_ = run
    with base.SessionLocal() as s:
        steps = _steps(_selects(lambda: load_tenant_inputs(s, tid)))
    assert {terms for table, terms in steps if table in (EVENTS, TARGETS, PEOPLE)} == {"tenant_id=?"}
    assert {table for table, _ in steps} >= {EVENTS, TARGETS, PEOPLE}


def test_another_organisations_rows_are_never_read_whatever_people_and_campaign_they_name(client, run):
    """The organisation is still asked of every row: rows of Beta's that name Acme's person and run - no route
    writes such a row - change nothing Acme is answered."""
    tid, auth, run_id, (ann, bob) = run
    beta = organisation("Beta")
    not_in_it = person(tid, "Cy Dunn")
    people = f"/api/v1/tenants/{tid}/dashboard/employees"
    urls = [runs_path(tid, f"/{run_id}/trace"), runs_path(tid, f"/{run_id}/explanation"),
            runs_path(tid, f"/{run_id}"), runs_path(tid), f"{people}/{bob}", f"{people}/{bob}/explanation"]

    def answers():
        got = [_get(client, auth, url) for url in urls]
        for one in got:                          # when it was asked, and the ages counted to it
            if isinstance(one, dict):
                for moving in ("as_of", "live_at"):
                    one.pop(moving, None)
                for sent_only in one.get("ignored", ()):
                    for moving in ("days_since_sent", "age_days", "w"):
                        sent_only.pop(moving)
        return got

    before = answers()
    _event(beta, run_id, bob, "submitted")
    with base.SessionLocal() as s:
        s.add(m.CampaignTarget(tenant_id=beta, campaign_id=run_id, employee_id=not_in_it, effective_tier=3,
                               assigned_vector=m.AttackVector.credential_harvest))
        s.add(m.CampaignScoreRow(tenant_id=beta, campaign_id=run_id, employee_id=bob, compromise_depth=30,
                                 campaign_risk_severity=39, campaign_risk_susceptibility=36, reasons=[],
                                 penetration_ratio=0.4))
        s.commit()
    assert answers() == before


@pytest.mark.parametrize("dialect, column", [(sqlite.dialect(), "+campaign_targets.tenant_id"),
                                             (postgresql.dialect(), "campaign_targets.tenant_id")])
def test_the_condition_is_the_same_on_both_and_no_index_term_on_sqlite_alone(dialect, column):
    """Postgres has no unary + of a text, and its own statistics: it is sent the plain condition."""
    t = m.CampaignTarget
    said = str(select(t.id).where(of_tenant(t.tenant_id, "acme")).compile(dialect=dialect))
    assert re.search(r"WHERE (\S+) = ", said)[1] == column
