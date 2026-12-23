"""The portal's upkeep job (Phase 7a, N15) - the backend's app/accounts/upkeep.py,
for the portal: one daemon thread ("portal-upkeep") that wakes every EVERY - or
at once when woken - and runs Job.run_once(now). Tests call run_once with their
own clock; the PORTAL_UPKEEP setting keeps the thread from starting (the tests
turn it off). Each step stands on its own (review PY3): a busy database is
logged and the next run tries again; anything else a step raises is logged
with its traceback - at most once a FAILURE_LOG_EVERY - and the run goes on to
the next step. A failed run is logged and the next one comes.

* Every run tells an organisation's administrators, through PhishAwareness, of
  an employee's high-risk sign-in events (tell_administrators - the outbox of
  N12). The portal does not know who an organisation's administrators are -
  PhishAwareness does, and words the email (its POST .../portal/security-alerts).
  A high-risk event (app/accounts/sign_in_watch.py) therefore waits on its row:
  `admins_after` (due since) until `admins_told_at` (PhishAwareness took it -
  or said the employee is not on its roster). While that fails - PhishAwareness
  away or refusing an alert, no service token (or one this server cannot
  read), a busy database - the log
  says so at most once a FAILURE_LOG_EVERY per kind of failure (a run
  every five minutes would say it 288 times a day), with how many it left out;
  once it works again, the next failure is news at once.
* The wrong passwords noted since the last run (accounts/wrong_passwords.write,
  Q5), at every run, first: one row per employee and minute; heavy guessing
  goes on the administrators' review list. A busy database keeps them.
* The delayed emails (deliver), at every run, next: the sign-in watch's
  events that came due (sign_in_watch.DELAY after a sign-in stopped part-way -
  N7 - or a session paused on a new network - N19) - each claimed by an UPDATE
  first, so of several processes exactly one tells it; what still_news says
  is old news is dropped; the rest goes to the employee as ONE email - at most
  one per sign_in_watch.DELAYED_EVERY: what comes due within that time waits
  for the next one and is told with it. A busy database: the next run. The
  email is sent here, once the claim is committed - told only once it is sent
  (N127): one the mail server refuses (or none set up) puts its claim back,
  and the events are due again as long after as they have waited (5 minutes
  to an hour) - given up once a day old, an unfinished one still listed (N131).
* The country data (Phase 7b, app/countries/refresh.py), at every run: the
  saved table read when another writer changed it; once a day - an hour later
  after a failure - the registries' file checked and, when it changed,
  downloaded in a thread of its own.
* The organisation's trusted countries (Phase 7b, N194: read_sign_in_countries),
  at every run: PhishAwareness's setting read and kept in the settings row
  (app/accounts/trusted_countries.py) - a change made in the console reaches
  the portal within one run. No database connection is held while it is asked.
  PhishAwareness away, refusing or answering something else: the copy read last
  stays (never read: Off). A 404 in PhishAwareness's own words (one older than
  the setting, or no such organisation): the copy read last stays until that
  has lasted SETTING_GONE_AFTER (a day), then Off - said with since when (S5,
  N426); any other 404 is a failure like the others. Said at once, then about
  once a day while it lasts.
* The administrators' daily summary (Phase 7b, N200; summarise), once every
  SUMMARY_EVERY - the first FIRST_SUMMARY after the start: how many entries
  are new on the Activity page (each CLAIMED by an UPDATE of its
  summarised_at: of several processes one tells it), how many are high risk,
  about how many employees - and, while the organisation's check is on, the
  portal's own lines (no country data here; its lookup's misses yesterday) -
  go to PhishAwareness, which words ONE email to each of the organisation's
  administrators (the portal does not know them - N83). The claims are
  committed before PhishAwareness is asked; not told - an outage, an older
  PhishAwareness (404), nobody reached, another process said today's - they
  go back, and the next day's summary counts them; a failure is said at
  once, then about once a day. Nothing to say: no call.
* The 90-day cleanup (cleanup), once every CLEANUP_EVERY - the first
  FIRST_CLEANUP after the start: the employees' sign-in events and devices
  older than KEEP, sessions of both kinds that ended more than KEEP ago (their
  networks go with them - the foreign key's cascade), account links used,
  revoked or expired more than KEEP ago; "Allow until" allowances KEEP after
  they ended - removed or run out (Phase 7b, N198) - while an Activity entry
  an allowance is active on stays as long as it is (its Remove is there, N214,
  N336); the lookup service's remembered
  answers older than NETWORK_KEEP and its days' counts older than KEEP (Phase
  7b, app/countries/lookup.py). Nothing else - never the audit log,
  the two-step tables, the accounts or any other record. In batches of
  CLEANUP_BATCH rows, each its own short transaction; a busy database is logged
  and the next run tries again: the cleanup counts as done only when every
  batch went through.
"""
from __future__ import annotations

import logging
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.exc import DBAPIError, OperationalError, SQLAlchemyError

from app import models as m
from app import pa_client as pa
from app import sessions
from app.accounts import sign_in_watch, trusted_countries, wrong_passwords
from app.config import settings
from app.countries import lookup as country_lookup
from app.countries import refresh as country_data
from app.crypto import CryptoError
from app.db import SessionLocal
from app.mail import mailer
from app.timeutil import AHEAD, as_utc

log = logging.getLogger(__name__)

EVERY = timedelta(minutes=5)           # the job's runs
BATCH = 50                             # events given to PhishAwareness per run
CLAIM_FOR = timedelta(minutes=5)       # a claimed event is due again after this (a failure, a run that died)
REFUSED = 422                          # PhishAwareness refused that one alert (it answered) ...
NOT_ON_ROSTER = "not_on_roster"        # ... and only this code is final: no active employee with that address
FAILURE_LOG_EVERY = timedelta(days=1)  # the same failure, logged at most this often
UNREADABLE = ("a service token this server cannot read (PORTAL_ENCRYPTION_KEY may have changed since it "
              "was saved)")
KEEP = timedelta(days=90)              # sign-in records older than this go (N47)
NETWORK_KEEP = timedelta(days=7)       # the lookup service's remembered answers (Phase 7b, N204)
CLEANUP_BATCH = 500
CLEANUP_EVERY = timedelta(days=1)
FIRST_CLEANUP = timedelta(minutes=1)   # the first cleanup: this long after the start
SUMMARY_EVERY = timedelta(days=1)      # the administrators' daily summary (Phase 7b, N200)
SETTING_GONE_AFTER = timedelta(days=1)  # PhishAwareness's own 404 for the setting this long: Off (S5, N426)
# a 404 in PhishAwareness's own words: FastAPI's for a path it does not have (one older than the
# setting) and require_portal_token's for no such organisation - a proxy's page is no such answer
SETTING_GONE = ("Not Found", "tenant not found")
FIRST_SUMMARY = timedelta(minutes=1)   # ... the first: this long after the start
SUMMARY_MAX = 100_000                  # entries in one summary: PhishAwareness takes no more
NOT_ASKED_MAX = 10 * SUMMARY_MAX       # the lookup's misses in one: PhishAwareness takes no more (P5, N429)


def _now() -> datetime:
    return sessions._now()


# --- a failure that comes back at every run: logged about once a day ------------------------
_log_lock = threading.Lock()
_failures: dict[str, list] = {}        # what failed -> [when it was last logged, how many since]


def _failed(what: str, now: datetime, message: str, *args, error: Exception | None = None,
            level: int | None = None) -> None:
    """Log a failure that would otherwise be logged at every run: the same
    one (`what`) at most once a FAILURE_LOG_EVERY, with how many such failures
    were left out since its last line. With an `error`: as an error, with its
    traceback (a step of the run that raised it - review PY3); `level` says
    another (a database error, without its text - review SF3)."""
    with _log_lock:
        seen = _failures.get(what)
        if seen is not None and now - seen[0] < FAILURE_LOG_EVERY and seen[0] <= now + AHEAD:
            seen[1] += 1
            return
        left_out = seen[1] if seen is not None else 0
        _failures[what] = [now, 0]
    if left_out:
        message, args = message + " - %d more such failures since the last such line", (*args, left_out)
    log.log(level or (logging.WARNING if error is None else logging.ERROR), message, *args, exc_info=error)


def _worked(what: str) -> None:
    """`what` works again: its next failure is news at once - of every kind
    kept under it (`what:...` - review SF3)."""
    with _log_lock:
        for key in [key for key in _failures if key == what or key.startswith(what + ":")]:
            del _failures[key]


BUSY = ("SQLITE_BUSY", "SQLITE_LOCKED")  # SQLite's names (and extended ones) for a database held elsewhere


def _database(exc: Exception) -> tuple[bool, str]:
    """(is it busy, its name for the log) - a database error as SQLAlchemy
    raises it (review SF3). Busy only when SQLite says so: SQLITE_BUSY or
    SQLITE_LOCKED, or one of their extended codes - the next run tries again.
    Any other SQLite error (a read-only database, a full disk) is named as
    SQLite names it: the name holds no SQL or parameters, the error's text
    does. Without SQLite's name (another driver): an OperationalError is busy,
    as before, and is named by its type."""
    name = getattr(getattr(exc, "orig", None), "sqlite_errorname", None)
    if name:
        return name.startswith(BUSY), name
    return isinstance(exc, OperationalError), type(exc).__name__


def _named_by_database(exc: Exception) -> bool:
    """Is it an error the database itself named (FR1, N132 / N86)? SQLite's
    `sqlite_errorname` on the driver's error - or an OperationalError, as
    before (busy when SQLite says so; another driver's, or one without a
    name, by its type). A driver error SQLite did not name - sqlite3's
    ProgrammingError for a value it cannot bind, a wrong number of bindings,
    a closed database; an InterfaceError - is a bug in our own code: it is
    not."""
    if not isinstance(exc, DBAPIError):
        return False
    return isinstance(exc, OperationalError) or bool(getattr(exc.orig, "sqlite_errorname", None))


def clear() -> None:
    """Forget the failures logged (the tests: one test's are not another's)."""
    with _log_lock:
        _failures.clear()


# --- the administrators' alerts (N12) ---------------------------------------------------------
def tell_administrators(now: datetime | None = None) -> int:
    """Give PhishAwareness the high-risk events that wait for the
    administrators (N12): the oldest first, at most BATCH a run. Each is
    CLAIMED first - its admins_after moves CLAIM_FOR ahead, by an UPDATE only
    one process can win - and the claims are committed BEFORE PhishAwareness
    is asked: no database connection is held during the call. "sent" or
    "throttled": done (admins_told_at) - a country kind throttled by its day
    budget is told to nobody, so its `admins` mark is taken back (FX2,
    N423); 422 with the code "not_on_roster" -
    the employee is not on the roster: done too, it never will be; another
    422 - PhishAwareness refused that alert for something else (its clock,
    a value or a kind it does not take - review PY1): due again after it has
    waited as long again (at most an hour), given up a day after it happened
    (_refused - Phase 7b, item 6), and the run goes on with the next one (it
    answered); anything else
    (no answer, an error, a PhishAwareness older than the endpoint): due
    again once its claim runs out, and this run stops - one failure says
    enough. Without a service token - or with one this server cannot read -
    nothing is claimed. Returns how many are done; never raises (the next run
    tries again)."""
    now = now or _now()
    try:
        conn, claimed, stuck = _claim(now)
    except SQLAlchemyError as exc:
        busy, name = _database(exc)              # kept by its name: another one is news at once
        _failed("database:" + name, now, "administrators' alerts: the database %s (%s) - the next run tries "
                "again", "is busy" if busy else "failed", name)
        return 0
    _worked("database")
    if conn is not None and conn.token and conn.tenant_id:
        _worked("no_token")
    elif stuck:
        _failed("no_token", now, "administrators' alerts: %d wait, but the PhishAwareness connection has %s",
                stuck, "no service token or organisation" if conn is not None else UNREADABLE)
    done = 0
    for event_id, kind, email, family, network, at, detail in claimed:
        untold = False
        try:
            status, why = pa.security_alert(conn, kind=kind, email=email, browser=family, network=network,
                                            at=at, **_where_of(kind, detail))
            # stopped by its day budget: no administrator heard of it - only a country kind carries the
            # `admins` mark that _told then takes back (FX2, N423 (c))
            untold = status == "throttled" and why == pa.DAY_BUDGET
        except pa.PAError as exc:
            if exc.status != REFUSED:            # kept by its kind and status: another one is news at once
                _failed(f"unreachable:{exc.kind}:{exc.status}", now, "administrators' alerts: PhishAwareness "
                                                                     "could not be told (%s) - "
                                            "they are tried again in a few minutes", pa.describe(exc))
                break
            if exc.code != NOT_ON_ROSTER:        # this one waits - were the run to stop, the oldest refused
                _worked("unreachable")           # one would hold back every alert behind it
                _refused(event_id, kind, at, now, exc)
                continue
            log.warning("administrators' alert %s (%s) given up: PhishAwareness has no active "
                        "employee with that address on the roster", event_id, kind)
        _worked("unreachable")
        done += _told(event_id, now, untold=untold)
    return done


def _refused(event_id: str, kind: str, at: datetime, now: datetime, exc: pa.PAError) -> None:
    """PhishAwareness refused the alert of `event_id` - a 422 that is not "not
    on the roster": its clock, or a value or a kind it does not take (an
    older PhishAwareness - Phase 7b, step 7 item 6). As 7a's refused emails
    (N131): it waits as long as it has waited since it happened - at least
    one run, at most DELAYED_EVERY - and one DELAYED_GIVE_UP old is given up:
    never due again, the administrators not told (admins_told_at stays
    empty), still on the Activity list; logged as an error, naming it.
    Written in a short transaction of its own, after the call, while it is
    still this run's claim; a busy database: logged - the claim runs out and
    it is tried again."""
    e = m.PortalSignInEvent
    waited = now - at
    given_up = waited >= sign_in_watch.DELAYED_GIVE_UP
    when = None if given_up else now + min(max(waited, EVERY), sign_in_watch.DELAYED_EVERY)
    try:
        with SessionLocal() as db:
            db.execute(update(e).where(e.id == event_id, e.admins_told_at.is_(None),
                                       e.admins_after == now + CLAIM_FOR).values(admins_after=when))
            db.commit()
    except SQLAlchemyError as error:
        log.warning("administrators' alert %s: refused, and its next try not written (%s) - it is tried "
                    "again in a few minutes", event_id, type(error).__name__)
        return
    if given_up:
        log.error("administrators' alert %s (%s) given up: PhishAwareness has refused it for a day (%s) - it "
                  "may be older than this portal; the event stays on the Activity list", event_id, kind,
                  pa.describe(exc))
        return
    _failed("refused", now, "administrators' alert %s (%s): PhishAwareness refused it (%s) - it is tried "
            "again at %s UTC", event_id, kind, pa.describe(exc), f"{when:%Y-%m-%d %H:%M}")


def _where_of(kind: str, detail: dict | None) -> dict:
    """Where the network of a country kind's event is, as PhishAwareness takes
    it (Phase 7b, N341): `country` - the registries' code, or "unknown" -
    and `second` - the lookup service's code, when it placed it. Nothing for
    the other kinds."""
    if kind not in sign_in_watch.COUNTRY_KINDS:
        return {}
    detail = detail or {}
    where = {"country": detail.get("country") or "unknown"}
    if detail.get("second"):
        where["second"] = detail["second"]
    return where


def _claim(now: datetime) -> tuple[pa.PAConn | None, list, int]:
    """(this portal's PhishAwareness connection - read only when something is
    due: None when nothing is, or when its stored service token cannot be read
    (another PORTAL_ENCRYPTION_KEY - like no token, review PY3); the events
    this run claimed: id, kind, the employee's address, browser, network, when
    - committed; how many wait in vain: due, but no usable service token or no
    organisation)."""
    e, u = m.PortalSignInEvent, m.PortalUser
    with SessionLocal() as db:
        due = db.execute(select(e.id, e.admins_after).where(
            e.admins_told_at.is_(None), e.admins_after.is_not(None), e.admins_after <= now)
            .order_by(e.admins_after, e.id).limit(BATCH)).all()   # one order: two processes lock alike (DB6)
        if not due:
            return None, [], 0
        try:
            conn = pa.resolve_conn(db, strict=True)
        except CryptoError:
            return None, [], len(due)
        if not (conn.token and conn.tenant_id):
            return conn, [], len(due)
        claimed = [event_id for event_id, after in due if db.execute(
            update(e).where(e.id == event_id, e.admins_told_at.is_(None), e.admins_after == after)
            .values(admins_after=now + CLAIM_FOR)).rowcount == 1]
        rows = db.execute(select(e.id, e.kind, u.email, e.ua_family, e.ip_prefix, e.created_at, e.detail)
                          .join(u, u.id == e.user_id).where(e.id.in_(claimed))
                          .order_by(e.created_at)).all()
        db.commit()
    return conn, rows, 0


def _told(event_id: str, now: datetime, *, untold: bool = False) -> int:
    """Done with it - in its own short transaction, after the call. A busy
    database: logged; the claim runs out and it is sent again (PhishAwareness
    throttles a second one within the hour). 1 when this run marked it.
    `untold`: PhishAwareness's day budget of the country kinds was spent, so
    no administrator heard of it (FX2, N423 (c)): done with all the same,
    and its `admins` mark is taken back - the next sign-in from that country
    is queued again."""
    e = m.PortalSignInEvent
    try:
        with SessionLocal() as db:
            changed = db.execute(update(e).where(e.id == event_id, e.admins_told_at.is_(None))
                                 .values(admins_told_at=now)).rowcount
            row = db.get(e, event_id) if changed and untold else None
            if row is not None and (row.detail or {}).get("admins"):
                row.detail = {key: value for key, value in row.detail.items() if key != "admins"}
                log.warning("administrators' alert %s (%s): PhishAwareness's day of these alerts is full - "
                            "no administrator was told; a later sign-in from that country is queued again",
                            event_id, row.kind)
            db.commit()
    except SQLAlchemyError as exc:
        log.warning("administrators' alert %s: told, but not marked (%s) - it may be sent again",
                    event_id, type(exc).__name__)
        return 0
    return changed


# --- the organisation's trusted countries (Phase 7b, N194) ---------------------------------------
def read_sign_in_countries(now: datetime | None = None) -> bool:
    """Read the organisation's trusted countries from PhishAwareness and keep
    them in the settings row (N194, N349): the portal's checks read that copy
    (accounts/trusted_countries.py), so it survives a restart and an outage of
    PhishAwareness. The connection is read in a short session closed before
    the call: no database connection is held while PhishAwareness is asked.
    PhishAwareness away, busy, refusing the token, answering what is not the
    setting - or no service token here, or one this server cannot read: the
    copy read last stays (never read: Off). A 404 in PhishAwareness's own
    words (SETTING_GONE - one older than the setting, or no such
    organisation): the copy goes - Off (N350) - once it has lasted
    SETTING_GONE_AFTER (S5, N426); any other 404 (a proxy's page, say) is a
    failure like the others. Each failure is said at once, then about once a
    day while it lasts, and is news again once a read worked. True when it
    was read now."""
    now = now or _now()
    try:
        with SessionLocal() as db:
            conn = pa.resolve_conn(db, strict=True)
    except CryptoError:
        conn = None
    try:
        if conn is None:
            raise pa.PAError(UNREADABLE, kind="not_configured")
        answer = pa.sign_in_countries(conn)
    except pa.PAError as exc:
        if exc.status == 404 and exc.detail in SETTING_GONE:
            with SessionLocal() as db:
                since, dropped = trusted_countries.gone(db, now, SETTING_GONE_AFTER)
                on = trusted_countries.stored(db).on         # what stays (RS3, FX84): never read is Off
            if dropped:
                _failed("sign_in_countries:off", now, "sign-in countries: PhishAwareness has had no such "
                        "setting for this portal's organisation since %s UTC (HTTP 404 - it may be older "
                        "than this portal) - Off: no sign-in is checked by country",
                        since.strftime("%Y-%m-%d %H:%M"))
            else:
                _failed("sign_in_countries:gone", now, "sign-in countries: PhishAwareness has no such "
                        "setting for this portal's organisation (HTTP 404 - it may be older than this "
                        "portal) - %s", "the setting read last stays until that has lasted a day" if on
                        else "Off: no sign-in is checked by country")
            return False
        with SessionLocal() as db:
            stays = ("the setting read last stays" if trusted_countries.stored(db).on
                     else "Off: no sign-in is checked by country")
        if exc.kind == "not_configured":
            _failed("sign_in_countries:not_configured", now, "sign-in countries: PhishAwareness is not "
                    "asked - the portal has %s - %s", "no service token or organisation for it"
                    if conn is not None else UNREADABLE, stays)
        else:
            _failed(f"sign_in_countries:{exc.kind}:{exc.status}", now, "sign-in countries: PhishAwareness "
                    "could not be asked (%s) - %s", pa.describe(exc), stays)
        return False
    with SessionLocal() as db:
        trusted_countries.keep(db, answer, now)
    _worked("sign_in_countries")
    return True


# --- the administrators' daily summary (Phase 7b, N200; Q4 = A) -------------------------------------
def _summary_lines(db, now: datetime) -> tuple[bool, int, bool]:
    """The portal's own lines while the organisation's check is on - by the
    portal's copy of the setting and this install's switch (effective: N196,
    N351): (no country data here - N184; how often this portal's lookup
    service could not be asked yesterday, with the tick and a service here -
    N208, N209 - at most NOT_ASKED_MAX, PhishAwareness's bound: more would
    refuse the whole summary, P5, N429, it says "at least" there; the tick
    while this portal has no lookup service - by the setting as saved, as
    effective() drops the tick here: FX22, N439). Off: nothing to say."""
    setting = trusted_countries.effective(db)
    if not setting.on:
        return False, 0, False
    missed = country_lookup.state(now=now, db=db).not_asked_yesterday if setting.second_source else 0
    no_service = trusted_countries.stored(db).second_source and not country_lookup.available()
    return not country_data.has_data(), min(missed, NOT_ASKED_MAX), no_service


def _new_entries(db, now: datetime) -> list:
    """The entries new on the Activity page - what it lists: listed, not
    reviewed, of the last LOOK_BACK - that no summary has told yet: (id,
    kind, employee), at most SUMMARY_MAX (the rest go in the next one)."""
    e = m.PortalSignInEvent
    return db.execute(select(e.id, e.kind, e.user_id).where(
        e.listed_at.is_not(None), e.reviewed_at.is_(None), e.summarised_at.is_(None),
        e.created_at >= now - sign_in_watch.LOOK_BACK)
        # one order (two processes lock alike - DB6) that ix_portal_sign_in_events_to_review gives:
        # by id alone, SQLite would read every event in the primary key's order
        .order_by(e.listed_at, e.id).limit(SUMMARY_MAX)).all()


def _claim_for_summary(db, rows: list, now: datetime, run: str) -> list:
    """The rows this run tells - claimed CLEANUP_BATCH at a time: each batch
    ONE set-based UPDATE of summarised_at and summary_run, committed at once
    (the database review's D5, N446 - a sign-in waits for one batch at most,
    never for the whole backlog in one write). This run's are the ones that
    carry its own value `run` (FX55, FX88 - N622: fresh per run, so one
    another process took first is not among them, even when that process's
    run marked the same `now`; plain UPDATE and SELECT - any SQLite the
    portal runs on).
    A batch that fails (a busy database, a full disk) puts this run's earlier
    batches back - its own only - so the next summary counts them (FX83, the
    re-review's RS6): its session lets go first; a put-back that fails too
    is logged (_unclaim); the error goes on to the step's own line."""
    e = m.PortalSignInEvent
    mine: set = set()
    try:
        for start in range(0, len(rows), CLEANUP_BATCH):
            ids = [row.id for row in rows[start:start + CLEANUP_BATCH]]
            db.execute(update(e).where(e.id.in_(ids), e.summarised_at.is_(None))
                       .values(summarised_at=now, summary_run=run)
                       .execution_options(synchronize_session=False))
            mine.update(db.execute(select(e.id).where(e.id.in_(ids), e.summary_run == run)).scalars())
            db.commit()
    except Exception:          # deliberate: whatever stopped the claiming, what it claimed is not lost
        db.rollback()
        if mine:
            _unclaim(sorted(mine), run)
        raise
    return [row for row in rows if row.id in mine]


def summarise(now: datetime) -> int:
    """Tell the organisation's administrators, through PhishAwareness, how
    much is new on the portal's Activity page (Phase 7b, N200, N378): how many
    entries, how many of them high risk (Q2's kinds), about how many
    employees - and the portal's own lines (_summary_lines). The portal does
    not know its administrators (N83): PhishAwareness words ONE email to each
    of them and says it at most once a day. In ONE short session: what there
    is to say - nothing: no call; no usable service token: nothing claimed,
    said at once then about once a day - and the entries CLAIMED, committed
    before PhishAwareness is asked: no database connection is held during the
    call (N127). "sent": done. Anything else - "throttled" (another of the
    portal's processes said today's), no answer, an error, nobody reached
    (503), an older PhishAwareness (404) - the claims go back (_unclaim), and
    the next day's summary counts them; a failure is said at once, then about
    once a day. How many entries were told."""
    with SessionLocal() as db:
        try:
            conn = pa.resolve_conn(db, strict=True)
        except CryptoError:
            conn = None
        no_data, missed, no_service = _summary_lines(db, now)
        rows = _new_entries(db, now)
        if not (rows or no_data or missed or no_service):
            return 0
        if conn is None or not (conn.token and conn.tenant_id):
            _failed("summary:no_token", now, "administrators' summary: not given to PhishAwareness - the "
                    "portal has %s; tried again tomorrow", "no service token or organisation for it"
                    if conn is not None else UNREADABLE)
            return 0
        # the claims committed first, a batch at a time: nothing is held while PhishAwareness is asked
        run = uuid.uuid4().hex             # this run's own value: its claims carry it (FX88, N622)
        claimed = _claim_for_summary(db, rows, now, run)
    if not (claimed or no_data or missed or no_service):    # another process took them meanwhile
        return 0
    status = None
    try:
        status = pa.review_summary(conn, entries=len(claimed),
                                   high=sum(row.kind in sign_in_watch.HIGH_RISK for row in claimed),
                                   employees=len({row.user_id for row in claimed}),
                                   no_country_data=no_data, not_asked=missed, no_lookup_service=no_service)
    except pa.PAError as exc:
        _summary_failed(exc, len(claimed), now)
    finally:
        if status != "sent" and claimed:     # not told - whatever stopped it: in the next summary
            _unclaim([row.id for row in claimed], run)
    if status is None:
        return 0
    _worked("summary")
    if status != "sent":
        log.info("administrators' summary: another of the portal's processes gave today's - %d new Activity "
                 "entries go in the next one", len(claimed))
        return 0
    return len(claimed)


def _summary_failed(exc: pa.PAError, entries: int, now: datetime) -> None:
    """PhishAwareness was not told (or emailed nobody): said at once, then
    about once a day while it lasts - kept by kind and status, so another
    failure is news at once."""
    then = (f"tried again tomorrow, with the {entries} new Activity {'entry' if entries == 1 else 'entries'}"
            if entries else "tried again tomorrow")
    if exc.status == 404:
        _failed("summary:gone", now, "administrators' summary: PhishAwareness has no summary for this "
                "portal's organisation (HTTP 404 - it may be older than this portal) - %s", then)
        return
    _failed(f"summary:{exc.kind}:{exc.status}", now, "administrators' summary: PhishAwareness could not be "
            "told (%s) - %s", pa.describe(exc), then)


def _unclaim(ids: list[str], run: str) -> None:
    """The summary did not tell these entries: their claims go back - only
    while they carry this run's value (FX88, N622), the value going with the
    claim - in a short write of its own, so the next summary counts them
    (N127). Should that fail, the log says so."""
    e = m.PortalSignInEvent
    try:
        with SessionLocal() as db:
            for start in range(0, len(ids), CLEANUP_BATCH):     # a few hundred bound values at a time
                db.execute(update(e).where(e.id.in_(ids[start:start + CLEANUP_BATCH]), e.summary_run == run)
                           .values(summarised_at=None, summary_run=None)
                           .execution_options(synchronize_session=False))
            db.commit()
    except SQLAlchemyError as exc:
        log.error("administrators' summary: %d new Activity entries were not told, and could not be put back "
                  "(%s) - no summary tells them", len(ids), type(exc).__name__)


# --- the delayed emails (N7, N19, N51) ---------------------------------------------------------
def deliver(now: datetime) -> int:
    """Tell what came due by `now`; how many emails went."""
    e = m.PortalSignInEvent
    with SessionLocal() as db:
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
            if not busy:                     # not this employee's: the step's line says it (review SF3)
                raise
            log.warning("upkeep: a delayed sign-in email waits for the next run - the database was busy (%s)",
                        name)
    return sent


def _claim_emails(db, ids: list[str]) -> list[str]:
    """The rows of `ids` this process tells - each taken by clearing its due
    time in ONE statement: one another process took first is not among them."""
    e = m.PortalSignInEvent
    return [i for i in ids if db.execute(
        update(e).where(e.id == i, e.notify_after.is_not(None), e.notified_at.is_(None))
        .values(notify_after=None).execution_options(synchronize_session=False)).rowcount == 1]


def _deliver_to(user_id: str, ids: list[str], now: datetime) -> int:
    e = m.PortalSignInEvent
    with SessionLocal() as db:
        last = db.execute(select(func.max(e.notified_at)).where(
            e.user_id == user_id, e.kind.in_(sign_in_watch.DELAYED_KINDS),
            e.notified_at > now - sign_in_watch.DELAYED_EVERY,
            e.notified_at <= max(now, _now()) + AHEAD)).scalar()    # none of a clock that was ahead (N3784)
        if last is not None:                 # told lately: these wait, and go with the next email
            db.execute(update(e).where(e.id.in_(ids), e.notify_after.is_not(None), e.notified_at.is_(None))
                       .values(notify_after=as_utc(last) + sign_in_watch.DELAYED_EVERY)
                       .execution_options(synchronize_session=False))
            db.commit()
            return 0
        claimed = _claim_emails(db, ids)
        rows = db.execute(select(e).where(e.id.in_(claimed)).order_by(e.created_at)).scalars().all()
        news = [row for row in rows if sign_in_watch.still_news(db, row)]
        user = db.get(m.PortalUser, user_id)
        mail = None
        if news and user is not None and user.confirmed_at is not None and user.status != m.STATUS_DEPARTED:
            for row in news:
                row.notified_at = now
                if row.kind in sign_in_watch.LISTED_WHEN_TOLD:
                    row.listed_at = now
            mail = sign_in_watch.stopped_notice(user.email, news)
        told = [(row.id, as_utc(row.created_at)) for row in news]
        db.commit()                          # the claim first: nothing held while the mail server is asked
    if mail is None:
        return 0
    try:
        mailer.send(mail)                    # here, not queued: told only once it is sent (N127)
    except Exception as exc:                 # deliberate: whatever stopped it, due again later or given up
        _not_sent(told, now, exc)
        return 0
    return 1


def _not_sent(events: list[tuple[str, datetime]], now: datetime, exc: Exception) -> None:
    """The delayed email of `events` (id, created_at) was not sent (N131).
    Each waits as long as it has already waited since it first came due - at
    least one run, at most DELAYED_EVERY: a short mail outage is retried within
    minutes, a lasting one once an hour. One a DELAYED_GIVE_UP old is given
    up: never due again and not told, but listed where the claim listed it -
    the employee could not be told, the administrators' list is what is left."""
    again: dict[datetime, list[str]] = {}
    given_up = []
    for event_id, created in events:
        if now - created >= sign_in_watch.DELAYED_GIVE_UP:
            given_up.append(event_id)
            continue
        waited = now - (created + sign_in_watch.DELAY)
        again.setdefault(now + min(max(waited, EVERY), sign_in_watch.DELAYED_EVERY), []).append(event_id)
    for when, ids in sorted(again.items()):
        _put_back(ids, exc, f"they are due again at {when:%Y-%m-%d %H:%M} UTC",
                  notified_at=None, listed_at=None, notify_after=when)
    if given_up:
        _put_back(given_up, exc, "given up - their email was refused a day after them; an unfinished sign-in "
                  "stays on the administrators' list", given_up=True, notified_at=None, notify_after=None)


def _put_back(ids: list[str], exc: Exception, then: str, *, given_up: bool = False, **values) -> None:
    """The delayed email of the events `ids` was not sent: they are not told
    and `values` put back - in a short write of its own, after the send;
    logged as an error when they are `given_up` (N131). Should that write fail
    too, they stay told: the log names them."""
    e = m.PortalSignInEvent
    try:
        with SessionLocal() as db:
            db.execute(update(e).where(e.id.in_(ids)).values(**values)
                       .execution_options(synchronize_session=False))
            db.commit()
    except SQLAlchemyError as undo:
        log.error("upkeep: the delayed sign-in email of events %s was not sent (%s) - and they stay told: "
                  "putting them back failed (%s)", ", ".join(ids), type(exc).__name__, type(undo).__name__)
        return
    log.log(logging.ERROR if given_up else logging.WARNING, "upkeep: the delayed sign-in email of events %s "
            "was not sent (%s) - %s", ", ".join(ids), type(exc).__name__, then)


# --- the 90-day cleanup (N47) ----------------------------------------------------------------
def _old(now: datetime):
    """What the cleanup deletes: (name, model, which rows)."""
    e, d, s, link = m.PortalSignInEvent, m.PortalDevice, m.PortalSession, m.AccountLink
    n, day, a = m.PortalNetworkCountry, m.PortalCountryLookupDay, m.PortalSignInAllowance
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
        # ... the lookup's remembered answers after 7 days (N204), its days' counts after 90
        ("networks", n, n.answered_at < now - NETWORK_KEEP),
        ("lookup_days", day, day.day < cutoff.date()),
    )


def _key(model):
    """The column a batch is picked by: the table's primary key."""
    [column] = model.__table__.primary_key.columns
    return getattr(model, column.key)


def _delete_batch(model, ids: list, old) -> int:
    """One batch, in its own transaction (a session's networks go with it:
    ON DELETE CASCADE - the portal turns SQLite's foreign keys on). The DELETE
    repeats the age condition `old` (review DB3): a row renewed since it was
    picked - a device that signed in meanwhile - stays. How many went."""
    with SessionLocal() as db:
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
            with SessionLocal() as db:
                ids = list(db.execute(select(_key(model)).where(old).limit(CLEANUP_BATCH)).scalars())
            if ids:
                done[name] += _delete_batch(model, ids, old)
            if len(ids) < CLEANUP_BATCH:
                break
    return done


# --- one process's job -----------------------------------------------------------------------
def _step(what: str, busy: str, run, now: datetime):
    """One step of a run - what it returned, None when it raised; the run goes
    on either way (review PY3). A busy database passes: logged as `busy` - the
    next run tries again. Anything else would come back at every run: logged
    within N85's once-a-day rule - an error SQLite named (a read-only
    database, a full disk, a constraint: not only an OperationalError - RS1;
    see _named_by_database, FR1) as an error naming it, keyed by the step and
    that name, without its text or traceback, which hold the SQL (review
    SF3); anything else - a driver error SQLite did not name included - with
    its traceback, under the step's name (the bound values stay hidden:
    hide_parameters)."""
    try:
        done = run(now)
    except Exception as exc:       # deliberate: one step's failure must not skip the rest of the run
        if _named_by_database(exc):
            held, name = _database(exc)
            if held:
                log.warning("upkeep: " + busy, name)
            else:
                _failed(f"{what}:{name}", now, "upkeep: %s failed (%s) - the next run tries again", what,
                        name, level=logging.ERROR)
        else:
            _failed(what, now, "upkeep: %s failed (%s) - the next run tries again", what, type(exc).__name__,
                    error=exc)
        return None
    _worked(what)
    return done


@dataclass
class Job:
    """What one process's upkeep remembers between runs."""
    started: datetime = field(default_factory=_now)
    cleaned: datetime | None = None
    summarised: datetime | None = None

    def _cleanup_due(self) -> datetime:
        return self.started + FIRST_CLEANUP if self.cleaned is None else self.cleaned + CLEANUP_EVERY

    def _summary_due(self) -> datetime:
        return self.started + FIRST_SUMMARY if self.summarised is None else self.summarised + SUMMARY_EVERY

    def _clock_put_back(self, now: datetime) -> None:
        """A time this job remembers that lies in the future was kept while the
        server's clock was ahead: it is forgotten (N3784, the backend's rule) -
        else its daily steps wait until the clock is there again. A job started
        then starts now."""
        if self.started > now + AHEAD:
            self.started = now
        if self.cleaned is not None and self.cleaned > now + AHEAD:
            self.cleaned = None
        if self.summarised is not None and self.summarised > now + AHEAD:
            self.summarised = None

    def run_once(self, now: datetime | None = None) -> None:
        now = now or _now()
        self._clock_put_back(now)
        _step("the wrong passwords' write", "the wrong passwords noted wait for the next run - the database "
              "was busy (%s)", wrong_passwords.write, now)
        _step("the delayed sign-in emails", "the delayed sign-in emails wait for the next run - the database "
              "was busy (%s)", deliver, now)
        _step("the administrators' alerts", "the administrators' alerts wait for the next run - the database "
              "was busy (%s)", tell_administrators, now)
        _step("the country data", "the country data waits for the next run - the database was busy (%s)",
              country_data.upkeep_step, now)
        _step("the sign-in countries", "the sign-in countries read wait for the next run - the database was "
              "busy (%s)", read_sign_in_countries, now)
        if now >= self._cleanup_due():
            done = _step("the 90-day cleanup", "the 90-day cleanup did not finish - the database was busy "
                         "(%s); the next run tries again", cleanup, now)
            if done is not None:
                self.cleaned = now
                if any(done.values()):
                    log.info("upkeep: the 90-day cleanup deleted %s", done)
        if now >= self._summary_due():          # a summary that raised (a busy database): the next run
            if _step("the administrators' summary", "the administrators' summary waits for the next run - "
                     "the database was busy (%s)", summarise, now) is not None:
                self.summarised = now


# --- the thread --------------------------------------------------------------------------------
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
    """Start the thread (once) - unless the PORTAL_UPKEEP setting is off."""
    global _thread
    if not settings.UPKEEP:
        return
    with _lock:
        if _thread is not None and _thread.is_alive():
            return
        _stop.clear()
        _wake.clear()
        _ran.clear()
        _thread = threading.Thread(target=_loop, args=(Job(),), name="portal-upkeep", daemon=True)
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
