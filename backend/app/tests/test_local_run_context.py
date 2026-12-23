"""Phase 9c, R1's context read (PLAN_PHASE9C_BUILD.md section 7; BD-16, TR-02; decision 39): GET
/api/v1/tenants/{tid}/sim/context - what the run's form needs, before a draft.

{ticked: may the organisation draft with Claude (the super admin's tick, decision 5), profile: its newest
company profile row as {org_name, industry, locale, sending_domain} - or null -, events: its events as {id,
title, event_date}, the newest date first and the undated last, and per_run_cap: how many people a run may
have now, what the create holds it to (F-b, R10-a's found item; design call N3581)} - this organisation's
only, and nothing else of them (never the profile's key_contacts, never an event's description or tags). The
managers only: a department viewer gets 403 (decision 42 (1)).
"""
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.api import sim_runs
from app.db import models as m
from app.main import app
from app.tests.local_runs import organisation, per_run_cap, person, runs_path, signed_in

FIELDS = {"ticked", "profile", "events", "per_run_cap"}
PROFILE_FIELDS = {"org_name", "industry", "locale", "sending_domain"}


def _path(tenant_id):
    return f"/api/v1/tenants/{tenant_id}/sim/context"


def _at(day):
    return datetime(2026, 12, day, 9, 0, tzinfo=timezone.utc)


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


def _profile(tenant_id, org_name, created_at, *, industry="Retail", sending_domain="acme.example",
             locale="en", **kw):
    with base.SessionLocal() as s:
        s.add(m.CompanyProfile(tenant_id=tenant_id, org_name=org_name, industry=industry,
                               sending_domain=sending_domain, locale=locale, created_at=created_at, **kw))
        s.commit()


def _event(tenant_id, title, event_date=None, **kw):
    with base.SessionLocal() as s:
        e = m.CompanyEvent(tenant_id=tenant_id, title=title, event_date=event_date, **kw)
        s.add(e)
        s.commit()
        return e.id


def test_the_context_is_the_tick_the_newest_profile_and_the_events_newest_first(client):
    acme = organisation("Acme", profile=False)
    _profile(acme, "Acme Old Name", _at(1), industry="Shipping", sending_domain="old.example")
    _profile(acme, "Acme Trading", _at(10), industry="Retail", locale="en-GB", sending_domain="acme.example")
    _profile(acme, "Acme Older", _at(5))
    winter = _event(acme, "Winter sale", _at(20))
    undated = _event(acme, "Office move")
    audit = _event(acme, "Audit week", _at(3))
    auth, _ = signed_in(acme, "operator")
    r = client.get(_path(acme), headers=auth)
    assert r.status_code == 200, r.text
    assert set(r.json()) == FIELDS
    assert r.json()["ticked"] is True
    assert r.json()["profile"] == {"org_name": "Acme Trading", "industry": "Retail", "locale": "en-GB",
                                   "sending_domain": "acme.example"}
    assert [(e["id"], e["title"]) for e in r.json()["events"]] == [
        (winter, "Winter sale"), (audit, "Audit week"), (undated, "Office move")]
    assert all(set(e) == {"id", "title", "event_date"} for e in r.json()["events"])
    assert datetime.fromisoformat(r.json()["events"][0]["event_date"]) == _at(20)
    assert r.json()["events"][2]["event_date"] is None


def test_an_untouched_organisation_is_not_ticked_and_has_no_profile_and_no_events(client):
    """Another organisation's tick, profile and events are not this one's."""
    acme = organisation("Acme")
    _event(acme, "Winter sale", _at(20))
    bolt = organisation("Bolt", ticked=False, profile=False)
    auth, _ = signed_in(bolt, "org_admin")
    r = client.get(_path(bolt), headers=auth)
    assert (r.status_code, r.json()) == (200, {"ticked": False, "profile": None, "events": [],
                                               "per_run_cap": 10})


@pytest.mark.parametrize("saved, cap", [(None, 10), (3, 3), (1, 1), (10, 10), (50, 10)])
def test_the_people_per_run_is_what_the_create_holds_a_run_to(client, saved, cap):
    """The cap saved on the AI provider screen (none saved: its default), never past the ceiling of 10: a
    run of that many people is made, one of one more is refused naming the same number."""
    acme = organisation("Acme")
    if saved is not None:
        per_run_cap(saved)
    auth, _ = signed_in(acme, "operator")
    assert client.get(_path(acme), headers=auth).json()["per_run_cap"] == cap
    people = [person(acme) for _ in range(cap + 1)]

    def make(who):
        return client.post(runs_path(acme), headers=auth, json={
            "name": "Spring check", "tier": 2, "vector": "link_only", "employee_ids": who})
    r = make(people)
    assert (r.status_code, r.json()) == (422, {"detail": sim_runs.TOO_MANY.format(cap=cap, n=cap + 1)})
    assert make(people[:cap]).status_code == 201


def test_nothing_else_of_the_profile_or_the_events_is_answered(client):
    acme = organisation("Acme", profile=False)
    _profile(acme, "Acme Trading", _at(1), key_contacts={"ceo": "chief.officer@acme.example"},
             logo_url="https://acme.example/logo.png", footer_style="Acme footer text")
    _event(acme, "Winter sale", _at(20), description="Planning notes for the sale", tags=["retail-peak"])
    auth, _ = signed_in(acme, "operator")
    r = client.get(_path(acme), headers=auth)
    assert set(r.json()["profile"]) == PROFILE_FIELDS
    for text in ("chief.officer", "ceo", "logo.png", "Acme footer text", "Planning notes", "retail-peak"):
        assert text not in r.text


@pytest.mark.parametrize("role", ["org_admin", "operator", "super_admin"])
def test_the_managers_may_read_the_context(client, role):
    acme = organisation("Acme")
    auth, _ = signed_in(None if role == "super_admin" else acme, role)
    assert client.get(_path(acme), headers=auth).status_code == 200


def test_a_department_viewer_signed_out_or_another_organisations_manager_reads_no_context(client):
    acme = organisation("Acme")
    viewer, _ = signed_in(acme, "dept_viewer")
    stranger, _ = signed_in(organisation("Bolt"), "org_admin")
    assert client.get(_path(acme), headers=viewer).status_code == 403
    assert client.get(_path(acme), headers=stranger).status_code == 403
    assert client.get(_path(acme)).status_code == 401


def test_the_context_of_an_organisation_that_does_not_exist_is_not_found(client, fresh_db):
    auth, _ = signed_in(None, "super_admin")
    r = client.get(_path("no-such-organisation"), headers=auth)
    assert (r.status_code, r.json()) == (404, {"detail": "tenant not found"})
