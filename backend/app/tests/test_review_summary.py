"""The administrators' daily summary (Phase 7a; design calls N20, N53-N54 and the
user's Gate 1 answer Q4 (a)).

* Once a day (the first a minute after the start), when anything NEW waits on
  the "To review" list, each administrator who sees such entries gets ONE email
  - how many entries, about how many accounts, how many high risk - and no link.
  The audience is the list's own (admins_to_tell): only active administrators.
* Every entry is in one summary only: each is claimed by an UPDATE, so of two
  processes one sends it, and later summaries carry only what came after.
  Reviewed entries are not summarised.
"""
from datetime import timedelta

import app.db.base as base
from app.accounts import upkeep
from app.db import models as m
from app.mail import mailer
from app.tests import test_review_list as review_list
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import sent_mail
from app.tests.test_review_list import K, _admin_browser, _listed, _review

tid, clock, people = watch.tid, watch.clock, review_list.people     # their fixtures
SUBJECT = "PhishAwareness: sign-in events wait for your review"


def _summaries(email):
    assert mailer.wait_until_sent()
    return [mail for mail in sent_mail(email) if mail["subject"] == SUBJECT]


def test_each_administrator_gets_one_summary_of_what_they_see(people, clock):
    assert upkeep.summarise(clock[0]) == 3
    admin = _summaries(people["admin"]["email"])
    assert len(admin) == 1
    assert "2 entries about 2 accounts" in admin[0]["body"] and "2 of them high risk" in admin[0]["body"]
    assert "2 entries about 2 accounts" in _summaries(people["admin2"]["email"])[0]["body"]
    boss = _summaries(people["boss"]["email"])[0]["body"]
    assert "4 entries about 4 accounts" in boss and "3 of them high risk" in boss
    for nobody in ("operator", "foreign", "gone", "invited", "old_boss", "alone", "viewer"):
        assert _summaries(people[nobody]["email"]) == []
    assert "http" not in admin[0]["body"]                                     # no links


def test_every_entry_is_summarised_once(people, clock):
    upkeep.summarise(clock[0])
    clock[0] += timedelta(days=1)
    assert upkeep.summarise(clock[0]) == 0                                    # nothing new
    _listed(people["operator"], K.tries_used_up, clock=clock)
    assert upkeep.summarise(clock[0] + timedelta(days=1)) == 2               # admin + admin2
    latest = _summaries(people["admin"]["email"])[0]["body"]
    assert "1 entry about 1 account" in latest and "0 of them high risk" in latest
    assert len(_summaries(people["boss"]["email"])) == 1


def test_reviewed_entries_are_not_summarised(people, clock):
    browser = _admin_browser(people["admin"], clock)
    assert _review(browser, people["operator_event"]).status_code == 200
    upkeep.summarise(clock[0])
    assert "1 entry about 1 account" in _summaries(people["admin"]["email"])[0]["body"]


def test_two_processes_send_each_entry_once(people, clock, monkeypatch):
    real = upkeep._claim_for_summary

    def raced(db, now):
        first = real(db, now)
        assert real(db, now) == []                         # another process finds nothing left
        return first
    monkeypatch.setattr(upkeep, "_claim_for_summary", raced)
    upkeep.summarise(clock[0])
    upkeep.summarise(clock[0])
    assert len(_summaries(people["admin"]["email"])) == 1


def test_entries_older_than_90_days_are_not_summarised(people, clock):
    with base.SessionLocal() as s:
        s.query(m.SignInEvent).update({m.SignInEvent.created_at: clock[0] - timedelta(days=91)})
        s.commit()
    assert upkeep.summarise(clock[0]) == 0


def test_the_summary_comes_once_a_day_a_minute_after_the_start(fresh_db, monkeypatch, clock):
    runs = []
    monkeypatch.setattr(upkeep, "summarise", lambda now: runs.append(now) or 0)
    monkeypatch.setattr(upkeep, "cleanup", lambda now: {})
    monkeypatch.setattr(upkeep, "deliver", lambda now: 0)
    start = clock[0]
    job = upkeep.Job(started=start)
    for minutes in (0, 1, 6, 60 * 24 + 1, 60 * 24 + 6):
        job.run_once(start + timedelta(minutes=minutes))
    assert runs == [start + timedelta(minutes=1), start + timedelta(minutes=60 * 24 + 1)]
