"""
Postgres-only checks (audit M11): run by CI's Postgres job against a
database Alembic has upgraded to head, with TEST_POSTGRES_URL pointing at
it. The main suite runs on in-memory SQLite; this covers what only Postgres
shows - timestamptz, the JSON GROUP BY behind integration status, the
recompute lock (FOR NO KEY UPDATE) and the dashboards' grouped queries.

    TEST_POSTGRES_URL=postgresql+psycopg2://... pytest app/tests/test_postgres.py
"""
import os
from datetime import datetime, timedelta, timezone

import pytest

PG = os.environ.get("TEST_POSTGRES_URL")
if not PG:
    pytest.skip("TEST_POSTGRES_URL is not set (CI's Postgres job)", allow_module_level=True)

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

import app.db.base as base  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import models as m  # noqa: E402
from app.main import app  # noqa: E402
from app.tests import claim_cases, link_cases, mfa_cases  # noqa: E402
from app.tests import migration_cases as cases  # noqa: E402
from app.tests.accounts import login, make_user, seed_headers, sign_in  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _postgres():
    """Point the application at Postgres for this module only, then put back
    the engine the other test modules share (each rebinds it at import, so
    a swap at import time leaked into them). Only a throwaway database is
    accepted - these tests create tenants and demo logins."""
    name = make_url(PG).database or ""
    if not name.endswith(("_ci", "_test")) or settings.is_production():
        pytest.fail(f"refusing to run against database {name!r}: TEST_POSTGRES_URL must "
                    "name a throwaway database ending in _ci or _test, outside production")
    old_engine, old_bind = base.engine, base.SessionLocal.kw.get("bind")
    base.engine = create_engine(PG, **base.engine_options(PG))
    base.SessionLocal.configure(bind=base.engine)
    try:
        yield
    finally:
        base.engine.dispose()
        base.engine = old_engine
        base.SessionLocal.configure(bind=old_bind)


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


def _org(client, **kw):
    body = client.post("/api/v1/seed/synthetic", headers=seed_headers(),
                       json={"n_employees": 20, "n_campaigns": 3, "seed": 71, **kw}).json()
    u = make_user(body["tenant_id"], "org_admin")
    tok = login(client, u)
    return body["tenant_id"], {"Authorization": f"Bearer {tok}"}


def test_the_database_is_postgres():
    assert base.engine.dialect.name == "postgresql"


@pytest.mark.parametrize("zone", ["<+03>-3", "<-05>5"], ids=["UTC+3", "UTC-5"])
@pytest.mark.parametrize("when", ["9999-12-31T23:59:59Z", "0001-01-01T00:00:00Z"],
                         ids=["the last", "the first"])
def test_an_event_at_the_edge_of_time_stops_nothing_whatever_the_databases_zone(zone, when):
    """out-2 of the check of the fixes (N3864): stored, and then not readable on a server east (or west) of
    UTC, whose zone a connection has by default: the scores, the trend and the campaign's edit were a 500."""
    from sqlalchemy import text

    def set_zone(words):
        with create_engine(PG, isolation_level="AUTOCOMMIT").connect() as c:
            c.execute(text(f'ALTER DATABASE "{make_url(PG).database}" {words}'))
    set_zone(f"SET timezone TO '{zone}'")
    bind = base.engine
    try:
        base.engine = create_engine(PG, **base.engine_options(PG))
        base.SessionLocal.configure(bind=base.engine)
        client = TestClient(app, raise_server_exceptions=False)
        tid, auth = _org(client, n_employees=3, n_campaigns=1)
        with base.SessionLocal() as s:
            cid = s.query(m.Campaign.id).filter_by(tenant_id=tid).first()[0]
            eid = s.query(m.Employee.id).filter_by(tenant_id=tid).first()[0]
        api = f"/api/v1/tenants/{tid}"
        one = {"campaign_id": cid, "employee_id": eid, "event_type": "clicked", "occurred_at": when}
        assert client.post(f"{api}/events", headers=auth, json={"events": [one]}).status_code == 200
        assert [r.status_code for r in (
            client.post(f"{api}/recompute", headers=auth), client.get(f"{api}/dashboard/trend", headers=auth),
            client.patch(f"{api}/manage/campaigns/{cid}", headers=auth, json={"scheduled_at": when}),
            client.get(f"{api}/manage/campaigns", headers=auth))] == [200] * 4
        with base.SessionLocal() as s:
            assert s.query(m.InteractionEvent).filter_by(
                tenant_id=tid, occurred_at=datetime.fromisoformat(when)).count() == 1
    finally:
        base.engine.dispose()
        base.engine = bind
        base.SessionLocal.configure(bind=bind)
        set_zone("RESET timezone")


def test_the_addresses_own_options_stand_beside_ours_on_postgres(monkeypatch):
    """calls-1 of the check of batch K (N3981): the schema that DATABASE_URL names is the application's, and
    the settings that are ours stay ours whatever the address says of them."""
    from sqlalchemy import text
    monkeypatch.setattr(settings, "DB_STATEMENT_TIMEOUT_MS", 15000)
    url = make_url(PG).update_query_dict({
        "options": "-c search_path=phish -c timezone=<+03>-3 -c statement_timeout=1"})
    url = url.render_as_string(hide_password=False)
    eng = create_engine(url, **base.engine_options(url))
    try:
        with eng.connect() as c:
            assert [c.execute(text(f"SHOW {name}")).scalar() for name in (
                "search_path", "timezone", "statement_timeout")] == ["phish", "GMT", "15s"]
    finally:
        eng.dispose()


def test_timestamps_round_trip_as_the_same_instant_in_utc():
    """M8 on timestamptz: an offset time comes back as the same instant, UTC."""
    with base.SessionLocal() as s:
        t = m.Tenant(name="pg tz", created_at=datetime(2027, 3, 1, 7, 0,
                                                       tzinfo=timezone(timedelta(hours=-5))))
        s.add(t)
        s.commit()
        tid = t.id
    with base.SessionLocal() as s:
        got = s.get(m.Tenant, tid).created_at
    assert got == datetime(2027, 3, 1, 12, 0, tzinfo=timezone.utc)
    assert got.utcoffset() == timedelta(0)


def test_recompute_dashboards_and_trends(client):
    """The recompute lock and every grouped dashboard query run on Postgres."""
    tid, h = _org(client)
    r = client.post(f"/api/v1/tenants/{tid}/recompute", headers=h)
    assert r.status_code == 200, r.text
    base_url = f"/api/v1/tenants/{tid}/dashboard"
    summary = client.get(f"{base_url}/summary", headers=h).json()
    assert summary["employees"] == 20 and summary["scored"] == 20
    camps = client.get(f"{base_url}/campaigns", headers=h).json()
    assert len(camps) == 3 and sum(c["targets"] for c in camps) > 0
    assert client.get(f"{base_url}/departments", headers=h).status_code == 200
    trend = client.get(f"{base_url}/trend?weeks=6", headers=h).json()
    assert len(trend["points"]) == 6
    emp = client.get(f"{base_url}/employees", headers=h).json()[0]
    et = client.get(f"{base_url}/employees/{emp['employee_id']}/trend?weeks=4", headers=h).json()
    assert len(et["points"]) == 4 and abs(et["points"][-1]["hrs"] - emp["hrs"]) < 0.05
    manage = client.get(f"/api/v1/tenants/{tid}/manage/campaigns", headers=h).json()
    assert len(manage) == 3


def test_the_summarys_breached_people_are_counted_by_postgres():
    """Review S-1 (N1126): the summary's breached figure - the viewer's people, each once - is counted by
    Postgres (a DISTINCT count over the visible people) as on SQLite. On a client of its own: its sign-ins
    leave no cookie on the module's."""
    from app.tests.test_summary_breached_people import every_case_at_once
    every_case_at_once(TestClient(app))


def test_what_a_reported_account_made_is_read_from_the_audit_logs_json():
    """N3851: Postgres picks the edits that changed a role out of the rows' JSON, a row with no detail too."""
    from app.accounts import sessions, sign_in_watch
    with base.SessionLocal() as s:
        tid = s.query(m.Tenant.id).first().id
        person, helper = make_user(tid, "org_admin"), make_user(tid, "operator")
        _, session = sessions.issue(s, person["id"], m.SessionApp.console)
        for action, detail in [("invite_user", {"email": helper["email"], "role": "operator"}),
                               ("update_user", {"id": helper["id"], "email": helper["email"],
                                                "role": ["dept_viewer", "operator"]}),
                               *[("update_user", {"id": helper["id"], "email": helper["email"],
                                                  "department_scope": [None, "Sales"]})] * 3,
                               ("update_user", None), ("rotate_secret", {"field": "ingest_token"})]:
            s.add(m.AuditLog(tenant_id=tid, actor=person["email"], action=action, detail=detail,
                             session_id=session.id))
        s.flush()
        [_, *made] = sign_in_watch._made_lately(s, person["id"], sessions._now())
        s.rollback()
    assert [said.split(":")[0].split(" - ")[0] for _, said in made] == [
        "an invitation as operator", "another role, operator", "a new beacon ingest token"]


def test_a_department_viewers_campaigns_are_chosen_by_postgres():
    """N1139: the campaigns a department viewer is served - those that reached their people, by a target or by
    an event - are chosen by Postgres (two IN subqueries over the visible people) as on SQLite. On a client of
    its own, as the test above."""
    from app.tests.test_department_viewer_campaigns import every_case_at_once
    every_case_at_once(TestClient(app))


def test_an_event_of_a_kind_this_version_does_not_know_is_left_out_on_postgres(monkeypatch):
    """The MLE review's M3 (N3005, N3010): a row of a kind no EventType names - a VARCHAR on Postgres too, no
    check - stored with SQL, is left out wherever the events are read, as on SQLite: the scoring read and what
    Recompute, the nightly step and the floor write store, the funnel and the alerts' mark, the panel,
    Manage's counts, a department viewer's campaigns, the trends, the GoPhish sync; said once. On a client of
    its own, as the tests above."""
    from app.tests.test_event_kind_it_does_not_know import every_case_at_once
    every_case_at_once(TestClient(app), monkeypatch)


def test_the_newer_reads_scores_stay_on_postgres():
    """The read-moment rule (N3080 - the second review's S1 and T3): every order of two writers' reads and
    stores through the real routes, a store made during each route's read, and the look and the store as one
    step under the organisation's row lock (FOR NO KEY UPDATE) - on Postgres, as on SQLite."""
    from app.tests.test_scores_read_moment import every_case_at_once
    every_case_at_once()


# --- N1404: Campaign alerts' "seen", per account, on the server ---------------------------------------------
from app.tests import campaign_alerts_seen_cases as seen_cases  # noqa: E402


def test_campaign_alerts_seen_is_each_accounts_own_on_postgres():
    """N1404: no row - everything new; a mark stores the smaller of the figure shown and the read's own
    figure for that account (N1501, N1503) - a department viewer's their department's - as on SQLite."""
    seen_cases.a_mark_is_this_accounts_own()
    seen_cases.a_department_viewers_mark_agrees_with_their_read()
    seen_cases.the_read_names_the_department_its_figures_count()          # N1511
    seen_cases.a_tab_read_before_a_move_marks_nothing_after_it()
    seen_cases.an_id_of_another_shape_is_refused()                        # S-2: a NUL was a 500 here


@pytest.mark.parametrize("case", seen_cases.AT_ONCE, ids=lambda case: case.__name__)
def test_campaign_alerts_seen_at_the_same_moment_on_postgres(case):
    """N1655, N1504: two tabs of one account - the second waits for the first's hold on the account's row,
    then stores its own figure (ON CONFLICT ... DO UPDATE: never a failure on the key); a campaign deleted, an
    account removed or moved to another department at the same moment - waited for, or found gone or
    changed (the campaign held FOR KEY SHARE). Never a 500."""
    case()


def test_the_campaign_alerts_seen_migration_on_postgres():
    """N1650: the table, its key and its three cascades, its downgrade - on a fresh scratch schema."""
    from sqlalchemy import text
    schema = "campaign_alerts_seen_ci"
    with base.engine.begin() as c:
        c.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        c.execute(text(f"CREATE SCHEMA {schema}"))
    eng = create_engine(PG, connect_args={"options": f"-c search_path={schema}"})
    try:
        seen_cases.the_seen_table_and_its_cascades(eng)
    finally:
        _drop_schema(eng, schema)


def test_integration_status_groups_by_json_source(client):
    """M7: the JSON-path GROUP BY behind the integration health panel."""
    tid, h = _org(client, n_campaigns=1)
    now = datetime.now(timezone.utc)
    with base.SessionLocal() as s:
        seeded = s.query(m.InteractionEvent).filter_by(tenant_id=tid).count()
        camp = s.query(m.Campaign).filter_by(tenant_id=tid).first()
        emp = s.query(m.Employee).filter_by(tenant_id=tid).first()
        for etype, ago, meta in (("clicked", timedelta(hours=1), {"source": "gophish"}),
                                 ("opened", timedelta(days=3), {"source": "gophish"}),
                                 ("dwell", timedelta(minutes=5), {"source": "beacon"}),
                                 ("opened", timedelta(days=9), {"source": ""}),
                                 ("opened", timedelta(days=9), None)):
            s.add(m.InteractionEvent(tenant_id=tid, campaign_id=camp.id, employee_id=emp.id,
                                     event_type=m.EventType(etype), occurred_at=now - ago,
                                     event_metadata=meta))
        s.commit()
    j = client.get(f"/api/v1/tenants/{tid}/manage/integration/status", headers=h).json()
    src = {x["source"]: x for x in j["sources"]}
    assert (src["gophish"]["total_events"], src["gophish"]["events_24h"]) == (2, 1)
    assert src["gophish"]["event_types"] == {"clicked": 1, "opened": 1}
    assert (src["beacon"]["total_events"], src["beacon"]["events_24h"]) == (1, 1)
    assert j["other_events"] == seeded + 2


# --- S56-2 (N1806): a NUL in a request's text never reaches Postgres --------------------------------------
from app.tests import nul_cases  # noqa: E402


@pytest.mark.parametrize("case", nul_cases.ENGINE + nul_cases.THROUGH_THE_APP, ids=lambda c: c.__name__)
def test_a_nul_never_reaches_postgres(case):
    """psycopg2 refused a str holding a NUL with a ValueError - a 500, before any account on the sign-in
    and the beacon - and a json column kept the escape \\u0000, which made the integration status read
    above fail for good: the engine refuses first, and the request is answered 422, as on SQLite."""
    case()


def test_startup_migration_is_a_no_op_on_an_upgraded_database():
    """app.db.migrate on Postgres (advisory lock included): the CI database
    is already at head, so startup finds nothing to do."""
    from sqlalchemy import text

    from app.db.migrate import migrate_to_head
    assert migrate_to_head(base.engine) == "upgraded"
    with base.engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM alembic_version")).scalar() == 1


def test_a_database_built_by_main_is_converted_on_postgres():
    """The legacy conversion's Postgres branches (NOT VALID foreign key, DDL
    limits, advisory lock) on a database exactly as main's (cb5707f)
    create_all built it - frozen DDL - in a scratch schema of the CI
    database. Converted, stamped, then upgraded like any other."""
    from pathlib import Path

    from alembic import command
    from sqlalchemy import inspect, text

    from app.db.migrate import alembic_config, migrate_to_head
    sql = (Path(__file__).parent / "fixtures" / "legacy_main_postgresql.sql").read_text(
        encoding="utf-8")
    sql = "\n".join(ln for ln in sql.splitlines() if not ln.startswith("--"))
    schema = "legacy_conversion_ci"
    opts = base.engine_options(PG)
    options = (opts["connect_args"].get("options", "") + f" -c search_path={schema}").strip()
    opts["connect_args"] = {**opts["connect_args"], "options": options}
    eng = create_engine(PG, **opts)
    with base.engine.begin() as c:
        c.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        c.execute(text(f"CREATE SCHEMA {schema}"))
    try:
        with eng.begin() as c:
            for stmt in (s.strip() for s in sql.split(";")):
                if stmt:
                    c.exec_driver_sql(stmt)
            c.execute(text("INSERT INTO tenants (id, name, created_at) VALUES ('t1', 'L', now())"))
            for eid, email, created in (("e-old", "Ann@Acme.test", "2026-01-01"),
                                        ("e-new", "ann@acme.test", "2026-02-01")):
                c.execute(text(
                    "INSERT INTO employees (id, tenant_id, full_name, email, department, "
                    "job_title, created_at, needs_inperson_awareness) VALUES (:id, 't1', 'Ann', "
                    ":email, 'IT', 'Dev', :created, false)"),
                    {"id": eid, "email": email, "created": created})
            c.execute(text("INSERT INTO audit_log (id, tenant_id, action, created_at) "
                           "VALUES ('a1', 't-gone', 'x', now())"))
        assert "alembic_version" not in inspect(eng).get_table_names()
        assert migrate_to_head(eng) == "converted"
        with eng.connect() as c:
            # converted to the baseline, then every later migration applied:
            # the models' schema exactly (the baseline itself is checked by
            # test_the_frozen_baseline_is_what_the_migrations_build_on_postgres)
            command.check(alembic_config(c))
            assert c.execute(text("SELECT count(*) FROM alembic_version")).scalar() == 1
            assert c.execute(text("SELECT id FROM employees")).scalars().all() == ["e-old"]
            assert c.execute(text("SELECT tenant_id FROM audit_log WHERE id = 'a1'")).scalar() is None
        assert migrate_to_head(eng) == "upgraded"
    finally:
        eng.dispose()
        with base.engine.begin() as c:
            c.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))


def test_a_waiting_instance_is_not_cancelled_by_the_statement_limit():
    """Database review: startup migrated on a pool connection carrying the
    app's statement_timeout (30 s), so a second instance waiting on the
    migration lock was cancelled - and so was any longer migration step.
    Here the limit is 300 ms and another instance holds the lock 1.5 s.
    Afterwards the pooled connection has the app's limit back."""
    import threading
    import time

    from sqlalchemy import text

    from app.db.migrate import MIGRATION_LOCK_KEY, migrate_to_head
    opts = base.engine_options(PG)
    opts["connect_args"] = {"options": "-c statement_timeout=300"}
    eng = create_engine(PG, **{**opts, "pool_size": 1, "max_overflow": 0})
    holder = base.engine.connect()
    holder.execute(text("SELECT pg_advisory_lock(:k)"), {"k": MIGRATION_LOCK_KEY})
    holder.commit()

    def the_other_instance_finishes():
        time.sleep(1.5)
        holder.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": MIGRATION_LOCK_KEY})
        holder.commit()
        holder.close()

    other = threading.Thread(target=the_other_instance_finishes)
    other.start()
    try:
        assert migrate_to_head(eng) == "upgraded"
        with eng.connect() as c:                       # the same pooled connection
            assert c.execute(text("SHOW statement_timeout")).scalar() == "300ms"
    finally:
        other.join()
        eng.dispose()


def test_migrations_run_under_the_ddl_limits(monkeypatch):
    """Inside the migration transaction: no statement limit, lock waits
    bounded (env.py applies app.db.maintenance.ddl_limits)."""
    from app.db import maintenance
    from app.db.migrate import migrate_to_head
    seen = []
    real = maintenance.ddl_limits

    def spy(conn):
        real(conn)
        seen.append((conn.in_transaction(), conn.exec_driver_sql("SHOW statement_timeout").scalar(),
                     conn.exec_driver_sql("SHOW lock_timeout").scalar()))

    monkeypatch.setattr(maintenance, "ddl_limits", spy)
    migrate_to_head(base.engine)
    assert seen == [(True, "0", "10s")]


def test_a_failed_migration_reports_its_own_error_and_frees_the_lock(monkeypatch):
    """Database review: a failed migration leaves the transaction aborted;
    the unlock that followed failed with "current transaction is aborted",
    hiding the real error - and the lock stayed with the pooled connection."""
    from sqlalchemy import text
    from sqlalchemy.pool import NullPool

    import app.db.migrate as migrate

    def a_migration_fails(cfg, revision):
        cfg.attributes["connection"].execute(text("SELECT 1/0"))

    monkeypatch.setattr(migrate.command, "upgrade", a_migration_fails)
    with pytest.raises(Exception, match="division by zero"):
        migrate.migrate_to_head(base.engine)
    other = create_engine(PG, poolclass=NullPool)            # another instance
    try:
        with other.connect() as c:
            k = {"k": migrate.MIGRATION_LOCK_KEY}
            assert c.execute(text("SELECT pg_try_advisory_lock(:k)"), k).scalar() is True
            c.execute(text("SELECT pg_advisory_unlock(:k)"), k)
    finally:
        other.dispose()


def test_the_command_line_waits_for_the_migration_lock():
    """Database review: `alembic upgrade head` (USE_ALEMBIC=1, an operator)
    did not take the lock startup takes, so it could migrate alongside a
    starting instance. It must wait for the lock like a second instance."""
    import subprocess
    import sys
    import time
    from pathlib import Path

    from sqlalchemy import text

    from app.db.migrate import MIGRATION_LOCK_KEY
    k = {"k": MIGRATION_LOCK_KEY}
    holder = base.engine.connect()
    holder.execute(text("SELECT pg_advisory_lock(:k)"), k)
    holder.commit()
    cli = subprocess.Popen([sys.executable, "-m", "alembic", "upgrade", "head"],
                           cwd=Path(__file__).resolve().parents[2],
                           env={**os.environ, "DATABASE_URL": PG, "USE_ALEMBIC": "1"},
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        waiting = False
        deadline = time.monotonic() + 60
        while not waiting and cli.poll() is None and time.monotonic() < deadline:
            time.sleep(0.2)
            with base.engine.connect() as c:
                waiting = c.execute(text("SELECT count(*) FROM pg_locks WHERE "
                                         "locktype = 'advisory' AND NOT granted")).scalar() > 0
        assert waiting, "the command line did not wait for the migration lock"
    finally:
        holder.execute(text("SELECT pg_advisory_unlock(:k)"), k)
        holder.commit()
        holder.close()
        out, _ = cli.communicate(timeout=120)
    assert cli.returncode == 0, out[-2000:]


@pytest.mark.parametrize("filename", ["b4c5d6e7f8a9_drop_redundant_indexes.py",
                                      "c5d6e7f8a9b0_accounts.py",
                                      "d6e7f8a9b0c1_one_account_per_address.py",
                                      "e7f8a9b0c1d2_auth_sessions.py",
                                      "d2e3f4a5b6c7_new_device_alerts.py",
                                      "e3f4a5b6c7d8_list_indexes.py"])
def test_the_migration_puts_the_lock_limit_back(filename):
    """Database review: migration b4c5d6e7f8a9 sets a 5 s lock limit (SET
    LOCAL) for its own DDL, and it stayed in force for every later
    migration in the same transaction. Both directions restore the limit
    that was set before (env.py's 10 s) - in every migration that sets one.
    Each runs at its own revision (a later table may depend on one its
    downgrade drops - Phase 7a's session_networks on auth_sessions)."""
    import importlib.util
    from pathlib import Path

    from alembic import command
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    from app.db.migrate import alembic_config
    path = Path(__file__).resolve().parents[2] / "migrations" / "versions" / filename
    spec = importlib.util.spec_from_file_location("migration_under_test", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    with base.engine.connect() as c:
        c.exec_driver_sql("SET LOCAL lock_timeout = '10s'")     # as env.py leaves it
        try:
            command.downgrade(alembic_config(c), migration.revision)     # in this transaction
            assert c.exec_driver_sql("SHOW lock_timeout").scalar() == "10s"
            with Operations.context(MigrationContext.configure(c)):
                migration.downgrade()                            # rolled back below
                assert c.exec_driver_sql("SHOW lock_timeout").scalar() == "10s"
                migration.upgrade()
                assert c.exec_driver_sql("SHOW lock_timeout").scalar() == "10s"
        finally:
            c.rollback()


def _main_shaped_schema(schema):
    """An engine on a fresh scratch schema holding main's (cb5707f) frozen
    create_all DDL, with a tenant, two spellings of one address and an
    orphan audit row. Drop the schema with _drop_schema."""
    from pathlib import Path

    from sqlalchemy import text
    sql = (Path(__file__).parent / "fixtures" / "legacy_main_postgresql.sql").read_text(
        encoding="utf-8")
    sql = "\n".join(ln for ln in sql.splitlines() if not ln.startswith("--"))
    opts = base.engine_options(PG)
    options = (opts["connect_args"].get("options", "") + f" -c search_path={schema}").strip()
    opts["connect_args"] = {**opts["connect_args"], "options": options}
    eng = create_engine(PG, **opts)
    with base.engine.begin() as c:
        c.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        c.execute(text(f"CREATE SCHEMA {schema}"))
    with eng.begin() as c:
        for stmt in (s.strip() for s in sql.split(";")):
            if stmt:
                c.exec_driver_sql(stmt)
        c.execute(text("INSERT INTO tenants (id, name, created_at) VALUES ('t1', 'L', now())"))
        for eid, email, created in (("e-old", "Ann@Acme.test", "2026-01-01"),
                                    ("e-new", "ann@acme.test", "2026-02-01")):
            c.execute(text(
                "INSERT INTO employees (id, tenant_id, full_name, email, department, "
                "job_title, created_at, needs_inperson_awareness) VALUES (:id, 't1', 'Ann', "
                ":email, 'IT', 'Dev', :created, false)"),
                {"id": eid, "email": email, "created": created})
        c.execute(text("INSERT INTO audit_log (id, tenant_id, action, created_at) "
                       "VALUES ('a1', 't-gone', 'x', now())"))
    return eng


def _drop_schema(eng, schema):
    from sqlalchemy import text
    eng.dispose()
    with base.engine.begin() as c:
        c.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))


def test_a_refused_conversion_changes_nothing_on_postgres():
    """DB re-review: the create step and each ensure_* step committed on
    their own, so a conversion refused at the final check had already
    merged people, written audit rows and created tables - with no copy to
    go back to on Postgres. The whole conversion now runs in the locked
    connection's one transaction."""
    import pytest
    from sqlalchemy import inspect, text

    from app.db.migrate import migrate_to_head
    schema = "legacy_refused_ci"
    eng = _main_shaped_schema(schema)
    try:
        with eng.begin() as c:
            c.exec_driver_sql("ALTER TABLE users DROP COLUMN department_scope")
        with pytest.raises(RuntimeError, match="department_scope"):
            migrate_to_head(eng)
        tables = set(inspect(eng).get_table_names())
        assert "alembic_version" not in tables and "beacon_pending" not in tables
        with eng.connect() as c:
            assert sorted(c.execute(text("SELECT id FROM employees")).scalars()) == [
                "e-new", "e-old"]
            assert c.execute(text("SELECT count(*) FROM audit_log")).scalar() == 1
    finally:
        _drop_schema(eng, schema)


def test_the_frozen_baseline_is_what_the_migrations_build_on_postgres():
    """legacy_schema against `alembic upgrade b4c5d6e7f8a9`, on Postgres too
    (test_migrate.py checks SQLite)."""
    from alembic import command
    from sqlalchemy import text

    from app.db import legacy_schema
    from app.db.migrate import alembic_config
    schema = "legacy_frozen_ci"
    with base.engine.begin() as c:
        c.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        c.execute(text(f"CREATE SCHEMA {schema}"))
    eng = create_engine(PG, connect_args={"options": f"-c search_path={schema}"})
    try:
        with eng.connect() as c:
            command.upgrade(alembic_config(c), legacy_schema.LEGACY_BASELINE)
            c.commit()
            assert legacy_schema.differences(c) == []
    finally:
        _drop_schema(eng, schema)


def test_the_postgres_conversion_bounds_every_lock_wait(monkeypatch):
    """Focused re-review: in the one-transaction conversion the CREATE TABLE
    step ran before any ddl_limits - no statement limit (migration_lock) and
    no lock limit - so it could queue behind a long transaction on tenants
    forever, holding up every write to tenants meanwhile."""
    from app.db import legacy_schema
    from app.db.migrate import migrate_to_head
    seen = []
    real = legacy_schema.metadata.create_all

    def spy(bind, **kw):
        seen.append(bind.exec_driver_sql("SHOW lock_timeout").scalar())
        return real(bind=bind, **kw)

    monkeypatch.setattr(legacy_schema.metadata, "create_all", spy)
    schema = "legacy_bounded_ci"
    eng = _main_shaped_schema(schema)
    try:
        assert migrate_to_head(eng) == "converted"
        assert seen == ["10s"]
    finally:
        _drop_schema(eng, schema)


@pytest.mark.parametrize("case", [
    cases.demo_logins_are_removed_and_real_accounts_stay_usable,
    cases.a_database_without_demo_logins_gets_no_audit_row,
    cases.downgrade_keeps_only_what_the_old_schema_can_hold,
    cases.a_downgraded_disabled_account_stays_disabled_after_upgrade,
    cases.addresses_that_differ_only_in_case_are_refused_and_nothing_changes,
    cases.one_account_per_address_whatever_its_case,
    cases.one_active_session_per_person_per_app,
    cases.sessions_go_with_their_user_and_audit_rows_keep_theirs,
    cases.the_sessions_downgrade_keeps_the_audit_history,
    cases.service_tokens_are_unique_and_go_with_their_organisation,
    cases.one_authenticator_per_person_and_each_recovery_code_once,
    cases.the_two_step_upgrade_ends_every_running_sign_in,
    cases.an_upgrade_with_no_running_sign_in_says_nothing,
    cases.the_lock_ladder_starts_every_account_at_zero,
    cases.a_secret_waiting_at_the_upgrade_gets_no_start,
    cases.one_device_row_per_person_app_and_cookie,
    cases.sign_in_events_name_their_sign_in_without_a_link_and_go_with_their_person,
    cases.session_networks_are_one_per_session_and_network_and_go_with_their_session,
    cases.the_new_device_downgrade_drops_only_what_it_added,
    cases.the_list_indexes_downgrade_drops_only_them,
    cases.the_portal_reads_downgrade_drops_only_them,
    cases.the_count_of_campaigns_engaged_starts_unknown_and_its_downgrade_drops_only_it,
    cases.the_ai_provider_tables_and_their_downgrade_drop_only_them,          # Phase 9c, S1
    cases.the_local_runs_tables_their_keys_and_their_cascades,                # Phase 9c, S2
    cases.the_local_runs_downgrade_forgets_their_rids_and_drops_only_its_tables,
    cases.a_new_provider_row_starts_with_sonnet_and_a_saved_one_keeps_its_model,      # Phase 9c, F-a
    cases.the_secrets_are_encrypted_at_the_upgrade_and_given_back_at_the_downgrade,       # N3770
], ids=lambda case: case.__name__)
def test_the_accounts_migration_on_postgres(case):
    """The accounts migration's data steps and downgrade (Phase 5b-1), on a
    fresh scratch schema - test_accounts_schema.py runs the same on SQLite."""
    from sqlalchemy import text
    schema = "accounts_migration_ci"
    with base.engine.begin() as c:
        c.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        c.execute(text(f"CREATE SCHEMA {schema}"))
    eng = create_engine(PG, connect_args={"options": f"-c search_path={schema}"})
    try:
        case(eng)
    finally:
        _drop_schema(eng, schema)


@pytest.mark.parametrize("case", mfa_cases.AT_ONCE + mfa_cases.IN_TURN + mfa_cases.SIGN_INS_AT_ONCE,
                         ids=lambda case: case.__name__)
def test_two_step_at_the_same_moment_on_postgres(case, monkeypatch):
    """Phase 6b: READ COMMITTED shows a request nothing of another's
    unfinished work - the person's row FOR UPDATE makes one person's code
    checks, set-ups and new recovery codes wait for each other
    (test_mfa.py runs the same cases on SQLite)."""
    case(monkeypatch)


def test_a_link_is_used_once_even_when_two_requests_race_on_postgres():
    """READ COMMITTED: the second UPDATE waits for the first, then re-checks
    "unused" - a read-then-write implementation would let both through."""
    import uuid
    link_cases.a_link_is_used_once_even_when_two_requests_race(
        base.engine, email=f"race-{uuid.uuid4().hex[:8]}@acme.test")


def test_the_setup_code_is_issued_by_one_starting_server_at_a_time():
    """Review DB-L10: two instances starting together both inserted the one
    setup-code row - the second start crashed on the primary key. Issuing
    waits for a transaction-scoped advisory lock."""
    import threading
    import time

    from sqlalchemy import text

    from app.accounts import setup
    from app.db import models as m
    holder = base.engine.connect()
    holder.execute(text("SELECT pg_advisory_lock(:k)"), {"k": setup.SETUP_LOCK_KEY})
    holder.commit()
    done = []

    def the_other_start():
        with base.SessionLocal() as db:
            setup.issue(db, m.SetupPurpose.first_run)
            db.commit()
        done.append(True)
    other = threading.Thread(target=the_other_start)
    other.start()
    try:
        waiting, deadline = False, time.monotonic() + 30
        while not waiting and time.monotonic() < deadline:
            time.sleep(0.2)
            with base.engine.connect() as c:
                waiting = c.execute(text("SELECT count(*) FROM pg_locks WHERE locktype = "
                                         "'advisory' AND NOT granted")).scalar() > 0
        assert waiting and not done, "issuing the setup code did not wait for the lock"
    finally:
        holder.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": setup.SETUP_LOCK_KEY})
        holder.commit()
        holder.close()
        other.join(30)
    assert done
    with base.engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM setup_codes")).scalar() == 1


@pytest.mark.usefixtures("dev_mail")                 # its sign-ins' notices: the test's own outbox (FX115)
def test_two_sign_ins_at_once_leave_exactly_one_session_on_postgres(monkeypatch):
    """Phase 6a-1: READ COMMITTED does not show one sign-in the other's
    uncommitted session - the person's row FOR UPDATE makes the second wait,
    then end the first (the partial unique index would refuse two)."""
    from sqlalchemy import text

    from app.db import models as m
    from app.tests.accounts import make_user, sign_in_at_once
    with base.SessionLocal() as db:
        tenant = m.Tenant(name="Sign in at once")
        db.add(tenant)
        db.commit()
        tid = tenant.id
    person = make_user(tid, "operator")
    assert sign_in_at_once(person, monkeypatch) == [200, 200]
    with base.engine.connect() as c:
        reasons = c.execute(text("SELECT revoked_reason FROM auth_sessions WHERE user_id = :u "
                                 "AND stage = :finished"),
                            {"u": person["id"], "finished": "active"}).scalars().all()
    assert sorted(r or "live" for r in reasons) == ["live", "signed_in_elsewhere"]


def test_two_employee_alerts_at_once_send_one_on_postgres(monkeypatch, dev_mail):
    """Phase 7a, N65: READ COMMITTED does not show one alert the other's
    uncommitted record - the organisation's row FOR UPDATE makes the second
    wait, then find the first on the record: throttled."""
    from app.tests.test_portal_security_alerts import RITA, _employees, alerts_at_once
    from app.tests.test_sign_in_watch import PORTAL_TOKEN
    with base.SessionLocal() as db:
        tenant = m.Tenant(name="Alerts at once", portal_service_token=PORTAL_TOKEN)
        db.add(tenant)
        db.commit()
        tid = tenant.id
    _employees(tid, (RITA, True))
    make_user(tid, "org_admin")
    assert alerts_at_once(tid, monkeypatch) == ["sent", "throttled"]


def test_two_tells_of_one_widening_at_once_tell_it_once_on_postgres(monkeypatch, dev_mail):
    """Phase 7b, FX1 (N422): the portal's "Allow until" wider than its entry, told twice at the same moment
    - the organisation's row FOR NO KEY UPDATE makes the second wait, then find the first's record:
    throttled, one alert."""
    from app.tests import test_portal_allowed as allowed
    from app.tests.accounts import sent_mail
    with base.SessionLocal() as db:
        tenant = m.Tenant(name="Widenings at once")
        db.add(tenant)
        db.commit()
        tid = tenant.id
    suffix = os.urandom(4).hex()                                    # the scratch database outlives a run
    other = f"boss2-{suffix}@widenings.test"
    boss = make_user(tid, "org_admin", email=f"boss-{suffix}@widenings.test")
    make_user(tid, "org_admin", email=other)
    h = allowed._signed_in(TestClient(app), boss, tid)
    assert allowed.widenings_at_once(tid, h, monkeypatch) == ["ok", "throttled"]
    with base.SessionLocal() as db:
        assert db.query(m.AuditLog).filter_by(tenant_id=tid, action="portal_sign_in_allowed").count() == 1
    assert len([x for x in sent_mail(other) if x["subject"].startswith(allowed.ALERT)]) == 1


def test_the_lookups_counts_and_answers_hold_when_many_race_on_postgres(monkeypatch):
    """Phase 7b, step 3b: on Postgres an UPDATE of a row that is not there yet
    locks nothing, so the day's first questions, its first refusals and a
    network's first answers race to INSERT - the losers update instead (the
    IntegrityError paths of lookup._reserve, _not_asked and _remember). The
    cap holds, every count is kept, and nothing is said."""
    import threading
    from datetime import date, datetime, timezone

    from sqlalchemy import delete

    from app.countries import lookup
    day, net, n = date(2031, 1, 2), "81.2.99.0/24", 12
    at = datetime(2031, 1, 2, 9, tzinfo=timezone.utc)
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_DAILY_MAX", 5)
    said = []
    monkeypatch.setattr(lookup, "_failed", lambda kind, *a, **kw: said.append(kind))
    with base.SessionLocal() as s:
        s.execute(delete(m.CountryLookupDay).where(m.CountryLookupDay.day == day))
        s.execute(delete(m.NetworkCountry).where(m.NetworkCountry.network == net))
        s.commit()
    start, taken, errors = threading.Barrier(n), [], []

    def one(i):
        try:
            start.wait(10)
            taken.append(lookup._reserve(day))
            lookup._not_asked(day)
            lookup._remember(net, "FR" if i % 2 else lookup.NO_COUNTRY, at)
        except Exception as exc:        # deliberate: the test's own report of a thread's failure
            errors.append(repr(exc))
    workers = [threading.Thread(target=one, args=(i,)) for i in range(n)]
    for w in workers:
        w.start()
    for w in workers:
        w.join(60)
    assert errors == [] and said == []
    assert taken.count(True) == 5
    with base.SessionLocal() as s:
        row = s.get(m.CountryLookupDay, day)
        assert (row.asked, row.not_asked) == (5, n)
        assert s.get(m.NetworkCountry, net).country in ("FR", None)


def test_the_late_answer_and_a_request_write_one_event_on_postgres(monkeypatch, dev_mail):
    """Phase 7b, step 4 (N207, N273): READ COMMITTED would show neither writer
    the other's uncommitted event - the person's row FOR UPDATE makes the
    second wait, then find the first's row: one event per session and network."""
    from pathlib import Path

    from app import countries
    from app.countries import parse
    from app.tests.test_country_lookup_sign_in import late_answer_and_a_request_at_once
    sample = Path(__file__).parent / "fixtures" / "delegated-sample.txt"
    monkeypatch.setattr(countries, "_table", None)
    countries.install(parse(sample.read_text(encoding="ascii").splitlines()))
    with base.SessionLocal() as db:
        tenant = m.Tenant(name="Late answers")
        db.add(tenant)
        db.flush()
        db.add(m.SignInCountries(tenant_id=tenant.id, mode=m.CountryMode.block, countries=["FR", "DE"],
                                 time_zone="Europe/Paris", second_source=True))
        db.commit()
        tid = tenant.id
    person = make_user(tid, "operator")
    make_user(tid, "org_admin")
    for _ in range(3):
        said, written = late_answer_and_a_request_at_once(person["id"])
        assert said[-1] == "callback" and written == 1        # both ran; one event


def test_the_late_answer_and_a_real_refused_request_write_one_event_on_postgres(monkeypatch, dev_mail):
    """Phase 7b, step 5 (N207): the race above with the REAL request path - a request of the session
    refused under Block by the remembered answer (its plain read, then its side write, at most
    TOUCH_WAIT_MS for the lock) and the late answer at once: the person's row FOR UPDATE inside the ONE
    writer makes the second wait, then find the first's row - one event."""
    from pathlib import Path

    from app import countries
    from app.countries import lookup, parse
    from app.tests.test_country_lookup_running import HOME_NET, late_answer_and_a_refused_request_at_once
    sample = Path(__file__).parent / "fixtures" / "delegated-sample.txt"
    monkeypatch.setattr(countries, "_table", None)
    countries.install(parse(sample.read_text(encoding="ascii").splitlines()))
    lookup.clear()
    with base.SessionLocal() as db:
        tenant = m.Tenant(name="Late answers, running sessions")
        db.add(tenant)
        db.flush()
        db.add(m.SignInCountries(tenant_id=tenant.id, mode=m.CountryMode.block, countries=["FR", "DE"],
                                 time_zone="Europe/Paris", second_source=True))
        db.merge(m.NetworkCountry(network=HOME_NET, country="US", answered_at=lookup._now()))
        db.commit()
        tid = tenant.id
    person = make_user(tid, "operator")
    make_user(tid, "org_admin")
    try:
        for _ in range(3):
            said, written = late_answer_and_a_refused_request_at_once(person["id"])
            assert said == ["callback", "outside_country"] and written == 1
    finally:
        lookup.clear()


@pytest.mark.parametrize("case", ["question", "refusal", "answer"])
def test_the_lookups_first_row_of_a_day_or_a_network_is_won_by_another_on_postgres(monkeypatch, case):
    """The race above, made certain: another session holds an uncommitted
    INSERT of the same row, the lookup's UPDATE finds nothing and its INSERT
    waits on that row; once the other commits, the INSERT fails - and the
    lookup adds to the other's row (lookup._reserve, _not_asked, _remember)."""
    import threading
    import time
    from datetime import date, datetime, timezone

    from sqlalchemy import delete, insert, select

    from app.countries import lookup
    day, net = date(2031, 1, 3), "81.2.98.0/24"
    at = datetime(2031, 1, 3, 9, tzinfo=timezone.utc)
    said, got = [], []
    monkeypatch.setattr(lookup, "_failed", lambda kind, *a, **kw: said.append(kind))
    d, n = m.CountryLookupDay.__table__, m.NetworkCountry.__table__
    with base.engine.begin() as c:
        c.execute(delete(d).where(d.c.day == day))
        c.execute(delete(n).where(n.c.network == net))
    held, call = {
        "question": (insert(d).values(day=day, asked=2, not_asked=0),
                     lambda: got.append(lookup._reserve(day))),
        "refusal": (insert(d).values(day=day, asked=2, not_asked=3), lambda: lookup._not_asked(day)),
        "answer": (insert(n).values(network=net, country="JO", answered_at=at),
                   lambda: lookup._remember(net, "FR", at)),
    }[case]
    with base.engine.connect() as other:
        tx = other.begin()
        other.execute(held)
        worker = threading.Thread(target=call)
        worker.start()
        time.sleep(1)                              # the lookup's INSERT now waits on the held row
        tx.commit()
    worker.join(30)
    assert said == []
    with base.engine.connect() as c:
        if case == "answer":
            assert c.execute(select(n.c.country).where(n.c.network == net)).scalar() == "FR"
        else:
            row = c.execute(select(d.c.asked, d.c.not_asked).where(d.c.day == day)).one()
            assert tuple(row) == ((3, 0) if case == "question" else (2, 4))
            assert got == ([True] if case == "question" else [])


def _sign_in_while_held(monkeypatch, user, change, *, wait_s=1.0):
    """`change()` (an admin's request, on its own thread) is held just after it
    ended the person's sessions - inside its transaction - while the person
    signs in; then it goes on. Returns (change status, sign-in status). Only
    revoke_all is wrapped (to hold the transaction open); both requests run
    the real code."""
    import threading
    import time

    from app.accounts import sessions
    real = sessions.revoke_all
    ended, go = threading.Event(), threading.Event()

    def held(*args, **kwargs):
        n = real(*args, **kwargs)
        ended.set()
        assert go.wait(15)
        return n
    monkeypatch.setattr(sessions, "revoke_all", held)
    out = {}
    form = {"username": user["email"], "password": user["password"]}
    first = threading.Thread(target=lambda: out.setdefault("change", change()))
    first.start()
    assert ended.wait(15)
    second = threading.Thread(target=lambda: out.setdefault("sign_in", TestClient(
        app, raise_server_exceptions=False).post("/api/v1/auth/login", data=form).status_code))
    second.start()
    time.sleep(wait_s)                       # the sign-in reaches the person's lock and waits
    go.set()
    first.join(30)
    second.join(30)
    return out["change"], out["sign_in"]


def _reasons(user):
    from sqlalchemy import text
    with base.engine.connect() as c:
        return sorted(r or "live" for r in c.execute(text(
            "SELECT revoked_reason FROM auth_sessions WHERE user_id = :u "
            "AND coalesce(revoked_reason, :none) <> :done"),      # not the completed first steps
            {"u": user["id"], "none": "", "done": "completed"}).scalars())


def test_a_role_change_racing_a_sign_in_never_deadlocks_on_postgres(monkeypatch):
    """Review FX1: revoke_all locked the person's sessions and the users row
    came only at commit, while a sign-in locks the users row and then the
    sessions - a deadlock, one of them a 500. Both now take the person's row
    first: the sign-in waits, then starts with the new role."""
    with base.SessionLocal() as db:
        tenant = m.Tenant(name="Role change race")
        db.add(tenant)
        db.commit()
        tid = tenant.id
    admin, op = make_user(tid, "org_admin"), make_user(tid, "operator")
    admin_client = TestClient(app, raise_server_exceptions=False)
    headers = {"Authorization": f"Bearer {login(admin_client, admin)}"}
    login(TestClient(app), op)                                # a session to end

    def promote():
        return admin_client.patch(f"/api/v1/tenants/{tid}/manage/users/{op['id']}", headers=headers,
                                  json={"role": "dept_viewer", "department_scope": "IT"}).status_code
    assert _sign_in_while_held(monkeypatch, op, promote) == (200, 200)
    assert _reasons(op) == ["access_changed", "live"]


def test_a_sign_in_waiting_on_a_reset_is_refused_once_the_reset_is_written_on_postgres(monkeypatch):
    """Review FX1 on Postgres: the sign-in checked the OLD password while the
    reset was still being written; it waits on the person's row, then reads
    the account again (READ COMMITTED: the reset is committed) - refused like
    a wrong password, nothing left live."""
    from app.accounts import links
    with base.SessionLocal() as db:
        tenant = m.Tenant(name="Reset race")
        db.add(tenant)
        db.commit()
        tid = tenant.id
    op = make_user(tid, "operator")
    login(TestClient(app), op)
    with base.SessionLocal() as db:
        token, _ = links.issue(db, db.get(m.User, op["id"]), m.LinkPurpose.reset, created_by="test")
        db.commit()

    def reset():
        return TestClient(app, raise_server_exceptions=False).post(
            "/api/v1/account/link/complete",
            json={"token": token, "password": "violet-harbor-ceramic-47"}).status_code
    assert _sign_in_while_held(monkeypatch, op, reset) == (200, 401)
    assert _reasons(op) == ["password_changed"]


def test_a_last_seen_time_that_cannot_be_written_leaves_the_request_working_on_postgres(monkeypatch):
    """Review FX2: the touch now runs on the request's own connection. On
    Postgres a failed statement aborts the transaction - unless it is rolled
    back, every later query of the request fails ("current transaction is
    aborted") and the request is a 500. Another connection holds the session
    row; the touch gives up after TOUCH_WAIT_MS; the request still answers."""
    from datetime import timedelta

    from sqlalchemy import text

    from app.accounts import sessions
    with base.SessionLocal() as db:
        tenant = m.Tenant(name="Touch blocked")
        db.add(tenant)
        db.commit()
        tid = tenant.id
    op = make_user(tid, "operator")
    browser = TestClient(app, raise_server_exceptions=False)
    sign_in(browser, op["email"], op["password"])
    later = datetime.now(timezone.utc) + timedelta(minutes=2)
    monkeypatch.setattr(sessions, "_now", lambda: later)
    with base.engine.connect() as holder:
        holder.execute(text("SELECT id FROM auth_sessions WHERE user_id = :u FOR UPDATE"), {"u": op["id"]})
        r = browser.get(f"/api/v1/tenants/{tid}/dashboard/summary")
        holder.rollback()
    assert r.status_code == 200, r.text


def test_simultaneous_forgot_requests_are_counted_one_after_another(dev_mail, monkeypatch):
    """Review DB-L9 on Postgres: the account row is locked FOR UPDATE first."""
    from app.api import routes_account
    from app.db import models as m
    from app.tests.accounts import forgot_at_once, make_user, slow_link_issue
    with base.SessionLocal() as db:
        tenant = m.Tenant(name="Forgot at once")
        db.add(tenant)
        db.commit()
        tid = tenant.id
    person = make_user(tid, "operator")
    slow_link_issue(monkeypatch)
    assert forgot_at_once(person["email"]) == [202] * 6
    with base.SessionLocal() as db:
        assert db.query(m.AccountLink).filter_by(
            user_id=person["id"], created_by="self-service").count() == routes_account.FORGOT_PER_HOUR


def test_two_administrators_who_invite_one_address_at_once_on_postgres(client, dev_mail, monkeypatch):
    """The lock of an invitation is on the person who asks, so another administrator's account can be written
    between this one's look and its own: the database refuses it, a 409, and the code it used is given back
    with the rest (design call N3902). On SQLite the write lock stands in between: test_invites.py."""
    from app.tests.accounts import headers_for, invited_at_once
    with base.SessionLocal() as db:
        tenant = m.Tenant(name="Invited at once")
        db.add(tenant)
        db.commit()
        tid = tenant.id
    boss, root = headers_for(client, tid), headers_for(client, None, "super_admin")
    answers = invited_at_once(tid, [(boss, f"ann@{tid[:8]}.test"), (root, f"Ann@{tid[:8]}.test")],
                              monkeypatch)
    assert sorted(status for status, _ in answers) == [201, 409]
    [(headers, code)] = [(who, code) for who, (status, code) in zip((boss, root), answers, strict=True)
                         if status == 409]
    r = client.post(f"/api/v1/tenants/{tid}/manage/users", headers=headers,
                    json={"email": f"bea@{tid[:8]}.test", "role": "operator", "code": code})
    assert r.status_code == 201, r.text


def test_a_wrong_code_counts_on_postgres_when_its_row_is_refused(client, dev_mail, monkeypatch):
    """A statement Postgres refuses ends the whole transaction, or no more than the savepoint it is in: the
    refused try's own row must not take the counted miss with it (design call N3907)."""
    from app.api import two_step
    from app.tests.accounts import headers_for
    with base.SessionLocal() as db:
        tenant = m.Tenant(name="No row for the miss")
        db.add(tenant)
        db.commit()
        tid = tenant.id
    boss, real = headers_for(client, tid), two_step.record
    monkeypatch.setattr(two_step, "record",                      # too long for its column
                        lambda db, user, action, **detail: real(db, user, action * 20, **detail))
    answers = [client.post(f"/api/v1/tenants/{tid}/manage/service-tokens", headers=boss, json={
        "name": "nightly", "scopes": ["events:write"], "code": "not a code"}).status_code for _ in range(10)]
    assert answers == [403] * 9 + [429]


# --- Phase 5d: re-keying stored secrets on Postgres ---------------------------
def test_reencrypting_reads_the_secret_columns_through_the_inspector_on_postgres(monkeypatch):
    """The columns come from the database itself (sa.inspect), so an older
    database is re-keyed too; checked with the new key alone. Rolled back."""
    import uuid

    from cryptography.fernet import Fernet
    from sqlalchemy import text

    from app import crypto
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", f"{old},{settings.ENCRYPTION_KEY}")
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", new)
    tid = str(uuid.uuid4())
    with base.engine.connect() as c:
        tx = c.begin()
        try:
            c.execute(text("INSERT INTO tenants (id, name, created_at, gophish_api_key) "
                           "VALUES (:id, :id, now(), :k)"),
                      {"id": tid, "k": Fernet(old.encode()).encrypt(b"gp").decode()})
            assert f"tenants.gophish_api_key (id {tid})" in crypto.unreadable(c)   # old key: not alone
            assert crypto.reencrypt_all(c) >= 1
            assert crypto.unreadable(c) == []
            stored = c.execute(text("SELECT gophish_api_key FROM tenants WHERE id = :id"),
                               {"id": tid}).scalar()
            assert Fernet(new.encode()).decrypt(stored.encode()) == b"gp"
        finally:
            tx.rollback()


def test_the_rotation_script_takes_no_copy_of_postgres_and_changes_nothing_on_failure(
        monkeypatch, capsys):
    """--backup copies only a SQLite file - on Postgres it says so; a secret
    the re-encryption left under the old key is caught by the check with the
    new key alone, inside the same transaction - nothing changes."""
    import importlib.util
    import uuid
    from pathlib import Path

    from cryptography.fernet import Fernet
    from sqlalchemy import text
    script_path = Path(__file__).resolve().parents[2] / "scripts" / "rotate_encryption_key.py"
    spec = importlib.util.spec_from_file_location("rotate_on_postgres", script_path)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    monkeypatch.setattr(script, "engine", base.engine)
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", settings.ENCRYPTION_KEY)
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", Fernet.generate_key().decode())
    tid, old = str(uuid.uuid4()), settings.ENCRYPTION_OLD_KEYS
    left_behind = Fernet(old.encode()).encrypt(b"wh").decode()
    with base.engine.begin() as c:
        c.execute(text("INSERT INTO tenants (id, name, created_at, webhook_secret) "
                       "VALUES (:id, :id, now(), :k)"), {"id": tid, "k": left_behind})
    real = script.reencrypt_all

    def misses_one(conn):
        n = real(conn)
        conn.execute(text("UPDATE tenants SET webhook_secret = :k WHERE id = :id"),
                     {"k": left_behind, "id": tid})
        return n
    monkeypatch.setattr(script, "reencrypt_all", misses_one)
    try:
        with base.engine.connect() as c:
            before = c.execute(text("SELECT id, webhook_secret, gophish_api_key FROM tenants "
                                    "ORDER BY id")).all()
        assert script.main(["--backup"]) == 1
        said = capsys.readouterr()
        assert "no copy taken" in said.out and "would not open with ENCRYPTION_KEY alone" in said.err
        assert f"tenants.webhook_secret (id {tid})" in said.err
        with base.engine.connect() as c:
            assert c.execute(text("SELECT id, webhook_secret, gophish_api_key FROM tenants "
                                  "ORDER BY id")).all() == before
    finally:
        with base.engine.begin() as c:
            c.execute(text("DELETE FROM tenants WHERE id = :id"), {"id": tid})


@pytest.mark.usefixtures("dev_mail")                 # the summary's emails: the test's own outbox (FX115)
@pytest.mark.parametrize("case", claim_cases.CASES, ids=lambda case: case.__name__)
def test_the_upkeeps_claims_on_postgres(case):
    """Review DB6 / PY4 (FX12): two processes claiming the same delayed emails
    or summary entries at once - the second waits for the first one's row
    locks, then READ COMMITTED's re-check finds nothing left; every claim
    takes its rows in the order of their ids."""
    case()


def test_the_one_active_session_rule_is_the_same_built_or_migrated_on_postgres():
    """Review FX24: `alembic check` ignores a partial index's WHERE - the one
    active session per person and app the migration made must be the rule the
    models describe (create_all), on Postgres too (test_accounts_schema.py
    checks SQLite)."""
    from sqlalchemy import text

    from app.db.base import Base
    schema = "fx24_built_ci"
    with base.engine.begin() as c:
        c.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        c.execute(text(f"CREATE SCHEMA {schema}"))
    built = create_engine(PG, connect_args={"options": f"-c search_path={schema}"})
    try:
        Base.metadata.create_all(built)

        def rule(where):
            with base.engine.connect() as c:
                found = c.execute(text(
                    "SELECT indexdef FROM pg_indexes WHERE schemaname = " + where
                    + " AND indexname = 'uq_auth_sessions_one_active'")).scalar()
            return found.replace(f"{schema}.", "").replace(" public.", " ")
        migrated, made = rule("current_schema()"), rule(f"'{schema}'")
        assert made == migrated
        assert "UNIQUE" in migrated and "WHERE" in migrated
        assert "'active'" in migrated and "revoked_at IS NULL" in migrated
    finally:
        _drop_schema(built, schema)


# --- FX34: the upkeep's database errors, as Postgres raises them -------------------------------------
def _tenant_row(name):
    with base.SessionLocal() as s:
        row = m.Tenant(name=name)
        s.add(row)
        s.commit()
        return row.id


def _drop_tenant(tid):
    from sqlalchemy import text
    with base.engine.begin() as c:
        c.execute(text("DELETE FROM tenants WHERE id = :id"), {"id": tid})


def _lock_not_available(tid):
    """55P03: the row is held by another connection, and NOWAIT will not wait."""
    from sqlalchemy import text

    def run(now):
        with base.engine.connect() as holder:
            holder.execute(text("SELECT id FROM tenants WHERE id = :id FOR UPDATE"), {"id": tid})
            with base.SessionLocal() as db:
                db.execute(text("SELECT id FROM tenants WHERE id = :id FOR UPDATE NOWAIT"), {"id": tid})
    return run


def _serialization_failure(tid):
    """40001: a REPEATABLE READ transaction updates a row another one changed since it began."""
    from sqlalchemy import text

    def run(now):
        with base.engine.connect() as a:
            a = a.execution_options(isolation_level="REPEATABLE READ")
            a.execute(text("SELECT name FROM tenants WHERE id = :id"), {"id": tid})
            with base.engine.begin() as b:
                b.execute(text("UPDATE tenants SET name = 'fx34 b' WHERE id = :id"), {"id": tid})
            a.execute(text("UPDATE tenants SET name = 'fx34 a' WHERE id = :id"), {"id": tid})
    return run


def _query_canceled(tid):
    """57014: the statement ran past its time limit - not busy."""
    from sqlalchemy import text

    def run(now):
        with base.SessionLocal() as db:
            db.execute(text("SET LOCAL statement_timeout = 50"))
            db.execute(text("SELECT pg_sleep(2) WHERE 1 = :one"), {"one": 1})
    return run


def _no_connection(tid):
    """A server that does not answer: the driver's OperationalError has no SQLSTATE - not busy."""
    def run(now):
        closed = create_engine(make_url(PG).set(port=1), connect_args={"connect_timeout": 3})
        try:
            with closed.connect():
                pass
        finally:
            closed.dispose()
    return run


def _read_only_transaction(tid):
    """25006: a write in a READ ONLY transaction - an InternalError, no OperationalError (RS1)."""
    from sqlalchemy import text

    def run(now):
        with base.SessionLocal() as db:
            db.execute(text("SET TRANSACTION READ ONLY"))
            db.execute(text("UPDATE tenants SET name = :name WHERE id = :id"), {"name": "rs1", "id": tid})
    return run


def _same_id(tid):
    """23505: a second tenant with the first one's id - an IntegrityError (RS1)."""
    def run(now):
        with base.SessionLocal() as db:
            db.add(m.Tenant(id=tid, name="rs1 twin"))
            db.commit()
    return run


@pytest.mark.parametrize(("make", "busy", "name"), [
    (_lock_not_available, True, "LockNotAvailable 55P03"),
    (_serialization_failure, True, "SerializationFailure 40001"),
    (_query_canceled, False, "QueryCanceled 57014"),
    (_no_connection, False, "OperationalError"),
    (_read_only_transaction, False, "ReadOnlySqlTransaction 25006"),
], ids=["55P03", "40001", "57014", "no connection", "25006"])
def test_the_upkeep_names_a_postgres_error_and_calls_it_busy_only_when_it_is(monkeypatch, make, busy, name):
    """Review SF3's twin (FX34, N132): a busy database (SQLSTATE class 40, 55P03)
    is a warning at every run; another error is ONE error line naming it -
    the driver's class and SQLSTATE - never with the statement or its
    parameters."""
    from app.accounts import upkeep, wrong_passwords
    from app.tests.test_upkeep_failure_names import _Heard
    heard = _Heard()
    monkeypatch.setattr(upkeep, "log", heard)
    monkeypatch.setattr(upkeep, "_failures", {})
    monkeypatch.setattr(wrong_passwords, "write", lambda now: 0)
    monkeypatch.setattr(upkeep, "cleanup", lambda now: {})
    monkeypatch.setattr(upkeep, "summarise", lambda now: 0)
    tid = _tenant_row("fx34 tenant")
    try:
        monkeypatch.setattr(upkeep, "deliver", make(tid))
        t0 = datetime(2026, 11, 10, 9, 0, tzinfo=timezone.utc)
        job = upkeep.Job(started=t0)
        for minutes in (0, 5, 10):
            job.run_once(t0 + timedelta(minutes=minutes))
    finally:
        _drop_tenant(tid)
    lines = heard.having("delayed sign-in emails")
    if busy:
        assert [level for level, _, _ in lines] == ["WARNING"] * 3
        assert all(f"the database was busy ({name})" in line for _, line, _ in lines)
    else:
        assert len(lines) == 1
        [(level, line, _)] = lines
        assert level == "ERROR" and f"delayed sign-in emails failed ({name})" in line
    for _, line, exc_info in heard.records:
        assert "SELECT" not in line and "UPDATE" not in line and "tenants" not in line and exc_info is None


def test_another_postgres_error_of_the_step_is_news_at_once(monkeypatch):
    """RS1: keyed by the step AND the name - a read-only transaction twice, then a
    unique violation: two ERROR lines, neither with the statement or a traceback."""
    from app.accounts import upkeep, wrong_passwords
    from app.tests.test_upkeep_failure_names import _Heard
    heard = _Heard()
    monkeypatch.setattr(upkeep, "log", heard)
    monkeypatch.setattr(upkeep, "_failures", {})
    monkeypatch.setattr(wrong_passwords, "write", lambda now: 0)
    monkeypatch.setattr(upkeep, "cleanup", lambda now: {})
    monkeypatch.setattr(upkeep, "summarise", lambda now: 0)
    tid = _tenant_row("rs1 tenant")
    try:
        runs = iter([_read_only_transaction(tid), _read_only_transaction(tid), _same_id(tid)])
        monkeypatch.setattr(upkeep, "deliver", lambda now: next(runs)(now))
        t0 = datetime(2026, 11, 11, 9, 0, tzinfo=timezone.utc)
        job = upkeep.Job(started=t0)
        for minutes in (0, 5, 10):
            job.run_once(t0 + timedelta(minutes=minutes))
    finally:
        _drop_tenant(tid)
    lines = heard.having("delayed sign-in emails")
    assert [level for level, _, _ in lines] == ["ERROR", "ERROR"]
    assert "failed (ReadOnlySqlTransaction 25006)" in lines[0][1]
    assert "failed (UniqueViolation 23505)" in lines[1][1]
    for _, line, exc_info in heard.records:
        assert "INSERT" not in line and "UPDATE" not in line and "tenants" not in line and exc_info is None


# --- B1b (N653): the -wal's checkpoint is SQLite's - on Postgres nothing is asked ------------------------
def test_the_upkeeps_wal_checkpoint_asks_nothing_of_postgres(monkeypatch):
    """The job's last step on Postgres: no connection taken, no statement sent, nothing said - alone, and in a
    run whose other steps are stubs."""
    from sqlalchemy import event

    from app.accounts import upkeep, wrong_passwords
    from app.countries import refresh as country_data
    from app.tests.test_upkeep_failure_names import _Heard
    heard = _Heard()
    monkeypatch.setattr(upkeep, "log", heard)
    monkeypatch.setattr(upkeep, "_failures", {})
    monkeypatch.setattr(wrong_passwords, "write", lambda now: 0)
    monkeypatch.setattr(country_data, "upkeep_step", lambda now: False)
    for name, done in (("deliver", 0), ("cleanup", {}), ("summarise", 0)):
        monkeypatch.setattr(upkeep, name, lambda now, done=done: done)
    sent, taken = [], []

    def _sent(conn, cursor, statement, *args):
        sent.append(statement)

    def _taken(*args):
        taken.append(1)
    event.listen(base.engine, "before_cursor_execute", _sent)
    event.listen(base.engine, "checkout", _taken)
    try:
        t0 = datetime(2026, 11, 28, 9, 0, tzinfo=timezone.utc)
        assert upkeep.checkpoint(t0) is None
        upkeep.Job(started=t0).run_once(t0)
    finally:
        event.remove(base.engine, "before_cursor_execute", _sent)
        event.remove(base.engine, "checkout", _taken)
    assert (sent, taken, heard.records) == ([], [], [])


# --- FX33: a sign-in renewing a device the 90-day cleanup deletes at that moment ----------------------
def _idle_device(user_id, now):
    """A console device idle for 91 days: (its id, its cookie)."""
    from app.accounts import devices
    value = devices.new_value()
    with base.SessionLocal() as s:
        row = m.Device(user_id=user_id, app=m.SessionApp.console, cookie_hash=devices.hash_value(value),
                       ua_family="Chrome on Windows", first_seen_at=now - timedelta(days=200),
                       last_seen_at=now - timedelta(days=91))
        s.add(row)
        s.commit()
        return row.id, value


def _cleanup_delete(device_id, now) -> int:
    """The 90-day cleanup's DELETE of that device, as its batch runs it (its own transaction)."""
    from app.accounts import upkeep
    return upkeep._delete_batch(m.Device, [device_id], m.Device.last_seen_at < now - upkeep.KEEP)


def _device(device_id):
    with base.SessionLocal() as s:
        return s.get(m.Device, device_id)


def test_a_sign_in_holding_its_device_keeps_it_from_the_cleanup_on_postgres():
    """Review DB3's other case (FX33, N133): remember() read the device without a row lock;
    the cleanup's DELETE - the device still 90 days idle - committed before the sign-in's
    flush, whose UPDATE met 0 rows: StaleDataError, the sign-in answered 500. Now the
    sign-in reads its device FOR UPDATE: the DELETE waits, re-checks the age and keeps it."""
    import threading

    from sqlalchemy import event

    from app.accounts import devices
    from app.tests.accounts import make_user
    now = datetime.now(timezone.utc)
    user = make_user(_org_id(), "operator")
    device_id, value = _idle_device(user["id"], now)
    seen = {}

    def cleanup_meanwhile(session, *_args):                 # after remember's read, before its flush
        if "worker" in seen:
            return
        seen["worker"] = threading.Thread(target=lambda: seen.update(deleted=_cleanup_delete(device_id, now)))
        seen["worker"].start()
        seen["worker"].join(1.5)
        seen["waiting"] = seen["worker"].is_alive()
    with base.SessionLocal() as db:
        event.listen(db, "before_flush", cleanup_meanwhile)
        row, new = devices.remember(db, user["id"], m.SessionApp.console, value, family="Chrome on Windows",
                                    network="198.51.100.0/24", now=now)
        db.commit()
    seen["worker"].join(10)
    assert seen["waiting"] is True                           # the DELETE waited for the sign-in's lock ...
    assert seen["deleted"] == 0                              # ... then re-checked the age: kept
    assert (row.id, new) == (device_id, False)
    assert _device(device_id).last_seen_at == now


def test_a_device_the_cleanup_holds_first_is_added_as_new_on_postgres():
    """The other order: the cleanup's DELETE holds the row first - the sign-in's read waits,
    finds no row and adds the device as new (idle for 90 days: forgotten, rightly)."""
    import threading

    from sqlalchemy import text

    from app.accounts import devices
    from app.tests.accounts import make_user
    now = datetime.now(timezone.utc)
    user = make_user(_org_id(), "operator")
    device_id, value = _idle_device(user["id"], now)
    done = {}

    def sign_in():
        try:
            with base.SessionLocal() as db:
                row, new = devices.remember(db, user["id"], m.SessionApp.console, value,
                                            family="Chrome on Windows", network="198.51.100.0/24", now=now)
                db.commit()
                done["result"] = (row.id, new)
        except Exception as exc:          # what the old code raised: StaleDataError
            done["result"] = exc
    with base.engine.connect() as cleanup:                   # the cleanup's DELETE, not committed yet
        assert cleanup.execute(text("DELETE FROM devices WHERE id = :id AND last_seen_at < :cutoff"),
                               {"id": device_id, "cutoff": now - timedelta(days=90)}).rowcount == 1
        worker = threading.Thread(target=sign_in)
        worker.start()
        worker.join(1.5)
        waiting = worker.is_alive()
        cleanup.commit()
    worker.join(10)
    result = done["result"]
    assert not isinstance(result, Exception), result
    assert waiting is True                                   # the sign-in's read waited for the DELETE
    assert result[0] != device_id and result[1] is True      # a new device
    assert _device(device_id) is None and _device(result[0]).last_seen_at == now


def _org_id():
    return _tenant_row("fx33 organisation")


def test_a_cleanup_that_rolls_back_leaves_the_device_to_the_sign_in_on_postgres():
    """The cleanup's DELETE holds the row, then rolls back (its batch failed): the sign-in's
    read waited for it and renews the device it finds - not a second row for one cookie."""
    import threading

    from sqlalchemy import text

    from app.accounts import devices
    from app.tests.accounts import make_user
    now = datetime.now(timezone.utc)
    user = make_user(_org_id(), "operator")
    device_id, value = _idle_device(user["id"], now)
    done = {}

    def sign_in():
        try:
            with base.SessionLocal() as db:
                row, new = devices.remember(db, user["id"], m.SessionApp.console, value,
                                            family="Chrome on Windows", network="198.51.100.0/24", now=now)
                db.commit()
                done["result"] = (row.id, new)
        except Exception as exc:          # a second row for the cookie: IntegrityError
            done["result"] = exc
    with base.engine.connect() as cleanup:
        assert cleanup.execute(text("DELETE FROM devices WHERE id = :id"), {"id": device_id}).rowcount == 1
        worker = threading.Thread(target=sign_in)
        worker.start()
        worker.join(1.5)
        waiting = worker.is_alive()
        cleanup.rollback()
    worker.join(10)
    assert done["result"] == (device_id, False) and waiting is True
    assert _device(device_id).last_seen_at == now


def test_an_allowance_shows_on_its_entry_and_is_removed_once_on_postgres(client, dev_mail):    # FX115
    """Phase 7b step 6 item 2 (N335-N337) on Postgres: the list's `allowed` state and each entry's active
    allowances, Remove's one-winner UPDATE, and the cleanup keeping an entry while an allowance on it
    is active - its condition read as a SELECT (the shared database's other rows are not deleted)."""
    from sqlalchemy import select

    from app.accounts import sign_in_watch, upkeep
    now = datetime.now(timezone.utc)
    tid = _tenant_row("allowance organisation")
    boss, amy = make_user(tid, "org_admin"), make_user(tid, "operator")
    with base.SessionLocal() as s:
        entry = sign_in_watch._event(s, amy["id"], m.SessionApp.console, m.SignInEventKind.blocked_country,
                                     session_id=None, family=None, network="198.51.100.0/24",
                                     now=now - timedelta(days=91),
                                     detail={"country": "US", "outside": ["US"]}, listed=True)
        s.flush()
        allowance = m.SignInAllowance(user_id=amy["id"], scope=m.AllowanceScope.listed, countries=["US"],
                                      until=now + timedelta(days=3), granted_by="someone", created_at=now,
                                      event_id=entry.id)
        s.add(allowance)
        s.commit()
        entry_id, allowance_id = entry.id, allowance.id
    auth = {"Authorization": f"Bearer {login(client, boss)}"}
    [listed] = client.get("/api/v1/review", params={"state": "allowed"}, headers=auth).json()["entries"]
    assert (listed["id"], [a["id"] for a in listed["allowances"]]) == (entry_id, [allowance_id])
    assert listed["allowances"][0]["countries"] == ["US"]
    events = next(old for name, _, old in upkeep._old(now) if name == "events")
    e = m.SignInEvent

    def old_enough():
        with base.SessionLocal() as s:
            return s.execute(select(e.id).where(e.id == entry_id, events)).scalars().all()
    assert old_enough() == []                                   # kept: its allowance is active
    assert client.post(f"/api/v1/review/allowances/{allowance_id}/remove", headers=auth).status_code == 200
    assert client.post(f"/api/v1/review/allowances/{allowance_id}/remove", headers=auth).status_code == 404
    events = next(old for name, _, old in upkeep._old(now) if name == "events")
    assert old_enough() == [entry_id]                           # ... and no longer once it is removed
    assert client.get("/api/v1/review", params={"state": "allowed"}, headers=auth).json()["entries"] == []


# --- FX30: "Allow until" given on an entry the 90-day cleanup deletes at that moment ------------------
from app.tests import allow_until_cleanup_cases  # noqa: E402


@pytest.mark.parametrize("case", allow_until_cleanup_cases.POSTGRES_CASES, ids=lambda case: case.__name__)
def test_allow_until_and_the_cleanup_at_once_on_postgres(case, dev_mail):
    """The database review's DQ1 (FX30): never an active allowance on no entry, never a
    500 - whichever of the two holds the entry first; and the cleanup holds a batch in the
    order of its ids (allow_until_cleanup_cases)."""
    case()


# --- FX112: "Allow until" given on an entry while the person's account is deleted --------------------
from app.tests import allow_until_deletion_cases  # noqa: E402


@pytest.mark.parametrize("case", allow_until_deletion_cases.CASES, ids=lambda case: case.__name__)
def test_allow_until_and_the_deletion_at_once_on_postgres(case, dev_mail):
    """The re-review's RB2-3 (FX112, N633): the giver takes the person's row (FOR KEY SHARE) before
    the entry - the order the deletion of the account takes them in - so the two never deadlock: the
    deletion waits for the giver, or the giver for the deletion and answers 404
    (allow_until_deletion_cases)."""
    case()


# --- N635: two administrators allow each other's stopped sign-ins at once (a residual, pinned) -----------
def test_two_administrators_who_allow_each_other_at_once_on_postgres(dev_mail):
    """The manager's N635 (found checking FX112, accepted as a residual): two administrators press "Allow
    until" on EACH OTHER's stopped sign-in at the same moment. Each takes its own row first (lock_person - a
    step-up counts there), then the other's (FX112): Postgres finds a deadlock and aborts one of the two. That
    is inside short_wait: the one aborted is told the server is busy (503, Retry-After) and nothing of its try
    is kept - never a 500; the other's allowance stands. A is paused right after its own row lock until B
    waits for it. The real route on two connections."""
    import threading

    from sqlalchemy import event, select

    from app.api import two_step
    from app.mail import mailer
    from app.tests.allow_until_cleanup_cases import _allow, _blocked_entry, _organisation, _waits
    from app.tests.allow_until_deletion_cases import _answer, _said, _status
    own_row = "SELECT USERS.ID FROM USERS WHERE USERS.ID ="          # lock_person: ... FOR UPDATE
    now = datetime.now(timezone.utc)
    tid = _organisation()
    giver = {"a": make_user(tid, "org_admin"), "b": make_user(tid, "org_admin")}
    entry = {who: _blocked_entry(giver[who]["id"], now, reviewed=False) for who in "ab"}
    tried = {"a": "b", "b": "a"}                                     # A allows B's entry, B allows A's
    browser = {who: TestClient(app) for who in "ab"}
    auth = {who: {"Authorization": f"Bearer {login(browser[who], giver[who])}"} for who in "ab"}
    seen: dict = {}

    def give(who):
        return _answer(lambda: _allow(browser[who], auth[who], entry[tried[who]], now))

    def b_meanwhile(conn, cursor, statement, parameters, context, executemany):
        said = _said(statement)
        if "worker" in seen or not (said.startswith(own_row) and said.endswith("FOR UPDATE")):
            return                                                   # ... A has just locked its own row
        seen["worker"] = threading.Thread(target=lambda: seen.update(b=give("b")))
        seen["worker"].start()
        seen["waited"] = _waits(seen["worker"], threading.Event())
    event.listen(base.engine, "after_cursor_execute", b_meanwhile)
    try:
        seen["a"] = give("a")
    finally:
        event.remove(base.engine, "after_cursor_execute", b_meanwhile)
    assert "worker" in seen, repr(seen["a"])
    seen["worker"].join(30)
    mailer.wait_until_sent()
    said = {who: _status(seen[who]) for who in "ab"}
    assert sorted(said.values(), key=str) == [200, 503], f"(A, B) = {said}"      # never a 500
    assert seen["waited"] is True, "B did not come while A held its own row"
    busy = next(who for who in "ab" if said[who] == 503)
    went = tried[busy]
    assert (seen[busy].json()["detail"], seen[busy].headers.get("Retry-After")) == (two_step.BUSY, "5")
    al, log = m.SignInAllowance, m.AuditLog
    with base.SessionLocal() as db:                                  # of the refused try nothing is kept
        kept = {who: db.execute(select(al.id).where(al.user_id == giver[tried[who]]["id"])).all()
                for who in "ab"}
        reviewed = {who: db.get(m.SignInEvent, entry[tried[who]]).reviewed_by for who in "ab"}
        recorded = [actor for (actor,) in db.execute(select(log.actor).where(
            log.tenant_id == tid, log.action == "sign_in_allowed")).all()]
    assert (len(kept[went]), kept[busy]) == (1, []), kept
    assert (reviewed[went], reviewed[busy]) == (giver[went]["email"], None), reviewed
    assert recorded == [giver[went]["email"]], recorded


def test_two_portal_summaries_at_once_send_one_on_postgres(monkeypatch, dev_mail):
    """Phase 7b, N200 (step 10): READ COMMITTED does not show one summary the
    other's uncommitted record of the day - the organisation's lock makes the
    second wait, then find the first on the record: throttled."""
    from app.tests.test_portal_review_summary import summaries_at_once
    from app.tests.test_sign_in_watch import PORTAL_TOKEN
    with base.SessionLocal() as db:
        tenant = m.Tenant(name="Summaries at once", portal_service_token=PORTAL_TOKEN)
        db.add(tenant)
        db.commit()
        tid = tenant.id
    make_user(tid, "org_admin")
    assert summaries_at_once(tid, monkeypatch) == ["sent", "throttled"]


def test_a_day_another_process_began_between_the_lookups_two_statements_is_taken_on_postgres(monkeypatch):
    """FX24 (the database review's D1, N442): another process begins the day between _reserve's UPDATE (no
    row yet) and its read - READ COMMITTED shows that read the new row, below the cap: a place is taken in
    it, not "the cap is reached" (which would turn this process's lookup off until the UTC day ends)."""
    from datetime import date

    from sqlalchemy import delete, event, insert, select

    from app.countries import lookup
    day, d = date(2031, 2, 3), m.CountryLookupDay.__table__
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_DAILY_MAX", 10)
    with base.engine.begin() as c:
        c.execute(delete(d).where(d.c.day == day))                 # the scratch database outlives a run
    other, begun = base.engine.connect(), []

    def between(conn, cursor, statement, params, context, executemany):
        if (not begun and cursor.rowcount == 0
                and " ".join(statement.split()).upper().startswith("UPDATE COUNTRY_LOOKUP_DAYS SET ASKED")):
            begun.append(True)                                      # the other process begins the day now
            other.execute(insert(d).values(day=day, asked=1, not_asked=0))
            other.commit()
    event.listen(base.engine, "after_cursor_execute", between)
    try:
        taken = lookup._reserve(day)
    finally:
        event.remove(base.engine, "after_cursor_execute", between)
        other.close()
    with base.engine.connect() as c:
        row = tuple(c.execute(select(d.c.asked, d.c.not_asked).where(d.c.day == day)).one())
    assert (begun, taken, row) == ([True], True, (2, 0))


def test_the_setting_save_lets_the_organisations_other_writes_go_on_postgres(monkeypatch, dev_mail):
    """D6 (N447): the setting's save holds the organisation's row as lock_roster does - FOR NO KEY UPDATE
    (review DB2) - so an insert that checks a foreign key to it (an audit row here) goes in while the save
    holds it; before, the save's FOR UPDATE made every such insert wait until its commit."""
    import uuid

    from sqlalchemy import text
    from sqlalchemy.exc import OperationalError

    from app import countries
    from app.api import two_step
    from app.countries import parse
    from app.tests import test_sign_in_countries as page
    monkeypatch.setattr(countries, "_table", None)
    countries.install(parse(page.SAMPLE.read_text(encoding="ascii").splitlines()))
    tid = _tenant_row(f"FX29 {uuid.uuid4().hex[:8]}")
    boss = make_user(tid, "org_admin")
    real, seen = two_step.step_up, []

    def during(db, *a, **kw):                          # inside the save: the organisation's lock held
        other = base.SessionLocal()
        try:
            other.execute(text("SET LOCAL lock_timeout = '1000ms'"))
            other.add(m.AuditLog(tenant_id=tid, actor="fx29", action="fx29_probe"))
            other.flush()
            seen.append("went in")
        except OperationalError as exc:
            seen.append(type(exc.orig).__name__)
        finally:
            other.rollback()
            other.close()
        return real(db, *a, **kw)
    monkeypatch.setattr(two_step, "step_up", during)
    r = page.Browser(boss, page.FR).put(tid, mode="alert", countries=["FR"], time_zone="Europe/Paris")
    assert r.status_code == 200, r.text
    assert seen == ["went in"]


def test_two_summaries_at_once_say_an_organisations_lines_once_on_postgres(monkeypatch, dev_mail):
    """Chat 44's note O4 (FX14): READ COMMITTED does not show one daily summary the other's uncommitted record
    of an organisation's lines - the organisation's lock (lock_roster, in _claim_lines) makes the second wait,
    then find the first's record: the lines are said once. Each run waits a moment after its claim, inside the
    lock, so the other reaches it while it is held."""
    import time
    import uuid
    from concurrent.futures import ThreadPoolExecutor

    from sqlalchemy import select

    from app import countries
    from app.accounts import upkeep
    with base.SessionLocal() as db:
        tenant = m.Tenant(name=f"FX14 {uuid.uuid4().hex[:8]}")
        db.add(tenant)
        db.flush()
        db.add(m.SignInCountries(tenant_id=tenant.id, mode=m.CountryMode.alert, countries=["FR"],
                                 time_zone="Europe/Paris"))
        db.commit()
        tid = tenant.id
    make_user(tid, "org_admin")
    monkeypatch.setattr(countries, "_table", None)            # no country data: the organisation has a line
    real = upkeep._organisation_admins

    def slow(db, tenant_id):
        found = real(db, tenant_id)
        if tenant_id == tid:
            time.sleep(0.4)
        return found
    monkeypatch.setattr(upkeep, "_organisation_admins", slow)
    now = datetime.now(timezone.utc)
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: upkeep.summarise(now), range(2)))
    a = m.AuditLog
    with base.SessionLocal() as db:
        records = db.execute(select(a.id).where(a.tenant_id == tid, a.action == upkeep.COUNTRY_CLAIM)).all()
    assert len(records) == 1


def test_the_summary_lets_an_organisation_go_before_it_claims_the_entries_on_postgres(monkeypatch, dev_mail):
    """The database review's Q2 (FX11 + DQ2, N519): each organisation's lines are claimed in a short
    transaction of its own - while the summary claims the entries, the organisation's row is free: another
    writer takes its lock at once (before: the summary held every such lock until its one commit, and the
    other waited past its 1 s limit)."""
    import uuid

    from sqlalchemy import text
    from sqlalchemy.exc import OperationalError

    from app import countries
    from app.accounts import upkeep
    with base.SessionLocal() as db:
        tenant = m.Tenant(name=f"DQ2 {uuid.uuid4().hex[:8]}")
        db.add(tenant)
        db.flush()
        db.add(m.SignInCountries(tenant_id=tenant.id, mode=m.CountryMode.alert, countries=["FR"],
                                 time_zone="Europe/Paris"))
        db.commit()
        tid = tenant.id
    make_user(tid, "org_admin")
    monkeypatch.setattr(countries, "_table", None)            # no country data: the organisation has a line
    real, seen = upkeep._claim_for_summary, []

    def claim(db, now):                                       # the entries' claim: is the organisation free?
        other = base.SessionLocal()
        try:
            other.execute(text("SET LOCAL lock_timeout = '1000ms'"))
            other.execute(text("SELECT id FROM tenants WHERE id = :t FOR NO KEY UPDATE"), {"t": tid})
            seen.append("free")
        except OperationalError as exc:
            seen.append(type(exc.orig).__name__)
        finally:
            other.rollback()
            other.close()
        return real(db, now)
    monkeypatch.setattr(upkeep, "_claim_for_summary", claim)
    upkeep.summarise(datetime.now(timezone.utc))
    assert seen == ["free"]


def test_the_summarys_organisation_lock_lets_its_other_inserts_go_on_postgres(monkeypatch, dev_mail):
    """FX60 (N520): the summary locks an organisation by its id alone - FOR NO KEY UPDATE, as lock_roster does
    (review DB2), so an insert that checks a foreign key to it (an audit row here) goes in while the summary
    holds it; the stronger FOR UPDATE would make it wait."""
    import uuid

    from sqlalchemy import text
    from sqlalchemy.exc import OperationalError

    from app import countries
    from app.accounts import upkeep
    with base.SessionLocal() as db:
        tenant = m.Tenant(name=f"FX60 {uuid.uuid4().hex[:8]}")
        db.add(tenant)
        db.flush()
        db.add(m.SignInCountries(tenant_id=tenant.id, mode=m.CountryMode.alert, countries=["FR"],
                                 time_zone="Europe/Paris"))
        db.commit()
        tid = tenant.id
    make_user(tid, "org_admin")
    monkeypatch.setattr(countries, "_table", None)            # no country data: the organisation has a line
    real, seen = upkeep._organisation_admins, []

    def inside(db, tenant_id):                                # inside the organisation's lock
        if tenant_id == tid:
            other = base.SessionLocal()
            try:
                other.execute(text("SET LOCAL lock_timeout = '1000ms'"))
                other.add(m.AuditLog(tenant_id=tid, actor="fx60", action="fx60_probe"))
                other.flush()
                seen.append("went in")
            except OperationalError as exc:
                seen.append(type(exc.orig).__name__)
            finally:
                other.rollback()
                other.close()
        return real(db, tenant_id)
    monkeypatch.setattr(upkeep, "_organisation_admins", inside)
    upkeep.summarise(datetime.now(timezone.utc))
    assert seen == ["went in"]


def test_the_query_that_finds_a_kept_nul_finds_it_and_nothing_else():
    """Review S56c-3: the query SECURITY.md gives for Postgres, as written (kept_nul_queries.py), on a
    json column holding the escape \\u0000 as a row kept before the guard could - Postgres's driver
    never stored a NUL in a text column, so only a json column can hold one: found in a value, a key
    and after a backslash of the value's own; never the six characters \\u0000 as text. The rows go at
    the end - a json column with the escape fails every ->> read of it."""
    import uuid

    from sqlalchemy import text

    from app.tests import kept_nul_queries as kept
    action = "kept_nul_" + uuid.uuid4().hex[:12]
    with base.SessionLocal() as s:
        ids = kept.audit_rows(s, action)
    try:
        kept.keep_as_before(base.engine, "audit_log", "detail",
                            {ids[case]: kept.json_text(value) for case, (value, _) in kept.JSON_ROWS.items()})
        query = kept.filled(kept.documented()["postgres_json"], "audit_log", "detail")
        with base.engine.connect() as c:
            found = {row[0] for row in c.exec_driver_sql(query)}
        assert found & set(ids.values()) == {ids[case] for case, (_, held) in kept.JSON_ROWS.items() if held}
    finally:
        with base.engine.begin() as c:
            c.execute(text("DELETE FROM audit_log WHERE action = :action"), {"action": action})


# --- Phase 9c, K6 (K-f): the caps' reservation at the edge, two at once (5.5's race; SR-03, SR-08) ---------
def test_the_ai_providers_key_decrypts_only_in_its_one_read_on_postgres():
    """N3327 (K-h3 - the eighth adversarial check's kh2-2), on Postgres - where the ORM's INSERT returns the
    server's defaults: the save's writes of the key (a first INSERT, an assignment) and the removal's UPDATE
    never decrypt it; client.key_for_call reads it inside its one read (models.ai_key_read); any other load -
    an entity with undefer("*"), a Core select of the table - raises models.AIKeyRefused; the column is the
    migration's TEXT. The install's row is put back as it was, raw."""
    from sqlalchemy import delete, select, text, update
    from sqlalchemy.orm import undefer

    from app.ai import client
    from app.tests.ai_provider_cases import made_up_key

    p, row_id, key = m.AIProvider, m.AI_PROVIDER_ROW, made_up_key()
    raw = text("SELECT * FROM ai_provider WHERE id = :id")                # what is stored, no type's reading
    with base.SessionLocal() as s:
        before = s.execute(raw, {"id": row_id}).mappings().first()
        s.execute(delete(p).where(p.id == row_id))
        s.commit()
    try:
        with base.SessionLocal() as s:
            s.add(m.AIProvider(id=row_id, api_key=key))                  # the first save
            s.commit()
            row = s.get(p, row_id)
            row.api_key, row.model = key, "claude-sonnet-5-5"             # a new key: an assignment
            s.commit()
            assert s.execute(text("SELECT data_type FROM information_schema.columns WHERE table_name = "
                                  "'ai_provider' AND column_name = 'api_key'")).scalar() == "text"
        with base.SessionLocal() as s:
            assert client.key_for_call(s) == key
        with base.SessionLocal() as s, pytest.raises(m.AIKeyRefused):
            s.scalars(select(p).options(undefer("*"))).one()
        with base.SessionLocal() as s, pytest.raises(m.AIKeyRefused):
            s.execute(select(p.__table__)).one()
        with base.SessionLocal() as s:
            s.execute(update(p).where(p.id == row_id).values(api_key=None))          # the removal
            s.commit()
            assert s.execute(raw, {"id": row_id}).mappings().one()["api_key"] is None
    finally:
        with base.SessionLocal() as s:
            s.execute(delete(p).where(p.id == row_id))
            if before is not None:
                names = list(before.keys())
                s.execute(text(f"INSERT INTO ai_provider ({', '.join(names)}) "
                               f"VALUES ({', '.join(':' + name for name in names)})"), dict(before))
            s.commit()


@pytest.mark.parametrize("case", ["drafts", "dollars", "run", "calls"])
def test_reservations_at_the_edge_at_once_one_is_refused_on_postgres(monkeypatch, case):
    """Claude's calls reserved at the same moment in sessions of their own (app/ai/caps.Caps.reserve), each
    case at its edge - one place left under the daily draft cap, room for one worst case under the daily
    dollar cap, two drafts of one run, three calls for the install's two slots: one is refused, the counts and
    the slots are the winners' alone. On Postgres the second transaction waits for the first's row lock and
    reads the row again (READ COMMITTED) - never a count taken twice."""
    import threading
    import uuid
    from concurrent.futures import ThreadPoolExecutor
    from datetime import date

    from sqlalchemy import delete, select, text, update

    from app.ai import caps, cost, prompt

    p, d, row_id = m.AIProvider, m.AIDay, m.AI_PROVIDER_ROW
    day, when = date(2032, 5, 6), datetime(2032, 5, 6, 12, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(caps, "_now", lambda: when)
    built = prompt.Prompt(system="s" * 1_000, user="u" * 1_000, schema={}, events_used=(), tier=2,
                          vector="credential_harvest")
    worst = cost.worst_case(built.size, max_tokens=8_000, attempts=2, fallback=True).call
    with base.SessionLocal() as s:
        before = s.execute(select(p.daily_draft_cap, p.daily_cost_cap_cents, p.call_slot_a_at,
                                  p.call_slot_b_at).where(p.id == row_id)).first()
        if before is None:
            s.add(m.AIProvider(id=row_id))
            s.flush()
        s.execute(update(p).where(p.id == row_id).values(daily_draft_cap=50, daily_cost_cap_cents=500,
                                                         call_slot_a_at=None, call_slot_b_at=None))
        s.execute(delete(d).where(d.day == day))                   # the scratch database outlives a run
        tenant = m.Tenant(name=f"K6 race {uuid.uuid4().hex[:8]}")
        s.add(tenant)
        s.flush()
        campaign = m.Campaign(tenant_id=tenant.id, name="K6 race", tier=2,
                              attack_vector=m.AttackVector.credential_harvest)
        s.add(campaign)
        s.flush()
        s.add(m.SimRun(campaign_id=campaign.id, tenant_id=tenant.id, created_by="k6@race.test"))
        if case == "drafts":
            s.add(m.AIDay(day=day, drafts=49))
        elif case == "dollars":
            s.add(m.AIDay(day=day, cost_micro_usd=500 * 10_000 - worst))
        s.commit()
        tid, run = tenant.id, campaign.id
    makers = {"drafts": [caps.Caps] * 2, "dollars": [caps.Caps] * 2,
              "run": [lambda: caps.Caps(run_id=run)] * 2, "calls": [caps.Caps] * 3}[case]
    barrier = threading.Barrier(len(makers))

    def one(make):
        reservation = make()
        with base.SessionLocal() as db:
            barrier.wait(10)
            try:
                reservation.reserve(db, built)
                return "reserved"
            except caps.Refused as refused:
                return refused.kind
    try:
        with ThreadPoolExecutor(max_workers=len(makers)) as pool:
            got = sorted(f.result(60) for f in [pool.submit(one, make) for make in makers])
        with base.SessionLocal() as s:
            counts = tuple(s.execute(select(d.drafts, d.cost_micro_usd, d.reserved_micro_usd)
                                     .where(d.day == day)).one())
            held = sum(slot is not None for slot in s.execute(select(p.call_slot_a_at, p.call_slot_b_at)
                                                              .where(p.id == row_id)).one())
    finally:
        with base.SessionLocal() as s:
            s.execute(delete(d).where(d.day == day))
            s.execute(text("DELETE FROM campaigns WHERE id = :c"), {"c": run})      # its sim_runs row with it
            s.execute(text("DELETE FROM tenants WHERE id = :t"), {"t": tid})
            if before is None:
                s.execute(delete(p).where(p.id == row_id))
            else:
                s.execute(update(p).where(p.id == row_id).values(
                    daily_draft_cap=before[0], daily_cost_cap_cents=before[1], call_slot_a_at=before[2],
                    call_slot_b_at=before[3]))
            s.commit()
    assert (got, counts, held) == {
        "drafts": (["drafts_cap", "reserved"], (50, 0, worst), 1),
        # the one refused sees the other in flight, holding the room (K-f-5, N3373)
        "dollars": (["cost_in_flight", "reserved"], (1, 500 * 10_000 - worst, worst), 1),
        "run": (["reserved", "run_busy"], (1, 0, worst), 1),
        "calls": (["calls_busy", "reserved", "reserved"], (2, 0, 2 * worst), 2),
    }[case]


# --- Phase 9c, R-d: two landing requests of one person at once store one event (R-c-1; audit M4; TR-01) -----
from app.tests import landing_race_cases  # noqa: E402


@pytest.mark.parametrize("case", landing_race_cases.CASES, ids=lambda case: case.__name__)
def test_two_landing_requests_of_one_person_at_once_record_once_on_postgres(case):
    """The second adversarial check's R-c-1: two opens of a local run's link, two sends of its form, two
    beacon posts of a flag or of the same stay, each past every look-up before either asks what is stored -
    one event and one audit row. recipients.hold_target's UPDATE takes the person's target row lock (FOR NO
    KEY UPDATE's strength) before the read that decides: the second request waits for the first's commit, and
    READ COMMITTED's next statement sees its row (landing_race_cases)."""
    case()


def test_a_request_that_stores_nothing_waits_for_no_lock_on_postgres():
    """The fifth adversarial check's rd-2 on Postgres (R-d2): another transaction holds the person's target
    row - as a sync's or an import's write of it would; here hold_target's own no-op UPDATE - while the
    requests come. The app's sessions wait for a lock at most a second (lock_timeout), so a request that waits
    gives up at once: each request that stores nothing answers at once - before R-d2 each waited for the row
    and answered 500 (landing_race_cases; design call N3440)."""
    from contextlib import contextmanager

    from sqlalchemy import update

    @contextmanager
    def held(tenant_id, campaign_id):
        options = base.engine_options(PG)
        args = dict(options["connect_args"])
        args["options"] = f"{args.get('options', '')} -c lock_timeout=1000".strip()
        short = create_engine(PG, **{**options, "connect_args": args})
        own, bind = base.engine, base.SessionLocal.kw.get("bind")
        holder = own.connect()
        tx = holder.begin()
        t = m.CampaignTarget
        holder.execute(update(t).where(t.campaign_id == campaign_id).values(effective_tier=t.effective_tier))
        base.engine = short
        base.SessionLocal.configure(bind=short)
        try:
            yield
        finally:
            base.SessionLocal.configure(bind=bind)
            base.engine = own
            tx.rollback()
            holder.close()
            short.dispose()

    landing_race_cases.nothing_to_store_waits_for_no_lock(held)


# --- Phase 9c, R-f: a local run's deletes cascade on Postgres; the merge never meets a message (R7) --------
from app.tests import local_run_delete_cases  # noqa: E402


@pytest.mark.parametrize("case", local_run_delete_cases.CASES, ids=lambda case: case.__name__)
def test_a_local_runs_deletes_cascade_on_postgres(case):
    """Decisions 43 (1) and 44 (1): Manage's delete of a run takes its row, drafts and messages in the same
    step; a draft kept from it stays, its link to the source emptied; the roster's delete of a person removes
    their messages in every run - by the migrated schema's cascades (local_run_delete_cases)."""
    case()


def test_a_9c_database_on_postgres_has_the_index_and_the_merge_never_runs(monkeypatch):
    """N3126 (TR-03, BD-12): the migrated database holds one person per email, so ensure_roster_integrity
    does nothing - the duplicate merge, which knows no sim_messages, is never reached."""
    from sqlalchemy import inspect

    from app.db import maintenance

    def reached(*_args, **_kw):
        raise AssertionError("the duplicate merge ran on a 9c database")
    monkeypatch.setattr(maintenance, "merge_duplicate_employees", reached)
    monkeypatch.setattr(maintenance, "normalise_employee_emails", reached)
    assert "sim_messages" in inspect(base.engine).get_table_names()
    assert maintenance.employee_email_is_unique(inspect(base.engine))
    assert maintenance.ensure_roster_integrity(base.engine) == []


def test_claudes_day_counts_go_after_90_days_on_postgres():
    """R7 (decision 44 (1)): the daily cleanup deletes ai_days rows before the UTC date 90 days back - on a
    clock of 2001, so no other test's rows are old enough to go with them."""
    from datetime import date

    from sqlalchemy import delete, select

    from app.accounts import upkeep
    days = (date(2000, 12, 30), date(2000, 12, 31), date(2001, 1, 1), date(2001, 3, 31))
    with base.SessionLocal() as s:
        s.execute(delete(m.AIDay).where(m.AIDay.day.in_(days)))
        s.add_all(m.AIDay(day=d, drafts=1, cost_micro_usd=10, reserved_micro_usd=20) for d in days)
        s.commit()
    try:
        assert upkeep.cleanup(datetime(2001, 4, 1, 0, 30, tzinfo=timezone.utc))["ai_days"] == 2
        with base.SessionLocal() as s:
            left = sorted(s.scalars(select(m.AIDay.day).where(m.AIDay.day.in_(days))))
        assert left == [date(2001, 1, 1), date(2001, 3, 31)]
    finally:
        with base.SessionLocal() as s:              # its rows put back (the database is shared)
            s.execute(delete(m.AIDay).where(m.AIDay.day.in_(days)))
            s.commit()


# --- Phase 9c, R-e: a run's draft and its approval at once with another request of it (R2; N3128, N3465) ---
from app.tests import local_run_draft_race_cases  # noqa: E402


@pytest.mark.parametrize("case", local_run_draft_race_cases.CASES, ids=lambda case: case.__name__)
def test_a_runs_draft_or_approval_and_another_request_at_once_on_postgres(case):
    """Two approvals of one draft at once approve it once (the run's row held: the second waits for the
    first's commit, then READ COMMITTED's next statement reads the draft approved); two Claude drafts of one
    run at once write one (the caps' run slot, a conditional UPDATE under the row's lock); a draft landing
    after the run's send is not kept (its store holds the run's row and finds it sent) -
    local_run_draft_race_cases."""
    case()


# --- Phase 9c, R-g: the demo inbox's Open and Report at once on Postgres (R8; TR-01, SR-10) ----------------
from app.tests import local_run_inbox_race_cases  # noqa: E402


@pytest.mark.parametrize("case", local_run_inbox_race_cases.CASES, ids=lambda case: case.__name__)
def test_two_requests_for_one_message_at_once_record_once_on_postgres(case):
    """Two Opens or two Reports of one message at once store one event and one audit row: the second waits
    for the first's commit at the person's target row (recipients.hold_target), then READ COMMITTED's next
    statement reads what it stored - local_run_inbox_race_cases."""
    case()


def test_an_open_recorded_already_waits_for_no_row_on_postgres():
    """The rd-2 rule for the inbox: while another transaction holds the person's target row, an Open recorded
    already answers at once; a first Report waits for the row and gives up (the app's lock_timeout, 1 s here
    alone)."""
    from contextlib import contextmanager

    from sqlalchemy import create_engine, update

    @contextmanager
    def held(tenant_id, run_id):
        options = base.engine_options(PG)
        args = dict(options["connect_args"])
        args["options"] = f"{args.get('options', '')} -c lock_timeout=1000".strip()
        short = create_engine(PG, **{**options, "connect_args": args})
        own, bind = base.engine, base.SessionLocal.kw.get("bind")
        holder = own.connect()
        tx = holder.begin()
        t = m.CampaignTarget
        holder.execute(update(t).where(t.campaign_id == run_id).values(effective_tier=t.effective_tier))
        base.engine = short
        base.SessionLocal.configure(bind=short)
        try:
            yield
        finally:
            base.SessionLocal.configure(bind=bind)
            base.engine = own
            tx.rollback()
            holder.close()
            short.dispose()

    local_run_inbox_race_cases.a_repeat_waits_for_no_lock(held)


# --- Phase 9c, D-b: one GoPhish event told twice at once is stored once (rd-4; audit M4) --------------------
from app.tests import gophish_date_cases  # noqa: E402


@pytest.mark.parametrize("case", gophish_date_cases.CASES, ids=lambda case: case.__name__)
def test_a_sync_dates_campaigns_by_their_launch_on_postgres(case):
    """The final security review, be-data-4 (N3774, N3776) - test_gophish_campaign_dates.py on SQLite."""
    case()


from app.tests import gophish_set_up_anew_cases  # noqa: E402


@pytest.mark.parametrize("case", gophish_set_up_anew_cases.CASES, ids=lambda case: case.__name__)
def test_a_gophish_set_up_anew_on_postgres(case):
    """The check of batch K, people-1 and people-2 (N3960) - test_gophish_set_up_anew.py on SQLite."""
    case()


from app.tests import directory_order_cases  # noqa: E402


@pytest.mark.parametrize("case", directory_order_cases.CASES, ids=lambda case: case.__name__)
def test_the_order_of_the_directorys_list_on_postgres(case):
    """out-3 of the check of the fixes (N3865); SQLite: test_directory_sync_holds_the_lock_briefly.py."""
    case()


from app.tests import removed_person_cases  # noqa: E402


@pytest.mark.parametrize("case", removed_person_cases.CASES, ids=lambda case: case.__name__)
def test_a_removed_person_and_the_sync_on_postgres(case):
    """The check of the review's fixes, people-1 (N3860); SQLite: test_a_removed_person_stays_removed.py."""
    case()


from app.tests import length_cases  # noqa: E402


@pytest.mark.parametrize("case", length_cases.CASES, ids=lambda case: case.__name__)
def test_a_text_longer_than_its_column_on_postgres(case):
    """The final security review, be-data-7 (N3779) - test_texts_longer_than_their_column.py on SQLite."""
    case()


from app.tests import relink_race_cases  # noqa: E402


@pytest.mark.parametrize("case", relink_race_cases.CASES, ids=lambda case: case.__name__)
def test_a_link_moved_at_the_same_moment_on_postgres(case):
    """The final security review, py-7 (N3783) - test_relink_races.py on SQLite."""
    case()


from app.tests import gophish_race_cases  # noqa: E402


@pytest.mark.parametrize("case", gophish_race_cases.CASES, ids=lambda case: case.__name__)
def test_one_gophish_event_told_twice_is_stored_once_on_postgres(case):
    """Two deliveries of one event, or a delivery and the sync of the same timeline, at the same moment: the
    recipient's target row held (recipients.hold_target; the sync's campaign's targets FOR NO KEY UPDATE)
    before the question that decides - the second waits for the first's commit, and READ COMMITTED's next
    statement reads its row (gophish_race_cases)."""
    case()


from app.tests import manage_figures_cases as figures_cases  # noqa: E402


@pytest.mark.parametrize("case", figures_cases.CASES, ids=lambda case: case.__name__)
def test_manages_campaign_figures_on_postgres(client, case):
    """Phase 9c, D3: a campaign's sends apart from its events and a person's dwell counted once, as Postgres
    counts them."""
    case()


from app.tests import campaign_delete_race_cases  # noqa: E402


@pytest.mark.parametrize("case", campaign_delete_race_cases.CASES + campaign_delete_race_cases.POSTGRES_CASES,
                         ids=lambda case: case.__name__)
def test_a_campaigns_delete_and_another_write_of_it_at_once_on_postgres(client, case):
    """Phase 9c, D-b: Manage's delete holds every row it takes before its first DELETE - the organisation's,
    the run's, the targets', then the campaign's, which it never waits for while it holds another - so it
    never deadlocks with the run's send, halt or complete, and no event is stored between its statements."""
    case()


# --- Phase 9c, F-a: the roster writers' lock, by the organisation's id alone (N3539) -----------------------
from app.tests import roster_lock_cases  # noqa: E402


@pytest.mark.parametrize("case", roster_lock_cases.CASES, ids=lambda case: case.__name__)
def test_a_roster_writer_waits_for_anothers_commit_on_postgres(case):
    """On an organisation whose six secrets this server cannot read: a directory sync waits at the lock for a
    manual add, or for another sync, and reads the roster after its commit - roster_lock_cases."""
    case()


def test_the_roster_lock_holds_the_row_and_lets_the_organisations_inserts_go_on_postgres():
    """The lock is the organisation's row FOR NO KEY UPDATE (review DB2): another writer that asks for it is
    kept out (NOWAIT: 55P03), an insert that checks a foreign key to the row - an audit row - goes in while it
    is held, and it is let go with its transaction. Taken on an organisation whose secrets cannot be read."""
    from sqlalchemy import text
    from sqlalchemy.exc import OperationalError

    from app.tenancy import lock_roster
    tid = roster_lock_cases.an_organisation()
    ask = text("SELECT id FROM tenants WHERE id = :id FOR NO KEY UPDATE NOWAIT")
    with base.SessionLocal() as held, base.SessionLocal() as other:
        lock_roster(held, tid)
        with pytest.raises(OperationalError) as refused:
            other.execute(ask, {"id": tid})
        assert refused.value.orig.pgcode == "55P03"
        other.rollback()
        other.execute(text("SET LOCAL lock_timeout = '1000ms'"))
        other.add(m.AuditLog(tenant_id=tid, actor="f-a", action="f-a_probe"))
        other.commit()
        held.commit()
        assert other.execute(ask, {"id": tid}).scalar_one() == tid


# --- Phase 9c, F-b: a run ended while a request that records for it waits (W1 = tr-1; N3575) ---------------
from app.tests import local_run_end_race_cases  # noqa: E402


@pytest.mark.parametrize("what, how", local_run_end_race_cases.CASES)
def test_a_run_ended_while_a_request_waited_records_nothing_on_postgres(what, how):
    """The click, the form, the beacon's events, an Open and a Report: the end committed while each waits for
    the person's target row - READ COMMITTED's next statement, landing_events under the hold, reads the run
    ended - local_run_end_race_cases."""
    local_run_end_race_cases.a_run_ended_while_a_request_waited_records_nothing(what, how)


@pytest.mark.parametrize("how", ["halt", "complete"])
def test_an_event_past_its_last_question_when_the_run_ends_counts_on_postgres(how):
    """The declared rest (W2; no sim_runs lock - N3510): the end holds the run's rows alone, so it does not
    wait for an Open that has asked its last question - the Open is stored a moment after it, and counts."""
    local_run_end_race_cases.an_event_past_its_last_question_counts(how)


# --- Phase 9c, F-c: an events batch or a recompute whose campaign or person is deleted meanwhile ------------
from app.tests import deleted_meanwhile_race_cases  # noqa: E402


@pytest.mark.parametrize("case", deleted_meanwhile_race_cases.CASES, ids=lambda case: case.__name__)
def test_a_store_and_a_delete_at_once_on_postgres(client, case):
    """The event of a campaign, or of a person, gone when it is stored is counted as rejected, its scores are
    left out, and everything else is stored - never a foreign key's 500 (deleted_meanwhile_race_cases)."""
    case()


# --- Phase 9c, G-a: the reads narrowed to a run or a person (N3661) ----------------------------------------
def test_the_reads_narrowed_to_a_run_or_a_person_answer_on_postgres():
    """SQLite is sent the organisation of these reads behind a unary + (db/narrowed.py); Postgres, which has
    none of a text, the plain condition: each answers, with the figures of a click - CD 15 at Tier 2, r
    19.5."""
    from app.tests import local_runs as lr
    client = TestClient(app)
    tid = lr.organisation()
    ann = lr.person(tid, "Ann Lee")
    auth, _ = lr.signed_in(tid, "operator")
    run_id = lr.sent_run(client, tid, auth, [ann])["id"]
    with base.SessionLocal() as s:
        s.add(m.InteractionEvent(tenant_id=tid, campaign_id=run_id, employee_id=ann,
                                 event_type=m.EventType.clicked))
        s.commit()

    def get(path):
        r = client.get(f"/api/v1/tenants/{tid}{path}", headers=auth)
        assert r.status_code == 200, (path, r.text)
        return r.json()

    assert client.post(f"/api/v1/tenants/{tid}/recompute", headers=auth).status_code == 200
    assert [p["compromise_depth"] for p in get(f"/sim/runs/{run_id}/trace")["people"]] == [15]
    assert [(p["cd"], p["r"]) for p in get(f"/sim/runs/{run_id}/explanation")["people"]] == [(15, 19.5)]
    assert [p["employee_id"] for p in get(f"/sim/runs/{run_id}")["people"]] == [ann]
    assert [(r["id"], r["people"]) for r in get("/sim/runs")] == [(run_id, 1)]
    assert [c["r"] for c in get(f"/dashboard/employees/{ann}/explanation")["campaigns"]] == [19.5]
    assert [c["campaign_risk_severity"] for c in get(f"/dashboard/employees/{ann}")["campaigns"]] == [19.5]


# --- Phase 9c, G-a: a local run is a department viewer's from its send (N3646) -----------------------------
from app.tests import local_run_department_cases  # noqa: E402


@pytest.mark.parametrize("how", ["halt", "complete"])
def test_a_run_is_a_departments_from_its_send_on_postgres(how):
    """Chosen by Postgres as by SQLite (local_run_department_cases). On a client of its own."""
    local_run_department_cases.a_run_is_a_departments_from_its_send(TestClient(app), how)


def test_a_run_never_sent_is_no_departments_on_postgres():
    local_run_department_cases.a_run_never_sent_is_no_departments_whatever_its_status_says(TestClient(app))


# --- Phase 9c, F-d: the roster's delete of a person as something of theirs is written ---------------------
from app.tests import person_delete_race_cases  # noqa: E402


@pytest.mark.parametrize("case", person_delete_race_cases.CASES + person_delete_race_cases.POSTGRES_CASES,
                         ids=lambda case: case.__name__)
def test_a_persons_delete_and_another_write_of_theirs_at_once_on_postgres(client, case):
    """The delete holds every row it takes before its first DELETE - the organisation's, the person's
    targets', then the person's, which it never waits for while it holds another: no event is stored between
    its statements, and it deadlocks with none of its writers (person_delete_race_cases)."""
    case()


# --- Phase 9c, H-b: a person's stays never grow into a row each (N3690) ------------------------------------
from app.tests import beacon_stay_cases  # noqa: E402


@pytest.mark.parametrize("case", beacon_stay_cases.CASES, ids=lambda case: case.__name__)
def test_a_persons_stays_on_postgres(client, case):
    """Two rows at most, a longer stay raising the longest - which Postgres, that sorts a NULL first, must
    find as SQLite does - and every reader answering as before (beacon_stay_cases)."""
    case()


# --- Phase 9c, H-b: a local run that ended before its 7 days is no campaign anybody ignored (N3691) --------
from app.scoring.service import load_tenant_inputs as _scoring_inputs  # noqa: E402


@pytest.mark.parametrize("how", ["halt", "complete"])
def test_a_run_that_ended_early_is_ignored_by_nobody_on_postgres(client, how):
    """Its end, a timestamptz of either column, against its send's 7 days - the whole organisation's load and
    one person's alike (test_ignored_campaigns.py has the rule's cases)."""
    run = campaign_delete_race_cases.Run(sent=True)
    later = datetime.now(timezone.utc) + timedelta(days=30)

    def ignored():
        with base.SessionLocal() as s:
            loads = [_scoring_inputs(s, run.tid, people) for people in (None, run.people[:1])]
            return [[i.counts for i in load.explain(run.people[0], later).ignored] for load in loads]
    assert ignored() == [[True], [True]]
    assert run.ask(how)[0] == 200
    assert ignored() == [[], []]


# --- Phase 9c, H-b: what GoPhish launched stays on record (N3694) ------------------------------------------
from app.tests import launch_race_cases  # noqa: E402


@pytest.mark.parametrize("case", launch_race_cases.CASES, ids=lambda case: case.__name__)
def test_a_launch_and_another_write_at_once_on_postgres(client, case):
    """A person deleted between the launch's read of the roster and its INSERT failed the foreign key after
    GoPhish had launched: the launch holds the organisation's row, as the sync does (launch_race_cases)."""
    case()


# --- Phase 9c, I-b: Manage's deletes take their own organisation's rows and no other's (N3725, N3726) ------
from app.tests import delete_own_rows_cases  # noqa: E402


@pytest.mark.parametrize("case", delete_own_rows_cases.CASES, ids=lambda case: case.__name__)
def test_a_delete_takes_its_own_organisations_rows_alone_on_postgres(client, case):
    """Everything of the person or of the campaign, and nothing else (delete_own_rows_cases)."""
    case()


@pytest.mark.parametrize("case, table", delete_own_rows_cases.NAMED, ids=delete_own_rows_cases.IDS)
def test_a_delete_never_takes_another_organisations_row_on_postgres(client, case, table):
    """A row of another organisation's that names the person or the campaign: the foreign key keeps what it
    refers to, and nothing goes."""
    case(table)


# --- a higher role needs the administrator's own code, judged on the role under the account's row (N4000) ---
from app.tests import raise_role_cases  # noqa: E402


@pytest.mark.parametrize("case", raise_role_cases.CASES, ids=lambda case: case.__name__)
def test_two_administrators_change_one_role_at_the_same_moment_on_postgres(dev_mail, case):
    """The second waits for the account's row, then reads the role the first one left (raise_role_cases)."""
    case()


# --- the final security review, batch A: an organisation whose six secrets are under a lost key (N3750) -----
from app.tests import lost_key_cases  # noqa: E402


@pytest.mark.parametrize("case", lost_key_cases.CASES, ids=lambda case: case.__name__)
def test_an_organisation_whose_secrets_are_under_a_lost_key_on_postgres(dev_mail, case):
    """A load of its row names none of the six, a read of one loads that one alone; every route that needs
    none answers as for a healthy organisation, and one that does says so (lost_key_cases)."""
    case()


# --- chat 77, the check of batch K -------------------------------------------------------------------------
from app.tests import address_race_cases  # noqa: E402


@pytest.mark.parametrize("form", address_race_cases.FORMS)
@pytest.mark.parametrize("case", address_race_cases.CASES, ids=lambda case: case.__name__)
def test_two_addresses_saved_at_once_on_postgres(client, case, form):
    """calls-3 (N3983); SQLite: test_two_addresses_saved_at_once.py."""
    case(form)


@pytest.mark.parametrize("n", address_race_cases.SENT)
def test_a_save_after_the_commit_sends_no_secret_elsewhere_on_postgres(client, n):
    """N4040; SQLite: test_two_addresses_saved_at_once.py."""
    address_race_cases.a_save_after_the_commit_sends_no_secret_elsewhere(n)


def test_two_entra_saves_at_once_leave_no_mixture_on_postgres(client):
    address_race_cases.two_entra_saves_at_once_leave_no_mixture()


from app.tests import launch_group_cases  # noqa: E402


@pytest.mark.parametrize("case", launch_group_cases.CASES, ids=lambda case: case.__name__)
def test_a_launch_to_a_group_on_postgres(client, case):
    """people-5 (N3980); SQLite: test_a_launch_to_a_group.py."""
    case()
