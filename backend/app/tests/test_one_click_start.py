"""The one-click start of the real install (final security review, chat 75): Start-PhishAwareness.bat, the
four .bat files it opens in windows of their own, and what they run from backend/scripts.

- It asks its ports first, and starts nothing when one is taken (scripts-2). The API's own script asks again
  and holds a lock while it runs: a second API ends before the app's start, which would put a new setup code
  in the place of the one the first API's window shows.
- Its windows start whatever the project's folder is called (scripts-9), and so does setup.bat.
- What portal/.env says counts for the portal it opens (scripts-4), and FORWARDED_ALLOW_IPS in either app's
  .env counts for uvicorn (docs-2).

The launcher itself is never run here: it installs software and opens windows. Its text is read, as
test_install_scripts.py reads it, and single lines of it are run in cmd in scratch folders, on stand-ins."""
import importlib.util
import os
import re
import socket
import subprocess
import sys
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from app.config import settings
from app.tests.test_demo_start import _free_port, _setup_with, _until, _window

BACKEND = Path(__file__).resolve().parents[2]
ROOT = BACKEND.parent
LAUNCHER = "Start-PhishAwareness.bat"
windows = pytest.mark.skipif(os.name != "nt", reason="cmd.exe")


def _load(name):
    spec = importlib.util.spec_from_file_location(f"{name}_under_test", BACKEND / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _lines(name):
    return (ROOT / name).read_bytes().decode("ascii").split("\r\n")


def _at(lines, text):
    [at] = [i for i, line in enumerate(lines) if line == text]
    return at


# --- its ports ----------------------------------------------------------------------------------------------
@pytest.fixture
def listening():
    """A port this test listens on: another program's."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        yield s.getsockname()[1]


def test_the_ports_asked_are_the_ones_its_windows_take():
    ports = _load("ports_free").PORTS
    served = {int(re.search(r"--port (\d+)", (ROOT / name).read_text(encoding="ascii"))[1])
              for name in ("run_api.bat", "run_portal.bat")}
    vite = re.search(r"\n    port: (\d+),\n", (ROOT / "frontend/vite.config.js").read_text(encoding="utf-8"))
    assert set(ports) == served | {int(vite[1])}


def test_a_taken_port_is_named_and_what_to_do(monkeypatch, capsys, listening):
    ports_free, free = _load("ports_free"), _free_port()
    monkeypatch.setattr(ports_free, "PORTS", {free: "the API", listening: "the console"})
    assert ports_free.main() == 1
    out, err = capsys.readouterr()
    assert out == "" and f"port {listening}, which the console needs" in err and str(free) not in err
    assert "close its windows first" in err and "Close that first" in err
    monkeypatch.setattr(ports_free, "PORTS", {free: "the API"})
    assert ports_free.main() == 0
    assert capsys.readouterr() == ("", "")


def test_the_launcher_asks_its_ports_before_it_installs_and_again_before_its_windows():
    """With Python itself, the virtual environment is not there at a first start. The second question is for a
    start that came while this one installed; a taken port ends the launcher, and nothing is started."""
    lines = _lines(LAUNCHER)
    ask = [i for i, line in enumerate(lines) if "ports_free.py" in line and not line.startswith("REM")]
    assert [lines[i] for i in ask] == [r"py -3.12 backend\scripts\ports_free.py"] * 2
    assert [lines[i + 1] for i in ask] == ["if errorlevel 1 goto TAKEN"] * 2
    first_window = next(i for i, line in enumerate(lines) if line.startswith("start "))
    installs = next(i for i, line in enumerate(lines) if "-m venv" in line)
    assert _at(lines, "if errorlevel 1 goto NOPY") < ask[0] < _at(lines, "cd backend") < installs
    assert _at(lines, "cd ..") < ask[1] < first_window
    between = lines[ask[1] + 2:first_window]
    assert not [line for line in between if line and not line.startswith(("REM", "echo"))]
    label = _at(lines, ":TAKEN")
    assert lines[label + 1].startswith("echo [ERROR] ") and lines[label + 2] == "pause & exit /b 1"


def test_the_console_takes_its_own_port_or_none():
    """Vite moved to the next port when 5173 was taken, and the browser opened what answers on 5173 - the
    demo's console, say. run_web.bat then says why and waits: `call`, npm is a batch file itself."""
    lines = _lines("run_web.bat")
    at = _at(lines, "call npm run dev -- --strictPort")
    assert lines[at + 1:] == ["pause", ""]


# --- one API at a time --------------------------------------------------------------------------------------
@pytest.fixture
def install(tmp_path, monkeypatch):
    """An install with nothing in it yet: a database that is not there, a lock's file of its own."""
    for name, value in {"DATABASE_URL": f"sqlite:///{(tmp_path / 'install.db').as_posix()}",
                        "ENV": "development", "SECRET_KEY": settings.SECRET_KEY, "USE_DOTENV": "0",
                        "ENCRYPTION_KEY": Fernet.generate_key().decode(), "ENCRYPTION_OLD_KEYS": "",
                        "UPKEEP": "0", "MAIL_OUTBOX_DIR": str(tmp_path / "outbox")}.items():
        monkeypatch.setenv(name, value)
    return tmp_path


# run_api.bat's script, on a lock's file of this test's: another API may run in this checkout
_API_START = f"""
import sys
from pathlib import Path
sys.path.insert(0, r"{BACKEND / 'scripts'}")
import api_start
api_start.LOCK = Path(sys.argv[1])
api_start.LOCK_WAIT_S = 0.5
sys.exit(api_start.main(sys.argv[2:]))
"""


def _api(folder, port):
    """run_api.bat's own command, on a port of this test's."""
    [command] = re.findall(r'^"\.venv\\Scripts\\python\.exe" (.*) --port 8000\r?$',
                           (ROOT / "run_api.bat").read_text(encoding="ascii"), re.M)
    given = command.split()
    if given[0] == r"scripts\api_start.py":
        given[:1] = ["-c", _API_START, str(folder / "api.lock")]
    return [sys.executable, *given, "--port", str(port)]


def _run(command):
    return subprocess.run(command, cwd=BACKEND, capture_output=True, text=True, timeout=120)


def test_a_second_api_ends_before_it_touches_the_setup_code_of_the_first(install):
    """The last check's sec-2 in the real launcher: a second start at any time before there is a super
    administrator replaced the setup code, and the code in the window of the API that runs was refused."""
    port, output = _free_port(), install / "the first API's window.txt"
    with _window(_api(install, port), output) as api:
        _until(output, "Started server process")
        second = [_run(_api(install, port))]                             # while the first one starts
        code = re.search(r"Setup code:\s+(\S+)", _until(output, "Uvicorn running on"))[1]
        second.append(_run(_api(install, port)))                         # while it runs
        assert _setup_with(port, code) == 202 and api.poll() is None
    for told in second:
        assert told.returncode == 1 and told.stdout == "", told.stdout + told.stderr
        assert told.stderr.count("\n") == 1 and "starting or running already" in told.stderr
        assert "Close this window" in told.stderr


def test_an_api_whose_port_another_program_has_changes_nothing(install, listening):
    """The demo runs on 8000: the real API migrated the real database, and only then found the port taken."""
    told = _run(_api(install, listening))
    assert told.returncode == 1 and told.stdout == "", told.stdout + told.stderr
    assert f"already answers on port {listening}" in told.stderr and "Traceback" not in told.stderr
    assert not (install / "install.db").exists()


def test_an_api_that_cannot_have_its_lock_does_not_start(install):
    (install / "api.lock").mkdir()
    told = _run(_api(install, _free_port()))
    assert told.returncode == 1 and "api.lock" in told.stderr and "Traceback" not in told.stderr
    assert not (install / "install.db").exists() and os.listdir(install / "api.lock") == []


# --- the folder it is in ------------------------------------------------------------------------------------
# what a folder may be called: each of the last four stopped something before (scripts-9)
FOLDERS = ["with space (1)", "R&D x", "a %ODDNAME% b", "up^caret", "O'Brien"]


@pytest.fixture(params=FOLDERS)
def folder(request, tmp_path, monkeypatch):
    """A folder of that name; ODDNAME is a variable that is set."""
    monkeypatch.setenv("ODDNAME", "elsewhere")
    made = tmp_path / request.param
    made.mkdir()
    return made


def _bat(path, lines):
    path.write_bytes("\r\n".join(["@echo off", *lines, ""]).encode("ascii"))


def _run_bat(folder, name, **env):
    """Run from its own folder, as from a prompt there: only what the file does with its path counts."""
    return subprocess.run(["cmd", "/d", "/c", f".\\{name}"], cwd=folder, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=120, env={**os.environ, **env})


@windows
def test_the_launchers_windows_find_their_files_whatever_the_folder_is_called(folder):
    """Its own four start lines, without the windows (/b /wait, and cmd /c, which reads its line as /k does),
    on stand-ins. With an "&" in the path each window started nothing, and the launcher said "Running"."""
    starts = [line for line in _lines(LAUNCHER) if line.startswith('start "') and " cmd /k " in line]
    files = [re.search(r"run_\w+\.bat", line)[0] for line in starts]
    assert files == ["run_gophish.bat", "run_api.bat", "run_web.bat", "run_portal.bat"]
    for name in files:
        _bat(folder / name, ['cd /d "%~dp0."', f'echo {name} in "%CD%"'])
    _bat(folder / "starts.bat", [re.sub(r'^start ("[^"]+")', r"start \1 /b /wait", line)
                                 .replace(" cmd /k ", " cmd /c ") for line in starts])
    # with this variable set, cmd takes no program from the folder it is in unless the name says so (".\")
    for more in ({}, {"NoDefaultCurrentDirectoryInExePath": "1"}):
        run = _run_bat(folder, "starts.bat", **more)
        assert run.stderr == "" and run.stdout.splitlines() == [f'{name} in "{folder}"' for name in files]


@windows
def test_setup_asks_for_the_administrator_whatever_the_folder_is_called(folder):
    """setup.bat's own line, without the administrator (no UAC prompt in a test), on a stand-in for setup.ps1.
    It starts PowerShell itself: Windows starts a .bat as administrator through `cmd /C "<path>"`, which an
    "&" in the path stops. The copy ends when it is started a second time: the line as it was started
    setup.bat itself, and not elevated that never ends."""
    lines = _lines("setup.bat")
    [at] = [i for i, line in enumerate(lines) if "-Verb RunAs" in line]
    asks = [lines[at - 1], lines[at].replace("-Verb RunAs", "-NoNewWindow -Wait")]
    _bat(folder / "setup.bat", ["if defined ASKED_ONCE exit /b", "set ASKED_ONCE=1",
                                *(asks if lines[at - 1].startswith("set ") else asks[1:])])
    (folder / "setup.ps1").write_text("[Console]::Out.Write('setup in ' + $PSScriptRoot)\r\n",
                                      encoding="ascii")
    run = _run_bat(folder, "setup.bat")
    assert run.stderr == "" and run.stdout == f"setup in {folder}"
    assert "-FilePath (Join-Path $PSHOME 'powershell.exe')" in lines[at]
    assert lines[at + 1:at + 4] == ["exit /b", "", ":ELEVATED"]


@windows
def test_gophish_is_found_whatever_the_folder_is_called(folder):
    """run_gophish.bat, but for the program itself. Its line that names the folder ran what stands after an
    "&" there as a command."""
    (folder / "project").mkdir()
    (folder / "gophish-v1").mkdir()
    lines = _lines("run_gophish.bat")
    lines[_at(lines, "gophish.exe")] = 'echo started in "%CD%"'
    _bat(folder / "project" / "run_gophish.bat", lines[1:-2])
    run = _run_bat(folder / "project", "run_gophish.bat")
    assert run.stderr == "" and f'started in "{folder / "gophish-v1"}"' in run.stdout.splitlines()


# --- portal/.env --------------------------------------------------------------------------------------------
_PORTAL_SETTINGS = """
import os
from app.config import settings
print("portal:", settings.PA_BASE_URL, settings.AUTO_SYNC_SECONDS)
print("given:", [name for name in ("PA_BASE_URL", "PORTAL_AUTO_SYNC_SECONDS") if name in os.environ])
"""


@windows
@pytest.mark.parametrize(("env_file", "said"), [
    ("PA_BASE_URL=https://phish.corp.example\nPORTAL_AUTO_SYNC_SECONDS=0\n",
     "portal: https://phish.corp.example 0"),
    ("PORTAL_AUTO_SYNC_SECONDS=900\n", "portal: http://127.0.0.1:8000 900")])
def test_the_portal_it_opens_has_what_its_env_file_says(tmp_path, monkeypatch, env_file, said):
    """run_portal.bat set both itself when the shell had not, and a variable wins over the file: the portal
    asked 127.0.0.1:8000 whatever the file named - an administrator's typed password went there - and synced
    every 300 s after the file had switched it off. The .bat's own lines and the portal's own config.py, on a
    scratch portal; only pip and uvicorn are left out."""
    portal = tmp_path / "portal"
    (portal / "app").mkdir(parents=True)
    (portal / "app" / "config.py").write_bytes((ROOT / "portal/app/config.py").read_bytes())
    (portal / ".env").write_text(env_file, encoding="utf-8")
    (portal / "show.py").write_text(_PORTAL_SETTINGS, encoding="utf-8")
    lines = _lines("run_portal.bat")
    [python] = [i for i, line in enumerate(lines) if line.startswith('set "PYEXE=')]
    lines[python] = f'set "PYEXE={sys.executable}"'
    [uvicorn] = [i for i, line in enumerate(lines) if " -m uvicorn app.main:app --port 8100" in line]
    lines[uvicorn] = '"%PYEXE%" show.py'
    _bat(tmp_path / "run_portal.bat", [line for line in lines[1:-2] if " -m pip " not in line])
    for name in ("PA_BASE_URL", "PORTAL_AUTO_SYNC_SECONDS", "PORTAL_USE_DOTENV"):
        monkeypatch.delenv(name, raising=False)
    run = _run_bat(tmp_path, "run_portal.bat")
    assert run.stderr == "" and said in run.stdout.splitlines(), run.stdout
    monkeypatch.setenv("PORTAL_USE_DOTENV", "0")                 # nothing of the launcher's own then
    assert "given: []" in _run_bat(tmp_path, "run_portal.bat").stdout.splitlines()


# --- FORWARDED_ALLOW_IPS ------------------------------------------------------------------------------------
# uvicorn as it is, but that it says which proxies it trusts in place of serving
_TRUSTS = """
import sys
import uvicorn

def says(server, sockets=None):
    print("trusts", server.config.forwarded_allow_ips)
    server.started = True
uvicorn.Config.load_app = lambda config: None          # the app itself is not needed
uvicorn.Server.run = says
"""
_NAMED = "FORWARDED_ALLOW_IPS=10.0.0.5\n"
PROXY = [
    (_NAMED, {}, "10.0.0.5"),
    (_NAMED, {"FORWARDED_ALLOW_IPS": "10.0.0.9"}, "10.0.0.9"),       # the shell wins, as over every setting
    (_NAMED, {"DOTENV": "0"}, "127.0.0.1"),                          # told not to read the file
    ("# nothing\n", {}, "127.0.0.1"),
    (None, {}, "127.0.0.1"),                                         # uvicorn ends at a file not there
]


@pytest.fixture
def no_proxy_named(monkeypatch):
    for name in ("FORWARDED_ALLOW_IPS", "USE_DOTENV", "PORTAL_USE_DOTENV"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


@pytest.mark.parametrize(("env_file", "shell", "trusted"), PROXY)
def test_the_api_trusts_the_proxy_its_env_file_names(tmp_path, no_proxy_named, env_file, shell, trusted):
    """docs-2: uvicorn takes FORWARDED_ALLOW_IPS before it loads the app, and the app read backend/.env
    only then: the value did nothing, without a word. Every client had the proxy's own address, a private one,
    which counts as inside, so an organisation on Block let a sign-in from any country through."""
    if env_file is not None:
        (tmp_path / ".env").write_text(env_file, encoding="utf-8")
    for name, value in shell.items():
        no_proxy_named.setenv("USE_DOTENV" if name == "DOTENV" else name, value)
    start = _TRUSTS + _API_START.replace("api_start.LOCK_WAIT_S = 0.5\n",
                                         "api_start.ENV_FILE = api_start.LOCK.with_name('.env')\n")
    run = _run([sys.executable, "-c", start, str(tmp_path / "api.lock"), "--port", str(_free_port())])
    assert run.returncode == 0 and run.stdout.split() == ["trusts", trusted], run.stdout + run.stderr


@windows
@pytest.mark.parametrize(("env_file", "shell", "trusted"), PROXY)
def test_the_portal_trusts_the_proxy_its_env_file_names(tmp_path, no_proxy_named, env_file, shell, trusted):
    (tmp_path / "portal").mkdir()
    if env_file is not None:
        (tmp_path / "portal" / ".env").write_text(env_file, encoding="utf-8")
    for name, value in shell.items():
        no_proxy_named.setenv("PORTAL_USE_DOTENV" if name == "DOTENV" else name, value)
    (tmp_path / "portal" / "trusts.py").write_text(_TRUSTS + "uvicorn.main(sys.argv[1:])\n", encoding="utf-8")
    lines = [line.replace('"%PYEXE%" -m uvicorn', '"%PYEXE%" trusts.py') for line in _lines("run_portal.bat")]
    [python] = [i for i, line in enumerate(lines) if line.startswith('set "PYEXE=')]
    lines[python] = f'set "PYEXE={sys.executable}"'
    _bat(tmp_path / "run_portal.bat", [line for line in lines[1:-2] if " -m pip " not in line])
    run = _run_bat(tmp_path, "run_portal.bat")
    assert run.returncode == 0 and f"trusts {trusted}" in run.stdout.splitlines(), run.stdout + run.stderr
