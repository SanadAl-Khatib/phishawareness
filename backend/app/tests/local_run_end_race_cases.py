"""A local run ended - halted or completed - while a request that records for it waits (Phase 9c, F-b; the
ninth adversarial check's W1 = tr-1, R-g's found (a); plan section 7: "after either, the run's links record
nothing"), shared by the SQLite tests (test_local_run_end_races.py) and test_postgres.py.

The landing route's GET and POST, the beacon and the demo inbox's Open and Report each ask whether the run is
running, then wait for the person's target row (recipients.hold_target) - behind any other writer: a sync, an
import, the nightly recompute, or the end itself. An end committed in that wait must win: asked again under
the hold, record_landing_events stores nothing (design call N3575). Before F-b the click, the form and the
beacon's events were stored after the halt - and the trace's last poll, which says "halted" and on which the
console stops, showed less than the run held.

Each case commits the end in the request's own step (at_the): just before the statement that holds the row, as
another request's commit while this one waits there. The trace is read once right after the end - the
console's last poll - and again when the request has answered: the same.

What is left, on Postgres alone: the hold is the person's row, which an end does not wait for, so an event
past its last question when the end commits is stored a moment after it, and counts, as sim_runs' docstring
says (an_event_past_its_last_question_counts); on SQLite the end waits for the hold, the database's lock.

Each case makes its own organisation, account and run (the Postgres database is shared and outlives a run)."""
from __future__ import annotations

from contextlib import contextmanager

from fastapi.testclient import TestClient
from sqlalchemy import event

import app.db.base as base
from app.api import sim_runs
from app.db import models as m
from app.main import app
from app.tests.landing_race_cases import _beacon, _expect, _kind, _pc
from app.tests.local_run_inbox_race_cases import _message, _post
from app.tests.local_runs import runs_path

STAY = {"type": "dwell", "seconds": 42}
RECORDS = ("ingest_landing_event", "ingest_beacon_events", "open_sim_message", "report_sim_message")


@contextmanager
def at_the(step: str, act):
    """`act()` once, in a transaction of its own, just before a request's first `step` - "hold": the person's
    target row held; "store": the event's INSERT. Yields what it returned, in a list."""
    done: list = []

    def before(conn, cursor, statement, parameters, context, executemany):
        if not done and _kind(statement) == step:
            done.append(None)
            done[0] = act()

    event.listen(base.engine, "before_cursor_execute", before)
    try:
        yield done
    finally:
        event.remove(base.engine, "before_cursor_execute", before)


def _rid(run_id: str) -> str:
    with base.SessionLocal() as s:
        [rid] = [t.gophish_rid for t in s.query(m.CampaignTarget).filter_by(campaign_id=run_id)]
        return rid


def _recorded(tid: str, run_id: str) -> tuple[list, int]:
    """The run's events by kind, and the audit rows of recorded events."""
    with base.SessionLocal() as s:
        kinds = sorted(e.event_type.value for e in
                       s.query(m.InteractionEvent).filter_by(campaign_id=run_id))
        audits = (s.query(m.AuditLog).filter(m.AuditLog.tenant_id == tid, m.AuditLog.action.in_(RECORDS))
                  .count())
    return kinds, audits


def _trace(tid: str, run_id: str, auth: dict) -> dict:
    r = TestClient(app).get(runs_path(tid, f"/{run_id}/trace"), headers=auth)
    _expect(r.status_code, 200)
    return {k: v for k, v in r.json().items() if k != "as_of"}


def _is_teaching(r) -> bool:
    return "<form" not in r.text and "<script" not in r.text


# each request that records for the run, sent - and what it answers when the run ended while it waited
REQUESTS = {
    "the link opened": (lambda tid, run_id, mid, auth, rid: _pc().get(f"/sim/l?rid={rid}"),
                        lambda r: _expect((r.status_code, _is_teaching(r)), (200, True))),
    "the form sent": (lambda tid, run_id, mid, auth, rid: _pc().post(f"/sim/l?rid={rid}"),
                      lambda r: _expect((r.status_code, _is_teaching(r)), (200, True))),
    "the beacon's stay and typing": (
        lambda tid, run_id, mid, auth, rid: _beacon([STAY, {"type": "typed_no_submit"}])(tid, rid),
        lambda r: _expect((r.status_code, r.json()), (202, {"status": "accepted"}))),
    "the inbox's Open": (lambda tid, run_id, mid, auth, rid: _post(tid, run_id, mid, auth, "open"),
                         lambda r: _expect((r.status_code, r.json()),
                                           (409, {"detail": sim_runs.ENDED_SO_NOT_RECORDED}))),
    "the inbox's Report": (lambda tid, run_id, mid, auth, rid: _post(tid, run_id, mid, auth, "report"),
                           lambda r: _expect((r.status_code, r.json()),
                                             (409, {"detail": sim_runs.ENDED_SO_NOT_RECORDED}))),
}
CASES = [(what, how) for what in REQUESTS for how in ("halt", "complete")]
ENDED = {"halt": "halted", "complete": "completed"}


def _ended_at_the(step: str, what: str, how: str) -> tuple:
    """The request `what` sent, the run ended at its `step`: the organisation's id, the run's, the operator's
    header, the request's answer and the trace read right after the end."""
    tid, run_id, message_id, auth = _message()
    rid = _rid(run_id)

    def end():
        r = TestClient(app).post(runs_path(tid, f"/{run_id}/{how}"), headers=auth)
        return r.status_code, _trace(tid, run_id, auth)

    with at_the(step, end) as ended:
        r = REQUESTS[what][0](tid, run_id, message_id, auth, rid)
    _expect(len(ended), 1)
    status, last_poll = ended[0]
    _expect((status, last_poll["status"]), (200, ENDED[how]))
    return tid, run_id, auth, r, last_poll


def a_run_ended_while_a_request_waited_records_nothing(what: str, how: str) -> None:
    tid, run_id, auth, r, last_poll = _ended_at_the("hold", what, how)
    _expect(_recorded(tid, run_id), ([], 0))
    _expect(_trace(tid, run_id, auth), last_poll)
    REQUESTS[what][1](r)


def an_event_past_its_last_question_counts(how: str) -> None:
    """Postgres alone: declared, not closed - a lock of the run's row there would deadlock with a delete."""
    tid, run_id, auth, r, last_poll = _ended_at_the("store", "the inbox's Open", how)
    _expect((r.status_code, last_poll["people"][0]["opened_at"]), (200, None))
    _expect(_recorded(tid, run_id), (["opened"], 1))
    _expect(_trace(tid, run_id, auth)["people"][0]["opened_at"], r.json()["opened_at"])
