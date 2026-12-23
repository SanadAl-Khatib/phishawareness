"""
Regression tests for "one employee per email" (audit findings H9, H10).

H9: the GoPhish webhook looked employees up by the email exactly as GoPhish
sent it, while every other path lowercased it - so "Jane@Corp.com" never
matched "jane@corp.com" and real clicks/submissions were dropped.
H10: nothing enforced one employee per (tenant, email). Emails weren't
normalised on the way in, and with autoflush off, a directory page or CSV
listing the same address twice created two rows - after which every event
landed on an arbitrary one of them, splitting that person's score.

Existing duplicates are merged into the OLDEST record (its history kept,
the newer rows' events and campaign targets moved onto it, each merge
audit-logged) - by the Alembic migration, and at startup for databases
created without Alembic.
"""
import io
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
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

BACKEND = Path(__file__).resolve().parents[2]
PREVIOUS_HEAD = "b8c9d0e1f2a3"     # the revision before one-employee-per-email


@pytest.fixture(scope="module")
def client():
    init_db()
    return TestClient(app)


def _tenant(client):
    body = client.post("/api/v1/seed/synthetic", headers=seed_headers(),
                       json={"n_employees": 5, "n_campaigns": 1, "seed": 11}).json()
    u = make_user(body["tenant_id"], "org_admin")
    tok = login(client, u)
    return body["tenant_id"], {"Authorization": f"Bearer {tok}"}


def _new_employee(email, **kw):
    return {"full_name": kw.get("full_name", "Test Person"), "email": email,
            "department": "Finance", "job_title": "Analyst", **kw}


def _emails(tid):
    with Session(base.engine) as s:
        return [e.email for e in s.query(m.Employee).filter_by(tenant_id=tid)]


# --- normalisation on the way in -----------------------------------------
def test_employee_email_is_normalised_and_unique_per_tenant(client):
    tid, h = _tenant(client)
    url = f"/api/v1/tenants/{tid}/manage/employees"
    r = client.post(url, headers=h, json=_new_employee(
        "  Jane.Doe@Corp.TEST ", manager_email=" Boss@Corp.TEST"))
    assert r.status_code == 201, r.text
    assert r.json()["email"] == "jane.doe@corp.test"
    assert r.json()["manager_email"] == "boss@corp.test"
    again = client.post(url, headers=h, json=_new_employee("jane.doe@corp.test"))
    assert again.status_code == 409


def test_changing_an_email_to_another_case_of_a_taken_one_conflicts(client):
    tid, h = _tenant(client)
    url = f"/api/v1/tenants/{tid}/manage/employees"
    client.post(url, headers=h, json=_new_employee("first@corp.test"))
    second = client.post(url, headers=h, json=_new_employee("second@corp.test")).json()
    r = client.patch(f"{url}/{second['id']}", headers=h, json={"email": "FIRST@corp.test"})
    assert r.status_code == 409
    assert _emails(tid).count("first@corp.test") == 1


def test_csv_listing_an_email_twice_creates_one_employee(client):
    tid, h = _tenant(client)
    csv = ("full_name,email,department,job_title\n"
           "Pat One,pat@corp.test,Finance,Analyst\n"
           "Pat Two,PAT@Corp.test,Sales,Lead\n")
    r = client.post(f"/api/v1/tenants/{tid}/manage/employees/import", headers=h,
                    files={"file": ("roster.csv", io.BytesIO(csv.encode()), "text/csv")})
    assert r.status_code == 200, r.text
    assert (r.json()["created"], r.json()["updated"]) == (1, 1)
    assert _emails(tid).count("pat@corp.test") == 1


def test_directory_page_listing_an_email_twice_creates_one_employee(client):
    from app.integrations.directory_sync import upsert_roster_from_directory
    tid, _ = _tenant(client)
    rows = [{"email": "dir@corp.test", "full_name": "Dir A"},
            {"email": "dir@corp.test", "full_name": "Dir B"}]

    def as_roster(raw):
        return {"email": raw["email"], "full_name": raw["full_name"],
                "department": "IT", "job_title": "Engineer",
                "office_location": None, "seniority_level": None}

    s = base.SessionLocal()           # the app's own sessions: autoflush is off
    try:
        out = upsert_roster_from_directory(s, tid, rows, as_roster, "test", "test_sync", "entra")
    finally:
        s.close()
    assert (out["created"], out["updated"]) == (1, 1)
    assert _emails(tid).count("dir@corp.test") == 1


def test_webhook_matches_the_employee_whatever_the_case(client):
    tid, h = _tenant(client)
    emp = client.post(f"/api/v1/tenants/{tid}/manage/employees", headers=h,
                      json=_new_employee("case.sensitive@corp.test")).json()
    with Session(base.engine) as s:
        camp = s.query(m.Campaign).filter_by(tenant_id=tid).first()
        cid = camp.id
    assert client.post(f"/api/v1/tenants/{tid}/campaigns/{cid}/link", headers=h,
                       json={"external_ref": "9001"}).status_code == 200
    r = client.post(f"/api/v1/integrations/gophish/webhook?tenant_id={tid}", json={
        "campaign_id": 9001, "email": "Case.Sensitive@Corp.TEST",
        "time": "2027-01-10T12:00:00Z", "message": "Clicked Link", "details": "{}"})
    assert r.status_code == 200
    assert r.json()["status"] == "recorded", r.json()
    assert r.json()["employee_id"] == emp["id"]


def test_database_refuses_a_second_employee_with_the_same_email(client):
    tid, _ = _tenant(client)
    with Session(base.engine) as s:
        for _ in range(2):
            s.add(m.Employee(tenant_id=tid, full_name="Twin", email="twin@corp.test",
                             department="X", job_title="Y"))
        with pytest.raises(IntegrityError):
            s.commit()


# --- existing duplicates: kept oldest, history moved ---------------------
def _old_schema_db_with_duplicates(tmp_path, monkeypatch):
    """A database at the previous head (no uniqueness), holding one person
    twice: the oldest record and a newer one under a different case, with
    events, campaign targets and cached scores on the newer one."""
    from alembic import command
    from alembic.config import Config

    from app.config import settings

    url = f"sqlite:///{(tmp_path / 'legacy.db').as_posix()}"
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    command.upgrade(cfg, PREVIOUS_HEAD)

    eng = create_engine(url, future=True)
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with Session(eng) as s:
        tenant = m.Tenant(name="Legacy Co")
        s.add(tenant)
        s.flush()
        camp = m.Campaign(tenant_id=tenant.id, name="Old campaign", tier=2,
                          attack_vector=m.AttackVector.credential_harvest)
        s.add(camp)
        s.flush()
        # employees as the older schema holds them (the model has grown since);
        # the newer duplicate goes in FIRST, so keeping "the first row" would
        # fail this test - only ordering by created_at passes it
        people = (("emp-newer", "Kim Newer", "Kim@Corp.TEST", "Sales", "Lead",
                   t0 + timedelta(days=30)),
                  ("emp-oldest", "Kim Oldest", "kim@corp.test", "Finance", "Analyst", t0))
        for emp_id, name, email, dept, title, created in people:
            s.execute(text(
                "INSERT INTO employees (id, tenant_id, full_name, email, department, "
                "job_title, created_at, needs_inperson_awareness) "
                "VALUES (:i, :t, :n, :e, :d, :j, :c, 0)"),
                {"i": emp_id, "t": tenant.id, "n": name, "e": email, "d": dept,
                 "j": title, "c": created.strftime("%Y-%m-%d %H:%M:%S.%f")})
        oldest, newer = "emp-oldest", "emp-newer"
        s.add(m.InteractionEvent(tenant_id=tenant.id, campaign_id=camp.id,
                                 employee_id=newer, event_type=m.EventType.clicked))
        # a cached score as the older schema holds it (no campaigns_engaged yet -
        # Phase 9b, N2926)
        s.execute(text(
            "INSERT INTO employee_scores (id, tenant_id, employee_id, hrs, hrs_band, "
            "susceptibility_index, org_risk, campaigns_scored, computed_at) "
            "VALUES ('score-newer', :t, :e, 15.0, 'Low', 21.0, 15.0, 1, :c)"),
            {"t": tenant.id, "e": newer, "c": t0.strftime("%Y-%m-%d %H:%M:%S.%f")})
        # campaign_targets as the older schema holds them (no gophish_rid yet)
        for n, emp_id in enumerate((oldest, newer)):
            s.execute(text(
                "INSERT INTO campaign_targets (id, tenant_id, campaign_id, employee_id, "
                "assigned_vector, effective_tier) VALUES (:i, :t, :c, :e, 'credential_harvest', 2)"),
                {"i": f"target-{n}", "t": tenant.id, "c": camp.id, "e": emp_id})
        s.commit()
        ids = {"tenant": tenant.id, "campaign": camp.id,
               "oldest": oldest, "newer": newer}
    return cfg, eng, ids


def _assert_merged_into_oldest(eng, ids):
    with Session(eng) as s:
        people = s.query(m.Employee).filter_by(tenant_id=ids["tenant"]).all()
        assert [(p.id, p.email, p.full_name) for p in people] == [
            (ids["oldest"], "kim@corp.test", "Kim Oldest")]
        events = s.query(m.InteractionEvent).filter_by(tenant_id=ids["tenant"]).all()
        assert [e.employee_id for e in events] == [ids["oldest"]]
        targets = s.execute(text("SELECT employee_id FROM campaign_targets "
                                 "WHERE tenant_id = :t"), {"t": ids["tenant"]}).scalars().all()
        assert targets == [ids["oldest"]]
        # read as stored: create_all adds no column to the startup-without-Alembic
        # database's employee_scores, today's EmployeeScoreRow has more (N2926)
        assert s.execute(text("SELECT COUNT(*) FROM employee_scores WHERE employee_id = :e"),
                         {"e": ids["newer"]}).scalar() == 0
        # read as stored: the startup-without-Alembic database keeps its old
        # audit_log (create_all adds no column), today's AuditLog model has more
        merged = s.execute(text("SELECT detail FROM audit_log WHERE tenant_id = :t AND "
                                "action = 'merge_duplicate_employee'"),
                           {"t": ids["tenant"]}).scalars().all()
        assert len(merged) == 1
        detail = json.loads(merged[0]) if isinstance(merged[0], str) else merged[0]
        assert detail["kept"] == ids["oldest"]
        assert detail["removed"] == [ids["newer"]]
    # and the database now refuses a new duplicate
    with Session(eng) as s:
        s.add(m.Employee(tenant_id=ids["tenant"], full_name="Kim Again",
                         email="kim@corp.test", department="X", job_title="Y"))
        with pytest.raises(IntegrityError):
            s.commit()


def test_alembic_upgrade_keeps_the_oldest_of_each_duplicate(tmp_path, monkeypatch):
    from alembic import command
    cfg, eng, ids = _old_schema_db_with_duplicates(tmp_path, monkeypatch)
    command.upgrade(cfg, "head")
    _assert_merged_into_oldest(eng, ids)
    assert any(ix["name"] == "ix_campaigns_tenant_external_ref"
               for ix in inspect(eng).get_indexes("campaigns"))


def test_startup_keeps_the_oldest_of_each_duplicate_without_alembic(tmp_path, monkeypatch):
    # Most installs never run Alembic: the app builds tables with create_all,
    # which never adds a constraint to a table that already exists.
    from app.db.maintenance import ensure_roster_integrity
    _, eng, ids = _old_schema_db_with_duplicates(tmp_path, monkeypatch)
    merges = ensure_roster_integrity(eng)
    assert [mg["kept"] for mg in merges] == [ids["oldest"]]
    base.init_db(eng)                                  # the rest of that startup
    _assert_merged_into_oldest(eng, ids)
    assert ensure_roster_integrity(eng) == []          # idempotent on every boot


def test_merge_keeps_one_target_when_both_records_were_targeted(tmp_path, monkeypatch):
    from app.db.maintenance import ensure_roster_integrity
    _, eng, ids = _old_schema_db_with_duplicates(tmp_path, monkeypatch)
    ensure_roster_integrity(eng)
    with eng.connect() as c:
        n = c.execute(text("SELECT COUNT(*) FROM campaign_targets WHERE campaign_id = :c"),
                      {"c": ids["campaign"]}).scalar()
    assert n == 1


def _roster_trace(monkeypatch):
    """What happens, in order: tenant lock requests (with their arguments and
    whether an event loop is running in the calling thread), every SQL
    write to tenants or employees and every read of employees."""
    import asyncio

    from sqlalchemy import event
    from sqlalchemy.orm import Query
    from sqlalchemy.sql.selectable import GenerativeSelect
    trace = []

    def watched(real):
        def spy(self, *a, **k):
            if any(getattr(d.get("entity"), "__tablename__", None) == "tenants"
                   for d in self.column_descriptions):
                try:
                    asyncio.get_running_loop()
                    on_loop = True
                except RuntimeError:
                    on_loop = False
                trace.append(("lock", k, on_loop))
            return real(self, *a, **k)
        return spy
    # either way of asking: the row's query, or a select of its id (the lock's own since F-a, N3539)
    monkeypatch.setattr(Query, "with_for_update", watched(Query.with_for_update))
    monkeypatch.setattr(GenerativeSelect, "with_for_update", watched(GenerativeSelect.with_for_update))

    def sql(_conn, _cur, statement, *_a, **_k):
        s = " ".join(statement.split()).upper()
        if s.startswith(("INSERT INTO EMPLOYEES", "UPDATE EMPLOYEES", "DELETE FROM EMPLOYEES",
                         "UPDATE TENANTS")):
            trace.append(("sql", s[:22], None))
        elif s.startswith("SELECT") and " FROM EMPLOYEES" in s:
            trace.append(("sql", "SELECT FROM EMPLOYEES", None))
    event.listen(base.engine, "before_cursor_execute", sql)
    return trace, lambda: event.remove(base.engine, "before_cursor_execute", sql)


def test_every_roster_writer_takes_the_tenant_lock_first(client, monkeypatch):
    """Database/code reviews: every roster writer takes the tenant's lock -
    FOR NO KEY UPDATE, so FK checks from child inserts don't wait - before its
    first write to employees, never on the event loop (CSV import is async),
    once per campaign in the GoPhish sync (it commits per campaign). On
    SQLite the lock is a no-op UPDATE of tenants, so the order is visible."""
    from app.integrations import entra, gophish_sync
    tid, h = _tenant(client)
    url = f"/api/v1/tenants/{tid}/manage"
    trace, stop = _roster_trace(monkeypatch)

    def run(call, locks=1):
        trace.clear()
        r = call()
        assert getattr(r, "status_code", 200) < 300, getattr(r, "text", r)
        got = [x for x in trace if x[0] == "lock"]
        assert len(got) >= locks, trace
        assert all(k == {"key_share": True} and not on_loop for _, k, on_loop in got), got
        # the lock comes before the first write AND before the roster read
        # that write is decided on (code review) - a lookup by id for a 404
        # may come first, but the last read before the write is under the lock
        sql = [x[1] for x in trace if x[0] == "sql"]
        first_write = next(i for i, w in enumerate(sql)
                           if "EMPLOYEES" in w and not w.startswith("SELECT"))
        lock = next((i for i, w in enumerate(sql) if w.startswith("UPDATE TENANTS")), None)
        assert lock is not None and lock < first_write, sql
        reads = [i for i, w in enumerate(sql[:first_write]) if w.startswith("SELECT")]
        assert not reads or reads[-1] > lock, sql

    try:
        run(lambda: client.post(f"{url}/employees", headers=h, json=_new_employee("lock1@roster.test")))
        emp = next(e for e in client.get(f"{url}/employees", headers=h).json()
                   if e["email"] == "lock1@roster.test")
        run(lambda: client.patch(f"{url}/employees/{emp['id']}", headers=h,
                                 json={"email": "lock2@roster.test"}))
        csv = "full_name,email,department,job_title\nLock Three,lock3@roster.test,Ops,Analyst\n"
        run(lambda: client.post(f"{url}/employees/import", headers=h,
                                files={"file": ("r.csv", csv, "text/csv")}))
        monkeypatch.setattr(entra, "fetch_users", lambda tenant, limit=None: [
            {"id": "lk4", "displayName": "Lock Four", "mail": "lock4@roster.test",
             "department": "Ops", "jobTitle": "Analyst", "accountEnabled": True}])
        run(lambda: client.post(f"{url}/integration/entra/sync", headers=h))
        monkeypatch.setattr(gophish_sync, "list_campaigns", lambda tenant: [
            {"id": 9001, "name": "Lock A", "results": [{"id": "rLk5", "email": "lock5@roster.test"}],
             "timeline": []},
            {"id": 9002, "name": "Lock B", "results": [{"id": "rLk6", "email": "lock6@roster.test"}],
             "timeline": []}])
        with base.SessionLocal() as s:
            run(lambda: gophish_sync.sync_tenant(s, tid), locks=2)
        run(lambda: client.delete(f"{url}/employees/{emp['id']}", headers=h))
    finally:
        stop()


def test_gophish_sync_uses_a_person_added_while_it_ran(client, monkeypatch):
    """The sync reads the roster once and commits per campaign; someone added
    meanwhile (a CSV import, a manual add) is found - not inserted a second
    time and failed on the unique address rule."""
    from app.integrations import gophish_sync
    tid, _ = _tenant(client)
    monkeypatch.setattr(gophish_sync, "list_campaigns", lambda tenant: [
        {"id": 9101, "name": "A", "results": [{"id": "ridRaceA", "email": "first@race.test"}],
         "timeline": []},
        {"id": 9102, "name": "B", "results": [{"id": "ridRaceB", "email": "late@race.test"}],
         "timeline": []}])
    real_record = gophish_sync.record_recipients

    def record_then_someone_adds(db, camp, pairs):
        real_record(db, camp, pairs)
        if camp.external_ref == "9101":       # after the roster was read
            db.add(m.Employee(tenant_id=tid, email="late@race.test", full_name="Added Meanwhile",
                              department="Ops", job_title="Analyst"))
            db.flush()
    monkeypatch.setattr(gophish_sync, "record_recipients", record_then_someone_adds)
    with base.SessionLocal() as s:
        out = gophish_sync.sync_tenant(s, tid)
    assert _emails(tid).count("late@race.test") == 1
    assert out["campaigns_synced"] == 2
    with Session(base.engine) as s:
        late = s.query(m.Employee).filter_by(tenant_id=tid, email="late@race.test").one()
        assert late.full_name == "Added Meanwhile"


def _two_campaign_sync(client, monkeypatch, first, second, meanwhile):
    """GoPhish sync of two campaigns (recipient addresses `first`, `second`);
    `meanwhile(db)` runs after the first campaign, as another writer would."""
    from app.integrations import gophish_sync
    tid, _ = _tenant(client)
    monkeypatch.setattr(gophish_sync, "list_campaigns", lambda tenant: [
        {"id": 9201, "name": "One", "results": [{"id": "rOne", "email": first}], "timeline": []},
        {"id": 9202, "name": "Two", "results": [{"id": "rTwo", "email": second}], "timeline": []}])
    real_record = gophish_sync.record_recipients

    def record_then(db, camp, pairs):
        real_record(db, camp, pairs)
        if camp.external_ref == "9201":
            meanwhile(db, tid)
    monkeypatch.setattr(gophish_sync, "record_recipients", record_then)
    with base.SessionLocal() as s:
        out = gophish_sync.sync_tenant(s, tid)
    return tid, out


def test_gophish_sync_follows_a_rename_between_campaigns(client, monkeypatch):
    """Database review: the roster read at the start was reused after each
    campaign's commit, so someone renamed meanwhile was still filed under
    the old address - the new one was inserted again and failed."""
    def rename(db, tid):
        db.execute(text("UPDATE employees SET email = 'renamed@race.test' "
                        "WHERE tenant_id = :t AND email = 'before@race.test'"), {"t": tid})
    tid, out = _two_campaign_sync(client, monkeypatch, "before@race.test",
                                  "renamed@race.test", rename)
    assert out["campaigns_synced"] == 2
    assert _emails(tid).count("renamed@race.test") == 1
    assert "before@race.test" not in _emails(tid)


def test_gophish_sync_follows_a_deletion_between_campaigns(client, monkeypatch):
    """...and someone deleted meanwhile stayed in it: their old address in the
    next campaign pointed at a missing row (foreign-key failure)."""
    def delete(db, tid):
        eid = db.execute(text("SELECT id FROM employees WHERE tenant_id = :t AND "
                              "email = 'gone@race.test'"), {"t": tid}).scalar()
        for table in ("campaign_targets", "interaction_events"):
            db.execute(text(f"DELETE FROM {table} WHERE employee_id = :e"), {"e": eid})
        db.execute(text("DELETE FROM employees WHERE id = :e"), {"e": eid})
    tid, out = _two_campaign_sync(client, monkeypatch, "gone@race.test", "gone@race.test", delete)
    assert out["campaigns_synced"] == 2
    assert _emails(tid).count("gone@race.test") == 1          # recreated from GoPhish's data


def test_gophish_sync_loads_only_each_campaigns_people(client, monkeypatch):
    """Database review: every campaign reloaded the tenant's WHOLE roster
    under the lock - thousands of rows per campaign on a big tenant. Only
    the campaign's addresses and the people its rids are bound to."""
    from sqlalchemy import event

    from app.integrations import gophish_sync
    tid, _ = _tenant(client)
    with Session(base.engine) as s:
        for i in range(30):
            s.add(m.Employee(tenant_id=tid, email=f"p{i}@load.test", full_name=f"P{i}",
                             department="Ops", job_title="Analyst"))
        s.commit()
    monkeypatch.setattr(gophish_sync, "list_campaigns", lambda tenant: [
        {"id": 9301, "name": "Load", "timeline": [],
         "results": [{"id": "rL1", "email": "p1@load.test"},
                     {"id": "rL2", "email": "new@load.test"}]}])
    loaded = []

    def note(target, *_):
        loaded.append(target.email)

    event.listen(m.Employee, "load", note)
    event.listen(m.Employee, "refresh", note)
    try:
        with base.SessionLocal() as s:
            out = gophish_sync.sync_tenant(s, tid)
    finally:
        event.remove(m.Employee, "load", note)
        event.remove(m.Employee, "refresh", note)
    assert out["employees_created"] == 1
    assert set(loaded) == {"p1@load.test"}


def test_gophish_sync_holds_no_transaction_during_the_gophish_call(client, monkeypatch):
    """Database review: GoPhish was called inside a transaction - on Postgres
    a connection "idle in transaction", holding its snapshot, for as long as
    GoPhish takes to answer. Checked at the real HTTP call: resolving the
    tenant's connection (is_only_tenant, the host allowlist) reads the
    database too, and must not reopen the request's transaction."""
    from app.config import settings
    from app.integrations import gophish_sync
    tid, _ = _tenant(client)
    with Session(base.engine) as s:
        t = s.get(m.Tenant, tid)
        t.gophish_base_url, t.gophish_api_key = "https://gp.example", "tenant-key"
        s.commit()
    monkeypatch.setattr(settings, "INTEGRATION_HOST_ALLOWLIST", "gp.example")
    seen = []
    with base.SessionLocal() as s:
        s.query(m.Tenant).filter_by(id=tid).one()           # as the request's session has
        monkeypatch.setattr(gophish_sync, "_get",
                            lambda url, key, path, verify: seen.append(
                                (url, s.in_transaction())) or {"total": 0, "campaigns": []})
        gophish_sync.sync_tenant(s, tid)
    assert seen == [("https://gp.example", False)]


def test_gophish_sync_works_with_a_session_that_expires_on_commit(client, monkeypatch):
    """Focused re-review: detaching the tenant AFTER the commit relied on
    SessionLocal's expire_on_commit=False; a default Session expired its
    columns first and the sync failed with DetachedInstanceError (a 500)."""
    from app.config import settings
    from app.integrations import gophish_sync
    tid, _ = _tenant(client)
    with Session(base.engine) as s:
        t = s.get(m.Tenant, tid)
        t.gophish_base_url, t.gophish_api_key = "https://gp.example", "tenant-key"
        s.commit()
    monkeypatch.setattr(settings, "INTEGRATION_HOST_ALLOWLIST", "gp.example")
    monkeypatch.setattr(gophish_sync, "_get", lambda url, key, path, verify: {"total": 0, "campaigns": []})
    with Session(base.engine) as s:                       # expire_on_commit=True
        assert gophish_sync.sync_tenant(s, tid)["campaigns_synced"] == 0
