"""scripts/make_local_secrets.py gives the one-click install its own keys
(Phase 5d, audit N8): backend/.env and portal/.env with a new signing key and
a new encryption key each; a key already set is never changed unless it is a
published development value; secrets stored under the development key are
moved to the new one (crash-safe: the old key stays listed until every
secret opens with the new key alone); a running app is never re-keyed; the
files are readable by this account only; no key is ever printed.

Every test works on .env files and databases in tmp_path - the fixture
points the generator there and a guard checks the real ones are untouched."""
import os

os.environ["DATABASE_URL"] = "sqlite://"

import csv  # noqa: E402
import importlib.util  # noqa: E402
import re  # noqa: E402
import socket  # noqa: E402
import stat  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
from contextlib import contextmanager  # noqa: E402
from dataclasses import replace  # noqa: E402
from pathlib import Path  # noqa: E402
from types import SimpleNamespace  # noqa: E402

import pytest  # noqa: E402
import sqlalchemy as sa  # noqa: E402
from cryptography.fernet import Fernet, InvalidToken  # noqa: E402
from dotenv import dotenv_values  # noqa: E402

from app.db import models  # noqa: E402,F401  (registers every table)
from app.db.base import Base  # noqa: E402
from app.tests.side_files import names, passing  # noqa: E402

BACKEND = Path(__file__).resolve().parents[2]
ROOT = BACKEND.parent
GENERATOR = BACKEND / "scripts" / "make_local_secrets.py"
BACKEND_DEV = "FXPBSe4qk56uo9FnmzrI6wqXj4YjnEdOKHeJiipZqiM="
PORTAL_DEV = "JtPEm73SDlQUbkhEOtyiUrb5csd-3OTetBCSIGjvGPM="
KEY_VARS = ("SECRET_KEY", "ENCRYPTION_KEY", "ENCRYPTION_OLD_KEYS",
            "PORTAL_SECRET_KEY", "PORTAL_ENCRYPTION_KEY", "PORTAL_ENCRYPTION_OLD_KEYS")
REAL = [ROOT / "backend" / ".env", ROOT / "portal" / ".env",
        ROOT / "backend" / "phishawareness.db", ROOT / "portal" / "portal.db"]


def _load():
    spec = importlib.util.spec_from_file_location("make_local_secrets_under_test", GENERATOR)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod                 # a dataclass looks its module up
    spec.loader.exec_module(mod)
    return mod


gen = _load()


def _state(path):
    return (path.stat().st_size, path.stat().st_mtime_ns) if path.exists() else None


@pytest.fixture(autouse=True)
def _real_files_untouched():
    before = [_state(p) for p in REAL]
    yield
    assert [_state(p) for p in REAL] == before


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def install(tmp_path, monkeypatch):
    """Both apps' .env files and databases in tmp_path."""
    for var in KEY_VARS:
        monkeypatch.delenv(var, raising=False)
    # the generator leaves an app alone when its .env switch is off (review SEC-F6);
    # its rotate children get the database and every key explicitly, which win
    # over any .env
    monkeypatch.delenv("USE_DOTENV", raising=False)
    monkeypatch.delenv("PORTAL_USE_DOTENV", raising=False)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'backend.db').as_posix()}")
    monkeypatch.setenv("PORTAL_DATABASE_URL", f"sqlite:///{(tmp_path / 'portal.db').as_posix()}")
    apps = (replace(gen.APPS[0], env_file=tmp_path / "backend.env", port=_free_port()),
            replace(gen.APPS[1], env_file=tmp_path / "portal.env", port=_free_port()))
    monkeypatch.setattr(gen, "APPS", apps)
    return SimpleNamespace(path=tmp_path, backend=apps[0], portal=apps[1])


def _env(path):
    return dotenv_values(path) if path.exists() else {}


def _under(key, value):
    return Fernet(key.encode()).encrypt(value.encode()).decode()


def _opens(key, token):
    return Fernet(key.encode()).decrypt(token.encode()).decode()


def _backend_db(*rows):
    eng = sa.create_engine(os.environ["DATABASE_URL"], future=True)
    Base.metadata.create_all(eng)
    with eng.begin() as c:
        for tid, col, value in rows:
            c.execute(sa.text(f"INSERT INTO tenants (id, name, created_at, {col}) "
                              "VALUES (:id, :id, '2026-01-01 00:00:00', :v)"), {"id": tid, "v": value})
    return eng


def _portal_db(value):
    """A portal.db before its next start brings it up to date."""
    eng = sa.create_engine(os.environ["PORTAL_DATABASE_URL"], future=True)
    with eng.begin() as c:
        c.execute(sa.text("CREATE TABLE settings (id VARCHAR(20) PRIMARY KEY, pa_service_token TEXT)"))
        c.execute(sa.text("INSERT INTO settings VALUES ('singleton', :v)"), {"v": value})
    return eng


def _one(eng, sql):
    with eng.connect() as c:
        return c.execute(sa.text(sql)).scalar()


def _copies(folder):
    """Copies, half-written copies and private folders - not the empty file a busy
    machine's scanner shows for a moment after a deletion (side_files, FX118)."""
    return sorted(p.name for p in folder.iterdir()
                  if (".bak" in p.name or ".tmp" in p.name) and not passing(p.name))


# --- making the keys ---------------------------------------------------------
def test_a_fresh_install_gets_strong_keys_of_its_own(install, capsys):
    assert gen.main([]) == 0
    b, p = _env(install.backend.env_file), _env(install.portal.env_file)
    for secret in (b["SECRET_KEY"], p["PORTAL_SECRET_KEY"]):
        assert len(secret) >= 64 and re.fullmatch(r"[A-Za-z0-9_-]+", secret)
    for key in (b["ENCRYPTION_KEY"], p["PORTAL_ENCRYPTION_KEY"]):
        Fernet(key.encode())                                  # a real Fernet key
    keys = [b["SECRET_KEY"], b["ENCRYPTION_KEY"], p["PORTAL_SECRET_KEY"], p["PORTAL_ENCRYPTION_KEY"]]
    assert len(set(keys)) == 4
    assert "ENCRYPTION_OLD_KEYS" not in b and "PORTAL_ENCRYPTION_OLD_KEYS" not in p
    said = capsys.readouterr()
    assert not any(k in said.out + said.err for k in keys)    # never printed
    assert names(install.path) == ["backend.env", "backend.env.lock", "portal.env"]  # no database made


def test_two_installs_never_share_a_key(install, tmp_path_factory, monkeypatch):
    assert gen.main([]) == 0
    first = {**_env(install.backend.env_file), **_env(install.portal.env_file)}
    other = tmp_path_factory.mktemp("other")
    monkeypatch.setattr(gen, "APPS", (replace(install.backend, env_file=other / "b.env"),
                                      replace(install.portal, env_file=other / "p.env")))
    assert gen.main([]) == 0
    second = {**_env(other / "b.env"), **_env(other / "p.env")}
    assert all(first[k] != second[k] for k in first)


def test_a_second_run_changes_nothing(install):
    assert gen.main([]) == 0
    files = (install.backend.env_file, install.portal.env_file)
    before = [(f.read_bytes(), f.stat().st_mtime_ns) for f in files]
    assert gen.main([]) == 0
    assert [(f.read_bytes(), f.stat().st_mtime_ns) for f in files] == before


def test_a_key_already_set_is_never_changed_and_every_other_line_is_kept(install):
    own = "my-own-signing-key-0123456789abcdef0123456789abcdef"
    install.backend.env_file.write_text(
        f"# my settings\nDATABASE_URL=sqlite:///./mine.db\nexport SECRET_KEY='{own}'\n",
        encoding="utf-8")
    assert gen.main([]) == 0
    text = install.backend.env_file.read_text(encoding="utf-8")
    v = _env(install.backend.env_file)
    assert v["SECRET_KEY"] == own and v["DATABASE_URL"] == "sqlite:///./mine.db"
    assert text.startswith(f"# my settings\nDATABASE_URL=sqlite:///./mine.db\nexport SECRET_KEY='{own}'\n")
    Fernet(v["ENCRYPTION_KEY"].encode())                      # only the missing key was added


@pytest.mark.parametrize(("app", "key", "published"), [
    ("backend", "SECRET_KEY", "dev-only-change-me"),
    ("backend", "SECRET_KEY", ""),
    ("backend", "SECRET_KEY", "replace-with-64-random-hex-chars"),
    ("backend", "ENCRYPTION_KEY", BACKEND_DEV),
    ("backend", "ENCRYPTION_KEY", "replace-with-a-generated-fernet-key"),
    ("portal", "PORTAL_SECRET_KEY", "dev-portal-secret-change-me"),
    ("portal", "PORTAL_SECRET_KEY", "change-me-to-a-long-random-string"),
    ("portal", "PORTAL_ENCRYPTION_KEY", PORTAL_DEV),
    ("portal", "PORTAL_ENCRYPTION_KEY", "replace-with-a-generated-fernet-key"),
    # published for the other app or in an older example file (review SEC-F3)
    ("backend", "SECRET_KEY", "change-me-to-a-long-random-string"),
    ("backend", "SECRET_KEY", "dev-portal-secret-change-me"),
    ("backend", "ENCRYPTION_KEY", PORTAL_DEV),
    ("portal", "PORTAL_SECRET_KEY", "dev-only-change-me"),
    ("portal", "PORTAL_ENCRYPTION_KEY", BACKEND_DEV),
    # the same key spelt otherwise (Fernet decodes both to the same bytes)
    ("backend", "ENCRYPTION_KEY", BACKEND_DEV[:20] + "." + BACKEND_DEV[20:]),
    ("portal", "PORTAL_ENCRYPTION_KEY", PORTAL_DEV.replace("-", "+")),
    # too short to sign with: the apps warn about it and point here (review CR-L2)
    ("backend", "SECRET_KEY", "k" * 31),
    ("portal", "PORTAL_SECRET_KEY", "a-short-key"),
])
def test_a_published_or_empty_value_counts_as_missing(install, app, key, published):
    """The development defaults and the .env.example placeholders are public."""
    f = getattr(install, app).env_file
    f.write_text(f'# kept\n{key}="{published}"\nexport {key}={published}\n', encoding="utf-8")
    assert gen.main([]) == 0
    text = f.read_text(encoding="utf-8")
    assert _env(f)[key] not in (published, "")
    assert text.startswith("# kept\n") and len(re.findall(rf"^(?:export )?{key}=", text, re.M)) == 1


def test_a_key_set_in_the_environment_leaves_that_app_alone(install, monkeypatch, capsys):
    """It would win over the file anyway - writing one would only mislead."""
    monkeypatch.setenv("PORTAL_ENCRYPTION_KEY", Fernet.generate_key().decode())
    assert gen.main([]) == 0
    assert not install.portal.env_file.exists() and install.backend.env_file.exists()
    assert "PORTAL_ENCRYPTION_KEY" in capsys.readouterr().out


# --- the stored secrets --------------------------------------------------------
def test_secrets_under_the_development_keys_are_moved_to_the_new_ones(install):
    beng = _backend_db(("t1", "gophish_api_key", _under(BACKEND_DEV, "gp")))
    peng = _portal_db(_under(PORTAL_DEV, "svc"))
    assert gen.main([]) == 0
    b, p = _env(install.backend.env_file), _env(install.portal.env_file)
    stored_b = _one(beng, "SELECT gophish_api_key FROM tenants")
    stored_p = _one(peng, "SELECT pa_service_token FROM settings")
    assert _opens(b["ENCRYPTION_KEY"], stored_b) == "gp"
    assert _opens(p["PORTAL_ENCRYPTION_KEY"], stored_p) == "svc"
    with pytest.raises(InvalidToken):
        _opens(BACKEND_DEV, stored_b)
    with pytest.raises(InvalidToken):
        _opens(PORTAL_DEV, stored_p)
    assert "ENCRYPTION_OLD_KEYS" not in b and "PORTAL_ENCRYPTION_OLD_KEYS" not in p
    assert _copies(install.path) == []


def test_every_portal_admin_sessions_token_is_moved_too(install):
    """Phase 6c: the portal's walk covers every row of every secret column -
    its signed-in administrators keep their sessions through the move."""
    peng = _portal_db(_under(PORTAL_DEV, "svc"))
    with peng.begin() as c:
        c.execute(sa.text("CREATE TABLE portal_sessions (id VARCHAR(36) PRIMARY KEY, "
                          "backend_token TEXT)"))
        for sid in ("s1", "s2", "s3"):
            c.execute(sa.text("INSERT INTO portal_sessions VALUES (:id, :v)"),
                      {"id": sid, "v": _under(PORTAL_DEV, f"backend-{sid}")})
    assert gen.main([]) == 0
    p = _env(install.portal.env_file)
    for sid in ("s1", "s2", "s3"):
        stored = _one(peng, f"SELECT backend_token FROM portal_sessions WHERE id = '{sid}'")
        assert _opens(p["PORTAL_ENCRYPTION_KEY"], stored) == f"backend-{sid}"
        with pytest.raises(InvalidToken):
            _opens(PORTAL_DEV, stored)
    assert "PORTAL_ENCRYPTION_OLD_KEYS" not in p


def test_an_operators_own_old_keys_are_kept(install):
    """Only the development key the generator listed is taken out again."""
    theirs = Fernet.generate_key().decode()
    install.backend.env_file.write_text(f"ENCRYPTION_OLD_KEYS={theirs}\n", encoding="utf-8")
    eng = _backend_db(("t1", "gophish_api_key", _under(BACKEND_DEV, "gp")),
                      ("t2", "webhook_secret", _under(theirs, "wh")))
    assert gen.main([]) == 0
    b = _env(install.backend.env_file)
    assert b["ENCRYPTION_OLD_KEYS"] == theirs
    assert _opens(b["ENCRYPTION_KEY"], _one(eng, "SELECT webhook_secret FROM tenants WHERE id='t2'")) == "wh"


def test_a_failed_reencryption_keeps_the_app_working_and_the_next_run_finishes_it(install, capsys):
    stranger = Fernet.generate_key().decode()                 # a key nobody has any more
    eng = _backend_db(("t1", "gophish_api_key", _under(BACKEND_DEV, "gp")),
                      ("t2", "webhook_secret", _under(stranger, "x")))
    assert gen.main([]) == 1
    b = _env(install.backend.env_file)
    key = b["ENCRYPTION_KEY"]
    Fernet(key.encode())
    assert b["ENCRYPTION_OLD_KEYS"] == BACKEND_DEV           # what was readable stays readable
    assert _opens(BACKEND_DEV, _one(eng, "SELECT gophish_api_key FROM tenants WHERE id='t1'")) == "gp"
    said = capsys.readouterr()
    assert "tenants.webhook_secret (id t2)" in said.out + said.err
    assert len(_copies(install.path)) == 1                    # the copy, kept and named
    assert _copies(install.path)[0] in said.out + said.err
    assert install.portal.env_file.exists()                   # the other app still got its keys
    with eng.begin() as c:                                    # the operator removes the dead secret
        c.execute(sa.text("DELETE FROM tenants WHERE id = 't2'"))
    assert gen.main([]) == 0
    b = _env(install.backend.env_file)
    assert b["ENCRYPTION_KEY"] == key and "ENCRYPTION_OLD_KEYS" not in b
    assert _opens(key, _one(eng, "SELECT gophish_api_key FROM tenants WHERE id='t1'")) == "gp"


def test_secrets_under_a_published_key_set_in_the_env_file_are_moved(install):
    """backend/.env holding the PORTAL's development key (copied across, say):
    the app stored its secrets under that key, not under its own default. The
    run must list THAT key as the old one - else the move fails at every
    launch and no key in .env opens the secrets any more (re-review RR1)."""
    install.backend.env_file.write_text(f"SECRET_KEY={'k' * 64}\nENCRYPTION_KEY={PORTAL_DEV}\n",
                                        encoding="utf-8")
    eng = _backend_db(("t1", "gophish_api_key", _under(PORTAL_DEV, "gp")))
    assert gen.main([]) == 0
    b = _env(install.backend.env_file)
    assert b["ENCRYPTION_KEY"] not in (PORTAL_DEV, BACKEND_DEV) and "ENCRYPTION_OLD_KEYS" not in b
    assert _opens(b["ENCRYPTION_KEY"], _one(eng, "SELECT gophish_api_key FROM tenants")) == "gp"
    assert _copies(install.path) == []


def test_secrets_stored_before_a_published_key_was_set_are_moved_too(install):
    """Some secrets stored under the built-in key before someone put the other
    app's development key into .env, some after: every key the app may have
    stored a secret under is listed, so all of them move (re-review RR1)."""
    install.backend.env_file.write_text(f"ENCRYPTION_KEY={PORTAL_DEV}\n", encoding="utf-8")
    eng = _backend_db(("t1", "gophish_api_key", _under(BACKEND_DEV, "before")),
                      ("t2", "webhook_secret", _under(PORTAL_DEV, "after")))
    assert gen.main([]) == 0
    b = _env(install.backend.env_file)
    assert "ENCRYPTION_OLD_KEYS" not in b
    new = b["ENCRYPTION_KEY"]
    assert _opens(new, _one(eng, "SELECT gophish_api_key FROM tenants WHERE id='t1'")) == "before"
    assert _opens(new, _one(eng, "SELECT webhook_secret FROM tenants WHERE id='t2'")) == "after"


@pytest.mark.parametrize(("env_text", "listed"), [
    ("", [BACKEND_DEV]),
    ("ENCRYPTION_KEY=replace-with-a-generated-fernet-key\n", [BACKEND_DEV]),
    # one key, written in its plain spelling (a stray comma would split the list)
    (f"ENCRYPTION_KEY={BACKEND_DEV[:20]}.{BACKEND_DEV[20:]}\n", [BACKEND_DEV]),
    (f"ENCRYPTION_KEY={PORTAL_DEV}\n", [PORTAL_DEV, BACKEND_DEV]),
    (f"ENCRYPTION_KEY={PORTAL_DEV}\nENCRYPTION_OLD_KEYS={PORTAL_DEV}\n", [PORTAL_DEV, BACKEND_DEV]),
])
def test_a_move_that_fails_lists_each_key_the_secrets_may_be_under_once(install, env_text, listed):
    """The key in .env when it is a real Fernet key, and the built-in one the
    app used without a .env - each once, so the app opens all it could before."""
    install.backend.env_file.write_text(env_text, encoding="utf-8")
    _backend_db(("t1", "webhook_secret", _under(Fernet.generate_key().decode(), "x")))   # a lost key
    assert gen.main([]) == 1
    assert _env(install.backend.env_file)["ENCRYPTION_OLD_KEYS"].split(",") == listed


def test_a_running_app_is_never_rekeyed(install, capsys):
    """Its process would keep writing under the old key after the move."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", install.backend.port))
        s.listen()
        assert gen.main([]) == 1
    assert not install.backend.env_file.exists()
    assert str(install.backend.port) in capsys.readouterr().out
    assert install.portal.env_file.exists()


def test_keys_reach_the_reencryption_only_through_its_environment(install, monkeypatch):
    _backend_db(("t1", "gophish_api_key", _under(BACKEND_DEV, "gp")))
    real, calls = subprocess.run, []

    def recording(args, *a, **k):
        calls.append((args, k.get("env") or {}, k.get("cwd")))
        return real(args, *a, **k)
    monkeypatch.setattr(gen.subprocess, "run", recording)
    assert gen.main([]) == 0
    b = _env(install.backend.env_file)
    rekey = [c for c in calls if "rotate_encryption_key.py" in " ".join(map(str, c[0]))]
    assert len(rekey) == 2
    for args, _env_vars, cwd in rekey:
        assert not any(b["ENCRYPTION_KEY"] in str(a) or BACKEND_DEV in str(a) for a in args)
        # the real databases are relative to the app's folder (sqlite:///./x.db): from
        # anywhere else the script finds "no database yet" and the old key would go (CR-M3)
        assert Path(cwd) == Path(args[1]).parents[1]
    assert {Path(c[2]) for c in rekey} == {BACKEND, ROOT / "portal"}
    backend_env = [env for args, env, _ in rekey if str(BACKEND) in " ".join(map(str, args))][0]
    assert backend_env["ENCRYPTION_KEY"] == b["ENCRYPTION_KEY"]
    assert backend_env["ENCRYPTION_OLD_KEYS"] == BACKEND_DEV


# --- two runs at once (final security review, scripts-1) ---------------------------------------------
_ANOTHER_RUN = f"""
import importlib.util, sys
from dataclasses import replace
from pathlib import Path
spec = importlib.util.spec_from_file_location("make_local_secrets_of_another_run", r"{GENERATOR}")
gen = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = gen
spec.loader.exec_module(gen)
folder, ports, held = Path(sys.argv[1]), sys.argv[2:4], sys.argv[4]
gen.APPS = tuple(replace(app, env_file=folder / f"{{app.name}}.env", port=int(port))
                 for app, port in zip(gen.APPS, ports))
gen.LOCK_WAIT_S = 120                            # not the script's 21 minutes: a test that fails ends too
real = getattr(gen, held, None)

def hold(*args):
    print("held", flush=True)
    sys.stdin.readline()
    return real(*args)

if real is not None:
    setattr(gen, held, hold)
sys.exit(gen.main([]))
"""


@contextmanager
def _another_run(install, held="nowhere"):
    """The generator in a process of its own, on this test's files; held at its step `held` until a line
    comes."""
    run = subprocess.Popen([sys.executable, "-c", _ANOTHER_RUN, str(install.path), str(install.backend.port),
                            str(install.portal.port), held], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True, env={**os.environ, "PYTHONUNBUFFERED": "1"})
    try:
        yield run
    finally:
        run.kill()
        run.communicate(timeout=60)


def _until(run, words):
    """What `run` says up to the line with `words` - or to its end."""
    said = []
    for line in run.stdout:
        said.append(line)
        if words in line:
            break
    return "".join(said)


def test_two_runs_at_once_never_leave_the_secrets_under_a_key_that_is_in_no_file(install):
    """Start-PhishAwareness.bat double-clicked twice on an install whose secrets are under the published key,
    or started beside setup.bat: both runs found the key missing. The first wrote its key over the one the
    second had moved the database to - every stored secret was lost, and the next start said that all was in
    place. The second run waits for the first one's end, says so, and finds the keys there."""
    eng = _backend_db(("t1", "gophish_api_key", _under(BACKEND_DEV, "gp")))
    peng = _portal_db(_under(PORTAL_DEV, "svc"))
    with _another_run(install, "_write") as first:
        assert "held" in _until(first, "held")              # it has found no key, and has written none yet
        with _another_run(install) as second:               # begun only now: on a busy PC it could come first
            said = _until(second, "waiting")
            first.communicate("\n" * 8, timeout=300)
            said += second.communicate(timeout=300)[0]
    b, p = _env(install.backend.env_file), _env(install.portal.env_file)
    assert _opens(b["ENCRYPTION_KEY"], _one(eng, "SELECT gophish_api_key FROM tenants")) == "gp"
    assert _opens(p["PORTAL_ENCRYPTION_KEY"], _one(peng, "SELECT pa_service_token FROM settings")) == "svc"
    assert "ENCRYPTION_OLD_KEYS" not in b and "PORTAL_ENCRYPTION_OLD_KEYS" not in p
    assert (first.returncode, second.returncode) == (0, 0)
    assert "another run is making this install's keys" in said and said.count("own keys are in place") == 2


def test_a_run_that_cannot_have_its_turn_changes_nothing(install, monkeypatch, capsys):
    """The run that has the lock does not end - the database it moves is held by another program, say. The
    other one gives up, with the launcher's stop. The lock is the operating system's: the run killed, it is
    free, and the empty file it was taken on stops nobody."""
    assert gen.LOCK_WAIT_S > 2 * gen.ROTATE_TIMEOUT_S    # the other run may move both databases
    monkeypatch.setattr(gen, "LOCK_WAIT_S", 0.2)
    with _another_run(install, "ensure") as other:
        assert "held" in _until(other, "held")
        assert gen.main([]) == 1
        said = capsys.readouterr().out
        assert "waiting" in said and "did not end" in said and "Nothing was changed" in said
        assert names(install.path) == ["backend.env.lock"]
    monkeypatch.setattr(gen, "LOCK_WAIT_S", 60)      # Windows may take a moment to give a dead process's back
    assert gen.main([]) == 0
    assert (install.path / "backend.env.lock").stat().st_size == 0


def test_a_lock_that_cannot_be_opened_stops_the_run(install, capsys):
    """Never on without it: two such runs at once are what loses the secrets."""
    (install.path / "backend.env.lock").mkdir()
    assert gen.main([]) == 1
    said = capsys.readouterr().out
    assert "backend.env.lock" in said and "Nothing was changed" in said
    assert names(install.path) == ["backend.env.lock"]


# --- the files -------------------------------------------------------------------
def _sddl(path):
    out = path.with_name(path.name + ".acl")
    subprocess.run([gen.ICACLS, str(path), "/save", str(out), "/q"], check=True, capture_output=True)
    try:
        return out.read_bytes().decode("utf-16").split("\n")[1].strip()
    finally:
        out.unlink()


def _my_sid():
    row = subprocess.run([gen.WHOAMI, "/user", "/fo", "csv", "/nh"], capture_output=True,
                         text=True, check=True).stdout
    return next(csv.reader([row.strip()]))[1]


@pytest.mark.skipif(os.name != "nt", reason="Windows access control lists")
def test_an_account_name_the_console_code_page_cannot_decode_still_gets_its_files(
        install, monkeypatch):
    """whoami writes the console (OEM) code page: "Jurgen" with a u-umlaut is
    byte 0x81 there - not text in the ANSI page Python would decode with. On
    Windows a failed decode happens in subprocess's reader thread and leaves
    stdout None (review PY-H1). Only whoami's output is faked; the SID is real."""
    real, sid, decoded = subprocess.run, _my_sid(), []
    gen._my_sid.cache_clear()                      # an answer kept from an earlier test is not asked

    def whoami_on_a_german_account(args, *a, **k):
        if args and str(args[0]) == gen.ICACLS and (k.get("text") or k.get("encoding")):
            decoded.append(args)                   # a path outside the code page: same failure
        if args and str(args[0]) == gen.WHOAMI:
            out = b'"desktop\\j' + bytes([0x81]) + b'rgen","' + sid.encode() + b'"' + bytes([13, 10])
            if k.get("text") or k.get("encoding") or k.get("universal_newlines"):
                try:
                    out = out.decode("cp1252")
                except UnicodeDecodeError:
                    out = None                     # what the reader thread leaves behind
            return subprocess.CompletedProcess(args, 0, stdout=out, stderr=b"")
        return real(args, *a, **k)
    monkeypatch.setattr(gen.subprocess, "run", whoami_on_a_german_account)
    assert gen.main([]) == 0
    for f in (install.backend.env_file, install.portal.env_file):
        aces = re.findall(r"\(([^)]*)\)", _sddl(f).split("D:", 1)[1])
        assert sorted(a.rsplit(";", 1)[1] for a in aces) == sorted(["SY", "BA", sid])
    assert decoded == []


@pytest.mark.skipif(os.name != "nt", reason="Windows access control lists")
def test_whoami_is_asked_once(install, monkeypatch):
    """Every file and private folder is limited to this account: one answer
    from whoami serves them all - it used to run for each one (review nit)."""
    gen._my_sid.cache_clear()
    real, asked = subprocess.run, []

    def counting(args, *a, **k):
        if args and str(args[0]) == gen.WHOAMI:
            asked.append(args)
        return real(args, *a, **k)
    monkeypatch.setattr(gen.subprocess, "run", counting)
    assert gen.main([]) == 0
    assert len(asked) == 1


@pytest.mark.skipif(os.name != "nt", reason="Windows access control lists")
def test_only_this_account_system_and_administrators_can_open_the_files(install):
    assert gen.main([]) == 0
    for f in (install.backend.env_file, install.portal.env_file):
        dacl = _sddl(f).split("D:", 1)[1]
        assert dacl.startswith("P")                           # nothing inherited from the folder
        aces = re.findall(r"\(([^)]*)\)", dacl)
        assert all(a.startswith("A;;FA;;;") for a in aces)
        assert sorted(a.rsplit(";", 1)[1] for a in aces) == sorted(["SY", "BA", _my_sid()])


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
def test_only_the_owner_can_open_the_files(install):
    assert gen.main([]) == 0
    for f in (install.backend.env_file, install.portal.env_file):
        assert stat.S_IMODE(f.stat().st_mode) == 0o600


@pytest.mark.skipif(os.name != "nt", reason="Windows access control lists")
def test_the_key_file_is_born_in_a_folder_only_this_account_can_open(install, monkeypatch):
    """Review SEC-F2: a file created with the folder's inherited access list
    and limited afterwards could be opened in between - and such a handle
    keeps reading after the limit. The file is now created inside a private
    folder already limited to this account, SYSTEM and the Administrators."""
    real_open, born_in = os.open, []

    def watching(path, flags, *a, **k):
        if flags & os.O_CREAT and Path(path).name.endswith(".env"):
            born_in.append(_sddl(Path(path).parent))
        return real_open(path, flags, *a, **k)
    monkeypatch.setattr(gen.os, "open", watching)
    assert gen.main([]) == 0
    assert len(born_in) >= 2
    sid = _my_sid()
    for sddl in born_in:
        dacl = sddl.split("D:", 1)[1]
        assert dacl.startswith("P")                           # nothing inherited from above
        aces = re.findall(r"\(([^)]*)\)", dacl)
        # OW = OWNER RIGHTS (this account): Python's os.mkdir(..., 0o700) adds it on Windows
        principals = {a.rsplit(";", 1)[1] for a in aces}
        assert sid in principals and principals <= {"SY", "BA", sid, "OW"}
        assert all(a.split(";")[:3] == ["A", "OICI", "FA"] for a in aces)   # inherited by the file


@pytest.mark.skipif(os.name != "nt", reason="Windows access control lists")
def test_an_existing_env_file_is_limited_too(install):
    """A .env with this install's keys already in it - restored from a backup
    with a wide access list, say - is limited at every run (review SEC-F2)."""
    assert gen.main([]) == 0
    f = install.backend.env_file
    subprocess.run([gen.ICACLS, str(f), "/reset"], check=True, capture_output=True)   # inherit again
    assert not _sddl(f).split("D:", 1)[1].startswith("P")
    assert gen.main([]) == 0
    assert _sddl(f).split("D:", 1)[1].startswith("P")


def test_a_permission_change_that_fails_is_a_warning_not_a_stop(install, monkeypatch, capsys):
    monkeypatch.setattr(gen, "ICACLS", str(install.path / "no-such-icacls.exe"))
    real_chmod = os.chmod

    def refused(path, mode, *a, **k):
        if str(path).endswith(".tmp"):
            raise PermissionError("not allowed")
        return real_chmod(path, mode, *a, **k)
    monkeypatch.setattr(gen.os, "chmod", refused)
    assert gen.main([]) == 0
    assert install.backend.env_file.exists() and install.portal.env_file.exists()
    assert "could not limit who can read" in capsys.readouterr().out


@pytest.mark.parametrize("unreadable", ["utf-16", "folder"])
def test_an_env_file_that_cannot_be_read_is_named_and_the_other_app_still_done(
        install, capsys, unreadable):
    """A .env saved as UTF-16 (Windows PowerShell 5.1's `>`), a folder of that
    name, one this account may not open: a clear line, exit 1 - never a
    traceback that leaves the other app without keys (reviews PY-L2, CR-M2)."""
    f = install.backend.env_file
    if unreadable == "folder":
        f.mkdir()
    else:
        f.write_bytes("SECRET_KEY=dev-only-change-me".encode("utf-16"))
    assert gen.main([]) == 1
    said = capsys.readouterr().out
    assert f"could not read {install.backend.shown}" in said
    assert install.portal.env_file.exists()


def test_a_write_that_fails_leaves_the_old_file_and_no_temporary_file(install, monkeypatch, capsys):
    install.backend.env_file.write_text("SECRET_KEY=dev-only-change-me\n", encoding="utf-8")

    def full(src, dst):
        raise OSError("disk full")
    monkeypatch.setattr(gen.os, "replace", full)
    assert gen.main([]) == 1
    assert install.backend.env_file.read_text(encoding="utf-8") == "SECRET_KEY=dev-only-change-me\n"
    assert _copies(install.path) == []
    assert "could not write" in capsys.readouterr().out


def _held(real, held, in_use):
    """Path.rmdir / Path.unlink refused for what a virus scanner or a sync
    client holds open - the private folders and what is in them."""
    def refused(self, *a, **k):
        if held[0] and in_use(self):
            raise PermissionError("in use by another process")
        return real(self, *a, **k)
    return refused


def test_a_private_folder_held_open_does_not_fail_a_written_file(install, monkeypatch, capsys):
    """The .env is in place when removing the emptied private folder fails -
    that is no failure (re-review RR4); the next run clears the folder."""
    held = [True]
    monkeypatch.setattr(Path, "rmdir", _held(Path.rmdir, held, lambda p: p.name.endswith(".tmp")))
    assert gen.main([]) == 0
    assert "could not write" not in capsys.readouterr().out
    for app in (install.backend, install.portal):
        Fernet(_env(app.env_file)[app.encryption_var].encode())
    assert [n for n in names(install.path) if n.endswith(".tmp")] != []
    held[0] = False
    assert gen.main([]) == 0
    assert _copies(install.path) == []


def test_a_cleanup_that_fails_too_never_hides_the_real_error(install, monkeypatch, capsys):
    """The write fails AND the temporary file cannot be removed: the message
    names the write's error, not the cleanup's (re-review RR4)."""
    def full(src, dst):
        raise OSError("disk full")
    monkeypatch.setattr(gen.os, "replace", full)
    monkeypatch.setattr(Path, "unlink", _held(Path.unlink, [True], lambda p: p.parent.name.endswith(".tmp")))
    assert gen.main([]) == 1
    said = capsys.readouterr().out
    assert "could not write" in said and "disk full" in said and "in use" not in said


def test_private_folders_left_by_an_earlier_run_are_cleared(install, capsys):
    """One may hold a copy of the keys. Only this script's own folders
    (.<env name>.<8 hex>.tmp) and its own file in them are touched; one that
    still holds something else is named (re-review RR4)."""
    name = install.backend.env_file.name
    stale, empty, crowded = (install.path / f".{name}.{h}.tmp" for h in ("0123abcd", "4567cdef", "fedcba98"))
    not_ours, a_file = install.path / f".{name}.notours1.tmp", install.path / f".{name}.89abcdef.tmp"
    for folder in (stale, empty, crowded, not_ours):
        folder.mkdir()
    for f in (stale / name, crowded / name, not_ours / name):
        f.write_text(f"SECRET_KEY={'k' * 64}\n", encoding="utf-8")
    (crowded / "someone-elses.txt").write_text("x", encoding="utf-8")
    a_file.write_text("x", encoding="utf-8")
    assert gen.main([]) == 0
    assert not stale.exists() and not empty.exists() and not (crowded / name).exists()
    assert (crowded / "someone-elses.txt").exists() and (not_ours / name).exists() and a_file.exists()
    said = capsys.readouterr().out
    assert str(crowded) in said and str(not_ours) not in said and str(a_file) not in said


def test_a_link_or_a_lookalike_name_is_never_cleared(install):
    """A junction named like a private folder points somewhere else: the run
    (elevated, from setup) would delete that folder's file of the same name
    (final review L2). A longer name the glob also finds is not this
    script's either."""
    name = install.backend.env_file.name
    elsewhere = install.path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / name).write_text("theirs", encoding="utf-8")
    link = install.path / f".{name}.4567cdef.tmp"
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(elsewhere), str(link))
    else:
        link.symlink_to(elsewhere, target_is_directory=True)
    lookalike = install.path / f".{name}.0123abcd.tmp.x.tmp"
    lookalike.mkdir()
    (lookalike / name).write_text("theirs", encoding="utf-8")
    assert gen.main([]) == 0
    assert (elsewhere / name).read_text(encoding="utf-8") == "theirs" and os.path.lexists(link)
    assert (lookalike / name).read_text(encoding="utf-8") == "theirs"


def test_the_published_values_are_those_of_the_apps():
    """The generator keeps its own copy (it imports neither app); these are
    the values each app's config and .env.example publish."""
    backend, portal = gen.APPS
    assert backend.dev_encryption_key == BACKEND_DEV and portal.dev_encryption_key == PORTAL_DEV
    from app.config import settings
    assert gen.MIN_SECRET_LENGTH == settings.MIN_SECRET_LENGTH
    for app in (backend, portal):             # one list: equal, not merely overlapping (CR-L1)
        assert app.published_secrets == settings.PUBLISHED_SECRETS
        assert app.published_encryption_keys == settings.PUBLISHED_ENCRYPTION_KEYS
    assert settings._DEV_SECRET in backend.published_secrets
    assert settings._DEV_ENCRYPTION_KEY in backend.published_encryption_keys
    for example, app in ((ROOT / "backend" / ".env.example", backend),
                         (ROOT / "portal" / ".env.example", portal)):
        text = example.read_text(encoding="utf-8")
        for name, published in ((app.secret_var, app.published_secrets),
                                (app.encryption_var, app.published_encryption_keys)):
            for m in re.finditer(rf"^#?\s*{name}=(.*)$", text, re.M):
                assert m.group(1).strip() in published, (example.name, name)


def test_an_old_key_list_holding_the_development_key_spelt_otherwise_is_finished(install):
    """The development key in another spelling still opens what it encrypted:
    the run moves those secrets and takes it out of the list (review SEC-F3)."""
    own = Fernet.generate_key().decode()
    spelt = BACKEND_DEV[:20] + "." + BACKEND_DEV[20:]
    install.backend.env_file.write_text(
        f"SECRET_KEY={'k' * 64}\nENCRYPTION_KEY={own}\nENCRYPTION_OLD_KEYS={spelt}\n", encoding="utf-8")
    eng = _backend_db(("t1", "gophish_api_key", _under(BACKEND_DEV, "gp")))
    assert gen.main([]) == 0
    b = _env(install.backend.env_file)
    assert b["ENCRYPTION_KEY"] == own and "ENCRYPTION_OLD_KEYS" not in b
    assert _opens(own, _one(eng, "SELECT gophish_api_key FROM tenants")) == "gp"


def test_a_reencryption_that_hangs_is_stopped_and_can_be_finished_later(install, monkeypatch, capsys):
    """A database another program holds makes the rotation wait, and the output
    is captured - the launcher window would just sit there (review PY-L1). A
    file with a rollback journal (the portal's) keeps SQLite's backup waiting
    for ever; this one is in WAL, so the copy is made and the re-encryption
    waits for the write lock. The run gives up after ROTATE_TIMEOUT_S: the app
    keeps working (the old key stays listed) and the next run finishes it.
    The test's 3 s limit holds only while the database is held (FX118): a
    rotation child needs one to two seconds just to start (Python and its
    imports) and more than three on a busy machine - the run that must finish
    keeps the script's own limit."""
    import contextlib
    import sqlite3 as driver
    _backend_db(("t1", "gophish_api_key", _under(BACKEND_DEV, "gp"))).dispose()
    path = Path(os.environ["DATABASE_URL"].removeprefix("sqlite:///"))
    own_limit = gen.ROTATE_TIMEOUT_S
    holding = contextlib.closing(driver.connect(path, isolation_level=None))
    with monkeypatch.context() as held, holding as holder:
        held.setattr(gen, "ROTATE_TIMEOUT_S", 3)
        holder.execute("BEGIN EXCLUSIVE")
        assert gen.main([]) == 1
        holder.execute("ROLLBACK")
    said = capsys.readouterr().out
    assert "backend: moving the stored secrets did not finish within 3 s" in said
    assert _env(install.backend.env_file)["ENCRYPTION_OLD_KEYS"] == BACKEND_DEV
    assert gen.ROTATE_TIMEOUT_S == own_limit                     # the run that must finish
    assert gen.main([]) == 0                                     # nothing holds it now
    assert "ENCRYPTION_OLD_KEYS" not in _env(install.backend.env_file)


def _lines_as_they_come(lines):
    """subprocess.run for the rotation children as it is - their own time limit kept - with each line of
    their output noted with the moment it came (FX124); every other command as it is."""
    real = subprocess.run

    def run(args, *a, **kw):
        if len(args) < 2 or not str(args[1]).endswith("rotate_encryption_key.py"):
            return real(args, *a, **kw)
        timeout, got = kw.pop("timeout", None), []

        def read(stream):
            for line in stream:
                got.append(line)
                lines.append((time.monotonic(), line))
        with subprocess.Popen(args, *a, **kw) as child:
            reader = threading.Thread(target=read, args=(child.stdout,), daemon=True)
            reader.start()
            try:
                child.wait(timeout)
            except subprocess.TimeoutExpired:
                child.kill()
                raise
            finally:
                reader.join()
        return subprocess.CompletedProcess(args, child.returncode, "".join(got))
    return run


def _waited(lines) -> float:
    """From the rotation child's "re-encrypted" line to its "could not be compacted" line, as they came:
    VACUUM, then the checkpoint's wait for the reader (FX124)."""
    came = {mark: at for at, line in lines
            for mark in ("re-encrypted", "could not be compacted") if mark in line}
    assert len(came) == 2, [line for _, line in lines]
    return came["could not be compacted"] - came["re-encrypted"]


def test_secrets_moved_into_a_file_that_cannot_be_compacted_yet_let_the_apps_start(install, monkeypatch,
                                                                                    capsys):
    """A database viewer with a query open keeps SQLite from emptying the -wal
    (the old pages stay in the file). The secrets ARE moved and checked: the
    apps may start (exit 0, not the launcher's stop), no copy is kept, the
    development key stays listed and the next run compacts (re-review RR2,
    RR3). A real held read transaction in the real rotation script - no fake.
    Its time limit holds the wait for the viewer only (FX124)."""
    import contextlib
    import sqlite3 as driver
    eng = _backend_db(("t1", "gophish_api_key", _under(BACKEND_DEV, "gp")))
    eng.dispose()
    path = Path(os.environ["DATABASE_URL"].removeprefix("sqlite:///"))
    lines = []
    monkeypatch.setattr(subprocess, "run", _lines_as_they_come(lines))
    with contextlib.closing(driver.connect(path, isolation_level=None)) as viewer:
        viewer.execute("BEGIN")
        viewer.execute("SELECT count(*) FROM tenants").fetchone()
        # A viewer seldom lets go within seconds: not the 30 s busy wait at every launch while it stays
        # open (final review) - the script gives up after its own CHECKPOINT_WAIT_MS (5 s). Timed where
        # that wait is - from the backend child's "re-encrypted" line to its "could not be compacted" line,
        # as they come: VACUUM, then the checkpoint's wait. It starts no process, so a busy machine moves it
        # by about a second (5.6 s quiet, 6.4 s beside 16 test workers); the whole run, which starts Python
        # for icacls and both children, took 15 s of the 20 there (FX124).
        assert gen.main([]) == 0
        assert 1 < _waited(lines) < 20
        viewer.execute("ROLLBACK")
    said = capsys.readouterr().out
    b = _env(install.backend.env_file)
    assert b["ENCRYPTION_OLD_KEYS"] == BACKEND_DEV
    assert _opens(b["ENCRYPTION_KEY"], _one(eng, "SELECT gophish_api_key FROM tenants")) == "gp"
    assert "could not be compacted" in said and "NOT moved" not in said
    # the script's lines in the order it wrote them (its stdout and stderr share one pipe)
    assert said.index("re-encrypted 1 stored secret") < said.index("could not be compacted")
    assert _copies(install.path) == []
    assert gen.main([]) == 0                                     # nobody reads it now
    after = _env(install.backend.env_file)
    assert after["ENCRYPTION_KEY"] == b["ENCRYPTION_KEY"] and "ENCRYPTION_OLD_KEYS" not in after
    assert "could not be compacted" not in capsys.readouterr().out


@pytest.mark.parametrize("code", [3, 4])
def test_a_rotation_that_dies_is_never_taken_for_moved(install, monkeypatch, capsys, code):
    """A Windows C runtime abort() that reports no fault ends the process
    with _exit(3): a rotation that died there must never read as "moved,
    not compacted" - the launcher would start the apps on secrets never
    moved (final review L1); nor may any status the scripts never use. The
    child is a real process that ends that way."""
    folder = install.path / "dying"
    (folder / "scripts").mkdir(parents=True)
    (folder / "scripts" / "rotate_encryption_key.py").write_text(f"import os\nos._exit({code})\n",
                                                                 encoding="utf-8")
    monkeypatch.setattr(gen, "APPS", (replace(install.backend, folder=folder), install.portal))
    assert gen.main([]) == 1
    said = capsys.readouterr().out
    assert "backend: the stored secrets were NOT moved" in said and "backend: every stored" not in said
    assert _env(install.backend.env_file)["ENCRYPTION_OLD_KEYS"] == BACKEND_DEV


def test_output_outside_the_ansi_code_page_does_not_break_the_reencryption(
        install, tmp_path, monkeypatch, capsys):
    """A database folder with an Arabic name: the rotation script prints its
    path, and a child writing to a pipe in the ANSI code page crashed on it -
    exit 1 on every launch (review PY-L3)."""
    folder = tmp_path / ("".join(chr(c) for c in (0x642, 0x627, 0x639, 0x62F, 0x629)))
    folder.mkdir()
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(folder / 'none.db').as_posix()}")
    assert gen.main([]) == 0
    assert folder.name in capsys.readouterr().out


@pytest.mark.parametrize("off", ["0", "off", " FALSE "])
def test_an_app_told_to_skip_its_env_file_is_left_alone(install, monkeypatch, capsys, off):
    """With USE_DOTENV=0 the backend would not read backend/.env: writing keys
    there and moving the secrets to them would leave it on the published keys
    and unable to read its own secrets (review SEC-F6)."""
    monkeypatch.setenv("USE_DOTENV", off)
    _backend_db(("t1", "gophish_api_key", _under(BACKEND_DEV, "gp")))
    assert gen.main([]) == 0
    assert not install.backend.env_file.exists() and install.portal.env_file.exists()
    assert "USE_DOTENV" in capsys.readouterr().out


def test_a_signing_key_of_32_characters_is_kept(install):
    install.backend.env_file.write_text("SECRET_KEY=" + "k" * 32 + "\n", encoding="utf-8")
    assert gen.main([]) == 0
    assert _env(install.backend.env_file)["SECRET_KEY"] == "k" * 32
