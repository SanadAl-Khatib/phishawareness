"""The demo's start, by itself, twice at once, cut short (Phase 9c, H-c - the final review's s5-scores-1 and
s5-scores-2; design calls N3695, N3696 - and I-c, the last check's sec-2 and sec-4: N3730-N3734): what
backend/scripts/demo_seed.py, which Start-Demo.bat runs at every start, does around its migration and its
seed, and backend/scripts/demo_api.py, which opens the demo's API.

- One start at a time has the demo: one lock, its seed's and then its API's for as long as that runs. A second
  start, whenever it comes, says that the demo is starting or running, and ends. The lock is the operating
  system's own, so a start or an API that was killed never leaves it.
- A new demo database is made beside the demo's name and takes it only when it is whole. A start cut short is
  simply started again: what it had made is set aside with its date, never deleted. A database at the demo's
  own name is never set aside by a start, whatever is in it.

Every database here is a scratch file under the run's own temp folder, standing for the demo folder - never
the demo's own (the user's: 4.11)."""
import importlib.util
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.request
from contextlib import ExitStack, contextmanager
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
LAUNCHER = BACKEND.parent / "Start-Demo.bat"
ALREADY = "the demo is starting or running already"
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
    process and for the ones it starts. A start in this process gives way to an API at once, without the
    seconds it leaves one to show itself; the ones it starts leave them."""
    folder = tmp_path / "demo folder"
    key = Fernet.generate_key().decode()
    for name, value in {"DEMO_DIR": str(folder), "DATABASE_URL": f"sqlite:///{(folder / DEMO).as_posix()}",
                        "ENV": "development", "ENCRYPTION_KEY": key, "ENCRYPTION_OLD_KEYS": "",
                        "SECRET_KEY": settings.SECRET_KEY, "USE_DOTENV": "0", "UPKEEP": "0",
                        "MAIL_OUTBOX_DIR": str(tmp_path / "outbox")}.items():
        monkeypatch.setenv(name, value)
        if hasattr(settings, name):
            monkeypatch.setattr(settings, name, value)
    monkeypatch.setattr(ds, "GIVE_WAY_S", 0, raising=False)
    return folder


def _start() -> subprocess.CompletedProcess:
    """Another start: the script in a process of its own, as Start-Demo.bat runs it."""
    return subprocess.run([sys.executable, "scripts/demo_seed.py"], cwd=BACKEND, capture_output=True,
                          text=True, timeout=300)


def _refused(told: subprocess.CompletedProcess) -> None:
    """A second start's end: one plain sentence, what to do, nothing written and no traceback."""
    assert told.returncode == 1 and told.stdout == "", told.stdout + told.stderr
    assert told.stderr.count("\n") == 1 and ALREADY in told.stderr
    assert "close this window" in told.stderr and "Nothing was written" in told.stderr


def _starts_again() -> None:
    """The next start works: Windows may take a moment to give a dead process's lock back."""
    until = time.monotonic() + 10
    while (told := _start()).returncode and time.monotonic() < until:
        time.sleep(0.2)
    assert told.returncode == 0, told.stderr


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
def test_a_second_start_says_that_the_demo_is_starting_and_ends(demo_dir, monkeypatch, step, older):
    """Start-Demo.bat double-clicked twice (s5-scores-1): the second start ran into the first one's migration
    - a traceback, and advice naming a copy that was already renamed. From the migration's start to the
    seed's end the second is told plainly, and writes nothing; the first goes on as if it were alone (and
    after the seed's end: the next part)."""
    if older:
        _older(demo_dir)
    second, real = [], getattr(ds, step)

    def meanwhile(*args, **kwargs):
        second.append(_start())
        return real(*args, **kwargs)
    monkeypatch.setattr(ds, step, meanwhile)
    assert ds.main([]) == 0
    [told] = second
    _refused(told)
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
        assert ALREADY in capsys.readouterr().err
    finally:
        holder.kill()
        holder.communicate(timeout=60)
    until = time.monotonic() + 10             # Windows may take a moment to give a dead process's lock back
    while (code := ds.main([])) and time.monotonic() < until:
        time.sleep(0.2)
    assert code == 0 and (demo_dir / LOCK).stat().st_size == 0
    _is_whole(demo_dir)


# --- a second start once the first one's seed has ended -----------------------------------------------------
def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _the_launchers_api(port: int) -> list[str]:
    """The API's command as Start-Demo.bat has it, on a port of this test's."""
    [args] = re.findall(r'^start "PhishAwareness demo - API" .*\\python\.exe (.*) --port 8000"\r?$',
                        LAUNCHER.read_text(encoding="ascii"), re.M)
    return [sys.executable, *args.replace("\\", "/").split(), "--port", str(port)]


@contextmanager
def _window(command: list[str], output: Path):
    """`command` running, as in a window of its own: what it prints is in `output`. Killed at the end."""
    with open(output, "wb") as out:
        window = subprocess.Popen(command, cwd=BACKEND, stdin=subprocess.PIPE, stdout=out,
                                  stderr=subprocess.STDOUT, env={**os.environ, "PYTHONUNBUFFERED": "1"})
    try:
        yield window
    finally:
        window.kill()
        window.communicate(timeout=60)


def _until(output: Path, words: str, seconds: float = 120) -> str:
    """What `output` holds once `words` are in it."""
    end = time.monotonic() + seconds
    while words not in (said := output.read_text(encoding="utf-8", errors="replace")):
        assert time.monotonic() < end, f"never said {words!r}: {said}"
        time.sleep(0.05)
    return said


def _setup_with(port: int, code: str) -> int:
    body = json.dumps({"code": code, "email": "admin@northwind.example"}).encode()
    asked = urllib.request.Request(f"http://127.0.0.1:{port}/api/v1/setup", data=body,
                                   headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(asked, timeout=60) as answer:
        return answer.status


def test_the_first_starts_api_has_the_demo_for_as_long_as_it_runs(demo_dir, tmp_path):
    """The last check's sec-2: the lock ended with the seed, and the API needs some seconds more until it
    answers on its port. A second double-click in between opened a second API, which wrote a new setup code
    over the first one's before it found the port taken: the code in the window of the API that runs was
    refused. The launcher's own command, the real API."""
    assert ds.main([]) == 0
    port, output = _free_port(), tmp_path / "the first API's window.txt"
    with _window(_the_launchers_api(port), output) as api:
        _refused(_start())                                           # while it starts
        code = re.search(r"Setup code:\s+(\S+)", _until(output, "Uvicorn running on"))[1]
        _refused(_start())                                           # while it runs
        second = subprocess.run(_the_launchers_api(port), cwd=BACKEND, capture_output=True, text=True,
                                timeout=120)
        assert second.returncode == 1 and second.stdout == "", second.stdout + second.stderr
        assert second.stderr.count("\n") == 1 and ALREADY in second.stderr     # no start-up, no setup code
        assert "Close this window" in second.stderr
        assert _setup_with(port, code) == 202 and api.poll() is None
    _starts_again()                                                  # killed: the lock went with it


# the API's script with a stand-in for uvicorn that says what it was given, and what was loaded before it
_API = f"""
import sys, types
sys.path.insert(0, r"{BACKEND / 'scripts'}")
import demo_api
heavy = [name for name in ("app", "sqlalchemy", "fastapi") if name in sys.modules]
def main(args, **_kwargs):
    print("uvicorn has", args, "after", heavy, flush=True)
    sys.stdin.read()
sys.modules["uvicorn"] = types.SimpleNamespace(main=main)
demo_api.START_WAIT_S = float(sys.argv[1])
sys.exit(demo_api.main(["--host", "127.0.0.1", "--port", "8000"]))
"""


def test_the_api_is_uvicorn_as_it_was_and_asks_for_the_lock_before_anything_slow(demo_dir, tmp_path):
    """The host and the port are the launcher's, handed on as they are; the program is loaded after the lock
    is asked for, so that the moment between the seed's end and the API's lock stays short."""
    demo_dir.mkdir()
    output = tmp_path / "the API's window.txt"
    with _window([sys.executable, "-c", _API, "60"], output):
        said = _until(output, "uvicorn has")
    assert said.strip() == "uvicorn has ['app.main:app', '--host', '127.0.0.1', '--port', '8000'] after []"


@pytest.mark.parametrize(("comes", "give_way"), [("while it seeds", 0), ("once it has seeded", 60)])
def test_a_second_start_that_got_in_before_the_api_gives_way_to_it(demo_dir, tmp_path, monkeypatch, capsys,
                                                                  comes, give_way):
    """Between the first start's seed and its API a moment is left - a window opens, Python starts: a second
    start's seed can take the lock there. The first start's API is never the one refused: it waits until that
    seed has ended, and the seed, which leaves it GIVE_WAY_S to show itself, ends its own start."""
    assert ds.main([]) == 0
    capsys.readouterr()
    output, real = tmp_path / "the first API's window.txt", ds.seed
    with ExitStack() as windows:
        def meanwhile(db):
            done = real(db) if comes == "once it has seeded" else None
            windows.enter_context(_window([sys.executable, "-c", _API, "60"], output))
            if done is None:
                _until(output, "waits")
                assert "uvicorn has" not in output.read_text()       # never beside a seed at work
                done = real(db)
            return done
        monkeypatch.setattr(ds, "seed", meanwhile)
        monkeypatch.setattr(ds, "GIVE_WAY_S", give_way)
        assert ds.main([]) == 1
        out, err = capsys.readouterr()
        assert out == "" and err.count("\n") == 1 and ALREADY in err and "close this window" in err
        _until(output, "uvicorn has")
    _is_whole(demo_dir)


def test_an_api_that_cannot_have_the_demo_says_so_and_opens_nothing(demo_dir, tmp_path):
    """Another start holds the database and does not end."""
    demo_dir.mkdir()
    holding = tmp_path / "the other start.txt"
    with _window([sys.executable, "-c", _CUT_SHORT, "never"], holding):
        _until(holding, "held")
        told = subprocess.run([sys.executable, "-c", _API, "0.2"], cwd=BACKEND, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=60)
    assert told.returncode == 1 and "uvicorn has" not in told.stdout
    assert told.stderr.count("\n") == 1 and ALREADY in told.stderr and "Close this window" in told.stderr


# --- what backend/.env names of the real install's ----------------------------------------------------------
# every server-wide connection and token a backend/.env can hold, each made up
_THE_INSTALLS_OWN = {
    "GOPHISH_API_KEY": "made-up-gophish-key", "GOPHISH_WEBHOOK_SECRET": "made-up-webhook-secret",
    "BEACON_INGEST_TOKEN": "made-up-beacon-token", "ENTRA_TENANT_ID": "made-up-directory",
    "ENTRA_CLIENT_ID": "made-up-app", "ENTRA_CLIENT_SECRET": "made-up-app-secret",
    "LDAP_URI": "ldaps://dc.example", "LDAP_BIND_DN": "CN=reader", "LDAP_BIND_PASSWORD": "made-up-password",
    "LDAP_BASE_DN": "DC=example",
}

# the API's script with a stand-in for uvicorn that asks the app what the demo's organisation may use; the app
# reads its .env by its own call, the file a scratch one in backend/.env's place
_WHAT_THE_DEMO_MAY_USE = f"""
import json, sys, types
import dotenv
sys.path.insert(0, r"{BACKEND / 'scripts'}")
import demo_api
read = dotenv.load_dotenv
dotenv.load_dotenv = lambda path: read(sys.argv[1])

def main(args, **_kwargs):
    from app.config import settings
    from app.db import models as m
    from app.db.base import SessionLocal
    from app.integrations import entra, gophish_sync, ldap_dir
    with SessionLocal() as db:
        [organisation] = db.query(m.Tenant).all()
        may = {{part.__name__.rsplit(".")[-1]: part.connection(organisation).source
               for part in (gophish_sync, entra, ldap_dir)}}
    may |= {{name: getattr(settings, name) for name in ("GOPHISH_WEBHOOK_SECRET", "BEACON_INGEST_TOKEN",
                                                       "PASSWORD_BREACH_CHECK")}}
    print(json.dumps([may, sorted(demo_api.THE_INSTALLS_OWN)]))
sys.modules["uvicorn"] = types.SimpleNamespace(main=main)
sys.exit(demo_api.main([]))
"""


def test_the_demo_never_uses_the_real_installs_connections(demo_dir, tmp_path, monkeypatch):
    """Final security review, scripts-3: the server-wide GoPhish key and directory account are for the one
    organisation of a single-organisation install - and the demo's database holds exactly one. A press on
    Sync before the judges would have put the real install's campaigns and people into the demo. The API's own
    script leaves them out, whatever backend/.env names; every other line of that file still counts."""
    from app.integrations import entra, ldap_dir
    fallbacks = {setting for fields in (entra._FIELDS, ldap_dir._FIELDS) for _, _, setting, _ in fields}
    assert fallbacks < set(_THE_INSTALLS_OWN)            # a new one: name it here, and in demo_api.py
    assert ds.main([]) == 0
    env_file = tmp_path / "the real install's.env"
    env_file.write_text("".join(f"{name}={value}\n" for name, value in _THE_INSTALLS_OWN.items())
                        + "PASSWORD_BREACH_CHECK=local\n", encoding="utf-8")
    for name in (*_THE_INSTALLS_OWN, "PASSWORD_BREACH_CHECK", "USE_DOTENV"):
        monkeypatch.delenv(name, raising=False)
    run = subprocess.run([sys.executable, "-c", _WHAT_THE_DEMO_MAY_USE, str(env_file)], cwd=BACKEND,
                         capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, run.stderr
    may, left_out = json.loads(run.stdout)
    assert may == {"gophish_sync": None, "entra": None, "ldap_dir": None, "GOPHISH_WEBHOOK_SECRET": "",
                   "BEACON_INGEST_TOKEN": "", "PASSWORD_BREACH_CHECK": "local"}
    assert left_out == sorted(_THE_INSTALLS_OWN)         # a connection lacks one value more than it needs to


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


def test_a_database_that_comes_to_the_demos_name_meanwhile_is_left_there(demo_dir, monkeypatch, capsys):
    """The last check's sec-4: the demo's file moved away by hand, the kept copy there, and Reset-Demo.bat
    pressed while a start makes a new database. The start put its new one in the place of the one just put
    back, and called that "SQLite's file left without its database". It leaves it there, says so, and the
    next start opens it."""
    assert ds.main([]) == 0
    eng = _engine(demo_dir)
    with eng.begin() as conn:
        conn.execute(text("INSERT INTO users (id, email, role, status, created_at) VALUES "
                          "('u1', 'admin@northwind.example', 'super_admin', 'active', '2026-12-20')"))
    eng.dispose()
    theirs = (demo_dir / DEMO).rename(demo_dir / "put back.db")
    capsys.readouterr()
    real = ds.seed

    def seeded(db):
        done = real(db)
        shutil.copyfile(theirs, demo_dir / DEMO)                     # as Reset-Demo.bat puts it there
        return done
    with monkeypatch.context() as patch:
        patch.setattr(ds, "seed", seeded)
        assert ds.main([]) == 1
    out, err = capsys.readouterr()
    assert out == "" and err.count("\n") == 1 and "a demo database has come to its place meanwhile" in err
    assert "Double-click Start-Demo.bat again" in err and "nothing has the demo's name" not in err
    assert (demo_dir / DEMO).read_bytes() == theirs.read_bytes()
    assert not [name for name in names(demo_dir) if name.endswith(".bak")]
    assert ds.main([]) == 0
    eng = _engine(demo_dir)
    with eng.connect() as conn:
        assert conn.execute(text("SELECT id FROM users")).all() == [("u1",)]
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
