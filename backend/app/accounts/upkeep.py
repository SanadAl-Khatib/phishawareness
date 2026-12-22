"""The upkeep job (Phase 7a, design calls N15 and N46-N54): one daemon thread
that wakes every EVERY - or at once when woken - and runs Job.run_once(now).
Tests call run_once with their own clock; the UPKEEP setting keeps the thread
from starting (the tests turn it off).

* The 90-day cleanup (cleanup), once every CLEANUP_EVERY - the first
  FIRST_DAILY after the start: sign-in events and devices older than KEEP (an
  event an allowance is active on stays while it is - Phase 7b, N214),
  sessions that ended more than KEEP ago with their networks, account links
  used, revoked or expired more than KEEP ago; allowances (Phase 7b) that
  ended - removed or run out - more than KEEP ago, and the lookup's remembered
  answers older than NETWORK_KEEP and its days' counts older than KEEP
  (UTC days); Claude's day counts (ai_days - Phase 9c, R7, decision 44)
  older than KEEP, the same way. Nothing else - never the audit
  log, the two-step tables or any other record. In batches of BATCH rows,
  each its own short transaction; a busy database ("database is locked") is
  logged and the next run tries again: the cleanup counts as done only when
  every batch went through.
* Several processes (workers on Postgres) each clean up - deleting what is
  gone already is harmless.
* The wrong passwords noted since the last run (wrong_passwords.write, Q5), at
  every run, first: one row per person, app and minute; heavy guessing goes on
  the "To review" list. A busy database keeps them for the next run.
* The delayed emails (deliver), at every run: the sign-in watch's events that
  came due (sign_in_watch.DELAY after a sign-in stopped part-way, N7 / N19) -
  each claimed by an UPDATE first, so of several processes exactly one tells
  it; what still_news says is old news is dropped; the rest goes to the person
  as ONE email - at most one per sign_in_watch.DELAYED_EVERY: what comes due
  within that time waits for the next one and is told with it.
* The administrators' summary (summarise), once every SUMMARY_EVERY - the
  first FIRST_DAILY after the start: each administrator who sees entries new
  on the "To review" list gets ONE email of how many (N20) - every entry, claimed
  by an UPDATE, in one summary only. With it - or alone - the lines about the
  sign-in countries check of each organisation whose setting is on (Phase 7b:
  no country data, the lookup's misses of yesterday, a portal that has not
  read the setting for an hour - FX18), once a day for each
  organisation: its record of the day is the claim (N344-N346).
* The country data (Phase 7b, app/countries/refresh.py), at every run: the
  saved table read when another writer changed it; once a day - an hour later
  after a failure - the registries' file checked and, when it changed,
  downloaded in a thread of its own.
* The nightly recompute (Phase 9b - the user's answer 7; N2922-N2925), on
  unless NIGHTLY_RECOMPUTE says off: once a night - the first run at or after
  NIGHTLY_RECOMPUTE_AT on the server's local clock (night_boundary), or, when
  the server was off then, its first run after, once; never in the job's
  first FIRST_DAILY, as the cleanup and the summary (N3003) - every
  organisation's scores recomputed as Recompute stores them, each on its own:
  scored first (a read, no lock); then, under its lock, its audit row of the
  night (NIGHTLY) and its new scores in ONE transaction. The row is the
  claim: of several processes exactly one stores them, and the row is there
  only if they are; an organisation whose row of the night is there is not
  scored at all. Scores another writer read after its read (a Recompute, the
  portal's floor write) are newer: they stay - the row alone is written,
  saying so (N3002; persist_scores' read-moment rule, N3080). One that fails
  is said as a step's failure is, keyed by the organisation, and tried again
  NIGHTLY_AGAIN later - the others go on.
  After the summary, so that nothing waits for its long write, and before
  the checkpoint, which empties what that write leaves in the -wal.
* The -wal emptied (Phase 7b's Gate 2, B1b - N653), at every run, its last
  step (checkpoint): on SQLite in WAL mode `PRAGMA wal_checkpoint(TRUNCATE)` -
  the pages of the deletes committed so far, zeros where the rows were (B1),
  go into the database file and the -wal is cut to nothing. It waits at most
  CHECKPOINT_WAIT_MS for the database, then holds the write lock while it
  copies the -wal into the file. A checkpoint another connection keeps from finishing (a
  reader holding an old snapshot, a writer) says nothing - the next run tries
  again; a -wal no run could empty for WAL_STUCK is said, as a WARNING, once a
  WAL_STUCK. Postgres: nothing is asked.
* Their emails are sent here, in this thread, once the claim is committed - an
  email counts as told only once it is sent (N127): one the mail server
  refuses (or none set up) puts its claim back - a delayed email is due again
  as long after as it has waited (5 minutes to an hour), and given up once its
  event is a day old (N131); a summary's entries none of their administrators
  got go in the next summary.
* Each step stands on its own (review PY3): a busy database is logged and the
  next run tries again; anything else a step raises is logged with its
  traceback - at most once a FAILURE_LOG_EVERY, as it would come back at every
  run - and the run goes on to the next step. A database error is "busy" only
  when the database says so (_database, FX34); another one the database
  named is named, never with its text, which holds the SQL and its
  parameters; a driver error the database did not name (a bug in our own
  code) keeps its traceback (FR1).
"""
from __future__ import annotations

import contextvars
import re
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone, tzinfo
from time import monotonic

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.exc import DBAPIError, OperationalError, SQLAlchemyError

from app.accounts import sign_in_watch, wrong_passwords
from app.config import settings
from app.countries import lookup as country_lookup
from app.countries import refresh as country_data
from app.db import base
from app.db import models as m
from app.logging_config import get_logger
from app.mail import mailer, templates
from app.scoring.persist import NEWER_STORED, persist_scores
from app.scoring.service import load_tenant_inputs
from app.tenancy import lock_roster
from app.timeutil import AHEAD, as_utc

log = get_logger(__name__)

KEEP = timedelta(days=90)
NETWORK_KEEP = timedelta(days=7)         # the lookup service's remembered answers (Phase 7b, N204)
BATCH = 500
EVERY = timedelta(minutes=5)
CLEANUP_EVERY = timedelta(days=1)
SUMMARY_EVERY = timedelta(days=1)
FIRST_DAILY = timedelta(minutes=1)       # the first cleanup and summary: this long after the start
FAILURE_LOG_EVERY = timedelta(days=1)    # a step's failure that comes back: logged at most this often
# B1b (N653): the -wal's checkpoint waits at most this for the database. While it waits for a reader it holds
# the write lock (measured), so it waits less than the app's shortest writer - a session's touch,
# sessions.TOUCH_WAIT_MS (500 ms); a reader there now and then only moves the emptying to the next run. This
# bounds the WAIT only: it also holds the write lock while it copies the -wal's frames into the file - R2
# measured 15-16 ms at about 1,000 frames (4 MB, SQLite's own checkpoint threshold) and 156-188 ms at about
# 8,000 (34 MB, a burst written while a reader held a snapshot); a writer whose own wait runs out first is
# skipped and tries again later (a touch) - nothing fails.
CHECKPOINT_WAIT_MS = 100
WAL_STUCK = timedelta(days=1)            # a -wal no run could empty this long: said, then once this often


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --- the 90-day cleanup --------------------------------------------------------------
def _old(now: datetime):
    """What the cleanup deletes: (name, model, which rows)."""
    e, d, s, link = m.SignInEvent, m.Device, m.AuthSession, m.AccountLink
    a, n = m.SignInAllowance, m.NetworkCountry
    cutoff = now - KEEP
    # Phase 7b (N214, N336): an entry an allowance is active on stays while it is - its Remove is there
    active = select(a.event_id).where(a.event_id.is_not(None), a.removed_at.is_(None), a.until > now)
    return (
        ("events", e, and_(e.created_at < cutoff, e.id.not_in(active))),
        ("devices", d, d.last_seen_at < cutoff),
        # revoked then - or never revoked and run out by then (expires_at is never before its end)
        ("sessions", s, or_(s.revoked_at < cutoff, and_(s.revoked_at.is_(None), s.expires_at < cutoff))),
        ("links", link, or_(link.expires_at < cutoff, link.used_at < cutoff, link.revoked_at < cutoff)),
        # Phase 7b: an allowance 90 days after it ended - removed, or run out (N198)
        ("allowances", a, or_(a.removed_at < cutoff, a.until < cutoff)),
        # ... the lookup's remembered answers after 7 days (N204)
        ("networks", n, n.answered_at < now - NETWORK_KEEP),
        # ... and the lookup's days' counts after 90 days (step 3b)
        ("lookup_days", m.CountryLookupDay, m.CountryLookupDay.day < (now - KEEP).date()),
        # Phase 9c, R7 (decision 44): Claude's day counts after 90 days, as the lookup's (UTC days, N3108)
        ("ai_days", m.AIDay, m.AIDay.day < (now - KEEP).date()),
    )


def _key(model):
    """The column a batch is picked by: the table's primary key."""
    [column] = model.__table__.primary_key.columns
    return getattr(model, column.key)


def _delete_batch(model, ids: list[str], old) -> int:
    """One batch, in its own transaction - a session's networks with it. The
    DELETE repeats the age condition `old` (review DB3): a row renewed since it
    was picked - a device that signed in meanwhile - stays. Events are held
    first, in the order of their ids (FX30): their condition reads the active
    allowances - another table, which a DELETE that waited for a row does not
    read again (Postgres re-checks only the row) - so the DELETE, a statement
    of its own after the hold, sees an allowance whose giver held the entry
    meanwhile; two cleanups at once hold a batch in one order. SQLite: the
    DELETE reads the allowances under the write lock anyway. How many went."""
    with base.SessionLocal() as db:
        if model is m.AuthSession:      # a session that ended cannot become recent again
            db.execute(delete(m.SessionNetwork).where(m.SessionNetwork.session_id.in_(ids)))
        if model is m.SignInEvent:
            db.execute(select(_key(model)).where(_key(model).in_(ids)).order_by(_key(model))
                       .with_for_update()).all()
        gone = db.execute(delete(model).where(_key(model).in_(ids), old)).rowcount
        db.commit()
    return gone


def cleanup(now: datetime) -> dict[str, int]:
    """Delete what is older than KEEP at `now` (the lookup's answers: older
    than NETWORK_KEEP); how many rows of each kind. OperationalError when the
    database is busy - the caller tries again."""
    done = {}
    for name, model, old in _old(now):
        done[name] = 0
        while True:
            with base.SessionLocal() as db:
                ids = list(db.execute(select(_key(model)).where(old).limit(BATCH)).scalars())
            if ids:
                done[name] += _delete_batch(model, ids, old)
            if len(ids) < BATCH:
                break
    return done


def _latest(now: datetime) -> datetime:
    """The latest time that a row of something done by now can bear - a later one was written while the
    server's clock was ahead, and counts as none (N3784). By the clock itself where it is past `now`: that is
    when the run began, and another process may have done its part since."""
    return max(now, _now()) + AHEAD


# --- the delayed emails ------------------------------------------------------------------
def deliver(now: datetime) -> int:
    """Tell what came due by `now`; how many emails went."""
    e = m.SignInEvent
    with base.SessionLocal() as db:
        due = db.execute(select(e.user_id, e.id).where(e.notify_after <= now, e.notified_at.is_(None))
                         .order_by(e.created_at, e.id)).all()   # one order: two processes lock alike (DB6)
    people: dict[str, list[str]] = {}
    for user_id, event_id in due:
        people.setdefault(user_id, []).append(event_id)
    sent = 0
    for user_id, ids in people.items():
        try:
            sent += _deliver_to(user_id, ids, now)
        except OperationalError as exc:
            busy, name = _database(exc)
            if not busy:                     # not this person's: the step's line says it (FX34)
                raise
            log.warning("upkeep: a delayed sign-in email waits for the next run - the database was busy (%s)",
                        name)
    return sent


def _claim(db, ids: list[str]) -> list[str]:
    """The rows of `ids` this process tells - each taken by clearing its due
    time in ONE statement: one another process took first is not among them."""
    e = m.SignInEvent
    return [i for i in ids if db.execute(
        update(e).where(e.id == i, e.notify_after.is_not(None), e.notified_at.is_(None))
        .values(notify_after=None).execution_options(synchronize_session=False)).rowcount == 1]


def _deliver_to(user_id: str, ids: list[str], now: datetime) -> int:
    e = m.SignInEvent
    with base.SessionLocal() as db:
        last = db.execute(select(func.max(e.notified_at)).where(
            e.user_id == user_id, e.kind.in_(sign_in_watch.DELAYED_KINDS),
            e.notified_at > now - sign_in_watch.DELAYED_EVERY, e.notified_at <= _latest(now))).scalar()
        if last is not None:                 # told lately: these wait, and go with the next email
            db.execute(update(e).where(e.id.in_(ids), e.notify_after.is_not(None), e.notified_at.is_(None))
                       .values(notify_after=as_utc(last) + sign_in_watch.DELAYED_EVERY)
                       .execution_options(synchronize_session=False))
            db.commit()
            return 0
        claimed = _claim(db, ids)
        rows = db.execute(select(e).where(e.id.in_(claimed)).order_by(e.created_at)).scalars().all()
        news = [row for row in rows if sign_in_watch.still_news(db, row)]
        user = db.get(m.User, user_id)
        mail = None
        if news and user is not None and user.status == m.UserStatus.active:
            for row in news:
                row.notified_at = now
                if row.kind in sign_in_watch.LISTED_WHEN_TOLD:
                    row.listed_at = now
            mail = sign_in_watch.stopped_notice(user.email, news)
        told = [(row.id, as_utc(row.created_at)) for row in news]
        db.commit()                          # the claim first: nothing is held while the mail server is asked
    if mail is None:
        return 0
    if not _sent(mail):                      # told only once sent (N127): due again later, or given up (N131)
        _not_sent(told, now)
        return 0
    return 1


def _not_sent(events: list[tuple[str, datetime]], now: datetime) -> None:
    """The delayed email of `events` (id, created_at) was not sent (N131).
    Each waits as long as it has already waited since it first came due - at
    least one run, at most DELAYED_EVERY: a short mail outage is retried within
    minutes, a lasting one once an hour. One a DELAYED_GIVE_UP old is given
    up: never due again and not told, but listed where the claim listed it -
    the owner could not be told, the "To review" list is what is left."""
    again: dict[datetime, list[str]] = {}
    given_up = []
    for event_id, created in events:
        if now - created >= sign_in_watch.DELAYED_GIVE_UP:
            given_up.append(event_id)
            continue
        waited = now - (created + sign_in_watch.DELAY)
        again.setdefault(now + min(max(waited, EVERY), sign_in_watch.DELAYED_EVERY), []).append(event_id)
    for when, ids in sorted(again.items()):
        _put_back(ids, f"they are due again at {when:%Y-%m-%d %H:%M} UTC",
                  notified_at=None, listed_at=None, notify_after=when)
    if given_up:
        _put_back(given_up, "given up - their email was refused a day after them; those of a listed kind "
                  'stay on the "To review" list', given_up=True, notified_at=None, notify_after=None)


# --- the administrators' daily summary ---------------------------------------------------
def _claim_for_summary(db, now: datetime) -> list[str]:
    """The entries new on the "To review" list that this process summarises -
    each taken in ONE statement: one another process took is not among them."""
    e = m.SignInEvent
    ids = db.execute(select(e.id).where(e.listed_at.is_not(None), e.reviewed_at.is_(None),
                                        e.summarised_at.is_(None),
                                        e.created_at >= now - sign_in_watch.LOOK_BACK)
                    .order_by(e.id)).scalars().all()         # one order: two processes lock alike (DB6)
    return [i for i in ids if db.execute(
        update(e).where(e.id == i, e.summarised_at.is_(None)).values(summarised_at=now)
        .execution_options(synchronize_session=False)).rowcount == 1]


# Phase 7b (N184, N208; N344-N346): the summary's lines about the sign-in countries check
NO_COUNTRY_DATA = ("This PhishAwareness server has no country data. Sign-ins are not checked by country "
                   "until it has some: Alert and Block do nothing now. Ask the server's operator to check "
                   "the download of the registries' file.")
NO_LOOKUP_SERVICE = ("The lookup service is ticked in the sign-in countries setting, but this PhishAwareness "
                     "server has none set up: sign-ins are checked with the registry files only. Ask the "
                     "server's operator to set it up again (COUNTRY_LOOKUP and its key), or untick it.")
COUNTRY_CLAIM = "country_summary"        # an organisation's record that its lines went (the claim of the day)
COUNTRY_EVERY = SUMMARY_EVERY - timedelta(hours=1)    # ... once a day, whichever process's summary says them
PORTAL_READ_LATE = timedelta(hours=1)    # a portal that has not read its setting this long (FX18, N501)
# The upkeep job's start in this process, while it runs its summary (Job._summarise) - the portal's line
# counts the hour from it too (N512). None for a call outside the job (the tests' own).
_started: contextvars.ContextVar[datetime | None] = contextvars.ContextVar("upkeep_started", default=None)


def not_asked(times: int) -> str:
    return (f"The lookup service could not be asked {times} {'time' if times == 1 else 'times'} yesterday - "
            "those sign-ins and signed-in sessions were checked with the registry files only.")


def _portal_late(read_at: datetime | None, saved: datetime, now: datetime) -> bool:
    """Has the organisation's portal not read its setting for PORTAL_READ_LATE
    (FX18, N501, N512)? Counted from its last noted read - none noted: from
    the setting's save - and, in the upkeep job, from the job's own start: a
    portal cannot read while PhishAwareness is down, and right after an
    upgrade nothing is noted yet."""
    since = as_utc(read_at if read_at is not None else saved)
    started = _started.get()
    if started is not None:
        since = max(since, started)
    return now - since >= PORTAL_READ_LATE


def _country_lines(db, now: datetime) -> dict[str, list[str]]:
    """The lines each organisation whose setting is on hears today, by its
    id (in that order): no country data at all on this server (N184); with
    the lookup ticked, that this server has no lookup service (FX22, N439)
    and how often it could not be asked yesterday (N208) - these while this
    server's switch leaves its checks on; and, whatever
    that switch says, that its portal has not read the setting lately (FX18,
    N501): the portal follows the setting as saved, with its own switch
    (N340). An organisation has a portal token when the column holds one -
    never decrypted here: one this server cannot read counts, and stops no
    other organisation's lines."""
    here = country_data.enabled()
    c, t = m.SignInCountries, m.Tenant
    data, missed, lines = not here or country_data.has_data(), None, {}
    token = and_(t.portal_service_token.is_not(None), t.portal_service_token != "")
    for tenant_id, second_source, name, has_token, read_at, saved in db.execute(
            select(c.tenant_id, c.second_source, t.name, token, c.portal_read_at, c.updated_at)
            .join(t, t.id == c.tenant_id).where(c.mode != m.CountryMode.off).order_by(c.tenant_id)):
        said = [] if data else [NO_COUNTRY_DATA]
        if here and second_source:
            if not country_lookup.available():   # ticked, no service here: nothing is asked or counted (FX22)
                said.append(NO_LOOKUP_SERVICE)
            if missed is None:
                missed = country_lookup.state(now=now, db=db).not_asked_yesterday
            if missed:
                said.append(not_asked(missed))
        if has_token and _portal_late(read_at, saved, now):
            said.append(templates.portal_not_read(name, read_at))
        if said:
            lines[tenant_id] = said
    return lines


def _claim_lines(db, tenant_id: str, lines: list[str], now: datetime) -> str | None:
    """The organisation's lines, claimed for the day: under its lock, its
    record of them - unless one was written within COUNTRY_EVERY (another
    process said them). The record's id; None: not this process's to say."""
    lock_roster(db, tenant_id)
    a = m.AuditLog
    if db.execute(select(a.id).where(a.tenant_id == tenant_id, a.action == COUNTRY_CLAIM,
                                     a.created_at > now - COUNTRY_EVERY,
                                     a.created_at <= _latest(now)).limit(1)).first() is not None:
        return None
    claim = str(uuid.uuid4())
    db.add(m.AuditLog(id=claim, tenant_id=tenant_id, actor="upkeep", action=COUNTRY_CLAIM, created_at=now,
                      detail={"no_country_data": NO_COUNTRY_DATA in lines, "lines": len(lines)}))
    return claim


def _organisation_admins(db, tenant_id: str) -> list[str]:
    """Who hears an organisation's lines: its active organisation
    administrators - the active super administrator when it has none."""
    u = m.User
    told = list(db.execute(select(u.email).where(
        u.tenant_id == tenant_id, u.role == m.UserRole.org_admin, u.status == m.UserStatus.active)
        .order_by(u.email)).scalars())
    return told or list(db.execute(select(u.email).where(
        u.role == m.UserRole.super_admin, u.status == m.UserStatus.active).order_by(u.email)).scalars())


def summarise(now: datetime) -> int:
    """Tell each administrator, in ONE email, how much is new on their "To
    review" list (N20) - the list's own audience (admins_to_tell); every entry
    in one summary only. With it - or alone - the lines about the sign-in
    countries check of each organisation they look after (Phase 7b, N344-N346),
    once a day. The claims are committed before the emails go (N127): an
    entry any of its administrators got stays summarised - one refused
    administrator does not make the others get it again; an entry NONE of
    them got goes back, into the next summary - and so do an organisation's
    lines. Each organisation's lines are claimed in a short transaction of
    its own, its lock let go at its commit (the database review's Q2, N519),
    then the entries; a run that fails after some claims puts them back - the
    next run says those lines. A put-back that failed is owed: put back
    first, before any claim is looked for (_pay_back - FX104, N630). How
    many emails went."""
    _pay_back(now)
    e = m.SignInEvent
    seen: dict[str, dict] = {}

    def theirs(admin: str) -> dict:
        return seen.setdefault(admin, {"accounts": set(), "events": set(), "high": 0, "notes": [],
                                       "claims": set()})
    claims: list[str] = []
    try:
        with base.SessionLocal() as db:
            lines_of = _country_lines(db, now)
        # the organisations' locks first, by id, each held for its own claim only - then the entries' claims:
        # one order for every process
        for tenant_id, lines in lines_of.items():
            with base.SessionLocal() as db:
                claim = _claim_lines(db, tenant_id, lines, now)
                admins = _organisation_admins(db, tenant_id) if claim is not None else []
                db.commit()                  # its record - and its lock goes with it (DQ2)
            if claim is not None:
                claims.append(claim)
            for admin in admins:
                told = theirs(admin)
                told["claims"].add(claim)
                told["notes"] += [line for line in lines if line not in told["notes"]]
        with base.SessionLocal() as db:
            for row in db.execute(select(e).where(e.id.in_(_claim_for_summary(db, now)))).scalars():
                account = db.get(m.User, row.user_id)
                for admin in sign_in_watch.admins_to_tell(db, account) if account is not None else ():
                    told = theirs(admin)
                    told["accounts"].add(account.id)
                    told["events"].add(row.id)
                    told["high"] += row.kind in sign_in_watch.HIGH_RISK
            db.commit()                      # the claims first: nothing held while the mail server is asked
    except Exception:                        # deliberate: whatever stopped the run, its lines are not lost
        if claims:
            _unclaim(claims, now, "were not told: the summary stopped before its emails")
        raise
    mails = [(templates.review_summary(to, accounts=len(t["accounts"]), events=len(t["events"]),
                                       high=t["high"], notes=t["notes"]), t["events"], t["claims"])
             for to, t in sorted(seen.items())]
    sent, got, missed, kept, lost = 0, set(), set(), set(), set()
    for mail, events, claims_of in mails:
        if _sent(mail):
            sent += 1
            got |= events
            kept |= claims_of
        else:
            missed |= events
            lost |= claims_of
    if missed - got:
        _put_back(sorted(missed - got), "they go in the next summary", summarised_at=None)
    if lost - kept:
        _unclaim(sorted(lost - kept), now)
    return sent


# A claim on an organisation's lines whose put-back failed - the database busy or failing as the run was - is
# OWED, in this process: the next summary puts it back first, so it says those lines then, not a day later
# (FX104, the re-review's RS2-1, N630). A process that stops meanwhile leaves the claim: its day goes by.
OWED_MAX = BATCH                         # claims owed at most - past it the oldest is let go (its day passes)
PUT_BACK = "the sign-in countries put-back"     # its failures' key: said at once, then about once a day
_owed: dict[str, None] = {}              # the claims owed, oldest first
_owed_lock = threading.Lock()


def _unclaim(claims: list[str], now: datetime, why: str = "reached no administrator") -> None:
    """The country lines of these organisations were not told (`why`): their
    records go, in a short write of its own, so the next summary says them
    (N346). Should that fail, they are owed (_owe): the next summary puts
    them back first (_pay_back); the failure is said at once, then about
    once a day while it lasts (_failed)."""
    try:
        with base.SessionLocal() as db:
            db.execute(delete(m.AuditLog).where(m.AuditLog.id.in_(claims)))
            db.commit()
    except SQLAlchemyError as exc:
        _owe(claims)
        _failed(_putting_back(len(claims)), now, _database(exc)[1], key=PUT_BACK)
        return
    log.warning("upkeep: the sign-in countries lines of %d organisation(s) %s - the next summary says them",
                len(claims), why)


def _putting_back(organisations: int) -> str:
    return f"putting back the sign-in countries lines of {organisations} organisation(s) that were not told"


def _owe(claims: list[str]) -> None:
    """These claims' put-back failed: kept, oldest first, at most OWED_MAX."""
    with _owed_lock:
        for claim in claims:
            while len(_owed) >= OWED_MAX:
                del _owed[next(iter(_owed))]
            _owed[claim] = None


def _owing() -> bool:
    """Is a put-back owed? Then the summary stays due: the next run pays it
    back first and says those lines (FX128, N638)."""
    with _owed_lock:
        return bool(_owed)


def _pay_back(now: datetime) -> None:
    """The put-backs owed (_owe), made before this summary looks for any
    claim - so it says those organisations' lines as any others' (FX104,
    N630). Failing again: still owed, said about once a day (_failed); gone
    through: said, and its next failure is news at once."""
    with _owed_lock:
        owed = list(_owed)
    if not owed:
        return
    try:
        with base.SessionLocal() as db:
            db.execute(delete(m.AuditLog).where(m.AuditLog.id.in_(owed)))
            db.commit()
    except SQLAlchemyError as exc:
        _failed(_putting_back(len(owed)), now, _database(exc)[1], key=PUT_BACK)
        return
    with _owed_lock:
        for claim in owed:
            _owed.pop(claim, None)
    _worked(PUT_BACK)
    log.warning("upkeep: the sign-in countries lines of %d organisation(s) that were not told are put back - "
                "this summary says them", len(owed))


def _sent(mail) -> bool:
    """Send `mail` now, in the upkeep thread - not through the queue: what it
    tells counts as told only once it is sent (N127). False, logged, when it
    was not (refused, no mail server set up, anything else)."""
    try:
        mailer.send(mail)
    except Exception as exc:       # deliberate: whatever stopped it, its claim is put back - the log says why
        log.warning("upkeep: an email (%s) to %s was not sent: %s: %s", mail.subject, mailer.mask(mail.to),
                    type(exc).__name__, exc)
        return False
    return True


def _put_back(ids: list[str], then: str, *, given_up: bool = False, **values) -> None:
    """The email of the sign-in events `ids` was not sent: their claim is put
    back (`values`) in a short write of its own, after the send - logged as
    an error when they are `given_up` (N131). Should that write fail too, they
    stay as claimed - the log names them."""
    e = m.SignInEvent
    try:
        with base.SessionLocal() as db:
            db.execute(update(e).where(e.id.in_(ids)).values(**values)
                       .execution_options(synchronize_session=False))
            db.commit()
    except SQLAlchemyError as exc:
        log.error("upkeep: sign-in events %s stay as claimed though their email was not sent - putting them "
                  "back failed (%s)", ", ".join(ids), _database(exc)[1])
        return
    said = log.error if given_up else log.warning
    said("upkeep: sign-in events %s were not told - %s", ", ".join(ids), then)


# --- a step that fails: logged about once a day (the portal's N85 rule, review PY3) -----------
_log_lock = threading.Lock()
_failures: dict[str, list] = {}          # the step that failed -> [when it was last logged, how many since]


def _failed(what: str, now: datetime, name: str, error: Exception | None = None,
            key: str | None = None, then: str = "the next run tries again") -> None:
    """Log that the step `what` failed (`name`: what failed) - with the
    traceback of `error` when given - at most once a FAILURE_LOG_EVERY per
    `key` (the step's name unless said), saying how many such failures were
    left out since its last line: one that comes back at every run would be
    logged every EVERY. `then`: when it is tried again (Phase 9b: an
    organisation's nightly recompute is tried again an hour later)."""
    key = key or what
    with _log_lock:
        seen = _failures.get(key)
        if seen is not None and now - seen[0] < FAILURE_LOG_EVERY and seen[0] <= now + AHEAD:
            seen[1] += 1
            return
        left_out = seen[1] if seen is not None else 0
        _failures[key] = [now, 0]
    more = f" - {left_out} more such failures since the last such line" if left_out else ""
    log.error("upkeep: %s failed (%s) - %s%s", what, name, then, more, exc_info=error)


def _worked(what: str) -> None:
    """The step `what` went through: its next failure is news at once - of
    every kind kept under it (`what:...`, FX34)."""
    with _log_lock:
        for key in [key for key in _failures if key == what or key.startswith(what + ":")]:
            del _failures[key]


BUSY = ("SQLITE_BUSY", "SQLITE_LOCKED")  # SQLite's names (and extended ones) for a database held elsewhere
BUSY_SQLSTATE = ("40", "55P03")          # Postgres: class 40 (serialization, deadlock); lock not available


def _database(exc: Exception) -> tuple[bool, str]:
    """(is it busy, its name for the log) - a database error as SQLAlchemy
    raises it (FX34, N132 - the portal's FX28 rule, and Postgres's). Busy only
    when the database says so: SQLite's SQLITE_BUSY / SQLITE_LOCKED or one of
    their extended codes; Postgres's SQLSTATE class 40 or 55P03 - the next run
    tries again. Any other is named - as SQLite names it, or by the driver
    error's class and SQLSTATE (`DiskFull 53100`; a lost connection has no
    SQLSTATE: `OperationalError`): the name holds no SQL or parameters, the
    error's text does. Neither (another driver, a fake): an OperationalError
    is busy, as before, and is named by its type."""
    orig = getattr(exc, "orig", None)
    name = getattr(orig, "sqlite_errorname", None)
    if name:
        return name.startswith(BUSY), name
    if hasattr(orig, "pgcode"):              # psycopg2
        code = orig.pgcode
        named = f"{type(orig).__name__} {code}" if code else type(orig).__name__
        return bool(code) and code.startswith(BUSY_SQLSTATE), named
    return isinstance(exc, OperationalError), type(exc).__name__


def _named_by_database(exc: Exception) -> bool:
    """Is it an error the database itself named (FR1, N132)? SQLite's
    `sqlite_errorname` or psycopg2's SQLSTATE on the driver's error - or an
    OperationalError, as before (busy when the database says so; another
    driver's, or one without a name, by its type). A driver error the
    database did not name - sqlite3's ProgrammingError for a value it cannot
    bind, a wrong number of bindings, a closed database; an InterfaceError -
    is a bug in our own code: it is not."""
    if not isinstance(exc, DBAPIError):
        return False
    orig = exc.orig
    return (isinstance(exc, OperationalError) or bool(getattr(orig, "sqlite_errorname", None))
            or bool(getattr(orig, "pgcode", None)))


def _step(what: str, busy: str, run, now: datetime):
    """One step of a run - what it returned, None when it raised; the run goes
    on either way (review PY3). A busy database passes: logged as `busy`, with
    its name - the next run tries again. Anything else would come back at every
    run: logged within the once-a-day rule - an error the database named (a
    read-only database, a full disk, a constraint: not only an
    OperationalError - RS1; see _named_by_database, FR1) as an error naming
    it, keyed by the step and that name, without its text or traceback, which
    hold the SQL (FX34); anything else - a driver error the database did not
    name included - with its traceback, keyed by the step (the bound values
    stay hidden outside development: hide_parameters)."""
    try:
        done = run(now)
    except Exception as exc:       # deliberate: one step's failure must not skip the rest of the run
        if _named_by_database(exc):
            held, name = _database(exc)
            if held:
                log.warning("upkeep: " + busy, name)
            else:
                _failed(what, now, name, key=f"{what}:{name}")
        else:
            _failed(what, now, type(exc).__name__, error=exc)
        return None
    _worked(what)
    return done


# --- the -wal emptied (Phase 7b's Gate 2, B1b - N653) --------------------------------------
def checkpoint(now: datetime) -> bool | None:
    """`PRAGMA wal_checkpoint(TRUNCATE)` on the app's engine when it is SQLite
    in WAL mode: the pages of every delete committed so far - zeros where the
    rows were (secure_delete, B1) - go into the database file, and the -wal,
    whose earlier frames still held those rows, is cut to nothing. True when it
    finished; False when another connection kept it from finishing - a reader
    holding an old snapshot, a writer: SQLite says so in its answer row and
    raises nothing (measured) - having copied what it could; None when there
    is no -wal: another database (Postgres - nothing is asked) or another
    journal mode (an in-memory database). It waits at most CHECKPOINT_WAIT_MS
    for the database (then the connection has its own wait again) and holds
    the write lock while it copies the -wal into the file - that copy is not
    bounded by the wait. `now`: as every step's."""
    engine = base.engine
    if engine.dialect.name != "sqlite":
        return None
    with engine.connect() as conn:
        if conn.exec_driver_sql("PRAGMA journal_mode").scalar() != "wal":
            return None
        restore = base.short_lock_wait(conn, CHECKPOINT_WAIT_MS)
        try:
            busy = conn.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)").one()[0]
        finally:
            restore()
    return busy == 0


# --- the nightly recompute (Phase 9b - the user's answer 7; N2922-N2925) ---------------------------
NIGHTLY = "nightly_recompute"            # an organisation's audit row of its night's recompute: the claim
NIGHTLY_AT = time(2, 0)                  # NIGHTLY_RECOMPUTE_AT's default: 02:00 on the server's clock
# An organisation whose recompute failed is tried again this long after (N2962) - not at the next run: a
# large organisation is read and scored for seconds (8 s for 11,670 people, measured) and written for
# more, and one that keeps failing would be every 5 minutes; nor only the next night, a day late.
NIGHTLY_AGAIN, NIGHTLY_AGAIN_SAID = timedelta(hours=1), "an hour"
_CLOCK = re.compile(r"([01]?\d|2[0-3]):([0-5]\d)")      # HH:MM on a 24-hour clock - the hour's 0 may go


def nightly_at() -> time:
    """NIGHTLY_RECOMPUTE_AT as a time of day (N2924); empty: the default.
    Anything but HH:MM on a 24-hour clock is said - a WARNING naming it -
    and the default used, as service._agg does for HRS_AGGREGATION."""
    value = (settings.NIGHTLY_RECOMPUTE_AT or "").strip()
    if not value:
        return NIGHTLY_AT
    clock = _CLOCK.fullmatch(value)
    if clock is None:
        log.warning("upkeep: NIGHTLY_RECOMPUTE_AT=%r is not a time of day as HH:MM (24-hour); using %s",
                    settings.NIGHTLY_RECOMPUTE_AT, NIGHTLY_AT.strftime("%H:%M"))
        return NIGHTLY_AT
    return time(int(clock.group(1)), int(clock.group(2)))


def night_boundary(now: datetime, at: time, zone: tzinfo | None = None) -> datetime:
    """The night's boundary at `now` (N2922): the latest moment at or before
    `now` at which the clock of `zone` read `at` - in UTC. No zone: the
    server's local time as the operating system keeps it, its summer time
    included - what the job runs on (the tests give zones of their own). A
    time the clock skips that day (summer time begins) is read on the
    offset before the change - the moment the clock jumps; one it reads
    twice (summer time ends), the first time."""
    now = as_utc(now)
    day = now.astimezone(zone).date()
    moment = datetime.combine(day, at, tzinfo=zone).astimezone(timezone.utc)
    if moment > now:                     # not yet that day on that clock: the day before's
        moment = datetime.combine(day - timedelta(days=1), at, tzinfo=zone).astimezone(timezone.utc)
    return moment


def _organisations() -> list[str]:
    """Every organisation's id, in one order: by id - the ids only, so no
    secret column is read (FX60)."""
    with base.SessionLocal() as db:
        return list(db.execute(select(m.Tenant.id).order_by(m.Tenant.id)).scalars())


def _recomputed(db, tenant_id: str, night: datetime, now: datetime) -> bool:
    """Are the organisation's scores of the night stored - its audit row of
    a nightly recompute written at or after the night's boundary, and not in
    the future?"""
    a = m.AuditLog
    return db.execute(select(a.id).where(a.tenant_id == tenant_id, a.action == NIGHTLY,
                                         a.created_at >= night,
                                         a.created_at <= _latest(now)).limit(1)).first() is not None


def recompute_organisation(tenant_id: str, night: datetime, now: datetime) -> bool:
    """The organisation's scores recomputed as of `now`, as Recompute stores
    them (score_tenant_from_db's read and scoring, persist_scores), with its
    audit row of the night (N2923). One whose row of the night is there is
    not scored at all. Else the scores are worked out first - a read, no
    lock, no connection held while they are computed; then, under the
    organisation's lock (lock_roster), the claim: should another
    process have written the row meanwhile, nothing is written; else
    persist_scores adds the row (night_row), deletes the old scores, inserts
    the new and commits the whole transaction - the row is there only if the
    new scores are, and a write that fails leaves the old ones (L7). True
    when this process stored them.
    Scores read after its read - by a Recompute or the portal's floor write,
    which write no row of the night - are newer than these (N3002, the reviews'
    P2 / M2): they stay, and the row alone is written, saying so, as the
    night's claim; False, as this process stored no score. Read after its read:
    stamped later than the moment just before it (persist_scores' read-moment
    rule, N3080 - every writer stamps its rows with its own read's moment,
    models._now): each of the read's queries reads what is committed when it
    runs, so a store whose read began after that moment may hold what part of
    it did not see; one that read before it is older, whenever it was written
    - even during this one's scoring (the second review's S1). Another host's
    store counts by that host's clock."""
    began = monotonic()
    with base.SessionLocal() as db:
        if _recomputed(db, tenant_id, night, now):   # another process's - or this one's before a restart
            return False
        read = m._now()                              # just before the read: its rows' stamp (N3080)
        inputs = load_tenant_inputs(db, tenant_id)
    employee_scores, campaign_scores = inputs.score(now)
    scoring = monotonic() - began
    writing = monotonic()

    def night_row(newer: datetime | None) -> m.AuditLog:
        """The organisation's row of the night - its claim - saying what the store did (N3032)."""
        did = ({"employees_scored": len(employee_scores), "campaign_scores": len(campaign_scores)}
               if newer is None else {"left": NEWER_STORED, "newer_scores_at": newer.isoformat()})
        return m.AuditLog(tenant_id=tenant_id, actor="upkeep", action=NIGHTLY, created_at=now,
                          detail={**did, "scoring_seconds": round(scoring, 1)})

    with base.SessionLocal() as db:
        lock_roster(db, tenant_id)
        if _recomputed(db, tenant_id, night, now):   # stored meanwhile: the session's close rolls back
            return False
        newer = persist_scores(db, tenant_id, employee_scores, campaign_scores, read_at=read,
                               record=night_row)
    if newer is not None:                            # theirs stay: the claim alone, saying why
        log.info("upkeep: the nightly recompute left the scores of organisation %s as they were - newer ones "
                 "were stored after its read (their events read at %s): a Recompute or the portal's floor "
                 "write", tenant_id, newer.isoformat())
        return False
    log.info("upkeep: the nightly recompute stored the scores of organisation %s: %d people, %d campaign "
             "scores - %.1f s to score, %.1f s to write (its wait for the database included)", tenant_id,
             len(employee_scores), len(campaign_scores), scoring, monotonic() - writing)
    return True


def _nightly_of(tenant_id: str) -> str:
    """An organisation's part of the step, as its failures are said and
    kept (_failed) - under a key of its own: not one of the step's own ("the
    nightly recompute:..."), which every run of the step that goes through
    clears (_worked)."""
    return f"the nightly recompute of organisation {tenant_id}"


def _nightly_failed(tenant_id: str, exc: Exception, now: datetime) -> None:
    """An organisation's recompute failed: said as a step's failure is
    (_step), keyed by the organisation - a busy database a WARNING each
    time; another error the database named an ERROR naming it, without its
    text; anything else an ERROR with its traceback - both at most once a
    FAILURE_LOG_EVERY."""
    what, then = _nightly_of(tenant_id), f"it is tried again in {NIGHTLY_AGAIN_SAID}"
    if _named_by_database(exc):
        held, name = _database(exc)
        if held:
            log.warning("upkeep: %s waits - the database was busy (%s); %s", what, name, then)
        else:
            _failed(what, now, name, key=f"{what}:{name}", then=then)
    else:
        _failed(what, now, type(exc).__name__, error=exc, then=then)


# --- one process's job -----------------------------------------------------------------
@dataclass
class Job:
    """What one process's upkeep remembers between runs."""
    started: datetime = field(default_factory=_now)
    cleaned: datetime | None = None
    summarised: datetime | None = None
    wal_emptied: datetime | None = None      # B1b: when this job's checkpoint last emptied the -wal
    wal_said: datetime | None = None         # ... when it last said that no run could, for WAL_STUCK
    # Phase 9b, the nightly recompute (N2922-N2925):
    zone: tzinfo | None = None               # the clock its time is read on - None: the server's local time
    at: time | None = None                   # NIGHTLY_RECOMPUTE_AT, read at its first run (said once if bad)
    night: datetime | None = None            # the night (its boundary) this job has gone through
    night_again: dict[str, datetime] = field(default_factory=dict)   # an organisation that failed: next try

    def _due(self, last: datetime | None, every: timedelta) -> datetime:
        return self.started + FIRST_DAILY if last is None else last + every

    def _clock_put_back(self, now: datetime) -> None:
        """A time this job remembers that lies in the future was kept while the
        server's clock was ahead: it is forgotten (N3784) - else its daily steps
        and its lines wait until the clock is there again. A job started then
        starts now: its first minute is counted anew."""
        if self.started > now + AHEAD:
            self.started = now
        for name in ("cleaned", "summarised", "wal_emptied", "wal_said"):
            kept = getattr(self, name)
            if kept is not None and kept > now + AHEAD:
                setattr(self, name, None)

    def run_once(self, now: datetime | None = None) -> None:
        now = now or _now()
        self._clock_put_back(now)
        _step("the wrong passwords' write", "the wrong passwords noted wait for the next run - the database "
              "was busy (%s)", wrong_passwords.write, now)
        _step("the delayed sign-in emails", "the delayed sign-in emails wait for the next run - the database "
              "was busy (%s)", deliver, now)
        if now >= self._due(self.cleaned, CLEANUP_EVERY):
            done = _step("the 90-day cleanup", "the 90-day cleanup did not finish - the database was busy "
                         "(%s); the next run tries again", cleanup, now)
            if done is not None:
                self.cleaned = now
                if any(done.values()):
                    log.info("upkeep: the 90-day cleanup deleted %s", done)
        _step("the country data", "the country data waits for the next run - the database was busy (%s)",
              country_data.upkeep_step, now)
        if now >= self._due(self.summarised, SUMMARY_EVERY):
            # done when its step went through AND no put-back is owed - else due again at the next run
            if _step("the administrators' summary", "the administrators' summary waits for the next run - "
                     "the database was busy (%s)", self._summarise, now) is not None and not _owing():
                self.summarised = now
        # Phase 9b (N2922-N2925): after the others, none of which waits for its long write - and before the
        # checkpoint, which empties what that write leaves in the -wal
        _step("the nightly recompute", "the nightly recompute waits for the next run - the database was busy "
              "(%s)", self._nightly, now)
        # last: what this run deleted reaches the database file too (B1b, N653)
        _step("the -wal's checkpoint", "the -wal waits for the next run - the database was busy (%s)",
              self._checkpoint, now)

    def _checkpoint(self, now: datetime) -> bool | None:
        """checkpoint(now). A run it could not finish says nothing - the next
        run tries again; a -wal no run could empty for WAL_STUCK is said, as a
        WARNING, then once a WAL_STUCK while that lasts."""
        done = checkpoint(now)
        if done:
            self.wal_emptied = now
        elif done is False:
            since = self.wal_emptied or self.started
            if now - since >= WAL_STUCK and (self.wal_said is None or now - self.wal_said >= WAL_STUCK):
                self.wal_said = now
                log.warning("upkeep: the -wal could not be emptied since %s - another connection kept "
                            "it from finishing at every run (a reader holding an old snapshot: a database "
                            "viewer left open?); rows deleted since can stand in it until it is - the next "
                            "run tries again", since.isoformat())
        return done

    def _summarise(self, now: datetime) -> int:
        """summarise(now), knowing when this job started (N512)."""
        began = _started.set(self.started)
        try:
            return summarise(now)
        finally:
            _started.reset(began)

    def _nightly(self, now: datetime) -> int | None:
        """The nightly recompute's part of a run (N2922-N2925): once the
        night's boundary has come - NIGHTLY_RECOMPUTE_AT on the job's clock -
        every organisation, in the order of their ids, each on its own
        (recompute_organisation: one whose scores of the night are stored is
        not scored); then, until the next night, only the ones that failed,
        each NIGHTLY_AGAIN after its failure - nothing else is asked of the
        database. Nothing in the job's first FIRST_DAILY, as the cleanup and
        the summary (N3003, the reviews' M4 / P3): a process's first run is a
        new night for it, and the thread runs at once - a server that was off
        at the clock time would write every organisation's scores the moment
        it starts; its catch-up is the first run after that minute (the
        second, EVERY after the start: nothing else wakes the job). A night
        that comes while the job runs is not held back. How many
        organisations this run stored; None while NIGHTLY_RECOMPUTE is off."""
        if not settings.NIGHTLY_RECOMPUTE:
            return None
        if self.at is None:
            self.at = nightly_at()
        if now < self.started + FIRST_DAILY:     # the start's first minute (N3003): not even a listing
            return 0
        night = night_boundary(now, self.at, self.zone)
        if night != self.night:              # a new night - or this process's first run of one
            todo = _organisations()          # failing, the step fails: the next run lists them again
            self.night, self.night_again = night, {}
        else:
            todo = sorted(tid for tid, again in self.night_again.items() if again <= now)
        stored = 0
        for tenant_id in todo:
            try:
                stored += recompute_organisation(tenant_id, night, now)
            except Exception as exc:     # deliberate: one organisation's failure must not stop the others
                self.night_again[tenant_id] = now + NIGHTLY_AGAIN
                _nightly_failed(tenant_id, exc, now)
            else:
                self.night_again.pop(tenant_id, None)
                _worked(_nightly_of(tenant_id))
        return stored


# --- the thread ----------------------------------------------------------------------------
_lock = threading.Lock()
_thread: threading.Thread | None = None
_stop, _wake, _ran = threading.Event(), threading.Event(), threading.Event()


def _loop(job: Job) -> None:
    while not _stop.is_set():
        try:
            job.run_once()
        except Exception:        # deliberate: one failed run must not end the job - the log says why
            log.exception("upkeep: a run failed")
        _ran.set()
        _wake.wait(EVERY.total_seconds())
        _wake.clear()


def start() -> None:
    """Start the thread (once) - unless the UPKEEP setting is off. A switch
    set to a value that is neither on nor off - taken as on - is said as it
    starts: one WARNING each (N3004)."""
    global _thread
    if not settings.UPKEEP:
        return
    with _lock:
        if _thread is not None and _thread.is_alive():
            return
        for name, value in settings.SWITCHES_NOT_KNOWN.items():
            log.warning("upkeep: %s=%r is neither on nor off - it is taken as on (0, false, no or off turns "
                        "it off)", name, value)
        _stop.clear()
        _wake.clear()
        _ran.clear()
        _thread = threading.Thread(target=_loop, args=(Job(),), name="upkeep", daemon=True)
        _thread.start()


def wake() -> None:
    """Run now rather than at the next EVERY."""
    _wake.set()


def running() -> bool:
    return _thread is not None and _thread.is_alive()


def wait_for_a_run(timeout: float) -> bool:
    """Did a run finish (since the start) within `timeout` seconds? For tests."""
    return _ran.wait(timeout)


def stop(timeout: float = 5) -> None:
    """Stop the thread, waiting up to `timeout` seconds for a run to finish."""
    global _thread
    with _lock:
        thread, _thread = _thread, None
    if thread is not None:
        _stop.set()
        _wake.set()
        thread.join(timeout)
