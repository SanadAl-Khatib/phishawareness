"""The demo launcher (Phase 9c, L1 - PLAN_PHASE9C_BUILD.md section 6; decisions 8 (1), 41 (1); SR-15,
BD-05, TR-10, TR-23; N3114, N3129; design calls N3184-N3187): Start-Demo.bat at the repo root and its
readiness check, backend/scripts/demo_ready.py.

The launcher is never run here - its dry run is the main session's (BD-04), and the demo database is the
user's (4.11). Its text is read, as test_install_scripts reads the other launchers', and its environment
block alone is run in cmd under a scratch folder: it sets variables and starts nothing. The readiness
check is asked about ports this test opens itself, never 8000 or 5173."""
import importlib.util
import os
import socket
import subprocess
import sys
import threading
import time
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


def test_the_readiness_check_runs_with_docstrings_stripped():
    """python -OO drops docstrings (review PY nit): its --help is its own text."""
    env = {**os.environ, "USE_DOTENV": "0", "COLUMNS": "300"}
    run = subprocess.run([sys.executable, "-OO", "scripts/demo_ready.py", "--help"], cwd=BACKEND, env=env,
                         capture_output=True, text=True, timeout=60)
    assert run.returncode == 0 and "ports 8000 and 5173" in run.stdout, run.stderr

