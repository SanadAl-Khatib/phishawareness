"""
The demo database's seed (Phase 9c, L2-L3; decisions 8 (1), 32 (2), 39 (1), 41 (1)): what the judges'
demo organisation needs, added to the demo database at every start of Start-Demo.bat - only what is
missing.

    Run by Start-Demo.bat, from backend/:   .venv\\Scripts\\python.exe scripts\\demo_seed.py

The demo database only (SR-07): DATABASE_URL must name the SQLite file phishawareness-demo.db in the
demo folder - <repo>/demo, or DEMO_DIR (the launcher's dry run) - compared as resolved paths. The name
is fixed, so neither the real install's backend/phishawareness.db nor a preview copy can ever match,
whatever DATABASE_URL says, and a link in its place (another name for another file) is refused; the
command takes no option that names a database. Development only, and under this install's own keys
(settings.key_problems() empty, as every start outside development requires). Every check comes before
anything is opened. Then one start at a time has the demo (N3695, N3730): its migration and its seed run under
one lock (demo_lock.py), which the demo's API takes after them for as long as it runs (demo_api.py). It is the
operating system's own: a start or an API that was killed never leaves it. A second start meanwhile, whenever
it comes, says that the demo is starting or running already, and ends.

It brings the demo database to the newest migration, as the API's start does, and adds what is missing. When
there is none yet, it makes one beside it (NEW_DB_NAME), migrated and seeded, and moves it into the demo's
place only when it is whole (N3696): a first start cut short leaves nothing half-made under the demo's name,
and is simply started again - what it had made is set aside with its date, never deleted. A database at the
demo's own name is never set aside or replaced here, whatever it holds. What is added:

- the demo organisation, once, with its people and their history - the generator's made-up
  organisation (app/synthetic, a fixed seed) on the reserved domain northwind.example, its backdated
  campaigns and events, every Staff member with a manager on file (so Tier 3 is real) and departments
  of at most 10 active people for a department run - and its scores, computed and stored as Recompute
  does;
- that history's sends (L3; decision 32 (2)): a "sent" event for each of its targets, at the campaign's
  own date, as a real campaign's send records - so that (d), a campaign its person did nothing with
  lowering the Susceptibility Index 7 days after its send, shows on the day. A demo database seeded
  before this part gets them at its next start, and its scores are worked out again, as Recompute does.
  A send changes no HRS. Never a send for a local run, or for a campaign made since;
- its profile (decision 39 (1): industry, language "en", a sending domain on a reserved domain), its own
  beacon token (SR-13: so that its landing page never embeds the server-wide BEACON_INGEST_TOKEN) and its
  events - made up, with no personal names: the context Claude is given for a draft - each added when the
  organisation lacks it (an event: by its title).

All in one transaction, or nothing.

Never a console account, a two-step secret, the AI provider's row or a tick (N3115): the super
administrator sets those up in the console, at the key sitting. The organisation is found by its fixed
id, whatever it has been renamed to, and is never read whole (its secrets are not decrypted); nothing
it already has is changed, but its scores when sends were added. One audit row says what was added.

Exit status: 0 = done (or nothing was missing), 1 = refused or failed - the message says why; it never
names a key's value.
"""

from __future__ import annotations

import argparse
import os
import secrets
import sys
import time
import traceback
import uuid
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.append(str(Path(__file__).resolve().parent))      # demo_kept.py and demo_lock.py, beside this file

import demo_kept  # noqa: E402  - how it sets a database aside
import demo_lock  # noqa: E402  - which start has the demo
from sqlalchemy import String, and_, create_engine, exists, func, select, type_coerce, update  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.exc import ArgumentError  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402

from app.config import settings  # noqa: E402
from app.crypto import CryptoError  # noqa: E402
from app.db import models as m  # noqa: E402
from app.db.base import engine_options  # noqa: E402
from app.db.migrate import migrate_to_head  # noqa: E402
from app.scoring.persist import persist_scores  # noqa: E402
from app.scoring.service import score_tenant_from_db  # noqa: E402
from app.synthetic import generate_dataset  # noqa: E402
from app.synthetic.generator import S_DIRECTOR, S_EXEC, S_MANAGER, S_STAFF  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
DEMO_DB_NAME = "phishawareness-demo.db"          # fixed: the only database the seed ever writes (SR-07)
NEW_DB_NAME = "phishawareness-demo.new.db"       # ... made under this name when there is none, then moved
GIVE_WAY_S = 2                                   # a start's API shows itself this long after its seed at most
# the demo organisation's id, the same in every demo database: a later start finds it by it (N3180)
DEMO_TENANT_ID = str(uuid.uuid5(uuid.NAMESPACE_DNS, "demo.northwind.example"))
DEMO_NAME = "Northwind Trading Co."               # the generator's made-up organisation (northwind.example)
PEOPLE, CAMPAIGNS, GENERATOR_SEED = 60, 8, 9302   # the generator's history, with a fixed seed
RUN_MAX = 10                                      # people a run may reach at most (decisions 5, 7)
ACTOR = "demo-seed"                               # its audit rows' actor, as the beacon's "landing-beacon"
_SQLITE = ("sqlite", "sqlite+pysqlite")
# its profile (decision 39 (1); CompanyProfile.locale is the language, TR-28): the sending domain is on a
# reserved domain (.example), as every address of a run must be (decision 5) - a lookalike of the people's
PROFILE = {"org_name": DEMO_NAME, "industry": "Wholesale trading and logistics", "locale": "en",
           "sending_domain": "northwind-it.example"}
# its events - the context Claude may be given for a draft (3.2): made up, no personal names, no address
# and no real brand; (title, description, tags, days from the day they are added)
EVENTS = (
    ("Email system move",
     "IT moves every mailbox to the new email system over two weekends. Everyone is asked to sign in "
     "again on the Monday after their move.", ["IT", "email", "sign-in"], 12),
    ("Benefits enrolment window",
     "HR opens the yearly window to review health cover and pension choices. Changes are made on the "
     "HR self-service site until the window closes.", ["HR", "benefits"], 26),
    ("Quarter-end close",
     "Finance closes the quarter. Supplier invoices must be approved by the last working day of the "
     "month; later ones wait for the next payment run.", ["Finance", "invoices", "payments"], 9),
    ("New travel booking tool",
     "Operations replaces the travel booking site. Bookings move to the new tool from next month, and "
     "trips already booked are copied across.", ["Operations", "travel"], 33),
)
_SENIOR_FIRST = (S_EXEC, S_DIRECTOR, S_MANAGER)   # the manager-level people, the most senior first


class Refused(Exception):
    """Why the seed will not run. It names settings and paths - never a key's value."""


class Unfinished(Exception):
    """A new demo database was not finished, so it did not take the demo's place - and what to do."""


def demo_folder(environ=None) -> Path:
    """The demo folder: DEMO_DIR when it is set (the main session's dry run of the launcher - L1),
    else <repo>/demo."""
    given = (os.environ if environ is None else environ).get("DEMO_DIR", "").strip()
    return Path(given) if given else REPO / "demo"


def _resolved(path: Path) -> Path:
    """`path` as the file system resolves it, symbolic links followed - in one place, so that a test can
    stand in for a link this machine may not let it make."""
    return path.resolve()


def demo_database(url: str, folder: Path) -> Path:
    """The demo database's file, resolved - when `url` names it: a plain SQLite file (no host, no query,
    not in memory, not a "file:" URI) whose path, resolved, is `folder`'s DEMO_DB_NAME, resolved. A file
    in its place that resolves under another name (a symbolic link) or has another name too (a hard
    link) could be another database: refused. Refused, too, is every other address - before anything is
    opened (SR-07; N3183). The address's password, if any, is never said."""
    try:
        parsed = make_url(url)
    except ArgumentError:
        raise Refused("DATABASE_URL is not a database address") from None
    if parsed.drivername not in _SQLITE:
        raise Refused(f"DATABASE_URL names a {parsed.get_backend_name()} database, not the demo's "
                      "SQLite file")
    name = parsed.database or ""
    if (parsed.host or parsed.port or parsed.username or parsed.password or parsed.query
            or not name or name == ":memory:" or name.startswith("file:")):
        raise Refused("DATABASE_URL does not name a plain SQLite file")
    given, demo = Path(name), folder / DEMO_DB_NAME
    found = _resolved(given)
    if found != _resolved(demo):
        raise Refused(f"DATABASE_URL names {given}, not the demo database {demo}")
    if os.path.normcase(found.name) != os.path.normcase(DEMO_DB_NAME):
        raise Refused(f"{demo} is a link to {found}, another file")
    if found.exists() and found.stat().st_nlink > 1:
        raise Refused(f"{demo} has another name too (a hard link) - it may be another database")
    return found


@dataclass
class Seeded:
    """What one run added - the parts' names, in order, and how many sends - and the organisation as it
    stands: its people, campaigns, interaction events (what its people did: no send among them) and events
    (CompanyEvent), and a department for a department run (name, active people)."""
    added: list[str] = field(default_factory=list)
    sends: int = 0
    people: int = 0
    campaigns: int = 0
    interaction_events: int = 0
    company_events: int = 0
    department: tuple[str, int] | None = None


def manager_for_every_staff_member(people) -> None:
    """Every Staff member gets a manager on file, so that Tier 3 is real for each (N3181). The generator
    gives about 85 % of them one of their department's manager-level people; each of the others gets
    their department's first manager-level person in the generator's order, else the organisation's most
    senior (an Exec before a Director before a Manager). `people` are the generator's, changed in place;
    the history it made is kept as it is (a Tier 3 target it recorded with the Tier 2 fallback keeps it)."""
    managers = [p for p in people if p.seniority_level in _SENIOR_FIRST]
    if not managers:
        raise RuntimeError("the generator made no manager-level person - the demo organisation would have "
                           "no Tier 3")
    senior = min(managers, key=lambda p: _SENIOR_FIRST.index(p.seniority_level))
    for person in people:
        if person.seniority_level == S_STAFF and not person.manager_email:
            person.manager_email = next((p for p in managers if p.department == person.department),
                                        senior).email


def _one_start_at_a_time(db: Session) -> None:
    """SQLite's write lock, taken before the first look at what is missing and held until the seed's
    commit (as persist._lock takes it: a no-op UPDATE, by the id alone - it takes the lock with no such
    organisation too). Two seeds at once would otherwise both find the sends missing and both add them: no
    rule of the database keeps two equal sends apart (N3532). Two starts never get here together
    (_this_start_alone)."""
    db.execute(update(m.Tenant).where(m.Tenant.id == DEMO_TENANT_ID).values(name=m.Tenant.name)
               .execution_options(synchronize_session=False))


def _organisation_there(db: Session) -> bool:
    """By its id alone: the row is never loaded, so none of its secrets is decrypted (F1)."""
    return db.execute(select(m.Tenant.id).where(m.Tenant.id == DEMO_TENANT_ID)).first() is not None


def _add_organisation(db: Session, now: datetime) -> dict:
    """The demo organisation with its people and the generator's backdated history (as "Load sample
    data" writes one, api/routes.py), flushed; what was added, counted."""
    made = generate_dataset(n_employees=PEOPLE, n_campaigns=CAMPAIGNS, seed=GENERATOR_SEED,
                            tenant_name=DEMO_NAME, now=now)
    manager_for_every_staff_member(made.employees)
    # made now, after its backdated history: how _add_sends tells that history from what came since
    db.add(m.Tenant(id=DEMO_TENANT_ID, name=made.tenant_name, created_at=now))
    db.flush()
    people = {}
    for e in made.employees:
        people[e.employee_id] = person = m.Employee(
            tenant_id=DEMO_TENANT_ID, full_name=e.full_name, email=e.email, department=e.department,
            job_title=e.job_title, manager_email=e.manager_email, seniority_level=e.seniority_level)
        db.add(person)
    runs = {}
    for c in made.campaigns:
        runs[c.campaign_id] = campaign = m.Campaign(
            tenant_id=DEMO_TENANT_ID, name=c.name, tier=c.tier, attack_vector=c.vector,
            status=m.CampaignStatus.completed, created_at=c.campaign_date)
        db.add(campaign)
    db.flush()                                    # their ids (the models' own defaults)
    for (cid, eid), (vector, tier) in made.assigned.items():
        db.add(m.CampaignTarget(tenant_id=DEMO_TENANT_ID, campaign_id=runs[cid].id,
                                employee_id=people[eid].id, assigned_vector=vector, effective_tier=tier))
    for ev in made.events:
        db.add(m.InteractionEvent(tenant_id=DEMO_TENANT_ID, campaign_id=runs[ev.campaign_id].id,
                                  employee_id=people[ev.employee_id].id, event_type=ev.event_type,
                                  value=ev.value, breached=ev.breached, occurred_at=ev.occurred_at))
    db.flush()
    return {"people": len(made.employees), "campaigns": len(made.campaigns),
            "interaction_events": len(made.events)}


def _add_sends(db: Session) -> int:
    """A "sent" event for each target of the organisation's backdated history that has none, as a real
    campaign's and a local run's send record one a person (the manager's N3330); how many were added. Beside
    anything the person did it scores nothing; a campaign they did nothing with is ignored by it
    (scoring.engine.ignored_campaign; (d), decision 32 (2)). At the campaign's own date - never after the
    person's first event of it (N3534) -, shaped as the history's other events: no source.

    The history is the campaigns dated before the organisation itself was made (the generator's are 15 to
    149 days older): one made since, in Manage or as a local run, is never given a send here - a local run
    not even when its date says otherwise (a clock moved back): its events come from the run alone (N3124,
    N3530)."""
    c, t, e, run = m.Campaign, m.CampaignTarget, m.InteractionEvent, m.SimRun
    made = select(m.Tenant.created_at).where(m.Tenant.id == DEMO_TENANT_ID).scalar_subquery()
    theirs = and_(e.campaign_id == t.campaign_id, e.employee_id == t.employee_id)
    first = select(func.min(e.occurred_at)).where(theirs).scalar_subquery()
    unsent = db.execute(
        select(t.campaign_id, t.employee_id, c.created_at, first).join(c, c.id == t.campaign_id)
        .where(c.tenant_id == DEMO_TENANT_ID, c.created_at < made,
               ~exists().where(run.campaign_id == c.id),
               ~exists().where(theirs, e.event_type == m.EventType.sent))).all()
    db.add_all(e(tenant_id=DEMO_TENANT_ID, campaign_id=campaign_id, employee_id=employee_id,
                 event_type=m.EventType.sent, occurred_at=min(dated, acted or dated))
               for campaign_id, employee_id, dated, acted in unsent)
    return len(unsent)


def _add_profile(db: Session) -> bool:
    """Its profile, when it has none (by its id alone)."""
    if db.execute(select(m.CompanyProfile.id).where(m.CompanyProfile.tenant_id == DEMO_TENANT_ID)).first():
        return False
    db.add(m.CompanyProfile(tenant_id=DEMO_TENANT_ID, **PROFILE))
    return True


def _add_token(db: Session) -> bool:
    """Its own beacon token, when it has none (SR-13) - secrets.token_urlsafe(32), as Manage ->
    Integration's rotation makes one, and written as it writes one: by the organisation's id, encrypted as
    it is bound, nothing of the row loaded. Whether one is set is read from what the column stores, never
    decrypted - NULL or "" is none, as Integration judges it (integration._secrets_set) - so a token this
    server cannot read is a token set, and kept. Never the server-wide BEACON_INGEST_TOKEN."""
    stored = type_coerce(m.Tenant.ingest_token, String())
    set_already = select(and_(stored.is_not(None), stored != "")).where(m.Tenant.id == DEMO_TENANT_ID)
    if db.execute(set_already).scalar():
        return False
    db.execute(update(m.Tenant).where(m.Tenant.id == DEMO_TENANT_ID)
               .values(ingest_token=secrets.token_urlsafe(32)).execution_options(synchronize_session=False))
    return True


def _add_events(db: Session, now: datetime) -> int:
    """Each of EVENTS whose title the organisation does not have; how many were added."""
    have = set(db.execute(select(m.CompanyEvent.title).where(m.CompanyEvent.tenant_id == DEMO_TENANT_ID))
               .scalars())
    added = 0
    for title, description, tags, days in EVENTS:
        if title not in have:
            db.add(m.CompanyEvent(tenant_id=DEMO_TENANT_ID, title=title, description=description,
                                  tags=list(tags), event_date=now + timedelta(days=days)))
            added += 1
    return added


def _department_for_a_run(db: Session) -> tuple[str, int] | None:
    """A department for a department run: at most RUN_MAX active people, a Staff member and a
    manager-level person among them (so its Tier 3 draft is real) - the largest such, then by name."""
    e = m.Employee
    rows = db.execute(select(e.department, e.seniority_level)
                      .where(e.tenant_id == DEMO_TENANT_ID, e.active.is_(True))).all()
    sizes = Counter(department for department, _ in rows)
    levels: dict[str, set] = {}
    for department, level in rows:
        levels.setdefault(department, set()).add(getattr(level, "value", level))
    fits = [d for d, n in sizes.items()
            if n <= RUN_MAX and S_STAFF in levels[d] and levels[d] & set(_SENIOR_FIRST)]
    if not fits:
        return None
    best = min(fits, key=lambda d: (-sizes[d], d))
    return best, sizes[best]


def _count(db: Session, model, *where) -> int:
    return db.execute(select(func.count()).select_from(model)
                      .where(model.tenant_id == DEMO_TENANT_ID, *where)).scalar()


def seed(db: Session, *, now: datetime | None = None) -> Seeded:
    """Add to `db` what the demo organisation lacks (see the module's text), in one transaction - or
    nothing, when anything fails. Development only. Never a console account, a two-step secret, the AI
    provider's row or a tick."""
    if not settings.is_development():
        raise Refused(f"ENV={settings.ENV.strip()!r} is not development - the demo seed runs only there")
    now = now or datetime.now(timezone.utc)
    done, detail = Seeded(), {}
    try:
        _one_start_at_a_time(db)
        if not _organisation_there(db):
            detail.update(_add_organisation(db, now))
            done.added.append("organisation")
        done.sends = _add_sends(db)
        if done.sends:
            done.added.append("sends")
            detail["sends"] = done.sends
        if _add_profile(db):
            done.added.append("profile")
        if _add_token(db):
            done.added.append("beacon token")
        events = _add_events(db, now)
        if events:
            done.added.append("company events")
            detail["company_events"] = events
        if done.added:
            db.add(m.AuditLog(tenant_id=DEMO_TENANT_ID, actor=ACTOR, action="demo_seed",
                              detail={"added": list(done.added), **detail}))
            db.flush()
        if "organisation" in done.added or done.sends:
            # its scores, as Recompute stores them (N3182) - in the same transaction, which this commits.
            # After a later start's sends too: the console shows the stored scores, and the demo runs no
            # nightly recompute, so (d) would wait for someone to press Recompute (N3531)
            read_at = m._now()
            employees, campaigns = score_tenant_from_db(db, DEMO_TENANT_ID)
            persist_scores(db, DEMO_TENANT_ID, employees, campaigns, read_at=read_at)
        else:
            db.commit()
    except BaseException:
        db.rollback()
        raise
    done.people, done.campaigns = _count(db, m.Employee), _count(db, m.Campaign)
    done.interaction_events = _count(db, m.InteractionEvent,
                                     m.InteractionEvent.event_type != m.EventType.sent)
    done.company_events = _count(db, m.CompanyEvent)
    done.department = _department_for_a_run(db)
    db.commit()                                   # the reads' transaction
    return done


def _say(path: Path, done: Seeded) -> None:
    print(f"demo seed: the demo database is {path}")
    if "organisation" in done.added:
        print(f"demo seed: added the demo organisation {DEMO_NAME} - {done.people} people, "
              f"{done.campaigns} campaigns, {done.interaction_events} interaction events and their scores")
    if done.sends:
        again = "" if "organisation" in done.added else ", and worked its scores out again"
        print(f"demo seed: added {done.sends} sends to its past campaigns, one for each person of each - who "
              f"did nothing with one can have a lower Susceptibility Index for it{again}")
    its = [said for part, said in (("profile", "its profile"), ("beacon token", "its own beacon token"),
                                   ("company events", "its events - the context Claude may be given"))
           if part in done.added]
    if its:
        print(f"demo seed: added {', '.join(its)}")
    if not done.added:
        print("demo seed: nothing was missing")
    if done.department:
        print(f"demo seed: for a department run - {done.department[0]}, {done.department[1]} active people")


# not __doc__: python -OO strips docstrings
_DESCRIPTION = (
    "Seed the demo database (Phase 9c): only the SQLite file phishawareness-demo.db in the demo folder "
    "(<repo>/demo, or DEMO_DIR), in development, under this install's own keys. It adds what is missing, "
    "and never a console account, a two-step secret or the AI provider's key."
)


def _engine(path: Path):
    """Its own engine on the checked file, never showing SQL parameters (in development the app's
    does: a failed statement would print the encrypted values and the people's addresses)."""
    url = f"sqlite:///{path.as_posix()}"
    return create_engine(url, **{**engine_options(url), "hide_parameters": True})


_ALREADY = "the demo is starting or running already, and that start goes on; close this window"


@contextmanager
def _this_start_alone(folder: Path):
    """One start at a time has the demo, from its migration to its API's end (N3695, N3730; demo_lock.py). A
    second one is refused, not made to wait: it would then go on to open a second API and a second console, on
    ports the first start's have taken.

    The API takes the lock over in a process of its own, a moment after this one let it go. A second start's
    seed that got in there gives way: before it ends it looks whether an API was opened, for GIVE_WAY_S from
    the time it took the lock - long enough for a window to open and Python to start in it (N3731)."""
    fd = demo_lock.opened(folder)
    try:
        if not demo_lock.take(fd, demo_lock.START):
            raise Refused(_ALREADY)
        taken = time.monotonic()
        yield
        if demo_lock.seen(fd, demo_lock.API, taken + GIVE_WAY_S - time.monotonic()):
            raise Refused(_ALREADY)
    finally:
        os.close(fd)


def _prepared(path: Path) -> Seeded:
    """The database at `path`, brought to the newest migration and seeded; closed again."""
    engine = _engine(path)
    try:
        migrate_to_head(engine)
        with sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)() as db:
            return seed(db)
    finally:
        engine.dispose()


def _made_new(path: Path) -> Seeded:
    """A new demo database, made beside `path` and moved there once it is whole (N3696). Whatever an earlier
    start left under the new one's name is set aside first - it never was the demo's: no API ran on it, so it
    holds the made-up organisation at most. Moved with demo_kept.swap: a -wal left at the demo's name without
    its database is set aside too, or SQLite would replay it onto the new one."""
    new, now = path.with_name(NEW_DB_NAME), datetime.now(timezone.utc)
    left = demo_kept.swap(None, new, "start", now)
    if left:
        print(f"demo seed: an earlier start was cut short while it made the demo database - what it left is "
              f"set aside as {left[0].name} and holds nothing of yours")
    try:
        done = _prepared(new)
        wal = new.with_name(new.name + "-wal")
        if wal.exists() and wal.stat().st_size:         # SQLite empties it at the last close
            raise demo_kept.Refused(f"another program has {new.name} open")
        if path.exists():                               # Reset-Demo.bat's kept copy, say: never replaced here
            raise Unfinished("a demo database has come to its place meanwhile and is left as it is; the one "
                             f"made just now, {new.name}, is not used. Double-click Start-Demo.bat again: it "
                             f"starts the demo on {path.name}")
        for p in demo_kept.swap(new, path, "start", now):
            print(f"demo seed: SQLite's file left without its database is set aside as {p.name}")
    except Unfinished:
        raise
    except Exception as e:
        known = isinstance(e, (CryptoError, demo_kept.Refused))       # their words name no key's value
        if not known:
            traceback.print_exc()
        why = f" ({e})" if known else ""
        raise Unfinished(f"the new demo database was not finished{why}, so nothing has the demo's name yet. "
                         f"Double-click Start-Demo.bat again: it sets {new.name}, what was made of it, aside "
                         "and makes a new one") from None
    return done


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=_DESCRIPTION).parse_args(argv)
    try:
        path = demo_database(settings.DATABASE_URL, demo_folder())
        if not settings.is_development():
            raise Refused(f"ENV={settings.ENV.strip()!r} is not development - the demo seed runs only there")
        problems = settings.key_problems()
        if problems:
            raise Refused("; ".join(problems) + " - the demo needs this install's own keys in backend/.env "
                          "(backend/scripts/make_local_secrets.py writes them)")
    except Refused as e:
        print(f"demo seed: refused - {e}. Nothing was written.", file=sys.stderr)
        return 1
    path.parent.mkdir(exist_ok=True)
    try:
        with _this_start_alone(path.parent):
            done = _prepared(path) if path.exists() else _made_new(path)
    except (Refused, demo_kept.Refused) as e:
        print(f"demo seed: refused - {e}. Nothing was written.", file=sys.stderr)
        return 1
    except (CryptoError, Unfinished) as e:        # a CryptoError's words name the setting, never a key
        print(f"demo seed: {e}", file=sys.stderr)
        return 1
    _say(path, done)
    return 0


if __name__ == "__main__":
    sys.exit(main())
