"""One GoPhish event told twice at the same moment (Phase 9c, D-b - the fifth adversarial check's rd-4; audit
M4), shared by the SQLite tests (test_gophish_event_stored_once.py) and test_postgres.py.

GoPhish sends a webhook again when it thinks the first delivery failed, and the sync pulls the same
timeline. Each of the two - the webhook (integrations/gophish_webhook.py) and the sync (gophish_sync.py) -
asks what is stored, then stores: at the same moment both hear "not stored" and both store - two rows of
one event. So each holds the recipient's target row before the question that decides (the beacon's hold,
recipients.hold_target; the sync its campaign's targets in one statement): the second waits for the first
one's commit, then reads its row and stores nothing.

One request is paused right before its first INSERT of an event, where it has asked all it asks; the other
runs then until it ends or waits at a lock the first one holds; then the first goes on. So the unheld code
shows two rows, never by chance: on Postgres the other one always stores its row and ends meanwhile; on
SQLite it has asked by the time it waits for the write lock - all but a sync during a delivery's store,
whose own lock (lock_roster) comes before its question.

And a delivery that names no rid beside one that does (the tenth adversarial check's sends-4): GoPhish's
"Email Sent" has no details, so no rid, and it is the first thing told of a person - the person's first
open or click, which carries their rid, can come at the same moment. Whichever makes the target row, the
rid is on it afterwards: it is the only key the landing beacon may use, and without it the beacon's signals
wait and are dropped. A sync beside the send the same - and sixty people at once, nothing paused.

A repeat delivery on its own writes nothing and takes no lock (rd-2's rule for the beacon: a request that
stores nothing never waits for another writer), and a second sync holds no recipient.

Each case makes its own organisation, person and campaign (Postgres's database is shared and outlives a
run)."""
from __future__ import annotations

import re
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

import app.db.base as base
from app.db import models as m
from app.integrations import gophish_sync
from app.main import app
from app.tests.landing_race_cases import BEACON, TOKEN
from app.tests.local_run_draft_race_cases import WAIT, _before, _waits_or_ends

WEBHOOK = "/api/v1/integrations/gophish/webhook?tenant_id={}"
AT = datetime(2026, 12, 1, 9, 30, tzinfo=timezone.utc)
STORE = "INSERT INTO interaction_events"
SENT = "Email Sent"
WRITE = re.compile(r"\s*(INSERT|UPDATE|DELETE)\b|.*\bFOR (NO KEY )?UPDATE\b", re.IGNORECASE | re.DOTALL)
HOLDS_TARGETS = re.compile(r"\s*UPDATE\s+campaign_targets\b"
                           r"|\s*SELECT\b.*\bFROM\s+campaign_targets\b.*\bFOR\b", re.IGNORECASE | re.DOTALL)


class Told:
    """An organisation, a person and their GoPhish campaign (linked; its recipient and their rid on record
    unless `known` is False): what GoPhish says of one event of theirs - as a webhook delivery, and as the
    campaign's timeline - what their landing page's beacon says, and what was stored."""

    def __init__(self, message: str = "Clicked Link", *, known: bool = True):
        tag = uuid.uuid4().hex[:10]
        self.message, self.ref, self.rid = message, f"77{int(tag[:6], 16)}", f"rid-{tag}"
        self.email = f"ann.{tag}@race.example"
        with base.SessionLocal() as s:
            tenant = m.Tenant(name=f"D-b race {tag}")
            tenant.ingest_token = TOKEN
            s.add(tenant)
            s.flush()
            person = m.Employee(tenant_id=tenant.id, full_name="Ann Lee", email=self.email,
                                department="Finance", job_title="Clerk")
            campaign = m.Campaign(tenant_id=tenant.id, name="Race", tier=2, external_ref=self.ref,
                                  attack_vector=m.AttackVector.credential_harvest,
                                  status=m.CampaignStatus.running)
            s.add_all([person, campaign])
            s.flush()
            if known:
                s.add(m.CampaignTarget(tenant_id=tenant.id, campaign_id=campaign.id, employee_id=person.id,
                                       assigned_vector=m.AttackVector.credential_harvest, effective_tier=2,
                                       gophish_rid=self.rid))
            s.commit()
            self.tid, self.cid, self.eid = tenant.id, campaign.id, person.id

    def another(self, name: str = "Bo Ray") -> Told:
        """One more person of the same organisation, whom the campaign has no recipient's row of yet: what is
        told of them."""
        other = object.__new__(type(self))
        tag = uuid.uuid4().hex[:10]
        other.__dict__.update(self.__dict__, rid=f"rid-{tag}", email=f"bo.{tag}@race.example")
        with base.SessionLocal() as s:
            person = m.Employee(tenant_id=self.tid, full_name=name, email=other.email, department="Finance",
                                job_title="Clerk")
            s.add(person)
            s.commit()
            other.eid = person.id
        return other

    def _event(self, message: str) -> dict:
        """As GoPhish words it: a send has no details, so no rid."""
        return {"email": self.email, "message": message, "time": AT.isoformat().replace("+00:00", "Z"),
                "details": "" if message == SENT else '{"payload": {"rid": ["%s"]}}' % self.rid}

    def deliver(self, message: str | None = None) -> tuple:
        """An event - the case's own unless named - as GoPhish's webhook brings it: the answer's status code
        and its status (a 500's text)."""
        body = {"campaign_id": int(self.ref), **self._event(message or self.message)}
        r = TestClient(app, raise_server_exceptions=False).post(WEBHOOK.format(self.tid), json=body)
        return r.status_code, r.json()["status"] if r.status_code == 200 else r.text

    def beacon(self) -> int:
        """Their landing page's beacon, which knows them by their rid alone: the answer's status code."""
        return TestClient(app).post(BEACON.format(self.tid), json={
            "token": TOKEN, "rid": self.rid, "events": [{"type": "field_focus"}]}).status_code

    def signals(self) -> tuple[str | None, list, int]:
        """The rid on their target row, the kinds stored of them, and the beacon posts still waiting for a
        rid."""
        t, e = m.CampaignTarget, m.InteractionEvent
        with base.SessionLocal() as s:
            return (s.query(t.gophish_rid).filter_by(campaign_id=self.cid, employee_id=self.eid).scalar(),
                    sorted(k.value for (k,) in s.query(e.event_type).filter_by(campaign_id=self.cid)),
                    s.query(m.BeaconPending).filter_by(tenant_id=self.tid).count())

    def sync(self) -> tuple:
        """The same event as the sync pulls it: the events ingested and those already known."""
        with base.SessionLocal() as s:
            out = gophish_sync.sync_tenant(s, self.tid)
        return out["events_ingested"], out["skipped_existing"]

    @contextmanager
    def listed(self, **more):
        """GoPhish's list: this campaign, its one recipient and the event - and `more` of what it says."""
        listed = [{"id": int(self.ref), "name": "Race", "status": "In progress",
                   "results": [{"id": self.rid, "email": self.email, "first_name": "Ann"}],
                   "timeline": [self._event(self.message)], **more}]
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(gophish_sync, "list_campaigns", lambda tenant: listed)
            yield

    def stored(self) -> tuple[list, int]:
        """The campaign's events (person, kind, when) and how many the webhook put on the record."""
        with base.SessionLocal() as s:
            return ([(e.employee_id, e.event_type.value, e.occurred_at) for e in
                     s.query(m.InteractionEvent).filter_by(campaign_id=self.cid)],
                    s.query(m.AuditLog).filter_by(tenant_id=self.tid, action="ingest_gophish_event").count())


def _at_once(first, second, statement: str = STORE) -> tuple:
    """`first` paused before its first store of an event (or the statement named) while `second` runs - to its
    end, or to a lock that `first` holds; then both to their ends: their answers."""
    out: dict = {}

    def other():
        try:
            out["second"] = second()
        except BaseException as exc:  # noqa: BLE001 - the case says what it was
            out["second"] = repr(exc)
    thread = threading.Thread(target=other)

    def meanwhile():
        thread.start()
        _waits_or_ends(thread)
    with _before(statement, meanwhile) as paused:
        answer = first()
    assert paused, f"the first request ran no {statement!r}"
    thread.join(3 * WAIT)
    return answer, out.get("second")


def _expect(got, want) -> None:
    assert got == want, f"got {got!r}"      # this module's asserts are not rewritten by pytest: say what came


def two_deliveries_of_one_event_store_it_once():
    t = Told()
    _expect(_at_once(t.deliver, t.deliver), ((200, "recorded"), (200, "duplicate")))
    _expect(t.stored(), ([(t.eid, "clicked", AT)], 1))


def a_delivery_during_the_syncs_store_of_the_same_event_stores_nothing():
    t = Told()
    with t.listed():
        _expect(_at_once(t.sync, t.deliver), ((1, 0), (200, "duplicate")))
    _expect(t.stored(), ([(t.eid, "clicked", AT)], 0))


def a_sync_during_the_deliverys_store_of_the_same_event_stores_nothing():
    t = Told()
    with t.listed():
        _expect(_at_once(t.deliver, t.sync), ((200, "recorded"), (0, 1)))
    _expect(t.stored(), ([(t.eid, "clicked", AT)], 1))


@contextmanager
def _statements(kind: re.Pattern):
    """The statements of `kind` that run meanwhile."""
    seen: list[str] = []

    def saw(_conn, _cursor, statement, *_args):
        if kind.match(statement):
            seen.append(statement)
    event.listen(base.engine, "before_cursor_execute", saw)
    try:
        yield seen
    finally:
        event.remove(base.engine, "before_cursor_execute", saw)


def a_repeat_delivery_writes_nothing_and_takes_no_lock():
    t = Told()
    _expect(t.deliver(), (200, "recorded"))
    with _statements(WRITE) as wrote:
        _expect(t.deliver(), (200, "duplicate"))
    _expect(wrote, [])
    _expect(t.stored(), ([(t.eid, "clicked", AT)], 1))


def a_second_sync_holds_no_recipient():
    t = Told()
    with t.listed():
        _expect(t.sync(), (1, 0))
        with _statements(HOLDS_TARGETS) as held:
            _expect(t.sync(), (0, 1))
    _expect(held, [])
    _expect(t.stored(), ([(t.eid, "clicked", AT)], 0))


# --- the rid beside a send that names none (sends-4) --------------------------------------------------------
def _heard(t: Told, *kinds: str) -> None:
    """The rid on the row, and the beacon's signal stored beside `kinds` - none waiting."""
    _expect(t.beacon(), 202)
    _expect(t.signals(), (t.rid, sorted([*kinds, "field_focus"]), 0))


def a_send_and_the_first_click_at_once_keep_the_rid():
    """A person with no target row yet: the send's delivery has made it, and is about to store the send, when
    the click's comes with the rid - and the other way round."""
    for first, second in ((SENT, "Clicked Link"), ("Clicked Link", SENT)):
        t = Told(known=False)
        _expect(_at_once(lambda t=t, a=first: t.deliver(a), lambda t=t, b=second: t.deliver(b)),
                ((200, "recorded"), (200, "recorded")))
        _heard(t, "sent", "clicked")


def a_send_and_a_sync_at_once_keep_the_rid():
    """The sync has read who is on record - the person is not - and is about to insert their row with the rid
    GoPhish lists, when the send's delivery comes (it ends first on Postgres; on SQLite it waits for the
    sync's write lock)."""
    t = Told(known=False)
    with t.listed():
        _expect(_at_once(t.sync, lambda: t.deliver(SENT), "INSERT INTO campaign_targets"),
                ((1, 0), (200, "recorded")))
    _heard(t, "sent", "clicked")


def a_rid_given_to_another_person_at_that_moment_stays_theirs():
    """The rid taken between the delivery's look for its owner and its insert: the person is recorded without
    it, and the first owner keeps it."""
    t = Told(known=False)

    def taken():
        with base.SessionLocal() as s:
            other = m.Employee(tenant_id=t.tid, full_name="Bo Ray", email=f"bo.{t.email}",
                               department="Finance", job_title="Clerk")
            s.add(other)
            s.flush()
            s.add(m.CampaignTarget(tenant_id=t.tid, campaign_id=t.cid, employee_id=other.id, effective_tier=2,
                                   assigned_vector=m.AttackVector.credential_harvest, gophish_rid=t.rid))
            s.commit()
    with _before("INSERT INTO campaign_targets", taken):
        _expect(t.deliver(), (200, "recorded"))
    _expect(t.signals(), (None, ["clicked"], 0))
    with base.SessionLocal() as s:
        _expect(s.query(m.CampaignTarget).filter_by(tenant_id=t.tid, gophish_rid=t.rid).count(), 1)


def sixty_sends_and_first_clicks_at_once_lose_no_signal():
    """Nothing paused: each person's send and click delivered together, nobody on record before; then each
    one's beacon - every signal lands on its person."""
    people = [Told(known=False) for _ in range(60)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        told = [pool.submit(t.deliver, message) for t in people for message in (SENT, "Clicked Link")]
        _expect({f.result(60) for f in told}, {(200, "recorded")})
    _expect([t.rid for t in people if t.signals()[0] != t.rid], [])
    for t in people:
        _heard(t, "sent", "clicked")


CASES = [two_deliveries_of_one_event_store_it_once,
         a_delivery_during_the_syncs_store_of_the_same_event_stores_nothing,
         a_sync_during_the_deliverys_store_of_the_same_event_stores_nothing,
         a_repeat_delivery_writes_nothing_and_takes_no_lock,
         a_second_sync_holds_no_recipient,
         a_send_and_the_first_click_at_once_keep_the_rid, a_send_and_a_sync_at_once_keep_the_rid,
         a_rid_given_to_another_person_at_that_moment_stays_theirs,
         sixty_sends_and_first_clicks_at_once_lose_no_signal]
