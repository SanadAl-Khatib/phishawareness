"""The final security review's po-auth-5: the sync is the only thing that tells the portal that somebody
left, and it was off unless run_portal.bat started the portal. A server started by README's own command, or
with the example file copied, let people who had left sign in until an administrator pressed Sync, and no
document said so.

It runs every five minutes now, as the launcher has always had it."""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

PORTAL = Path(__file__).resolve().parents[2]
NAME = "PORTAL_AUTO_SYNC_SECONDS"


def _value(**env) -> int:
    clean = {k: v for k, v in os.environ.items() if k != NAME}
    code = "from app.config import settings; print(settings.AUTO_SYNC_SECONDS)"
    out = subprocess.run([sys.executable, "-c", code], cwd=PORTAL, env={**clean, **env}, capture_output=True,
                         text=True, timeout=60)
    assert out.returncode == 0, out.stderr[-500:]
    return int(out.stdout)


@pytest.mark.parametrize("env,seconds", [({}, 300), ({NAME: "0"}, 0), ({NAME: "60"}, 60)])
def test_the_sync_runs_unless_it_is_switched_off(env, seconds):
    assert _value(**env) == seconds


def test_the_example_file_does_not_switch_it_off():
    """Its explicit 0 would win over the default for whoever copies it."""
    text = (PORTAL / ".env.example").read_text(encoding="utf-8")
    assert re.findall(rf"^{NAME}=(\d+)$", text, re.M) == ["300"]


def test_the_documents_say_what_off_means():
    root = PORTAL.parent
    security = (root / "SECURITY.md").read_text(encoding="utf-8")
    checklist = security.split("## 6. Production deployment checklist")[1]
    for text in (checklist, (PORTAL / "README.md").read_text(encoding="utf-8"),
                 (PORTAL / ".env.example").read_text(encoding="utf-8")):
        said = " ".join(text.replace("#", " ").split())
        assert NAME in said and "people who left" in said


def test_the_tests_run_without_it():
    from app.config import settings
    assert settings.AUTO_SYNC_SECONDS == 0


@pytest.mark.parametrize("seconds, said", [(0, True), (-5, True), (60, False), (300, False)])
def test_a_start_with_the_sync_off_says_so_and_what_it_means(monkeypatch, seconds, said):
    """Start-1 of the check of the fixes (N3855): a portal/.env copied from the example of before chat 75
    has the 0, and counts since the launcher no longer sets 300. The file is the owner's and stays as it is:
    the portal's window says it, in one line, at every start."""
    from fastapi.testclient import TestClient

    from app import main
    from app.config import settings
    monkeypatch.setattr(settings, "AUTO_SYNC_SECONDS", seconds)
    monkeypatch.setattr(main.asyncio, "sleep", _never)              # no sync begins in the time of this test
    warned = []
    monkeypatch.setattr(main.log, "warning", lambda text, *args: warned.append(text % args))
    with TestClient(main.app):
        pass
    lines = [line for line in warned if "background sync" in line]
    assert len(lines) == said
    for line in lines:
        assert "OFF" in line and f"{NAME}={seconds}" in line and "\n" not in line
        assert "people who left keep their portal account" in line


async def _never(seconds):
    import asyncio
    await asyncio.Event().wait()
