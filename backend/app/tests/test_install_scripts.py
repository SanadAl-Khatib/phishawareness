"""The one-click install gives each install its own keys before anything
starts (Phase 5d, audit N8): setup.ps1 and Start-PhishAwareness.bat run
backend/scripts/make_local_secrets.py right after the Python dependencies,
and the launcher starts nothing when it fails. The scripts are checked as
text - they are not run here (they install software and open windows)."""
from pathlib import Path

import pytest
from dotenv import dotenv_values

ROOT =Path(__file__).resolve().parents[3]
GENERATOR = r"scripts\make_local_secrets.py"


def _lines(name):
    return ROOT.joinpath(name).read_bytes().decode("ascii").replace("\r\n", "\n").split("\n")


def _index(lines, text, start=0):
    hits = [i for i, line in enumerate(lines) if text in line and i >= start]
    assert hits, text
    return hits[0]


def test_the_launcher_makes_the_keys_before_it_starts_anything():
    lines = _lines("Start-PhishAwareness.bat")
    deps = _index(lines, "-r requirements.txt")
    run = _index(lines, GENERATOR)
    assert lines[run].strip() == rf'".venv\Scripts\python.exe" {GENERATOR}'
    assert deps < run < _index(lines, 'start "')                  # before the first window
    assert lines[run + 1].strip() == "if errorlevel 1 goto KEYFAIL"
    label = lines.index(":KEYFAIL")
    block = lines[label + 1:label + 6]
    assert any(line.strip().endswith("exit /b 1") for line in block)
    assert not any("start " in line for line in block)


def test_the_launcher_no_longer_mentions_demo_logins():
    """Demo organisations and logins went in Phase 5b; the first start
    prints a one-time setup code in the API window."""
    text = "\n".join(_lines("Start-PhishAwareness.bat"))
    assert "demo" not in text.lower() and "SETUP" in text


def test_setup_makes_the_keys_after_the_python_dependencies():
    lines = _lines("setup.ps1")
    portal_deps = _index(lines, r"..\portal\requirements.txt")
    run = _index(lines, GENERATOR)
    assert portal_deps < run and lines[run].strip() == rf"& $vpy {GENERATOR}"
    assert "$LASTEXITCODE" in lines[run + 1]
    summary = _index(lines, "Setup complete.")
    assert any("$KeysOk" in line for line in lines[summary:summary + 3])


@pytest.mark.parametrize(("example", "keys"), [
    ("backend/.env.example", ("SECRET_KEY", "ENCRYPTION_KEY", "ENCRYPTION_OLD_KEYS")),
    ("portal/.env.example", ("PORTAL_SECRET_KEY", "PORTAL_ENCRYPTION_KEY",
                             "PORTAL_ENCRYPTION_OLD_KEYS")),
])
def test_a_copied_example_file_sets_no_key(example, keys):
    """Copying .env.example to .env must not give an install a published key
    (backend L12 used to set SECRET_KEY=dev-only-change-me, portal L7 a
    placeholder): the key lines are comments, pointing to the generator."""
    path = ROOT / example
    values = dotenv_values(path)
    assert [k for k in keys if values.get(k)] == []
    lines = path.read_text(encoding="utf-8").split("\n")
    pointer = [i for i, line in enumerate(lines) if "backend/scripts/make_local_secrets.py writes" in line]
    first_key = min(i for i, line in enumerate(lines) if line.startswith(f"# {keys[0]}="))
    assert pointer and pointer[0] < first_key <= pointer[0] + 5    # said right above the key


def test_setup_elevated_as_another_account_leaves_the_keys_to_the_launcher():
    """setup.bat elevates: a standard user typing an administrator's password
    runs setup.ps1 as THAT administrator - keys made then would be readable
    by the administrator only and the user's launcher could not start (review
    CR-M2). The launcher makes them as the signed-in user instead."""
    lines = _lines("setup.ps1")
    run = _index(lines, GENERATOR)
    block = "\n".join(lines[run - 8:run])
    assert "WindowsIdentity]::GetCurrent().Name" in block and "Win32_ComputerSystem" in block
    assert "-ne" in block and lines[run - 1].strip() == "} else {"


def test_windows_scripts_keep_crlf_line_endings():
    """cmd.exe mis-parses goto labels in a .bat with LF endings
    (.gitattributes asks for CRLF on checkout)."""
    for path in sorted([*ROOT.glob("*.bat"), *ROOT.glob("*.ps1")]):
        data = path.read_bytes()
        assert data.count(b"\n") == data.count(b"\r\n") > 0, path.name


@pytest.mark.parametrize(("folder", "script"), [
    ("backend", "make_local_secrets.py"), ("backend", "rotate_encryption_key.py"),
    ("portal", "rotate_encryption_key.py")])
def test_the_scripts_run_with_docstrings_stripped(folder, script):
    """python -OO drops docstrings: a description taken from __doc__ broke
    --help (review PY nit)."""
    import os
    import subprocess
    import sys
    env = {**os.environ, "USE_DOTENV": "0", "PORTAL_USE_DOTENV": "0"}
    run = subprocess.run([sys.executable, "-OO", f"scripts/{script}", "--help"], cwd=ROOT / folder,
                         env=env, capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
