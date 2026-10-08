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
