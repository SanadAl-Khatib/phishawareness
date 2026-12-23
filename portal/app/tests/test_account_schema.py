"""The portal's account schema for Phase 5c (H3): single-use account links,
a confirmed address per account, and one account per address whatever its
case. The portal has no migration tool: a new table comes from create_all(),
new columns and indexes on existing tables from db._patch_schema()."""
import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError

import app.db as dbm
from app import models as m
from app.config import settings as cfg

# portal_users as a portal.db made before Phase 5c has it
OLD_USERS = """CREATE TABLE portal_users (
    id VARCHAR(36) NOT NULL PRIMARY KEY, email VARCHAR(200) NOT NULL UNIQUE,
    full_name VARCHAR(200) NOT NULL, department VARCHAR(120), job_title VARCHAR(160),
    seniority_level VARCHAR(20), password_hash VARCHAR(255) NOT NULL, status VARCHAR(20),
    pa_employee_id VARCHAR(36), last_hrs FLOAT, last_band VARCHAR(20),
    last_campaigns_scored INTEGER, elevated_since DATETIME, inperson_escalated BOOLEAN,
    escalation_attempted_at DATETIME, onboarded_at DATETIME, last_synced_at DATETIME,
    created_at DATETIME)"""


def _old_db(tmp_path, monkeypatch, *emails):
    url = f"sqlite:///{tmp_path / 'old_portal.db'}"
    old = create_engine(url, future=True)
    with old.begin() as conn:
        conn.exec_driver_sql(OLD_USERS)
        for i, email in enumerate(emails):
            conn.exec_driver_sql(
                "INSERT INTO portal_users (id, email, full_name, password_hash, status) "
                f"VALUES ('u{i}', '{email}', 'Person {i}', 'pbkdf2$1$x$y', 'active')")
    monkeypatch.setattr(dbm, "engine", old)
    monkeypatch.setattr(cfg, "DATABASE_URL", url)
    return old


# every column a new portal.db requires, so a refusal can only be the index
_INSERT = ("INSERT INTO portal_users (id, email, full_name, department, job_title, "
           "password_hash, status, last_hrs, last_band, last_campaigns_scored, "
           "inperson_escalated, created_at) VALUES ('{id}', '{email}', 'P', 'D', 'J', 'x', "
           "'active', 0, 'Low', 0, 0, '2026-01-01 00:00:00')")


def _email_index_holds(engine) -> bool:
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql(_INSERT.format(id="dup", email="PERSON0@ACME.TEST"))
    except IntegrityError as exc:
        assert "UNIQUE" in str(exc), exc
        return True
    return False


def test_a_new_database_has_the_account_schema(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'new_portal.db'}"
    new = create_engine(url, future=True)
    monkeypatch.setattr(dbm, "engine", new)
    monkeypatch.setattr(cfg, "DATABASE_URL", url)
    dbm.init_db()
    insp = inspect(new)
    assert "confirmed_at" in {c["name"] for c in insp.get_columns("portal_users")}
    link_cols = {c["name"] for c in insp.get_columns("portal_account_links")}
    assert {"id", "purpose", "email", "user_id", "token_hash", "created_at", "expires_at",
            "used_at", "revoked_at"} <= link_cols
    with new.begin() as conn:
        conn.exec_driver_sql(_INSERT.format(id="u0", email="person0@acme.test"))
    assert _email_index_holds(new)


def test_an_existing_database_gains_it_in_place(tmp_path, monkeypatch):
    """Nobody deletes their portal.db: the accounts made before Phase 5c stay,
    unconfirmed (Gate 1 Q1 - they confirm at their next sign-in)."""
    old = _old_db(tmp_path, monkeypatch, "person0@acme.test", "person1@acme.test")
    dbm.init_db()
    insp = inspect(old)
    assert "confirmed_at" in {c["name"] for c in insp.get_columns("portal_users")}
    assert "portal_account_links" in insp.get_table_names()
    with old.begin() as conn:
        rows = conn.exec_driver_sql(
            "SELECT email, confirmed_at FROM portal_users ORDER BY email").fetchall()
    assert rows == [("person0@acme.test", None), ("person1@acme.test", None)]
    assert _email_index_holds(old)
    dbm.init_db()                                   # a second start changes nothing
    assert _email_index_holds(old)


def test_addresses_that_differ_only_in_case_stop_the_start_unchanged(tmp_path, monkeypatch):
    """One account per address whatever its case: an old database holding
    both spellings is refused - naming them, changing nothing - so the
    operator decides which account stays (as the backend's migration does)."""
    old = _old_db(tmp_path, monkeypatch, "anna@acme.test", "Anna@Acme.test", "bob@acme.test")
    with pytest.raises(RuntimeError) as refused:
        dbm.init_db()
    assert "anna@acme.test" in str(refused.value) and "Anna@Acme.test" in str(refused.value)
    assert "bob@acme.test" not in str(refused.value)
    insp = inspect(old)
    assert "confirmed_at" not in {c["name"] for c in insp.get_columns("portal_users")}
    assert insp.get_table_names() == ["portal_users"]  # nothing was changed


def test_the_models_describe_the_same_schema():
    link = m.AccountLink.__table__
    assert link.name == "portal_account_links"
    assert link.c.user_id.nullable and not link.c.email.nullable
    assert not link.c.token_hash.nullable and link.c.email.type.length == 200
    fk = next(iter(link.c.user_id.foreign_keys))
    assert fk.column.table.name == "portal_users" and fk.ondelete == "CASCADE"
    assert m.PortalUser.__table__.c.confirmed_at.nullable
    names = {i.name for i in m.PortalUser.__table__.indexes}
    assert "uq_portal_users_email_lower" in names
    assert m.LINK_PURPOSES == ("activation", "confirm", "reset")



def _session_indexes(engine) -> dict:
    with engine.connect() as conn:
        return dict(conn.exec_driver_sql(
            "SELECT name, sql FROM sqlite_master WHERE type = 'index' "
            "AND tbl_name = 'portal_sessions'").fetchall())


def test_a_new_database_has_the_sessions_table(tmp_path, monkeypatch):
    """Phase 6a-2: server-side sessions, one active per person and kind."""
    url = f"sqlite:///{tmp_path / 'new_portal.db'}"
    new = create_engine(url, future=True)
    monkeypatch.setattr(dbm, "engine", new)
    monkeypatch.setattr(cfg, "DATABASE_URL", url)
    dbm.init_db()
    cols = {c["name"] for c in inspect(new).get_columns("portal_sessions")}
    assert {"id", "kind", "subject", "stage", "token_hash", "created_at", "last_seen_at",
            "expires_at", "revoked_at", "revoked_reason", "replaced_by", "ip", "ua",
            "ua_family", "ip_prefix", "email", "role", "tenant_id", "backend_token",
            "backend_checked_at", "pa_base_url", "reported_at"} <= cols
    indexes = _session_indexes(new)
    one = indexes["uq_portal_sessions_one_active"]
    assert "UNIQUE" in one and "WHERE" in one and "revoked_at IS NULL" in one
    assert "UNIQUE" in indexes["uq_portal_sessions_token_hash"]


def test_a_portal_db_from_before_sessions_gains_the_table_and_keeps_its_data(
        tmp_path, monkeypatch):
    """A 5d-era portal.db (every table but portal_sessions) starts: the table
    is added (create_all - a new table needs no patch) and nothing else moves."""
    url = f"sqlite:///{tmp_path / 'portal.db'}"
    old = create_engine(url, future=True)
    dbm.Base.metadata.create_all(
        bind=old, tables=[t for t in dbm.Base.metadata.sorted_tables
                          if t.name != "portal_sessions"])
    with old.begin() as conn:
        conn.exec_driver_sql(_INSERT.format(id="u0", email="person0@acme.test"))
    monkeypatch.setattr(dbm, "engine", old)
    monkeypatch.setattr(cfg, "DATABASE_URL", url)
    assert "portal_sessions" not in inspect(old).get_table_names()
    dbm.init_db()
    assert "portal_sessions" in inspect(old).get_table_names()
    assert "uq_portal_sessions_one_active" in _session_indexes(old)
    with old.connect() as conn:
        assert conn.exec_driver_sql("SELECT id, email FROM portal_users").fetchall() == [
            ("u0", "person0@acme.test")]


def test_a_sessions_table_from_before_gains_the_phishawareness_address(tmp_path, monkeypatch):
    """Review SEC-L2: an admin's session keeps WHICH PhishAwareness it came
    from. A portal.db whose portal_sessions predates that gains the column in
    place (its admin rows have none: signed out at their next check)."""
    url = f"sqlite:///{tmp_path / 'portal.db'}"
    old = create_engine(url, future=True)
    dbm.Base.metadata.create_all(bind=old)
    with old.begin() as conn:
        conn.exec_driver_sql("ALTER TABLE portal_sessions DROP COLUMN pa_base_url")
    monkeypatch.setattr(dbm, "engine", old)
    monkeypatch.setattr(cfg, "DATABASE_URL", url)
    dbm.init_db()
    assert "pa_base_url" in {c["name"] for c in inspect(old).get_columns("portal_sessions")}
    dbm.init_db()                                   # a second start changes nothing


def test_a_sessions_table_from_before_gains_the_admins_report_time(tmp_path, monkeypatch):
    """Phase 7a, N129 (FX31): an admin's session keeps when PhishAwareness says the admin last
    said "This wasn't me". A portal.db whose portal_sessions predates that gains the column in
    place - its rows without one (nothing set aside until their next check)."""
    url = f"sqlite:///{tmp_path / 'portal.db'}"
    old = create_engine(url, future=True)
    with old.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE settings (id TEXT PRIMARY KEY, pa_service_token TEXT)")
        conn.exec_driver_sql("CREATE TABLE portal_sessions (id VARCHAR(36) PRIMARY KEY, "
                             "kind VARCHAR(20), subject VARCHAR(64), stage VARCHAR(20))")
        conn.exec_driver_sql("INSERT INTO portal_sessions VALUES ('s1', 'admin', 'pa-1', 'active')")
    monkeypatch.setattr(dbm, "engine", old)
    monkeypatch.setattr(cfg, "DATABASE_URL", url)
    dbm._patch_schema()
    dbm._patch_schema()                             # a second start changes nothing
    assert "reported_at" in {c["name"] for c in inspect(old).get_columns("portal_sessions")}
    with old.connect() as conn:
        assert conn.exec_driver_sql("SELECT id, reported_at FROM portal_sessions").fetchall() == [
            ("s1", None)]


def test_a_users_table_from_before_gains_the_count_of_campaigns_engaged(tmp_path, monkeypatch):
    """Phase 9b (N2920): an account keeps how many campaigns PhishAwareness says the person engaged
    with - clicked or deeper - to see a fresh failure. A portal.db whose portal_users predates that
    gains the column in place, an INTEGER, its accounts with none (NULL: not known - their first sync
    goes by the old rule, remediation.sync_user, N2921), their other columns as they were; a second
    start changes nothing - the count the first sync then kept (2) stays."""
    col = m.PortalUser.__table__.c.last_campaigns_engaged
    assert col.nullable and col.default is None and col.server_default is None   # NULL: not known
    url = f"sqlite:///{tmp_path / 'portal.db'}"
    old = create_engine(url, future=True)
    dbm.Base.metadata.create_all(bind=old)
    with old.begin() as conn:
        conn.exec_driver_sql("ALTER TABLE portal_users DROP COLUMN last_campaigns_engaged")
        conn.exec_driver_sql(_INSERT.format(id="u0", email="person0@acme.test"))
    monkeypatch.setattr(dbm, "engine", old)
    monkeypatch.setattr(cfg, "DATABASE_URL", url)
    dbm.init_db()
    found = {c["name"]: c for c in inspect(old).get_columns("portal_users")}
    assert str(found["last_campaigns_engaged"]["type"]) == "INTEGER"
    with old.begin() as conn:
        assert conn.exec_driver_sql("SELECT id, last_campaigns_scored, last_campaigns_engaged "
                                    "FROM portal_users").fetchall() == [("u0", 0, None)]
        conn.exec_driver_sql("UPDATE portal_users SET last_campaigns_engaged = 2")
    dbm.init_db()                                   # a second start changes nothing
    with old.connect() as conn:
        assert conn.exec_driver_sql("SELECT id, last_campaigns_engaged FROM portal_users").fetchall() == [
            ("u0", 2)]


def _link_indexes(engine) -> set:
    return {i["name"] for i in inspect(engine).get_indexes("portal_account_links")}


def test_links_are_found_by_account_through_an_index(tmp_path, monkeypatch):
    """Review RF21 (database DB-2): the account's links (ON DELETE CASCADE,
    and the lookups by account) had no index on user_id - a full scan of the
    links table each time. A portal.db made before the index gains it."""
    assert m.AccountLink.__table__.c.user_id.index
    url = f"sqlite:///{tmp_path / 'portal.db'}"
    db_engine = create_engine(url, future=True)
    monkeypatch.setattr(dbm, "engine", db_engine)
    monkeypatch.setattr(cfg, "DATABASE_URL", url)
    dbm.init_db()
    assert "ix_portal_account_links_user_id" in _link_indexes(db_engine)
    with db_engine.begin() as conn:                 # as the 5c build made it
        conn.exec_driver_sql("DROP INDEX ix_portal_account_links_user_id")
    dbm.init_db()
    assert "ix_portal_account_links_user_id" in _link_indexes(db_engine)
