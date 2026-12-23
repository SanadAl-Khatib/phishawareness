"""The demo database's seed (Phase 9c, L2 - PLAN_PHASE9C_BUILD.md section 6; decisions 8 (1), 32 (2),
39 (1), 41 (1); SR-07, SR-13, N3115; design calls N3180-N3183, N3188-N3189): backend/scripts/demo_seed.py,
which Start-Demo.bat runs at every start. Its history's sends (L3) have their own tests,
test_demo_seed_sends.py.

Its command line writes only the demo database - the SQLite file phishawareness-demo.db in the demo
folder (<repo>/demo, or DEMO_DIR), compared as resolved paths - in development, under the install's own
keys: never the real backend/phishawareness.db, a preview copy or anything else DATABASE_URL names. Its
function adds what is missing, and never a console account, a two-step secret, the AI provider row or a
tick.

Every database these tests open is a scratch file under the run's own temp folder - never the real, a
preview or the demo database (the demo database holds the user's password, two-step secret and Claude
key: 4.11). The refusals of the real database's shape are asked of the guard, which opens nothing, with
paths of that shape in a scratch folder - so a guard broken by a mutant could only ever reach a scratch
file."""
import importlib.util
import os
import re
import subprocess
import sys
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from alembic.script import ScriptDirectory
from cryptography.fernet import Fernet
from sqlalchemy import String, create_engine, delete, func, select, text, type_coerce
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.db import models as m
from app.db.base import Base
from app.db.migrate import alembic_config
from app.synthetic import generate_dataset
from app.synthetic.generator import FIRST, LAST

BACKEND = Path(__file__).resolve().parents[2]
SCRIPT = BACKEND / "scripts" / "demo_seed.py"


def _load():
    spec = importlib.util.spec_from_file_location("demo_seed_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod                 # a dataclass looks its module up
    spec.loader.exec_module(mod)
    return mod


ds = _load()

DEMO = "phishawareness-demo.db"
MANAGER_LEVELS = {"Manager", "Director", "Exec"}
# what the seed writes, and nothing else (the organisation's own rows; its audit row)
WRITTEN = {"tenants", "employees", "campaigns", "campaign_targets", "interaction_events",
           "campaign_scores", "employee_scores", "company_profiles", "company_events", "audit_log"}
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")            # secrets.token_urlsafe(32)


@pytest.fixture
def scratch(fresh_db):
    """A session on a new, migrated scratch database of this test's own (conftest's fresh_db)."""
    with sessionmaker(bind=fresh_db, autoflush=False, expire_on_commit=False)() as db:
        yield db


def _counts(db) -> dict[str, int]:
    return {t.name: db.execute(select(func.count()).select_from(t)).scalar()
            for t in Base.metadata.sorted_tables}


def _url(path: Path) -> str:
    return f"sqlite:///{path.as_posix()}"


# --- the demo database: its fixed name, in the demo folder ---------------------------------------------
def test_the_demo_database_has_a_fixed_name_in_the_demo_folder():
    assert ds.DEMO_DB_NAME == DEMO
    assert ds.REPO == BACKEND.parent
    assert ds.demo_folder({}) == BACKEND.parent / "demo"
    assert ds.demo_folder({"DEMO_DIR": "   "}) == BACKEND.parent / "demo"           # blank is unset
    # the main session's dry run puts the demo folder elsewhere (L1, BD-04)
    assert ds.demo_folder({"DEMO_DIR": "X:/scratch/demo_dry"}) == Path("X:/scratch/demo_dry")
    assert ds.demo_folder({"DEMO_DIR": " X:/scratch/demo_dry "}) == Path("X:/scratch/demo_dry")


def test_the_guard_takes_the_demo_folders_file(tmp_path, monkeypatch):
    folder = tmp_path / "demo"
    expected = (folder / DEMO).resolve()
    assert ds.demo_database(_url(folder / DEMO), folder) == expected
    assert ds.demo_database(f"sqlite+pysqlite:///{(folder / DEMO).as_posix()}", folder) == expected
    # compared as resolved paths: another spelling of the same file is the same file
    assert ds.demo_database(_url(folder / "sub" / ".." / DEMO), folder) == expected
    monkeypatch.chdir(tmp_path)
    assert ds.demo_database(f"sqlite:///./demo/{DEMO}", folder) == expected
    assert ds.demo_database(_url(folder / DEMO), Path("demo")) == expected


@pytest.mark.parametrize("url", [
    "sqlite:///./phishawareness.db",                 # the settings' default: run from backend/, the real one
    "sqlite:///{tmp}/backend/phishawareness.db",     # the real install's database, by its shape
    "sqlite:///{tmp}/portal/portal.db",
    "sqlite:///{tmp}/preview/phishawareness.db",     # a preview copy
    "sqlite:///{tmp}/elsewhere/phishawareness-demo.db",   # the demo's name, in another folder
    "sqlite:///{tmp}/demo/phishawareness-demo.db.kept",
    "sqlite:///{tmp}/demo/other.db",
    "sqlite:///{tmp}/demo/phishawareness-demo.db?mode=ro",
    "sqlite:///file:{tmp}/demo/phishawareness-demo.db?mode=rwc&uri=true",
    "sqlite://",
    "sqlite:///:memory:",
    "sqlite://localhost/{tmp}/demo/phishawareness-demo.db",
    "SQLITE:///{tmp}/demo/phishawareness-demo.db",
    "postgresql+psycopg2://demo:hunter2-not-real@localhost:5432/phishawareness",
    "postgresql://localhost/phishawareness-demo.db",
    "postgresql:///{tmp}/demo/phishawareness-demo.db",    # another kind of database, by the demo's path
    "mysql://demo@localhost/phishawareness",
    "nonsense",
    "",
])
def test_the_guard_refuses_every_other_database(tmp_path, monkeypatch, url):
    """SR-07: the command refuses the default URL, the real database's file and a Postgres URL - and every
    other address that is not the demo folder's file. Nothing is opened: the guard only reads the address
    and resolves the path."""
    monkeypatch.chdir(tmp_path)                      # "./phishawareness.db" here is a scratch path
    with pytest.raises(ds.Refused) as refused:
        ds.demo_database(url.replace("{tmp}", tmp_path.as_posix()), tmp_path / "demo")
    assert "hunter2" not in str(refused.value)        # an address's password is never said
    assert not any(tmp_path.iterdir())               # and nothing was made


@pytest.mark.parametrize(("folder", "name"), [("backend", "phishawareness.db"), ("portal", "portal.db")])
def test_whatever_demo_dir_says_a_real_databases_name_is_refused(tmp_path, folder, name):
    """DEMO_DIR may move the demo folder (the dry run), but never the name: with the folder set to the
    real install's own, its database still does not match."""
    with pytest.raises(ds.Refused):
        ds.demo_database(_url(tmp_path / folder / name), tmp_path / folder)


def test_a_demo_file_that_is_also_another_file_is_refused(tmp_path, monkeypatch):
    """A link in the demo folder's place could lead to another database: a hard link (a second name of
    the same file) and a symbolic link (a file that resolves under another name) are refused."""
    folder, other = tmp_path / "demo", tmp_path / "backend" / "phishawareness.db"
    folder.mkdir()
    other.parent.mkdir()
    other.write_bytes(b"scratch")
    os.link(other, folder / DEMO)                    # a hard link: needs no privilege
    with pytest.raises(ds.Refused, match="another name"):
        ds.demo_database(_url(folder / DEMO), folder)
    (folder / DEMO).unlink()
    # a symbolic link, as the file system resolves it (Windows lets only some accounts make one)
    real = ds._resolved
    monkeypatch.setattr(ds, "_resolved", lambda p: other if Path(p).name == DEMO else real(p))
    with pytest.raises(ds.Refused, match="link"):
        ds.demo_database(_url(folder / DEMO), folder)


def test_a_symbolic_link_in_the_demo_folders_place_is_refused(tmp_path):
    folder, other = tmp_path / "demo", tmp_path / "backend" / "phishawareness.db"
    folder.mkdir()
    other.parent.mkdir()
    other.write_bytes(b"scratch")
    try:
        os.symlink(other, folder / DEMO)
    except OSError:
        pytest.skip("this account may not make symbolic links")
    with pytest.raises(ds.Refused):
        ds.demo_database(_url(folder / DEMO), folder)


def test_the_seeds_engine_is_on_the_checked_file_and_hides_its_parameters(tmp_path):
    """Its own engine (as rotate_encryption_key.py's): in development the app's shows a failed statement's
    values - the encrypted token and the people's addresses."""
    eng = ds._engine(tmp_path / DEMO)
    try:
        assert eng.url.database == (tmp_path / DEMO).as_posix() and eng.hide_parameters is True
    finally:
        eng.dispose()


# --- development only -----------------------------------------------------------------------------------
@pytest.mark.parametrize("env", ["production", "prod", "staging", "", "developments"])
def test_the_seed_runs_only_in_development(scratch, monkeypatch, env):
    monkeypatch.setattr(settings, "ENV", env)
    with pytest.raises(ds.Refused, match="development"):
        ds.seed(scratch)
    assert set(_counts(scratch).values()) == {0}


# --- the command: every check before anything is opened ------------------------------------------------
@pytest.fixture
def demo_dir(tmp_path, monkeypatch):
    """A scratch demo folder (as the dry run's DEMO_DIR) whose file DATABASE_URL names, in development,
    with keys of this install's own - the command's own conditions."""
    folder = tmp_path / "demo"
    monkeypatch.setenv("DEMO_DIR", str(folder))
    monkeypatch.setattr(settings, "DATABASE_URL", _url(folder / DEMO))
    monkeypatch.setattr(settings, "ENV", "development")
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", "")
    return folder


@pytest.mark.parametrize(("change", "said"), [
    (("DATABASE_URL", "sqlite:///{tmp}/elsewhere/phishawareness.db"), "DATABASE_URL"),
    (("DATABASE_URL", "postgresql://demo:hunter2-not-real@localhost/phishawareness"), "DATABASE_URL"),
    (("ENV", "production"), "development"),
    (("ENCRYPTION_KEY", "FXPBSe4qk56uo9FnmzrI6wqXj4YjnEdOKHeJiipZqiM="), "ENCRYPTION_KEY"),   # published
    (("SECRET_KEY", "dev-only-change-me"), "SECRET_KEY"),                                      # published
    (("SECRET_KEY", "short-but-not-published"), "SECRET_KEY is shorter"),
    (("ENCRYPTION_OLD_KEYS", "JtPEm73SDlQUbkhEOtyiUrb5csd-3OTetBCSIGjvGPM="), "ENCRYPTION_OLD_KEYS"),
])
def test_the_command_refuses_before_it_opens_anything(tmp_path, demo_dir, monkeypatch, capsys, change, said):
    name, value = change
    monkeypatch.setattr(settings, name, value.replace("{tmp}", tmp_path.as_posix()))
    assert ds.main([]) == 1
    out, err = capsys.readouterr()
    assert said in err and "Nothing was written" in err and out == ""
    if name.endswith(("KEY", "KEYS")):
        assert value not in err                         # a key's value is never said
    assert "hunter2" not in err
    assert list(tmp_path.iterdir()) == []              # no folder, no file


def test_the_command_migrates_the_demo_database_and_seeds_it(demo_dir, capsys):
    assert ds.main([]) == 0
    out, err = capsys.readouterr()
    assert (demo_dir / DEMO).is_file() and err == ""
    assert f"the demo database is {(demo_dir / DEMO).resolve()}" in out
    assert "added the demo organisation" in out
    assert "added its profile, its own beacon token, its events" in out
    eng = create_engine(_url(demo_dir / DEMO))
    try:
        with eng.connect() as conn:
            head = ScriptDirectory.from_config(alembic_config(conn)).get_current_head()
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == head
            assert conn.execute(select(m.Tenant.name).where(m.Tenant.id == ds.DEMO_TENANT_ID)).scalar() \
                == ds.DEMO_NAME
            token = conn.execute(select(m.Tenant.ingest_token)).scalar()      # under the command's own key
    finally:
        eng.dispose()
    assert TOKEN.fullmatch(token) and token not in out    # never said
    assert ds.main([]) == 0                             # at every start: the second adds nothing
    assert "nothing was missing" in capsys.readouterr().out


def test_the_command_runs_as_the_launcher_runs_it(tmp_path):
    """From backend/, as `python scripts\\demo_seed.py` - its own environment, no backend/.env (USE_DOTENV=0,
    as every test's): a scratch demo folder is migrated and seeded; a same-named database elsewhere is
    refused and never made."""
    folder = tmp_path / "demo"
    env = {**os.environ, "USE_DOTENV": "0", "ENV": "development", "DEMO_DIR": str(folder),
           "DATABASE_URL": _url(folder / DEMO), "ENCRYPTION_KEY": Fernet.generate_key().decode(),
           "ENCRYPTION_OLD_KEYS": "", "UPKEEP": "0"}
    run = subprocess.run([sys.executable, "scripts/demo_seed.py"], cwd=BACKEND, env=env,
                         capture_output=True, text=True, timeout=300)
    assert run.returncode == 0, run.stdout + run.stderr
    assert "added the demo organisation" in run.stdout and (folder / DEMO).is_file()
    elsewhere = tmp_path / "elsewhere" / "phishawareness.db"
    run = subprocess.run([sys.executable, "scripts/demo_seed.py"], cwd=BACKEND,
                         env={**env, "DATABASE_URL": _url(elsewhere)}, capture_output=True, text=True,
                         timeout=300)
    assert run.returncode == 1 and "refused" in run.stderr and not elsewhere.parent.exists()


def test_the_command_takes_no_option_and_runs_with_docstrings_stripped():
    """python -OO drops docstrings (review PY nit): its --help is its own text. It takes no option: none
    names another database (SR-07)."""
    env = {**os.environ, "USE_DOTENV": "0", "COLUMNS": "300"}      # one line: no word cut at a hyphen
    run = subprocess.run([sys.executable, "-OO", "scripts/demo_seed.py", "--help"], cwd=BACKEND, env=env,
                         capture_output=True, text=True, timeout=60)
    assert run.returncode == 0 and "phishawareness-demo.db" in run.stdout, run.stderr
    assert [line for line in run.stdout.splitlines() if line.strip().startswith("-")] \
        == ["  -h, --help  show this help message and exit"]


# --- the demo organisation --------------------------------------------------------------------------------
def test_the_seed_adds_the_demo_organisation_with_its_people_and_history(scratch):
    now = datetime.now(timezone.utc)
    done = ds.seed(scratch)
    assert done.added[0] == "organisation"
    tid = ds.DEMO_TENANT_ID
    assert uuid.UUID(tid).version == 5 and str(uuid.UUID(tid)) == tid
    assert scratch.execute(select(m.Tenant.name).where(m.Tenant.id == tid)).scalar() == ds.DEMO_NAME
    people = scratch.query(m.Employee).filter_by(tenant_id=tid).all()
    assert len(people) == ds.PEOPLE == 60 and all(p.active for p in people)
    # a made-up organisation on a reserved domain (decision 5: a run reaches only those)
    assert {p.email.rsplit("@", 1)[1] for p in people} == {"northwind.example"}
    campaigns = scratch.query(m.Campaign).filter_by(tenant_id=tid).all()
    assert len(campaigns) == ds.CAMPAIGNS == 8
    assert {c.status for c in campaigns} == {m.CampaignStatus.completed}
    # backdated: the generator's 2 to 150 days before the seed
    assert all(now - timedelta(days=151) < c.created_at < now - timedelta(days=1) for c in campaigns)
    # what the people did - the sends the seed adds beside it (L3) are not among them
    events = (scratch.query(m.InteractionEvent).filter_by(tenant_id=tid)
              .filter(m.InteractionEvent.event_type != m.EventType.sent).count())
    assert events > 100 and (done.people, done.campaigns, done.interaction_events) == (60, 8, events)
    # the generator's history with the fixed seed: the same campaigns, targets and events
    made = generate_dataset(n_employees=60, n_campaigns=8, seed=ds.GENERATOR_SEED, now=now)
    assert ds.GENERATOR_SEED == 9302
    assert sorted((c.name, c.tier, c.attack_vector.value) for c in campaigns) \
        == sorted((c.name, c.tier, c.vector) for c in made.campaigns)
    assert scratch.query(m.CampaignTarget).filter_by(tenant_id=tid).count() == len(made.assigned)
    assert events == len(made.events)
    assert sorted(p.email for p in people) == sorted(e.email for e in made.employees)


def test_every_staff_member_has_a_manager_on_file(scratch):
    """So Tier 3 is real for each of them (decision 39 (1)'s seed; N3181): a manager-level person of the
    roster - their own department's when it has one."""
    ds.seed(scratch)
    people = scratch.query(m.Employee).filter_by(tenant_id=ds.DEMO_TENANT_ID).all()
    by_email = {p.email: p for p in people}
    staff = [p for p in people if p.seniority_level == m.SeniorityLevel.Staff]
    assert len(staff) > 20
    for person in staff:
        manager = by_email[person.manager_email]
        assert manager.seniority_level.value in MANAGER_LEVELS and manager is not person
        departments_managers = [p for p in people if p.department == person.department
                                and p.seniority_level.value in MANAGER_LEVELS]
        if departments_managers:
            assert manager.department == person.department
    # the generator itself leaves some without one - the seed filled them
    made = generate_dataset(n_employees=60, n_campaigns=8, seed=ds.GENERATOR_SEED)
    assert [e for e in made.employees if e.seniority_level == "Staff" and not e.manager_email]


def test_the_rule_for_a_staff_member_without_a_manager():
    """Their department's first manager-level person in the generator's order; with none in the
    department, the organisation's most senior (an Exec before a Director before a Manager)."""
    from app.synthetic.generator import SynEmployee

    def person(i, dept, level, manager=None):
        return SynEmployee(f"e{i}", f"P {i}", f"p{i}@northwind.example", dept, "t", level, manager, 0.5)

    people = [person(0, "HR", "Manager"), person(1, "IT", "Director"), person(2, "HR", "Staff"),
              person(3, "HR", "Manager"), person(4, "IT", "Exec"), person(5, "Sales", "Staff"),
              person(6, "Legal", "Staff", "p3@northwind.example"), person(7, "IT", "Manager")]
    ds.manager_for_every_staff_member(people)
    assert [p.manager_email for p in people] == [
        None, None, "p0@northwind.example", None, None, "p4@northwind.example", "p3@northwind.example", None]
    with pytest.raises(RuntimeError):
        ds.manager_for_every_staff_member([person(0, "HR", "Staff")])


def test_one_department_has_at_most_ten_active_people_for_a_department_run(scratch):
    """At most 10 people a run (decisions 5, 7): a department run needs a department that small - with a
    manager and staff in it, so its Tier 3 draft is real too. The seed says which."""
    done = ds.seed(scratch)
    rows = scratch.query(m.Employee).filter_by(tenant_id=ds.DEMO_TENANT_ID, active=True).all()
    sizes = Counter(p.department for p in rows)
    small = {d for d, n in sizes.items() if 1 <= n <= 10}
    assert small
    name, size = done.department
    assert name in small and size == sizes[name] == max(sizes[d] for d in small)
    levels = {p.seniority_level.value for p in rows if p.department == name}
    assert "Staff" in levels and levels & MANAGER_LEVELS


def test_the_organisations_scores_are_computed_and_stored_as_recompute_does(scratch):
    """N3182 - as "Load sample data" is followed by Recompute in the console: the demo opens with scores."""
    ds.seed(scratch)
    from app.scoring.service import score_tenant_from_db
    employees, _ = score_tenant_from_db(scratch, ds.DEMO_TENANT_ID)
    stored = {r.employee_id: r.hrs for r in scratch.query(m.EmployeeScoreRow)
              .filter_by(tenant_id=ds.DEMO_TENANT_ID)}
    assert len(stored) == len(employees) > 40
    # read again a moment later: the decay (a 180-day half-life) has moved them by a hair at most
    assert all(abs(stored[eid] - s.hrs) < 0.01 for eid, s in employees.items())
    assert scratch.query(m.CampaignScoreRow).filter_by(tenant_id=ds.DEMO_TENANT_ID).count() > 100


# --- idempotent; only its own tables; never an account, a two-step secret or the AI provider ----------
def test_the_seed_is_idempotent(scratch):
    first = ds.seed(scratch)
    before = _counts(scratch)
    people = sorted(scratch.execute(select(m.Employee.id)).scalars())
    again = ds.seed(scratch)
    assert first.added and again.added == []
    assert _counts(scratch) == before
    assert sorted(scratch.execute(select(m.Employee.id)).scalars()) == people
    assert (again.people, again.campaigns, again.interaction_events) \
        == (first.people, first.campaigns, first.interaction_events)


def test_the_seed_writes_only_its_own_tables(scratch):
    """No row of `users`, the two-step tables (`user_totp`, `recovery_codes`), `ai_provider` or a tick
    (`ai_provider_tenants` - N3115: the super admin ticks at the key sitting), nor any other table but the
    organisation's own and its audit row."""
    ds.seed(scratch)
    written = {name for name, n in _counts(scratch).items() if n}
    assert written == WRITTEN
    for name in ("users", "user_totp", "recovery_codes", "ai_provider", "ai_provider_tenants",
                 "setup_codes", "auth_sessions", "account_links", "service_tokens"):
        assert _counts(scratch)[name] == 0, name


def _set_up_by_the_user(db):
    """What the user sets up in the demo database at the key sitting: the super admin with two-step
    sign-in, the AI provider's row with a key, the demo organisation ticked - and a new name for it."""
    admin = m.User(email="admin@northwind.example", role=m.UserRole.super_admin, password_hash="not-a-hash",
                   status=m.UserStatus.active)
    db.add(admin)
    db.flush()
    db.add(m.UserTotp(user_id=admin.id, secret="JBSWY3DPEHPK3PXP", confirmed_at=m._now()))
    db.add(m.RecoveryCode(user_id=admin.id, code_hash="0" * 64))
    db.add(m.AIProvider(api_key="test-only-not-a-real-key", key_set_by=admin.email, per_run_cap=7))
    db.add(m.AIProviderTenant(tenant_id=ds.DEMO_TENANT_ID, ticked_by=admin.email))
    db.execute(text("UPDATE tenants SET name = 'Northwind (renamed)' WHERE id = :t"),
               {"t": ds.DEMO_TENANT_ID})
    db.commit()


def _their_rows(db):
    key = type_coerce(m.AIProvider.api_key, String())
    return {
        "users": db.execute(select(m.User.__table__)).all(),
        "user_totp": db.execute(select(m.UserTotp.__table__)).all(),
        "recovery_codes": db.execute(select(m.RecoveryCode.__table__)).all(),
        "ai_provider": db.execute(select(m.AIProvider.id, m.AIProvider.model, m.AIProvider.per_run_cap,
                                         m.AIProvider.key_set_by, key)).all(),
        "ai_provider_tenants": db.execute(select(m.AIProviderTenant.__table__)).all(),
        "name": db.execute(select(m.Tenant.name)).all(),
    }


def test_a_later_start_leaves_what_the_user_set_up(scratch):
    """decision 8 (1): the seed's later parts reach the demo database made at the key sitting, never
    touching the super admin, the two-step sign-in or the key; the organisation is found by its id."""
    ds.seed(scratch)
    _set_up_by_the_user(scratch)
    before, counts = _their_rows(scratch), _counts(scratch)
    assert before["name"] == [("Northwind (renamed)",)] and len(before["ai_provider"]) == 1
    assert ds.seed(scratch).added == []
    assert _their_rows(scratch) == before and _counts(scratch) == counts


def test_the_seed_never_reads_the_organisations_secrets(scratch):
    """A secret of the organisation's that this server cannot read (another ENCRYPTION_KEY) does not
    stop a later start: the seed reads the organisation by its columns, never the whole row (F1)."""
    ds.seed(scratch)
    other = Fernet(Fernet.generate_key()).encrypt(b"another install's secret").decode()
    scratch.execute(text("UPDATE tenants SET webhook_secret = :s WHERE id = :t"),
                    {"s": other, "t": ds.DEMO_TENANT_ID})
    scratch.commit()
    assert ds.seed(scratch).added == []


def test_the_seed_says_what_it_added_in_the_audit_log(scratch):
    """N3188's row: what was added and how much - never a secret; none when nothing was."""
    done = ds.seed(scratch)
    rows = scratch.query(m.AuditLog).filter_by(tenant_id=ds.DEMO_TENANT_ID).all()
    assert len(rows) == 1
    row = rows[0]
    assert (row.actor, row.action) == ("demo-seed", "demo_seed")
    assert row.detail == {"added": ["organisation", "sends", "profile", "beacon token", "company events"],
                          "people": 60, "campaigns": 8, "interaction_events": done.interaction_events,
                          "sends": 348, "company_events": 4}
    assert done.added == row.detail["added"]
    ds.seed(scratch)
    assert scratch.query(m.AuditLog).filter_by(tenant_id=ds.DEMO_TENANT_ID).count() == 1


@pytest.mark.parametrize("breaks", ["score_tenant_from_db", "persist_scores"])
def test_a_failed_seed_writes_nothing(scratch, monkeypatch, breaks):
    """One transaction: the organisation, its people, history, scores and audit row - or none of them
    (a later start then adds it all)."""
    def broken(*_a, **_k):
        raise RuntimeError("scoring broke")
    monkeypatch.setattr(ds, breaks, broken)
    with pytest.raises(RuntimeError, match="scoring broke"):
        ds.seed(scratch)
    assert set(_counts(scratch).values()) == {0}
    monkeypatch.undo()
    assert ds.seed(scratch).added == ["organisation", "sends", "profile", "beacon token", "company events"]


# --- its profile, its own beacon token, its events: what Claude is given (decision 39 (1); SR-13) ------
def test_the_seed_adds_the_organisations_profile(scratch):
    """Industry, language "en" (CompanyProfile.locale - TR-28) and a sending domain on a reserved domain;
    nothing of its people (no key contacts)."""
    assert "profile" in ds.seed(scratch).added
    profiles = scratch.query(m.CompanyProfile).filter_by(tenant_id=ds.DEMO_TENANT_ID).all()
    assert len(profiles) == 1
    profile = profiles[0]
    assert (profile.org_name, profile.industry, profile.locale) \
        == (ds.DEMO_NAME, "Wholesale trading and logistics", "en")
    # RFC 2606's reserved .example, as every address of a run must be (decision 5) - not the people's own
    assert profile.sending_domain == "northwind-it.example"
    assert profile.key_contacts is None and profile.logo_url is None and profile.footer_style is None


def test_the_organisation_has_a_beacon_token_of_its_own(scratch, monkeypatch):
    """SR-13: its landing page embeds the organisation's own token, never the server-wide
    BEACON_INGEST_TOKEN of backend/.env (in development shared_credential_allowed always holds); stored
    encrypted; kept at a later start."""
    monkeypatch.setattr(settings, "BEACON_INGEST_TOKEN", "the-server-wide-token-of-backend-env")
    assert "beacon token" in ds.seed(scratch).added
    where = m.Tenant.id == ds.DEMO_TENANT_ID
    stored = scratch.execute(select(type_coerce(m.Tenant.ingest_token, String())).where(where)).scalar()
    token = scratch.execute(select(m.Tenant.ingest_token).where(where)).scalar()
    assert stored.startswith("gAAAAA") and token not in stored                  # Fernet, at rest
    assert TOKEN.fullmatch(token) and token != settings.BEACON_INGEST_TOKEN
    ds.seed(scratch)
    assert scratch.execute(select(m.Tenant.ingest_token).where(where)).scalar() == token    # never rotated


def test_the_organisations_events_are_made_up_with_no_personal_names(scratch):
    """Three or four, each with a title, description, tags and a date - the context a draft may use. No
    person's name (none of the generator's names, nor of the seeded people), no address, no link: their
    text goes to Claude (4.3)."""
    done = ds.seed(scratch)
    events = scratch.query(m.CompanyEvent).filter_by(tenant_id=ds.DEMO_TENANT_ID).all()
    assert 3 <= len(events) == len(ds.EVENTS) == done.company_events <= 4
    people = scratch.query(m.Employee.full_name).filter_by(tenant_id=ds.DEMO_TENANT_ID).all()
    names = {w.lower() for w in FIRST + LAST} | {w.lower() for (full,) in people for w in full.split()}
    assert len(names) > 25
    now = datetime.now(timezone.utc)
    for event in events:
        assert event.title and event.description and event.tags and event.event_date is not None
        assert now - timedelta(days=60) < event.event_date < now + timedelta(days=60)
        words = " ".join([event.title, event.description, *event.tags])
        assert not set(re.findall(r"[a-z]+", words.lower())) & names, event.title
        assert "@" not in words and "http" not in words and "www" not in words, event.title


def test_a_later_start_adds_only_the_parts_the_organisation_lacks(scratch):
    """decision 8 (1): what is missing - its profile, its token (none, or ""), an event by its title - and
    nothing else: the people, the history, the other events stay as they are."""
    ds.seed(scratch)
    tid = ds.DEMO_TENANT_ID
    kept = sorted(scratch.execute(select(m.CompanyEvent.id, m.CompanyEvent.title)
                                  .where(m.CompanyEvent.tenant_id == tid)).all())
    gone = kept.pop(1)
    scratch.execute(delete(m.CompanyProfile).where(m.CompanyProfile.tenant_id == tid))
    scratch.execute(delete(m.CompanyEvent).where(m.CompanyEvent.id == gone.id))
    scratch.execute(text("UPDATE tenants SET ingest_token = '' WHERE id = :t"), {"t": tid})
    scratch.commit()
    before = _counts(scratch)
    done = ds.seed(scratch)
    assert done.added == ["profile", "beacon token", "company events"]
    after = _counts(scratch)
    assert after == {**before, "company_profiles": 1, "company_events": 4,
                     "audit_log": before["audit_log"] + 1}
    events = scratch.execute(select(m.CompanyEvent.id, m.CompanyEvent.title)
                             .where(m.CompanyEvent.tenant_id == tid)).all()
    assert set(kept) < set(events) and {t for _, t in events} == {t for t, *_ in ds.EVENTS}
    row = scratch.query(m.AuditLog).order_by(m.AuditLog.created_at.desc()).first()
    assert row.detail == {"added": ["profile", "beacon token", "company events"], "company_events": 1}
    assert TOKEN.fullmatch(scratch.execute(select(m.Tenant.ingest_token)).scalar())


def test_a_token_this_server_cannot_read_is_kept(scratch):
    """Read from what the column stores, never decrypted (as Integration's _secrets_set): a token under
    another ENCRYPTION_KEY is a token set - the seed neither fails on it nor replaces it."""
    ds.seed(scratch)
    other = Fernet(Fernet.generate_key()).encrypt(b"another install's token").decode()
    scratch.execute(text("UPDATE tenants SET ingest_token = :s WHERE id = :t"),
                    {"s": other, "t": ds.DEMO_TENANT_ID})
    scratch.commit()
    assert ds.seed(scratch).added == []
    stored = scratch.execute(select(type_coerce(m.Tenant.ingest_token, String()))).scalar()
    assert stored == other
