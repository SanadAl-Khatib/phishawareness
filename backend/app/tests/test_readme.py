"""README.md, the first page a reader opens, held to the code: its table of the API, the first start's email,
the outside services it names and why the demonstration alone can play a local run. (The quick start's screens
and launchers: frontend/src/ReadmeQuickStart.test.js; the safety boundary: SafetyBoundary.test.js.)"""
import re
from itertools import product
from pathlib import Path

import pytest

from app.accounts import sessions
from app.config import settings
from app.mail import mailer, templates
from app.main import app

ROOT = Path(__file__).resolve().parents[3]
RAW = (ROOT / "README.md").read_text(encoding="utf-8")
README = " ".join(RAW.split())
API = "/api/v1"


def _routes() -> set[tuple[str, str]]:
    """(method, path) of every route of the API, each {name} of a path as {}."""
    return {(method.upper(), re.sub(r"\{\w+\}", "{}", path.removeprefix(API)))
            for path, item in app.openapi()["paths"].items() if path.startswith(API)
            for method in item}


def _spelled_out(span: str) -> list[str]:
    """`/a/{x,y}/b` as /a/x/b and /a/y/b."""
    parts = [part.strip("{}").split(",") if "," in part else [part]
             for part in re.split(r"(\{[^}]*\})", span)]
    return ["".join(one) for one in product(*parts)]


def _named() -> list[tuple[str | None, str]]:
    """(method or None, path) of every path in the README's table of the API."""
    table = RAW[RAW.index("## The API"):RAW.index("The roles are ")]
    spans = re.findall(r"`(?:(GET|POST|PATCH|PUT|DELETE) )?(/[^`]+)`", "\n".join(
        line for line in table.split("\n") if line.startswith("|")))
    return [(method or None, path) for method, span in spans for path in _spelled_out(span)]


def test_every_path_of_the_table_is_a_route():
    routes = _routes()
    named = _named()
    assert len(named) > 60
    for method, path in named:
        shape = re.sub(r"\{\w+\}", "{}", path)
        below = shape.removesuffix("/...")
        found = {(m, p) for m, p in routes if p == shape or (below != shape and p.startswith(below))}
        assert found, path
        if method:
            assert (method, shape) in found, f"{method} {path}"


def test_every_route_belongs_to_a_path_of_the_table():
    """A new group of routes is named there; a route below a named path is not repeated."""
    shapes = {re.sub(r"\{\w+\}", "{}", path).removesuffix("/...") for _, path in _named()}
    left = {path for _, path in _routes() if not any(path == s or path.startswith(s + "/") for s in shapes)}
    assert left <= {"/seed/synthetic"}, left        # "Load sample data", in development alone


def test_the_first_starts_email_is_opened_as_a_text_and_its_link_copied(tmp_path, monkeypatch):
    """Step 4 (chat 75, H-1): the saved file holds the link as it is. The page that shows the emails is the
    second way: off until the setting is there, and only for a typed address."""
    monkeypatch.setattr(settings, "MAIL_OUTBOX_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    link = f"{settings.CONSOLE_URL}/#link=abc"
    saved = mailer.send(templates.setup_confirmation("boss@acme.example", link=link, expires_hours=24))
    assert link in (tmp_path / f"{saved}.eml").read_text(encoding="utf-8").splitlines()
    assert ("Open the newest file in the folder `backend\\mail_outbox` with Notepad, copy the link and paste "
            "it into the browser's address bar.") in README
    assert "add the line `DEV_OUTBOX_VIEWER=1` to `backend\\.env`" in README
    assert 'DEV_OUTBOX_VIEWER: bool = os.getenv("DEV_OUTBOX_VIEWER", "")' in (
        ROOT / "backend/app/config.py").read_text(encoding="utf-8")
    assert "type `http://localhost:8000/dev/outbox` into the address bar" in README
    demo = (ROOT / "Start-Demo.bat").read_text(encoding="utf-8")
    assert ("Its emails are saved in `demo\\mail_outbox`, and the browser's page of them is already switched "
            "on.") in README
    assert 'set "DEV_OUTBOX_VIEWER=1"' in demo and 'set "MAIL_OUTBOX_DIR=%DEMO_DIR%\\mail_outbox"' in demo


@pytest.mark.parametrize("app_dir,prefix", [("backend", ""), ("portal", "PORTAL_")])
def test_what_else_leaves_the_server_and_how_it_is_stopped(app_dir, prefix):
    """The two outside services that both apps ask by themselves, each with the setting that stops it."""
    said = README[README.index("### What else leaves the server"):README.index("## Quick start on Windows")]
    code = {name: (ROOT / app_dir / "app" / name).read_text(encoding="utf-8")
            for name in ("config.py", "accounts/breach.py", "countries/refresh.py")}
    assert 'API = "https://api.pwnedpasswords.com/range/"' in code["accounts/breach.py"]
    assert 'URL = "https://ftp.ripe.net/' in code["countries/refresh.py"]
    assert "Have I Been Pwned" in said and "the internet registries" in said
    for name, stops in (("PASSWORD_BREACH_CHECK", "local"), ("COUNTRY_DOWNLOAD", "0")):
        assert f'os.getenv("{prefix}{name}"' in code["config.py"]
        assert f"`{prefix}{name}={stops}`" in said


def test_the_times_of_a_sign_in():
    assert f"after {int(sessions.IDLE.total_seconds() // 60)} minutes without a request" in README
    assert f"{int(sessions.ABSOLUTE.total_seconds() // 3600)} hours after the sign-in" in README
    code, set_up = (int(wait.total_seconds() // 60) for wait in (sessions.PENDING_FOR, sessions.ENROL_FOR))
    assert f"for {code} minutes, or for {set_up} while an authenticator is being set up" in README


def test_only_the_demos_data_has_a_company_profile():
    """Why a local run can be played in the demonstration alone."""
    assert "It needs a company profile, and only the demo's data has one." in README
    writers = [path.relative_to(ROOT).as_posix() for folder in ("app", "scripts")
               for path in (ROOT / "backend" / folder).rglob("*.py")
               if "tests" not in path.parts and "m.CompanyProfile(" in path.read_text(encoding="utf-8")]
    assert writers == ["backend/scripts/demo_seed.py"]
