"""
Regression tests for database integrity (audit findings H14, H15, L6, L7).

H15: SQLite ignores FOREIGN KEY clauses unless every connection turns them on,
so rows could point at campaigns, employees or tenants that no longer exist.
"""
import json
import os

os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

import app.db.base as base

base.engine = create_engine(
    "sqlite://", connect_args={"check_same_thread": False},
    poolclass=StaticPool, future=True)
base.SessionLocal.configure(bind=base.engine)

from app.db import models as m  # noqa: E402
from app.db.base import init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.tests.accounts import login, make_user, seed_headers  # noqa: E402


@pytest.fixture(scope="module")
def client():
    init_db()
    return TestClient(app)


def _org(client, seed=11):
    """A seeded tenant -> (tenant id, org_admin headers)."""
    body = client.post("/api/v1/seed/synthetic", headers=seed_headers(),
                       json={"n_employees": 5, "n_campaigns": 2, "seed": seed}).json()
    u = make_user(body["tenant_id"], "org_admin")
    tok = login(client, u)
    return body["tenant_id"], {"Authorization": f"Bearer {tok}"}


# --- H15 --------------------------------------------------------------------
def test_sqlite_enforces_foreign_keys(client):
    with base.engine.connect() as c:
        assert c.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
    with Session(base.engine) as s, pytest.raises(IntegrityError):
        s.add(m.InteractionEvent(tenant_id="no-tenant", campaign_id="no-campaign",
                                 employee_id="no-employee",
                                 event_type=m.EventType.clicked))
        s.flush()


def test_deleting_a_campaign_or_employee_still_works_with_enforcement(client):
    tid, h = _org(client)
    assert client.post(f"/api/v1/tenants/{tid}/recompute", headers=h).status_code == 200
    mg = f"/api/v1/tenants/{tid}/manage"
    camp = client.get(f"{mg}/campaigns", headers=h).json()[0]
    emp = client.get(f"{mg}/employees", headers=h).json()[0]
    assert client.delete(f"{mg}/campaigns/{camp['id']}", headers=h).status_code == 200
    assert client.delete(f"{mg}/employees/{emp['id']}", headers=h).status_code == 200


# --- H14 / L7: the score cache --------------------------------------------
def _score_counts(tid):
    with Session(base.engine) as s:
        return (s.query(m.EmployeeScoreRow).filter_by(tenant_id=tid).count(),
                s.query(m.CampaignScoreRow).filter_by(tenant_id=tid).count(),
                s.query(m.Employee).filter_by(tenant_id=tid).count())


def test_the_score_cache_holds_one_row_per_employee_and_campaign(client):
    tid, h = _org(client, seed=12)
    for _ in range(2):
        assert client.post(f"/api/v1/tenants/{tid}/recompute", headers=h).status_code == 200
    emp_rows, camp_rows, emps = _score_counts(tid)
    assert emp_rows == emps
    with Session(base.engine) as s:
        row = s.query(m.EmployeeScoreRow).filter_by(tenant_id=tid).first()
        s.add(m.EmployeeScoreRow(tenant_id=tid, employee_id=row.employee_id, hrs=1.0,
                                 hrs_band="Low", susceptibility_index=0.0, org_risk=0.0))
        with pytest.raises(IntegrityError):
            s.flush()
        s.rollback()
        c = s.query(m.CampaignScoreRow).filter_by(tenant_id=tid).first()
        s.add(m.CampaignScoreRow(
            tenant_id=tid, campaign_id=c.campaign_id, employee_id=c.employee_id,
            compromise_depth=0, campaign_risk_severity=0, campaign_risk_susceptibility=0,
            penetration_ratio=0))
        with pytest.raises(IntegrityError):
            s.flush()


def test_a_failed_recompute_leaves_the_previous_scores_in_place(client):
    from app.scoring.persist import persist_scores
    from app.scoring.service import score_tenant_from_db
    tid, h = _org(client, seed=13)
    assert client.post(f"/api/v1/tenants/{tid}/recompute", headers=h).status_code == 200
    before = _score_counts(tid)
    with Session(base.engine) as s:
        read_at = m._now()                           # its read moment (N3080): after the Recompute's
        emp_scores, camp_scores = score_tenant_from_db(s, tid)
        _, cs = camp_scores[-1]
        # the insert breaks mid-way (a NOT NULL column with nothing in it). Changed on purpose (Phase 9c, F-c;
        # N3587): it was a campaign not there - its scores are left out now, and nothing breaks
        cs.compromise_depth = None
        with pytest.raises(IntegrityError):
            persist_scores(s, tid, emp_scores, camp_scores, read_at=read_at)
        assert s.query(m.Tenant).filter_by(id=tid).count() == 1    # session still usable
    assert _score_counts(tid) == before


def test_an_older_database_keeps_its_newest_cached_score(client):
    from datetime import datetime, timedelta, timezone

    import sqlalchemy as sa

    from app.db.base import Base
    from app.db.maintenance import ensure_score_cache_unique
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool, future=True)
    Base.metadata.create_all(engine)
    with engine.begin() as c:                       # as built before the rule existed
        c.exec_driver_sql("DROP INDEX uq_employee_scores_tenant_employee")
        c.exec_driver_sql("DROP INDEX uq_campaign_scores_campaign_employee")
    old = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with Session(engine) as s:
        t = m.Tenant(name="Legacy")
        s.add(t)
        s.flush()
        e = m.Employee(tenant_id=t.id, full_name="A", email="a@x.io",
                       department="D", job_title="J")
        camp = m.Campaign(tenant_id=t.id, name="C", tier=1,
                          attack_vector=m.AttackVector.link_only)
        s.add_all([e, camp])
        s.flush()
        for age, hrs in ((timedelta(0), 70.0), (timedelta(days=3), 10.0)):
            s.add(m.EmployeeScoreRow(tenant_id=t.id, employee_id=e.id, hrs=hrs,
                                     hrs_band="High", susceptibility_index=0, org_risk=0,
                                     computed_at=old + timedelta(days=5) - age))
            s.add(m.CampaignScoreRow(
                tenant_id=t.id, campaign_id=camp.id, employee_id=e.id,
                compromise_depth=hrs, campaign_risk_severity=0,
                campaign_risk_susceptibility=0, penetration_ratio=0,
                computed_at=old + timedelta(days=5) - age))
        s.commit()
    ensure_score_cache_unique(engine)
    ensure_score_cache_unique(engine)               # a no-op the second time
    with Session(engine) as s:
        assert [r.hrs for r in s.query(m.EmployeeScoreRow)] == [70.0]
        assert [r.compromise_depth for r in s.query(m.CampaignScoreRow)] == [70.0]
    names = {ix["name"] for t in ("employee_scores", "campaign_scores")
             for ix in sa.inspect(engine).get_indexes(t) if ix["unique"]}
    assert names == {"uq_employee_scores_tenant_employee",
                     "uq_campaign_scores_campaign_employee"}


# --- L6: audit log tenant + engine options ---------------------------------
def test_audit_rows_must_name_a_real_tenant(client):
    with Session(base.engine) as s:
        s.add(m.AuditLog(tenant_id="no-such-tenant", actor="x", action="y"))
        with pytest.raises(IntegrityError):
            s.flush()
        s.rollback()
        s.add(m.AuditLog(tenant_id=None, actor="x", action="install-wide"))   # still allowed
        s.flush()


def test_an_older_database_gets_the_audit_tenant_key(tmp_path, monkeypatch):
    from pathlib import Path

    import sqlalchemy as sa
    from alembic import command
    from alembic.config import Config

    from app.config import settings
    from app.db.legacy_schema import LEGACY_BASELINE
    from app.tests.legacy import boot_like_the_old_startup
    backend = Path(__file__).resolve().parents[2]
    url = f"sqlite:///{(tmp_path / 'old.db').as_posix()}"
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    cfg = Config(str(backend / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend / "migrations"))
    command.upgrade(cfg, "e1f2a3b4c5d6")            # before the key existed
    eng = create_engine(url, future=True)
    with eng.begin() as c:
        c.exec_driver_sql("INSERT INTO tenants (id, name, created_at) "
                          "VALUES ('t1', 'T', '2026-01-01 00:00:00')")
        c.exec_driver_sql("INSERT INTO audit_log (id, tenant_id, action, created_at) VALUES "
                          "('a1', 't1', 'kept', '2026-01-01 00:00:00'), "
                          "('a2', 'gone', 'orphan', '2026-01-01 00:00:00')")
    boot_like_the_old_startup(eng)                  # the create_all startup path, frozen
    fks = sa.inspect(eng).get_foreign_keys("audit_log")
    assert [(f["referred_table"], f["constrained_columns"]) for f in fks] == [
        ("tenants", ["tenant_id"])]
    with eng.connect() as c:
        assert dict(c.exec_driver_sql("SELECT id, tenant_id FROM audit_log").all()) == {
            "a1": "t1", "a2": None}
        # the old id is kept for the record (read as stored: today's AuditLog
        # model has columns this pre-migration schema does not)
        detail = c.exec_driver_sql("SELECT detail FROM audit_log WHERE id = 'a2'").scalar()
        assert json.loads(detail) == {"orphan_tenant_id": "gone"}
    command.stamp(cfg, LEGACY_BASELINE)             # the schema that startup built
    command.upgrade(cfg, "head")
    command.check(cfg)                              # the same object migrations build


def test_postgres_engines_get_pool_and_statement_limits(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "DB_POOL_SIZE", 7)
    monkeypatch.setattr(settings, "DB_MAX_OVERFLOW", 3)
    monkeypatch.setattr(settings, "DB_STATEMENT_TIMEOUT_MS", 15000)
    kw = base.engine_options("postgresql+psycopg2://u:p@db/x")
    assert kw["pool_size"] == 7 and kw["max_overflow"] == 3
    assert kw["connect_args"] == {"options": "-c timezone=GMT -c statement_timeout=15000"}
    monkeypatch.setattr(settings, "DB_STATEMENT_TIMEOUT_MS", 0)         # no limit; the zone all the same
    assert base.engine_options("postgresql+psycopg2://u:p@db/x")["connect_args"] == {
        "options": "-c timezone=GMT"}
    assert base.engine_options("sqlite:///x.db")["connect_args"] == {"check_same_thread": False,
                                                               "timeout": 30}


@pytest.mark.parametrize("ms, ours", [(0, "-c timezone=GMT"),
                                      (15000, "-c timezone=GMT -c statement_timeout=15000")])
@pytest.mark.parametrize("query, own", [("options=-csearch_path%3Dphish", "-csearch_path=phish"),
                                        ("options=-c%20a%3D1&options=-c%20b%3D2", "-c a=1 -c b=2")])
def test_the_addresses_own_options_are_sent_beside_ours(monkeypatch, ms, ours, query, own):
    """calls-1 of the check of batch K (N3981): what we give the driver replaces the options of DATABASE_URL.
    An install whose tables are in a schema of its own (search_path) looked for them in the default one, and
    its migrations made new empty ones there. Ours come last: of two values for one setting, Postgres takes
    the last."""
    from app.config import settings
    monkeypatch.setattr(settings, "DB_STATEMENT_TIMEOUT_MS", ms)
    given = {}

    def driver(dialect, record, args, params):
        given.update(params)
        raise InterruptedError
    url = f"postgresql+psycopg2://u:p@db/x?{query}"
    eng = create_engine(url, **base.engine_options(url))
    event.listen(eng, "do_connect", driver)
    with pytest.raises(InterruptedError):
        eng.connect()
    assert given["options"] == f"{own} {ours}"



# --- database review follow-ups ------------------------------------------------
def test_recompute_locks_the_tenant_without_blocking_its_writers(client, monkeypatch):
    # FOR UPDATE on the tenant row would block every insert that checks a
    # foreign key to it (webhooks, beacons, syncs) and could deadlock with
    # directory sync on Postgres; FOR NO KEY UPDATE only serialises writers
    # of the tenant row itself. Since F1 the row is locked by its id alone - a
    # select of the id, not a query of the whole row: both kinds are watched,
    # during the recompute's own request.
    from sqlalchemy.orm import Query
    from sqlalchemy.sql.selectable import GenerativeSelect
    seen = []

    def watched(real):
        def lock(self, **kw):
            seen.append(({d.get("entity") for d in self.column_descriptions}, kw))
            return real(self, **kw)
        return lock
    tid, h = _org(client, seed=14)
    monkeypatch.setattr(Query, "with_for_update", watched(Query.with_for_update))
    monkeypatch.setattr(GenerativeSelect, "with_for_update", watched(GenerativeSelect.with_for_update))
    assert client.post(f"/api/v1/tenants/{tid}/recompute", headers=h).status_code == 200
    assert any(m.Tenant in entities for entities, _ in seen), seen
    assert all(kw.get("key_share") is True for _, kw in seen), seen


def test_startup_ddl_on_postgres_gets_its_own_time_limits():
    from app.db.maintenance import ddl_limits

    class Conn:
        def __init__(self, dialect):
            self.dialect = type("D", (), {"name": dialect})()
            self.sql = []

        def execute(self, stmt, *a):
            self.sql.append(str(stmt))
    pg, lite = Conn("postgresql"), Conn("sqlite")
    ddl_limits(pg)
    ddl_limits(lite)
    assert pg.sql == ["SET LOCAL statement_timeout = 0", "SET LOCAL lock_timeout = '10s'"]
    assert lite.sql == []


def test_every_timestamp_column_reads_back_aware_utc(client):
    """M8: SQLite has no time-zone type and handed timestamps back naive -
    so three modules each re-implemented "make it UTC". Every timestamp
    column is a TZDateTime now: written as UTC, read back aware UTC."""
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import DateTime

    from app.db.types import TZDateTime
    cols = [c for t in base.Base.metadata.tables.values() for c in t.columns]
    assert [c for c in cols if isinstance(c.type, DateTime)] == []   # TZDateTime isn't one
    assert sum(isinstance(c.type, TZDateTime) for c in cols) >= 15
    tz = timezone(timedelta(hours=-5))
    with Session(base.engine) as s:
        t = m.Tenant(name="tz", created_at=datetime(2027, 3, 1, 7, 0, tzinfo=tz))
        s.add(t)
        s.commit()
        tid = t.id
    with Session(base.engine) as s:
        got = s.get(m.Tenant, tid).created_at
    assert got.tzinfo is not None and got.utcoffset() == timedelta(0)
    assert got == datetime(2027, 3, 1, 12, 0, tzinfo=timezone.utc)


def test_autogenerated_migrations_render_plain_column_types():
    """Database review: Alembic autogenerate wrote the application's column
    types as app.db.types.TZDateTime(...) / app.crypto.EncryptedSecret() -
    names a migration file doesn't import, so it would fail at upgrade. They
    render as the plain types they store."""
    from pathlib import Path

    import sqlalchemy as sa
    from alembic.autogenerate import render_python_code
    from alembic.operations import ops

    from app.crypto import EncryptedSecret
    from app.db.types import TZDateTime, render_migration_item
    code = render_python_code(ops.UpgradeOps(ops=[
        ops.AddColumnOp("t", sa.Column("a", TZDateTime())),
        ops.AddColumnOp("t", sa.Column("b", EncryptedSecret()))]),
        render_item=render_migration_item)
    assert "sa.DateTime(timezone=True)" in code and "sa.Text()" in code
    assert "app." not in code
    env = (Path(__file__).parents[2] / "migrations" / "env.py").read_text(encoding="utf-8")
    assert env.count("render_item=render_migration_item") == 2


REDUNDANT_INDEXES = {                      # (table, column) each leads a composite/unique index
    "ix_employees_tenant_id": ("employees", "tenant_id"),
    "ix_campaigns_tenant_id": ("campaigns", "tenant_id"),
    "ix_campaign_targets_campaign_id": ("campaign_targets", "campaign_id"),
    "ix_campaign_targets_tenant_id": ("campaign_targets", "tenant_id"),
    "ix_campaign_scores_campaign_id": ("campaign_scores", "campaign_id"),
    "ix_employee_scores_tenant_id": ("employee_scores", "tenant_id"),
    "ix_interaction_events_campaign_id": ("interaction_events", "campaign_id"),
}


def test_no_single_column_index_duplicates_a_composite_one():
    """Database review (Phase 2b, done in 4b-2): each of these only repeated
    the leading column of a composite or unique index - extra writes on
    every insert for no read that needed them."""
    declared = {ix.name for t in base.Base.metadata.tables.values() for ix in t.indexes}
    assert not declared & set(REDUNDANT_INDEXES)
    for name, (table, column) in REDUNDANT_INDEXES.items():
        leading = [ix.name for ix in base.Base.metadata.tables[table].indexes
                   if ix.columns.keys()[0] == column and len(ix.columns) > 1]
        assert leading, f"{name}: nothing else starts with {table}.{column}"


def test_startup_drops_the_redundant_indexes_from_an_older_database(tmp_path):
    from sqlalchemy import create_engine, inspect, text
    eng = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    base.Base.metadata.create_all(eng)
    with eng.begin() as conn:                      # as the old models created them
        for name, (table, column) in REDUNDANT_INDEXES.items():
            conn.execute(text(f"CREATE INDEX {name} ON {table} ({column})"))
    init_db(eng)
    left = {ix["name"] for t in REDUNDANT_INDEXES.values() for ix in inspect(eng).get_indexes(t[0])}
    assert not left & set(REDUNDANT_INDEXES)
    init_db(eng)                                   # and again: a no-op


def test_alembic_upgrade_drops_them_and_matches_the_models(tmp_path, monkeypatch):
    """Code review: the upgrade path itself (not only startup) drops them, and
    the migrated schema has no drift from the models."""
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect

    from app.config import settings
    url = f"sqlite:///{tmp_path / 'mig.db'}"
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    cfg = Config(str(Path(__file__).parents[2] / "alembic.ini"))
    command.upgrade(cfg, "a3b4c5d6e7f8")                 # the head before the drop
    eng = create_engine(url)
    tables = {t for t, _ in REDUNDANT_INDEXES.values()}

    def present():
        insp = inspect(eng)
        return {ix["name"] for t in tables for ix in insp.get_indexes(t)} & set(REDUNDANT_INDEXES)
    assert present() == set(REDUNDANT_INDEXES)
    command.upgrade(cfg, "head")
    assert present() == set()
    command.check(cfg)                                   # raises on any drift
    eng.dispose()


def test_a_sqlite_file_waits_for_a_long_writer_and_lets_readers_through(tmp_path):
    """Database review (4b-2): a directory sync or CSV import holds SQLite's
    write lock for its whole run (the roster lock); with the driver's 5 s
    busy wait, webhook and beacon writes failed meanwhile. The app's SQLite
    engine waits 30 s, and WAL mode lets readers read while a write runs."""
    url = f"sqlite:///{(tmp_path / 'app.db').as_posix()}"
    assert base.engine_options(url)["connect_args"]["timeout"] == 30
    eng = create_engine(url, **base.engine_options(url))
    with eng.connect() as c:
        assert c.exec_driver_sql("PRAGMA busy_timeout").scalar() == 30000
        assert c.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"
    with eng.connect() as c:
        c.exec_driver_sql("CREATE TABLE t (x INTEGER)")
        c.commit()
    eng.dispose()
    # a write commits while a read is in progress - in SQLite's default
    # journal mode the writer would get "database is locked" (code review)
    import sqlite3
    path = str(tmp_path / "app.db")
    reader = sqlite3.connect(path, timeout=0.5, isolation_level=None)
    writer = sqlite3.connect(path, timeout=0.5, isolation_level=None)
    try:
        reader.execute("BEGIN")
        reader.execute("SELECT count(*) FROM t").fetchone()
        writer.execute("INSERT INTO t VALUES (1)")
        assert reader.execute("SELECT count(*) FROM t").fetchone() == (0,)   # its snapshot
    finally:
        reader.close()
        writer.close()
