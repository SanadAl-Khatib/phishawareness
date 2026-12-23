"""
The accounts schema (Phase 5b-1, audit N6/M13/L8): account status and email
confirmation, single-use account links, the one-time setup code, and the
removal of the published demo logins (decision F). The migration checks run
on Postgres too (test_postgres.py).
"""
import os

os.environ.setdefault("DATABASE_URL", "sqlite://")

from datetime import datetime, timedelta, timezone  # noqa: E402

import pytest  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.db import models as m  # noqa: E402
from app.db.migrate import migrate_to_head  # noqa: E402
from app.tests import migration_cases as cases  # noqa: E402


@pytest.fixture
def eng(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'app.db'}")
    yield engine
    engine.dispose()


@pytest.fixture
def db(eng):
    migrate_to_head(eng)
    with Session(eng) as session:
        tenant = m.Tenant(name="Acme")
        session.add(tenant)
        session.flush()
        session.info["tenant_id"] = tenant.id
        yield session


def test_the_migration_removes_the_demo_logins_and_keeps_real_accounts(eng):
    cases.demo_logins_are_removed_and_real_accounts_stay_usable(eng)


def test_a_database_without_demo_logins_gets_no_removal_audit_row(eng):
    cases.a_database_without_demo_logins_gets_no_audit_row(eng)


def test_downgrade_keeps_only_what_the_old_schema_can_hold(eng):
    cases.downgrade_keeps_only_what_the_old_schema_can_hold(eng)


def test_the_secrets_are_encrypted_at_the_upgrade_and_given_back_at_the_downgrade(eng):
    cases.the_secrets_are_encrypted_at_the_upgrade_and_given_back_at_the_downgrade(eng)


def test_a_downgraded_disabled_account_stays_disabled_after_upgrade(eng):
    cases.a_downgraded_disabled_account_stays_disabled_after_upgrade(eng)


def test_addresses_that_differ_only_in_case_are_refused_and_nothing_changes(eng):
    cases.addresses_that_differ_only_in_case_are_refused_and_nothing_changes(eng)


def test_one_account_per_address_whatever_its_case(eng):
    cases.one_account_per_address_whatever_its_case(eng)


def test_one_active_session_per_person_per_app(eng):
    cases.one_active_session_per_person_per_app(eng)


def test_sessions_go_with_their_user_and_audit_rows_keep_theirs(eng):
    cases.sessions_go_with_their_user_and_audit_rows_keep_theirs(eng)


def test_the_sessions_downgrade_keeps_the_audit_history(eng):
    cases.the_sessions_downgrade_keeps_the_audit_history(eng)


def test_service_tokens_are_unique_and_go_with_their_organisation(eng):
    cases.service_tokens_are_unique_and_go_with_their_organisation(eng)


def test_one_authenticator_per_person_and_each_recovery_code_once(eng):
    cases.one_authenticator_per_person_and_each_recovery_code_once(eng)


def test_the_two_step_upgrade_ends_every_running_sign_in(eng):
    cases.the_two_step_upgrade_ends_every_running_sign_in(eng)


def test_an_upgrade_with_no_running_sign_in_says_nothing(eng):
    cases.an_upgrade_with_no_running_sign_in_says_nothing(eng)


def test_the_lock_ladder_starts_every_account_at_zero(eng):
    cases.the_lock_ladder_starts_every_account_at_zero(eng)


def test_a_secret_waiting_at_the_upgrade_gets_no_start(eng):
    cases.a_secret_waiting_at_the_upgrade_gets_no_start(eng)


def test_one_device_row_per_person_app_and_cookie(eng):
    cases.one_device_row_per_person_app_and_cookie(eng)


def test_sign_in_events_name_their_sign_in_without_a_link_and_go_with_their_person(eng):
    cases.sign_in_events_name_their_sign_in_without_a_link_and_go_with_their_person(eng)


def test_session_networks_are_one_per_session_and_network_and_go_with_their_session(eng):
    cases.session_networks_are_one_per_session_and_network_and_go_with_their_session(eng)


def test_the_new_device_downgrade_drops_only_what_it_added(eng):
    cases.the_new_device_downgrade_drops_only_what_it_added(eng)


def test_the_list_indexes_downgrade_drops_only_them(eng):
    cases.the_list_indexes_downgrade_drops_only_them(eng)


def test_the_portal_reads_downgrade_drops_only_them(eng):
    cases.the_portal_reads_downgrade_drops_only_them(eng)


def test_the_count_of_campaigns_engaged_starts_unknown_and_its_downgrade_drops_only_it(eng):
    cases.the_count_of_campaigns_engaged_starts_unknown_and_its_downgrade_drops_only_it(eng)


def test_the_ai_provider_tables_and_their_downgrade_drop_only_them(eng):
    cases.the_ai_provider_tables_and_their_downgrade_drop_only_them(eng)


def test_the_local_runs_tables_their_keys_and_their_cascades(eng):
    cases.the_local_runs_tables_their_keys_and_their_cascades(eng)


def test_the_local_runs_downgrade_forgets_their_rids_and_drops_only_its_tables(eng):
    cases.the_local_runs_downgrade_forgets_their_rids_and_drops_only_its_tables(eng)


def test_a_new_provider_row_starts_with_sonnet_and_a_saved_one_keeps_its_model(eng):
    cases.a_new_provider_row_starts_with_sonnet_and_a_saved_one_keeps_its_model(eng)


def _built_and_migrated_alike(eng, tmp_path, tables):
    """A database built from the models (create_all - tests and tools) against a migrated one, for `tables`:
    each column with its type, its being optional and its server default, the keys with their ON DELETE rules
    and the indexes as SQLite writes them - what `alembic check` leaves out (its defaults, a key's rule, an
    index's WHERE). Returns the migrated database's shapes."""
    from sqlalchemy import inspect, text

    from app.db.base import Base
    migrate_to_head(eng)
    built = create_engine(f"sqlite:///{tmp_path / 'built.db'}")
    try:
        Base.metadata.create_all(built)

        def shape(engine, table):
            found = inspect(engine)
            columns = sorted((c["name"], str(c["type"]), c["nullable"], c["default"],
                              bool(c["primary_key"])) for c in found.get_columns(table))
            keys = sorted((tuple(k["constrained_columns"]), k["referred_table"],
                           tuple(k["referred_columns"]), k["options"].get("ondelete"))
                          for k in found.get_foreign_keys(table))
            with engine.connect() as c:
                indexes = sorted(" ".join(sql.split()) for sql in c.execute(text(
                    "SELECT sql FROM sqlite_master WHERE type = 'index' AND tbl_name = :t "
                    "AND sql IS NOT NULL"), {"t": table}).scalars())
            return columns, keys, indexes
        shapes = {}
        for table in tables:
            shapes[table] = shape(eng, table)
            assert shape(built, table) == shapes[table], table
        return shapes
    finally:
        built.dispose()


def test_the_models_and_the_migration_build_the_same_ai_provider_tables(eng, tmp_path):
    """Phase 9c, S1: the AI provider's three tables, built or migrated, are the same - and as section 3 has
    them: the key a TEXT that may be empty (it holds the encrypted key), the model and the caps with their
    defaults, the day a DATE, every time a TIMESTAMP, the tick going with its organisation."""
    shapes = _built_and_migrated_alike(eng, tmp_path, cases.AI_TABLES)
    columns = {name: (kind, empty, default) for name, kind, empty, default, _ in shapes["ai_provider"][0]}
    assert columns["api_key"] == ("TEXT", True, None)
    assert columns["model"] == ("VARCHAR(64)", False, "'claude-sonnet-5-5'")      # F-a, N3535
    assert [columns[cap][2] for cap in ("per_run_cap", "daily_draft_cap", "daily_cost_cap_cents")] == [
        "10", "50", "500"]
    assert all(columns[at][:2] == ("DATETIME", True) for at in (
        "key_set_at", "last_test_at", "call_slot_a_at", "call_slot_b_at"))
    assert columns["updated_at"][:2] == ("DATETIME", False)
    assert shapes["ai_days"][0][0][:3] == ("cost_micro_usd", "BIGINT", False)
    assert [c[:2] for c in shapes["ai_days"][0] if c[0] == "day"] == [("day", "DATE")]
    assert shapes["ai_provider_tenants"][1] == [(("tenant_id",), "tenants", ("id",), "CASCADE")]


def test_the_models_and_the_migration_build_the_same_new_device_tables(eng, tmp_path):
    """Phase 7a: a database built from the models (create_all - tests and
    tools) holds the device, sign-in event and session network tables, and
    the audit log's session index, exactly as a migrated one - the partial
    indexes' WHERE clauses too, which `alembic check` does not compare."""
    from sqlalchemy import inspect, text

    from app.db.base import Base
    migrate_to_head(eng)
    built = create_engine(f"sqlite:///{tmp_path / 'built.db'}")
    try:
        Base.metadata.create_all(built)

        def shape(engine, table):
            found = inspect(engine)
            columns = sorted((c["name"], str(c["type"]), c["nullable"], c["default"],
                              bool(c["primary_key"])) for c in found.get_columns(table))
            keys = sorted((tuple(k["constrained_columns"]), k["referred_table"],
                           tuple(k["referred_columns"]), k["options"].get("ondelete"))
                          for k in found.get_foreign_keys(table))
            with engine.connect() as c:
                indexes = sorted(" ".join(sql.split()) for sql in c.execute(text(
                    "SELECT sql FROM sqlite_master WHERE type = 'index' AND tbl_name = :t "
                    "AND sql IS NOT NULL"), {"t": table}).scalars())
            return columns, keys, indexes
        for table in ("devices", "sign_in_events", "session_networks", "audit_log"):
            assert shape(built, table) == shape(eng, table), table
        assert shape(eng, "devices")[1] == [(("user_id",), "users", ("id",), "CASCADE")]
        assert shape(eng, "sign_in_events")[1] == [(("user_id",), "users", ("id",), "CASCADE")]
        assert shape(eng, "session_networks")[1] == [
            (("session_id",), "auth_sessions", ("id",), "CASCADE")]
        due, review = (next(sql for sql in shape(eng, "sign_in_events")[2] if name in sql)
                       for name in ("ix_sign_in_events_due", "ix_sign_in_events_to_review"))
        assert due.endswith("(notify_after) WHERE notified_at IS NULL AND notify_after IS NOT NULL")
        assert review.endswith("(listed_at) WHERE listed_at IS NOT NULL AND reviewed_at IS NULL")
        listed = next(sql for sql in shape(eng, "sign_in_events")[2] if "ix_sign_in_events_listed" in sql)
        assert listed.endswith("(created_at) WHERE listed_at IS NOT NULL")                # FX11
        assert any(sql.endswith("(tenant_id, action, created_at)")                        # FX10
                   for sql in shape(eng, "audit_log")[2] if "ix_audit_log_tenant_action_created" in sql)
    finally:
        built.dispose()


def test_the_models_and_the_migration_make_the_same_one_session_rule(eng, tmp_path):
    """`alembic check` compares an index's columns, not its WHERE clause: a
    database built from the models (create_all - tests and tools) must hold
    the same one-active-session rule as a migrated one."""
    from sqlalchemy import text

    from app.db.base import Base
    migrate_to_head(eng)
    built = create_engine(f"sqlite:///{tmp_path / 'built.db'}")
    try:
        Base.metadata.create_all(built)

        def rule(engine):
            with engine.connect() as c:
                sql = c.execute(text("SELECT sql FROM sqlite_master "
                                     "WHERE name = 'uq_auth_sessions_one_active'")).scalar()
            return " ".join(sql.split())
        assert rule(built) == rule(eng)
        assert rule(eng).endswith("WHERE stage = 'active' AND revoked_at IS NULL")
    finally:
        built.dispose()


def test_the_models_and_the_migration_build_the_same_two_step_tables(eng, tmp_path):
    """A database built from the models (create_all - tests and tools) holds
    the two-step tables exactly as a migrated one: the columns, which may be
    empty, the failure counter's default, one authenticator per person and
    each recovery code once, and that both go with the account."""
    from sqlalchemy import inspect

    from app.db.base import Base
    migrate_to_head(eng)
    built = create_engine(f"sqlite:///{tmp_path / 'built.db'}")
    try:
        Base.metadata.create_all(built)

        def shape(engine, table):
            found = inspect(engine)
            columns = sorted((c["name"], str(c["type"]), c["nullable"], c["default"],
                              bool(c["primary_key"])) for c in found.get_columns(table))
            indexes = sorted((i["name"], tuple(i["column_names"]), bool(i["unique"]))
                             for i in found.get_indexes(table))
            keys = sorted((tuple(k["constrained_columns"]), k["referred_table"],
                           tuple(k["referred_columns"]), k["options"].get("ondelete"))
                          for k in found.get_foreign_keys(table))
            return columns, indexes, keys
        for table in ("user_totp", "recovery_codes"):
            assert shape(built, table) == shape(eng, table)
            assert shape(eng, table)[2] == [(("user_id",), "users", ("id",), "CASCADE")]
        assert shape(eng, "user_totp")[1] == [("uq_user_totp_user_id", ("user_id",), True)]
        assert shape(eng, "recovery_codes")[1] == [
            ("uq_recovery_codes_user_code", ("user_id", "code_hash"), True)]
    finally:
        built.dispose()


def _user(db, email="new@acme.test", **kw):
    user = m.User(tenant_id=db.info["tenant_id"], email=email, role=m.UserRole.operator, **kw)
    db.add(user)
    db.flush()
    return user


def _link(db, user, token_hash="a" * 64, purpose=m.LinkPurpose.invite):
    link = m.AccountLink(user_id=user.id, purpose=purpose, token_hash=token_hash,
                         expires_at=datetime.now(timezone.utc) + timedelta(hours=72))
    db.add(link)
    db.flush()
    return link


def test_a_new_account_is_invited_and_has_no_password_until_its_link_sets_one(db):
    user = _user(db)
    assert user.status == m.UserStatus.invited          # fail-safe: never signs in by default
    assert user.password_hash is None and user.confirmed_at is None


def test_link_tokens_are_unique(db):
    user = _user(db)
    _link(db, user)
    with pytest.raises(IntegrityError):
        _link(db, _user(db, "other@acme.test"))            # same token hash


def test_links_are_deleted_with_their_user(db):
    user = _user(db)
    _link(db, user)
    db.delete(user)
    db.flush()
    db.expire_all()
    assert db.query(m.AccountLink).count() == 0


def test_there_is_at_most_one_setup_code(db):
    db.add(m.SetupCode(purpose=m.SetupPurpose.first_run, code_hash="b" * 64))
    db.flush()
    db.add(m.SetupCode(purpose=m.SetupPurpose.recovery, code_hash="c" * 64))
    with pytest.raises(IntegrityError):
        db.flush()


def test_an_authenticators_secrets_are_stored_encrypted(db):
    """Phase 6b: the secret is a credential - the row holds ciphertext, the
    models hand back the secret; nothing is confirmed, used or counted yet."""
    from sqlalchemy import text

    from app import crypto
    user = _user(db)
    db.add(m.UserTotp(user_id=user.id, secret="GEZDGNBVGY3TQOJQ",
                      pending_secret="JBSWY3DPEHPK3PXP"))
    db.flush()
    raw = db.execute(text("SELECT secret, pending_secret FROM user_totp")).one()
    assert all(crypto.looks_encrypted(value) for value in raw)
    assert "GEZDGNBVGY3TQOJQ" not in raw.secret and "JBSWY3DPEHPK3PXP" not in raw.pending_secret
    db.expire_all()
    row = db.query(m.UserTotp).one()
    assert (row.secret, row.pending_secret) == ("GEZDGNBVGY3TQOJQ", "JBSWY3DPEHPK3PXP")
    assert (row.failed_count, row.last_used_step, row.confirmed_at, row.locked_until) == (
        0, None, None, None)
    assert row.created_at is not None


def test_a_recovery_code_row_keeps_only_the_codes_hash(db):
    user = _user(db)
    db.add(m.RecoveryCode(user_id=user.id, code_hash="d" * 64))
    db.flush()
    db.expire_all()
    row = db.query(m.RecoveryCode).one()
    assert (row.code_hash, row.used_at) == ("d" * 64, None) and row.created_at is not None
    assert {c.name for c in m.RecoveryCode.__table__.columns} == {
        "id", "user_id", "code_hash", "created_at", "used_at"}


def test_one_account_per_address_holds_at_head(eng):
    """Focused review L1: SQLite cannot reflect an expression index, so
    `alembic check` cannot see it go - and a batch migration that rebuilds
    users (any alter_column on SQLite) drops uq_users_email_lower silently.
    Whichever migration touches users next must re-create it; this fails if
    it does not."""
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError
    migrate_to_head(eng)
    with eng.connect() as c:
        assert c.execute(text("SELECT count(*) FROM sqlite_master WHERE type = 'index' "
                              "AND name = 'uq_users_email_lower'")).scalar() == 1
    with pytest.raises(IntegrityError), eng.begin() as c:
        c.execute(text("INSERT INTO users (id, email, role, status, created_at) VALUES "
                       "('a', 'Bob@acme.test', 'operator', 'active', '2026-09-28'), "
                       "('b', 'bob@acme.test', 'operator', 'active', '2026-09-28')"))


def test_the_models_and_the_migration_build_the_same_local_runs_tables(eng, tmp_path):
    """Phase 9c, S2: the local runs' three tables, built or migrated, are the same - each index under its own
    name in both (BD-22), each key with its ON DELETE rule, the JSON columns, every time a TIMESTAMP."""
    import re
    shapes = _built_and_migrated_alike(eng, tmp_path, cases.RUN_TABLES)
    for table, names in cases.RUN_INDEXES.items():
        assert {re.search(r"INDEX (\w+) ON", sql).group(1) for sql in shapes[table][2]} == names, table
    assert [sql for sql in shapes["sim_messages"][2] if sql.startswith("CREATE UNIQUE")] == [
        "CREATE UNIQUE INDEX uq_sim_messages_campaign_employee ON sim_messages (campaign_id, employee_id)"]
    assert [c[:3] for c in shapes["sim_messages"][0] if c[0] in ("body", "sent_at")] == [
        ("body", "JSON", False), ("sent_at", "DATETIME", False)]
    assert [c[:3] for c in shapes["ai_drafts"][0] if c[0] in ("content", "events_used", "usage")] == [
        ("content", "JSON", True), ("events_used", "JSON", False), ("usage", "JSON", True)]
