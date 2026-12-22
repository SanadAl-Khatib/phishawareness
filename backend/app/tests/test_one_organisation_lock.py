"""The organisation's lock is one function, tenancy.lock_roster (the final security review, batch A - R5;
design call N3753). It was written out five times more: in the daily summary and the nightly step
(accounts/upkeep), the portal's alert and summary (api/routes_portal), the scores' store (scoring/persist),
the trusted countries' save (api/manage/sign_in_countries) and the demo's seed (scripts/demo_seed) - each a
copy to be put right by hand. What each caller did with an organisation that is not there is kept: only the
scores' store refuses it. The lock itself, on both databases: roster_lock_cases.py,
test_roster_secret_it_cannot_read.py, test_postgres.py."""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from sqlalchemy import event
from sqlalchemy.exc import NoResultFound

import app.db.base as base
from app.db import models as m
from app.scoring.persist import persist_scores
from app.tenancy import lock_roster
from app.tests import test_sign_in_countries as page

table, clock, org = page.table, page.clock, page.org     # its fixtures: the country data, two organisations
BACKEND = Path(__file__).resolve().parents[2]
# the lock's two statements, as every copy wrote them: a no-op write of the organisation's name (SQLite),
# and its row held for its id alone (Postgres)
NAME_WRITTEN_AS_IT_IS = re.compile(r"\.values\(\s*name\s*=\s*(?:m\.)?(?:Tenant|t)\.name\b")
ROW_HELD = re.compile(r"select\((?:m\.)?(?:Tenant|t)\.id\)[^\n]*(?:\n\s+[^\n]*)?with_for_update")


def _written_in(pattern: re.Pattern) -> list[str]:
    files = [*(BACKEND / "app").rglob("*.py"), *(BACKEND / "scripts").glob("*.py")]
    return sorted(path.relative_to(BACKEND).as_posix() for path in files
                  if "tests" not in path.parts and pattern.search(path.read_text(encoding="utf-8")))


@pytest.mark.parametrize("statement", [NAME_WRITTEN_AS_IT_IS, ROW_HELD], ids=["SQLite", "Postgres"])
def test_the_organisations_lock_is_written_once(statement):
    assert _written_in(statement) == ["app/tenancy.py"]


def test_it_says_whether_the_organisation_is_there(fresh_db):
    """Taken either way: on SQLite the write lock is the database's, and the demo's seed takes it before there
    is an organisation."""
    with base.SessionLocal() as s:
        s.add(m.Tenant(id="acme", name="Acme"))
        s.commit()
    for tid, there in (("acme", True), ("no-such-organisation", False)):
        with base.SessionLocal() as s:
            assert lock_roster(s, tid) is there
            assert s.connection().connection.dbapi_connection.in_transaction      # the write lock is held


def _sent(act) -> list[str]:
    """Every statement `act` sends."""
    sent = []

    def listen(conn, cursor, statement, parameters, context, executemany):
        sent.append(" ".join(statement.split()))
    event.listen(base.engine, "before_cursor_execute", listen)
    try:
        act()
    finally:
        event.remove(base.engine, "before_cursor_execute", listen)
    return sent


def test_the_store_of_scores_refuses_an_organisation_that_is_not_there(fresh_db):
    """As before: nothing is stored for it, and its caller hears of it."""
    def store():
        with base.SessionLocal() as s, pytest.raises(NoResultFound):
            persist_scores(s, "no-such-organisation", {}, [], read_at=m._now())
    assert not [one for one in _sent(store) if one.startswith(("DELETE", "INSERT"))]


def test_the_trusted_countries_save_takes_its_saver_then_the_organisation(org, table, clock):
    """The order every change of a session takes its locks in: the person's row first, then the
    organisation's - both before the setting is read again and written."""
    boss = page.Browser(org["boss"], page.FR)
    answers = []
    sent = _sent(lambda: answers.append(boss.put(org["tid"], **page.ALERT)))
    assert answers[0].status_code == 200, answers[0].text
    person, organisation, written = (
        next(i for i, one in enumerate(sent) if one.startswith(start)) for start in (
            "UPDATE users SET id=users.id", "UPDATE tenants SET name=tenants.name",
            "INSERT INTO sign_in_countries"))
    read = max(i for i, one in enumerate(sent[:written]) if "FROM sign_in_countries" in one)
    assert person < organisation < read < written
