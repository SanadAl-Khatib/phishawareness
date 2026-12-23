"""Checks of the accounts migrations (Phase 5b-1; the sign-in sessions of
Phase 6a-1) that run on SQLite (test_accounts_schema.py) and on Postgres
(test_postgres.py) alike.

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

BEFORE_SECRETS = "f6a7b8c9d0e1"
SECRETS_ENCRYPTED = "a7b8c9d0e1f2"
ACCOUNTS = "c5d6e7f8a9b0"
ADDRESSES = "d6e7f8a9b0c1"
SESSIONS = "e7f8a9b0c1d2"
SERVICE_TOKENS = "f8a9b0c1d2e3"
TWO_STEP = "a9b0c1d2e3f4"
LOCK_LADDER = "b0c1d2e3f4a5"
WAITING_KEY = "c1d2e3f4a5b6"
NEW_DEVICES = "d2e3f4a5b6c7"
LIST_INDEXES = "e3f4a5b6c7d8"
COUNTRY_LOOKUP_DAYS = "a5b6c7d8e9f0"
PORTAL_READS = "b6c7d8e9f0a1"
CAMPAIGN_ALERTS_SEEN = "c7d8e9f0a1b2"
SCORES_ENGAGED = "d8e9f0a1b2c3"
AI_PROVIDER = "e9f0a1b2c3d4"          # Phase 9c, S1: the AI provider's three tables
LOCAL_RUNS = "f0a1b2c3d4e5"           # Phase 9c, S2: the local runs' three tables
NEW_MODEL_DEFAULT = "a2b3c4d5e6f7"    # Phase 9c, F-a: a new AI provider row starts with Claude Sonnet 5.5

# the demo logins the old seed created (passwords published in the README and
# on the console's sign-in page), in every spelling a hand-made copy might use
DEMO = ("admin+1a2b3c4d@demo.local", "Operator+1a2b3c4d@Demo.Local", " viewer@DEMO.LOCAL ")
# look-alikes that are NOT the demo domain
KEPT = ("owner@acme.test", "someone@demo.local.example.com", "me@notdemo.local")

_NOW = datetime(2026, 9, 27, 12, 0, tzinfo=timezone.utc)
# the end of a sign-in still running when a migration runs (it reads the real clock)
_LATER = datetime(2099, 1, 1, tzinfo=timezone.utc)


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


def _add_session(c, sid, user_id, app="console", stage="active", **extra):
    cols = {"id": sid, "user_id": user_id, "app": app, "stage": stage,
            "token_hash": sid.ljust(64, "0"), "created_at": _NOW, "last_seen_at": _NOW,
            "expires_at": _NOW, **extra}
    c.execute(text(f"INSERT INTO auth_sessions ({', '.join(cols)}) "
                   f"VALUES ({', '.join(':' + k for k in cols)})"), cols)


def _add_audit(c, aid, **extra):
    cols = {"id": aid, "tenant_id": "t1", "actor": "one@acme.test", "action": "kept",
            "created_at": _NOW, **extra}
    c.execute(text(f"INSERT INTO audit_log ({', '.join(cols)}) "
                   f"VALUES ({', '.join(':' + k for k in cols)})"), cols)


def one_active_session_per_person_per_app(eng):
    """Phase 6a-1 (decision "Sessions"): the database itself holds each person
    to ONE active, unrevoked session per app, so two sign-ins racing each other
    can never both end up active. A revoked row, the other app, a sign-in
    still waiting for its second step and other people do not count; and a
    token hash belongs to one row only."""
    import pytest
    from sqlalchemy.exc import IntegrityError
    _upgrade(eng, SESSIONS)
    with eng.begin() as c:
        _add_tenant(c)
        _add_user(c, "u1", "one@acme.test", "x", status="active")
        _add_user(c, "u2", "two@acme.test", "x", status="active")
        _add_session(c, "s-live", "u1")
        _add_session(c, "s-old", "u1", revoked_at=_NOW, revoked_reason="signed_in_elsewhere")
        _add_session(c, "s-portal", "u1", app="portal_admin")
        _add_session(c, "s-pending", "u1", stage="pending")
        _add_session(c, "s-other", "u2")
    with pytest.raises(IntegrityError), eng.begin() as c:
        _add_session(c, "s-second", "u1")
    with pytest.raises(IntegrityError), eng.begin() as c:
        _add_session(c, "s-copy", "u2", stage="pending", token_hash="s-live".ljust(64, "0"))
    with eng.begin() as c:                     # once revoked, a new one may be active
        c.execute(text("UPDATE auth_sessions SET revoked_at = :now WHERE id = 's-live'"),
                  {"now": _NOW})
        _add_session(c, "s-new", "u1")
    with eng.connect() as c:
        failures = c.execute(text("SELECT mfa_failures FROM auth_sessions WHERE id = 's-new'"))
        assert failures.scalar() == 0


def sessions_go_with_their_user_and_audit_rows_keep_theirs(eng):
    """A person's sessions are deleted with them; an audit row keeps the id of
    the session that wrote it - with no foreign key, so old sessions can be
    deleted (90-day retention, Phase 7) without touching the audit history."""
    _upgrade(eng, SESSIONS)
    with eng.begin() as c:
        _add_tenant(c)
        _add_user(c, "u1", "one@acme.test", "x", status="active")
        _add_session(c, "s1", "u1")
        _add_audit(c, "a1", session_id="s1", ip="203.0.113.9", user_agent="Firefox/131")
        c.execute(text("DELETE FROM users WHERE id = 'u1'"))
    with eng.connect() as c:
        assert c.execute(text("SELECT count(*) FROM auth_sessions")).scalar() == 0
        kept = c.execute(text("SELECT session_id, ip, user_agent FROM audit_log")).one()
        assert tuple(kept) == ("s1", "203.0.113.9", "Firefox/131")


def the_sessions_downgrade_keeps_the_audit_history(eng):
    """downgrade(): auth_sessions and the three audit columns go; every audit
    row, the audit log's tenant foreign key and its index stay (SQLite rebuilds
    the table to drop a column) - and it upgrades again."""
    _upgrade(eng, SESSIONS)
    with eng.begin() as c:
        _add_tenant(c)
        _add_audit(c, "a1", session_id="s1", ip="203.0.113.9", user_agent="Firefox/131")
    _downgrade(eng, ADDRESSES)
    with eng.connect() as c:
        insp = inspect(c)
        assert "auth_sessions" not in insp.get_table_names()
        columns = {col["name"] for col in insp.get_columns("audit_log")}
        assert columns == {"id", "tenant_id", "actor", "action", "detail", "created_at"}
        fks = [(fk["name"], fk["referred_table"]) for fk in insp.get_foreign_keys("audit_log")]
        assert fks == [("fk_audit_log_tenant_id_tenants", "tenants")]
        assert "ix_audit_log_tenant_id" in {ix["name"] for ix in insp.get_indexes("audit_log")}
        rows = [tuple(r) for r in c.execute(text("SELECT id, tenant_id, action FROM audit_log"))]
        assert rows == [("a1", "t1", "kept")]
    _upgrade(eng, SESSIONS)


def service_tokens_are_unique_and_go_with_their_organisation(eng):
    """Phase 6a-1 (Gate 1 Q4): one row per token hash; an organisation's
    tokens are deleted with it; the downgrade drops them all."""
    import pytest
    from sqlalchemy.exc import IntegrityError
    _upgrade(eng, SERVICE_TOKENS)
    row = {"id": "k1", "tenant_id": "t1", "name": "nightly", "token_hash": "a" * 64,
           "scopes": '["events:write"]', "created_at": _NOW, "expires_at": _NOW}
    insert = text("INSERT INTO service_tokens (id, tenant_id, name, token_hash, scopes, "
                  "created_at, expires_at) VALUES (:id, :tenant_id, :name, :token_hash, "
                  ":scopes, :created_at, :expires_at)")
    with eng.begin() as c:
        _add_tenant(c)
        c.execute(insert, row)
    with pytest.raises(IntegrityError), eng.begin() as c:
        c.execute(insert, {**row, "id": "k2"})
    with eng.begin() as c:
        c.execute(text("DELETE FROM tenants WHERE id = 't1'"))
    with eng.connect() as c:
        assert c.execute(text("SELECT count(*) FROM service_tokens")).scalar() == 0
    _downgrade(eng, SESSIONS)
    with eng.connect() as c:
        assert "service_tokens" not in inspect(c).get_table_names()


def _insert(c, table, cols):
    c.execute(text(f"INSERT INTO {table} ({', '.join(cols)}) "
                   f"VALUES ({', '.join(':' + k for k in cols)})"), cols)


def _add_totp(c, tid, user_id, **extra):
    _insert(c, "user_totp", {"id": tid, "user_id": user_id, "created_at": _NOW, **extra})


def _add_recovery_code(c, rid, user_id, code_hash="a" * 64, **extra):
    _insert(c, "recovery_codes", {"id": rid, "user_id": user_id, "code_hash": code_hash,
                                  "created_at": _NOW, **extra})


def one_authenticator_per_person_and_each_recovery_code_once(eng):
    """Phase 6b (decision "2FA"): a person has at most ONE authenticator row,
    and a recovery code is theirs once; a new row has nothing confirmed, no
    code used and no failure counted; both tables go with the account; the
    downgrade drops them - and it upgrades again."""
    import pytest
    from sqlalchemy.exc import IntegrityError
    _upgrade(eng, TWO_STEP)
    with eng.begin() as c:
        _add_tenant(c)
        _add_user(c, "u1", "one@acme.test", "x", status="active")
        _add_user(c, "u2", "two@acme.test", "x", status="active")
        _add_totp(c, "k1", "u1")
        _add_totp(c, "k2", "u2")
        _add_recovery_code(c, "r1", "u1")
        _add_recovery_code(c, "r2", "u1", code_hash="b" * 64)
        _add_recovery_code(c, "r3", "u2")              # another person's: their own row
    with pytest.raises(IntegrityError), eng.begin() as c:
        _add_totp(c, "k3", "u1")
    with pytest.raises(IntegrityError), eng.begin() as c:
        _add_recovery_code(c, "r4", "u1")
    with pytest.raises(IntegrityError), eng.begin() as c:
        _add_totp(c, "k4", "nobody")
    with eng.connect() as c:
        new = c.execute(text(
            "SELECT secret, confirmed_at, last_used_step, pending_secret, pending_session_id, "
            "failed_count, failed_since, locked_until FROM user_totp WHERE id = 'k1'")).one()
        assert tuple(new) == (None, None, None, None, None, 0, None, None)
        assert c.execute(text("SELECT used_at FROM recovery_codes WHERE id = 'r1'")).scalar() is None
    with eng.begin() as c:
        c.execute(text("DELETE FROM users WHERE id = 'u1'"))
    with eng.connect() as c:
        assert c.execute(text("SELECT user_id FROM user_totp")).scalars().all() == ["u2"]
        assert c.execute(text("SELECT id FROM recovery_codes")).scalars().all() == ["r3"]
    _downgrade(eng, SERVICE_TOKENS)
    with eng.connect() as c:
        assert not {"user_totp", "recovery_codes"} & set(inspect(c).get_table_names())
        assert c.execute(text("SELECT count(*) FROM users")).scalar() == 1
    _upgrade(eng, TWO_STEP)


def the_two_step_upgrade_ends_every_running_sign_in(eng):
    """Phase 6b Gate 1 Q4: from this upgrade on every account signs in with a
    code. The sign-ins made with a password alone end with it - finished or
    not, console or portal - so everyone signs in again and sets two-step
    sign-in up; one that had ended keeps its own reason, time and successor,
    and one whose time was up keeps its row as it is and is not counted
    (review P7). The operator is told, and the install's audit log says how
    many."""
    _upgrade(eng, SERVICE_TOKENS)
    with eng.begin() as c:
        _add_tenant(c)
        _add_user(c, "u1", "one@acme.test", "x", status="active")
        _add_user(c, "u2", "two@acme.test", "x", status="active")
        _add_session(c, "s-console", "u1", expires_at=_LATER)
        _add_session(c, "s-portal", "u1", app="portal_admin", expires_at=_LATER)
        _add_session(c, "s-pending", "u2", stage="pending", expires_at=_LATER)
        _add_session(c, "s-expired", "u2")                 # its time was up: never revoked, not running
        _add_session(c, "s-old", "u2", revoked_at=_NOW, revoked_reason="signed_in_elsewhere",
                     replaced_by="s-newer", expires_at=_LATER)    # ended early: its time not up
    told = _Records()
    logger = logging.getLogger("phishawareness.migrations")
    logger.addHandler(told)
    try:
        _upgrade(eng, TWO_STEP)
    finally:
        logger.removeHandler(told)
    assert [r.levelno for r in told.records] == [logging.WARNING]
    assert "ended 3 sign-in(s)" in told.records[0].getMessage()
    with eng.connect() as c:
        ended = c.execute(text(
            "SELECT id FROM auth_sessions WHERE revoked_reason = 'signed_out' "
            "AND revoked_at > created_at AND replaced_by IS NULL ORDER BY id")).scalars().all()
        assert ended == ["s-console", "s-pending", "s-portal"]
        kept = c.execute(text(
            "SELECT id FROM auth_sessions WHERE revoked_reason = 'signed_in_elsewhere' "
            "AND revoked_at = created_at AND replaced_by = 's-newer'")).scalars().all()
        assert kept == ["s-old"]
        assert c.execute(text("SELECT revoked_at, revoked_reason FROM auth_sessions "
                              "WHERE id = 's-expired'")).one() == (None, None)
        assert _audit(c, "end_sign_ins_for_two_step") == [
            (None, "system:migration", {"count": 3})]


def an_upgrade_with_no_running_sign_in_says_nothing(eng):
    _upgrade(eng, SERVICE_TOKENS)
    with eng.begin() as c:
        _add_tenant(c)
        _add_user(c, "u1", "one@acme.test", "x", status="active")
        _add_session(c, "s-old", "u1", revoked_at=_NOW, revoked_reason="signed_out")
        _add_session(c, "s-expired", "u1")                 # its time was up: nothing to end (review P7)
    told = _Records()
    logger = logging.getLogger("phishawareness.migrations")
    logger.addHandler(told)
    try:
        _upgrade(eng, TWO_STEP)
    finally:
        logger.removeHandler(told)
    assert told.records == []
    with eng.connect() as c:
        assert _audit(c, "end_sign_ins_for_two_step") == []


def the_lock_ladder_starts_every_account_at_zero(eng):
    """Phase 6b review S1: wrong codes are also counted over a day, and a lock
    that follows another lasts longer. Every account starts at zero; what
    was counted before the upgrade - and a lock that is running - stays as
    it is. The downgrade drops the three columns and keeps the rows."""
    _upgrade(eng, TWO_STEP)
    with eng.begin() as c:
        _add_tenant(c)
        _add_user(c, "u1", "one@acme.test", "x", status="active")
        _add_user(c, "u2", "two@acme.test", "x", status="active")
        _add_totp(c, "k1", "u1", failed_count=10, failed_since=_NOW, locked_until=_NOW)
        _add_totp(c, "k2", "u2")
    _upgrade(eng, LOCK_LADDER)
    with eng.connect() as c:
        rows = c.execute(text(
            "SELECT id, failed_count, failed_since IS NOT NULL, locked_until IS NOT NULL, "
            "failed_day_count, failed_day_since, lock_level FROM user_totp ORDER BY id")).all()
        assert [tuple(r) for r in rows] == [("k1", 10, True, True, 0, None, 0),
                                            ("k2", 0, False, False, 0, None, 0)]
    with eng.begin() as c:                              # a new row: the same zeros
        _add_user(c, "u3", "three@acme.test", "x", status="active")
        _add_totp(c, "k3", "u3")
        c.execute(text("UPDATE user_totp SET failed_day_count = 7, lock_level = 2 WHERE id = 'k2'"))
    with eng.connect() as c:
        assert tuple(c.execute(text(
            "SELECT failed_day_count, failed_day_since, lock_level FROM user_totp "
            "WHERE id = 'k3'")).one()) == (0, None, 0)
    _downgrade(eng, TWO_STEP)
    with eng.connect() as c:
        names = {col["name"] for col in inspect(c).get_columns("user_totp")}
        assert not {"failed_day_count", "failed_day_since", "lock_level"} & names
        assert c.execute(text("SELECT id, failed_count FROM user_totp ORDER BY id")).all() == [
            ("k1", 10), ("k2", 0), ("k3", 0)]
    _upgrade(eng, LOCK_LADDER)
    with eng.connect() as c:
        assert c.execute(text("SELECT lock_level FROM user_totp WHERE id = 'k2'")).scalar() == 0


def a_secret_waiting_at_the_upgrade_gets_no_start(eng):
    """Phase 6b review S2: a waiting secret waits half an hour and takes a few
    wrong codes. One that waits at the upgrade gets no start - the code then
    takes it for one whose time is up - and no wrong codes; everything else
    stays. The downgrade drops the two columns and keeps the rows."""
    _upgrade(eng, LOCK_LADDER)
    with eng.begin() as c:
        _add_tenant(c)
        _add_user(c, "u1", "one@acme.test", "x", status="active")
        _add_user(c, "u2", "two@acme.test", "x", status="active")
        _add_totp(c, "k1", "u1", pending_secret="sealed", pending_session_id="s1")
        _add_totp(c, "k2", "u2", failed_count=3)
    _upgrade(eng, WAITING_KEY)
    with eng.connect() as c:
        rows = c.execute(text(
            "SELECT id, pending_secret, pending_session_id, pending_since, pending_misses, failed_count "
            "FROM user_totp ORDER BY id")).all()
        assert [tuple(r) for r in rows] == [("k1", "sealed", "s1", None, 0, 0),
                                            ("k2", None, None, None, 0, 3)]
    with eng.begin() as c:                              # a new row: the same
        _add_user(c, "u3", "three@acme.test", "x", status="active")
        _add_totp(c, "k3", "u3")
        c.execute(text("UPDATE user_totp SET pending_misses = 4 WHERE id = 'k1'"))
    with eng.connect() as c:
        assert tuple(c.execute(text(
            "SELECT pending_since, pending_misses FROM user_totp WHERE id = 'k3'")).one()) == (None, 0)
    _downgrade(eng, LOCK_LADDER)
    with eng.connect() as c:
        names = {col["name"] for col in inspect(c).get_columns("user_totp")}
        assert not {"pending_since", "pending_misses"} & names
        assert c.execute(text("SELECT id, pending_session_id FROM user_totp ORDER BY id")).all() == [
            ("k1", "s1"), ("k2", None), ("k3", None)]
    _upgrade(eng, WAITING_KEY)
    with eng.connect() as c:
        assert c.execute(text("SELECT pending_misses FROM user_totp WHERE id = 'k1'")).scalar() == 0


# --- Phase 7a: new-device alerts -------------------------------------------------------
def _add_device(c, did, user_id, app="console", cookie_hash="d" * 64, **extra):
    _insert(c, "devices", {"id": did, "user_id": user_id, "app": app, "cookie_hash": cookie_hash,
                           "first_seen_at": _NOW, "last_seen_at": _NOW, **extra})


def _add_event(c, eid, user_id, kind="new_device", app="console", **extra):
    _insert(c, "sign_in_events", {"id": eid, "user_id": user_id, "app": app, "kind": kind,
                                  "created_at": _NOW, **extra})


def _add_network(c, nid, session_id, ip_prefix="203.0.113.0/24", **extra):
    _insert(c, "session_networks", {"id": nid, "session_id": session_id, "ip_prefix": ip_prefix,
                                    "first_seen_at": _NOW, **extra})


def _index_names(c, table):
    return {ix["name"] for ix in inspect(c).get_indexes(table)}


def one_device_row_per_person_app_and_cookie(eng):
    """Phase 7a (N2): a device is one row per person, app and device cookie -
    the same cookie may be another person's device too (a shared computer)
    and the other app's. Devices go with their person."""
    import pytest
    from sqlalchemy.exc import IntegrityError
    _upgrade(eng, NEW_DEVICES)
    with eng.begin() as c:
        _add_tenant(c)
        _add_user(c, "u1", "one@acme.test", "x", status="active")
        _add_user(c, "u2", "two@acme.test", "x", status="active")
        _add_device(c, "d1", "u1", ua_family="Firefox on Windows", ip_prefix="203.0.113.0/24")
        _add_device(c, "d2", "u1", app="portal_admin")          # the other app
        _add_device(c, "d3", "u2")                              # another person, the same browser
        _add_device(c, "d4", "u1", cookie_hash="e" * 64)        # another browser
    with pytest.raises(IntegrityError), eng.begin() as c:
        _add_device(c, "d5", "u1")
    with eng.connect() as c:
        assert {"uq_devices_user_app_cookie", "ix_devices_last_seen_at"} <= _index_names(c, "devices")
    with eng.begin() as c:
        c.execute(text("DELETE FROM users WHERE id = 'u1'"))
    with eng.connect() as c:
        assert [r[0] for r in c.execute(text("SELECT id FROM devices ORDER BY id"))] == ["d3"]


def sign_in_events_name_their_sign_in_without_a_link_and_go_with_their_person(eng):
    """Phase 7a (N8, N14, N20): an event names the sign-in it is about with
    no foreign key (sessions are deleted after 90 days); its count starts at
    one; it is not mailed, summarised, listed or reviewed until that is
    written. Events go with their person."""
    _upgrade(eng, NEW_DEVICES)
    with eng.begin() as c:
        _add_tenant(c)
        _add_user(c, "u1", "one@acme.test", "x", status="active")
        _add_user(c, "u2", "two@acme.test", "x", status="active")
        _add_event(c, "e1", "u1", session_id="no-such-session", ua_family="Firefox on Windows",
                   ip_prefix="203.0.113.0/24")
        _add_event(c, "e2", "u2", kind="code_lock", app="portal_admin", detail='{"at": "sign_in"}',
                   listed_at=_NOW, reviewed_at=_NOW, reviewed_by="admin@acme.test",
                   review_note="asked them - it was them")
    with eng.connect() as c:
        row = c.execute(text("SELECT count, notify_after, notified_at, summarised_at, listed_at, "
                             "reviewed_at, reviewed_by, review_note FROM sign_in_events "
                             "WHERE id = 'e1'")).one()
        assert tuple(row) == (1, None, None, None, None, None, None, None)
        assert {"ix_sign_in_events_user_kind", "ix_sign_in_events_created_at", "ix_sign_in_events_due",
                "ix_sign_in_events_to_review"} <= _index_names(c, "sign_in_events")
    with eng.begin() as c:
        c.execute(text("DELETE FROM users WHERE id = 'u1'"))
    with eng.connect() as c:
        assert [r[0] for r in c.execute(text("SELECT id FROM sign_in_events"))] == ["e2"]


def session_networks_are_one_per_session_and_network_and_go_with_their_session(eng):
    """Phase 7a (N19): the networks a session was asked about or confirmed
    on - one row per session and network, no wrong codes at first, only for
    a session that exists; they go with their session."""
    import pytest
    from sqlalchemy.exc import IntegrityError
    _upgrade(eng, NEW_DEVICES)
    with eng.begin() as c:
        _add_tenant(c)
        _add_user(c, "u1", "one@acme.test", "x", status="active")
        _add_session(c, "s1", "u1")
        _add_session(c, "s2", "u1", app="portal_admin")
        _add_network(c, "n1", "s1")
        _add_network(c, "n2", "s1", ip_prefix="2001:db8:1::/48", confirmed_at=_NOW)
        _add_network(c, "n3", "s2")
    with pytest.raises(IntegrityError), eng.begin() as c:
        _add_network(c, "n4", "s1")
    with pytest.raises(IntegrityError), eng.begin() as c:
        _add_network(c, "n5", "no-such-session")
    with eng.connect() as c:
        assert c.execute(text("SELECT misses FROM session_networks WHERE id = 'n1'")).scalar() == 0
        assert "uq_session_networks_session_prefix" in _index_names(c, "session_networks")
    with eng.begin() as c:
        c.execute(text("DELETE FROM auth_sessions WHERE id = 's1'"))
    with eng.connect() as c:
        assert [r[0] for r in c.execute(text("SELECT id FROM session_networks"))] == ["n3"]


def the_new_device_downgrade_drops_only_what_it_added(eng):
    """Phase 7a: the audit log gets an index on session_id (the super
    administrator's visit note looks rows up by session -
    oversight._noted_before; review FX14). downgrade():
    the three tables and that index go; every account, session and audit
    row stays - and it upgrades again."""
    _upgrade(eng, NEW_DEVICES)
    with eng.connect() as c:
        assert "ix_audit_log_session_id" in _index_names(c, "audit_log")
    with eng.begin() as c:
        _add_tenant(c)
        _add_user(c, "u1", "one@acme.test", "x", status="active")
        _add_session(c, "s1", "u1")
        _add_audit(c, "a1", session_id="s1")
        _add_device(c, "d1", "u1")
        _add_event(c, "e1", "u1", session_id="s1")
        _add_network(c, "n1", "s1")
    _downgrade(eng, WAITING_KEY)
    with eng.connect() as c:
        assert not {"devices", "sign_in_events", "session_networks"} & set(inspect(c).get_table_names())
        assert "ix_audit_log_session_id" not in _index_names(c, "audit_log")
        assert c.execute(text("SELECT session_id FROM audit_log")).scalar() == "s1"
        assert c.execute(text("SELECT count(*) FROM auth_sessions")).scalar() == 1
        assert c.execute(text("SELECT count(*) FROM users")).scalar() == 1
    _upgrade(eng, NEW_DEVICES)
    with eng.connect() as c:
        assert c.execute(text("SELECT count(*) FROM devices")).scalar() == 0
        assert "ix_audit_log_session_id" in _index_names(c, "audit_log")


def the_list_indexes_downgrade_drops_only_them(eng):
    """Phase 7a review DB2, DB5 (FX10, FX11): N12's throttle index on the audit
    log and the listed events' index. downgrade(): the two indexes go, every
    audit row and event stays - and it upgrades again."""
    _upgrade(eng, LIST_INDEXES)
    with eng.connect() as c:
        assert "ix_audit_log_tenant_action_created" in _index_names(c, "audit_log")
        assert "ix_sign_in_events_listed" in _index_names(c, "sign_in_events")
    with eng.begin() as c:
        _add_tenant(c)
        _add_user(c, "u1", "one@acme.test", "x", status="active")
        _add_audit(c, "a1", action="portal_security_alert")
        _add_event(c, "e1", "u1", listed_at=_NOW)
    _downgrade(eng, NEW_DEVICES)
    with eng.connect() as c:
        assert "ix_audit_log_tenant_action_created" not in _index_names(c, "audit_log")
        assert "ix_sign_in_events_listed" not in _index_names(c, "sign_in_events")
        assert "ix_sign_in_events_to_review" in _index_names(c, "sign_in_events")      # 7a's own stays
        assert c.execute(text("SELECT count(*) FROM audit_log")).scalar() == 1
        assert c.execute(text("SELECT count(*) FROM sign_in_events")).scalar() == 1
    _upgrade(eng, LIST_INDEXES)
    with eng.connect() as c:
        assert "ix_audit_log_tenant_action_created" in _index_names(c, "audit_log")
        assert "ix_sign_in_events_listed" in _index_names(c, "sign_in_events")


# --- Phase 7b's review fixes -----------------------------------------------------------------
def _columns(c, table):
    return {col["name"] for col in inspect(c).get_columns(table)}


def the_portal_reads_downgrade_drops_only_them(eng):
    """Phase 7b review FX18 + FX27 (N501, N510): the setting row's
    portal_read_at - when its portal last read the setting; NULL, never noted,
    for every row the upgrade finds - and a full index on
    sign_in_allowances.user_id (the foreign key; its partial "active" index
    stays). downgrade(): the column and the index go, every setting and
    allowance stays - and it upgrades again, with nothing noted."""
    _upgrade(eng, COUNTRY_LOOKUP_DAYS)
    with eng.begin() as c:
        _add_tenant(c)
        _add_user(c, "u1", "one@acme.test", "x", status="active")
        _insert(c, "sign_in_countries", {"tenant_id": "t1", "mode": "block", "countries": '["FR"]',
                                         "time_zone": "Europe/Paris", "second_source": False,
                                         "updated_at": _NOW})
        _insert(c, "sign_in_allowances", {"id": "a1", "user_id": "u1", "scope": "any", "until": _NOW,
                                          "granted_by": "boss@acme.test", "created_at": _NOW})
    _upgrade(eng, PORTAL_READS)
    with eng.connect() as c:
        assert c.execute(text("SELECT portal_read_at FROM sign_in_countries")).scalar() is None
        assert {"ix_sign_in_allowances_user_id", "ix_sign_in_allowances_active"} <= _index_names(
            c, "sign_in_allowances")
    with eng.begin() as c:
        c.execute(text("UPDATE sign_in_countries SET portal_read_at = :now"), {"now": _NOW})
    _downgrade(eng, COUNTRY_LOOKUP_DAYS)
    with eng.connect() as c:
        assert "portal_read_at" not in _columns(c, "sign_in_countries")
        assert "ix_sign_in_allowances_user_id" not in _index_names(c, "sign_in_allowances")
        assert "ix_sign_in_allowances_active" in _index_names(c, "sign_in_allowances")     # 7b's own stays
        kept = c.execute(text("SELECT mode, time_zone FROM sign_in_countries")).one()
        assert tuple(kept) == ("block", "Europe/Paris")
        assert c.execute(text("SELECT id FROM sign_in_allowances")).scalars().all() == ["a1"]
    _upgrade(eng, PORTAL_READS)
    with eng.connect() as c:
        assert c.execute(text("SELECT portal_read_at FROM sign_in_countries")).scalar() is None
        assert "ix_sign_in_allowances_user_id" in _index_names(c, "sign_in_allowances")


# --- Phase 9b's fix pass (the manager's N2926) -----------------------------------------------------
def the_count_of_campaigns_engaged_starts_unknown_and_its_downgrade_drops_only_it(eng):
    """Phase 9b's fix pass (N2926 - the manager's F2): employee_scores.campaigns_engaged - of the person's
    scored campaigns, those engaged with, stored with the scores at each recompute. NULL - not known - in
    every row the upgrade finds: the portal's sync then goes by campaigns_scored until the organisation's
    next recompute (N2921). downgrade(): the column goes; every stored score stays, and so does the one
    row a person (its unique index) - and it upgrades again, the count unknown."""
    _upgrade(eng, CAMPAIGN_ALERTS_SEEN)
    with eng.begin() as c:
        _add_tenant(c)
        _insert(c, "employees", {"id": "e1", "tenant_id": "t1", "full_name": "Ann", "email": "ann@acme.test",
                                 "department": "Finance", "job_title": "Clerk", "created_at": _NOW})
        _insert(c, "employee_scores", {"id": "s1", "tenant_id": "t1", "employee_id": "e1", "hrs": 60.0,
                                       "hrs_band": "High", "susceptibility_index": 40.0, "org_risk": 60.0,
                                       "campaigns_scored": 3, "summary": "kept", "computed_at": _NOW})
    _upgrade(eng, SCORES_ENGAGED)
    with eng.connect() as c:
        found = c.execute(text("SELECT campaigns_scored, campaigns_engaged FROM employee_scores")).one()
        assert tuple(found) == (3, None)
    with eng.begin() as c:
        c.execute(text("UPDATE employee_scores SET campaigns_engaged = 2"))
    _downgrade(eng, CAMPAIGN_ALERTS_SEEN)
    with eng.connect() as c:
        assert "campaigns_engaged" not in _columns(c, "employee_scores")
        kept = c.execute(text("SELECT id, employee_id, hrs, hrs_band, campaigns_scored, summary "
                              "FROM employee_scores")).one()
        assert tuple(kept) == ("s1", "e1", 60.0, "High", 3, "kept")
        assert "uq_employee_scores_tenant_employee" in _index_names(c, "employee_scores")
    _upgrade(eng, SCORES_ENGAGED)
    with eng.connect() as c:
        assert c.execute(text("SELECT campaigns_engaged FROM employee_scores")).scalar() is None
        assert "uq_employee_scores_tenant_employee" in _index_names(c, "employee_scores")


# --- Phase 9c, S1: the AI provider (PLAN_PHASE9C_BUILD.md section 3, migration 1) ---------------------
def _foreign_keys(c, table):
    return sorted((tuple(k["constrained_columns"]), k["referred_table"], tuple(k["referred_columns"]),
                   k["options"].get("ondelete")) for k in inspect(c).get_foreign_keys(table))


def _counts(c, *tables):
    return [c.execute(text(f"SELECT count(*) FROM {t}")).scalar() for t in tables]


def _under_another_key(value: str) -> str:
    """`value` encrypted under a key this server does not hold - as a test's key or an older install's
    leaves it."""
    from cryptography.fernet import Fernet
    return Fernet(Fernet.generate_key()).encrypt(value.encode()).decode()


AI_TABLES = ("ai_provider", "ai_provider_tenants", "ai_days")


def the_ai_provider_tables_and_their_downgrade_drop_only_them(eng):
    """Phase 9c, S1 (section 3; SR-12, BD-25): ai_provider - one row for the whole install, whose id is always
    "install" (a second first save meets the primary key), with the model and the three caps as its defaults;
    ai_provider_tenants - one tick an organisation, of an organisation that exists, gone with it; ai_days -
    one row a (UTC) day, its counts starting at 0. downgrade(): the three tables go - without decrypting the
    key, stored here under a key this server does not hold (a decrypting downgrade stopped the cycle on rows
    saved under a test key)
    - and every organisation, account, campaign and stored score stays; it upgrades again, empty."""
    from datetime import date

    import pytest
    from sqlalchemy.exc import IntegrityError
    _upgrade(eng, SCORES_ENGAGED)
    with eng.begin() as c:
        _add_tenant(c)                                                    # t1
        _insert(c, "tenants", {"id": "t2", "name": "Beta", "created_at": _NOW})
        _add_user(c, "u1", "one@acme.test", "x", status="active")
        _insert(c, "campaigns", {"id": "c1", "tenant_id": "t1", "name": "Spring", "tier": 2,
                                 "status": "running",
                                 "attack_vector": "credential_harvest", "created_at": _NOW})
        _insert(c, "employees", {"id": "e1", "tenant_id": "t1", "full_name": "Ann", "email": "ann@acme.test",
                                 "department": "Finance", "job_title": "Clerk", "created_at": _NOW})
        _insert(c, "employee_scores", {"id": "s1", "tenant_id": "t1", "employee_id": "e1", "hrs": 60.0,
                                       "hrs_band": "High", "susceptibility_index": 40.0, "org_risk": 60.0,
                                       "campaigns_scored": 3, "campaigns_engaged": 2, "computed_at": _NOW})
    _upgrade(eng, AI_PROVIDER)
    with eng.connect() as c:
        assert set(AI_TABLES) <= set(inspect(c).get_table_names())
        assert [inspect(c).get_pk_constraint(t)["constrained_columns"] for t in AI_TABLES] == [
            ["id"], ["tenant_id"], ["day"]]
        assert _foreign_keys(c, "ai_provider") == [] and _foreign_keys(c, "ai_days") == []
        assert _foreign_keys(c, "ai_provider_tenants") == [(("tenant_id",), "tenants", ("id",), "CASCADE")]
    key = _under_another_key("sk-ant-api03-" + "k" * 90)
    with eng.begin() as c:
        _insert(c, "ai_provider", {"id": "install", "api_key": key, "updated_at": _NOW})
        for tenant in ("t1", "t2"):
            _insert(c, "ai_provider_tenants", {"tenant_id": tenant, "ticked_at": _NOW,
                                               "ticked_by": "root@acme.test"})
        _insert(c, "ai_days", {"day": date(2026, 12, 19)})
    with eng.connect() as c:
        row = c.execute(text("SELECT provider, model, per_run_cap, daily_draft_cap, daily_cost_cap_cents, "
                             "api_key, key_set_at, last_test_at, call_slot_a_at, call_slot_b_at "
                             "FROM ai_provider")).one()
        assert tuple(row) == ("anthropic", "claude-opus-5-5", 10, 50, 500, key, None, None, None, None)
        day = c.execute(text("SELECT drafts, cost_micro_usd, reserved_micro_usd FROM ai_days")).one()
        assert tuple(day) == (0, 0, 0)
    tick = {"ticked_at": _NOW, "ticked_by": "x"}
    for table, cols in (("ai_provider", {"id": "install", "updated_at": _NOW}),      # one row, the install's
                        ("ai_provider_tenants", {"tenant_id": "t1", **tick}),          # one tick a tenant
                        ("ai_provider_tenants", {"tenant_id": "gone", **tick}),        # of a real one
                        ("ai_days", {"day": date(2026, 12, 19)})):                           # one row a day
        with pytest.raises(IntegrityError), eng.begin() as c:
            _insert(c, table, cols)
    with eng.begin() as c:
        c.execute(text("DELETE FROM tenants WHERE id = 't2'"))             # its tick goes with it
    with eng.connect() as c:
        assert c.execute(text("SELECT tenant_id FROM ai_provider_tenants")).scalars().all() == ["t1"]
    _downgrade(eng, SCORES_ENGAGED)
    with eng.connect() as c:
        assert not set(AI_TABLES) & set(inspect(c).get_table_names())
        assert _counts(c, "tenants", "users", "campaigns", "employees") == [1, 1, 1, 1]
        kept = c.execute(text("SELECT id, hrs, campaigns_scored, campaigns_engaged "
                              "FROM employee_scores")).one()
        assert tuple(kept) == ("s1", 60.0, 3, 2)
    _upgrade(eng, AI_PROVIDER)
    with eng.connect() as c:
        assert _counts(c, *AI_TABLES) == [0, 0, 0]


# --- Phase 9c, S2: the local runs (PLAN_PHASE9C_BUILD.md section 3, migration 2) ---------------------
RUN_TABLES = ("sim_runs", "ai_drafts", "sim_messages")
# BD-22: an index on each key a cascade or a read searches by - never one repeating a composite's first column
# (the one message a person and run covers sim_messages.campaign_id); the same names in the models
RUN_INDEXES = {
    "sim_runs": {"ix_sim_runs_tenant_id"},
    "ai_drafts": {"ix_ai_drafts_campaign_id", "ix_ai_drafts_tenant_id", "ix_ai_drafts_kept_from_id"},
    "sim_messages": {"uq_sim_messages_campaign_employee", "ix_sim_messages_target_id",
                     "ix_sim_messages_employee_id", "ix_sim_messages_draft_id"},
}
_BODY = '{"greeting": "Hello Ann", "paragraphs": ["Please check."], "button_label": "Open", "sign_off": "IT"}'


def _add_person(c, eid):
    _insert(c, "employees", {"id": eid, "tenant_id": "t1", "full_name": eid.title(),
                             "email": f"{eid}@acme.test",
                             "department": "Finance", "job_title": "Clerk", "created_at": _NOW})


def _add_campaign(c, cid, **extra):
    _insert(c, "campaigns", {"id": cid, "tenant_id": "t1", "name": cid, "tier": 2, "status": "running",
                             "attack_vector": "credential_harvest", "created_at": _NOW, **extra})


def _add_target(c, target, cid, eid, rid):
    _insert(c, "campaign_targets", {"id": target, "tenant_id": "t1", "campaign_id": cid, "employee_id": eid,
                                    "assigned_vector": "credential_harvest", "effective_tier": 2,
                                    "gophish_rid": rid})


def _add_run(c, cid):
    _insert(c, "sim_runs", {"campaign_id": cid, "tenant_id": "t1", "created_at": _NOW,
                            "created_by": "op@acme.test"})


def _add_draft(c, did, cid, **extra):
    _insert(c, "ai_drafts", {"id": did, "tenant_id": "t1", "campaign_id": cid, "kind": "main", "tier": 2,
                             "vector": "credential_harvest", "provider": "anthropic", "status": "approved",
                             "events_used": "[]", "created_at": _NOW, "created_by": "op@acme.test", **extra})


def _add_message(c, mid, cid, target, eid, draft=None):
    _insert(c, "sim_messages", {"id": mid, "tenant_id": "t1", "campaign_id": cid, "target_id": target,
                                "employee_id": eid, "draft_id": draft, "sender_name": "IT Service Desk",
                                "sender_address": "it@acme.example", "subject": "Your mailbox", "body": _BODY,
                                "sent_at": _NOW})


def _a_local_run(c):
    """t1 with three people; "run" - a local run (its sim_runs row), two of them its targets with our rids,
    its approved draft d1 and a draft d2 kept from it, a message each; "gophish" - a GoPhish campaign whose
    target holds GoPhish's rid; an event of each."""
    _add_tenant(c)
    for eid in ("ann", "bob", "cy"):
        _add_person(c, eid)
    _add_campaign(c, "run")
    _add_campaign(c, "gophish", external_ref="7")
    _add_target(c, "t-ann", "run", "ann", "r" * 22)
    _add_target(c, "t-bob", "run", "bob", "s" * 22)
    _add_target(c, "t-gp", "gophish", "ann", "gophish-rid-1")
    for eid, cid in (("ann", "run"), ("ann", "gophish")):
        _insert(c, "interaction_events", {"id": f"ev-{cid}", "tenant_id": "t1", "campaign_id": cid,
                                          "employee_id": eid, "event_type": "clicked", "occurred_at": _NOW})
    _add_run(c, "run")
    _add_draft(c, "d1", "run")
    _add_draft(c, "d2", "run", status="ready", kept_from_id="d1", kept_from_at=_NOW)
    _add_message(c, "m-ann", "run", "t-ann", "ann", draft="d1")
    _add_message(c, "m-bob", "run", "t-bob", "bob", draft="d2")


def _ids(c, table, key="id"):
    return sorted(c.execute(text(f"SELECT {key} FROM {table}")).scalars())


def the_local_runs_tables_their_keys_and_their_cascades(eng):
    """Phase 9c, S2 (section 3; BD-22): sim_runs - one row a campaign (its key), gone with it; ai_drafts - a
    run's drafts, gone with their campaign, a kept copy's kept_from_id emptied when the draft it was kept from
    goes; sim_messages - one a person and run, gone with its campaign, its target or its person, its draft_id
    emptied when its draft goes. Every key's ON DELETE rule and every index by name; the organisation keys
    plain (their rows go with their campaign first)."""
    import pytest
    from sqlalchemy.exc import IntegrityError
    _upgrade(eng, LOCAL_RUNS)
    with eng.begin() as c:
        _a_local_run(c)
    with eng.connect() as c:
        assert [inspect(c).get_pk_constraint(t)["constrained_columns"] for t in RUN_TABLES] == [
            ["campaign_id"], ["id"], ["id"]]
        assert _foreign_keys(c, "sim_runs") == [(("campaign_id",), "campaigns", ("id",), "CASCADE"),
                                                (("tenant_id",), "tenants", ("id",), None)]
        assert _foreign_keys(c, "ai_drafts") == [(("campaign_id",), "campaigns", ("id",), "CASCADE"),
                                                 (("kept_from_id",), "ai_drafts", ("id",), "SET NULL"),
                                                 (("tenant_id",), "tenants", ("id",), None)]
        assert _foreign_keys(c, "sim_messages") == [(("campaign_id",), "campaigns", ("id",), "CASCADE"),
                                                    (("draft_id",), "ai_drafts", ("id",), "SET NULL"),
                                                    (("employee_id",), "employees", ("id",), "CASCADE"),
                                                    (("target_id",), "campaign_targets", ("id",), "CASCADE"),
                                                    (("tenant_id",), "tenants", ("id",), None)]
        for table, names in RUN_INDEXES.items():
            assert _index_names(c, table) == names, table
        unique = {ix["name"]: (ix["column_names"], bool(ix["unique"])) for ix in inspect(c).get_indexes(
            "sim_messages")}
        assert unique["uq_sim_messages_campaign_employee"] == (["campaign_id", "employee_id"], True)
    for refused in (lambda c: _add_run(c, "run"),                                    # one row a campaign
                    lambda c: _add_message(c, "m-again", "run", "t-ann", "ann"),     # one message a person
                    lambda c: _add_run(c, "no-such-campaign")):
        with pytest.raises(IntegrityError), eng.begin() as c:
            refused(c)
    with eng.begin() as c:
        c.execute(text("DELETE FROM ai_drafts WHERE id = 'd1'"))   # SET NULL: its copy and message stay
    with eng.connect() as c:
        assert c.execute(text("SELECT kept_from_id, kept_from_at IS NOT NULL FROM ai_drafts")).one() == (
            None, True)
        assert dict(c.execute(text("SELECT id, draft_id FROM sim_messages")).all()) == {
            "m-ann": None, "m-bob": "d2"}
    with eng.begin() as c:
        c.execute(text("DELETE FROM campaign_targets WHERE id = 't-bob'"))   # its message goes with it
    with eng.connect() as c:
        assert _ids(c, "sim_messages") == ["m-ann"]
    with eng.begin() as c:
        _add_message(c, "m-cy", "run", "t-ann", "cy")      # a person whose only row is a message
        c.execute(text("DELETE FROM employees WHERE id = 'cy'"))
    with eng.connect() as c:
        assert _ids(c, "sim_messages") == ["m-ann"]
    with eng.begin() as c:                       # Manage's delete: the events, the targets, the campaign
        for table in ("interaction_events", "campaign_targets"):
            c.execute(text(f"DELETE FROM {table} WHERE campaign_id = 'run'"))
        c.execute(text("DELETE FROM campaigns WHERE id = 'run'"))
    with eng.connect() as c:
        assert _counts(c, *RUN_TABLES) == [0, 0, 0]
        assert _ids(c, "campaigns") == ["gophish"]
        rids = c.execute(text("SELECT gophish_rid FROM campaign_targets")).scalars().all()
        assert rids == ["gophish-rid-1"]


def the_local_runs_downgrade_forgets_their_rids_and_drops_only_its_tables(eng):
    """Phase 9c, S2 (SR-17): downgrade() first sets campaign_targets.gophish_rid to NULL for the targets of
    every local run (forget_rids's rule) - 9b's beacon records for any rid it knows, whatever the campaign's
    status, so an old run's links would record again - then drops the three tables and their indexes. The
    runs' campaigns, targets and events stay, every other column of their targets as it was; a GoPhish
    campaign's rids stay; the AI provider's tables (migration 1) stay. It upgrades again, empty."""
    from datetime import date
    _upgrade(eng, AI_PROVIDER)
    with eng.begin() as c:
        _insert(c, "ai_provider", {"id": "install", "updated_at": _NOW})
        _insert(c, "ai_days", {"day": date(2026, 12, 19), "drafts": 3})
    _upgrade(eng, LOCAL_RUNS)
    with eng.begin() as c:
        _a_local_run(c)
        _insert(c, "ai_provider_tenants", {"tenant_id": "t1", "ticked_at": _NOW,
                                           "ticked_by": "root@acme.test"})
    targets = "SELECT id, tenant_id, campaign_id, employee_id, assigned_vector, effective_tier, " \
              "gophish_rid " \
              "FROM campaign_targets ORDER BY id"
    with eng.connect() as c:
        before = [tuple(r) for r in c.execute(text(targets))]
    _downgrade(eng, AI_PROVIDER)
    with eng.connect() as c:
        assert not set(RUN_TABLES) & set(inspect(c).get_table_names())
        after = [tuple(r) for r in c.execute(text(targets))]
        assert after == [row[:-1] + ((None,) if row[2] == "run" else row[-1:]) for row in before]
        assert [r[-1] for r in after] == [None, None, "gophish-rid-1"]          # t-ann, t-bob, t-gp
        assert _counts(c, "tenants", "employees", "campaigns", "interaction_events") == [1, 3, 2, 2]
        assert _counts(c, *AI_TABLES) == [1, 1, 1]
    _upgrade(eng, LOCAL_RUNS)
    with eng.connect() as c:
        assert _counts(c, *RUN_TABLES) == [0, 0, 0]
        for table, names in RUN_INDEXES.items():
            assert _index_names(c, table) == names, table


# --- Phase 9c, F-a: a new install's draft model (the user's answer of 20 Dec 2026) -------------------
def a_new_provider_row_starts_with_sonnet_and_a_saved_one_keeps_its_model(eng):
    """Phase 9c, F-a (design call N3535): the user chose Claude Sonnet 5.5 as a new install's model. The
    revision changes the column's default and no row: a provider saved before it keeps its model - the old
    default too, which the super administrator may have left on purpose - and every other value as stored: the
    key's bytes (under a key this server does not hold: never decrypted), the caps, who and when, the last
    Test, a slot in use; the ticks and the day counts stay. A row made after it without a model starts with
    claude-sonnet-5-5; the model stays required. downgrade(): the old default again, and again no row
    changes - one made meanwhile keeps claude-sonnet-5-5, which the version before offers too."""
    from datetime import date

    import pytest
    from sqlalchemy.exc import IntegrityError
    new_row = {"id": "install", "updated_at": _NOW}
    whole = {name: f"SELECT * FROM {name}" for name in AI_TABLES}

    def stored():
        with eng.connect() as c:
            return {name: [dict(r) for r in c.execute(text(sql)).mappings()] for name, sql in whole.items()}

    def started_with():
        with eng.begin() as c:
            c.execute(text("DELETE FROM ai_provider"))
            _insert(c, "ai_provider", new_row)
        [row] = stored()["ai_provider"]
        return row["model"]
    _upgrade(eng, LOCAL_RUNS)
    key = _under_another_key("sk-ant-api03-" + "k" * 90)
    with eng.begin() as c:
        _add_tenant(c)
        _insert(c, "ai_provider", {
            **new_row, "api_key": key, "key_set_at": _NOW, "key_set_by": "root@acme.test", "per_run_cap": 4,
            "daily_draft_cap": 20, "daily_cost_cap_cents": 250, "updated_by": "root@acme.test",
            "last_test_at": _NOW, "last_test_ok": True, "last_test_ms": 812,
            "last_test_model": "claude-opus-5-5", "last_test_detail": "ok", "call_slot_b_at": _NOW})
        _insert(c, "ai_provider_tenants", {"tenant_id": "t1", "ticked_at": _NOW,
                                           "ticked_by": "root@acme.test"})
        _insert(c, "ai_days", {"day": date(2026, 12, 20), "drafts": 3, "cost_micro_usd": 7_000})
    before = stored()
    [row] = before["ai_provider"]
    assert (row["model"], row["api_key"]) == ("claude-opus-5-5", key)
    _upgrade(eng, NEW_MODEL_DEFAULT)
    assert stored() == before
    with pytest.raises(IntegrityError), eng.begin() as c:              # one row still: the install's
        _insert(c, "ai_provider", new_row)
    assert started_with() == "claude-sonnet-5-5"
    with pytest.raises(IntegrityError), eng.begin() as c:              # and a model still required
        c.execute(text("UPDATE ai_provider SET model = NULL"))
    kept = stored()
    _downgrade(eng, LOCAL_RUNS)
    assert stored() == kept
    assert started_with() == "claude-opus-5-5"
    _upgrade(eng, NEW_MODEL_DEFAULT)
    assert [r["model"] for r in stored()["ai_provider"]] == ["claude-opus-5-5"]


# --- the final security review, critic-1: the first secret columns, there and back -------------------------
def the_secrets_are_encrypted_at_the_upgrade_and_given_back_at_the_downgrade(eng):
    """The migration that encrypts the first secret columns, on a database of before them: each text is
    encrypted - one that only begins like an encrypted value too -, and the downgrade gives each back. A
    secret whose text is itself one of this server's encrypted values (someone saved the copy of another
    organisation's, N3770) stays encrypted through the downgrade: given back, the next upgrade would take it
    for one encrypted already, and the server would open the other organisation's secret for it."""
    from app import crypto
    plain = {"webhook_secret": "hook-1", "ingest_token": "gAAAAAthis-is-not-a-token",
             "gophish_api_key": "key-1", "entra_client_secret": "entra-1", "ldap_bind_password": "ldap-1"}

    def held(c):
        return dict(c.execute(text(f"SELECT {', '.join(plain)} FROM tenants WHERE id = 't1'"))
                    .mappings().one())

    def read(row):
        return {k: crypto.decrypt(v) for k, v in row.items()}
    _upgrade(eng, BEFORE_SECRETS)
    with eng.begin() as c:
        _insert(c, "tenants", {"id": "t1", "name": "Acme", "created_at": _NOW, **plain})
    _upgrade(eng, SECRETS_ENCRYPTED)
    with eng.begin() as c:
        first = held(c)
        assert all(crypto.looks_encrypted(first[k]) and first[k] != v for k, v in plain.items())
        assert read(first) == plain
        copied = first["entra_client_secret"]                      # saved by someone as their LDAP password
        c.execute(text("UPDATE tenants SET ldap_bind_password = :v WHERE id = 't1'"),
                  {"v": crypto.encrypt(copied)})
        assert read(held(c)) == {**plain, "ldap_bind_password": copied}
    _downgrade(eng, BEFORE_SECRETS)
    with eng.connect() as c:
        back = held(c)
        assert {k: v for k, v in back.items() if k != "ldap_bind_password"} == {
            k: v for k, v in plain.items() if k != "ldap_bind_password"}
        assert back["ldap_bind_password"] != copied
    _upgrade(eng, SECRETS_ENCRYPTED)
    with eng.connect() as c:
        assert read(held(c)) == {**plain, "ldap_bind_password": copied}         # never "entra-1"
