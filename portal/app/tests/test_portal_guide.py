"""docs/PORTAL_GUIDE.md and portal/README.md, held to the code they describe (final security review:
docs-5, docs-7, po-app-12). The guide listed an endpoint that was gone and left out three that were there,
counted four states of five, and left out four of the portal's tables; the README named a few of its
settings. What section 4 says is held in test_sync_fresh_failure.py, section 2a in
spa-tests/guide-page.test.js."""
from __future__ import annotations

import inspect
import re
from pathlib import Path

import pytest

from app import models as m
from app import remediation as rem
from app import routes_admin, sanitize, ticket
from app.accounts import links, mfa, signup
from app.db import Base

REPO = Path(__file__).resolve().parents[3]
GUIDE = (REPO / "docs" / "PORTAL_GUIDE.md").read_text(encoding="utf-8")
README = (REPO / "portal" / "README.md").read_text(encoding="utf-8")


def _section(number: str) -> str:
    """The guide's section `number`, up to the next one."""
    return re.search(rf"^## {number}\. .*?(?=^## |\Z)", GUIDE, re.M | re.S).group(0)


def _words(text: str) -> str:
    return " ".join(text.split())


def test_section_7_lists_the_endpoints_the_service_token_opens():
    """By method and path, all of them and no other - as PhishAwareness's router has them."""
    source = (REPO / "backend" / "app" / "api" / "routes_portal.py").read_text(encoding="utf-8")
    [prefix] = re.findall(r'^router = APIRouter\(prefix="/api/v1/tenants/\{tenant_id\}(/\w+)"', source, re.M)
    routes = {(method.upper(), prefix + path.replace("{employee_id}", "{id}"))
              for method, path in re.findall(r'^@router\.(\w+)\("([^"]+)"', source, re.M)}
    section = _section("7")
    table = {(method, path.partition("?")[0])
             for method, path in re.findall(r"^\| `(\w+) +([^`]+)` \|", section, re.M)}
    assert len(routes) == 7 and table == routes
    assert "The token opens the seven endpoints of" in _words(section)
    assert "Its service token opens seven endpoints of PhishAwareness" in _words(README)
    assert "ensure" not in GUIDE                             # sign-up adds nobody to the roster (audit H3)


def test_section_3_has_every_state_of_an_account():
    states = {value for name, value in vars(m).items() if name.startswith("STATUS_")}
    section = _section("3")
    table = {state.lower() for state in re.findall(r"^\| ([A-Z]+) \| ", section, re.M)}
    assert len(states) == 5 and table == states
    assert "moves through five states" in section


def test_section_10_has_every_table():
    first = [row.partition(" | ")[0] for row in re.findall(r"^\| (`.*)$", _section("10"), re.M)]
    assert {name for cell in first for name in re.findall(r"`(\w+)`", cell)} == set(Base.metadata.tables)


def test_the_activity_page_has_words_for_what_the_guide_no_longer_translates():
    """Section 9a had a table for eight entries the page showed by their code name. The page says each in
    words now (spa-tests/activity-sync-words.test.js has them), so the guide names none."""
    app = REPO / "portal" / "app"
    code = "".join((app / name).read_text(encoding="utf-8") for name in ("remediation.py", "leavers.py"))
    settings = (app / "routes_admin.py").read_text(encoding="utf-8")
    names = {*re.findall(r'"((?:account|roster)_[a-z_]+)"', code),
             *re.findall(r'_on_record\(db, request, admin, "([a-z_]+)"', settings)}
    page = (app / "static" / "js" / "admin.js").read_text(encoding="utf-8")
    assert len(names) == 8
    for name in names:
        assert f"    {name}:'" in page, name
        assert name not in GUIDE, name


def test_the_numbers_are_the_code_s():
    """The limits a reader goes by, each from where it is set."""
    text = _words(GUIDE)
    minutes = [int(step.total_seconds() // 60) for step in mfa.LOCK_FOR]
    assert minutes[0] == 15 and minutes == sorted(minutes)
    size = routes_admin._MAX_POLICY_BYTES // (1024 * 1024)
    for said in (
            f"It works for {links.TTL_HOURS[m.LINK_ACTIVATION]} hours",
            f"**Forgot password?** works for {links.TTL_HOURS[m.LINK_RESET]} hour.",
            f"One address gets at most {signup.PER_HOUR} links an hour.",
            f"at most {sanitize.MAX_HTML:,} characters, its markup included",
            f"takes a file of at most {size} MB",
            f"or the system said nothing for {ticket.READ_S:g} seconds, or the whole call took longer than "
            f"{ticket.CALL_S:g} seconds, it may have arrived",
            f"sets the floor ({rem.FLOOR_RANGE[0]} to {rem.FLOOR_RANGE[1]}) and the days "
            f"({rem.DAYS_RANGE[0]} to {rem.DAYS_RANGE[1]})",
            f"the newest {routes_admin.ACTIVITY_LIMIT} things that happened",
            f"from today to {routes_admin.ALLOW_DAYS} days on"):
        assert said in text, said
    assert (mfa.TRIES_PER_SIGN_IN, mfa.LOCK_AFTER, mfa.DAY_AFTER, mfa.RECOVERY_CODES) == (5, 10, 30, 10)
    assert ("Five wrong codes end that sign-in. Ten wrong codes in 15 minutes, or thirty in a day, pause the "
            "code checks for the account: 15 minutes, longer each time") in text
    for ending in routes_admin._ALLOWED_POLICY_EXT - {".pdf", ".html", ".htm"}:
        assert f"`{ending}`" in _section("6"), ending


def test_the_new_portal_s_owner_is_said_before_it_is_started():
    """docs-7: a portal without a tenant ID goes to the organisation of whoever signs in first."""
    assert 'if role != "super_admin" and bound is None:' in inspect.getsource(routes_admin.admin_login)
    said = _words(_section("11"))
    first = ("set `PA_TENANT_ID` in `portal/.env` before the portal's first start, and `PA_SERVICE_TOKEN` "
             "with it.")
    assert said.index(first) < said.index("1. `Start-PhishAwareness.bat`")
    assert "A portal without a tenant ID belongs to the organisation of whoever signs in first" in said
    assert ("| `PA_TENANT_ID` | empty | The organisation this portal belongs to. Set it before the first "
            "start") in README
    example = _words((REPO / "portal" / ".env.example").read_text(encoding="utf-8").replace("#", " "))
    assert ("set it (and PA_SERVICE_TOKEN with it) before the first start: left empty, the portal goes to "
            "the organisation of the first administrator or operator who signs in") in example


# read by config.py, but nothing asks for what they give (docs-9)
_WITHOUT_EFFECT = {"PORTAL_PORT"}


def test_the_readme_names_every_setting():
    source = (REPO / "portal" / "app" / "config.py").read_text(encoding="utf-8")
    read = set(re.findall(r'(?:getenv\(|environ\[)\s*"(P(?:ORTAL|A)_\w+)"', source)) - _WITHOUT_EFFECT
    table = "\n".join(re.findall(r"^\| (`[^|]*) \|", README, re.M))
    named = set(re.findall(r"`(\w+)`", table))
    assert len(read) > 30 and read - named == set()
    assert named - read == {"FORWARDED_ALLOW_IPS", "PORTAL_LOG_LEVEL"}    # uvicorn's; logging_config.py's


def test_the_example_file_has_every_setting():
    """The address emailed links point to, the mail server and the breach check were in config.py and the
    README alone: whoever set a portal up from portal/.env.example met links to localhost, and no email."""
    source = (REPO / "portal" / "app" / "config.py").read_text(encoding="utf-8")
    example = (REPO / "portal" / ".env.example").read_text(encoding="utf-8")
    read = set(re.findall(r'(?:getenv\(|environ\[)\s*"(P(?:ORTAL|A)_\w+)"', source))
    lines = set(re.findall(r"^(?:# )?(P(?:ORTAL|A)_\w+)=", example, re.M))
    # set outside the file: whether the file is read at all; no secret has a value in it
    assert read - lines == {*_WITHOUT_EFFECT, "PORTAL_USE_DOTENV"}
    assert lines - read == {"PORTAL_LOG_LEVEL"}
    assert re.search(r"^# PORTAL_SMTP_PASSWORD=$", example, re.M)


def test_the_example_file_says_what_the_encryption_key_protects():
    """It named two of the five columns the key encrypts: not the employees' authenticator keys (two), nor
    the administrators' session tokens."""
    columns = {f"{table.name}.{column.name}" for table in Base.metadata.sorted_tables
               for column in table.columns if type(column.type).__name__ == "EncryptedSecret"}
    assert columns == {
        "settings.pa_service_token", "ticket_config.auth_header_value", "portal_user_totp.secret",
        "portal_user_totp.pending_secret", "portal_sessions.backend_token"}
    example = _words((REPO / "portal" / ".env.example").read_text(encoding="utf-8").replace("#", " "))
    assert ("Encrypts the secrets in portal.db: the service token, the ticketing header's value, every "
            "employee's authenticator key and the tokens of the administrators' sessions.") in example
    assert "Unset = 60, off in development alone; 0 disables it everywhere." in example      # config.rate_limit


@pytest.mark.parametrize("name", [
    "PORTAL_ONBOARDING_FLOOR", "PORTAL_INPERSON_AFTER_DAYS", "PORTAL_AUTO_SYNC_SECONDS", "PA_BASE_URL",
    "PORTAL_DATABASE_URL", "PORTAL_URL", "PORTAL_SMTP_TLS", "PORTAL_PASSWORD_BREACH_CHECK"])
def test_a_default_is_the_code_s(name):
    source = (REPO / "portal" / "app" / "config.py").read_text(encoding="utf-8")
    default = re.search(rf'getenv\("{name}", "([^"]*)"\)', source).group(1)
    row = re.search(rf"^\| `{name}`[^|]* \| ([^|]+) \|", README, re.M).group(1)
    assert row.replace("`", "").split(", ")[0] == default
