"""The demo launcher (Phase 9c, L1 - PLAN_PHASE9C_BUILD.md section 6; decisions 8 (1), 41 (1); SR-15,
BD-05, TR-10, TR-23; N3114, N3129; design calls N3184-N3187): Start-Demo.bat at the repo root and its
readiness check, backend/scripts/demo_ready.py.

The launcher is never run here - its dry run is the main session's (BD-04), and the demo database is the
user's (4.11). Its text is read, as test_install_scripts reads the other launchers', and its environment
block alone is run in cmd under a scratch folder: it sets variables and starts nothing. The readiness
check is asked about ports this test opens itself, never 8000 or 5173."""
import importlib.util
import os
import re
import socket
import subprocess
import sys
import threading
import time
from itertools import takewhile
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from app.config import settings

BACKEND = Path(__file__).resolve().parents[2]
ROOT = BACKEND.parent


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod                 # a dataclass looks its module up
    spec.loader.exec_module(mod)
    return mod


ready = _load("demo_ready_under_test", BACKEND / "scripts" / "demo_ready.py")


# --- the readiness check: this install's keys, the demo's ports ----------------------------------------
@pytest.fixture
def listening():
    """A port this test listens on (127.0.0.1; a free one the system gives)."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        yield s.getsockname()[1]


@pytest.fixture
def closed():
    """A port nothing listens on: one the system has just given, closed again."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def own_keys(monkeypatch):
    """This install's own keys (the tests' SECRET_KEY is long and unpublished; the encryption key a new
    one) - key_problems() is empty."""
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", "")
    assert settings.key_problems() == []


def test_the_demos_ports_are_its_api_and_its_console():
    assert ready.PORTS == (8000, 5173) and ready.HOSTS == ("127.0.0.1", "::1")


def test_a_port_is_taken_when_something_answers_there(listening, closed):
    assert ready.answering(listening) and not ready.answering(closed)
    assert ready.taken([closed, listening]) == [listening]


def test_a_port_taken_on_the_ipv6_loopback_counts_too():
    """Vite's "localhost" may be ::1 alone."""
    try:
        s = socket.socket(socket.AF_INET6)
        s.bind(("::1", 0))
    except OSError:
        pytest.skip("no IPv6 loopback here")
    with s:
        s.listen()
        assert ready.answering(s.getsockname()[1])


def test_ready_with_this_installs_keys_and_the_ports_free(own_keys, monkeypatch, capsys, closed):
    monkeypatch.setattr(ready, "PORTS", (closed,))
    assert ready.main([]) == 0
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize(("name", "value", "said"), [
    ("SECRET_KEY", "dev-only-change-me", "SECRET_KEY holds a value published"),
    ("SECRET_KEY", "short-and-not-published", "SECRET_KEY is shorter than 32 characters"),
    ("ENCRYPTION_KEY", "FXPBSe4qk56uo9FnmzrI6wqXj4YjnEdOKHeJiipZqiM=", "ENCRYPTION_KEY holds a value"),
    ("ENCRYPTION_OLD_KEYS", "JtPEm73SDlQUbkhEOtyiUrb5csd-3OTetBCSIGjvGPM=", "ENCRYPTION_OLD_KEYS holds"),
])
def test_not_ready_with_a_published_or_short_key(own_keys, monkeypatch, capsys, closed, name, value, said):
    """settings.key_problems() - the bar every start outside development meets (SR-15): it names the
    setting, never its value."""
    monkeypatch.setattr(ready, "PORTS", (closed,))
    monkeypatch.setattr(settings, name, value)
    assert ready.main([]) == 1
    out, err = capsys.readouterr()
    assert out == "" and said in err and "make_local_secrets.py" in err and value not in err


def test_not_ready_when_a_port_is_taken(own_keys, monkeypatch, capsys, listening, closed):
    """The real install or the preview servers on 8000 or 5173: the demo would open their console, on
    their database."""
    monkeypatch.setattr(ready, "PORTS", (closed, listening))
    assert ready.main([]) == 1
    err = capsys.readouterr().err
    assert f"port {listening}" in err and f"port {closed}" not in err
    # the demo itself, started a moment ago: a second double-click must not have the first one closed (N3733)
    assert "The demo itself, started already? Close this window only." in err and "Close that first" in err


def test_wait_returns_once_both_answer(monkeypatch, listening):
    monkeypatch.setattr(ready, "PORTS", (listening,))
    started = time.monotonic()
    assert ready.main(["--wait"]) == 0
    assert time.monotonic() - started < 5


def test_wait_asks_until_a_late_starter_answers(monkeypatch, closed):
    monkeypatch.setattr(ready, "PORTS", (closed,))
    server = socket.socket()

    def start_late():
        time.sleep(1.5)
        server.bind(("127.0.0.1", closed))
        server.listen()
    late = threading.Thread(target=start_late)
    late.start()
    try:
        assert ready.main(["--wait"]) == 0
    finally:
        late.join()
        server.close()


def test_wait_gives_up_and_names_the_port(monkeypatch, capsys, closed):
    monkeypatch.setattr(ready, "PORTS", (closed,))
    monkeypatch.setattr(ready, "WAIT_S", 1)
    started = time.monotonic()
    assert ready.main(["--wait"]) == 1
    assert time.monotonic() - started < 10
    assert f"Nothing answers on port {closed} after 1 seconds" in capsys.readouterr().err


# the demo's own API script (demo_api.py) on a scratch demo folder, with a stand-in for uvicorn that "loads"
# for some seconds and then listens on the port, or never does, or ends
_SLOW_API = f"""
import socket, sys, time, types
sys.path.insert(0, r"{BACKEND / 'scripts'}")
import demo_api

def main(args, **_kwargs):
    print("loads", flush=True)
    seconds, then, port = float(sys.argv[1]), sys.argv[2], int(sys.argv[3])
    time.sleep(seconds)
    if then == "ends":
        sys.exit(3)
    server = socket.create_server(("127.0.0.1", port)) if then == "answers" else None
    sys.stdin.read()
sys.modules["uvicorn"] = types.SimpleNamespace(main=main)
sys.exit(demo_api.main([]))
"""


@pytest.fixture
def slow_api(tmp_path, monkeypatch, closed):
    """slow_api(seconds, then): that API, started and loading, as the launcher has it when it begins to wait -
    DEMO_DIR names the demo folder; the port it is to answer on."""
    folder, opened = tmp_path / "demo folder", []
    folder.mkdir()
    monkeypatch.setenv("DEMO_DIR", str(folder))
    monkeypatch.setattr(ready, "WAIT_S", 0.1)

    def start(seconds: float, then: str) -> int:
        opened.append(subprocess.Popen([sys.executable, "-c", _SLOW_API, str(seconds), then, str(closed)],
                                       cwd=BACKEND, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True))
        assert opened[-1].stdout.readline() == "loads\n"
        return closed
    yield start
    for api in opened:
        api.kill()
        api.communicate(timeout=60)


def test_an_api_that_is_still_starting_is_waited_for(slow_api, monkeypatch, capsys):
    """N3890: a first start on a busy PC took longer than the launcher waits. It said "The demo did not start"
    and ended, while the API behind it went on, held the demo and would have answered later. The API has its
    lock from its first moment to its end (demo_lock.py), so the wait sees that it is still at work: it says
    so once and goes on."""
    monkeypatch.setattr(ready, "PORTS", (slow_api(4, "answers"),))
    assert ready.main(["--wait"]) == 0
    out, err = capsys.readouterr()
    assert err == "" and out.count("\n") == 1
    assert "still starting" in out and "Leave the black windows open" in out and "5 minutes" in out


def test_the_longer_wait_ends_with_the_api(slow_api, monkeypatch, capsys):
    """It crashed, or its window was closed: nothing is left to wait for."""
    monkeypatch.setattr(ready, "PORTS", (slow_api(4, "ends"),))
    started = time.monotonic()
    assert ready.main(["--wait"]) == 1
    assert time.monotonic() - started < 60 < ready.LATE_S
    out, err = capsys.readouterr()
    assert "still starting" in out and f"Nothing answers on port {ready.PORTS[0]} after" in err


def test_the_longer_wait_has_an_end_too(slow_api, monkeypatch, capsys):
    """An API that hangs."""
    monkeypatch.setattr(ready, "PORTS", (slow_api(0, "hangs"),))
    monkeypatch.setattr(ready, "LATE_S", 4)
    assert ready.main(["--wait"]) == 1
    seconds = re.search(rf"port {ready.PORTS[0]} after (\d+) seconds", capsys.readouterr().err)[1]
    assert 4 <= int(seconds) < 60                                    # what it did wait, not the first wait's


def test_a_console_that_does_not_answer_is_not_waited_for_longer(slow_api, monkeypatch, capsys):
    """Vite ended, or its port was taken: once the API answers, what is missing is said: the console."""
    api = slow_api(3, "answers")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        console = s.getsockname()[1]
    monkeypatch.setattr(ready, "PORTS", (api, console))
    started = time.monotonic()
    assert ready.main(["--wait"]) == 1
    first = time.monotonic()
    assert ready.main(["--wait"]) == 1                               # the API answers from the start on
    assert first - started < 60 and time.monotonic() - first < 60
    out, err = capsys.readouterr()
    assert out.count("still starting") == 1 and f"port {console}" in err and f"port {api}" not in err


def test_without_an_api_at_work_the_wait_is_the_short_one(tmp_path, monkeypatch, capsys, closed):
    """No process has the API's lock: it ended before the look, or this is no launcher's window (DEMO_DIR
    unset) - then no demo folder is looked into, least of all the user's own."""
    monkeypatch.setattr(ready, "PORTS", (closed,))
    monkeypatch.setattr(ready, "WAIT_S", 0.1)
    monkeypatch.setenv("DEMO_DIR", str(tmp_path))
    assert ready.main(["--wait"]) == 1
    monkeypatch.delenv("DEMO_DIR")
    monkeypatch.setattr(ready.demo_lock, "opened", lambda folder: pytest.fail(f"looked into {folder}"))
    assert ready.main(["--wait"]) == 1
    assert "still starting" not in capsys.readouterr().out


def test_the_readiness_check_runs_with_docstrings_stripped():
    """python -OO drops docstrings (review PY nit): its --help is its own text."""
    env = {**os.environ, "USE_DOTENV": "0", "COLUMNS": "300"}
    run = subprocess.run([sys.executable, "-OO", "scripts/demo_ready.py", "--help"], cwd=BACKEND, env=env,
                         capture_output=True, text=True, timeout=60)
    assert run.returncode == 0 and "ports 8000 and 5173" in run.stdout, run.stderr


# --- Start-Demo.bat: its text --------------------------------------------------------------------------
LAUNCHER = ROOT / "Start-Demo.bat"
seed = _load("demo_seed_for_the_launcher", BACKEND / "scripts" / "demo_seed.py")
BEGIN, END = "REM --- the demo's own environment (begin) ---", "REM --- the demo's own environment (end) ---"
# the demo's own process environment (BD-05, SR-15, TR-10, N3129, N3185): each as the launcher sets it
SETTINGS = {
    "ENV": "development",
    "DATABASE_URL": "sqlite:///%DEMO_DIR:\\=/%/phishawareness-demo.db",
    "NIGHTLY_RECOMPUTE": "0",
    "USE_ALEMBIC": "0",                          # a USE_ALEMBIC=1 in backend/.env would leave it unmigrated
    "SIGN_IN_COUNTRIES": "off",
    "MAIL_OUTBOX_DIR": "%DEMO_DIR%\\mail_outbox",
    "DEV_OUTBOX_VIEWER": "1",
    "CONSOLE_URL": "http://localhost:5173",
}


def _lines() -> list[str]:
    """The launcher as cmd reads it: ASCII, each line ended by CR LF (TR-23)."""
    data = LAUNCHER.read_bytes()
    assert data.count(b"\n") == data.count(b"\r\n") > 0 and data.endswith(b"\r\n")
    return data.decode("ascii").split("\r\n")


def _index(lines, text, start=0):
    hits = [i for i, line in enumerate(lines) if text in line and i >= start]
    assert hits, text
    return hits[0]


def _commands(lines):
    """Its lines that do something: no comment, no echo, no label."""
    return [line.strip() for line in lines if line.strip() and not line.strip().upper().startswith(
        ("REM", "ECHO", ":", "@ECHO"))]


def test_the_launcher_is_ascii_with_crlf_line_endings():
    assert _lines()[0] == "@echo off"


def test_the_launcher_sets_the_demos_own_environment_before_anything_runs():
    """In its own process (setlocal), before the readiness check, the seed and the first window; the demo
    folder is <repo>\\demo unless DEMO_DIR (the dry run's) names another; backend\\.env is not switched off
    (its keys are this install's) and nothing writes to it."""
    lines = _lines()
    begin, end = lines.index(BEGIN), lines.index(END)
    block = lines[begin + 1:end]
    assert block[:2] == ['if not defined DEMO_DIR set "DEMO_DIR=%~dp0demo"',
                         'if "%DEMO_DIR:~-1%"=="\\" set "DEMO_DIR=%DEMO_DIR:~0,-1%"']
    assert block[2:] == [f'set "{name}={value}"' for name, value in SETTINGS.items()]
    assert lines[1] == "setlocal" and end < _index(lines, "demo_ready.py") < _index(lines, "demo_seed.py")
    assert _index(lines, "demo_seed.py") < _index(lines, 'start "')
    assert "USE_DOTENV" not in "\r\n".join(lines)
    assert not [c for c in _commands(lines) if ">" in c]       # it writes no file - backend\.env least of all
    # the name the seed takes, and only it (SR-07)
    assert SETTINGS["DATABASE_URL"].endswith("/" + seed.DEMO_DB_NAME)


@pytest.mark.skipif(os.name != "nt", reason="cmd.exe")
@pytest.mark.parametrize("demo_dir", [None, "dry", "dry\\"])
def test_the_environment_block_gives_the_seed_its_demo_database(tmp_path, demo_dir):
    """The block alone, run by cmd in a scratch folder (its %~dp0): the address it makes is the demo
    folder's phishawareness-demo.db, as the seed's guard takes it - with the path's spaces and
    backslashes; DEMO_DIR (the dry run's) moves the folder, a trailing backslash or not."""
    folder = tmp_path / "launcher folder"
    folder.mkdir()
    lines = _lines()
    block = lines[lines.index(BEGIN):lines.index(END) + 1]
    shown = [f"echo {name}=[%{name}%]" for name in ("DEMO_DIR", *SETTINGS)]
    bat = folder / "environment.bat"
    bat.write_bytes("\r\n".join(["@echo off", "setlocal", *block, *shown, ""]).encode("ascii"))
    env = {k: v for k, v in os.environ.items() if k.upper() != "DEMO_DIR"}
    if demo_dir is not None:
        env["DEMO_DIR"] = str(tmp_path / "dry") + demo_dir.removeprefix("dry")      # "\\" kept, as typed
    run = subprocess.run(["cmd", "/d", "/c", str(bat)], env=env, capture_output=True, text=True, timeout=60)
    assert run.returncode == 0 and run.stderr == "", run.stdout + run.stderr
    got = dict(line.split("=", 1) for line in run.stdout.splitlines())
    got = {name: value.removeprefix("[").removesuffix("]") for name, value in got.items()}
    expected = folder / "demo" if demo_dir is None else tmp_path / "dry"
    assert got["DEMO_DIR"] == str(expected)
    assert got["DATABASE_URL"] == f"sqlite:///{expected.as_posix()}/phishawareness-demo.db"
    assert seed.demo_database(got["DATABASE_URL"], seed.demo_folder({"DEMO_DIR": got["DEMO_DIR"]})) \
        == (expected / "phishawareness-demo.db").resolve()
    assert got["MAIL_OUTBOX_DIR"] == str(expected / "mail_outbox")
    assert {name: got[name] for name in SETTINGS if "%" not in SETTINGS[name]} \
        == {name: value for name, value in SETTINGS.items() if "%" not in value}
    assert not (expected / "phishawareness-demo.db").exists()     # it set variables and nothing more


def _failure_labels(lines, upto):
    """Every `goto` before line `upto`: its label's block - to the next label - ends the launcher (exit /b 1)
    and starts nothing."""
    for jump in lines[:upto]:
        if " goto " in f" {jump.strip()} ":
            label = jump.strip().rsplit(" ", 1)[1]
            at = lines.index(f":{label}")
            block = [line.strip() for line in takewhile(lambda text: text[:1] != ":", lines[at + 1:])]
            assert [line for line in block if line][-1] == "pause & exit /b 1", label
            assert not any(line.lower().startswith("start ") for line in block), label
            yield label


def test_the_launcher_checks_the_keys_and_ports_then_seeds_at_every_start():
    """The readiness check (keys, ports 8000 and 5173 - SR-15) and the seed, each before the first window
    and stopping the launcher when it fails; nothing before the seed can jump past it, so it runs at every
    start (CP-03)."""
    lines = _lines()
    ready_at, seed_at = _index(lines, "demo_ready.py"), _index(lines, "demo_seed.py")
    assert lines[ready_at].strip() == '"%PYEXE%" scripts\\demo_ready.py'
    assert lines[ready_at + 1].strip() == "if errorlevel 1 goto NOTREADY"
    assert lines[seed_at].strip() == '"%PYEXE%" scripts\\demo_seed.py'
    assert lines[seed_at + 1].strip() == "if errorlevel 1 goto SEEDFAIL"
    assert sorted(_failure_labels(lines, seed_at + 2)) == ["NONODE", "NOTREADY", "NOVENV", "SEEDFAIL"]
    # the file npm writes last: the folder alone may be an install that was stopped (chat 75, scripts-5)
    assert [line for line in lines if line.endswith(" goto NONODE")] \
        == ['if not exist "%~dp0frontend\\node_modules\\.package-lock.json" goto NONODE']
    assert lines[_index(lines, 'set "PYEXE=')].strip() \
        == 'set "PYEXE=%~dp0backend\\.venv\\Scripts\\python.exe"'
    assert _index(lines, 'cd /d "%~dp0backend"') < ready_at


def test_the_launcher_starts_the_api_and_the_console_and_nothing_else():
    """The API on 127.0.0.1:8000, through the script that takes the start's lock for as long as it runs
    (I-c, N3730); the console with Vite by node itself, as run_web.bat starts it - never --host, never
    run_web.bat (its npm ci); no GoPhish, no portal; the console opened on http://localhost:5173, never
    127.0.0.1 (decision 18)."""
    lines = _lines()
    starts = [line.strip() for line in lines if re.search(r"(^| )start ", line.strip().lower())
              and line in _commands(lines)]
    assert starts == [
        'start "PhishAwareness demo - API" /d "%~dp0backend" cmd /k ".venv\\Scripts\\python.exe '
        'scripts\\demo_api.py --host 127.0.0.1 --port 8000"',
        'start "PhishAwareness demo - console" /d "%~dp0frontend" cmd /k '
        '"node node_modules\\vite\\bin\\vite.js --strictPort"',
        'start "" http://localhost:5173',
    ]
    wait = _index(lines, "demo_ready.py --wait")
    assert _index(lines, 'start "PhishAwareness demo - console"') < wait < _index(lines, 'start "" http://')
    assert lines[wait + 1].strip() == "if errorlevel 1 goto NOTSTARTED"
    assert "NOTSTARTED" in set(_failure_labels(lines, wait + 2))     # it starts nothing, and ends with 1
    commands = " ".join(_commands(lines)).lower()
    for never in ("gophish", "portal", "8100", "3333", "run_web", "run_api", "0.0.0.0", "127.0.0.1:5173"):
        assert never not in commands, never
    assert "--host" not in starts[1]


@pytest.mark.skipif(os.name != "nt", reason="cmd.exe")
@pytest.mark.parametrize("name", ["with space (1)", "R&D x", "a %ODDNAME% b", "up^caret"])
def test_its_two_windows_start_whatever_the_folder_is_called(tmp_path, monkeypatch, name):
    """Start-5 of the check of the fixes (N3854): in a folder with an "&" in its path `npm run dev` starts
    nothing, because of the file npm starts Vite through. The two start lines themselves, without the windows
    (/b /wait, cmd /c), on stand-ins that say where they run; node is the real one."""
    monkeypatch.setenv("ODDNAME", "elsewhere")
    folder = tmp_path / name
    bin_ = folder / "frontend" / "node_modules" / "vite" / "bin"
    bin_.mkdir(parents=True)
    (bin_ / "vite.js").write_text("console.log('vite', process.argv.slice(2).join(' '), 'in', process.cwd())",
                                  encoding="ascii")
    scripts = folder / "backend" / "scripts"
    scripts.mkdir(parents=True)
    (scripts / "demo_api.py").write_text("import os, sys\nprint('api', *sys.argv[1:], 'in', os.getcwd())",
                                         encoding="ascii")
    starts = [line for line in _lines() if line.startswith('start "PhishAwareness demo - ')]
    lines = [re.sub(r'^start ("[^"]+")', r"start \1 /b /wait", line).replace(" cmd /k ", " cmd /c ")
             .replace(".venv\\Scripts\\python.exe", Path(sys.executable).as_posix().replace("/", "\\"))
             for line in starts]
    if " " in sys.executable:                       # cmd /c "<path with a space> ..." would end at the space
        lines = [line.replace(sys.executable, "%PYTHON_OF_THE_TEST%") for line in lines]
        monkeypatch.setenv("PYTHON_OF_THE_TEST", f'"{sys.executable}"')
    (folder / "starts.bat").write_bytes("\r\n".join(["@echo off", *lines, ""]).encode("ascii"))
    run = subprocess.run(["cmd", "/d", "/c", ".\\starts.bat"], cwd=folder, stdin=subprocess.DEVNULL,
                         capture_output=True, text=True, timeout=120)
    assert run.stderr == "" and run.stdout.splitlines() == [
        f"api --host 127.0.0.1 --port 8000 in {folder / 'backend'}",
        f"vite --strictPort in {folder / 'frontend'}"]


def _after_the_windows(tmp_path, *, answered: bool) -> subprocess.CompletedProcess:
    """The launcher from its wait to its end, run by cmd in a scratch folder with nothing of the demo's: the
    wait replaced by its exit status, the browser by a line that says it."""
    lines = _lines()
    tail = lines[_index(lines, "REM --- 4. "):]
    stands_for = {'"%PYEXE%" scripts\\demo_ready.py --wait': f"cmd /d /c exit {0 if answered else 1}",
                  'start "" http://localhost:5173': "echo [the browser opened]"}
    assert [line for line in _commands(tail) if line in stands_for] == list(stands_for)
    run = [stands_for.get(line, line) for line in tail]
    assert not [c for c in _commands(run) if "start" in c.lower().split() or "%PYEXE%" in c]
    bat = tmp_path / "after the windows.bat"
    bat.write_bytes("\r\n".join(["@echo off", "setlocal", *run]).encode("ascii"))
    return subprocess.run(["cmd", "/d", "/c", str(bat)], stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, timeout=60)


@pytest.mark.skipif(os.name != "nt", reason="cmd.exe")
def test_the_launcher_says_the_demo_runs_once_both_answer(tmp_path):
    run = _after_the_windows(tmp_path, answered=True)
    assert run.returncode == 0 and run.stderr == "", run.stdout + run.stderr
    assert "[the browser opened]" in run.stdout and "The demo is running" in run.stdout
    assert "[ERROR]" not in run.stdout


@pytest.mark.skipif(os.name != "nt", reason="cmd.exe")
def test_the_launcher_never_says_the_demo_runs_when_it_does_not_answer(tmp_path):
    """Phase 9c, F-d: the wait for the API or the console failed - and the window still ended with "The demo
    is running". It says what failed and what to do, opens no browser and ends with 1."""
    run = _after_the_windows(tmp_path, answered=False)
    assert run.returncode == 1 and run.stderr == "", run.stdout + run.stderr
    said = " ".join(run.stdout.split())
    assert "[the browser opened]" not in said and "is running" not in said and "SETUP CODE" not in said
    assert "[ERROR] The demo did not start" in said
    # the port of the line above it (demo_ready.py --wait), and the window it belongs to - by its title
    assert "8000: the window \"PhishAwareness demo - API\"" in said
    assert "5173: the window \"PhishAwareness demo - console\"" in said
    steps = [said.index(part) for part in ("Read the last lines", "Close both", "Start-Demo.bat again")]
    assert steps == sorted(steps)


def test_the_launcher_installs_nothing_and_names_no_real_database():
    """No pip, no npm ci or install, no venv made, no keys written (BD-21); no database but the demo's -
    neither the real install's nor the portal's (SR-07); nothing deleted."""
    lines = _lines()
    text = "\r\n".join(lines).lower()
    for never in ("pip", "npm ci", "npm install", "-m venv", "make_local_secrets", "setup.ps1",
                  "run_web.bat"):
        assert never not in text, never
    assert set(re.findall(r"[\w.-]+\.db\b", text)) == {"phishawareness-demo.db"}
    assert not [c for c in _commands(lines) if c.lower().startswith(("del ", "rmdir ", "rd ", "erase "))]


def test_the_launcher_tells_how_to_read_the_setup_link():
    """TR-10: the viewer refuses a click from another page (routes_dev.py) - the address is typed; with
    SMTP_HOST in backend/.env the link is in the mailbox instead. The setup screen has had no link of its own
    to the viewer since chat 75 (N3841), and the launcher speaks of none."""
    text = "\r\n".join(_lines())
    assert "http://localhost:8000/dev/outbox" in text and "TYPING" in text and "SMTP server" in text
    assert "own link" not in text and "<a " not in (
        ROOT / "frontend/src/components/Setup.jsx").read_text(encoding="utf-8")
    assert "SETUP CODE" in text and "never on 127.0.0.1" in text


def test_the_real_install_launcher_is_left_as_it_was():
    """Start-PhishAwareness.bat is not changed: its test refuses the word demo (test_install_scripts)."""
    assert "demo" not in LAUNCHER.with_name("Start-PhishAwareness.bat").read_text(encoding="ascii").lower()


def test_nothing_of_the_demo_folder_is_ever_committed():
    """N3187: demo/ holds the user's password hash, two-step secret and Claude key - its database, the
    copies startup and the reset take, the kept copy, the outbox: the whole folder is git-ignored."""
    import shutil
    if not shutil.which("git"):
        pytest.skip("git is not available")
    for rel in ("demo/phishawareness-demo.db", "demo/phishawareness-demo.db-wal",
                "demo/phishawareness-demo.db-shm", "demo/phishawareness-demo.kept.db",
                "demo/phishawareness-demo.db.pre-f0a1b2c3d4e5-20261219T120000Z.bak",
                "demo/mail_outbox/20261219-setup.eml", "demo/notes.txt", "demo/any/thing"):
        run = subprocess.run(["git", "check-ignore", "-q", "--no-index", rel], cwd=ROOT)
        assert run.returncode == 0, f"{rel} is not git-ignored"
