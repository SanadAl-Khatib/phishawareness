"""The demo's start, by itself, twice at once, cut short (Phase 9c, H-c - the final review's s5-scores-1 and
s5-scores-2; design calls N3695, N3696): what backend/scripts/demo_seed.py, which Start-Demo.bat runs at
every start, does around its migration and its seed.

- One start at a time prepares the demo database: one lock around the migration and the seed. A second start
  says that another is preparing it, and ends. The lock is the operating system's own, so a start that was
  killed never leaves it.
- A new demo database is made beside the demo's name and takes it only when it is whole. A start cut short is
  simply started again: what it had made is set aside with its date, never deleted. A database at the demo's
  own name is never set aside by a start, whatever is in it.

Every database here is a scratch file under the run's own temp folder, standing for the demo folder - never
the demo's own (the user's: 4.11)."""
import importlib.util
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, func, select, text

from app.config import settings
from app.db import models as m
from app.db.base import Base
from app.db.migrate import alembic_config
from app.tests.side_files import names

BACKEND = Path(__file__).resolve().parents[2]
SCRIPT = BACKEND / "scripts" / "demo_seed.py"
DEMO, NEW, LOCK = "phishawareness-demo.db", "phishawareness-demo.new.db", "demo-start.lock"
SENDS = 348                        # one for each target of the made-up history (test_demo_seed_sends.py)
BEFORE_THE_AUDIT_LOG_IS_REBUILT = "e1f2a3b4c5d6"      # the migration after it rebuilds audit_log


def _load():
    spec = importlib.util.spec_from_file_location("demo_seed_for_its_start", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod                 # a dataclass looks its module up
    spec.loader.exec_module(mod)
    return mod


ds = _load()


@pytest.fixture
def demo_dir(tmp_path, monkeypatch):
    """A scratch demo folder whose file DATABASE_URL names, in development, under keys of its own - for this
    process and for the ones it starts."""
    folder = tmp_path / "demo folder"
    key = Fernet.generate_key().decode()
    for name, value in {"DEMO_DIR": str(folder), "DATABASE_URL": f"sqlite:///{(folder / DEMO).as_posix()}",
                        "ENV": "development", "ENCRYPTION_KEY": key, "ENCRYPTION_OLD_KEYS": "",
                        "SECRET_KEY": settings.SECRET_KEY, "USE_DOTENV": "0", "UPKEEP": "0"}.items():
        monkeypatch.setenv(name, value)
        if hasattr(settings, name):
            monkeypatch.setattr(settings, name, value)
    return folder


def _start() -> subprocess.CompletedProcess:
    """Another start: the script in a process of its own, as Start-Demo.bat runs it."""
    return subprocess.run([sys.executable, "scripts/demo_seed.py"], cwd=BACKEND, capture_output=True,
                          text=True, timeout=300)


# a start that ends without a word at the given moment - its window closed, its process killed, the power gone
_CUT_SHORT = f"""
import importlib.util, os, sys
sys.path.insert(0, os.getcwd())
from alembic import command
from app.db.migrate import alembic_config
spec = importlib.util.spec_from_file_location("demo_seed_cut_short", r"{SCRIPT}")
ds = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = ds
spec.loader.exec_module(ds)
real_seed = ds.seed

def half_migrated(engine):
    with engine.connect() as conn:
        command.upgrade(alembic_config(conn), "{BEFORE_THE_AUDIT_LOG_IS_REBUILT}")
        conn.exec_driver_sql("CREATE TABLE _alembic_tmp_audit_log (id TEXT)")
        conn.commit()
        os._exit(9)

def seeded(db):
    real_seed(db)
    os._exit(9)

def held(_engine):
    print("held", flush=True)
    sys.stdin.read()

name, moment = {{"while it migrates": ("migrate_to_head", half_migrated),
                 "once it is seeded": ("seed", seeded), "never": ("migrate_to_head", held)}}[sys.argv[1]]
setattr(ds, name, moment)
ds.main([])
"""


def _cut_short(moment: str) -> None:
    run = subprocess.run([sys.executable, "-c", _CUT_SHORT, moment], cwd=BACKEND, capture_output=True,
                         text=True, timeout=300)
    assert run.returncode == 9, run.stdout + run.stderr


def _engine(folder: Path):
    return create_engine(f"sqlite:///{(folder / DEMO).as_posix()}")


def _is_whole(folder: Path) -> None:
    """The demo's database: at the newest migration, sound, the organisation in it once, its sends once."""
    eng = _engine(folder)
    try:
        with eng.connect() as conn:
            head = ScriptDirectory.from_config(alembic_config(conn)).get_current_head()
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalars().all() == [head]
            assert conn.exec_driver_sql("PRAGMA quick_check").all() == [("ok",)]
            assert conn.execute(select(m.Tenant.id)).scalars().all() == [ds.DEMO_TENANT_ID]
            sent = select(func.count()).where(m.InteractionEvent.event_type == m.EventType.sent)
            assert conn.execute(sent).scalar() == SENDS
    finally:
        eng.dispose()


def _older(folder: Path) -> None:
    """The demo's database as the version before the newest migration left it."""
    assert ds.main([]) == 0
    eng = _engine(folder)
    try:
        with eng.connect() as conn:
            command.downgrade(alembic_config(conn), "-1")
            conn.commit()
    finally:
        eng.dispose()


def _others(folder: Path) -> list[str]:
    """What is in the folder beside the demo's database and the lock's file."""
    return [name for name in names(folder) if name not in (DEMO, LOCK)]


# --- two starts at once -------------------------------------------------------------------------------------
@pytest.mark.parametrize("step", ["migrate_to_head", "seed"])
@pytest.mark.parametrize("older", [False, True], ids=["a new demo database", "a migration pending"])
def test_a_second_start_says_that_another_prepares_the_demo_and_ends(demo_dir, monkeypatch, step, older):
    """Start-Demo.bat double-clicked twice (s5-scores-1): the second start ran into the first one's migration
    - a traceback, and advice naming a copy that was already renamed. From the migration's start to the
    seed's end the second is told plainly, and writes nothing; the first goes on as if it were alone."""
    if older:
        _older(demo_dir)
    second, real = [], getattr(ds, step)

    def meanwhile(*args, **kwargs):
        second.append(_start())
        return real(*args, **kwargs)
    monkeypatch.setattr(ds, step, meanwhile)
    assert ds.main([]) == 0
    [told] = second
    assert told.returncode == 1 and told.stdout == ""
    assert "another start of the demo is preparing its database" in told.stderr
    assert "close this window" in told.stderr and "Nothing was written" in told.stderr
    assert "Traceback" not in told.stderr and ".bak" not in told.stderr
    _is_whole(demo_dir)
    copies = _others(demo_dir)
    assert len(copies) == (1 if older else 0) and all(name.startswith(f"{DEMO}.pre-") for name in copies)
    assert _start().returncode == 0                                  # let go at its end


def test_a_start_that_was_killed_leaves_no_lock(demo_dir, capsys):
    """The lock is the operating system's, on the open file of the process that took it: it goes with the
    process. What stays is an empty file, which stops nobody."""
    holder = subprocess.Popen([sys.executable, "-c", _CUT_SHORT, "never"], cwd=BACKEND, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        assert ds.main([]) == 1
        assert "another start of the demo is preparing its database" in capsys.readouterr().err
    finally:
        holder.kill()
        holder.communicate(timeout=60)
    until = time.monotonic() + 10             # Windows may take a moment to give a dead process's lock back
    while (code := ds.main([])) and time.monotonic() < until:
        time.sleep(0.2)
    assert code == 0 and (demo_dir / LOCK).stat().st_size == 0
    _is_whole(demo_dir)


# --- a start cut short --------------------------------------------------------------------------------------
@pytest.mark.parametrize("moment", ["while it migrates", "once it is seeded"])
def test_a_first_start_cut_short_is_simply_started_again(demo_dir, capsys, moment):
    """s5-scores-2: a first start stopped while it made the new database could never be started again - the
    next one met a half-made schema, and its advice led back to it. Nothing half-made ever has the demo's
    name; what the cut start left is set aside with its date, whole as it was left, and said."""
    _cut_short(moment)
    half_made_at_its_name = (demo_dir / DEMO).exists()
    left = {name.removeprefix(NEW): (demo_dir / name).read_bytes() for name in _others(demo_dir)}
    assert ds.main([]) == 0
    assert not half_made_at_its_name and "" in left and set(left) <= {"", "-wal", "-shm"}
    out, err = capsys.readouterr()
    _is_whole(demo_dir)
    [aside] = [name for name in _others(demo_dir) if name.endswith(".bak")]
    assert aside.startswith(f"{NEW}.pre-start-") and aside in out and err == ""
    assert {name.removeprefix(aside): (demo_dir / name).read_bytes() for name in _others(demo_dir)} == left
    assert ds.main([]) == 0                                          # the start after it: nothing left to say
    assert "set aside" not in capsys.readouterr().out and aside in _others(demo_dir)


def test_nothing_has_the_demos_name_until_it_is_whole(demo_dir, monkeypatch):
    seen, migrate, seed = [], ds.migrate_to_head, ds.seed

    def look(real):
        def looked(*args, **kwargs):
            done = real(*args, **kwargs)
            seen.append([name for name in names(demo_dir) if name.endswith(".db")])
            return done
        return looked
    monkeypatch.setattr(ds, "migrate_to_head", look(migrate))
    monkeypatch.setattr(ds, "seed", look(seed))
    assert ds.main([]) == 0
    assert seen == [[NEW], [NEW]] and names(demo_dir) == [LOCK, DEMO]


@pytest.mark.parametrize("breaks", ["migrate_to_head", "seed"])
def test_a_first_start_that_fails_says_what_to_do_and_that_works(demo_dir, monkeypatch, capsys, breaks):
    """A full disk, say. The advice is the last thing said, and following it - start again - makes the
    demo."""
    def broken(*_args, **_kwargs):
        raise RuntimeError("disk full")
    with monkeypatch.context() as patch:
        patch.setattr(ds, breaks, broken)
        assert ds.main([]) == 1
    out, err = capsys.readouterr()
    assert out == "" and "RuntimeError: disk full" in err
    advice = err.strip().splitlines()[-1]
    assert advice.startswith("demo seed: the new demo database was not finished")
    assert NEW in advice and "Double-click Start-Demo.bat again" in advice
    assert not (demo_dir / DEMO).exists()
    assert ds.main([]) == 0
    _is_whole(demo_dir)


def test_a_new_database_another_program_holds_open_is_never_moved_into_place(demo_dir, monkeypatch, capsys):
    """A database viewer on the new file: its last writes may be in the -wal still, which would stay behind.
    It is not moved; once the viewer is closed, a start makes the demo."""
    real, viewers = ds.seed, []

    def seeded(db):
        viewer = sqlite3.connect(demo_dir / NEW, isolation_level=None)
        viewers.append(viewer)
        viewer.execute("BEGIN")
        viewer.execute("SELECT count(*) FROM tenants").fetchone()
        return real(db)
    try:
        with monkeypatch.context() as patch:
            patch.setattr(ds, "seed", seeded)
            assert ds.main([]) == 1
    finally:
        for viewer in viewers:
            viewer.close()
    err = capsys.readouterr().err
    assert "another program has phishawareness-demo.new.db open" in err and "Traceback" not in err
    assert not (demo_dir / DEMO).exists()
    assert ds.main([]) == 0
    _is_whole(demo_dir)


# --- what is never touched ----------------------------------------------------------------------------------
def test_a_database_at_the_demos_name_is_never_set_aside_whatever_it_holds(demo_dir, capsys):
    """An account and a Claude key and no organisation - somebody deleted it: the start adds the organisation
    to that database, as before, and sets nothing aside."""
    assert ds.main([]) == 0
    eng = _engine(demo_dir)
    with eng.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):          # the organisation and all it had
            conn.execute(table.delete())
        conn.execute(text("INSERT INTO users (id, email, role, status, created_at) VALUES "
                          "('u1', 'admin@northwind.example', 'super_admin', 'active', '2026-12-20')"))
        conn.execute(text("INSERT INTO ai_provider (id, api_key, updated_at) "
                          "VALUES ('install', 'a-token-of-the-users', '2026-12-20')"))
    eng.dispose()
    capsys.readouterr()
    assert ds.main([]) == 0
    assert "added the demo organisation" in capsys.readouterr().out and _others(demo_dir) == []
    _is_whole(demo_dir)
    eng = _engine(demo_dir)
    with eng.connect() as conn:
        assert conn.execute(text("SELECT id FROM users")).all() == [("u1",)]
        assert conn.execute(text("SELECT api_key FROM ai_provider")).all() == [("a-token-of-the-users",)]
    eng.dispose()


def test_a_wal_left_without_its_database_is_set_aside_not_replayed(demo_dir, capsys):
    """The demo's file deleted by hand and its -wal left: beside the new database it would be replayed onto
    it."""
    demo_dir.mkdir()
    code = ("import os, sqlite3, sys\n"
            "con = sqlite3.connect(sys.argv[1])\n"
            "con.execute('PRAGMA journal_mode=WAL')\n"
            "con.execute('PRAGMA wal_autocheckpoint=0')\n"
            "con.execute('CREATE TABLE stale (x TEXT)')\n"
            "con.commit()\n"
            "os._exit(0)\n")
    subprocess.run([sys.executable, "-c", code, str(demo_dir / DEMO)], check=True, timeout=60)
    (demo_dir / DEMO).unlink()
    stale = (demo_dir / f"{DEMO}-wal").read_bytes()
    assert stale
    assert ds.main([]) == 0
    _is_whole(demo_dir)
    [aside] = [name for name in _others(demo_dir) if name.endswith("-wal")]
    assert aside.startswith(f"{DEMO}.pre-start-") and (demo_dir / aside).read_bytes() == stale
    assert aside in capsys.readouterr().out


def test_a_link_in_the_new_databases_place_is_refused(demo_dir, tmp_path, capsys):
    """A second name of another file could be another database: refused before anything is moved or
    written."""
    other = tmp_path / "phishawareness.db"
    other.write_bytes(b"scratch")
    demo_dir.mkdir()
    os.link(other, demo_dir / NEW)
    assert ds.main([]) == 1
    err = capsys.readouterr().err
    assert "hard link" in err and "Nothing was written" in err and "Traceback" not in err
    assert other.read_bytes() == b"scratch" and _others(demo_dir) == [NEW]


def test_what_a_cut_start_left_and_cannot_be_moved_stops_the_start(demo_dir, monkeypatch, capsys):
    """Held open by another program: nothing is built over it, and it is said which file it is."""
    demo_dir.mkdir()
    (demo_dir / NEW).write_bytes(b"half made")

    def held(*_args):
        raise PermissionError(13, "in use")
    with monkeypatch.context() as patch:
        patch.setattr(ds.demo_kept.os, "rename", held)
        assert ds.main([]) == 1
    err = capsys.readouterr().err
    assert f"{NEW} could not be set aside (in use)" in err and "Nothing was written" in err
    assert (demo_dir / NEW).read_bytes() == b"half made" and not (demo_dir / DEMO).exists()
