"""Checks of the accounts migration (Phase 5b-1) that run on SQLite
(test_accounts_schema.py) and on Postgres (test_postgres.py) alike.

Each takes an engine on an EMPTY database or schema, migrates it with Alembic
and asserts; the revision is named, not "head", so a later migration never
changes what these prove.
"""
import json
import logging
from datetime import datetime, timezone

from alembic import command
from sqlalchemy import inspect, text

from app.api.security import hash_password, verify_password
from app.db import legacy_schema
from app.db.migrate import alembic_config

ACCOUNTS = "c5d6e7f8a9b0"
ADDRESSES = "d6e7f8a9b0c1"

# the demo logins the old seed created (passwords published in the README and
# on the console's sign-in page), in every spelling a hand-made copy might use
DEMO = ("admin+1a2b3c4d@demo.local", "Operator+1a2b3c4d@Demo.Local", " viewer@DEMO.LOCAL ")
# look-alikes that are NOT the demo domain
KEPT = ("owner@acme.test", "someone@demo.local.example.com", "me@notdemo.local")

_NOW = datetime(2026, 9, 27, 12, 0, tzinfo=timezone.utc)


def _upgrade(eng, revision):
    with eng.connect() as c:
        command.upgrade(alembic_config(c), revision)
        c.commit()


def _downgrade(eng, revision):
    with eng.connect() as c:
        command.downgrade(alembic_config(c), revision)
        c.commit()


def _add_tenant(c):
    c.execute(text("INSERT INTO tenants (id, name, created_at) VALUES ('t1', 'Acme', :now)"),
              {"now": _NOW})


def _add_user(c, uid, email, password_hash, **extra):
    cols = {"id": uid, "tenant_id": "t1", "email": email, "password_hash": password_hash,
            "role": "org_admin", "created_at": _NOW, **extra}
    c.execute(text(f"INSERT INTO users ({', '.join(cols)}) "
                   f"VALUES ({', '.join(':' + k for k in cols)})"), cols)


class _Records(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.records = []

    def emit(self, record):
        self.records.append(record)


def _detail(value):
    return value if isinstance(value, dict) else json.loads(value)   # Postgres decodes JSON


def _audit(c, action):
    return [(r.tenant_id, r.actor, _detail(r.detail)) for r in c.execute(text(
        "SELECT tenant_id, actor, detail FROM audit_log WHERE action = :a"), {"a": action})]


def demo_logins_are_removed_and_real_accounts_stay_usable(eng):
    """Decision F: the migration deletes every @demo.local login (any case,
    stray spaces) and nothing else; the accounts it keeps become active,
    unconfirmed (made before confirmation existed), passwords untouched."""
    _upgrade(eng, legacy_schema.LEGACY_BASELINE)
    pw = hash_password("an-existing-password")
    with eng.begin() as c:
        _add_tenant(c)
        for i, email in enumerate(DEMO + KEPT):
            _add_user(c, f"u{i}", email, pw)
    told = _Records()
    logger = logging.getLogger("phishawareness.migrations")
    logger.addHandler(told)
    try:
        _upgrade(eng, ACCOUNTS)
    finally:
        logger.removeHandler(told)
    assert [r.levelno for r in told.records] == [logging.WARNING]   # the operator is told
    assert "removed 3 demo login(s)" in told.records[0].getMessage()
    with eng.connect() as c:
        rows = c.execute(text("SELECT email, status, confirmed_at, password_hash FROM users")).all()
        assert sorted(r.email for r in rows) == sorted(KEPT)
        assert {(r.status, r.confirmed_at, r.password_hash) for r in rows} == {("active", None, pw)}
        assert _audit(c, "remove_demo_accounts") == [
            (None, "system:migration", {"count": 3, "emails": sorted(DEMO)})]


def a_database_without_demo_logins_gets_no_audit_row(eng):
    _upgrade(eng, ACCOUNTS)
    with eng.connect() as c:
        assert _audit(c, "remove_demo_accounts") == []


def downgrade_keeps_only_what_the_old_schema_can_hold(eng):
    """The old schema has no invited or disabled accounts: an invited one (no
    password yet) is deleted, a disabled one keeps its row but gets a hash no
    password matches - it must not become usable again. Then the database is
    exactly the frozen baseline."""
    _upgrade(eng, ACCOUNTS)
    pw = hash_password("the-old-password")
    with eng.begin() as c:
        _add_tenant(c)
        _add_user(c, "u-active", "active@acme.test", pw, status="active", confirmed_at=_NOW)
        _add_user(c, "u-invited", "invited@acme.test", None, status="invited")
        _add_user(c, "u-disabled", "disabled@acme.test", pw, status="disabled")
        c.execute(text(
            "INSERT INTO account_links (id, user_id, purpose, token_hash, created_at, "
            "expires_at) VALUES ('l1', 'u-invited', 'invite', :h, :now, :now)"),
            {"h": "0" * 64, "now": _NOW})
    _downgrade(eng, legacy_schema.LEGACY_BASELINE)
    with eng.connect() as c:
        hashes = dict(c.execute(text("SELECT email, password_hash FROM users")).all())
        assert set(hashes) == {"active@acme.test", "disabled@acme.test"}
        assert hashes["active@acme.test"] == pw
        assert not verify_password("the-old-password", hashes["disabled@acme.test"])
        assert _audit(c, "downgrade_accounts") == [
            (None, "system:migration", {"removed_without_password": ["invited@acme.test"],
                                        "locked": ["disabled@acme.test"]})]
        assert legacy_schema.differences(c) == []
        assert not {"account_links", "setup_codes"} & set(inspect(c).get_table_names())


def a_downgraded_disabled_account_stays_disabled_after_upgrade(eng):
    """Review CR-M1 / DB-M1: the downgrade can only LOCK a disabled account
    (the old schema has no status); upgrading again must not make it active
    through the column default - e.g. a super administrator replaced by a
    recovery would come back and could reset its password."""
    _upgrade(eng, ACCOUNTS)
    pw = hash_password("the-old-password")
    with eng.begin() as c:
        _add_tenant(c)
        _add_user(c, "u-active", "active@acme.test", pw, status="active", confirmed_at=_NOW)
        _add_user(c, "u-gone", "replaced@acme.test", pw, tenant_id=None, role="super_admin",
                  status="disabled", confirmed_at=_NOW)
    _downgrade(eng, legacy_schema.LEGACY_BASELINE)
    told = _Records()
    logger = logging.getLogger("phishawareness.migrations")
    logger.addHandler(told)
    try:
        _upgrade(eng, ACCOUNTS)
    finally:
        logger.removeHandler(told)
    with eng.connect() as c:
        status = dict(c.execute(text("SELECT email, status FROM users")).all())
        assert status == {"active@acme.test": "active", "replaced@acme.test": "disabled"}
        assert _audit(c, "keep_locked_accounts_disabled") == [
            (None, "system:migration", {"emails": ["replaced@acme.test"]})]
    assert [r.levelno for r in told.records] == [logging.WARNING]
    assert "1 account(s) locked by an earlier downgrade stay disabled" in told.records[0].getMessage()



def addresses_that_differ_only_in_case_are_refused_and_nothing_changes(eng):
    """Review DB-M4: before 5b-1 an address was stored as typed and compared
    exactly, so an old database may hold Bob@x and bob@x - sign-in then finds
    one of them and never the other. The migration stops and names them."""
    import pytest
    _upgrade(eng, ACCOUNTS)
    pw = hash_password("the-old-password")
    with eng.begin() as c:
        _add_tenant(c)
        _add_user(c, "u1", "Bob@acme.test", pw, status="active")
        _add_user(c, "u2", "bob@ACME.test", pw, status="active")
    with pytest.raises(Exception, match="bob@acme.test"):
        _upgrade(eng, ADDRESSES)
    with eng.connect() as c:
        assert c.execute(text("SELECT version_num FROM alembic_version")).scalar() == ACCOUNTS
        assert "uq_users_email_lower" not in {i["name"] for i in inspect(c).get_indexes("users")}
        assert c.execute(text("SELECT count(*) FROM users")).scalar() == 2


def one_account_per_address_whatever_its_case(eng):
    import pytest
    from sqlalchemy.exc import IntegrityError
    _upgrade(eng, ADDRESSES)
    pw = hash_password("the-old-password")
    with eng.begin() as c:
        _add_tenant(c)
        _add_user(c, "u1", "Bob@acme.test", pw, status="active")
    with pytest.raises(IntegrityError), eng.begin() as c:
        _add_user(c, "u2", "bob@acme.test", pw, status="active")
    _downgrade(eng, ACCOUNTS)                  # and back: the index goes
    with eng.connect() as c:
        assert "uq_users_email_lower" not in {i["name"] for i in inspect(c).get_indexes("users")}
