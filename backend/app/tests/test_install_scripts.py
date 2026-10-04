"""The one-click install gives each install its own keys before anything
starts (Phase 5d, audit N8): setup.ps1 and Start-PhishAwareness.bat run
backend/scripts/make_local_secrets.py right after the Python dependencies,
and the launcher starts nothing when it fails. The scripts are checked as
text - they are not run here (they install software and open windows)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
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


def test_windows_scripts_keep_crlf_line_endings():
    """cmd.exe mis-parses goto labels in a .bat with LF endings
    (.gitattributes asks for CRLF on checkout)."""
    for path in sorted([*ROOT.glob("*.bat"), *ROOT.glob("*.ps1")]):
        data = path.read_bytes()
        assert data.count(b"\n") == data.count(b"\r\n") > 0, path.name
