"""The demo's kept copy (Phase 9c, L4 - PLAN_PHASE9C_BUILD.md section 6; decision 8 (1); TR-23, SR-18;
design calls N3310-N3317): Keep-Demo.bat takes it, Reset-Demo.bat puts it back - both through
backend/scripts/demo_kept.py, which works only while the demo is stopped (its ports 8000 and 5173 free), only
in the demo folder (<repo>/demo, or DEMO_DIR, as Start-Demo.bat) and only on its fixed names; it copies with
SQLite's own backup (the -wal's last writes kept), sets aside what it replaces (nothing deleted) and reads no
setting.

Every database here is a scratch file this test makes in its own folder, standing for the demo folder: the
demo's own folder (the user's - it holds their password hash, two-step secret and Claude key, 4.11) is never
opened, listed, copied or named for a file operation. The two .bat files are never run here - their text is
read, as the launcher's is. The ports asked are ones this test closes or opens itself, never 8000 or 5173."""
import importlib.util
import os
import re
import socket
import sqlite3
import stat
import subprocess
import sys
import textwrap
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]
ROOT = BACKEND.parent


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


kept = _load("demo_kept_under_test", BACKEND / "scripts" / "demo_kept.py")
PORTS_AS_LOADED = kept.demo_ready.PORTS             # before any test stands in a port of its own
seed = _load("demo_seed_for_the_kept_copy", BACKEND / "scripts" / "demo_seed.py")

DB, KEPT = "phishawareness-demo.db", "phishawareness-demo.kept.db"
NOW = datetime(2026, 12, 19, 19, 5, 30, tzinfo=timezone.utc)
STAMP = "20261219T190530Z"
RESET_ASIDE, KEEP_ASIDE = f"{DB}.pre-reset-{STAMP}.bak", f"{KEPT}.pre-keep-{STAMP}.bak"


# --- the scratch databases -------------------------------------------------------------------------------
def _make(path: Path, *rows: str) -> Path:
    """A SQLite file in WAL mode, as the app keeps every one (db/base.py), holding `rows`; closed."""
    con = sqlite3.connect(path)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE t (x TEXT)")
    con.executemany("INSERT INTO t VALUES (?)", [(row,) for row in rows])
    con.commit()
    con.close()
    return path


def _left_in_the_wal(path: Path, row: str) -> None:
    """A last write that a process made and never folded into the file: it ended without closing its
    database, as a killed API does - its -wal (holding the write) and -shm stay beside the file."""
    code = ("import os, sqlite3, sys\n"
            "con = sqlite3.connect(sys.argv[1])\n"
            "con.execute('PRAGMA wal_autocheckpoint=0')\n"
            "con.execute('INSERT INTO t VALUES (?)', (sys.argv[2],))\n"
            "con.commit()\n"
            "os._exit(0)\n")
    subprocess.run([sys.executable, "-c", code, str(path), row], check=True, timeout=60)
    assert _beside(path, "-wal").exists() and _beside(path, "-shm").exists()


def _damaged(path: Path) -> Path:
    """A SQLite file whose third page - a leaf of its table - points its cells into its own header: SQLite's
    backup copies such a page as it is; its quick check finds it."""
    con = sqlite3.connect(path)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE t (x TEXT)")
    con.executemany("INSERT INTO t VALUES (?)", [(f"row {i} " * 40,) for i in range(60)])
    con.commit()
    size = con.execute("PRAGMA page_size").fetchone()[0]
    con.close()
    data = bytearray(path.read_bytes())
    assert data[2 * size] == 0x0D                       # a table's leaf page
    data[2 * size + 8:2 * size + 40] = b"\x00\x01" * 16
    path.write_bytes(bytes(data))
    return path


def _rows(path: Path) -> list[str]:
    """What the database holds (reading it folds its -wal into it: read after the listing)."""
    con = sqlite3.connect(path)
    try:
        return sorted(row[0] for row in con.execute("SELECT x FROM t"))
    finally:
        con.close()


def _beside(path: Path, suffix: str) -> Path:
    return path.with_name(path.name + suffix)


def _listing(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir())


def _bytes(folder: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(folder.iterdir())}


@pytest.fixture
def demo(tmp_path):
    """The scratch folder standing for the demo folder (a space in its path, as the repo's own)."""
    folder = tmp_path / "demo folder"
    folder.mkdir()
    return folder


def _closed_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(autouse=True)
def stopped(monkeypatch):
    """The demo stopped: the ports asked are one this test has just closed again - never 8000 or 5173."""
    monkeypatch.setattr(kept.demo_ready, "PORTS", (_closed_port(),))


@pytest.fixture
def listening():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        yield s.getsockname()[1]


# --- the names and the folder ----------------------------------------------------------------------------
def test_the_names_are_the_demos_own_and_fixed():
    """The demo database is the launcher's (the seed's fixed name); the kept copy beside it. Neither is the
    real install's backend/phishawareness.db, and no option names another (SR-07)."""
    assert (kept.DEMO_DB_NAME, kept.KEPT_NAME) == (seed.DEMO_DB_NAME, KEPT) == (DB, KEPT)
    assert kept.SIDES == ("-wal", "-shm", "-journal")


@pytest.mark.parametrize("environ", [{"DEMO_DIR": "  X:/the dry run  "}, {"DEMO_DIR": "dry"}, {},
                                     {"DEMO_DIR": "   "}])
def test_the_demo_folder_is_the_launchers(environ):
    """DEMO_DIR (the dry run's) when it is set, else <repo>/demo - the seed's rule, so that Start-Demo.bat,
    the seed and the two steps always mean one folder. Paths only: nothing is opened or resolved."""
    assert kept.demo_folder(environ) == seed.demo_folder(environ)


def test_the_demo_folder_by_default_and_as_given():
    assert kept.demo_folder({}) == kept.demo_folder({"DEMO_DIR": "   "}) == ROOT / "demo"
    assert kept.REPO == ROOT
    assert kept.demo_folder({"DEMO_DIR": "  X:/the dry run  "}) == Path("X:/the dry run")


# --- keep ------------------------------------------------------------------------------------------------
def test_keep_takes_the_demo_database_as_its_kept_copy(demo):
    _make(demo / DB, "a person", "a run")
    said = kept.keep(demo, now=NOW)
    assert _listing(demo) == [DB, KEPT]
    assert _rows(demo / KEPT) == _rows(demo / DB) == ["a person", "a run"]
    assert any(line.startswith("[OK]") and str(demo / KEPT) in line for line in said)


def test_keep_takes_the_last_writes_left_in_the_wal(demo, tmp_path):
    """Closing the demo's API window can leave its last writes in the -wal beside the file: a copy of the
    file alone would lose them (shown here); SQLite's backup reads them, and the source keeps them all."""
    _make(demo / DB, "before")
    _left_in_the_wal(demo / DB, "the last write")
    (tmp_path / "file alone.db").write_bytes((demo / DB).read_bytes())
    assert _rows(tmp_path / "file alone.db") == ["before"]
    kept.keep(demo, now=NOW)
    assert _listing(demo) == [DB, KEPT]                 # SQLite folded the -wal into the demo database
    assert _rows(demo / KEPT) == _rows(demo / DB) == ["before", "the last write"]


def test_keep_sets_the_kept_copy_before_aside(demo):
    """A kept copy taken before is never overwritten: set aside, its name telling when (UTC) - a keep pressed
    by mistake (for a reset, before the judges) is undone by renaming it back."""
    _make(demo / KEPT, "the rehearsal's")
    _make(demo / DB, "since then")
    said = kept.keep(demo, now=NOW)
    assert _listing(demo) == sorted([DB, KEPT, KEEP_ASIDE])
    assert _rows(demo / KEPT) == ["since then"] and _rows(demo / KEEP_ASIDE) == ["the rehearsal's"]
    assert any(KEEP_ASIDE in line and "rename it back" in line for line in said)


def test_keep_without_a_demo_database_changes_nothing(demo):
    _make(demo / KEPT, "kept")
    before = _bytes(demo)
    with pytest.raises(kept.Refused, match="no demo database to keep"):
        kept.keep(demo, now=NOW)
    assert _bytes(demo) == before


@pytest.mark.parametrize("broken", ["damaged", "not a database"])
def test_keep_never_keeps_a_broken_database(demo, broken):
    """SQLite's backup refuses a file that is not a database; a damaged one it copies as it is - the copy's
    quick check refuses it. Either way nothing is kept and nothing is left behind."""
    if broken == "damaged":
        _damaged(demo / DB)
    else:
        (demo / DB).write_bytes(b"not a database " * 300)
    _make(demo / KEPT, "the good one")
    before = _bytes(demo)
    with pytest.raises(kept.Refused, match="could not be copied"):
        kept.keep(demo, now=NOW)
    assert _bytes(demo) == before


def test_leftovers_of_a_copy_killed_midway_are_cleared(demo):
    """A step killed mid-copy leaves its temporary file (and SQLite's journal of it) - never under the final
    name; the next run clears them."""
    _make(demo / DB, "a")
    for name in (f"{KEPT}.tmp", f"{KEPT}.tmp-journal"):
        (demo / name).write_bytes(b"half a copy")
    kept.keep(demo, now=NOW)
    assert _listing(demo) == [DB, KEPT] and _rows(demo / KEPT) == ["a"]


def test_the_copy_never_makes_a_source_that_is_not_there(demo):
    """SQLite makes an empty database where it is asked to open one that is not there: never the source."""
    with pytest.raises(kept.Refused, match="could not be copied"):
        kept._copy(demo / DB, demo / f"{KEPT}.tmp")
    assert _listing(demo) == []


def test_a_copy_sqlite_did_not_finish_writing_is_never_moved_into_place(demo, monkeypatch):
    """Pages of the copy still in its own -wal when it is closed (SQLite could not fold them in) would be lost
    when the copy is moved: the step stops, and clears what it made."""
    real = sqlite3.connect

    class LeavesItsWal(sqlite3.Connection):
        def __init__(self, database, *args, **kwargs):
            super().__init__(database, *args, **kwargs)
            self.wal = Path(f"{database}-wal")

        def close(self):
            super().close()
            self.wal.write_bytes(b"pages not yet in the file")

    def connect(database, *args, **kwargs):
        if str(database).endswith(".tmp"):
            kwargs["factory"] = LeavesItsWal
        return real(database, *args, **kwargs)
    _make(demo / DB, "the demo")
    before = _bytes(demo)
    monkeypatch.setattr(kept.sqlite3, "connect", connect)
    with pytest.raises(kept.Refused, match="did not finish writing the copy"):
        kept.keep(demo, now=NOW)
    monkeypatch.undo()
    assert _bytes(demo) == before


# --- reset -----------------------------------------------------------------------------------------------
def test_reset_puts_the_kept_copy_back(demo):
    """The kept copy goes back over the demo database; the database it replaces is set aside (nothing is
    deleted - a reset by mistake is undone by renaming it back); the kept copy stays as it was."""
    _make(demo / KEPT, "the kept state")
    _make(demo / DB, "the rehearsal's changes")
    kept_bytes = (demo / KEPT).read_bytes()
    said = kept.reset(demo, now=NOW)
    assert _listing(demo) == sorted([DB, KEPT, RESET_ASIDE])
    assert (demo / KEPT).read_bytes() == kept_bytes
    assert _rows(demo / DB) == ["the kept state"] and _rows(demo / RESET_ASIDE) == ["the rehearsal's changes"]
    assert any(line.startswith("[OK]") and str(demo / DB) in line for line in said)
    assert any(RESET_ASIDE in line and "rename it back" in line for line in said)


def test_reset_sets_the_wal_aside_with_its_database(demo, tmp_path):
    """The -wal and -shm a stopped API left go aside with their database, under its new name (SQLite pairs
    them by name, so it still reads whole). Left beside the copy put back, the -wal would be replayed onto
    it - which then reads as the database it replaced (shown here on a copy of the files)."""
    _make(demo / KEPT, "the kept state")
    _make(demo / DB, "the rehearsal's")
    _left_in_the_wal(demo / DB, "its last write")
    naive = tmp_path / "naive"
    naive.mkdir()
    for name in (DB, f"{DB}-wal", f"{DB}-shm"):
        (naive / name).write_bytes((demo / name).read_bytes())
    (naive / DB).write_bytes((demo / KEPT).read_bytes())      # the kept copy over the file, the -wal left
    assert _rows(naive / DB) == ["its last write", "the rehearsal's"]
    kept.reset(demo, now=NOW)
    assert _listing(demo) == sorted([DB, KEPT, RESET_ASIDE, f"{RESET_ASIDE}-shm", f"{RESET_ASIDE}-wal"])
    assert _rows(demo / DB) == ["the kept state"]
    assert _rows(demo / RESET_ASIDE) == ["its last write", "the rehearsal's"]


def test_reset_sets_a_rollback_journal_aside_with_its_database(demo):
    """A -journal left beside the database (a write cut short in rollback mode) belongs to it: SQLite would
    play it back onto the copy put back."""
    _make(demo / KEPT, "the kept state")
    _make(demo / DB, "the demo")
    (demo / f"{DB}-journal").write_bytes(b"a journal of the demo database")
    kept.reset(demo, now=NOW)
    assert _listing(demo) == sorted([DB, KEPT, RESET_ASIDE, f"{RESET_ASIDE}-journal"])
    assert (demo / f"{RESET_ASIDE}-journal").read_bytes() == b"a journal of the demo database"
    assert _rows(demo / DB) == ["the kept state"]


def test_reset_with_no_demo_database_puts_the_kept_copy_in_place(demo):
    _make(demo / KEPT, "the kept state")
    said = kept.reset(demo, now=NOW)
    assert _listing(demo) == [DB, KEPT] and _rows(demo / DB) == ["the kept state"]
    assert any("no demo database before" in line for line in said)


def test_reset_sets_aside_a_wal_left_without_its_database(demo, tmp_path):
    """A -wal and -shm whose database is gone would be replayed onto the copy put back: they go aside too."""
    _make(demo / KEPT, "the kept state")
    _make(demo / DB, "gone")
    _left_in_the_wal(demo / DB, "gone too")
    os.replace(demo / DB, tmp_path / "elsewhere.db")
    kept.reset(demo, now=NOW)
    assert _listing(demo) == sorted([DB, KEPT, f"{RESET_ASIDE}-shm", f"{RESET_ASIDE}-wal"])
    assert _rows(demo / DB) == ["the kept state"]


def test_reset_without_a_kept_copy_changes_nothing(demo):
    _make(demo / DB, "the demo")
    before = _bytes(demo)
    with pytest.raises(kept.Refused, match="no kept copy to put back.*Keep-Demo.bat"):
        kept.reset(demo, now=NOW)
    assert _bytes(demo) == before


@pytest.mark.parametrize("broken", ["damaged", "not a database"])
def test_reset_never_puts_back_a_broken_copy(demo, broken):
    if broken == "damaged":
        _damaged(demo / KEPT)
    else:
        (demo / KEPT).write_bytes(b"not a database " * 300)
    _make(demo / DB, "the demo")
    _left_in_the_wal(demo / DB, "its last write")
    before = _bytes(demo)
    with pytest.raises(kept.Refused, match="could not be copied"):
        kept.reset(demo, now=NOW)
    assert _bytes(demo) == before


# --- both: the demo stopped, the folder alone, all or nothing --------------------------------------------
@pytest.mark.parametrize("step", ["keep", "reset"])
def test_nothing_is_copied_while_the_demo_runs(demo, monkeypatch, listening, step):
    """Something on the demo's ports - its API or console, the real install, the preview servers: a database
    copied while the API writes to it is torn. The launcher's own question (demo_ready), both ports."""
    monkeypatch.setattr(kept.demo_ready, "PORTS", (_closed_port(), listening))
    _make(demo / DB, "the demo")
    _make(demo / KEPT, "kept")
    before = _bytes(demo)
    with pytest.raises(kept.Refused, match=f"answers on port {listening}"):
        getattr(kept, step)(demo, now=NOW)
    assert _bytes(demo) == before


def test_the_ports_asked_are_the_launchers():
    """The steps ask the launcher's own readiness check (backend/scripts/demo_ready.py): its two ports."""
    assert Path(kept.demo_ready.__file__).resolve() == (BACKEND / "scripts" / "demo_ready.py").resolve()
    assert PORTS_AS_LOADED == (8000, 5173)


@pytest.mark.parametrize(("step", "linked"), [("keep", DB), ("keep", KEPT), ("keep", f"{DB}-wal"),
                                              ("reset", KEPT), ("reset", DB), ("reset", f"{DB}-shm")])
def test_a_second_name_of_another_file_is_refused(demo, tmp_path, step, linked):
    """A file of the demo folder that is also another file's name (a hard link) could be a database outside
    the folder - backend/phishawareness.db, say: refused before anything is copied."""
    outside = _make(tmp_path / "outside.db", "outside")
    for name in (DB, KEPT):
        if name != linked:
            _make(demo / name, name)
    os.link(outside, demo / linked)
    before, outside_bytes = _bytes(demo), outside.read_bytes()
    with pytest.raises(kept.Refused, match="another name too"):
        getattr(kept, step)(demo, now=NOW)
    assert _bytes(demo) == before and outside.read_bytes() == outside_bytes


@pytest.mark.parametrize("step", ["keep", "reset"])
def test_a_symbolic_link_is_refused(demo, tmp_path, monkeypatch, step):
    """A link in the demo folder may point outside it. This account may not make one (WinError 1314): the
    link's status is stood in for here; the real link is made where the system allows (CI's Linux)."""
    _make(demo / DB, "the demo")
    _make(demo / KEPT, "kept")
    linked = demo / (DB if step == "keep" else KEPT)
    real = kept._lstat
    link = os.stat_result((stat.S_IFLNK | 0o777, 0, 0, 1, 0, 0, 0, 0, 0, 0))
    monkeypatch.setattr(kept, "_lstat", lambda p: link if Path(p) == linked else real(p))
    before = _bytes(demo)
    with pytest.raises(kept.Refused, match="is a link"):
        getattr(kept, step)(demo, now=NOW)
    assert _bytes(demo) == before


def test_a_real_symbolic_link_is_refused(demo, tmp_path):
    outside = _make(tmp_path / "outside.db", "outside")
    try:
        os.symlink(outside, demo / DB)
    except OSError:
        pytest.skip("this account may not make a symbolic link")
    with pytest.raises(kept.Refused, match="is a link"):
        kept.keep(demo, now=NOW)
    assert _listing(demo) == [DB] and _rows(outside) == ["outside"]


def test_an_aside_name_already_there_is_never_overwritten(demo):
    _make(demo / KEPT, "kept")
    _make(demo / DB, "the demo")
    (demo / RESET_ASIDE).write_bytes(b"an earlier one")
    before = _bytes(demo)
    with pytest.raises(kept.Refused, match="already there"):
        kept.reset(demo, now=NOW)
    assert _bytes(demo) == before


def test_the_aside_names_tell_the_time_in_utc(demo):
    """The house's stamp (migrate.py's copies): UTC, whatever the PC's zone."""
    _make(demo / KEPT, "kept")
    _make(demo / DB, "the demo")
    kept.reset(demo, now=NOW.astimezone(timezone(timedelta(hours=3))))
    assert RESET_ASIDE in _listing(demo)


@pytest.mark.parametrize("fails", ["the copy into place", "the second file set aside"])
def test_a_step_that_fails_midway_puts_everything_back(demo, monkeypatch, fails):
    """All or nothing: when the copy cannot be moved into place, or a file cannot be set aside (a program
    holding it), what was set aside goes back - the demo folder is as it was."""
    _make(demo / KEPT, "the kept state")
    _make(demo / DB, "the demo")
    _left_in_the_wal(demo / DB, "its last write")
    before = _bytes(demo)
    if fails == "the copy into place":
        def refuse(src, dst):
            raise PermissionError(13, "held by another program", str(dst))
        monkeypatch.setattr(kept.os, "replace", refuse)
    else:
        rename, calls = os.rename, []

        def refuse(src, dst):
            calls.append(src)
            if len(calls) == 2:
                raise PermissionError(13, "held by another program", str(src))
            rename(src, dst)
        monkeypatch.setattr(kept.os, "rename", refuse)
    with pytest.raises(kept.Refused, match="held by another program"):
        kept.reset(demo, now=NOW)
    monkeypatch.undo()
    assert _bytes(demo) == before
    assert _rows(demo / DB) == ["its last write", "the demo"]


# --- the command: what it says, what it reads -------------------------------------------------------------
MARK = "a row only the database holds"


def test_the_command_says_what_it_did_and_what_it_did_not(demo, capsys):
    """Each step says what it changed and what it left; the kept copy's secrets are named; no file's content
    is ever printed."""
    environ = {"DEMO_DIR": str(demo)}
    assert kept.demo_folder(environ) == demo                # never the demo's own folder
    _make(demo / DB, MARK)
    assert kept.main(["keep"], environ=environ, now=NOW) == 0
    out, err = capsys.readouterr()
    assert err == "" and MARK not in out
    for said in ("[OK] The kept copy was taken", str(demo / KEPT), "There was no kept copy before",
                 "The demo database itself is as it was", f"Nothing outside {demo}", "nothing was started",
                 "password hash", "two-step secret", "Claude key", "Reset-Demo.bat"):
        assert said in out, said
    assert kept.main(["reset"], environ=environ, now=NOW) == 0
    out, err = capsys.readouterr()
    assert err == "" and MARK not in out
    for said in ("[OK] The kept copy", "was put back", str(demo / DB), RESET_ASIDE, "rename it back",
                 "The kept copy itself is as it was", f"Nothing outside {demo}", "nothing was started",
                 "Start-Demo.bat", "password hash", "two-step secret", "Claude key"):
        assert said in out, said


@pytest.mark.parametrize("step", ["keep", "reset"])
def test_a_refusal_says_that_nothing_was_changed(demo, capsys, step):
    environ = {"DEMO_DIR": str(demo)}
    assert kept.demo_folder(environ) == demo
    assert kept.main([step], environ=environ, now=NOW) == 1
    out, err = capsys.readouterr()
    assert out == "" and err.startswith("[ERROR] ") and "Nothing was changed." in err
    assert _listing(demo) == []


@pytest.mark.parametrize("argv", [[], ["delete"], ["keep", "reset"], ["keep", "--folder", "x"]])
def test_the_command_takes_one_step_and_nothing_else(argv):
    with pytest.raises(SystemExit) as stopped:
        kept.main(argv, environ={"DEMO_DIR": "never used"})
    assert stopped.value.code == 2


def test_the_steps_read_no_setting(demo):
    """Neither step imports the app - its settings, which read backend/.env, are never loaded - in a process
    of its own, run as Keep-Demo.bat runs it (from backend/, DEMO_DIR in the environment)."""
    _make(demo / DB, "the demo")
    code = textwrap.dedent("""
        import os, socket, sys
        from pathlib import Path
        sys.argv = ["demo_kept.py", "keep"]
        sys.path.insert(0, "scripts")
        import demo_kept, demo_ready
        if demo_kept.demo_folder() != Path(os.environ["DEMO_DIR"]):
            sys.exit("DEMO_DIR not taken - the step is not run")   # never on another folder
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            demo_ready.PORTS = (s.getsockname()[1],)
        code = demo_kept.main()
        print("app modules:", sorted(m for m in sys.modules if m.split(".")[0] == "app"))
        sys.exit(code)
    """)
    env = {**os.environ, "DEMO_DIR": str(demo)}
    run = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env=env, capture_output=True, text=True,
                         timeout=60)
    assert run.returncode == 0, run.stdout + run.stderr
    assert "app modules: []" in run.stdout and _listing(demo) == [DB, KEPT]


def test_the_command_runs_with_docstrings_stripped():
    """python -OO drops docstrings: its --help is its own text (review PY nit)."""
    env = {**os.environ, "USE_DOTENV": "0", "COLUMNS": "300"}
    run = subprocess.run([sys.executable, "-OO", "scripts/demo_kept.py", "--help"], cwd=BACKEND, env=env,
                         capture_output=True, text=True, timeout=60)
    assert run.returncode == 0 and "kept copy" in run.stdout and "keep" in run.stdout, run.stderr


# --- Keep-Demo.bat and Reset-Demo.bat: their text ----------------------------------------------------------
SCRIPTS = {"Keep-Demo.bat": "keep", "Reset-Demo.bat": "reset"}


def _lines(name: str) -> list[str]:
    """A script as cmd reads it: ASCII, each line ended by CR LF (TR-23)."""
    data = (ROOT / name).read_bytes()
    assert data.count(b"\n") == data.count(b"\r\n") > 0 and data.endswith(b"\r\n"), name
    return data.decode("ascii").split("\r\n")


def _index(lines, text, start=0):
    hits = [i for i, line in enumerate(lines) if text in line and i >= start]
    assert hits, text
    return hits[0]


def _step_at(lines) -> int:
    """The line that runs the step: the backend's Python on its script."""
    hits = [i for i, line in enumerate(lines) if line.strip().startswith('"%PYEXE%" ')]
    assert len(hits) == 1, hits
    return hits[0]


def _commands(lines):
    """Its lines that do something: no comment, no echo, no label."""
    return [line.strip() for line in lines if line.strip() and not line.strip().upper().startswith(
        ("REM", "ECHO", ":", "@ECHO"))]


@pytest.mark.parametrize("name", SCRIPTS)
def test_the_scripts_are_ascii_with_crlf_line_endings(name):
    lines = _lines(name)
    assert lines[:2] == ["@echo off", "setlocal"]


@pytest.mark.parametrize("name", SCRIPTS)
def test_the_scripts_take_the_demo_folder_as_the_launcher_does(name):
    """Start-Demo.bat's own two lines: <repo>\\demo unless DEMO_DIR names another, a trailing backslash
    dropped - so the launcher and the two steps always mean one folder (the launcher's test runs them)."""
    lines, launcher = _lines(name), _lines("Start-Demo.bat")
    begin = launcher.index("REM --- the demo's own environment (begin) ---")
    folder = launcher[begin + 1:begin + 3]
    assert all(line.startswith("if ") and "DEMO_DIR" in line for line in folder)
    at = lines.index(folder[0])
    assert lines[at + 1] == folder[1]
    assert at < _step_at(lines)
    assert sum("DEMO_DIR" in c for c in _commands(lines)) == 2   # nothing else sets or changes it


@pytest.mark.parametrize(("name", "step"), SCRIPTS.items())
def test_each_script_runs_its_own_step_and_stops_on_its_failure(name, step):
    """Keep-Demo.bat takes the copy, Reset-Demo.bat puts it back - the copy's direction is the step's; the
    backend's own Python, from backend\\; a failure ends the script with exit 1 and starts nothing."""
    lines = _lines(name)
    at = _step_at(lines)
    assert lines[at].strip() == f'"%PYEXE%" scripts\\demo_kept.py {step}'
    assert lines[at + 1].strip() == "if errorlevel 1 goto FAILED"
    assert [c for c in _commands(lines) if "scripts\\" in c] == [lines[at].strip()]   # the one script it runs
    assert lines[_index(lines, 'set "PYEXE=')].strip() \
        == 'set "PYEXE=%~dp0backend\\.venv\\Scripts\\python.exe"'
    assert lines[_index(lines, "%PYEXE%", _index(lines, 'set "PYEXE=') + 1)].strip() \
        == 'if not exist "%PYEXE%" goto NOVENV'
    assert _index(lines, 'cd /d "%~dp0backend"') < at
    for label in ("NOVENV", "FAILED"):
        block = [line.strip() for line in lines[lines.index(f":{label}") + 1:][:4]]
        assert any(line.endswith("exit /b 1") for line in block), label
        assert not any(line.lower().startswith("start ") for line in block), label
    done = _index(lines, "exit /b 0")
    assert at < done < lines.index(":NOVENV") and lines[done - 1].strip() == "pause"


@pytest.mark.parametrize("name", SCRIPTS)
def test_the_scripts_start_install_and_delete_nothing_and_name_no_real_database(name):
    """No server started (BD-21), no install, no key written; the file work is the step's own (the script
    copies, moves, deletes and types no file itself - never a file's content shown); no database but the
    demo's and its kept copy; backend\\.env never in a command."""
    lines = _lines(name)
    text = "\r\n".join(lines).lower()
    commands = _commands(lines)
    assert not [c for c in commands if c.lower().startswith("start ") or " start " in f" {c.lower()} "]
    for never in ("pip", "npm", "uvicorn", "-m venv", "make_local_secrets", "setup.ps1", "run_web",
                  "run_api", "gophish", "demo_seed", "demo_ready"):
        assert never not in text, never
    assert set(re.findall(r"[\w.-]+\.db\b", text)) <= {DB, KEPT}
    for verb in ("copy", "xcopy", "robocopy", "move", "del", "erase", "rd", "rmdir", "ren", "rename", "type",
                 "more", "mklink"):
        assert not [c for c in commands if c.lower().split()[0] == verb], verb
    assert not [c for c in commands if ".env" in c.lower() or ">" in c]


@pytest.mark.parametrize("name", SCRIPTS)
def test_the_scripts_say_what_the_kept_copy_holds(name):
    """SR-18: the kept copy - and every copy set aside - holds the user's password hash, two-step secret and
    Claude key; the script's own words say so, and that nothing prints a file's content."""
    comments = " ".join(line[4:] for line in _lines(name) if line.upper().startswith("REM "))
    for said in ("password hash", "two-step secret", "Claude key", "never share", "after the judges",
                 "prints no file's content", "while the demo is stopped"):
        assert said in comments, said


def test_the_real_install_launcher_is_left_as_it_was():
    """Start-PhishAwareness.bat is not changed: it names neither step (its own test refuses the word demo)."""
    text = (ROOT / "Start-PhishAwareness.bat").read_text(encoding="ascii").lower()
    assert "demo" not in text and "kept" not in text
