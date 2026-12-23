"""The demo inbox's Open and Report of ONE message at the same moment (Phase 9c, R8 - PLAN_PHASE9C_BUILD.md
section 7; TR-01, SR-10; audit M4), shared by the SQLite tests (test_local_run_inbox_races.py) and
test_postgres.py. Built on landing_race_cases' own steps (in_step): both requests have asked "stored
already?" before either stores.

- two Opens, or two Reports, of one message at once: one event, one audit row, both answered the same
  `Message`, with the one event's time;
- an Open and a Report at once: one of each;
- an Open recorded already asks for no lock: while another writer holds it (SQLite's database lock; Postgres's
  row of the person's target), it answers at once - as the landing page's repeats do (rd-2, N3440).

Each case makes its own organisation, account and run (the Postgres database is shared and outlives a run)."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi.testclient import TestClient

import app.db.base as base
from app.db import models as m
from app.main import app
from app.tests.landing_race_cases import _at_once, _expect, _person
from app.tests.local_runs import runs_path, signed_in

SENT = datetime(2026, 12, 22, 9, 0, tzinfo=timezone.utc)


def _message() -> tuple[str, str, str, dict]:
    """A sent, running run of one person with their message, and an operator: (the organisation's id, the
    run's, the message's, the operator's header)."""
    tid, run_id, _rid = _person(local_run=True)
    with base.SessionLocal() as s:
        [target] = s.query(m.CampaignTarget).filter_by(campaign_id=run_id)
        message = m.SimMessage(tenant_id=tid, campaign_id=run_id, target_id=target.id,
                               employee_id=target.employee_id, sender_name="Payroll Team",
                               sender_address="payroll.team@race.example", subject="Your payslip",
                               sent_at=SENT, body={"greeting": "Hello Ann,", "paragraphs": ["It is ready."],
                                     "button_label": "View", "sign_off": "Regards,"})
        s.add(message)
        s.commit()
        message_id = message.id
    auth, _ = signed_in(tid, "operator")
    return tid, run_id, message_id, auth


def _post(tid: str, run_id: str, message_id: str, auth: dict, how: str, **kw):
    return TestClient(app, **kw).post(runs_path(tid, f"/{run_id}/messages/{message_id}/{how}"), headers=auth,
                                      json={})


def _stored(tid: str, run_id: str) -> tuple[list, list]:
    with base.SessionLocal() as s:
        events = sorted((e.event_type.value, e.event_metadata["source"])
                        for e in s.query(m.InteractionEvent).filter_by(campaign_id=run_id))
        audits = sorted(a.detail["event"] for a in s.query(m.AuditLog).filter(
            m.AuditLog.tenant_id == tid, m.AuditLog.action.in_(("open_sim_message", "report_sim_message"))))
    return events, audits


def _twice(how: str, kind: str) -> None:
    tid, run_id, message_id, auth = _message()
    answers, ran_out = _at_once(*[lambda: _post(tid, run_id, message_id, auth, how)] * 2)
    _expect((ran_out, [a.status_code for a in answers]), ([], [200, 200]))
    first, second = (a.json() for a in answers)
    _expect(first, second)
    _expect(first[f"{kind}_at"] is not None, True)
    _expect(_stored(tid, run_id), ([(kind, "inbox")], [kind]))


def two_opens_of_a_message_record_it_opened_once():
    _twice("open", "opened")


def two_reports_of_a_message_record_it_reported_once():
    _twice("report", "reported")


def an_open_and_a_report_at_once_record_one_of_each():
    tid, run_id, message_id, auth = _message()
    answers, ran_out = _at_once(lambda: _post(tid, run_id, message_id, auth, "open"),
                                lambda: _post(tid, run_id, message_id, auth, "report"))
    _expect((ran_out, [a.status_code for a in answers]), ([], [200, 200]))
    _expect(_stored(tid, run_id), ([("opened", "inbox"), ("reported", "inbox")], ["opened", "reported"]))


CASES = [two_opens_of_a_message_record_it_opened_once, two_reports_of_a_message_record_it_reported_once,
         an_open_and_a_report_at_once_record_one_of_each]


def a_repeat_waits_for_no_lock(held) -> None:
    """The message opened; then, while another writer holds the lock (`held(tenant_id, campaign_id)` - a
    context manager of the test's own: the app's database waits for the lock only a moment), a second Open
    answers at once and stores nothing; a first Report waits and gives up (500) - the lock is real - and is
    stored once the lock is free."""
    tid, run_id, message_id, auth = _message()

    def answer(how):
        return _post(tid, run_id, message_id, auth, how, raise_server_exceptions=False)

    opened = answer("open")
    _expect(opened.status_code, 200)
    with held(tid, run_id):
        again = answer("open")
        _expect((again.status_code, again.json()), (200, opened.json()))
        _expect(answer("report").status_code, 500)
        _expect(_stored(tid, run_id), ([("opened", "inbox")], ["opened"]))
    _expect(answer("report").status_code, 200)
    _expect(_stored(tid, run_id), ([("opened", "inbox"), ("reported", "inbox")], ["opened", "reported"]))
