"""The one-click start of the real install (final security review, chat 75): Start-PhishAwareness.bat, the
four .bat files it opens in windows of their own, what they run from backend/scripts, and setup.

- It asks its ports first, and starts nothing when one is taken (scripts-2). The API's own script asks again
  and holds a lock while it runs: a second API ends before the app's start, which would put a new setup code
  in the place of the one the first API's window shows.
- Its windows start whatever the project's folder is called (scripts-9), and so does setup.bat.
- What portal/.env says counts for the portal it opens (scripts-4), and FORWARDED_ALLOW_IPS in either app's
  .env counts for uvicorn (docs-2).
- What was installed in part is installed again (scripts-5), and what failed to install is never called
  installed (scripts-6).
- Of GoPhish only the published file is unpacked (scripts-7).

The launcher itself is never run here: it installs software and opens windows. Its text is read, as
test_install_scripts.py reads it, and single lines of it are run in cmd in scratch folders, on stand-ins."""
import hashlib
import importlib.util
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import zipfile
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
    demo's console, say. The window then says why, and waits. Vite is started by node itself: the file npm
    starts it through (node_modules/.bin/vite.cmd) finds nothing when the folder's path has an "&" in it."""
    lines = _lines("run_web.bat")
    at = _at(lines, r"node node_modules\vite\bin\vite.js --strictPort")
    package = json.loads((ROOT / "frontend/package.json").read_text(encoding="utf-8"))
    assert package["scripts"]["dev"] == "vite"                       # the same program `npm run dev` starts
    assert lines[at + 1:at + 3] == ["pause", "exit /b"]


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
    (folder / "gophish-v1" / "gophish.exe").write_bytes(b"")
    lines = _lines("run_gophish.bat")
    lines[_at(lines, "gophish.exe")] = 'echo started in "%CD%"'
    _bat(folder / "project" / "run_gophish.bat", lines[1:-2])
    run = _run_bat(folder / "project", "run_gophish.bat")
    assert run.stderr == "" and f'started in "{folder / "gophish-v1"}"' in run.stdout.splitlines()


# --- portal/.env --------------------------------------------------------------------------------------------
UVICORN = "-m uvicorn app.main:app --port 8100 %ENVFILE%"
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
    [uvicorn] = [i for i, line in enumerate(lines) if UVICORN in line]
    lines[uvicorn] = lines[uvicorn].replace(UVICORN, "show.py")
    _bat(tmp_path / "run_portal.bat", [line for line in lines[1:] if " -m pip " not in line])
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
    _bat(tmp_path / "run_portal.bat", [line for line in lines[1:] if " -m pip " not in line])
    run = _run_bat(tmp_path, "run_portal.bat")
    assert run.returncode == 0 and f"trusts {trusted}" in run.stdout.splitlines(), run.stdout + run.stderr


# --- an install that was stopped half-way -------------------------------------------------------------------
POWERSHELL = str(Path(os.environ.get("SystemRoot", "C:/Windows"))
                 / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe")
PIP = ".venv/Lib/site-packages/pip-99.0.dist-info"
STAGES = ["nothing", "python alone", "pip in part", "whole"]


def _between(name, first, last):
    """The lines of `name` from the one that starts with `first` to the one before `last`'s."""
    lines = _lines(name)
    start = next(i for i, line in enumerate(lines) if line.startswith(first))
    return lines[start:next(i for i, line in enumerate(lines) if i > start and line.startswith(last))]


def _run_ps1(folder, lines, timeout=120):
    """Lines of setup.ps1 in Windows PowerShell, as setup.bat starts it; a question is answered at once."""
    script = folder / "lines.ps1"
    script.write_bytes("\r\n".join([
        "$ErrorActionPreference = 'Stop'", "function Step($msg) { Write-Host $msg }",
        "function Read-Host($prompt) { Write-Host \"asked: $prompt\" }", *lines, ""]).encode("ascii"))
    return subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                           str(script)], cwd=folder, capture_output=True, text=True, timeout=timeout)


@pytest.fixture(params=STAGES)
def venv_stage(request, tmp_path):
    """backend/.venv as Python's own `-m venv` leaves it when it is stopped: python.exe comes first, pip's
    files after it, and pip's own list of them (RECORD) last of all."""
    backend = tmp_path / "backend"
    backend.mkdir()
    if request.param != "nothing":
        subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(backend / ".venv")], check=True,
                       timeout=120)
    if request.param in ("pip in part", "whole"):
        (backend / PIP).mkdir(parents=True)
        (backend / PIP / "METADATA").write_text("Metadata-Version: 2.1\nName: pip\nVersion: 99.0\n",
                                                encoding="utf-8")
    if request.param == "whole":
        (backend / PIP / "RECORD").write_text("pip/__init__.py,,\n", encoding="utf-8")
    return request.param, tmp_path


@windows
def test_the_launcher_makes_a_half_made_environment_again(venv_stage):
    """The first start takes minutes, and the person closes its window (scripts-5): python.exe was there, so
    every later start skipped the making and ended with "No module named pip" and advice about the internet
    connection. `pip --version` is no test for it: it answers with a part of pip still missing."""
    stage, folder = venv_stage
    lines = _between(LAUNCHER, "REM --- 2. backend venv", ":DEPS")
    [make] = [i for i, line in enumerate(lines) if line == "py -3.12 -m venv .venv"]
    lines[make] = "(if exist .venv (echo made over the old one) else echo made anew) & cmd /d /c exit 0"
    _bat(folder / "makes.bat", [*lines, ":DEPS", "echo goes on"])
    run = _run_bat(folder, "makes.bat")
    assert ("made anew" in run.stdout) == (stage != "whole") and "over the old one" not in run.stdout
    assert run.stdout.splitlines()[-1] == "goes on" and run.stderr == ""


@windows
def test_setup_makes_a_half_made_environment_again(venv_stage):
    stage, folder = venv_stage
    lines = _between("setup.ps1", "Set-Location (Join-Path $Root 'backend')", "# hash-checked installs")
    made = "function py { Write-Host \"py $args\"; $global:LASTEXITCODE = 0 }"
    run = _run_ps1(folder, [made, f"$Root = '{folder}'", *lines, "Write-Host \"goes on with $vpy\""])
    assert run.returncode == 0 and run.stderr == "", run.stdout + run.stderr
    assert ("py -3.12 -m venv --clear .venv" in run.stdout) == (stage != "whole")
    assert run.stdout.splitlines()[-1] == r"goes on with .\.venv\Scripts\python.exe"


@pytest.fixture
def web(tmp_path, monkeypatch):
    """run_web.bat beside a frontend folder, with an npm and a node that say what they are asked. That npm
    writes what the real one writes last, unless it fails."""
    (tmp_path / "bin").mkdir()
    _bat(tmp_path / "bin" / "npm.cmd", [
        "echo asked: npm %*", 'if not "%NPM_CI%"=="0" exit /b %NPM_CI%',
        "if not exist node_modules mkdir node_modules", "echo {}>node_modules\\.package-lock.json"])
    _bat(tmp_path / "bin" / "node.cmd", ["echo asked: node %*"])
    (tmp_path / "frontend").mkdir()
    (tmp_path / "run_web.bat").write_bytes((ROOT / "run_web.bat").read_bytes())
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("NPM_CI", "0")
    return tmp_path


VITE = r"node node_modules\vite\bin\vite.js --strictPort"


@windows
@pytest.mark.parametrize(("there", "asked"), [
    ((), ["npm ci", VITE]), (("node_modules/react/index.js",), ["npm ci", VITE]),
    (("node_modules/react/index.js", "node_modules/.package-lock.json"), [VITE])])
def test_the_console_installs_again_what_was_installed_in_part(web, there, asked):
    """npm writes node_modules/.package-lock.json when everything else is there; the folder itself comes
    first, and run_web.bat asked for the folder."""
    for rel in there:
        path = web / "frontend" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf-8")
    run = _run_bat(web, "run_web.bat")
    assert re.findall(r"^asked: (.*?) *$", run.stdout, re.M) == asked


@windows
@pytest.mark.parametrize("code", ["1", "-4082"])
def test_a_console_that_could_not_be_installed_is_not_started(web, monkeypatch, code):
    """Start-2 of the check of the fixes (N3852): npm ends with a number below 0 when a file is held open
    (EBUSY), which `if errorlevel 1` does not see."""
    monkeypatch.setenv("NPM_CI", code)
    run = _run_bat(web, "run_web.bat")
    assert run.returncode == 1 and "asked: node" not in run.stdout and "[ERROR]" in run.stdout


# --- two windows of the same file (start-3 and start-4 of the check of the fixes; N3852, N3853) -------------
HOLDS = """
import pathlib, sys, time
print("holds:", *sys.argv[1:], flush=True)
end = time.monotonic() + 60
while not pathlib.Path("go on").exists() and time.monotonic() < end:
    time.sleep(0.05)
"""


@windows
def test_a_second_window_does_not_install_beside_the_first(web, tmp_path):
    """Two `npm ci` in one folder take each other's files away: both failed, and nothing was installed."""
    (web / "frontend" / "holds.py").write_text(HOLDS, encoding="ascii")
    npm = web / "bin" / "npm.cmd"
    npm.write_bytes(npm.read_bytes().replace(b"@echo off", b'@echo off\r\n"' + sys.executable.encode()
                                             + b'" holds.py npm %*'))
    said = tmp_path / "the first window.txt"
    with _window(["cmd", "/d", "/c", str(web / "run_web.bat")], said) as first:
        _until(said, "holds: npm ci")
        second = _run_bat(web, "run_web.bat")
        assert second.returncode == 1 and "asked: " not in second.stdout, second.stdout
        assert "holds:" not in second.stdout and "Another window is installing" in second.stdout
        (web / "frontend" / "go on").touch()
        first.communicate(b"\r\n", timeout=60)
    assert re.findall(r"^asked: (.*?) *\r?$", said.read_text(), re.M) == ["npm ci", VITE]
    assert "asked: node" in _run_bat(web, "run_web.bat").stdout                   # and the next start works


@windows
def test_a_second_portal_ends_before_it_loads_the_app(folder, tmp_path):
    """On a new install two portals made the database at the same moment, and one of them, at times both,
    ended in "table ... already exists". Whatever the folder is called: the line has its path in it."""
    (folder / "portal").mkdir()
    (folder / "portal" / "holds.py").write_text(HOLDS, encoding="ascii")
    lines = [line.replace(UVICORN, "holds.py portal") for line in _lines("run_portal.bat")]
    [python] = [i for i, line in enumerate(lines) if line.startswith('set "PYEXE=')]
    lines[python] = f'set "PYEXE={sys.executable}"'
    _bat(folder / "run_portal.bat", [line for line in lines[1:] if " -m pip " not in line])
    said = tmp_path / "the first window.txt"
    with open(said, "wb") as out:
        first = subprocess.Popen(["cmd", "/d", "/c", ".\\run_portal.bat"], cwd=folder,
                                 stdin=subprocess.PIPE, stdout=out, stderr=subprocess.STDOUT)
        try:
            _until(said, "holds: portal")
            second = _run_bat(folder, "run_portal.bat")
            assert second.returncode == 1 and "holds:" not in second.stdout, second.stdout
            assert "[ERROR] The portal was not started" in second.stdout
            assert "Close this window" in second.stdout
        finally:
            (folder / "portal" / "go on").touch()
            first.communicate(b"\r\n", timeout=60)
    assert first.returncode == 0 and "[ERROR]" not in said.read_text()
    assert "holds: portal" in _run_bat(folder, "run_portal.bat").stdout


def test_the_lock_files_are_never_committed():
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    for name, lock in (("run_web.bat", ".npm-ci.lock"), ("run_portal.bat", ".portal.lock")):
        assert f") 9>{lock}" in "\n".join(_lines(name)) and lock in ignored


def _sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _setup_gophish(folder, download, sha256="the download's"):
    """setup.ps1's GoPhish step in `folder`, beside its project; `download` stands for the file it fetches,
    `sha256` for the hash in the script (None: the script's own)."""
    lines = _between("setup.ps1", 'Step "GoPhish', "# ------")
    if sha256 is not None:
        given = _sha256(download) if sha256 == "the download's" else sha256
        lines = [re.sub(r"^(\s*\$sha256\s*=) '[^']*'", rf"\1 '{given}'", line) for line in lines]
    fetch = ("function Invoke-WebRequest($Uri, $OutFile, [switch]$UseBasicParsing) "
             f"{{ Copy-Item -LiteralPath '{download}' -Destination $OutFile }}")
    run = _run_ps1(folder, [fetch, f"$Parent = '{folder / 'beside'}'", *lines])
    assert run.returncode == 0 and run.stderr == "", run.stdout + run.stderr      # optional: never a stop
    return " ".join(run.stdout.split())


@pytest.fixture
def beside(tmp_path):
    """The folder the project lies in, and a made-up GoPhish download."""
    (tmp_path / "beside").mkdir()
    with zipfile.ZipFile(tmp_path / "download.zip", "w") as made:
        made.writestr("gophish.exe", "no program")
        made.writestr("static/x.txt", "x")
    (tmp_path / "broken.zip").write_bytes((tmp_path / "download.zip").read_bytes()[:60])
    return tmp_path / "beside"


GOPHISH = "gophish-v0.12.1-windows-64bit"


@windows
def test_gophish_has_its_name_only_once_it_is_whole(beside, tmp_path):
    """A broken download made the folder and unpacked nothing into it, and every later setup said "Already
    present". It is unpacked under another name; what the next setup needs is that nothing is left."""
    said = _setup_gophish(tmp_path, tmp_path / "broken.zip")
    assert "skipped" in said and "GoPhish ready" not in said and os.listdir(beside) == []
    said = _setup_gophish(tmp_path, tmp_path / "download.zip")
    assert "GoPhish ready" in said and os.listdir(beside) == [GOPHISH]
    assert sorted(os.listdir(beside / GOPHISH)) == ["gophish.exe", "static"]
    assert f"Already present: {GOPHISH}" in _setup_gophish(tmp_path, tmp_path / "broken.zip")


@windows
def test_what_an_older_setup_left_of_gophish_does_not_count_as_gophish(beside, tmp_path):
    """The empty folder of an earlier setup is taken over. One with files and no gophish.exe may be the
    person's own: it is left as it is, and that is said."""
    (beside / GOPHISH).mkdir()
    (beside / "gophish-notes").mkdir()
    assert "GoPhish ready" in _setup_gophish(tmp_path, tmp_path / "download.zip")
    (beside / GOPHISH / "gophish.exe").unlink()
    said = _setup_gophish(tmp_path, tmp_path / "download.zip")
    assert "skipped" in said and "delete it" in said and os.listdir(beside / GOPHISH) == ["static"]
    assert sorted(os.listdir(beside)) == ["gophish-notes", GOPHISH]


@windows
def test_run_gophish_takes_the_folder_that_has_the_program(tmp_path):
    (tmp_path / "project").mkdir()
    for name in ("gophish-a", "gophish-z"):
        (tmp_path / name).mkdir()
    lines = _lines("run_gophish.bat")
    lines[_at(lines, "gophish.exe")] = 'echo started in "%CD%"'
    lines = [line.replace("timeout /t 6 >nul", "echo none") for line in lines[1:-2]]
    _bat(tmp_path / "project" / "run_gophish.bat", lines)
    assert "none" in _run_bat(tmp_path / "project", "run_gophish.bat").stdout.splitlines()
    (tmp_path / "gophish-a" / "gophish.exe").write_bytes(b"")
    run = _run_bat(tmp_path / "project", "run_gophish.bat")
    assert f'started in "{tmp_path / "gophish-a"}"' in run.stdout.splitlines()


# --- a program that fails while it installs -----------------------------------------------------------------
@windows
@pytest.mark.parametrize(("fails", "said", "never"), [
    ("requirements-dev.txt", "Python packages", "asked for portal"),
    ("portal", "Python packages", "Python dependencies installed."),
    ("npm", "console's packages", "Frontend dependencies installed."),
    ("venv", "virtual environment", "asked for requirements-dev.txt"),
    ("nothing", "Frontend dependencies installed.", "[ERROR]")])
def test_setup_stops_in_red_when_an_install_fails(tmp_path, fails, said, never):
    """scripts-6: PowerShell does not stop at a program's exit code. pip refused a package whose hash was not
    the lock's, and setup went on in green: "Python dependencies installed.", then "Setup complete." It waits
    for Enter before it ends: the window it runs in closes with it."""
    for folder in ("backend", "frontend"):
        (tmp_path / folder).mkdir()
    lines = ([line for line in _lines("setup.ps1") if line.startswith("function Stop-Setup")]
             + _between("setup.ps1", 'Step "Backend + portal', "# ------")
             + _between("setup.ps1", 'Step "Frontend dependencies', "Set-Location $Root"))
    [vpy] = [i for i, line in enumerate(lines) if line.startswith("$vpy = ")]
    lines[vpy] = "$vpy = 'Pip'"
    stand_ins = ["function Test-Cmd($name) { $true }",
                 "function Asked($what) { Write-Host \"asked for $what\"; "
                 f"cmd /d /c \"exit $([int]($what -like '*{fails}*'))\" }}",
                 "function py { Asked 'venv' }", "function npm { Asked 'npm' }",
                 "function Pip { Asked ($args[-1] -replace '^.*portal.*$', 'portal') }",
                 f"$Root = '{tmp_path}'"]
    run = _run_ps1(tmp_path, [*stand_ins, *lines])
    assert run.returncode == (0 if fails == "nothing" else 1) and run.stderr == "", run.stdout + run.stderr
    assert said in run.stdout and never not in run.stdout
    assert ("asked: Press Enter to exit" in run.stdout) == (fails != "nothing")


@windows
@pytest.mark.parametrize("refused", [0, 1])
def test_the_portal_is_not_started_when_its_packages_were_refused(tmp_path, refused):
    """run_portal.bat asked nothing after its pip: the portal started on what happened to be there."""
    (tmp_path / "portal").mkdir()
    lines = _lines("run_portal.bat")
    [pip] = [i for i, line in enumerate(lines) if " -m pip install " in line]
    [uvicorn] = [i for i, line in enumerate(lines) if " -m uvicorn " in line]
    [python] = [i for i, line in enumerate(lines) if line.startswith('set "PYEXE=')]
    lines[python] = f'set "PYEXE={sys.executable}"'
    lines[pip] = f"cmd /d /c exit {refused}"
    lines[uvicorn] = lines[uvicorn].replace(f'"%PYEXE%" {UVICORN}', "echo the portal starts")
    _bat(tmp_path / "run_portal.bat", lines[1:])
    run = _run_bat(tmp_path, "run_portal.bat")
    assert ("the portal starts" in run.stdout, "[ERROR]" in run.stdout) == (not refused, bool(refused))
    assert not refused or run.returncode == 1


# --- what arrived in place of GoPhish -----------------------------------------------------------------------
@windows
def test_a_gophish_that_is_not_the_published_file_is_never_unpacked(beside, tmp_path):
    """scripts-7: every Python and npm package is held to its hash, and the one ready-made program was not:
    whatever arrived was put beside the project by an elevated setup and run at every start."""
    given = _sha256(tmp_path / "download.zip")
    said = _setup_gophish(tmp_path, tmp_path / "download.zip", sha256=None)      # the script's own: GoPhish's
    assert "skipped" in said and "GoPhish ready" not in said and os.listdir(beside) == []
    assert f"its SHA-256 is {given}, not {_published_gophish()}" in said
    assert "removed" in said and "nothing was unpacked" in said and "another version" in said
    # the file the hash is of, however it is written; and one nobody gave a hash for, which is said
    said = _setup_gophish(tmp_path, tmp_path / "download.zip", sha256=given.upper())
    assert "GoPhish ready" in said and "not checked" not in said and os.listdir(beside) == [GOPHISH]
    shutil.rmtree(beside / GOPHISH)
    said = _setup_gophish(tmp_path, tmp_path / "download.zip", sha256="")
    assert "GoPhish ready" in said and "was not checked" in said


def _published_gophish():
    [line] = [line for line in _lines("setup.ps1") if re.match(r"\s*\$sha256\s*=", line)]
    return re.search(r"'([^']*)'", line)[1]


def test_the_hash_is_the_one_gophish_publishes_for_that_version():
    """The table at the foot of GoPhish's release notes for v0.12.1, gophish-v0.12.1-windows-64bit.zip."""
    text = "\n".join(_lines("setup.ps1"))
    assert _published_gophish() == "e6936b8a472c730dcb0da64024d82341806869af666fad10f8639e7f85b1b7e6"
    assert re.search(r"\$ver\s*= 'v0\.12\.1'", text)
    assert "github.com/gophish/gophish/releases/tag/v0.12.1" in text          # where it can be read again
