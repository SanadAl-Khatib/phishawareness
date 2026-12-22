"""An events batch, or a recompute, that is about to store something of a campaign - or of a person - that
Manage deletes at the same moment (Phase 9c, F-c item 1; D-b's found item), shared by the SQLite tests
(test_deleted_meanwhile.py) and test_postgres.py.

POST /events and its CSV read which campaigns and people are the organisation's, then store: one deleted in
between failed the whole batch on its foreign key - a 500, and the batch's other events lost. Such an event
is now counted as rejected, as one that names a campaign never there (and a local run's, SR-01), and the
others are stored. The scores are worked out before they are stored, and the store failed the same way -
Recompute a 500, the night's a failed step, the portal's floor write a 500: a deleted campaign's scores, and
a deleted person's, are left out now, everyone else's stored - what a recompute that ended just before the
delete leaves.

The delete runs to its end between the other request's look and its store; or it comes first, and the other
waits for it. Each case makes its own organisation (Postgres's database is shared and outlives a run)."""
from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone

import pytest

import app.db.base as base
from app.accounts import upkeep
from app.api import routes, routes_portal
from app.db import models as m
from app.tests.campaign_delete_race_cases import DELETE_CAMPAIGN, _after, _client, at_once, deleted
from app.tests.gophish_race_cases import Told
from app.tests.local_run_draft_race_cases import WAIT, _waits_or_ends
from app.tests.local_runs import signed_in

DELETE_PERSON = "DELETE FROM employees"
FIRST_WRITE = "INSERT"          # the batch's: from there on SQLite's one writer has the database
PORTAL_TOKEN = "deleted-meanwhile-portal-token-0123456789"


class Org:
    """An organisation with two people, Ann and Bo, a campaign each clicked in - and a second campaign, which
    Ann clicked in too - and an administrator signed in."""

    def __init__(self):
        self.ann = Told()
        self.bo = self.ann.another()
        self.tid, self.gone = self.ann.tid, self.ann.cid
        self.auth, _ = signed_in(self.tid, "org_admin")
        with base.SessionLocal() as s:
            kept = m.Campaign(tenant_id=self.tid, name="Kept", tier=1, status=m.CampaignStatus.running,
                              attack_vector=m.AttackVector.credential_harvest)
            s.add(kept)
            s.flush()
            self.kept = kept.id
            for cid, eid in ((self.gone, self.ann.eid), (self.gone, self.bo.eid), (self.kept, self.ann.eid)):
                s.add(m.InteractionEvent(tenant_id=self.tid, campaign_id=cid, employee_id=eid,
                                         event_type=m.EventType.clicked,
                                         occurred_at=datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)))
            s.commit()

    def delete_campaign(self, campaign_id: str | None = None) -> tuple:
        return deleted(self.tid, campaign_id or self.gone, self.auth)

    def delete_bo(self) -> tuple:
        r = _client().delete(f"/api/v1/tenants/{self.tid}/manage/employees/{self.bo.eid}", headers=self.auth)
        return r.status_code, r.json().get("deleted") if r.status_code == 200 else r.text

    def events(self) -> list:
        """What is stored: (campaign, person, kind) each."""
        names = {self.gone: "gone", self.kept: "kept", self.ann.eid: "Ann", self.bo.eid: "Bo"}
        with base.SessionLocal() as s:
            return sorted((names[e.campaign_id], names[e.employee_id], e.event_type.value)
                          for e in s.query(m.InteractionEvent).filter_by(tenant_id=self.tid))

    def scores(self) -> tuple[list, list]:
        """The stored scores: (campaign, person) of each campaign score, and the people with an HRS."""
        names = {self.gone: "gone", self.kept: "kept", self.ann.eid: "Ann", self.bo.eid: "Bo"}
        with base.SessionLocal() as s:
            return (sorted((names[c.campaign_id], names[c.employee_id])
                           for c in s.query(m.CampaignScoreRow).filter_by(tenant_id=self.tid)),
                    sorted(names[e.employee_id]
                           for e in s.query(m.EmployeeScoreRow).filter_by(tenant_id=self.tid)))

    def batch(self, how: str):
        """The events API's request, or its CSV's, to be called: Ann's report of each campaign and Bo's of the
        kept one. Its answer: the status code, how many stored and how many rejected - or a 500's text."""
        rows = [(self.gone, self.ann.eid), (self.kept, self.ann.eid), (self.kept, self.bo.eid)]
        path = f"/api/v1/tenants/{self.tid}/events"

        def ask():
            if how == "csv":
                lines = ["campaign_id,employee_id,event_type", *(f"{c},{e},reported" for c, e in rows)]
                r = _client().post(f"{path}/csv", headers=self.auth,
                                   files={"file": ("events.csv", "\n".join(lines).encode(), "text/csv")})
            else:
                r = _client().post(path, headers=self.auth, json={"events": [
                    {"campaign_id": c, "employee_id": e, "event_type": "reported"} for c, e in rows]})
            return (r.status_code, r.json()["ingested"], r.json()["rejected"]) if r.status_code == 200 else (
                r.status_code, r.text)
        return ask

    def audited(self, how: str) -> list:
        action, count = ("ingest_csv", "ingested") if how == "csv" else ("ingest_events", "count")
        with base.SessionLocal() as s:
            return [(a.detail[count], a.detail["rejected"])
                    for a in s.query(m.AuditLog).filter_by(tenant_id=self.tid, action=action)]


# what stands after the delete: of the campaign, and of the person
BEFORE = [("gone", "Ann", "clicked"), ("gone", "Bo", "clicked"), ("kept", "Ann", "clicked")]
WITHOUT_THE_CAMPAIGN = [("kept", "Ann", "clicked"), ("kept", "Ann", "reported"), ("kept", "Bo", "reported")]
WITHOUT_BO = [("gone", "Ann", "clicked"), ("gone", "Ann", "reported"), ("kept", "Ann", "clicked"),
              ("kept", "Ann", "reported")]


def _expect(got, want) -> None:
    assert got == want, got


def an_event_of_a_campaign_deleted_before_the_store_is_rejected():
    for how in ("json", "csv"):
        org = Org()
        _expect(org.events(), BEFORE)
        _expect(at_once(org.batch(how), org.delete_campaign, FIRST_WRITE), ((200, 2, 1), (200, org.gone)))
        _expect(org.events(), WITHOUT_THE_CAMPAIGN)
        _expect(org.audited(how), [(2, 1)])


def an_event_that_comes_as_its_campaign_is_deleted_is_rejected():
    for how in ("json", "csv"):
        org = Org()
        _expect(at_once(org.delete_campaign, org.batch(how), DELETE_CAMPAIGN), ((200, org.gone), (200, 2, 1)))
        _expect(org.events(), WITHOUT_THE_CAMPAIGN)
        _expect(org.audited(how), [(2, 1)])


def a_second_campaign_deleted_as_the_batch_is_stored_again_waits_for_it():
    """The batch asked again holds the organisation's lock from before its look: another campaign of its own,
    deleted between that look and its store, would fail it a second time."""
    for how in ("json", "csv"):
        org = Org()
        look, looks, said = routes._takes_events, [], {}
        second = threading.Thread(target=lambda org=org, said=said: said.update(
            kept=org.delete_campaign(org.kept)))

        def then_deleted(*args, org=org, look=look, looks=looks, said=said, second=second):
            looks.append(look(*args))
            if len(looks) == 1:
                said["gone"] = org.delete_campaign()
            else:
                second.start()
                _waits_or_ends(second)
            return looks[-1]
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(routes, "_takes_events", then_deleted)
            _expect(org.batch(how)(), (200, 2, 1))
        second.join(3 * WAIT)
        _expect((len(looks), said), (2, {"gone": (200, org.gone), "kept": (200, org.kept)}))
        _expect(org.events(), [])
        _expect(org.audited(how), [(2, 1)])


def an_event_of_a_person_deleted_before_the_store_is_rejected():
    for how in ("json", "csv"):
        org = Org()
        _expect(at_once(org.batch(how), org.delete_bo, FIRST_WRITE), ((200, 2, 1), (200, org.bo.eid)))
        _expect(org.events(), WITHOUT_BO)
        _expect(org.audited(how), [(2, 1)])


def an_event_that_comes_as_its_person_is_deleted_is_rejected():
    """The person's row deleted, its transaction still open: the batch waits for its end."""
    for how in ("json", "csv"):
        org = Org()
        _expect(at_once(org.delete_bo, org.batch(how), DELETE_PERSON, _after),
                ((200, org.bo.eid), (200, 2, 1)))
        _expect(org.events(), WITHOUT_BO)
        _expect(org.audited(how), [(2, 1)])


# --- the scores ---------------------------------------------------------------------------------------------
def _recompute(org: Org):
    r = _client().post(f"/api/v1/tenants/{org.tid}/recompute", headers=org.auth)
    return r.status_code, r.json() if r.status_code == 200 else r.text


def _the_portals_floor(org: Org):
    """The portal's floor for Ann: it stores the whole organisation's scores again."""
    r = _client().post(f"/api/v1/tenants/{org.tid}/portal/employees/{org.ann.eid}/risk-floor",
                       headers={"X-Portal-Token": PORTAL_TOKEN}, json={"value": 25})
    return r.status_code, r.json()["employee_id"] if r.status_code == 200 else r.text


def _the_nights(org: Org):
    now = datetime.now(timezone.utc)
    return upkeep.recompute_organisation(org.tid, now - timedelta(hours=1), now)


# each writer of the scores: its module and the first thing of its store there, its call, its answer
WRITERS = {
    "Recompute": (routes, "persist_scores", _recompute,
                  lambda org: (200, {"tenant_id": org.tid, "employees_scored": 2, "campaign_scores": 3})),
    "the portal's floor write": (routes_portal, "persist_scores", _the_portals_floor,
                                 lambda org: (200, org.ann.eid)),
    "the nightly recompute": (upkeep, "_lock_organisation", _the_nights, lambda org: True),
}


def _between_its_read_and_its_store(org: Org, writer: str, delete) -> list:
    """The writer's answer, with `delete()` run to its end after it worked the scores out, before it stores
    them: [its answer, the delete's]."""
    module, name, call, _ = WRITERS[writer]
    store, said = getattr(module, name), []

    def then_store(*args, **kw):
        said.append(delete())
        return store(*args, **kw)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(module, name, then_store)
        return [call(org), *said]


def _with_a_portal(org: Org) -> Org:
    with base.SessionLocal() as s:
        s.get(m.Tenant, org.tid).portal_service_token = PORTAL_TOKEN
        s.commit()
    return org


def scores_of_a_campaign_deleted_before_the_store_are_left_out():
    """Both people keep the HRS worked out - the deleted campaign in it, as after a delete until the next
    recompute (the delete's own note)."""
    for writer, (*_, answer) in WRITERS.items():
        org = _with_a_portal(Org())
        _expect(_between_its_read_and_its_store(org, writer, org.delete_campaign),
                [answer(org), (200, org.gone)])
        _expect(org.scores(), ([("kept", "Ann")], ["Ann", "Bo"]))


def scores_of_a_person_deleted_before_the_store_are_left_out():
    for writer, (*_, answer) in WRITERS.items():
        org = _with_a_portal(Org())
        _expect(_between_its_read_and_its_store(org, writer, org.delete_bo), [answer(org), (200, org.bo.eid)])
        _expect(org.scores(), ([("gone", "Ann"), ("kept", "Ann")], ["Ann"]))


def a_recompute_as_a_campaign_or_a_person_is_deleted_goes_on_without_it():
    """The delete under way holds the organisation's lock: the recompute has read the campaign and the person,
    waits there, and stores after the delete."""
    org = Org()
    _expect(at_once(org.delete_campaign, lambda: _recompute(org), DELETE_CAMPAIGN),
            ((200, org.gone), WRITERS["Recompute"][3](org)))
    _expect(org.scores(), ([("kept", "Ann")], ["Ann", "Bo"]))
    other = Org()
    _expect(at_once(other.delete_bo, lambda: _recompute(other), DELETE_PERSON),
            ((200, other.bo.eid), WRITERS["Recompute"][3](other)))
    _expect(other.scores(), ([("gone", "Ann"), ("kept", "Ann")], ["Ann"]))


CASES = [an_event_of_a_campaign_deleted_before_the_store_is_rejected,
         an_event_that_comes_as_its_campaign_is_deleted_is_rejected,
         a_second_campaign_deleted_as_the_batch_is_stored_again_waits_for_it,
         an_event_of_a_person_deleted_before_the_store_is_rejected,
         an_event_that_comes_as_its_person_is_deleted_is_rejected,
         scores_of_a_campaign_deleted_before_the_store_are_left_out,
         scores_of_a_person_deleted_before_the_store_are_left_out,
         a_recompute_as_a_campaign_or_a_person_is_deleted_goes_on_without_it]
