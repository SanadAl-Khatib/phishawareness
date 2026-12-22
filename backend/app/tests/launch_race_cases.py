"""A GoPhish launch from the console at the same moment as another request that writes what it records (Phase
9c, H-b - F-d's found item; design call N3694), shared by the SQLite tests (test_gophish_launch_recorded.py)
and test_postgres.py.

GoPhish has sent its emails when it answers a launch; the console then records the campaign and its recipients
with their rids. It took no lock of the organisation: a person deleted between its read of the roster and its
INSERT failed the foreign key - a 500 for a launch that had gone out, the campaign not on record, and an
operator who would launch it again. Now it holds what the sync holds (tenancy.lock_roster), so the roster's
and Manage's deletes and a sync wait for it or it for them, and the campaign and its audit row are committed
before its recipients: what GoPhish launched stays on record whatever becomes of them.

One of the two is paused right before a statement of its own; the other runs meanwhile until it ends or waits
at a lock the first one holds (campaign_delete_race_cases' at_once). GoPhish is replaced (gophish_admin's
calls); each case makes its own organisation (Postgres's database is shared and outlives a run)."""
from __future__ import annotations

from contextlib import contextmanager
from unittest import mock

from sqlalchemy.exc import IntegrityError, OperationalError

import app.db.base as base
from app.api.manage import gophish
from app.db import models as m
from app.integrations import gophish_admin, gophish_sync
from app.tests.campaign_delete_race_cases import RECIPIENT, _client, at_once, deleted
from app.tests.gophish_race_cases import Told
from app.tests.local_runs import signed_in
from app.tests.person_delete_race_cases import MOMENTS, Person


def _expect(got, want) -> None:
    assert got == want, f"got {got!r}, not {want!r}"


class Launch:
    """A launch of an organisation's two people, Ann and Bo, through the console's route. `known`: its
    campaign is on record already, as when a sync was the quicker."""

    def __init__(self, *, known: bool = False):
        self.ann = Told(known=False)
        self.bo = self.ann.another()
        self.tid, self.auth = self.ann.tid, signed_in(self.ann.tid, "operator")[0]
        self.gid = self.ann.ref if known else f"9{self.ann.ref}"
        self.person = Person(self.tid, self.ann.eid, self.auth)
        self.sent = 0           # how many times GoPhish was asked to launch

    @contextmanager
    def gophish(self, launching=lambda: None):
        """GoPhish, which launches and answers with its recipients' rids; `launching()` runs as it does."""
        people = [{"id": t.rid, "email": t.email.upper()} for t in (self.ann, self.bo)]

        def create(tenant, spec):
            self.sent += 1
            launching()
            return {"id": int(self.gid), "status": "In progress", "results": people}
        with (mock.patch.object(gophish_admin, "list_pages", lambda tenant: []),
              mock.patch.object(gophish_admin, "group_emails", lambda tenant, group: set()),
              mock.patch.object(gophish_admin, "create_campaign", create),
              mock.patch.object(gophish_sync, "list_campaigns", lambda tenant: [
                  {"id": int(self.gid), "name": "Race", "results": people, "timeline": []}])):
            yield

    def ask(self):
        """The console's launch: its answer."""
        return _client().post(f"/api/v1/tenants/{self.tid}/manage/integration/gophish/campaigns/launch",
                              headers=self.auth, json={"name": "Launched", "template": "T", "page": "P",
                                                       "smtp": "S", "group": "G", "url": "https://x.test",
                                                       "tier": 1, "attack_vector": "link_only",
                                                       "authorized": True})

    def code(self) -> int:
        return self.ask().status_code

    def on_record(self) -> dict:
        """What is on record of it: its campaigns, their recipients' rids, its audit rows."""
        c, t = m.Campaign, m.CampaignTarget
        with base.SessionLocal() as s:
            ids = [i for (i,) in s.query(c.id).filter_by(tenant_id=self.tid, external_ref=self.gid)]
            return {"campaigns": len(ids),
                    "rids": sorted(str(r) for (r,) in s.query(t.gophish_rid)
                                   .filter(t.campaign_id.in_(ids))),
                    "audited": s.query(m.AuditLog).filter_by(tenant_id=self.tid,
                                                             action="gophish_launch_campaign").count()}

    def holds(self, *people: Told, audited: int = 1) -> None:
        """Asked of GoPhish once, and on record once, with these recipients."""
        _expect((self.sent, self.on_record()), (audited, {
            "campaigns": 1, "rids": sorted(p.rid for p in people), "audited": audited}))


def a_launch_beside_nothing_records_its_campaign_and_everybody() -> None:
    for known in (False, True):
        launch = Launch(known=known)
        with launch.gophish():
            r = launch.ask()
        _expect((r.status_code, r.json()["gophish_id"], r.json()["status"], r.json()["warning"]),
                (200, launch.gid, "In progress", None))
        launch.holds(launch.ann, launch.bo)
        with base.SessionLocal() as s:
            c = s.get(m.Campaign, r.json()["local_campaign_id"])
            _expect((c.external_ref, c.name, c.tier, c.attack_vector.value),
                    (launch.gid, "Race", 2, "credential_harvest") if known
                    else (launch.gid, "Launched", 1, "link_only"))


def a_person_deleted_as_a_launch_records_its_recipients_waits_for_it() -> None:
    """Paused before its INSERT of the recipients, the roster read: the delete waits, and takes theirs."""
    for known in (False, True):
        launch = Launch(known=known)
        with launch.gophish():
            _expect(at_once(launch.code, launch.person.delete, RECIPIENT), (200, (200, launch.ann.eid)))
        launch.holds(launch.bo)


def a_launch_as_one_of_its_people_is_deleted_records_the_others() -> None:
    """GoPhish answers while the delete is under way - it holds the organisation's row -, or was quicker."""
    for moment in MOMENTS:
        launch = Launch()
        with launch.gophish():
            _expect(at_once(launch.person.delete, launch.code, moment), ((200, launch.ann.eid), 200))
        launch.holds(launch.bo)
    launch = Launch()
    with launch.gophish(launching=launch.person.delete):
        _expect(launch.code(), 200)
    launch.holds(launch.bo)


def a_sync_and_a_launch_of_one_campaign_make_one() -> None:
    """GoPhish lists the campaign from the moment it launches it: whichever records it first, the other finds
    it."""
    def synced(launch):
        with base.SessionLocal() as s:
            return gophish_sync.sync_tenant(s, launch.tid)["campaigns_synced"]
    for first in ("the launch", "the sync"):
        launch = Launch()
        both = [launch.code, lambda launch=launch: synced(launch)]
        with launch.gophish():
            answers = at_once(*(both if first == "the launch" else both[::-1]), "INSERT INTO campaigns")
        _expect(answers, (200, 1) if first == "the launch" else (1, 200))
        launch.holds(launch.ann, launch.bo)


def a_launch_whose_recipients_cannot_be_recorded_stays_on_record() -> None:
    """The campaign and its audit row are committed before the recipients: the answer is the launch's own,
    with what is missing and what brings it - and a sync does."""
    for why in (IntegrityError("INSERT INTO campaign_targets", {}, Exception("a constraint")),
                base.NulInText("INSERT INTO campaign_targets")):
        launch = Launch()
        with launch.gophish(), mock.patch.object(gophish, "record_recipients", mock.Mock(side_effect=why)):
            r = launch.ask()
        _expect((r.status_code, r.json()["gophish_id"], r.json()["warning"]),
                (200, launch.gid, gophish.RECIPIENTS_NOT_RECORDED))
        launch.holds()
        with launch.gophish(), base.SessionLocal() as s:
            gophish_sync.sync_tenant(s, launch.tid)
        launch.holds(launch.ann, launch.bo)


def a_launch_whose_campaign_is_deleted_before_its_recipients_answers_as_launched() -> None:
    """Deleted in Manage between the two commits: there is nothing to add recipients to, and no 500."""
    launch, real, asked = Launch(), gophish.lock_roster, []

    def lock(db, tenant_id):
        asked.append(tenant_id)
        if len(asked) == 2:
            with base.SessionLocal() as s:
                cid = s.query(m.Campaign.id).filter_by(tenant_id=tenant_id, external_ref=launch.gid).scalar()
            _expect(deleted(tenant_id, cid, launch.auth), (200, cid))
        real(db, tenant_id)
    with launch.gophish(), mock.patch.object(gophish, "lock_roster", lock):
        r = launch.ask()
    _expect((r.status_code, r.json()["warning"], launch.on_record()),
            (200, None, {"campaigns": 0, "rids": [], "audited": 1}))


def a_launch_that_cannot_be_recorded_at_all_says_not_to_launch_it_again() -> None:
    """The database gives the organisation's row to nobody in time: GoPhish has launched, and the answer says
    so, which campaign it is and what records it."""
    launch = Launch()
    busy = OperationalError("UPDATE tenants", {}, Exception("database is locked"))
    with launch.gophish(), mock.patch.object(gophish, "lock_roster", mock.Mock(side_effect=busy)):
        r = launch.ask()
    _expect((r.status_code, r.json()), (503, {"detail": gophish.LAUNCHED_NOT_RECORDED.format(id=launch.gid)}))
    _expect((launch.sent, launch.on_record()), (1, {"campaigns": 0, "rids": [], "audited": 0}))


CASES = [a_launch_beside_nothing_records_its_campaign_and_everybody,
         a_person_deleted_as_a_launch_records_its_recipients_waits_for_it,
         a_launch_as_one_of_its_people_is_deleted_records_the_others,
         a_sync_and_a_launch_of_one_campaign_make_one,
         a_launch_whose_recipients_cannot_be_recorded_stays_on_record,
         a_launch_whose_campaign_is_deleted_before_its_recipients_answers_as_launched,
         a_launch_that_cannot_be_recorded_at_all_says_not_to_launch_it_again]
