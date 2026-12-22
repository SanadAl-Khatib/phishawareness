"""Two landing-page requests of ONE person at the same moment (Phase 9c, R-d - the second adversarial check's
R-c-1; audit M4; TR-01, N3112), shared by the SQLite tests (test_local_run_landing_race.py) and
test_postgres.py.

Each case lets two requests of one person pass every look-up before either asks what is stored already: two
opens of a running local run's link (GET /sim/l - "clicked"), two sends of its form (POST /sim/l -
"submitted"), two beacon posts of a flag ("field_focus") or of the same stay ("dwell") for a GoPhish
campaign's recipient. Unheld, each asks "stored already?", hears "no", and stores: two rows, two audit rows.
recipients.record_landing_events asks first, and when something would be stored holds the person's target row
(hold_target - a no-op UPDATE of the row) and asks again under the hold: the second request waits there for
the first one's commit - on SQLite for the database's write lock, on Postgres for the row's lock - then reads
what the first stored, and stores nothing.

The two requests' statements are put in step by the engine's own events (in_step): each request's first step
towards storing - its first "stored already?" read, or the hold - waits until both have come that far; and a
request about to store - a row added or, for a longer stay, one raised - waits until the other has come to its
own store too, or is inside its hold (where it waits for this one's lock). So the unheld code always shows
both rows, never by chance - each request has read all it reads before either stores, however many times it
asks (R-d2: it asks twice) - and the held code never waits for a lock it holds itself. A request is told apart
by its database connection. A step waits at most WAIT seconds; any wait that ran out is named in the result,
and every case expects none.

And a request that would store nothing takes no lock (the fifth adversarial check's rd-2): while another
writer holds it - on SQLite any writer, the database's write lock (a directory sync, a CSV import, the nightly
recompute); on Postgres the person's target row - a repeat open of the link, a repeat send of the form, the
beacon's repeat click, a repeat flag, a shorter or an equal stay answer at once, as they did before R-d,
instead of waiting for the lock and answering 500 (nothing_to_store_waits_for_no_lock).
"""
from __future__ import annotations

import re
import secrets
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import event

import app.db.base as base
from app.db import models as m
from app.main import app

TOKEN = "race-own-beacon-token-0123456789"
BEACON = "/api/v1/integrations/beacon/events?tenant_id={}"
WAIT = 10.0         # seconds: a step's wait for the other request (a safety net - it never runs out)
SENT = datetime(2026, 12, 20, 9, 0, tzinfo=timezone.utc)


_STEPS = (("hold", re.compile(r"\s*UPDATE\s+campaign_targets\b")),
          ("read", re.compile(r"\s*SELECT\b.*\bFROM\s+interaction_events\b", re.DOTALL)),
          ("store", re.compile(r"\s*(INSERT\s+INTO|UPDATE)\s+interaction_events\b")))


def _kind(statement: str) -> str | None:
    """Which step of storing a landing event a statement is: the hold of the person's target row, the
    "stored already?" read, the store - or none of them (SQLAlchemy breaks a statement's line before FROM)."""
    return next((kind for kind, shape in _STEPS if shape.match(statement)), None)


class _Step:
    """The two requests' statements in step (see the module's docstring)."""

    def __init__(self):
        self.cond = threading.Condition()
        self.actors: dict[int, dict] = {}       # a request's connection -> what it has done, in its hold?
        self.ran_out: list[str] = []

    @staticmethod
    def _who(conn) -> int:
        return id(conn.connection.dbapi_connection)

    def _wait(self, why: str, ready) -> None:
        if not self.cond.wait_for(ready, timeout=WAIT):
            self.ran_out.append(why)

    def before(self, conn, cursor, statement, parameters, context, executemany):
        kind = _kind(statement)
        if kind is None:
            return
        who = self._who(conn)
        with self.cond:
            if who not in self.actors:
                if len(self.actors) == 2:
                    return
                self.actors[who] = {"holding": False, "storing": False}
                self.cond.notify_all()
                self._wait("the first step", lambda: len(self.actors) == 2)
            me = self.actors[who]
            if kind == "hold":
                me["holding"] = True
            elif kind == "store":
                me["storing"] = True
                other = next(a for k, a in self.actors.items() if k != who)
                self._wait("the store", lambda: other["storing"] or other["holding"])
            self.cond.notify_all()

    def after(self, conn, cursor, statement, parameters, context, executemany):
        kind = _kind(statement)
        if kind is None:
            return
        with self.cond:
            me = self.actors.get(self._who(conn))
            if me is None:
                return
            me["holding"] = False
            self.cond.notify_all()


@contextmanager
def in_step(engine):
    step = _Step()
    event.listen(engine, "before_cursor_execute", step.before)
    event.listen(engine, "after_cursor_execute", step.after)
    try:
        yield step
    finally:
        event.remove(engine, "after_cursor_execute", step.after)
        event.remove(engine, "before_cursor_execute", step.before)


def _person(*, local_run: bool, vector=m.AttackVector.credential_harvest) -> tuple[str, str, str]:
    """An organisation with its own beacon token, one made-up person, and a running campaign of theirs - a
    sent local run (its sim_runs row), or a GoPhish campaign's - with the person's target and rid. (Its id,
    the campaign's, the rid.)"""
    rid = secrets.token_urlsafe(16)
    with base.SessionLocal() as s:
        tenant = m.Tenant(name=f"Race {uuid.uuid4().hex[:8]}")
        tenant.ingest_token = TOKEN
        s.add(tenant)
        s.flush()
        person = m.Employee(tenant_id=tenant.id, full_name="Ann Lee", email=f"ann.{rid[:6]}@race.example",
                            department="Finance", job_title="Clerk")
        campaign = m.Campaign(tenant_id=tenant.id, name="Race", tier=2, attack_vector=vector,
                              status=m.CampaignStatus.running, external_ref=None if local_run else "gp-race")
        s.add_all([person, campaign])
        s.flush()
        if local_run:
            s.add(m.SimRun(campaign_id=campaign.id, tenant_id=tenant.id, created_by="race@accounts.test",
                           sent_at=SENT, sent_by="race@accounts.test"))
        s.add(m.CampaignTarget(tenant_id=tenant.id, campaign_id=campaign.id, employee_id=person.id,
                               assigned_vector=vector, effective_tier=2, gophish_rid=rid))
        s.commit()
        return tenant.id, campaign.id, rid


def _stored(tenant_id: str, campaign_id: str) -> tuple[list, list]:
    """The person's events (kind, value, source) and the organisation's audit rows (actor, action, what)."""
    with base.SessionLocal() as s:
        events = sorted((e.event_type.value, e.value, (e.event_metadata or {}).get("source")) for e in
                        s.query(m.InteractionEvent).filter_by(campaign_id=campaign_id))
        audits = sorted((a.actor, a.action, (a.detail or {}).get("event", (a.detail or {}).get("count")))
                        for a in s.query(m.AuditLog).filter_by(tenant_id=tenant_id))
    return events, audits


def _clear(tenant_id: str, campaign_id: str) -> None:
    """The case's rows gone again (the scratch Postgres outlives a run; SQLite's file is the test's own)."""
    with base.SessionLocal() as s:
        s.query(m.InteractionEvent).filter_by(campaign_id=campaign_id).delete(synchronize_session=False)
        s.query(m.AuditLog).filter_by(tenant_id=tenant_id).delete(synchronize_session=False)
        s.query(m.CampaignTarget).filter_by(campaign_id=campaign_id).delete(synchronize_session=False)
        s.query(m.Campaign).filter_by(id=campaign_id).delete(synchronize_session=False)     # its run with it
        s.query(m.Employee).filter_by(tenant_id=tenant_id).delete(synchronize_session=False)
        s.query(m.Tenant).filter_by(id=tenant_id).delete(synchronize_session=False)
        s.commit()


def _at_once(*requests) -> tuple[list, list[str]]:
    """The requests sent at the same moment, each from a thread of its own, in step: their answers' status
    codes, and any wait that ran out."""
    with in_step(base.engine) as step, ThreadPoolExecutor(max_workers=len(requests)) as pool:
        futures = [pool.submit(request) for request in requests]
        answers = [f.result(60) for f in futures]
    return answers, step.ran_out


def _pc() -> TestClient:
    """A browser on this PC, at the landing base's host (the route answers no other)."""
    return TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000))


def _expect(got, want) -> None:
    assert got == want, f"got {got!r}"      # this module's asserts are not rewritten by pytest: say what came


def _race(local_run: bool, send) -> tuple:
    tid, cid, rid = _person(local_run=local_run)
    try:
        answers, ran_out = _at_once(lambda: send(tid, rid).status_code, lambda: send(tid, rid).status_code)
        return (answers, *_stored(tid, cid), ran_out)
    finally:
        _clear(tid, cid)


def two_opens_of_the_link_record_clicked_once():
    _expect(_race(True, lambda tid, rid: _pc().get(f"/sim/l?rid={rid}")),
            ([200, 200], [("clicked", None, "landing")],
             [("landing-route", "ingest_landing_event", "clicked")], []))


def two_sends_of_the_form_record_submitted_once():
    _expect(_race(True, lambda tid, rid: _pc().post(f"/sim/l?rid={rid}")),
            ([200, 200], [("submitted", None, "landing")],
             [("landing-route", "ingest_landing_event", "submitted")], []))


def _beacon(events):
    return lambda tid, rid: TestClient(app).post(BEACON.format(tid),
                                                 json={"token": TOKEN, "rid": rid, "events": events})


def two_beacon_posts_of_a_flag_record_it_once():
    _expect(_race(False, _beacon([{"type": "field_focus"}])),
            ([202, 202], [("field_focus", None, "beacon")],
             [("landing-beacon", "ingest_beacon_events", 1)], []))


def two_beacon_posts_of_the_same_stay_record_it_once():
    _expect(_race(False, _beacon([{"type": "dwell", "seconds": 30}])),
            ([202, 202], [("dwell", 30.0, "beacon")], [("landing-beacon", "ingest_beacon_events", 1)], []))


def _two_longer_stays(first: float, *stays: float) -> tuple[list, int]:
    """`first` stored, then two longer stays posted at once: the stays stored since, and the audit rows."""
    tid, cid, rid = _person(local_run=False)
    try:
        _expect(_beacon([{"type": "dwell", "seconds": first}])(tid, rid).status_code, 202)
        answers, ran_out = _at_once(*[
            lambda n=n: _beacon([{"type": "dwell", "seconds": n}])(tid, rid).status_code for n in stays])
        _expect((answers, ran_out), ([202, 202], []))
        events, audits = _stored(tid, cid)
        return [value for _, value, _ in events], len(audits)
    finally:
        _clear(tid, cid)


def two_longer_stays_at_once_are_one_row_the_longest():
    """Phase 9c, H-b (s5-sec-1, N3690): whichever is held first, the longer of the two is what is kept - the
    one row raised to it, never lowered to the other's, and no row more."""
    _expect(_two_longer_stays(20, 45, 60), ([60.0], 1))


def two_stays_that_pass_ten_seconds_at_once_are_one_row_more():
    """The first stay above the engine's 10 s is a row of its own beside the 5 s; the other raises it, or is
    the shorter and stores nothing."""
    _expect(_two_longer_stays(5, 45, 60), ([5.0, 60.0], 2))


CASES = [two_opens_of_the_link_record_clicked_once, two_sends_of_the_form_record_submitted_once,
         two_beacon_posts_of_a_flag_record_it_once, two_beacon_posts_of_the_same_stay_record_it_once,
         two_longer_stays_at_once_are_one_row_the_longest,
         two_stays_that_pass_ten_seconds_at_once_are_one_row_more]


# --- the fifth adversarial check's rd-2: a request that stores nothing takes no lock ------------------------

def _answer(request, page: bool = False):
    """A request's status code - and, for the link's GET, whether it got the sign-in page with the beacon (not
    the teaching page, nor an error page)."""
    r = request()
    return (r.status_code, '<script src="/sim/beacon.js"' in r.text) if page else r.status_code


def nothing_to_store_waits_for_no_lock(held) -> None:
    """A running local run's person whose click, form, field focus and a stay of 30 s are stored; then, while
    another writer holds the lock (`held(tenant_id, campaign_id)` - a context manager of the test's own: the
    lock held, and the app's database waits for it only a moment), every request that would store nothing
    answers at once and stores nothing - the link's GET its sign-in page, the form's POST its teaching page,
    the beacon 202. A hide's report of the same stay with the typing for the first time - one event old, the
    next new - waits for the lock and gives up (500): the lock is real, and every event of a batch is asked.
    Once the lock is free, its typing is stored."""
    tid, cid, rid = _person(local_run=True)

    def pc():
        return TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000),
                          raise_server_exceptions=False)

    def beacon(*events):
        return lambda: TestClient(app, raise_server_exceptions=False).post(
            BEACON.format(tid), json={"token": TOKEN, "rid": rid, "events": list(events)})

    def link():
        return pc().get(f"/sim/l?rid={rid}")

    def form():
        return pc().post(f"/sim/l?rid={rid}")

    stay, focus = {"type": "dwell", "seconds": 30}, {"type": "field_focus"}
    typed = {"type": "typed_no_submit"}
    try:
        _expect([_answer(link, page=True), _answer(form), _answer(beacon(focus)), _answer(beacon(stay))],
                [(200, True), 200, 202, 202])
        stored = ([("clicked", None, "landing"), ("dwell", 30.0, "beacon"), ("field_focus", None, "beacon"),
                   ("submitted", None, "landing")],
                  [("landing-beacon", "ingest_beacon_events", 1),
                   ("landing-beacon", "ingest_beacon_events", 1),
                   ("landing-route", "ingest_landing_event", "clicked"),
                   ("landing-route", "ingest_landing_event", "submitted")])
        _expect(_stored(tid, cid), stored)
        with held(tid, cid):
            _expect({"the link opened again": _answer(link, page=True),
                     "the form sent again": _answer(form),
                     "the beacon's click (the GET's already)": _answer(beacon({"type": "clicked"})),
                     "the field focus again": _answer(beacon(focus)),
                     "a shorter stay": _answer(beacon({"type": "dwell", "seconds": 5})),
                     "the same stay": _answer(beacon(stay)),
                     "the same stay and the focus again": _answer(beacon(stay, focus))},
                    {"the link opened again": (200, True), "the form sent again": 200,
                     "the beacon's click (the GET's already)": 202, "the field focus again": 202,
                     "a shorter stay": 202, "the same stay": 202, "the same stay and the focus again": 202})
            _expect(_answer(beacon(stay, typed)), 500)
            _expect(_stored(tid, cid), stored)
        _expect(_answer(beacon(stay, typed)), 202)
        _expect(_stored(tid, cid), (sorted([*stored[0], ("typed_no_submit", None, "beacon")]),
                                    sorted([*stored[1], ("landing-beacon", "ingest_beacon_events", 1)])))
    finally:
        _clear(tid, cid)
