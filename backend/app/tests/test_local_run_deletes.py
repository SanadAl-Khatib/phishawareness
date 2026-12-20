"""Phase 9c, R7 (PLAN_PHASE9C_BUILD.md section 7; decisions 43 (1), 44 (1); N3126; TR-03, BD-12): what goes
with a local run and with a person.

* The deletes (local_run_delete_cases, run here on SQLite and in test_postgres.py on Postgres): Manage's
  delete of a run takes its row, its drafts and its messages in the same step; a draft kept from it stays in
  its own run, its link to the source emptied; the roster's delete of a person removes their messages in
  every run and nothing of anyone else's. Nothing goes to the outbox.
* Decision 44 (1)'s "the duplicate merge moves them to the kept record" has nothing to act on (N3126): a 9c
  database has the one-person-per-email index, so ensure_roster_integrity does nothing on it - the merge never
  runs - whether Alembic built it or today's models did; and the merge's other callers - migration
  c9d0e1f2a3b4 and the conversion of an old create_all database to the frozen baseline - run before
  sim_messages exists. db/maintenance.py stays frozen.
"""
import re
from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, inspect

from app.db import base, legacy_schema, maintenance
from app.db import models as m
from app.main import app
from app.tests import local_run_delete_cases as cases
from app.tests.local_runs import organisation, person, sent_run, signed_in

BACKEND = Path(__file__).resolve().parents[2]
MERGE_REVISION, MESSAGES_REVISION = "c9d0e1f2a3b4", "f0a1b2c3d4e5"
WRITES = re.compile(r"\s*(INSERT|UPDATE|DELETE|CREATE|DROP|ALTER)\b", re.IGNORECASE)


@pytest.mark.parametrize("case", cases.CASES, ids=lambda case: case.__name__)
def test_a_local_runs_deletes_cascade(fresh_db, case):
    case()


@pytest.mark.parametrize("what", ["campaigns", "employees"])
def test_a_delete_sends_nothing_to_the_outbox(fresh_db, dev_mail, what):
    tid = organisation("Acme")
    auth = signed_in(tid, "operator")[0]
    client = TestClient(app)
    ann = person(tid, "Ann Lee")
    run = sent_run(client, tid, auth, [ann])
    sent_before = sorted(p.name for p in dev_mail.glob("*")) if dev_mail.exists() else []
    gone = run["id"] if what == "campaigns" else ann
    r = client.delete(f"/api/v1/tenants/{tid}/manage/{what}/{gone}", headers=auth)
    assert r.status_code == 200, r.text
    assert (sorted(p.name for p in dev_mail.glob("*")) if dev_mail.exists() else []) == sent_before


# --- the merge never meets a message (N3126) ----------------------------------------------------------------
@pytest.fixture
def no_merge(monkeypatch):
    """The merge and its normalising step, if ever reached, fail the test."""
    def reached(*_args, **_kw):
        raise AssertionError("the duplicate merge ran on a 9c database")
    monkeypatch.setattr(maintenance, "merge_duplicate_employees", reached)
    monkeypatch.setattr(maintenance, "normalise_employee_emails", reached)


def _writes_while(engine, step) -> list[str]:
    """The statements `step` writes with - none, for a step that does nothing."""
    seen: list[str] = []

    def saw(_conn, _cursor, statement, *_args):
        if WRITES.match(statement):
            seen.append(statement)
    event.listen(engine, "before_cursor_execute", saw)
    try:
        assert step(engine) == []
    finally:
        event.remove(engine, "before_cursor_execute", saw)
    return seen


def test_a_9c_database_built_by_alembic_has_the_index_and_the_merge_never_runs(fresh_db, no_merge):
    """The application's own database (migrated to head - fresh_db's), with a sent run's messages in it."""
    tid = organisation("Acme")
    sent_run(TestClient(app), tid, signed_in(tid, "operator")[0], [person(tid), person(tid)])
    assert maintenance.employee_email_is_unique(inspect(fresh_db))
    assert maintenance.EMAIL_UNIQUE in {ix["name"] for ix in inspect(fresh_db).get_indexes("employees")}
    assert _writes_while(fresh_db, maintenance.ensure_roster_integrity) == []


def test_a_9c_database_built_by_todays_models_has_the_index_and_the_merge_never_runs(tmp_path, no_merge):
    """init_db's path (create_all from today's models, then the frozen ensure_* steps)."""
    engine = create_engine(f"sqlite:///{(tmp_path / 'built.db').as_posix()}")
    try:
        base.init_db(engine)
        assert {"sim_messages", "employees"} <= set(inspect(engine).get_table_names())
        assert maintenance.employee_email_is_unique(inspect(engine))
        assert _writes_while(engine, maintenance.ensure_roster_integrity) == []
    finally:
        engine.dispose()


def _chain(script: ScriptDirectory, head: str) -> list[str]:
    """The revisions from `head` down to the first, in that order (the chain is a line: one parent each)."""
    out, rev = [], script.get_revision(head)
    while rev is not None:
        out.append(rev.revision)
        assert not isinstance(rev.down_revision, (tuple, list)), rev.revision
        rev = script.get_revision(rev.down_revision) if rev.down_revision else None
    return out


def test_the_merges_migration_runs_before_sim_messages_exists():
    """Migration c9d0e1f2a3b4 (the merge, then the index) comes before f0a1b2c3d4e5, the one migration that
    makes sim_messages - so on the way up it never meets a message."""
    script = ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini")))
    chain = _chain(script, script.get_current_head())
    assert chain.index(MERGE_REVISION) > chain.index(MESSAGES_REVISION)      # older: further down the chain
    makers = sorted(p.name for p in (BACKEND / "migrations" / "versions").glob("*.py")
                    if re.search(r"create_table\(\s*['\"]sim_messages['\"]", p.read_text(encoding="utf-8")))
    assert makers == [f"{MESSAGES_REVISION}_local_runs.py"]
    merger = (BACKEND / "migrations" / "versions" / f"{MERGE_REVISION}_one_employee_per_tenant_email.py")
    assert "merge_duplicate_employees" in merger.read_text(encoding="utf-8")


def test_the_conversions_baseline_has_no_sim_messages():
    """The conversion of an old create_all database (db/migrate.py) brings it to the frozen baseline - which
    has no sim_messages - and runs ensure_roster_integrity there, before any migration makes one."""
    assert "sim_messages" not in legacy_schema.metadata.tables
    assert {"employees", "campaign_targets"} <= set(legacy_schema.metadata.tables)
    assert m.SimMessage.__tablename__ == "sim_messages"
