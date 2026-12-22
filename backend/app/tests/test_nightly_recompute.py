"""Phase 9b, the user's answer 7 ("A nightly step in the backend" - GATE1_PHASE9B.md sections 8, 9 item 4
and 14; the manager's calls N2922-N2925): the upkeep job recomputes every organisation's scores once a
night by itself - today they are recomputed only by hand, and the scores shown fall behind meanwhile.

* The clock (N2922): once a night at NIGHTLY_RECOMPUTE_AT (HH:MM, 24-hour, the server's local time;
  default 02:00) - the first run at or after that moment; a server that was off then does it once, at the
  job's first run a minute or more (FIRST_DAILY) after its start - in production its second run, about 5
  minutes after the start; nothing in the job's first minute (N3003: test_nightly_catch_up_waits.py; the
  jobs here start a day before the night before, _job). The night's boundary is a pure function of the
  moment, the clock time and a zone: these tests pass their own zones (UTC+3, UTC, Europe/Paris) - all but
  test_with_no_zone_the_clock_is_the_servers_own, which passes none, as production does, and holds the
  boundary to this machine's own clock, whatever its zone (across summer time, on the US Eastern clock:
  test_night_boundary_summer_time.py).
* The claim and the audit row (N2923): each organisation on its own - scored first (a read, no lock),
  then under its lock (upkeep._lock_organisation) its audit row of the night ("nightly_recompute") and its
  new scores in ONE transaction, unless another process wrote that row meanwhile: of several processes
  exactly one stores an organisation's scores each night, and the row is there only if the scores are.
* One organisation's failure stops no other: it is said as a step's failure is (a busy database a WARNING
  each time; anything else an ERROR about once a day, keyed by the organisation) and tried again an hour
  later - not at every run, which would score a large organisation every 5 minutes while it fails.
* The switch (N2924, N3004): NIGHTLY_RECOMPUTE, on unless 0 / false / no / off - any case, spaces round
  them; a value that is neither an on nor an off word is on, and said when the upkeep job starts
  (test_upkeep_switch_words.py); a bad NIGHTLY_RECOMPUTE_AT is said and 02:00 used. The suite has it off
  (conftest); these tests turn it on.
* What it stores is what Recompute stores for the same events at the same moment.
Only the clock (each run's `now`, the job's zone) and, where a failure is the case, the database driver's
answer are replaced; a wrapper that holds a window open calls the real code inside it."""
from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import delete, event, select, update
from sqlalchemy.exc import OperationalError

import app.db.base as base
from app.accounts import upkeep, wrong_passwords
from app.config import settings
from app.countries import refresh as country_data
from app.db import models as m
from app.scoring.persist import persist_scores
from app.scoring.service import score_tenant_from_db
from app.tests.test_upkeep_failure_names import _Heard, _locked_out, _read_only

UTC = timezone.utc
EAST = timezone(timedelta(hours=3))      # the server's clock in most of these tests: UTC+3, the user's own
PARIS = ZoneInfo("Europe/Paris")         # a clock with summer time
TWO = time(2, 0)
STEP = "the nightly recompute"
BACKEND = Path(__file__).resolve().parents[2]
WAIT_S = 3


def east(day: int, hour: int, minute: int = 0) -> datetime:
    """A moment in June 2026 on the UTC+3 clock, as a run is given it: in UTC."""
    return datetime(2026, 6, day, hour, minute, tzinfo=EAST).astimezone(UTC)


NIGHT = east(16, 2)                      # a night's boundary: 16 June 02:00 at UTC+3 = 15 June 23:00 UTC
NIGHT_BEFORE = east(15, 2)               # ... the night before's


# --- the setup -------------------------------------------------------------------------------------
@pytest.fixture
def heard(monkeypatch):
    monkeypatch.setattr(upkeep, "_failures", {}, raising=False)     # no other test's failures
    said = _Heard()
    monkeypatch.setattr(upkeep, "log", said)
    return said


@pytest.fixture
def nightly(fresh_db, heard, monkeypatch):
    """The step on (the suite has it off), at its default clock time; a database file of the test's own.
    What upkeep says, as heard."""
    monkeypatch.setattr(settings, "NIGHTLY_RECOMPUTE", True)
    monkeypatch.setattr(settings, "NIGHTLY_RECOMPUTE_AT", "02:00")
    return heard


@pytest.fixture
def scored(monkeypatch):
    """The organisations the step read to score, in order - the real read goes on."""
    seen: list[str] = []
    real = upkeep.load_tenant_inputs

    def reading(db, tenant_id, *args, **kwargs):
        seen.append(tenant_id)
        return real(db, tenant_id, *args, **kwargs)
    monkeypatch.setattr(upkeep, "load_tenant_inputs", reading)
    return seen


@pytest.fixture
def listed(monkeypatch):
    """How often the step listed the organisations - the real list is read."""
    times: list[int] = []
    real = upkeep._organisations
    monkeypatch.setattr(upkeep, "_organisations", lambda: times.append(1) or real())
    return times


def _said(heard: _Heard) -> list:
    """What the step said of a failure: its WARNING and ERROR lines (each store is an INFO line too)."""
    return [record for record in heard.having(STEP) if record[0] != "INFO"]


@pytest.fixture
def unordered_reversed(fresh_db):
    """SQLite's own check for an order no query asked for: every SELECT without an ORDER BY gives its rows
    the other way round (PRAGMA reverse_unordered_selects) - on every connection of the test's database."""
    def reverse(dbapi_conn, _record):
        dbapi_conn.execute("PRAGMA reverse_unordered_selects = ON")
    event.listen(fresh_db, "connect", reverse)
    fresh_db.dispose()                            # none made before it
    yield
    event.remove(fresh_db, "connect", reverse)


def _job(**kwargs) -> upkeep.Job:
    """One process's job on the UTC+3 clock, started a day before the night before - long before any moment
    these tests run it at, so no run of theirs is in its first minute (FIRST_DAILY, when the step does
    nothing: test_nightly_catch_up_waits.py); its cleanup and summary run then too, with nothing to do."""
    return upkeep.Job(**{"zone": EAST, "started": NIGHT_BEFORE - timedelta(days=1), **kwargs})


def _organisation(name: str, tid: str | None = None) -> dict:
    """An organisation (its id `tid` when given): two people who each clicked its campaign Winter (tier 1,
    a link; sent 30 days before NIGHT) a day after it was sent; its campaign Spring (sent 10 days before
    NIGHT) with no event yet; and a person who has left (active=False) and clicked Winter too - the
    departed are not scored (audit M6). Its ids: {"tid", "people": [the two], "left", "winter", "spring"}."""
    with base.SessionLocal() as s:
        tenant = m.Tenant(name=name) if tid is None else m.Tenant(id=tid, name=name)
        s.add(tenant)
        s.flush()
        winter, spring = (m.Campaign(tenant_id=tenant.id, name=title, tier=1,
                                     status=m.CampaignStatus.completed,
                                     attack_vector=m.AttackVector.link_only,
                                     created_at=NIGHT - timedelta(days=days))
                          for title, days in (("Winter", 30), ("Spring", 10)))
        s.add_all([winter, spring])
        s.flush()
        people = []
        for n, active in ((1, True), (2, True), (3, False)):
            person = m.Employee(tenant_id=tenant.id, full_name=f"{name} {n}",
                                email=f"p{n}@{name.lower()}.test", department="Finance", job_title="Clerk",
                                active=active)
            s.add(person)
            s.flush()
            s.add(m.InteractionEvent(tenant_id=tenant.id, campaign_id=winter.id, employee_id=person.id,
                                     event_type=m.EventType.clicked,
                                     occurred_at=winter.created_at + timedelta(days=1)))
            people.append(person.id)
        s.commit()
        return {"tid": tenant.id, "people": people[:2], "left": people[2], "winter": winter.id,
                "spring": spring.id}


def _event(org: dict, person: str, campaign: str, kind=m.EventType.clicked, **values) -> None:
    """One more event of `person` on `campaign`, two days before NIGHT."""
    with base.SessionLocal() as s:
        s.add(m.InteractionEvent(tenant_id=org["tid"], campaign_id=campaign, employee_id=person,
                                 event_type=kind, occurred_at=NIGHT - timedelta(days=2), **values))
        s.commit()


def _rows(tid: str) -> list[tuple[datetime, dict]]:
    """The organisation's audit rows of a nightly recompute - by the name the guide gives them: (when,
    detail), oldest first."""
    a = m.AuditLog
    with base.SessionLocal() as s:
        return [(at, detail) for at, detail in s.execute(
            select(a.created_at, a.detail).where(a.tenant_id == tid, a.action == "nightly_recompute")
            .order_by(a.created_at))]


def _campaigns_scored(tid: str) -> dict[str, int]:
    """The stored score of each person of the organisation: how many campaigns it counts."""
    e = m.EmployeeScoreRow
    with base.SessionLocal() as s:
        return dict(s.execute(select(e.employee_id, e.campaigns_scored).where(e.tenant_id == tid)).all())


def _score_ids(tid: str) -> dict[str, str]:
    """Each person's stored score row: its id (a new one at each write)."""
    e = m.EmployeeScoreRow
    with base.SessionLocal() as s:
        return dict(s.execute(select(e.employee_id, e.id).where(e.tenant_id == tid)).all())


def _stored(tid: str) -> dict:
    """Everything the organisation's stored scores say - all but each row's id and computed_at."""
    e, c = m.EmployeeScoreRow, m.CampaignScoreRow
    with base.SessionLocal() as s:
        people = {r.employee_id: (r.hrs, r.hrs_band, r.susceptibility_index, r.org_risk, r.campaigns_scored,
                                  r.summary, r.campaigns_engaged)
                  for r in s.scalars(select(e).where(e.tenant_id == tid))}
        campaigns = {(r.campaign_id, r.employee_id): (r.compromise_depth, r.campaign_risk_severity,
                                                       r.campaign_risk_susceptibility, r.penetration_ratio,
                                                       r.reported, r.breached, r.reasons)
                     for r in s.scalars(select(c).where(c.tenant_id == tid))}
    return {"people": people, "campaigns": campaigns}


UNKNOWN_VECTOR = "from_a_newer_version"    # no AttackVector's name - the column holds a member's name


def _unreadable(org: dict) -> None:
    """A row of the organisation's that this version cannot read: its campaign Winter of an attack vector it
    does not know (a newer version's, read after a rollback) - written straight into the column; reading the
    organisation's campaigns to score them fails (LookupError, the column's enum type): a failure of that
    organisation alone, and none the database names. (Until F1 it was a secret saved under another
    ENCRYPTION_KEY - the recompute reads no secret column since: test_scoring_secret_it_cannot_read.py; until
    M3 an event of a kind this version does not know - left out since, as if it were not there:
    test_event_kind_it_does_not_know.py, N3014.)"""
    _winter_is(org, UNKNOWN_VECTOR)


def _readable(org: dict) -> None:
    _winter_is(org, m.AttackVector.link_only.value)          # Winter's own (_organisation)


def _winter_is(org: dict, vector: str) -> None:
    with base.SessionLocal() as s:
        s.execute(update(m.Campaign).where(m.Campaign.id == org["winter"]).values(attack_vector=vector))
        s.commit()


# --- the night's boundary (N2922): the moment, the clock time and a zone -------------------------------
def test_the_boundary_is_the_last_time_the_clock_read_it_at_or_before_the_moment():
    # 16 June 01:59 at UTC+3 is before that night's 02:00: the boundary is 15 June 02:00 at UTC+3 = 14 June
    # 23:00 UTC; from 02:00 itself (at or before) it is 16 June 02:00 = 15 June 23:00 UTC - all day, and
    # still at 01:59 the next night; at its 02:00 the next one, 16 June 23:00 UTC
    assert upkeep.night_boundary(east(16, 1, 59), TWO, EAST) == datetime(2026, 6, 14, 23, 0, tzinfo=UTC)
    assert upkeep.night_boundary(east(16, 2, 0), TWO, EAST) == datetime(2026, 6, 15, 23, 0, tzinfo=UTC)
    assert upkeep.night_boundary(east(16, 9, 0), TWO, EAST) == datetime(2026, 6, 15, 23, 0, tzinfo=UTC)
    assert upkeep.night_boundary(east(17, 1, 59), TWO, EAST) == datetime(2026, 6, 15, 23, 0, tzinfo=UTC)
    assert upkeep.night_boundary(east(17, 2, 0), TWO, EAST) == datetime(2026, 6, 16, 23, 0, tzinfo=UTC)
    # 23:30 at UTC+3 is 20:30 UTC: at 16 June 00:10 there (15 June 21:10 UTC) the last one was 15 June 23:30
    # there - 15 June 20:30 UTC, the same UTC day as the moment
    assert upkeep.night_boundary(east(16, 0, 10), time(23, 30), EAST) == \
        datetime(2026, 6, 15, 20, 30, tzinfo=UTC)
    # a moment without a zone is UTC (the application's rule, audit M8): 15 June 23:00 is 16 June 02:00
    # at UTC+3
    assert upkeep.night_boundary(datetime(2026, 6, 15, 23, 0), TWO, EAST) == \
        datetime(2026, 6, 15, 23, 0, tzinfo=UTC)


def test_the_same_moment_is_before_the_boundary_on_one_clock_and_after_it_on_another():
    # 15 June 22:30 UTC is 16 June 01:30 at UTC+3 - before its 02:00, so the night before's (14 June 23:00
    # UTC) - and 22:30 at UTC, long after its 02:00 (15 June 02:00 UTC)
    moment = datetime(2026, 6, 15, 22, 30, tzinfo=UTC)
    assert upkeep.night_boundary(moment, TWO, EAST) == datetime(2026, 6, 14, 23, 0, tzinfo=UTC)
    assert upkeep.night_boundary(moment, TWO, UTC) == datetime(2026, 6, 15, 2, 0, tzinfo=UTC)
    # the other way round: 16 June 00:30 UTC is 00:30 at UTC - before its 02:00 (15 June 02:00 UTC, the night
    # before's) - and 03:30 at UTC+3, after its 02:00 (15 June 23:00 UTC)
    moment = datetime(2026, 6, 16, 0, 30, tzinfo=UTC)
    assert upkeep.night_boundary(moment, TWO, UTC) == datetime(2026, 6, 15, 2, 0, tzinfo=UTC)
    assert upkeep.night_boundary(moment, TWO, EAST) == datetime(2026, 6, 15, 23, 0, tzinfo=UTC)


def test_a_clock_with_summer_time_keeps_its_clock_time_across_the_changes():
    # Europe/Paris, 2026: on 29 March its clocks go from 02:00 CET (UTC+1) to 03:00 CEST (UTC+2) at 01:00 UTC.
    # 28 March 02:00 CET = 01:00 UTC; on 29 March 02:00 is skipped - read on the offset before the change
    # it is 01:00 UTC, the moment the clock jumps; 30 March 02:00 CEST = 00:00 UTC
    assert upkeep.night_boundary(datetime(2026, 3, 29, 0, 59, tzinfo=UTC), TWO, PARIS) == \
        datetime(2026, 3, 28, 1, 0, tzinfo=UTC)
    assert upkeep.night_boundary(datetime(2026, 3, 29, 1, 0, tzinfo=UTC), TWO, PARIS) == \
        datetime(2026, 3, 29, 1, 0, tzinfo=UTC)
    assert upkeep.night_boundary(datetime(2026, 3, 30, 0, 0, tzinfo=UTC), TWO, PARIS) == \
        datetime(2026, 3, 30, 0, 0, tzinfo=UTC)
    # 25 October 2026: 03:00 CEST goes back to 02:00 CET at 01:00 UTC, so 02:00 comes twice - at 00:00 UTC
    # (CEST) and at 01:00 UTC (CET). The first is the boundary; 02:30 the second time (01:30 UTC) is the
    # same night, not a new one; on 24 October 02:00 CEST = 00:00 UTC
    assert upkeep.night_boundary(datetime(2026, 10, 25, 0, 30, tzinfo=UTC), TWO, PARIS) == \
        datetime(2026, 10, 25, 0, 0, tzinfo=UTC)
    assert upkeep.night_boundary(datetime(2026, 10, 25, 1, 30, tzinfo=UTC), TWO, PARIS) == \
        datetime(2026, 10, 25, 0, 0, tzinfo=UTC)
    assert upkeep.night_boundary(datetime(2026, 10, 24, 23, 59, tzinfo=UTC), TWO, PARIS) == \
        datetime(2026, 10, 24, 0, 0, tzinfo=UTC)


def test_with_no_zone_the_clock_is_the_servers_own():
    """What production passes: no zone - the operating system's local time, its summer time included.
    Whatever this machine's zone is, the boundary reads 02:00 on its clock and comes within the day before
    the moment (mid-July: no zone changes its offset then)."""
    moment = datetime(2026, 7, 15, 12, 0, tzinfo=UTC)
    boundary = upkeep.night_boundary(moment, TWO)
    assert boundary.utcoffset() == timedelta(0)
    assert boundary.astimezone().time() == TWO              # astimezone(): the operating system's zone
    assert moment - timedelta(days=1) < boundary <= moment


# --- the setting (N2924) -------------------------------------------------------------------------------
_PROBE = ("from app.config import settings; "
          "print(repr((settings.NIGHTLY_RECOMPUTE, settings.NIGHTLY_RECOMPUTE_AT)))")


def _settings_with(**env) -> tuple:
    """(NIGHTLY_RECOMPUTE, NIGHTLY_RECOMPUTE_AT) as a backend started with `env` reads them - neither set
    unless given; never a .env file (the suite's USE_DOTENV=0 goes with it)."""
    run = {k: v for k, v in os.environ.items() if not k.startswith("NIGHTLY_RECOMPUTE")}
    run.update(env)
    assert run["USE_DOTENV"] == "0"
    r = subprocess.run([sys.executable, "-c", _PROBE], env=run, cwd=BACKEND, capture_output=True, text=True,
                       timeout=60)
    assert r.returncode == 0, r.stderr
    return ast.literal_eval(r.stdout.strip())


@pytest.mark.parametrize("env, read", [
    ({}, (True, "02:00")),                                       # unset: on, at 02:00
    ({"NIGHTLY_RECOMPUTE": "0"}, (False, "02:00")),
    ({"NIGHTLY_RECOMPUTE": "false"}, (False, "02:00")),
    ({"NIGHTLY_RECOMPUTE": " No "}, (False, "02:00")),           # any case, spaces round it
    ({"NIGHTLY_RECOMPUTE": "1"}, (True, "02:00")),
    ({"NIGHTLY_RECOMPUTE": "yes", "NIGHTLY_RECOMPUTE_AT": "23:30"}, (True, "23:30")),
])
def test_the_settings_as_a_backend_reads_them(env, read):
    assert _settings_with(**env) == read


def test_the_suite_has_it_off():
    """conftest switches it off before the settings are read: a test that runs the job is due or not by
    the machine's clock otherwise. These tests turn it on."""
    assert os.environ["NIGHTLY_RECOMPUTE"] == "0" and settings.NIGHTLY_RECOMPUTE is False


@pytest.mark.parametrize("value, clock", [("02:00", TWO), ("7:30", time(7, 30)), (" 23:59 ", time(23, 59)),
                                          ("00:00", time(0, 0)), ("", TWO)])
def test_the_clock_time_as_set(monkeypatch, heard, value, clock):
    """HH:MM on a 24-hour clock - the hour's leading zero may go; empty (NIGHTLY_RECOMPUTE_AT= in a .env):
    the default, nothing said."""
    monkeypatch.setattr(settings, "NIGHTLY_RECOMPUTE_AT", value)
    assert upkeep.nightly_at() == clock and heard.records == []


@pytest.mark.parametrize("value", ["25:00", "24:00", "12:60", "2am", "02:00:00", "0200", "2:5", "-1:00",
                                   "02.00"])
def test_a_bad_clock_time_is_said_and_0200_used(monkeypatch, heard, value):
    monkeypatch.setattr(settings, "NIGHTLY_RECOMPUTE_AT", value)
    assert upkeep.nightly_at() == TWO
    [(level, line, _)] = heard.records
    assert level == "WARNING" and f"NIGHTLY_RECOMPUTE_AT={value!r} is not" in line
    assert line.endswith("using 02:00")


def test_the_env_example_names_both_settings():
    """backend/.env.example names both, each as its default."""
    example = (BACKEND / ".env.example").read_text(encoding="utf-8")
    for line in ("# NIGHTLY_RECOMPUTE=1", "# NIGHTLY_RECOMPUTE_AT=02:00"):
        assert re.search(rf"^{re.escape(line)}$", example, re.M), line


# --- when it runs (N2922) ------------------------------------------------------------------------------
def test_nothing_before_the_clock_time_then_each_organisation_at_it(nightly, scored, unordered_reversed):
    # made in the other order than their ids', and the database's own order turned round: the step goes by
    # id, whatever order the table or an index would give
    a = _organisation("Northwind", tid=f"t2-{uuid.uuid4()}")
    b = _organisation("Southwind", tid=f"t1-{uuid.uuid4()}")
    job = _job()
    job.run_once(NIGHT_BEFORE)                   # the night before: both stored (nothing was)
    _event(a, a["people"][0], a["spring"])       # then a's first person clicks Spring too
    scored.clear()
    job.run_once(NIGHT - timedelta(minutes=1))   # 01:59: the night has not come
    assert scored == [] and [len(_rows(org["tid"])) for org in (a, b)] == [1, 1]
    assert _campaigns_scored(a["tid"])[a["people"][0]] == 1          # its stored score: Winter only
    job.run_once(NIGHT)                          # 02:00: each organisation, in the order of their ids
    assert scored == [b["tid"], a["tid"]]
    # by hand: each scored its two active people (not the one who left) and their campaigns with events -
    # Winter for each, and Spring for a's first person: 3 campaign scores at a, 2 at b
    for org, campaign_scores in ((a, 3), (b, 2)):
        [(before, _), (at, detail)] = _rows(org["tid"])
        assert (before, at) == (NIGHT_BEFORE, NIGHT)
        assert (detail["employees_scored"], detail["campaign_scores"]) == (2, campaign_scores)
        assert isinstance(detail["scoring_seconds"], float) and detail["scoring_seconds"] >= 0
        stored = [line for level, line, _ in nightly.records if level == "INFO" and org["tid"] in line]
        assert len(stored) == 2 and stored[-1].startswith(       # each night's store said, with its counts
            f"upkeep: the nightly recompute stored the scores of organisation {org['tid']}: 2 people, "
            f"{campaign_scores} campaign scores - ")
    assert _campaigns_scored(a["tid"]) == {a["people"][0]: 2, a["people"][1]: 1}
    with base.SessionLocal() as s:                # written by the job, outside any request: no session or IP
        rows = s.execute(select(m.AuditLog.actor, m.AuditLog.session_id, m.AuditLog.ip)
                         .where(m.AuditLog.action == "nightly_recompute")).all()
    assert set(rows) == {("upkeep", None, None)} and len(rows) == 4


def test_once_a_night(nightly, scored, listed):
    a = _organisation("Northwind")
    job = _job()
    job.run_once(NIGHT)
    _event(a, a["people"][0], a["spring"])
    scored.clear()
    for minutes in (5, 60, 60 * 23 + 55):         # 02:05, 03:00 and the next night's 01:55
        job.run_once(NIGHT + timedelta(minutes=minutes))
    # nothing - not even a look at the organisations: the job knows its night is done
    assert (scored, len(listed), len(_rows(a["tid"]))) == ([], 1, 1)
    assert _campaigns_scored(a["tid"])[a["people"][0]] == 1
    job.run_once(NIGHT + timedelta(days=1))       # the next night's 02:00
    assert scored == [a["tid"]] and [at for at, _ in _rows(a["tid"])] == [NIGHT, NIGHT + timedelta(days=1)]
    assert _campaigns_scored(a["tid"])[a["people"][0]] == 2


def test_a_server_that_was_off_at_the_clock_time_catches_up_once(nightly, scored):
    a = _organisation("Northwind")
    _job().run_once(NIGHT_BEFORE)                 # the night before, by a process that stopped since
    _event(a, a["people"][0], a["spring"])
    scored.clear()
    job = _job()                                  # off at 02:00; its first run since at 09:00
    job.run_once(NIGHT + timedelta(hours=7))
    job.run_once(NIGHT + timedelta(hours=7, minutes=5))
    assert scored == [a["tid"]]
    assert [at for at, _ in _rows(a["tid"])] == [NIGHT_BEFORE, NIGHT + timedelta(hours=7)]
    assert _campaigns_scored(a["tid"])[a["people"][0]] == 2


def test_the_jobs_clock_decides_when_the_night_has_come(nightly, scored):
    a = _organisation("Northwind")
    utc_night = datetime(2026, 6, 15, 2, 0, tzinfo=UTC)
    _job(zone=UTC).run_once(utc_night)                             # a night on a UTC clock: stored
    scored.clear()
    moment = datetime(2026, 6, 15, 23, 0, tzinfo=UTC)
    _job(zone=UTC).run_once(moment)             # at UTC 23:00 - that night's 02:00 was long ago, and is done
    assert scored == []
    _job().run_once(moment)                     # the same moment at UTC+3 is 16 June 02:00: a new night
    assert scored == [a["tid"]] and [at for at, _ in _rows(a["tid"])] == [utc_night, moment]


# --- of several processes, one (N2923) -----------------------------------------------------------------
def test_a_second_process_after_the_first_scores_nothing(nightly, scored):
    """Another worker - or this one restarted - at its first run of the night: each organisation's row of
    the night is there, so it is not even scored."""
    a, b = _organisation("Northwind"), _organisation("Southwind")
    _job().run_once(NIGHT)
    scored.clear()
    _job().run_once(NIGHT + timedelta(minutes=1))
    assert scored == [] and [len(_rows(org["tid"])) for org in (a, b)] == [1, 1]


def test_two_processes_at_once_store_an_organisations_scores_once(nightly, monkeypatch):
    """Two workers' runs at the same moment: both look (no row of the night yet) and both score - a gate
    holds each until the other has looked too. The first to take the organisation's lock holds it while it
    waits WAIT_S for the other to reach its write as well; without the lock both do and both write. With
    it, the other waits at the lock, then finds the first's row - and writes nothing."""
    a = _organisation("Northwind")
    looked, both, wrote = threading.Barrier(2), threading.Barrier(2), []
    real_read, real_write = upkeep.load_tenant_inputs, upkeep.persist_scores

    def reading(db, tenant_id, *args, **kwargs):
        looked.wait(10)
        return real_read(db, tenant_id, *args, **kwargs)

    def writing(db, tenant_id, *args, **kwargs):     # its lock held, its row of the night with the store
        wrote.append(tenant_id)                       # (persist_scores' record, N3080): the other comes
        try:
            both.wait(WAIT_S)
        except threading.BrokenBarrierError:      # it did not get this far: it waits at the lock
            pass
        return real_write(db, tenant_id, *args, **kwargs)
    monkeypatch.setattr(upkeep, "load_tenant_inputs", reading)
    monkeypatch.setattr(upkeep, "persist_scores", writing)
    with ThreadPoolExecutor(max_workers=2) as pool:
        told = sorted(pool.map(lambda job: job._nightly(NIGHT), [_job(), _job()]))
    assert (told, len(_rows(a["tid"])), wrote) == ([0, 1], 1, [a["tid"]])
    assert _said(nightly) == []


# --- each organisation on its own -----------------------------------------------------------------------
def test_one_organisations_failure_stops_no_other(nightly, scored):
    orgs = [_organisation(name) for name in ("Eastwind", "Northwind", "Southwind")]
    broken = sorted(orgs, key=lambda org: org["tid"])[1]          # the middle one: one before it, one after
    _unreadable(broken)
    assert _job()._nightly(NIGHT) == 2
    assert scored == sorted(org["tid"] for org in orgs)
    for org in orgs:
        assert (len(_rows(org["tid"])), bool(_campaigns_scored(org["tid"]))) == ((0, False) if org is broken
                                                                                 else (1, True))
    [(level, line, exc)] = _said(nightly)
    assert level == "ERROR" and isinstance(exc, LookupError)       # with its traceback: not the database's
    assert line == (f"upkeep: the nightly recompute of organisation {broken['tid']} failed (LookupError) - "
                    "it is tried again in an hour")


def test_a_failed_organisation_is_tried_again_an_hour_later_not_at_every_run(nightly, scored):
    a, b = _organisation("Northwind"), _organisation("Southwind")
    _unreadable(b)
    job = _job()
    job.run_once(NIGHT)                                   # b fails
    scored.clear()
    for minutes in (5, 30, 55):                           # not at every run: it would be scored every 5 min
        job.run_once(NIGHT + timedelta(minutes=minutes))
    assert scored == []
    job.run_once(NIGHT + timedelta(hours=1))              # an hour after its failure: tried - and fails again
    assert scored == [b["tid"]] and _rows(b["tid"]) == []
    assert len(_said(nightly)) == 1                 # said once: the once-a-day rule
    _readable(b)
    scored.clear()
    job.run_once(NIGHT + timedelta(hours=1, minutes=55))  # within the hour after that try: not yet
    assert scored == []
    job.run_once(NIGHT + timedelta(hours=2))              # an hour after it: stored, and its row of the night
    assert scored == [b["tid"]] and [at for at, _ in _rows(b["tid"])] == [NIGHT + timedelta(hours=2)]
    assert [at for at, _ in _rows(a["tid"])] == [NIGHT]  # a: once, at 02:00
    assert job.night_again == {}                          # nothing left to try that night


def test_an_organisation_gone_since_its_failure_is_not_tried_the_next_night(nightly, scored):
    """A new night tries the organisations there are then: one that failed and was deleted since (an
    organisation whose administrator's invitation could not be sent is taken back) is not tried again."""
    a, b = _organisation("Northwind"), _organisation("Southwind")
    _unreadable(b)
    job = _job()
    job.run_once(NIGHT)                                   # b fails: tried again at 03:00
    with base.engine.begin() as other:                    # then b is deleted, everything of it first
        for model in (m.InteractionEvent, m.CampaignScoreRow, m.EmployeeScoreRow, m.CampaignTarget,
                      m.Campaign, m.Employee, m.AuditLog):
            other.execute(delete(model).where(model.tenant_id == b["tid"]))
        other.execute(delete(m.Tenant).where(m.Tenant.id == b["tid"]))
    scored.clear()
    job.run_once(NIGHT + timedelta(days=1))               # the next night: a only
    job.run_once(NIGHT + timedelta(days=1, hours=1))      # ... and nothing an hour later
    assert scored == [a["tid"]] and len(_said(nightly)) == 1        # b's failure of the night before only


def test_an_organisations_failure_after_it_went_through_is_news_at_once(nightly):
    """Once an organisation's recompute went through, its next failure is said at once, as a step's is: the
    runs come every 5 minutes, so a night's first run can come less than a day after the last such line."""
    b = _organisation("Southwind")
    _unreadable(b)
    job = _job()
    job.run_once(NIGHT + timedelta(minutes=4))            # 02:04: it fails - said
    _readable(b)
    job.run_once(NIGHT + timedelta(hours=1, minutes=4))   # 03:04: stored
    _unreadable(b)
    job.run_once(NIGHT + timedelta(days=1, minutes=1))    # the next night's first run: 23 h 57 min after it
    assert [level for level, _, _ in _said(nightly)] == ["ERROR", "ERROR"]
    assert [at for at, _ in _rows(b["tid"])] == [NIGHT + timedelta(hours=1, minutes=4)]


def test_a_new_kind_of_failure_of_the_same_organisation_is_news_at_once(nightly, tmp_path):
    """Each kind is kept on its own, as a step's are (FX34): a read-only database at its lock at 02:00, then -
    the database writable again - a campaign of a vector it cannot read at 03:00: both said, though within the
    day."""
    b = _organisation("Southwind")
    refused = _read_only()                        # a real SQLite error that is not "busy"

    def read_only(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("UPDATE tenants") and b["tid"] in parameters:
            raise OperationalError(statement, parameters, refused)
    job = _job()
    event.listen(base.engine, "before_cursor_execute", read_only)
    try:
        job.run_once(NIGHT)
    finally:
        event.remove(base.engine, "before_cursor_execute", read_only)
    _unreadable(b)
    job.run_once(NIGHT + timedelta(hours=1))
    said = _said(nightly)
    assert [level for level, _, _ in said] == ["ERROR", "ERROR"]
    assert "failed (SQLITE_READONLY) - it is tried again" in said[0][1]
    assert "failed (LookupError)" in said[1][1]


def test_the_row_of_the_night_is_written_with_the_scores_or_not_at_all(nightly):
    """The database refuses a person's score (a trigger of the test's own): the write fails whole - no row of
    the night, and the scores stored before stay. Tried again an hour later, it stores the scores and the row.
    (Changed on purpose, Phase 9c, F-c: what it refused was the score of a person deleted meanwhile, which is
    left out now - N3587, the next test.)"""
    a = _organisation("Northwind")
    _job().run_once(NIGHT_BEFORE)
    before = _score_ids(a["tid"])
    with base.engine.begin() as c:
        c.exec_driver_sql("CREATE TRIGGER refused BEFORE INSERT ON employee_scores BEGIN "
                          "SELECT RAISE(ABORT, 'refused in this test'); END")
    job = _job()
    job.run_once(NIGHT)
    assert [at for at, _ in _rows(a["tid"])] == [NIGHT_BEFORE]                 # no row of this night
    assert _score_ids(a["tid"]) == before and set(before) == set(a["people"])  # the night before's stay
    [(level, line, exc)] = _said(nightly)
    assert level == "ERROR" and exc is None                     # named by the database: no text, no traceback
    assert line.endswith("failed (SQLITE_CONSTRAINT_TRIGGER) - it is tried again in an hour")
    with base.engine.begin() as c:
        c.exec_driver_sql("DROP TRIGGER refused")
    job.run_once(NIGHT + timedelta(hours=1))
    [_, (at, detail)] = _rows(a["tid"])
    # by hand: two active people, each with one campaign with events (Winter)
    assert (at, detail["employees_scored"], detail["campaign_scores"]) == (NIGHT + timedelta(hours=1), 2, 2)
    after = _score_ids(a["tid"])
    assert set(after) == set(before) and not set(after.values()) & set(before.values())


def test_a_person_deleted_while_their_organisation_is_scored_is_left_out_and_the_night_is_stored(
        nightly, monkeypatch):
    """Manage's delete of a person (as delete_employee does it), committed on another connection after the
    scoring read them and before the write takes its lock: everyone else's new scores are stored, with the
    row of the night, and nothing is said to have failed (Phase 9c, F-c; N3587)."""
    a = _organisation("Northwind")
    gone, kept = a["people"]
    _job().run_once(NIGHT_BEFORE)
    before = _score_ids(a["tid"])
    real, deleted = upkeep._lock_organisation, []

    def deleted_meanwhile(db, tenant_id):
        if not deleted:
            deleted.append(gone)
            with base.engine.begin() as other:
                for model in (m.InteractionEvent, m.CampaignTarget, m.CampaignScoreRow, m.EmployeeScoreRow):
                    other.execute(delete(model).where(model.employee_id == gone))
                other.execute(delete(m.Employee).where(m.Employee.id == gone))
        return real(db, tenant_id)
    monkeypatch.setattr(upkeep, "_lock_organisation", deleted_meanwhile)
    _job().run_once(NIGHT)
    assert _said(nightly) == [] and deleted == [gone]
    [_, (at, detail)] = _rows(a["tid"])
    # by hand: the two it scored, each with one campaign with events (Winter)
    assert (at, detail["employees_scored"], detail["campaign_scores"]) == (NIGHT, 2, 2)
    assert set(_score_ids(a["tid"])) == {kept} and _score_ids(a["tid"])[kept] != before[kept]


def test_a_busy_database_at_one_organisation_is_a_warning_and_the_others_go_on(nightly, tmp_path):
    a, b = _organisation("Northwind"), _organisation("Southwind")
    busy = _locked_out(tmp_path)                  # a real SQLITE_BUSY, as the driver raises it

    def held(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("UPDATE tenants") and b["tid"] in parameters:      # b's lock: busy
            raise OperationalError(statement, parameters, busy)
    event.listen(base.engine, "before_cursor_execute", held)
    try:
        assert _job()._nightly(NIGHT) == 1
    finally:
        event.remove(base.engine, "before_cursor_execute", held)
    assert [len(_rows(org["tid"])) for org in (a, b)] == [1, 0]
    [(level, line, _)] = _said(nightly)
    assert level == "WARNING"
    assert line == (f"upkeep: the nightly recompute of organisation {b['tid']} waits - "
                    "the database was busy (SQLITE_BUSY); it is tried again in an hour")


# --- what it stores --------------------------------------------------------------------------------------
def test_it_stores_what_recompute_stores_for_the_same_events_at_the_same_moment(nightly):
    a = _organisation("Northwind")
    one, two = a["people"]
    _event(a, one, a["winter"], m.EventType.submitted, breached=True)
    _event(a, two, a["winter"], m.EventType.reported)
    _event(a, two, a["spring"], m.EventType.dwell, value=40.0)
    with base.SessionLocal() as s:                 # a new hire held at the portal's floor, with no event
        floored = m.Employee(tenant_id=a["tid"], full_name="Northwind 4", email="p4@northwind.test",
                             department="Sales", job_title="Clerk", risk_floor=45.0)
        s.add(floored)
        s.commit()
    assert _job()._nightly(NIGHT) == 1
    stored = _stored(a["tid"])
    with base.SessionLocal() as s:     # the manual Recompute (api/routes.py recompute) is these calls: its
        read_at = m._now()             # read moment (N3080), its read and scoring, its store
        persist_scores(s, a["tid"], *score_tenant_from_db(s, a["tid"], as_of=NIGHT), read_at=read_at)
    assert _stored(a["tid"]) == stored
    # not an empty likeness - by hand: the three active people (not the one who left), and their campaigns
    # with events: one has Winter, two Winter and Spring, the new hire none - held at 45.0 by the floor:
    # Moderate (25 to 49), org risk 45.0 x 1.0 (no seniority), nothing scored. Each campaign with events was
    # engaged with (N2926): one's Winter (a click, a submission), two's Winter (a click before the report)
    # and Spring (a stay of 40 s) - as many engaged as scored
    people = stored["people"]
    assert {person: row[4] for person, row in people.items()} == {one: 1, two: 2, floored.id: 0}
    assert {person: row[6] for person, row in people.items()} == {one: 1, two: 2, floored.id: 0}
    # (its summary states the floored HRS - Phase 9c, C3)
    assert people[floored.id] == (45.0, "Moderate", 0.0, 45.0, 0, "HRS 45.0/100 (Moderate), held at the "
                                  "remediation portal's baseline floor; no campaigns scored yet.", 0)
    assert len(stored["campaigns"]) == 3 and people[one][0] > 0
    # ... and the moment is the run's: the same events 60 days later score lower (each campaign decays)
    with base.SessionLocal() as s:
        later, _ = score_tenant_from_db(s, a["tid"], as_of=NIGHT + timedelta(days=60))
    assert later[one].hrs < people[one][0]


# --- the switch, the clock time, its place in the run (N2924) -------------------------------------------
def test_off_when_the_setting_says_so(nightly, scored, listed, monkeypatch):
    a = _organisation("Northwind")
    monkeypatch.setattr(settings, "NIGHTLY_RECOMPUTE", False)
    job = _job()
    job.run_once(NIGHT)
    assert job._nightly(NIGHT) is None
    assert (scored, listed, _rows(a["tid"])) == ([], [], [])
    monkeypatch.setattr(settings, "NIGHTLY_RECOMPUTE", True)       # the same job, switched on: due at once
    job.run_once(NIGHT + timedelta(minutes=5))
    assert scored == [a["tid"]]


def test_a_bad_clock_time_is_said_once_by_a_job_and_0200_used(nightly, scored, monkeypatch):
    a = _organisation("Northwind")
    _job().run_once(NIGHT_BEFORE)                 # the night before, at 02:00
    monkeypatch.setattr(settings, "NIGHTLY_RECOMPUTE_AT", "25:00")
    scored.clear()
    job = _job()                                  # a process started with a bad value
    job.run_once(NIGHT - timedelta(minutes=1))    # 01:59: not yet - 02:00 is used
    assert scored == []
    job.run_once(NIGHT)
    job.run_once(NIGHT + timedelta(minutes=5))
    assert scored == [a["tid"]]
    assert [level for level, line, _ in nightly.records if "NIGHTLY_RECOMPUTE_AT" in line] == ["WARNING"]


def test_its_place_in_the_run_is_after_the_others_and_before_the_checkpoint(nightly, monkeypatch):
    """After the delayed emails, the cleanup and the summary - none waits for its long write - and before
    the -wal's checkpoint, which empties what that write leaves in the -wal (it stays last, B1b)."""
    _organisation("Northwind")
    ran = []
    monkeypatch.setattr(wrong_passwords, "write", lambda now: ran.append("wrong passwords") or 0)
    monkeypatch.setattr(country_data, "upkeep_step", lambda now: ran.append("country data") or False)
    for name, done in (("deliver", 0), ("cleanup", {}), ("summarise", 0), ("checkpoint", True)):
        monkeypatch.setattr(upkeep, name, lambda now, name=name, done=done: ran.append(name) or done)
    real = upkeep.recompute_organisation
    monkeypatch.setattr(upkeep, "recompute_organisation", lambda *args: ran.append("nightly") or real(*args))
    _job(started=NIGHT - timedelta(minutes=2)).run_once(NIGHT)     # every step is due
    assert ran == ["wrong passwords", "deliver", "cleanup", "country data", "summarise", "nightly",
                   "checkpoint"]


def test_when_the_organisations_cannot_be_read_the_run_goes_on_and_the_next_tries_again(nightly, scored,
                                                                                         monkeypatch):
    a = _organisation("Northwind")
    ran = []
    monkeypatch.setattr(upkeep, "checkpoint", lambda now: ran.append("checkpoint") or True)
    refused = _read_only()                        # a real SQLite error that is not "busy"

    def unreadable(conn, cursor, statement, parameters, context, executemany):
        if statement.split()[:4] == ["SELECT", "tenants.id", "FROM", "tenants"]:      # the list, nothing else
            raise OperationalError(statement, parameters, refused)
    event.listen(base.engine, "before_cursor_execute", unreadable)
    job = _job()
    try:
        job.run_once(NIGHT)
    finally:
        event.remove(base.engine, "before_cursor_execute", unreadable)
    assert (ran, scored) == (["checkpoint"], [])
    [(level, line, _)] = _said(nightly)
    assert level == "ERROR" and line.endswith("failed (SQLITE_READONLY) - the next run tries again")
    job.run_once(NIGHT + timedelta(minutes=5))    # not an hour later: nothing was scored
    assert scored == [a["tid"]] and len(_rows(a["tid"])) == 1


# --- the documents: held to the code ---------------------------------------------------------------------
def _text(*path: str) -> str:
    """A document of the repository, its lines joined - its wrapping is not what is held."""
    return " ".join(BACKEND.parent.joinpath(*path).read_text(encoding="utf-8").split())


def test_the_documents_say_what_the_step_does():
    """The administrators' guide (at the end of "The Overview's dates"), the GoPhish guide's section 7 and
    SECURITY.md's two lists of the upkeep job's work say the step with the code's own values: a change of
    its time, its retry or its audit row's name fails here until they follow."""
    guide = _text("docs", "Administration.md")
    dates = guide[guide.index("### The Overview's dates"):guide.index("## Two-step sign-in")]
    at = upkeep.NIGHTLY_AT.strftime("%H:%M")
    assert f"at {at} by the server's own clock (`NIGHTLY_RECOMPUTE_AT` in `backend/.env`" in dates
    assert f"leaves a `{upkeep.NIGHTLY}` line in its audit log" in dates
    assert f"is tried again {upkeep.NIGHTLY_AGAIN_SAID} later" in dates
    assert "`NIGHTLY_RECOMPUTE=0` turns it off" in dates
    gophish = _text("docs", "GoPhish_Integration.md")
    section = gophish[gophish.index("## 7. Recompute scores"):gophish.index("## 8.")]
    assert f"once a night (`NIGHTLY_RECOMPUTE`, at `NIGHTLY_RECOMPUTE_AT` - {at} by default)" in section
    security = _text("SECURITY.md")
    assert "the backend's also recomputes every organisation's scores once a night (`NIGHTLY_RECOMPUTE`" \
        in security
    assert "no organisation's scores are recomputed at night" in security


def test_the_gophish_runbook_says_the_step_and_that_recompute_folds_events_in_at_once():
    """docs/GoPhish_Runbook.md - its step 5's last item and its troubleshooting row - said "the scheduled
    job" (Phase 9b, chat 65): it names the nightly recompute with the code's own time and switches, and says
    that it cannot be run by hand - no route and no script runs it: Recompute folds new events in at once.
    Whose clock (the second review's R6): the server's local one (night_boundary with no zone) - in Docker
    the container's, UTC unless docker-compose.yml gives it a zone (neither it nor backend/Dockerfile sets
    one, and a TZ in .env does not reach the container: test_upkeep_switch_words.py holds those to the
    files); the lab is run with compose, where "the server's clock" read as the machine's put the step hours
    off. The button's arrow is the document's own (written here as its escape: this file stays ASCII)."""
    runbook = _text("docs", "GoPhish_Runbook.md")
    at = upkeep.NIGHTLY_AT.strftime("%H:%M")
    step = runbook[runbook.index("## 5. Run it, then score"):runbook.index("## Troubleshooting")]
    docker = "in Docker the container's clock, UTC unless docker-compose.yml gives it a zone"
    assert ("3. In the platform hit **\u21bb Recompute** to fold the new events into HRS at once - the "
            f"backend's nightly recompute folds them in too (by default at {at} by the server's local clock, "
            f"`NIGHTLY_RECOMPUTE_AT` - {docker}; off with `NIGHTLY_RECOMPUTE=0`), but only once a night, and "
            "it cannot be run by hand.") in step
    assert ("| Scores unchanged after a campaign | not recomputed yet - the nightly recompute runs once a "
            f"night ({at} by the server's local clock by default, `NIGHTLY_RECOMPUTE_AT` - {docker}; off "
            "with `NIGHTLY_RECOMPUTE=0`) and cannot be run by hand | **\u21bb Recompute** - it folds the new "
            "events in at once |") in runbook
    assert "scheduled job" not in runbook and "by the server's clock" not in runbook
    # the switch's off value and the time's setting, as config.py reads them
    config = (BACKEND / "app" / "config.py").read_text(encoding="utf-8")
    assert 'NIGHTLY_RECOMPUTE: bool = _switch("NIGHTLY_RECOMPUTE")' in config
    assert 'SWITCH_OFF = ("0", "false", "no", "off")' in config
    assert 'NIGHTLY_RECOMPUTE_AT: str = os.getenv("NIGHTLY_RECOMPUTE_AT", "02:00")' in config
    # by hand: no route of the backend (its api package) and no script of its own calls the step's code
    step = re.compile(r"recompute_organisation\(|\._nightly\(|night_boundary\(|nightly_at\(")
    callers = [*(BACKEND / "app" / "api").rglob("*.py"), *(BACKEND / "scripts").glob("*.py")]
    assert not [p.name for p in callers if step.search(p.read_text(encoding="utf-8"))]
    assert step.search((BACKEND / "app" / "accounts" / "upkeep.py").read_text(encoding="utf-8"))  # it can see
