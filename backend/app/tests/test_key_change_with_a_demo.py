"""Changing ENCRYPTION_KEY on an install that has a demo too (Phase 9c, H-c - the final review's SEC-4; design
call N3697): the demo's database (Start-Demo.bat) is a second one under the same key. The documented steps
re-encrypted the install's own only: after the previous key was removed the demo's sign-in failed, its Claude
key could not be read, and its copies stayed open to whoever held the previous key - and nothing said so.

rotate_encryption_key.py now names the demo's files, by their names alone; backend/.env.example says what to
do for them before the previous key is removed. Those steps are followed here, to the end, on scratch
databases under the run's own temp folder - never the demo's own folder, the user's (4.11)."""
import importlib.util
import os
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import pytest
import sqlalchemy as sa
from cryptography.fernet import Fernet
from sqlalchemy.orm import sessionmaker

from app import crypto
from app.config import settings
from app.db import models as m
from app.db.base import Base
from app.tests.side_files import names

BACKEND = Path(__file__).resolve().parents[2]
OLD, NEW = Fernet.generate_key().decode(), Fernet.generate_key().decode()
DEMO, KEPT = "phishawareness-demo.db", "phishawareness-demo.kept.db"
# what is in a demo folder beside them, each as the demo's own scripts name it
ASIDE = [f"{DEMO}.pre-a2b3c4d5e6f7-20261221T080000Z.bak", f"{DEMO}.pre-reset-20261221T090000Z.bak",
         f"{DEMO}.pre-reset-20261221T090000Z.bak-wal", f"{KEPT}.pre-keep-20261221T100000Z.bak",
         "phishawareness-demo.new.db.pre-start-20261220T100000Z.bak"]


def _load(name: str, script: str):
    spec = importlib.util.spec_from_file_location(name, BACKEND / "scripts" / script)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


seed = _load("demo_seed_for_the_key_change", "demo_seed.py")
kept = _load("demo_kept_for_the_key_change", "demo_kept.py")


def _rotate(database: Path, demo: Path, *, cwd: Path = BACKEND) -> subprocess.CompletedProcess:
    """The script as .env.example has it run, for `database`: the new key, the previous one still listed."""
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{database.as_posix()}", "DEMO_DIR": str(demo),
           "ENCRYPTION_KEY": NEW, "ENCRYPTION_OLD_KEYS": OLD, "PYTHONIOENCODING": "utf-8"}
    return subprocess.run([sys.executable, str(BACKEND / "scripts" / "rotate_encryption_key.py"), "--backup"],
                          cwd=cwd, env=env, capture_output=True, encoding="utf-8", timeout=120)


def _install(tmp_path) -> Path:
    """An install's own database with one secret under the previous key."""
    path = tmp_path / "install" / "phishawareness.db"
    path.parent.mkdir()
    eng = sa.create_engine(f"sqlite:///{path.as_posix()}")
    Base.metadata.create_all(eng)
    with eng.begin() as conn:
        conn.execute(sa.text("INSERT INTO tenants (id, name, created_at, gophish_api_key) "
                             "VALUES ('t1', 'T', '2026-01-01', :k)"),
                     {"k": Fernet(OLD.encode()).encrypt(b"gp").decode()})
    eng.dispose()
    return path


def _demo_line(run) -> list[str]:
    return [line for line in run.stdout.splitlines() if "the demo's" in line]


# --- the script names them ----------------------------------------------------------------------------------
def test_the_script_names_the_demos_files_and_opens_none(tmp_path):
    """Its database, its kept copy, every copy set aside and what SQLite left beside one - by their names:
    these hold no database at all, so opening one would fail. The lock's file and other files are not
    named."""
    demo = tmp_path / "demo folder"
    demo.mkdir()
    for name in [DEMO, f"{DEMO}-wal", KEPT, *ASIDE, "demo-start.lock", "notes.db"]:
        (demo / name).write_bytes(b"not a database: " + name.encode())
    run = _rotate(_install(tmp_path), demo)
    assert run.returncode == 0, run.stderr
    [line] = _demo_line(run)
    assert re.findall(r"phishawareness-demo[\w.-]*\w", line) == sorted([DEMO, f"{DEMO}-wal", KEPT, *ASIDE])
    assert str(demo) in line and "under the previous key" in line and "none was opened" in line
    assert "backend/.env.example" in line and "before you remove the previous key" in line.lower()
    assert "demo-start.lock" not in run.stdout and "notes.db" not in run.stdout
    assert all(p.read_bytes() == b"not a database: " + p.name.encode() for p in demo.iterdir())


def test_no_demo_no_word_of_it(tmp_path):
    run = _rotate(_install(tmp_path), tmp_path / "no demo here")
    assert run.returncode == 0 and "demo" not in run.stdout and not (tmp_path / "no demo here").exists()


def test_a_pc_with_a_demo_and_no_database_of_its_own_is_told_too(tmp_path):
    demo = tmp_path / "demo"
    demo.mkdir()
    (demo / DEMO).write_bytes(b"scratch")
    run = _rotate(tmp_path / "phishawareness.db", demo)
    assert run.returncode == 0 and "no database yet" in run.stdout and DEMO in _demo_line(run)[0]


def test_run_for_the_demos_own_database_it_names_the_others_once(tmp_path):
    demo = tmp_path / "demo"
    demo.mkdir()
    eng = sa.create_engine(f"sqlite:///{(demo / DEMO).as_posix()}")
    Base.metadata.create_all(eng)
    eng.dispose()
    for name in [KEPT, *ASIDE]:
        (demo / name).write_bytes(b"scratch")
    run = _rotate(Path("demo") / DEMO, demo, cwd=tmp_path)      # by a relative path, as the steps give it
    assert run.returncode == 0, run.stderr
    [line] = _demo_line(run)
    assert re.findall(r"phishawareness-demo[\w.-]*\w", line) == sorted([KEPT, *ASIDE])
    for name in ASIDE:
        assert len(re.findall(rf"{re.escape(name)}(?![\w-])", run.stdout)) == 1, name


def test_no_test_ever_looks_into_the_demos_own_folder():
    """The script reads the names in the demo folder: in a test process that is never the repository's demo/ -
    the user's, with their password, two-step secret and Claude key (conftest.py)."""
    assert not Path(os.environ["DEMO_DIR"]).resolve().is_relative_to(BACKEND.parent)


# --- the steps, followed ------------------------------------------------------------------------------------
STEPS = " ".join(line.lstrip("# ") for line in
                 (BACKEND / ".env.example").read_text(encoding="utf-8").splitlines() if line.startswith("#"))


def test_the_steps_are_in_the_example_file_before_the_old_keys_line():
    """As they are followed below, in this order, and before the previous key is removed."""
    at = STEPS.index("BEFORE you remove the previous key")
    parts = ["Reset-Demo.bat", 'set "DATABASE_URL=sqlite:///../demo/phishawareness-demo.db"',
             r".venv\Scripts\python.exe scripts\rotate_encryption_key.py --backup", "Keep-Demo.bat",
             "delete every file with .bak in its name", "ENCRYPTION_OLD_KEYS="]
    places = [STEPS.index(part, at) for part in parts]
    assert places == sorted(places)
    # from backend/, that address is the demo's database
    url = re.search(r'set "DATABASE_URL=sqlite:///([^"]+)"', STEPS).group(1)
    assert (BACKEND / url).resolve() == (seed.demo_folder({}) / seed.DEMO_DB_NAME).resolve()


def _unreadable(path: Path) -> list[str]:
    """The secrets of the database at `path` that the new key ALONE does not open."""
    eng = sa.create_engine(f"sqlite:///{path.as_posix()}")
    try:
        with pytest.MonkeyPatch.context() as patch, eng.connect() as conn:
            patch.setattr(settings, "ENCRYPTION_KEY", NEW)
            return sorted(crypto.unreadable(conn))
    finally:
        eng.dispose()


def _runs_name(path: Path) -> str:
    with closing(sqlite3.connect(path)) as con:
        return con.execute("SELECT name FROM tenants").fetchone()[0]


def _files(folder) -> list[bytes]:
    """What stands in each file of the folder. Windows, or a virus scanner, may put a file of its own there
    for a moment as a database is closed (PHISHAWARENESS-DEMO.DB.TMP-SHM.tmp): one that is gone again holds
    nothing."""
    found = []
    for path in folder.iterdir():
        try:
            found.append(path.read_bytes())
        except FileNotFoundError:
            assert not path.exists(), path
    return found


def test_the_steps_followed_to_the_end_leave_nothing_under_the_previous_key(tmp_path, monkeypatch):
    install, demo = _install(tmp_path), tmp_path / "demo"
    monkeypatch.setattr(kept.demo_ready, "taken", lambda _ports: [])               # the demo is stopped
    # the demo as the user has it: made and set up under the previous key, kept, then rehearsed and reset once
    for name, value in {"ENCRYPTION_KEY": OLD, "ENCRYPTION_OLD_KEYS": "", "ENV": "development",
                        "DATABASE_URL": f"sqlite:///{(demo / DEMO).as_posix()}"}.items():
        monkeypatch.setattr(settings, name, value)
    monkeypatch.setenv("DEMO_DIR", str(demo))
    assert seed.main([]) == 0
    eng = sa.create_engine(f"sqlite:///{(demo / DEMO).as_posix()}")
    with sessionmaker(bind=eng)() as db:
        admin = m.User(email="admin@northwind.example", role=m.UserRole.super_admin,
                       status=m.UserStatus.active)
        db.add(admin)
        db.flush()
        db.add(m.UserTotp(user_id=admin.id, secret="JBSWY3DPEHPK3PXP", confirmed_at=m._now()))
        db.add(m.AIProvider(api_key="test-only-not-a-real-key", key_set_by=admin.email))
        db.execute(sa.text("UPDATE tenants SET name = 'As the judges should see it'"))
        db.commit()
    kept.keep(demo)

    def rehearse():
        with eng.begin() as conn:
            conn.execute(sa.text("UPDATE tenants SET name = 'Rehearsed'"))
        eng.dispose()
    rehearse()
    # a time of its own: the copy set aside is named by the second, and a fast machine resets twice within one
    kept.reset(demo, now=datetime(2026, 12, 21, 9, 30, tzinfo=timezone.utc))
    rehearse()
    under_old = [t for data in _files(demo) for t in re.findall(rb"gAAAAA[\w=-]{60,}", data)]
    assert len(under_old) >= 9                             # three secrets, in the database and in each copy
    # the install's own steps: its database is re-encrypted, and the demo's files are named - all of them
    run = _rotate(install, demo)
    assert run.returncode == 0 and _unreadable(install) == []
    assert re.findall(r"phishawareness-demo[\w.-]*\w", _demo_line(run)[0]) \
        == [name for name in names(demo) if name.startswith("phishawareness-demo")]
    # the previous key removed now, this is what stays closed: the two-step secret, the Claude key, the token
    left = [name.split(" ")[0] for name in _unreadable(demo / DEMO)]
    assert left == ["ai_provider.api_key", "tenants.ingest_token", "user_totp.secret"]
    # the demo's steps: as the kept copy has it, re-encrypted, kept again, the older copies deleted
    kept.reset(demo)
    run = _rotate(demo / DEMO, demo)
    assert run.returncode == 0 and "re-encrypted 3 stored secret(s)" in run.stdout, run.stderr
    kept.keep(demo)
    for name in names(demo):
        if ".bak" in name:
            (demo / name).unlink()
    assert [name for name in names(demo) if name != "demo-start.lock"] == [DEMO, KEPT]
    for path in (demo / DEMO, demo / KEPT):
        assert _unreadable(path) == [] and _runs_name(path) == "As the judges should see it"
    blob = b"".join(_files(demo))
    assert not [token for token in under_old if token in blob]
    # and the demo starts on it, with the new key alone
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", NEW)
    assert seed.main([]) == 0
    with sessionmaker(bind=eng)() as db:
        assert db.query(m.UserTotp).one().secret == "JBSWY3DPEHPK3PXP"
    eng.dispose()


@pytest.mark.parametrize("said", [
    "re-encrypts the install's own database, not the demo's", "before you remove the previous key",
    "`backend/.env.example`", "`Keep-Demo.bat`", "the demo's sign-in fails",
    "its Claude key cannot be read", "stay open to whoever holds the previous key"])
def test_the_administrators_guide_says_it_where_it_tells_of_the_demo(said):
    guide = " ".join((BACKEND.parent / "docs" / "Administration.md").read_text(encoding="utf-8").split())
    demo = guide[guide.index("### The demo "):]
    assert said in demo[:demo.index(" ## ")]
