"""The final security review's py-1, PhishAwareness's half: the portal's signal of an active person without a
stored score read 0 / Low / nothing engaged, which the portal took for a real score. A recompute stores a
score for every ACTIVE person, so an active one without has not been recomputed since they were added or came
back. The signal says so now: `scored`."""
import pytest

import app.db.base as base
from app.db import models as m
from app.tests.test_portal_campaigns_engaged import (
    TOKEN,
    _by_email,
    _campaign,
    _events,
    _person,
    _recompute,
    _tenant,
)
from app.tests.test_portal_campaigns_engaged import client as client  # the module's fixture

HEADERS = {"X-Portal-Token": TOKEN}


def _list(client, tid) -> dict:
    r = client.get(f"/api/v1/tenants/{tid}/portal/employees", headers=HEADERS)
    assert r.status_code == 200, r.text
    return {row["employee_id"]: row for row in r.json()}


def _set_active(eid, active: bool) -> None:
    with base.SessionLocal() as s:
        s.get(m.Employee, eid).active = active
        s.commit()


def test_a_person_is_scored_from_the_first_recompute_on(client):
    tid = _tenant()
    ann = _person(tid)
    assert _by_email(client, tid, ann)["scored"] is False and _list(client, tid)[ann]["scored"] is False
    _recompute(tid)                                            # nothing to score: 0 / Low, and stored
    signal = _by_email(client, tid, ann)
    assert (signal["scored"], signal["hrs"], signal["hrs_band"]) == (True, 0.0, "Low")
    assert _list(client, tid)[ann]["scored"] is True


def test_somebody_back_from_leave_is_not_scored_until_the_next_recompute(client):
    """The review's sequence, as the portal hears it: scored, away (a night's recompute drops the score),
    back, recomputed. In between the signal is active, 0 / Low - and says that this is no score."""
    tid = _tenant()
    ann = _person(tid)
    _events(tid, _campaign(tid), ann, "clicked", "submitted")
    _recompute(tid)
    before = _by_email(client, tid, ann)
    assert before["scored"] is True and before["hrs"] > 0
    _set_active(ann, False)
    _recompute(tid)
    away = _by_email(client, tid, ann)
    assert (away["active"], away["scored"], away["hrs"]) == (False, False, 0.0)
    _set_active(ann, True)
    back = _by_email(client, tid, ann)
    assert (back["active"], back["scored"], back["hrs"], back["campaigns_engaged"]) == (True, False, 0.0, 0)
    _recompute(tid)
    again = _by_email(client, tid, ann)
    assert (again["scored"], again["hrs"], again["campaigns_engaged"]) == (True, before["hrs"], 1)


@pytest.mark.parametrize("write", ["risk-floor", "inperson-flag"])
def test_the_answer_of_a_write_says_it_too(client, write):
    """The floor's write recomputes the organisation first, so its answer is a score; the mark's does not."""
    tid = _tenant()
    ann = _person(tid)
    body = {"value": 35} if write == "risk-floor" else {"on": True, "reason": "x"}
    r = client.post(f"/api/v1/tenants/{tid}/portal/employees/{ann}/{write}", json=body, headers=HEADERS)
    assert r.status_code == 200, r.text
    assert r.json()["scored"] is (write == "risk-floor")
