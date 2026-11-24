"""`again` errs towards telling (Phase 7b, the re-review's RB2-2 - FX111; the manager's call N631; FX80 built
`again`). PhishAwareness answers a repeat of the same widening - the same giver, employee, countries and LAST
DAY as told - within its hour `throttled`: nobody is told. It never hears of a removal (N338), so the portal
says when a widening was taken away: `again` - told, not throttled. It is true when none of this
administrator's allowances for this employee with these countries and THIS end is active, and one of them -
to any end (a change of the organisation's time zone moves the end of the same last day) - given within
TOLD_EVERY and a margin of five minutes (PhishAwareness counts its hour from its own record, made later) was
taken away. Telling once more costs one email within the day's cap; not telling is RS1 again. Each row of
N631's table is a test, with three more; the real client runs, only httpx.post answers "ok"
(test_allow_again_after_removal's helpers)."""
from __future__ import annotations

from datetime import timedelta

import app.db as dbm
from app import models as m
from app.tests import test_admin_allow_until as allow
from app.tests import test_allow_again_after_removal as again
from app.tests import test_employee_sign_in_countries as c

mail_env, table, clock, people = c.mail_env, c.table, c.clock, c.people          # their fixtures
OTHER_DAY = "2026-11-20"                                 # allow.UNTIL is the 19th


def _given(boss, entry, until=allow.UNTIL) -> str:
    """One "Allow until" wider than the entry (US and Japan; the entry's own was the US): its id."""
    r = allow._allow(boss, entry, **again.WIDER, until=until)
    assert r.status_code == 200, r.text
    return r.json()["allowance"]["id"]


def _removed(boss2, allowance_id) -> None:
    assert allow._remove(boss2, allowance_id).status_code == 200


def _blocked_for(email) -> str:
    """`email`'s sign-in from the US is stopped by Block: its entry."""
    c._set("block")
    _, _, r = c._code_step(c.US_IP, email=email)
    assert (r.status_code, r.json().get("code")) == (403, "needs_approval"), r.text
    with dbm.SessionLocal() as db:
        return (db.query(m.PortalSignInEvent).filter_by(kind="blocked_country", user_id=c._id(email))
                .order_by(m.PortalSignInEvent.created_at.desc()).first().id)


def _ready(fake_pa, monkeypatch):
    """Ann's entry, Boss and Boss2 signed in; then what the portal tells PhishAwareness (each "ok")."""
    entry = allow._blocked()
    boss, boss2 = allow._admin(fake_pa), allow._admin(fake_pa, email=allow.BOSS2)
    return entry, boss, boss2, again._tellings(monkeypatch)


def _again(calls) -> list[bool]:
    return [x.get("again", "absent") for x in calls]


# --- N631's table (same giver, employee, countries) ----------------------------------------------------
def test_nothing_before_is_no_again(fake_pa, people, monkeypatch):
    entry, boss, _, calls = _ready(fake_pa, monkeypatch)
    _given(boss, entry)
    assert _again(calls) == [False]


def test_the_same_day_given_and_active_is_no_again(fake_pa, people, monkeypatch):
    entry, boss, _, calls = _ready(fake_pa, monkeypatch)
    _given(boss, entry)
    _given(boss, entry)
    assert _again(calls) == [False, False]


def test_the_same_day_given_and_removed_is_again(fake_pa, people, monkeypatch):
    entry, boss, boss2, calls = _ready(fake_pa, monkeypatch)
    _removed(boss2, _given(boss, entry))
    _given(boss, entry)
    assert _again(calls) == [False, True]


def test_that_one_given_again_and_active_is_no_again_for_the_next_repeat(fake_pa, people, monkeypatch):
    entry, boss, boss2, calls = _ready(fake_pa, monkeypatch)
    _removed(boss2, _given(boss, entry))
    _given(boss, entry)                                  # told as again ...
    _given(boss, entry)                                  # ... and this one is a repeat of an active one
    assert _again(calls) == [False, True, False]


def test_another_day_active_and_the_same_day_removed_is_again(fake_pa, people, monkeypatch):
    entry, boss, boss2, calls = _ready(fake_pa, monkeypatch)
    first = _given(boss, entry)
    _given(boss, entry, until=OTHER_DAY)
    _removed(boss2, first)
    _given(boss, entry)
    assert _again(calls) == [False, False, True]


def test_the_same_day_active_and_another_day_removed_is_no_again(fake_pa, people, monkeypatch):
    entry, boss, boss2, calls = _ready(fake_pa, monkeypatch)
    _given(boss, entry)
    _removed(boss2, _given(boss, entry, until=OTHER_DAY))
    _given(boss, entry)
    assert _again(calls) == [False, False, False]


def test_a_time_zone_change_in_between_and_the_same_day_removed_is_again(fake_pa, people, monkeypatch):
    """The reviewer's proof (RB2-2): the same last day ends at another instant once the organisation's zone
    is changed - PhishAwareness, which names it by the day, would throttle it."""
    entry, boss, boss2, calls = _ready(fake_pa, monkeypatch)       # Paris
    _removed(boss2, _given(boss, entry))
    c._set("block", time_zone="America/New_York")
    _given(boss, entry)
    assert [(x["until"], x["again"]) for x in calls] == [(allow.UNTIL, False), (allow.UNTIL, True)]


def test_past_the_hour_and_its_margin_is_no_again(fake_pa, people, clock, monkeypatch):
    entry, boss, boss2, calls = _ready(fake_pa, monkeypatch)
    _removed(boss2, _given(boss, entry))
    clock[0] += timedelta(minutes=66)
    _given(allow._admin(fake_pa), entry)                 # a fresh sign-in, past the hour and five minutes
    assert _again(calls) == [False, False]


# --- three more: the margin, "taken away", and the employee ----------------------------------------------
def test_past_the_hour_within_its_margin_is_again(fake_pa, people, clock, monkeypatch):
    """PhishAwareness's hour runs from its own record, made after the portal's request began (and on its own
    clock): within five minutes past the portal's hour it may still throttle - so it is told as again."""
    entry, boss, boss2, calls = _ready(fake_pa, monkeypatch)
    _removed(boss2, _given(boss, entry))
    clock[0] += timedelta(minutes=62)
    _given(allow._admin(fake_pa), entry)
    assert _again(calls) == [False, True]


def test_another_day_given_and_nothing_taken_away_is_no_again(fake_pa, people, monkeypatch):
    entry, boss, _, calls = _ready(fake_pa, monkeypatch)
    _given(boss, entry)
    _given(boss, entry, until=OTHER_DAY)                 # a first telling of that day
    assert _again(calls) == [False, False]


def test_another_days_removal_tells_a_new_day_as_again(fake_pa, people, monkeypatch):
    """By N631's rule (any end): harmless - PhishAwareness tells another day anyway, under the day's cap."""
    entry, boss, boss2, calls = _ready(fake_pa, monkeypatch)
    _removed(boss2, _given(boss, entry))
    _given(boss, entry, until=OTHER_DAY)
    assert _again(calls) == [False, True]


def test_another_employees_removal_is_no_again(fake_pa, people, monkeypatch):
    entry = allow._blocked()
    bobs = _blocked_for("bob@acme.test")
    boss, boss2 = allow._admin(fake_pa), allow._admin(fake_pa, email=allow.BOSS2)
    calls = again._tellings(monkeypatch)
    _removed(boss2, _given(boss, bobs))
    _given(boss, entry)                                  # Ann's first
    assert _again(calls) == [False, False]
