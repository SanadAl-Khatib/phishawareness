"""docs/Administration.md held to the code where no other test holds it (Phase 11a): the roster file, who is
told what and when, the two-step limits, what the 90-day clean-up deletes, which secrets ENCRYPTION_KEY
protects, how long a link works - and its own links. Each number is read from the code; a change there fails
here until the guide follows."""
from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.accounts import breach, links, mfa, passwords, sessions, setup, sign_in_watch, upkeep
from app.api import schemas, two_step
from app.api.manage import roster
from app.api.security import CurrentUser
from app.config import settings
from app.crypto import EncryptedSecret
from app.db import base
from app.db import models as m

ROOT = Path(__file__).resolve().parents[3]
RAW = (ROOT / "docs" / "Administration.md").read_text(encoding="utf-8")
GUIDE = " ".join(RAW.split())


def part(heading: str) -> str:
    """The guide from a heading to the next one of its level or higher, its lines joined."""
    level = len(heading) - len(heading.lstrip("#"))
    start = RAW.index(f"\n{heading}\n") + 1
    rest = RAW[start + len(heading):]
    end = re.search(rf"\n#{{1,{level}}} ", rest)
    return " ".join((heading + (rest[:end.start()] if end else rest)).split())


def minutes(delta: timedelta) -> int:
    return int(delta.total_seconds() // 60)


# --- its own links ---------------------------------------------------------------------------------------
def test_every_link_inside_the_guide_leads_to_a_heading():
    def slug(heading: str) -> str:
        return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")
    headings = [slug(h) for h in re.findall(r"^#+ (.+)$", RAW, re.M)]
    assert len(headings) == len(set(headings))
    wanted = re.findall(r"\]\(#([^)]+)\)", GUIDE)
    assert len(wanted) > 15
    assert sorted(set(wanted) - set(headings)) == []


# --- the roster file -------------------------------------------------------------------------------------
def test_the_columns_and_the_names_that_refuse_a_file():
    text = part("### The roster file")
    assert tuple(re.findall(r"\| `(\w+)` \| (?:yes|no) \|", text)) == \
        ("full_name", "email", "department", "job_title", "manager_email", "seniority_level")
    assert set(re.findall(r"\| `(\w+)` \| (?:yes|no) \|", text)) == set(roster._ROSTER_COLUMNS)
    names = text[text.index("refuses the whole file: `"):text.index("`user_password`")]
    assert set(re.findall(r"`(\w+)`", names)) == schemas._FORBIDDEN_KEYS
    assert f"A file may be {settings.MAX_UPLOAD_MB} MB (`MAX_UPLOAD_MB`)" in text
    assert "Staff, Manager, Director or Exec" in text
    assert [level.value for level in m.SeniorityLevel] == ["Staff", "Manager", "Director", "Exec"]


@pytest.fixture
def org(fresh_db):
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Northwind")
        s.add(tenant)
        s.commit()
        return tenant.id


def _import(tid: str, text: str):
    boss = CurrentUser({"sub": "u1", "email": "admin@example.test", "role": "org_admin", "tenant_id": tid})
    with base.SessionLocal() as s:
        return roster._import_rows(s, tid, text, boss)


def test_what_an_import_leaves_and_clears_is_as_the_guide_says(org):
    assert ("an empty seniority keeps the one on record, but an empty manager's address clears it, and so "
            "does a file without that column.") in part("### The roster file")
    _import(org, "full_name,email,department,job_title,manager_email,seniority_level,user_password\n"
                 "Dana Reyes,dana@example.test,HR,Clerk,boss@example.test,Manager,x\n")
    again = _import(org, "full_name,email,department,job_title\nDana Reyes,dana@example.test,HR,Clerk\n")
    assert (again.created, again.updated) == (0, 1)
    with base.SessionLocal() as s:
        dana = s.query(m.Employee).one()
        assert (dana.manager_email, dana.seniority_level) == (None, m.SeniorityLevel.Manager)
    with pytest.raises(HTTPException) as refused:
        _import(org, "full_name,email,department,job_title,password\nA B,a@example.test,HR,Clerk,x\n")
    assert refused.value.status_code == 400


# --- accounts and sign-ins --------------------------------------------------------------------------------
def test_how_long_a_link_and_a_code_work():
    invite, reset = links.TTL_HOURS[m.LinkPurpose.invite], links.TTL_HOURS[m.LinkPurpose.reset]
    said = f"An invitation works for {invite} hours and a reset link for {reset} hour."
    assert said in part("### Users")
    assert f"a link to choose a password, which works for {invite} hours" in part("## Organisations")
    assert f"It works for {reset} hour;" in part("### \"This wasn't me\"")
    assert (f"prints a recovery code that works for {setup.RECOVERY_HOURS} hour."
            in part("## Two-step sign-in"))


def test_the_rules_of_a_new_password():
    text = part("### Users")
    low, high = (int(re.search(r"\d+", said)[0]) for said in (passwords.TOO_SHORT, passwords.TOO_LONG))
    assert f"A new password has {low} to {high} characters." in text
    assert breach.API.startswith("https://api.pwnedpasswords.com/") and "`api.pwnedpasswords.com`" in text
    assert "the first five characters of the password's SHA-1" in text


def test_the_session_and_the_two_step_limits():
    assert (f"A sign-in lasts at most {minutes(sessions.ABSOLUTE) // 60} hours and ends after "
            f"{minutes(sessions.IDLE)} minutes without use.") in part("### The top bar")
    text = part("## Two-step sign-in")
    assert f"You have {minutes(sessions.ENROL_FOR)} minutes for it." in text
    assert f"you have {minutes(sessions.PENDING_FOR)} minutes for the app's current code" in text
    assert (mfa.TRIES_PER_SIGN_IN, mfa.LOCK_AFTER, mfa.DAY_AFTER, mfa.RECOVERY_CODES) == (5, 10, 30, 10)
    assert "Five wrong codes end that sign-in" in text and "Save the ten recovery codes" in text
    first, *more = [minutes(step) for step in mfa.LOCK_FOR]
    assert (f"Ten wrong codes within {minutes(mfa.LOCK_WINDOW)} minutes, or thirty within a day, pause code "
            f"checks for the account: {first} minutes the first time") in text
    assert "({} hour, {} hours, then {} hours)".format(*(n // 60 for n in more)) in text


def test_when_a_stopped_sign_in_is_told():
    """15 minutes after its time ran out - not after its password (the guide said so)."""
    text = part("### What the owner is emailed about")
    after = minutes(sign_in_watch.DELAY)
    assert (f"The email goes {after} minutes after that sign-in's time ran out "
            f"({minutes(sessions.PENDING_FOR)} minutes for a code, {minutes(sessions.ENROL_FOR)} for a "
            "set-up)") in text
    code = Path(sign_in_watch.__file__).read_text(encoding="utf-8")
    assert "notify_after=as_utc(sign_in.expires_at) + DELAY)" in code
    assert minutes(sign_in_watch.DELAYED_EVERY) == 60 and "one such email an hour at most" in text
    assert f"It lists up to {sign_in_watch.LINES_MAX} " in text
    assert f"in {sign_in_watch.LOOK_BACK.days} days" in text


def test_what_this_wasnt_me_does_not_take_back():
    text = part("### \"This wasn't me\"")
    assert f"its sign-ins of the last {sign_in_watch.MADE_SINCE.days} days made" in text
    assert sign_in_watch.LINES_MAX == 10 and "ten at most and then how many more" in text
    assert set(sign_in_watch._MADE) == {"invite_user", "create_service_token", "rotate_secret", "update_user",
                                        "create_organisation"}
    for said in ("accounts it invited", "roles it changed", "service tokens", "new secrets", "organisations"):
        assert said in text


# --- the clean-up and the keys -----------------------------------------------------------------------------
def test_the_table_of_what_is_deleted_names_every_row_the_clean_up_takes():
    text = part("### The upkeep job")
    assert {model for _, model, _ in upkeep._old(upkeep._now())} == {
        m.SignInEvent, m.Device, m.AuthSession, m.AccountLink, m.SignInAllowance, m.NetworkCountry,
        m.CountryLookupDay, m.AIDay}
    keep = f"| {upkeep.KEEP.days} days |"
    for row in ("| Sign-in events, devices, ended sessions with their networks, and used, revoked or expired "
                "account links ", "| Allowances (\"Allow until\") that ran out or were removed ",
                "| The day counts of the lookup service and of Claude "):
        assert row + keep in text
    assert f"| The lookup service's remembered answers | {upkeep.NETWORK_KEEP.days} days |" in text
    assert f"| What is deleted, {upkeep.BATCH} rows at a time |" in text


def test_the_guide_and_the_example_file_name_every_secret_the_key_protects():
    """docs-10: with a list that leaves the authenticator keys out, an operator makes a new key without a
    thought."""
    said = {("tenants", "webhook_secret"): "the GoPhish webhook secret",
            ("tenants", "ingest_token"): "the beacon token",
            ("tenants", "gophish_api_key"): "the GoPhish API key",
            ("tenants", "portal_service_token"): "the portal service token",
            ("tenants", "entra_client_secret"): "the Entra client secret",
            ("tenants", "ldap_bind_password"): "the LDAP bind password",
            ("user_totp", "secret"): "each account's authenticator key",
            ("user_totp", "pending_secret"): "each account's authenticator key",
            ("ai_provider", "api_key"): "the Claude key"}
    held = {(table.name, column.name) for table in m.Base.metadata.sorted_tables for column in table.columns
            if isinstance(column.type, EncryptedSecret)}
    assert held == set(said)
    text = part("## The keys, the backup and a lost `backend/.env`")
    # its one list, not the steps after it, which name some of them again
    named = text[text.index("encrypts every secret the database holds:"):text.index("Without it nobody")]
    example = " ".join(re.sub(r"^#", "", line) for line in
                       (ROOT / "backend" / ".env.example").read_text(encoding="utf-8").splitlines())
    for words in said.values():
        assert words in named, words
        assert words in " ".join(example.split()), words
    assert two_step.UNREADABLE in text
