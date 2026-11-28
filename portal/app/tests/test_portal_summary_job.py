"""The portal's daily summary for its administrators (Phase 7b, step 10 item 2;
design calls N200, N20, N127, N184, N208, N378-N381; N382 onward) -
upkeep.summarise and the upkeep job's pace.

Once a day (the first a minute after the start) the job CLAIMS the entries new
on the Activity page - listed, not reviewed, of the last 90 days (what the
page lists), in no summary yet - each by an UPDATE of `summarised_at` that only
one process wins; counts them (how many, how many high risk, about how many
employees); adds the portal's own lines while the organisation's check is on
by the portal's copy of the setting (no country data here - N184; how often
this portal's own lookup service could not be asked yesterday - N208); and
gives the numbers to PhishAwareness (POST .../portal/review-summary with the
service token), which words the email to the organisation's administrators -
the portal does not know them (N83). The claims are committed before
PhishAwareness is asked; when it is not told - no answer, an error, nobody
reached (503), an older PhishAwareness (404), or another of the portal's
processes said today's already (`throttled`) - the claims go back and the next
day's summary counts them; a failure is logged at once, then about once a day.
Nothing to say: no call. Only httpx (the outermost I/O) is faked.
"""
from __future__ import annotations

import logging
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from sqlalchemy import create_engine, event, inspect, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

import app.db as dbm
from app import countries, upkeep
from app import models as m
from app.config import settings
from app.countries import lookup, parse
from app.tests.accounts import make_employee
from app.tests.conftest import set_setting
from app.tests.test_employee_alert_outbox import _Answer, _PhishAwareness

ANN, BOB = "ann@acme.test", "bob@acme.test"
URL = "https://pa.example/api/v1/tenants/T1/portal/review-summary"
T0 = datetime(2026, 11, 12, 6, 0, tzinfo=timezone.utc)
SENT = _Answer(200, {"status": "sent", "admins": 2})
THROTTLED = _Answer(200, {"status": "throttled", "admins": 0})
NOTHING = {"entries": 0, "high": 0, "employees": 0, "no_country_data": False, "not_asked": 0}
SAMPLE = Path(__file__).parent / "fixtures" / "delegated-sample.txt"
SAID = "administrators' summary"
NO_TOKEN = ("administrators' summary: not given to PhishAwareness - the portal has no service token or "
            "organisation for it; tried again tomorrow")


@pytest.fixture
def backend(monkeypatch):
    pa = _PhishAwareness()
    pa.answer = SENT
    monkeypatch.setattr(httpx, "request", pa)
    set_setting(pa_base_url="https://pa.example", pa_service_token="svc-token", pa_tenant_id="T1")
    upkeep.clear()
    yield pa
    upkeep.clear()


@pytest.fixture
def people(fake_pa):
    return {"ann": make_employee(fake_pa, ANN), "bob": make_employee(fake_pa, BOB)}


@pytest.fixture
def table(monkeypatch):
    """This portal has country data: the made-up sample of test_countries.py."""
    monkeypatch.setattr(countries, "_table", None)
    countries.install(parse(SAMPLE.read_text(encoding="ascii").splitlines()))


@pytest.fixture
def no_data(monkeypatch):
    monkeypatch.setattr(countries, "_table", None)


def _entry(user_id, kind="copied_device", *, at=T0 - timedelta(hours=1), listed=True, reviewed=False,
           summarised=None, entry_id=None) -> str:
    with dbm.SessionLocal() as db:
        row = m.PortalSignInEvent(user_id=user_id, kind=kind, ua_family="Chrome on Windows",
                                  ip_prefix="203.0.113.0/24", created_at=at, listed_at=at if listed else None,
                                  reviewed_at=at if reviewed else None, summarised_at=summarised)
        if entry_id is not None:
            row.id = entry_id
        db.add(row)
        db.commit()
        return row.id


def _summarised(entry_id):
    with dbm.SessionLocal() as db:
        return db.get(m.PortalSignInEvent, entry_id).summarised_at


def _told(backend) -> list[dict]:
    return [call["body"] for call in backend.calls if call["url"] == URL]


def _said(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if SAID in r.getMessage()]


def _set(mode="block", second=False):
    set_setting(sign_in_countries={"mode": mode, "countries": ["FR", "DE"], "time_zone": "Europe/Paris",
                                   "second_source": second})


# --- the entries --------------------------------------------------------------------------------------
def test_the_new_entries_are_claimed_counted_and_told_once(backend, people):
    ann, bob = people["ann"], people["bob"]
    new = [_entry(ann), _entry(ann, "tries_used_up"), _entry(bob, "code_lock")]
    not_new = {_entry(ann, "new_device", listed=False): None,
               _entry(bob, "different_browser", reviewed=True): None,
               _entry(ann, "code_lock", at=T0 - timedelta(days=91)): None,
               _entry(ann, summarised=T0 - timedelta(days=1)): T0 - timedelta(days=1)}
    assert upkeep.summarise(T0) == 3
    [call] = backend.calls
    assert (call["method"], call["url"], call["token"]) == ("POST", URL, "svc-token")
    assert call["body"] == {**NOTHING, "entries": 3, "high": 2, "employees": 2}
    assert [_summarised(e) for e in new] == [T0] * 3
    assert {e: _summarised(e) for e in not_new} == not_new
    assert upkeep.summarise(T0 + timedelta(days=1)) == 0 and len(backend.calls) == 1      # told once
    later = _entry(bob, at=T0 + timedelta(hours=3))
    assert upkeep.summarise(T0 + timedelta(days=1)) == 1
    assert _told(backend)[1] == {**NOTHING, "entries": 1, "high": 1, "employees": 1}
    assert _summarised(later) == T0 + timedelta(days=1)


def test_nothing_to_say_is_no_call(backend, people):
    _entry(people["ann"], reviewed=True)
    assert upkeep.summarise(T0) == 0 and backend.calls == []


@pytest.mark.parametrize("answer", [httpx.ConnectError("no route"), _Answer(500, {"detail": "boom"}),
                                    _Answer(503, {"detail": "The administrators could not be emailed"}),
                                    _Answer(200, {"status": "maybe"})],
                         ids=["no-answer", "an-error", "nobody-reached", "not-an-answer"])
def test_not_told_the_claims_go_back_and_tomorrow_says_them(backend, people, caplog, answer):
    entries = [_entry(people["ann"]), _entry(people["bob"], "code_lock")]
    backend.answer = [answer, answer, SENT]
    with caplog.at_level(logging.WARNING, logger="app.upkeep"):
        assert upkeep.summarise(T0) == 0
        assert [_summarised(e) for e in entries] == [None, None]
        assert upkeep.summarise(T0 + timedelta(hours=2)) == 0          # the same failure: said once
    said = _said(caplog)
    assert len(said) == 1, said
    assert said[0].startswith("administrators' summary: PhishAwareness could not be told (")
    assert said[0].endswith("- tried again tomorrow, with the 2 new Activity entries"), said
    assert upkeep.summarise(T0 + timedelta(days=1)) == 2
    assert [b["entries"] for b in _told(backend)] == [2, 2, 2]


def test_a_failure_is_news_again_once_a_summary_went(backend, people, caplog):
    _entry(people["ann"])
    backend.answer = [_Answer(500, {"detail": "boom"}), SENT, _Answer(500, {"detail": "boom"})]
    with caplog.at_level(logging.WARNING, logger="app.upkeep"):
        assert upkeep.summarise(T0) == 0
        assert upkeep.summarise(T0 + timedelta(hours=1)) == 1
        _entry(people["bob"], at=T0 + timedelta(hours=1))
        assert upkeep.summarise(T0 + timedelta(hours=2)) == 0
    assert len(_said(caplog)) == 2
    assert _said(caplog)[1].endswith("- tried again tomorrow, with the 1 new Activity entry")


def test_an_older_phishawareness_404_says_so_and_the_claims_go_back(backend, people, caplog):
    entry = _entry(people["ann"])
    backend.answer = _Answer(404, {"detail": "Not Found"})
    with caplog.at_level(logging.WARNING, logger="app.upkeep"):
        assert upkeep.summarise(T0) == 0
    assert _summarised(entry) is None
    assert _said(caplog) == ["administrators' summary: PhishAwareness has no summary for this portal's "
                             "organisation (HTTP 404 - it may be older than this portal) - tried again "
                             "tomorrow, with the 1 new Activity entry"]


def test_said_today_by_another_process_the_claims_go_back(backend, people):
    entry = _entry(people["ann"])
    backend.answer = [THROTTLED, SENT]
    assert upkeep.summarise(T0) == 0 and _summarised(entry) is None
    assert upkeep.summarise(T0 + timedelta(days=1)) == 1 and _summarised(entry) == T0 + timedelta(days=1)


def test_a_claim_another_run_holds_meanwhile_stays_its_own(backend, people):
    """The claims go back only while they are still this run's: another run's
    claim of the same entry (written meanwhile) stands."""
    entry = _entry(people["ann"])
    other = T0 + timedelta(minutes=1)

    def meanwhile():
        with dbm.SessionLocal() as db:
            row = db.get(m.PortalSignInEvent, entry)
            row.summarised_at, row.summary_run = other, "another-run"   # another run's claim (FX88)
            db.commit()
    backend.during, backend.answer = meanwhile, httpx.ConnectError("no route")
    assert upkeep.summarise(T0) == 0
    assert _summarised(entry) == other


def test_of_two_processes_one_tells_the_entries(backend, people):
    """The claims are committed BEFORE PhishAwareness is asked: another
    process's run meanwhile finds nothing new - and asks nothing."""
    _entry(people["ann"])
    meanwhile = []
    backend.during = lambda: meanwhile.append(upkeep.summarise(T0 + timedelta(minutes=1)))
    assert upkeep.summarise(T0) == 1
    assert meanwhile == [0] and len(backend.calls) == 1


def _another_takes(monkeypatch, entry_id):
    """Another process claims `entry_id` between this run's read and its claim."""
    read = upkeep._new_entries

    def read_then_another_claims(db, now):
        rows = read(db, now)
        with dbm.SessionLocal() as other:
            other.execute(update(m.PortalSignInEvent).where(m.PortalSignInEvent.id == entry_id)
                          .values(summarised_at=now - timedelta(minutes=1)))
            other.commit()
        return rows
    monkeypatch.setattr(upkeep, "_new_entries", read_then_another_claims)


def test_one_another_process_took_after_this_read_is_not_told_again(backend, people, monkeypatch):
    """Each entry is claimed by an UPDATE that only one process wins: one taken
    by another process between this run's read and its claim is not counted."""
    taken, kept = _entry(people["ann"]), _entry(people["bob"], "code_lock")
    _another_takes(monkeypatch, taken)
    assert upkeep.summarise(T0) == 1
    assert _told(backend) == [{**NOTHING, "entries": 1, "high": 1, "employees": 1}]
    assert (_summarised(taken), _summarised(kept)) == (T0 - timedelta(minutes=1), T0)


def test_all_taken_by_another_process_after_this_read_nothing_is_asked(backend, people, monkeypatch):
    taken = _entry(people["ann"])
    _another_takes(monkeypatch, taken)
    assert upkeep.summarise(T0) == 0 and backend.calls == []


def test_at_most_summary_max_entries_go_in_one_summary_the_rest_in_the_next(backend, people, monkeypatch):
    monkeypatch.setattr(upkeep, "SUMMARY_MAX", 2)
    ann = people["ann"]
    for told in ("a1", "a2"):                                       # in a summary already: not read again
        _entry(ann, entry_id=told, summarised=T0 - timedelta(days=1))
    for new in ("b1", "b2", "b3"):
        _entry(ann, entry_id=new)
    assert upkeep.summarise(T0) == 2
    assert upkeep.summarise(T0 + timedelta(days=1)) == 1
    assert [b["entries"] for b in _told(backend)] == [2, 1]


def test_the_claims_are_short_writes_of_a_batch_each(backend, people, monkeypatch):
    """D5 (N446): the claims are one set-based UPDATE per CLEANUP_BATCH entries, each committed at once - a
    sign-in waits for one batch at most, never for a backlog of up to SUMMARY_MAX single UPDATEs in one
    write (before: one UPDATE an entry, all of them in one transaction)."""
    from sqlalchemy import event
    monkeypatch.setattr(upkeep, "CLEANUP_BATCH", 2)
    for n in range(5):
        _entry(people["ann"] if n % 2 else people["bob"], entry_id=f"e{n}")
    steps = []

    def statement(conn, cursor, sql, params, context, many):
        if sql.lstrip().upper().startswith("UPDATE PORTAL_SIGN_IN_EVENTS SET SUMMARISED_AT"):
            steps.append("claim")

    def commit(conn):
        steps.append("commit")
    event.listen(dbm.engine, "before_cursor_execute", statement)
    event.listen(dbm.engine, "commit", commit)
    try:
        assert upkeep.summarise(T0) == 5
    finally:
        event.remove(dbm.engine, "before_cursor_execute", statement)
        event.remove(dbm.engine, "commit", commit)
    assert steps == ["claim", "commit"] * 3                                   # 2 + 2 + 1, each its own write
    assert _told(backend) == [{**NOTHING, "entries": 5, "high": 5, "employees": 2}]
    assert [_summarised(f"e{n}") for n in range(5)] == [T0] * 5


def test_without_a_service_token_nothing_is_claimed_or_asked(backend, people, caplog):
    set_setting(pa_service_token=None)
    with caplog.at_level(logging.WARNING, logger="app.upkeep"):
        assert upkeep.summarise(T0 - timedelta(hours=1)) == 0         # nothing to say: nothing said either
        assert _said(caplog) == []
        entry = _entry(people["ann"])
        assert upkeep.summarise(T0) == 0
        assert upkeep.summarise(T0 + timedelta(hours=1)) == 0
    assert backend.calls == [] and _summarised(entry) is None
    assert _said(caplog) == [NO_TOKEN]


def test_the_claims_read_searches_an_index_of_the_activity_list(backend, people):
    """The claim's read is an index search of the Activity list's entries
    (a partial index: listed - open, or open or reviewed, by date), never a
    scan of every event (ordered by id alone, SQLite read the whole table in
    its primary key's order)."""
    _entry(people["ann"])
    seen = []

    def note(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT") and "summarised_at IS NULL" in statement:
            seen.append((statement, parameters))
    event.listen(dbm.engine, "before_cursor_execute", note)
    try:
        assert upkeep.summarise(T0) == 1
    finally:
        event.remove(dbm.engine, "before_cursor_execute", note)
    [(statement, parameters)] = seen
    with dbm.engine.connect() as conn:
        plan = " | ".join(str(row[-1]) for row in conn.exec_driver_sql("EXPLAIN QUERY PLAN " + statement,
                                                                         parameters))
    assert plan.startswith(("SEARCH portal_sign_in_events USING INDEX ix_portal_sign_in_events_to_review",
                            "SEARCH portal_sign_in_events USING INDEX ix_portal_sign_in_events_listed")), plan
    assert "SCAN portal_sign_in_events" not in plan, plan


# --- the portal's own lines ---------------------------------------------------------------------------
def test_no_country_data_while_the_check_is_on_is_said(backend, people, no_data):
    _set("block")
    assert upkeep.summarise(T0) == 0
    assert _told(backend) == [{**NOTHING, "no_country_data": True}]


@pytest.mark.parametrize("off", ["the setting", "this install", "never read"])
def test_with_the_check_off_nothing_is_said_of_the_data(backend, people, no_data, monkeypatch, off):
    if off == "the setting":
        _set("off")
    elif off == "this install":
        _set("block")
        monkeypatch.setattr(settings, "SIGN_IN_COUNTRIES", "off")
    assert upkeep.summarise(T0) == 0 and backend.calls == []


@pytest.fixture
def service(monkeypatch):
    """A lookup service on this portal - nothing is asked of it here."""
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP", "ipinfo")
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_KEY", "test-lookup-token")
    lookup.clear()
    yield
    lookup.clear()


def _missed(day: date, times: int):
    with dbm.SessionLocal() as db:
        db.add(m.PortalCountryLookupDay(day=day, asked=times + 1, not_asked=times))
        db.commit()


def test_the_lookups_misses_yesterday_are_said_with_the_tick(backend, people, table, service):
    _set("alert", second=True)
    _missed(T0.date() - timedelta(days=1), 3)
    _missed(T0.date(), 5)                                                 # today's: tomorrow's summary
    assert upkeep.summarise(T0) == 0
    assert _told(backend) == [{**NOTHING, "not_asked": 3}]


def test_misses_past_phishawarenesss_bound_are_sent_as_the_bound(backend, people, table, service):
    """P5 (N429): PhishAwareness takes at most 1,000,000 misses (its PortalSummaryIn's bound): more would be
    refused - the whole summary, entries and all, and again the next day. The portal sends the bound."""
    _set("alert", second=True)
    _missed(T0.date() - timedelta(days=1), 1_500_000)
    assert upkeep.summarise(T0) == 0
    assert _told(backend) == [{**NOTHING, "not_asked": 1_000_000}]


@pytest.mark.parametrize("how", ["no tick", "no service here", "none missed"])
def test_no_misses_said_without_the_tick_a_service_or_a_miss(backend, people, table, monkeypatch, how):
    _set("alert", second=how != "no tick")
    if how != "no service here":
        monkeypatch.setattr(settings, "COUNTRY_LOOKUP", "ipinfo")
        monkeypatch.setattr(settings, "COUNTRY_LOOKUP_KEY", "test-lookup-token")
    _missed(T0.date() - timedelta(days=1), 0 if how == "none missed" else 3)
    assert upkeep.summarise(T0) == 0
    # FX22 (N439): the tick with no service here is said on its own flag - no misses, as before
    assert _told(backend) == ([{**NOTHING, "no_lookup_service": True}] if how == "no service here" else [])


def test_the_lines_go_with_the_entries(backend, people, no_data):
    _set("block")
    _entry(people["ann"])
    assert upkeep.summarise(T0) == 1
    assert _told(backend) == [{**NOTHING, "entries": 1, "high": 1, "employees": 1, "no_country_data": True}]


# --- the job's pace -----------------------------------------------------------------------------------
@pytest.fixture
def job(monkeypatch):
    monkeypatch.setattr(upkeep, "read_sign_in_countries", lambda now=None: False)
    return upkeep.Job(started=T0)


def test_the_job_summarises_once_a_day_the_first_a_minute_after_the_start(backend, people, job):
    _entry(people["ann"])
    job.run_once(T0)
    assert _told(backend) == []
    job.run_once(T0 + upkeep.FIRST_SUMMARY)
    assert len(_told(backend)) == 1
    _entry(people["bob"], at=T0 + timedelta(minutes=30))
    job.run_once(T0 + timedelta(hours=2))
    assert len(_told(backend)) == 1
    job.run_once(T0 + upkeep.FIRST_SUMMARY + upkeep.SUMMARY_EVERY)
    assert len(_told(backend)) == 2


def test_a_failed_call_waits_for_the_next_day_not_the_next_run(backend, people, job):
    _entry(people["ann"])
    backend.answer = [httpx.ConnectError("no route"), SENT]
    job.run_once(T0 + upkeep.FIRST_SUMMARY)
    job.run_once(T0 + upkeep.FIRST_SUMMARY + upkeep.EVERY)
    assert len(_told(backend)) == 1
    job.run_once(T0 + upkeep.FIRST_SUMMARY + upkeep.SUMMARY_EVERY)
    assert len(_told(backend)) == 2


def test_a_busy_database_is_tried_again_at_the_next_run(backend, people, job, monkeypatch):
    _entry(people["ann"])
    real, runs = upkeep.summarise, []

    def busy_once(now):
        runs.append(now)
        if len(runs) == 1:
            raise OperationalError("SELECT", {}, sqlite3.OperationalError("database is locked"))
        return real(now)
    monkeypatch.setattr(upkeep, "summarise", busy_once)
    job.run_once(T0 + upkeep.FIRST_SUMMARY)
    job.run_once(T0 + upkeep.FIRST_SUMMARY + upkeep.EVERY)
    assert len(runs) == 2 and len(_told(backend)) == 1


# --- an older portal.db -------------------------------------------------------------------------------
def test_an_existing_portal_database_gains_the_column_at_its_next_start(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'portal.db'}"
    db_engine = create_engine(url, future=True)
    monkeypatch.setattr(dbm, "engine", db_engine)
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    dbm.init_db()
    with Session(db_engine) as db:                              # an entry of before
        user = m.PortalUser(email=ANN, full_name="Ann", password_hash="x")
        db.add(user)
        db.flush()
        db.add(m.PortalSignInEvent(id="e1", user_id=user.id, kind="copied_device", created_at=T0,
                                   listed_at=T0))
        db.commit()
    with db_engine.begin() as conn:                             # as the 7b step-7 build made it
        conn.exec_driver_sql("ALTER TABLE portal_sign_in_events DROP COLUMN summarised_at")
    dbm.init_db()
    dbm.init_db()                                               # a second start changes nothing
    assert "summarised_at" in {c["name"] for c in inspect(db_engine).get_columns("portal_sign_in_events")}
    with db_engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT id, summarised_at FROM portal_sign_in_events").all() == [
            ("e1", None)]
