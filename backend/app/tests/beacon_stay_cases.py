"""A person's stays on a campaign's landing page (Phase 9c, H-b - the final review's s5-sec-1; design call
N3690), shared by the SQLite tests (test_beacon_stays.py) and test_postgres.py.

Whoever holds one link can post endless stays, each a little longer than the last. Each used to be one row
more, and every event of a post read all the earlier ones under the write lock: the posts grew slower without
end, and the run's Halt answered 500 at last. A person's stays in a campaign are now two rows at most: the
first one, and the first one above the engine's 10 s; a longer stay on the same side of the 10 s raises the
longest row there is. A post is reduced to one event a kind first, asks what is stored in one query that loads
no event, and writes a kind once at most.

The rows raised are the beacon's own (chat 73's last check, sec-3): a stay that a script of the organisation
sent through the events API, or a CSV file brought, keeps its seconds, its date and what it says of where it
came from, whatever anybody posts to the public beacon - whose longer stay is then a row of its own.

What reads the stays answers as before, but for one: a twin person has the rows the old rule stored - a row
for each stay longer than all before it - and both are read at every date (_as_the_old_rule_stored_them). The
one is Manage's Integration page (integration/status): it counts rows and dates the newest, so a stay that
only made a known one longer is no new event there - its card says "last new" (critic-1; the manager's call
N3669). Each case makes its own organisation (Postgres's database is shared and outlives a run)."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from unittest import mock

from fastapi.testclient import TestClient
from sqlalchemy import event

import app.db.base as base
from app.db import models as m
from app.integrations import beacon, recipients
from app.main import app
from app.scoring.service import load_tenant_inputs
from app.tests.accounts import headers_for
from app.tests.gophish_race_cases import Told
from app.tests.landing_race_cases import BEACON, TOKEN, _person

T = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)


def _day(n: float) -> datetime:
    return T + timedelta(days=n)


def _expect(got, want) -> None:
    assert got == want, f"got {got!r}, not {want!r}"     # not rewritten by pytest: this is no test module


def _stay(seconds) -> dict:
    return {"type": "dwell", "seconds": seconds}


def _post(tid: str, rid: str, at: datetime, *events) -> None:
    """The landing page's post at `at` - the one answer, 202."""
    with mock.patch.object(beacon, "_now", lambda: at):
        r = TestClient(app).post(BEACON.format(tid),
                                 json={"token": TOKEN, "rid": rid, "events": list(events)})
    _expect((r.status_code, r.json()), (202, {"status": "accepted"}))


def _rows(cid: str) -> list[tuple]:
    """The campaign's stays as stored, the oldest first: (seconds, when)."""
    e = m.InteractionEvent
    with base.SessionLocal() as s:
        return [(x.value, x.occurred_at) for x in
                s.query(e).filter_by(campaign_id=cid, event_type=m.EventType.dwell)
                .order_by(e.occurred_at, e.value)]


def _audits(tid: str) -> list[int]:
    """How many events each of the beacon's audit rows says it stored."""
    with base.SessionLocal() as s:
        return [a.detail["count"] for a in
                s.query(m.AuditLog).filter_by(tenant_id=tid, action="ingest_beacon_events")]


def _whole(cid: str) -> list[tuple]:
    """The campaign's stays with what each says of where it came from, the oldest first."""
    e = m.InteractionEvent
    with base.SessionLocal() as s:
        return [(x.value, x.occurred_at, x.event_metadata) for x in
                s.query(e).filter_by(campaign_id=cid, event_type=m.EventType.dwell)
                .order_by(e.occurred_at, e.value)]


OURS = {"source": "beacon"}


def _put(cid: str, *stays, metadata=OURS) -> None:
    """Stays put in the table as the old rule stored them, a row each: (seconds, when) - or, with a `metadata`
    of its own, as the events API stores a script's."""
    with base.SessionLocal() as s:
        t = s.query(m.CampaignTarget).filter_by(campaign_id=cid).one()
        s.add_all(m.InteractionEvent(tenant_id=t.tenant_id, campaign_id=cid, employee_id=t.employee_id,
                                     event_type=m.EventType.dwell, value=seconds, occurred_at=at,
                                     event_metadata=metadata) for seconds, at in stays)
        s.commit()


# --- how many rows ------------------------------------------------------------------------------------------
def fifty_growing_stays_in_one_post_are_one_row() -> None:
    """0.5, 1.0, ... 25.0 s in one post: the longest, once - and the audit row says one."""
    tid, cid, rid = _person(local_run=True)
    _post(tid, rid, T, *[_stay(n / 2) for n in range(1, 51)])
    _expect((_rows(cid), _audits(tid)), ([(25.0, T)], [1]))


def growing_stays_over_many_posts_are_two_rows() -> None:
    """1 s, 2 s, ... 40 s, a post a day: the first row grows to 10 s, which does not score; 11 s is above it
    and a second row, dated its own day, which grows to 40 s. The audit has a row for each of the two."""
    tid, cid, rid = _person(local_run=True)
    for n in range(1, 41):
        _post(tid, rid, _day(n), _stay(n))
    _expect((_rows(cid), _audits(tid)), ([(10.0, _day(1)), (40.0, _day(11))], [1, 1]))


def a_first_stay_above_ten_seconds_is_the_only_row() -> None:
    tid, cid, rid = _person(local_run=False)
    for day, seconds in enumerate((12, 11, 12, 90, 5, 90.5)):
        _post(tid, rid, _day(day), _stay(seconds))
    _expect((_rows(cid), _audits(tid)), ([(90.5, T)], [1]))


def a_longer_stay_beside_a_new_flag_is_raised_and_the_flag_stored() -> None:
    tid, cid, rid = _person(local_run=False)
    _post(tid, rid, T, _stay(20))
    _post(tid, rid, _day(1), _stay(30), {"type": "typed_no_submit"}, _stay(25))
    _expect((_rows(cid), _audits(tid)), ([(30.0, T)], [1, 1]))
    with base.SessionLocal() as s:
        _expect([(x.occurred_at, x.value) for x in s.query(m.InteractionEvent).filter_by(
            campaign_id=cid, event_type=m.EventType.typed_no_submit)], [(_day(1), None)])


# --- what reads them ----------------------------------------------------------------------------------------
# a page of many visits: (its day, the stay it told); the click came with the first
VISITS = ((0, 3), (1, 8), (2, 10), (3, 12), (4, 11), (5, 60), (6, 60), (7, 300))
# the depth at each date, by hand: the click 15; the stay's 5 from the first one above 10 s, day 3's 12 s
DEPTHS = {-1: None, 0: 15, 0.5: 15, 1: 15, 2: 15, 2.9: 15, 3: 20, 4: 20, 5: 20, 6.5: 20, 7: 20, 30: 20}


def _read(tid: str, cid: str, local_run: bool) -> dict:
    """What each reader says of the campaign's one person: the scores at every date of DEPTHS (the trend's
    points: the events up to then) and with every event (Recompute's), Manage's events, the live trace's
    longest stay, and the beacon's card on Manage's Integration page: its events, of which kinds, the last."""
    client = TestClient(app)
    auth = headers_for(client, tid, "operator")
    with base.SessionLocal() as s:
        inputs = load_tenant_inputs(s, tid)

        def depth(**when):
            scored = [(cs.compromise_depth, cs.engaged, tuple(cs.reasons))
                      for _, cs in inputs.score(**when)[1]]
            return scored[0] if scored else None
        read = {"at": {n: depth(as_of=_day(n), until=_day(n)) for n in DEPTHS}, "now": depth(as_of=_day(40))}

    def get(path):
        r = client.get(f"/api/v1/tenants/{tid}{path}", headers=auth)
        _expect(r.status_code, 200)
        return r.json()
    read["manage"] = [c["events"] for c in get("/manage/campaigns")]
    [card] = [x for x in get("/manage/integration/status")["sources"] if x["source"] == "beacon"]
    read["card"] = (card["total_events"], card["event_types"], datetime.fromisoformat(card["last_event_at"]))
    if local_run:
        read["trace"] = [(p["longest_stay_s"], p["compromise_depth"])
                         for p in get(f"/sim/runs/{cid}/trace")["people"]]
    return read


def _the_same_but_the_card(got: dict, old: dict, card: tuple, olds: tuple) -> None:
    """Both read alike, except by the one reader that counts rows: what the beacon's card says of each."""
    _expect((got.pop("card"), old.pop("card")), (card, olds))
    _expect(got, old)


def a_scripts_stay_between_the_beacons_leaves_the_readers_as_before() -> None:
    """31.5 s told by a script on day 2.5, between the VISITS: the first above 10 s is the script's, and of
    the beacon's own later ones only those longer than it were ever stored."""
    script, sides = SCRIPTS[0], {}
    for who in ("now", "old rule"):
        tid, cid, rid = _person(local_run=False)
        _post(tid, rid, T, {"type": "clicked"})
        if who == "now":
            for day, seconds in VISITS:
                if day == 3:
                    _put(cid, (31.5, _day(2.5)), metadata=script)
                _post(tid, rid, _day(day), _stay(seconds))
            _expect(_whole(cid), [(10.0, T, OURS), (31.5, _day(2.5), script), (300.0, _day(5), OURS)])
        else:
            _put(cid, (3, T), (8, _day(1)), (10, _day(2)), (60, _day(5)), (300, _day(7)))
            _put(cid, (31.5, _day(2.5)), metadata=script)
        sides[who] = _read(tid, cid, local_run=False)
    _expect({n: at and at[0] for n, at in sides["now"]["at"].items()}, {**DEPTHS, 2.9: 20})
    _the_same_but_the_card(sides["now"], sides["old rule"], (3, {"clicked": 1, "dwell": 2}, _day(5)),
                           (6, {"clicked": 1, "dwell": 5}, _day(7)))


def _as_the_old_rule_stored_them(local_run: bool) -> None:
    tid, cid, rid = _person(local_run=local_run)
    tid2, old, rid2 = _person(local_run=local_run)
    for page in ((tid, rid), (tid2, rid2)):
        _post(*page, T, {"type": "clicked"})
    for day, seconds in VISITS:
        _post(tid, rid, _day(day), _stay(seconds))
    _put(old, (3, T), (8, _day(1)), (10, _day(2)), (12, _day(3)), (60, _day(5)), (300, _day(7)))
    got = _read(tid, cid, local_run)
    _expect({n: at and at[0] for n, at in got["at"].items()}, DEPTHS)
    _expect((got["now"][0], got["manage"]), (20, [2]))
    if local_run:
        _expect(got["trace"], [(300, 20)])
    _the_same_but_the_card(got, _read(tid2, old, local_run), (3, {"clicked": 1, "dwell": 2}, _day(3)),
                           (7, {"clicked": 1, "dwell": 6}, _day(7)))
    _expect(_rows(cid), [(10.0, T), (300.0, _day(3))])


def a_local_runs_readers_answer_as_when_each_longer_stay_was_a_row() -> None:
    _as_the_old_rule_stored_them(local_run=True)


def a_gophish_campaigns_readers_answer_as_when_each_longer_stay_was_a_row() -> None:
    _as_the_old_rule_stored_them(local_run=False)


def rows_stored_before_stay_and_the_longest_is_raised() -> None:
    """Four rows of the old rule: a longer stay raises the longest and touches no other - 12 s stays the first
    above 10 s, on its day - and a shorter one changes nothing."""
    before = [(5.0, T), (12.0, _day(1)), (15.0, _day(2)), (30.0, _day(3))]
    tid, cid, rid = _person(local_run=False)
    _put(cid, *before)
    _post(tid, rid, _day(4), _stay(60))
    _post(tid, rid, _day(5), _stay(45))
    _expect((_rows(cid), _audits(tid)), ([*before[:3], (60.0, _day(3))], []))


def a_row_without_its_seconds_is_a_stay_of_none() -> None:
    """The beacon stores one so when a post tells no seconds: it counts as 0 s, as the engine reads it - and
    grows as a first stay."""
    tid, cid, rid = _person(local_run=False)
    _put(cid, (None, T))
    _post(tid, rid, _day(1), _stay(0))
    _expect(_rows(cid), [(None, T)])
    _post(tid, rid, _day(2), _stay(4))
    _expect(_rows(cid), [(4.0, T)])
    _post(tid, rid, _day(3), _stay(20))
    _expect((_rows(cid), _audits(tid)), ([(4.0, T), (20.0, _day(3))], [1]))
    tid, cid, rid = _person(local_run=False)
    _put(cid, (None, T), (5, _day(1)))          # and never the longest, whatever an engine sorts a NULL as
    _post(tid, rid, _day(2), _stay(8))
    _expect(_rows(cid), [(None, T), (8.0, _day(1))])


# what a script of the organisation says of where its events came from - and what one says that does not: the
# events API takes an event without any metadata, and a CSV file has no column for it
SCRIPTS = ({"source": "our-lms", "page": 7}, {"page": 7}, {"source": None}, {"source": "Beacon"}, {}, None)


def a_stay_of_another_writer_is_never_changed() -> None:
    """A script's 31.5 s, then 45 s, 60 s and 50 s told by the public beacon: the script's row stays as it was
    sent, and the beacon has one of its own, on the audit log, dated when it passed the script's and raised by
    the next - whatever the script said of itself."""
    for metadata in SCRIPTS:
        tid, cid, rid = _person(local_run=False)
        _put(cid, (31.5, T), metadata=metadata)
        _post(tid, rid, _day(1), _stay(20))                     # not the longest: nothing
        _expect((_whole(cid), _audits(tid)), ([(31.5, T, metadata)], []))
        for day, seconds in ((2, 45), (3, 60), (4, 50)):
            _post(tid, rid, _day(day), _stay(seconds))
        _expect((_whole(cid), _audits(tid)), ([(31.5, T, metadata), (60.0, _day(2), OURS)], [1]))


def each_writers_stay_is_raised_on_its_own_side_of_ten_seconds() -> None:
    """The beacon's 3 s, a script's 31.5 s a day later, then 45 s told by the beacon: its 3 s raised would be
    a stay above 10 s dated before there was one. A row more, dated its day - and never a third. A script's
    8 s beside it, below the 10: the beacon's own 3 s is what 9 s raises."""
    script = SCRIPTS[0]
    tid, cid, rid = _person(local_run=False)
    _post(tid, rid, T, _stay(3))
    _put(cid, (31.5, _day(1)), metadata=script)
    for day, seconds in ((2, 45), (3, 60), (4, 9), (5, 300)):
        _post(tid, rid, _day(day), _stay(seconds))
    _expect((_whole(cid), _audits(tid)),
            ([(3.0, T, OURS), (31.5, _day(1), script), (300.0, _day(2), OURS)], [1, 1]))
    tid, cid, rid = _person(local_run=False)
    _post(tid, rid, T, _stay(3))
    _put(cid, (8, _day(1)), metadata=script)
    _post(tid, rid, _day(2), _stay(9))
    _expect((_whole(cid), _audits(tid)), ([(9.0, T, OURS), (8.0, _day(1), script)], [1]))
    tid, cid, rid = _person(local_run=False)                    # the beacon's own row is a click: no stay
    _post(tid, rid, T, {"type": "clicked"})
    _put(cid, (8, _day(1)), metadata=script)
    _post(tid, rid, _day(2), _stay(9))
    _expect((_whole(cid), _audits(tid)), ([(8.0, _day(1), script), (9.0, _day(2), OURS)], [1, 1]))
    with base.SessionLocal() as s:
        _expect([x.value for x in s.query(m.InteractionEvent).filter_by(
            campaign_id=cid, event_type=m.EventType.clicked)], [None])


def nobody_elses_stay_and_no_other_campaigns_is_touched() -> None:
    """A colleague's longer stay in the same campaign, and the person's own in another campaign, are neither
    asked nor raised - told by the beacon too, so that nothing but whose they are keeps them apart."""
    tid, cid, rid = _person(local_run=False)
    with base.SessionLocal() as s:
        ann = s.query(m.CampaignTarget).filter_by(campaign_id=cid).one().employee_id
        bob = m.Employee(tenant_id=tid, full_name="Bob Ray", email=f"bob.{rid[:6]}@race.example",
                         department="Finance", job_title="Clerk")
        other = m.Campaign(tenant_id=tid, name="Before", tier=2, status=m.CampaignStatus.running,
                           attack_vector=m.AttackVector.credential_harvest)
        s.add_all([bob, other])
        s.flush()
        for campaign, who, seconds in ((cid, bob.id, 500), (other.id, ann, 400)):
            s.add(m.InteractionEvent(tenant_id=tid, campaign_id=campaign, employee_id=who, value=seconds,
                                     event_type=m.EventType.dwell, occurred_at=T, event_metadata=OURS))
        s.commit()
        bob = bob.id
    for day, seconds in ((1, 20), (2, 30)):
        _post(tid, rid, _day(day), _stay(seconds))
    with base.SessionLocal() as s:
        _expect({(e.campaign_id == cid, e.employee_id == bob, e.value, e.occurred_at) for e in
                 s.query(m.InteractionEvent).filter_by(tenant_id=tid)},
                {(True, True, 500.0, T), (False, False, 400.0, T), (True, False, 30.0, _day(1))})


def a_stay_that_waited_is_dated_when_it_came() -> None:
    """Told before the rid was known and applied after a shorter one was stored: the row is raised, and dated
    the earlier of the two - the old rule's row for it had that date. A shorter one adds nothing."""
    now = datetime.now(timezone.utc).replace(microsecond=0)      # what waits longer than a day is dropped
    came, stored = now - timedelta(hours=3), now - timedelta(hours=2)
    for waited, want in ((60, [(60.0, came)]), (30, [(40.0, stored)])):
        tid, cid, rid = _person(local_run=False)
        _post(tid, rid, stored, _stay(40))
        with base.SessionLocal() as s:
            s.add(m.BeaconPending(tenant_id=tid, gophish_rid=rid, events=[_stay(waited)],
                                  received_at=came))
            s.commit()
            recipients.apply_pending(s, s.query(m.CampaignTarget).filter_by(campaign_id=cid).one())
            s.commit()
        _expect(_rows(cid), want)


NONE = {"type": "dwell"}        # a stay told without its seconds: a stay of none


def a_stay_of_none_is_not_longer_than_a_scripts_below_zero() -> None:
    """A script that measures end minus start may send a little less than 0 - the events API takes any number.
    A stay of none, or of 0 s, told by the beacon beside it adds nothing, and the rest of its post is stored;
    the first real one is a row of the beacon's own."""
    script = SCRIPTS[0]
    tid, cid, rid = _person(local_run=False)
    _put(cid, (-0.2, T), metadata=script)
    _post(tid, rid, _day(1), {"type": "field_focus"}, NONE)
    _post(tid, rid, _day(2), NONE)
    _post(tid, rid, _day(2), _stay(0))
    _expect((_whole(cid), _audits(tid)), ([(-0.2, T, script)], [1]))
    with base.SessionLocal() as s:
        _expect([x.occurred_at for x in s.query(m.InteractionEvent).filter_by(
            campaign_id=cid, event_type=m.EventType.field_focus)], [_day(1)])
    _post(tid, rid, _day(3), _stay(4))
    _expect((_whole(cid), _audits(tid)), ([(-0.2, T, script), (4.0, _day(3), OURS)], [1, 1]))


def a_stay_of_none_that_waited_stops_neither_the_click_nor_the_sync() -> None:
    """The same post, come before GoPhish had reported the rid: the webhook that brings the click, or the
    sync, applies what waited - each answered 500, and stored nothing, for as long as it waited."""
    script = SCRIPTS[0]
    for told_by, answer in (("deliver", (200, "recorded")), ("sync", (1, 0))):
        t = Told(known=False)
        with base.SessionLocal() as s:
            s.add(m.InteractionEvent(tenant_id=t.tid, campaign_id=t.cid, employee_id=t.eid, value=-0.2,
                                     event_type=m.EventType.dwell, occurred_at=T, event_metadata=script))
            s.commit()
        _post(t.tid, t.rid, datetime.now(timezone.utc), NONE)
        _expect(t.signals(), (None, ["dwell"], 1))
        with t.listed():
            _expect(getattr(t, told_by)(), answer)
        _expect((t.signals(), _whole(t.cid)), ((t.rid, ["clicked", "dwell"], 0), [(-0.2, T, script)]))


# --- what a post costs --------------------------------------------------------------------------------------
@contextmanager
def _watched():
    """The statements sent, and the events loaded as rows."""
    seen, loaded = [], []

    def before(conn, cursor, statement, parameters, context, executemany):
        seen.append(statement)

    def load(row, context):
        loaded.append(row)

    event.listen(base.engine, "before_cursor_execute", before)
    event.listen(m.InteractionEvent, "load", load)
    try:
        yield seen, loaded
    finally:
        event.remove(m.InteractionEvent, "load", load)
        event.remove(base.engine, "before_cursor_execute", before)


def _cost(tid: str, rid: str, at: datetime, *events) -> list[str]:
    with _watched() as (seen, loaded):
        _post(tid, rid, at, *events)
    _expect(len(loaded), 0)
    return seen


def _about(statements: list[str]) -> tuple[int, int, int]:
    """How many of them read, add and change events (SQLAlchemy breaks a statement's line before FROM)."""
    return tuple(sum(q.lstrip().startswith(verb) and shape in q for q in statements) for verb, shape in (
        ("SELECT", "FROM interaction_events"), ("INSERT", "INTO interaction_events"),
        ("UPDATE", "UPDATE interaction_events")))


def a_post_costs_the_same_after_one_stay_and_after_five_hundred() -> None:
    """The same statements, word for word, and no event loaded: for a longer stay after one stay, after sixty
    longer ones and after 500 rows of the old rule; for fifty of them in one post; and for a stay that is
    not the longest, which takes no lock. What is stored is asked before the person's row is held and once
    more under it (N3440), and one row is raised."""
    tid, cid, rid = _person(local_run=False)
    _post(tid, rid, T, _stay(11))
    one = _cost(tid, rid, _day(1), _stay(12))
    _expect(_about(one), (2, 0, 1))
    shorter = _cost(tid, rid, _day(1), _stay(5))
    _expect(_about(shorter), (1, 0, 0))
    for n in range(60):
        _post(tid, rid, _day(1), _stay(13 + n))
    _expect(_cost(tid, rid, _day(2), _stay(100)), one)
    _put(cid, *[(200 + n, _day(2) + timedelta(seconds=n)) for n in range(500)])
    _expect(_cost(tid, rid, _day(3), _stay(1000)), one)
    _expect(_cost(tid, rid, _day(3), *[_stay(1001 + n) for n in range(50)]), one)
    _expect(_cost(tid, rid, _day(3), _stay(5)), shorter)
    _expect((len(_rows(cid)), max(seconds for seconds, _ in _rows(cid))), (501, 1050.0))


def every_kind_at_once_costs_one_read_and_one_write_a_kind_at_most() -> None:
    kinds = [{"type": "clicked"}, _stay(12), {"type": "field_focus"}, {"type": "typed_no_submit"}]
    tid, cid, rid = _person(local_run=False)
    read, added, changed = _about(_cost(tid, rid, T, *(kinds * 12)))
    _expect((read, 1 <= added <= len(kinds), changed), (2, True, 0))
    with base.SessionLocal() as s:
        _expect(s.query(m.InteractionEvent).filter_by(campaign_id=cid).count(), len(kinds))
    _expect(_audits(tid), [len(kinds)])


def stays_of_a_person_not_known_yet_wait_as_one() -> None:
    """beacon_pending: one row a rid, one entry a kind, the longest stay - so a post costs the same whatever
    came before it."""
    tid, _, _rid = _person(local_run=False)
    now = datetime.now(timezone.utc)
    _post(tid, "nobodyYet01", now, {"type": "clicked"}, _stay(1))
    second = _cost(tid, "nobodyYet01", now, _stay(2))
    for n in range(3, 60):
        _post(tid, "nobodyYet01", now, _stay(n))
    _expect(_cost(tid, "nobodyYet01", now, *[_stay(60 + n / 10) for n in range(50)]), second)
    with base.SessionLocal() as s:
        _expect([(p.gophish_rid, p.events) for p in s.query(m.BeaconPending).filter_by(tenant_id=tid)],
                [("nobodyYet01", [{"type": "clicked"}, _stay(64.9)])])


CASES = [fifty_growing_stays_in_one_post_are_one_row, growing_stays_over_many_posts_are_two_rows,
         a_first_stay_above_ten_seconds_is_the_only_row,
         a_longer_stay_beside_a_new_flag_is_raised_and_the_flag_stored,
         a_local_runs_readers_answer_as_when_each_longer_stay_was_a_row,
         a_gophish_campaigns_readers_answer_as_when_each_longer_stay_was_a_row,
         a_scripts_stay_between_the_beacons_leaves_the_readers_as_before,
         rows_stored_before_stay_and_the_longest_is_raised, a_row_without_its_seconds_is_a_stay_of_none,
         a_stay_of_another_writer_is_never_changed,
         each_writers_stay_is_raised_on_its_own_side_of_ten_seconds,
         nobody_elses_stay_and_no_other_campaigns_is_touched, a_stay_that_waited_is_dated_when_it_came,
         a_stay_of_none_is_not_longer_than_a_scripts_below_zero,
         a_stay_of_none_that_waited_stops_neither_the_click_nor_the_sync,
         a_post_costs_the_same_after_one_stay_and_after_five_hundred,
         every_kind_at_once_costs_one_read_and_one_write_a_kind_at_most,
         stays_of_a_person_not_known_yet_wait_as_one]
