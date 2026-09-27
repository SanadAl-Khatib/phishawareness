"""
Roster data maintenance: one employee per (tenant, email) - audit H10.

Shared by the Alembic migration c9d0e1f2a3b4 and by the one-time conversion
of databases the old create_all() startup built (app.db.migrate; init_db()
in tests) - create_all() never adds a constraint to a table that already
exists, so the frozen ensure_* helpers here bring such tables up. Written in
SQLAlchemy Core against plain table and column names, so it runs the same on
SQLite and Postgres inside whatever transaction the caller holds - and so a
later change to the ORM models can't silently change what the migration does.

The merge is deliberate and one-way. When one person exists more than once
in a tenant (rows the old import paths could create, or the same address in
different letter case), the OLDEST record is kept exactly as it is; the
newer records' events and campaign targets move onto it, their cached scores
are dropped (the next recompute rebuilds the kept record's), and every merge
is written to the tenant's audit log.
"""
from __future__ import annotations

import json
import logging
import uuid
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone

import sqlalchemy as sa

log = logging.getLogger(__name__)

EMAIL_UNIQUE = "uq_employees_tenant_email"
CAMPAIGN_REF_INDEX = "ix_campaigns_tenant_external_ref"

_audit_log = sa.table(
    "audit_log",
    sa.column("id", sa.String), sa.column("tenant_id", sa.String),
    sa.column("actor", sa.String), sa.column("action", sa.String),
    sa.column("detail", sa.JSON), sa.column("created_at", sa.DateTime(timezone=True)),
)


def normalise_email(value):
    """The one spelling of an email this platform stores and looks up."""
    return value.strip().lower() if isinstance(value, str) else value


def normalise_employee_emails(conn) -> int:
    """Trim and lower-case every stored employee and manager email. Done in
    Python, not SQL lower(), so it matches normalise_email() exactly (SQLite's
    lower() only folds ASCII)."""
    changed = 0
    rows = conn.execute(sa.text("SELECT id, email, manager_email FROM employees")).all()
    for r in rows:
        email, manager = normalise_email(r.email), normalise_email(r.manager_email)
        if email != r.email or manager != r.manager_email:
            conn.execute(
                sa.text("UPDATE employees SET email = :e, manager_email = :m WHERE id = :i"),
                {"e": email, "m": manager, "i": r.id})
            changed += 1
    return changed


def merge_duplicate_employees(conn) -> list[dict]:
    """Collapse every (tenant, email) that occurs more than once into its
    oldest record. Returns one {tenant_id, email, kept, removed} per merge."""
    rows = conn.execute(sa.text(
        "SELECT id, tenant_id, email, created_at FROM employees")).all()
    groups = defaultdict(list)
    for r in rows:
        groups[(r.tenant_id, r.email)].append(r)

    merges = []
    for (tenant_id, email), people in sorted(groups.items()):
        if len(people) < 2:
            continue
        # oldest first; a missing created_at sorts last, the id breaks ties
        people.sort(key=lambda r: (r.created_at is None, r.created_at, r.id))
        kept, removed = people[0].id, [p.id for p in people[1:]]
        for gone in removed:
            ids = {"kept": kept, "gone": gone}
            # a campaign that targeted both records keeps the oldest's target
            conn.execute(sa.text(
                "DELETE FROM campaign_targets WHERE employee_id = :gone AND campaign_id IN "
                "(SELECT campaign_id FROM campaign_targets WHERE employee_id = :kept)"), ids)
            conn.execute(sa.text(
                "UPDATE campaign_targets SET employee_id = :kept WHERE employee_id = :gone"), ids)
            conn.execute(sa.text(
                "UPDATE interaction_events SET employee_id = :kept WHERE employee_id = :gone"), ids)
            conn.execute(sa.text("DELETE FROM campaign_scores WHERE employee_id = :gone"), ids)
            conn.execute(sa.text("DELETE FROM employee_scores WHERE employee_id = :gone"), ids)
            conn.execute(sa.text("DELETE FROM employees WHERE id = :gone"), ids)
        detail = {"email": email, "kept": kept, "removed": removed}
        conn.execute(_audit_log.insert().values(
            id=str(uuid.uuid4()), tenant_id=tenant_id, actor="system",
            action="merge_duplicate_employee", detail=detail,
            created_at=datetime.now(timezone.utc)))
        log.warning("merged duplicate employee %r in tenant %s: kept %s, removed %s",
                    email, tenant_id, kept, removed)
        merges.append({"tenant_id": tenant_id, **detail})
    return merges


def dedupe_campaign_targets(conn) -> int:
    """Keep one target row per (campaign, employee) before that pair is made
    unique - only a hand-edited database could hold more than one, and the
    rows are interchangeable (same campaign, same person)."""
    return conn.execute(sa.text(
        "DELETE FROM campaign_targets WHERE id NOT IN "
        "(SELECT MIN(id) FROM campaign_targets GROUP BY campaign_id, employee_id)")).rowcount


SCORE_CACHE_UNIQUE = (
    ("employee_scores", "uq_employee_scores_tenant_employee", ("tenant_id", "employee_id")),
    ("campaign_scores", "uq_campaign_scores_campaign_employee", ("campaign_id", "employee_id")),
)


def dedupe_score_cache(conn, table: str, key: tuple[str, ...]) -> int:
    """Keep the newest cached score per key before the key is made unique
    (audit H14) - overlapping recomputes could leave two; the rows are a
    cache the next recompute rebuilds anyway."""
    cols = ", ".join(key)
    return conn.execute(sa.text(
        f"DELETE FROM {table} WHERE id IN (SELECT id FROM (SELECT id, ROW_NUMBER() OVER "
        f"(PARTITION BY {cols} ORDER BY computed_at DESC, id DESC) AS rn FROM {table}) "
        "ranked WHERE rn > 1)")).rowcount


def ensure_score_cache_unique(engine) -> None:
    """For databases built with create_all: one cached score per employee and
    per (campaign, employee), under the same index names migration
    e1f2a3b4c5d6 uses. A no-op once in place."""
    insp = sa.inspect(engine)
    tables = set(insp.get_table_names())
    todo = [(t, name, key) for t, name, key in SCORE_CACHE_UNIQUE
            if t in tables and key not in unique_column_sets(insp, t)]
    if not todo:
        return
    with _begin(engine) as conn:
        ddl_limits(conn)
        for table, name, key in todo:
            dedupe_score_cache(conn, table, key)
            conn.execute(sa.text(f"CREATE UNIQUE INDEX {name} ON {table} ({', '.join(key)})"))


@contextmanager
def _begin(bind):
    """A transaction for an ensure_* step: engine.begin() for an Engine;
    given a Connection (the startup conversion on Postgres, all in one
    transaction), the connection's own transaction."""
    if isinstance(bind, sa.engine.Connection):
        yield bind
    else:
        with bind.begin() as conn:
            yield conn


def ddl_limits(conn) -> None:
    """On Postgres, a startup schema change must neither hit the app's
    per-statement limit on a big table (the container would restart-loop)
    nor queue indefinitely behind a lock, stalling every query behind it."""
    if conn.dialect.name == "postgresql":
        conn.execute(sa.text("SET LOCAL statement_timeout = 0"))
        conn.execute(sa.text("SET LOCAL lock_timeout = '10s'"))


# Single-column indexes that only repeated the leading column of a composite
# or unique index on the same table (database review): extra work on every
# insert, no query that needed them. Migration b4c5d6e7f8a9 drops them.
REDUNDANT_INDEXES = {
    "ix_employees_tenant_id": ("employees", "tenant_id"),
    "ix_campaigns_tenant_id": ("campaigns", "tenant_id"),
    "ix_campaign_targets_campaign_id": ("campaign_targets", "campaign_id"),
    "ix_campaign_targets_tenant_id": ("campaign_targets", "tenant_id"),
    "ix_campaign_scores_campaign_id": ("campaign_scores", "campaign_id"),
    "ix_employee_scores_tenant_id": ("employee_scores", "tenant_id"),
    "ix_interaction_events_campaign_id": ("interaction_events", "campaign_id"),
}


def ensure_no_redundant_indexes(engine) -> None:
    """For databases built with create_all before the models stopped
    declaring these indexes. A no-op once they are gone."""
    insp = sa.inspect(engine)
    tables = set(insp.get_table_names())
    present = [name for name, (table, _col) in REDUNDANT_INDEXES.items()
               if table in tables and name in {ix["name"] for ix in insp.get_indexes(table)}]
    if not present:
        return
    with _begin(engine) as conn:
        ddl_limits(conn)
        for name in present:
            # IF EXISTS: two instances starting at once may both have seen it
            conn.execute(sa.text(f"DROP INDEX IF EXISTS {name}"))


def ensure_employee_lifecycle(engine) -> None:
    """For databases built with create_all: the employee lifecycle columns
    (active, deactivated_at, directory_id) and one person per directory id,
    as migration a3b4c5d6e7f8 adds them (audit M6). A no-op once in place."""
    insp = sa.inspect(engine)
    if "employees" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("employees")}
    need_index = ("tenant_id", "directory_id") not in unique_column_sets(insp, "employees")
    if {"active", "deactivated_at", "directory_id"} <= cols and not need_index:
        return
    true = "1" if engine.dialect.name == "sqlite" else "true"
    with _begin(engine) as conn:
        ddl_limits(conn)
        if "active" not in cols:
            conn.execute(sa.text(
                f"ALTER TABLE employees ADD COLUMN active BOOLEAN NOT NULL DEFAULT {true}"))
        if "deactivated_at" not in cols:
            conn.execute(sa.text("ALTER TABLE employees ADD COLUMN deactivated_at "
                                 + ("DATETIME" if engine.dialect.name == "sqlite"
                                    else "TIMESTAMP WITH TIME ZONE")))
        if "directory_id" not in cols:
            conn.execute(sa.text("ALTER TABLE employees ADD COLUMN directory_id VARCHAR(100)"))
        if need_index:
            conn.execute(sa.text("CREATE UNIQUE INDEX uq_employees_tenant_directory_id "
                                 "ON employees (tenant_id, directory_id)"))


def audit_tenant_fk_missing(insp) -> bool:
    return not any(fk["referred_table"] == "tenants" and fk["constrained_columns"] == ["tenant_id"]
                   for fk in insp.get_foreign_keys("audit_log"))


def detach_orphan_audit_rows(conn) -> int:
    """Audit rows naming a tenant that no longer exists keep their entry but
    lose the dangling tenant id, so audit_log.tenant_id can become a foreign
    key (audit L6). The old id stays in the row's detail as orphan_tenant_id."""
    rows = conn.execute(sa.text(
        "SELECT id, tenant_id, detail FROM audit_log WHERE tenant_id IS NOT NULL "
        "AND tenant_id NOT IN (SELECT id FROM tenants)")).all()
    update = sa.text("UPDATE audit_log SET tenant_id = NULL, detail = :detail WHERE id = :id"
                     ).bindparams(sa.bindparam("detail", type_=sa.JSON))
    for row_id, tenant_id, detail in rows:
        if isinstance(detail, str):
            detail = json.loads(detail)
        detail = {**(detail if isinstance(detail, dict) else {}), "orphan_tenant_id": tenant_id}
        conn.execute(update, {"detail": detail, "id": row_id})
    n = len(rows)
    if n:
        log.warning("detached %d audit_log rows from tenants that no longer exist", n)
    return n


def add_audit_tenant_fk(conn) -> None:
    """The same key migration f2a3b4c5d6e7 adds, via Alembic's batch mode:
    SQLite can only add a foreign key by rebuilding the table."""
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    from app.db.models import AUDIT_TENANT_FK
    detach_orphan_audit_rows(conn)
    if conn.dialect.name == "postgresql":
        # NOT VALID first: adding the key then only locks briefly, and the
        # scan runs under VALIDATE's weaker lock
        conn.execute(sa.text(
            f"ALTER TABLE audit_log ADD CONSTRAINT {AUDIT_TENANT_FK} FOREIGN KEY "
            "(tenant_id) REFERENCES tenants (id) NOT VALID"))
        conn.execute(sa.text(f"ALTER TABLE audit_log VALIDATE CONSTRAINT {AUDIT_TENANT_FK}"))
        return
    with Operations(MigrationContext.configure(conn)).batch_alter_table("audit_log") as batch:
        batch.create_foreign_key(AUDIT_TENANT_FK, "tenants", ["tenant_id"], ["id"])


def ensure_audit_tenant_fk(engine) -> None:
    """For databases built with create_all: audit_log.tenant_id references
    tenants. A no-op once in place."""
    insp = sa.inspect(engine)
    if "audit_log" not in insp.get_table_names() or not audit_tenant_fk_missing(insp):
        return
    with _begin(engine) as conn:
        ddl_limits(conn)
        add_audit_tenant_fk(conn)


def unique_column_sets(insp, table: str) -> set[tuple[str, ...]]:
    """Column sets a table already enforces as unique, whether as a
    constraint or a unique index - migrations use this too, so a database
    built by either path is recognised by both."""
    sets = {tuple(uc["column_names"]) for uc in insp.get_unique_constraints(table)}
    return sets | {tuple(ix["column_names"]) for ix in insp.get_indexes(table)
                   if ix.get("unique")}


def ensure_recipient_binding(engine) -> None:
    """For databases built with create_all (audit C2/H11/M4): give
    campaign_targets its gophish_rid column and its two unique indexes - one
    target per (campaign, employee), one owner per (tenant, rid) - plus the
    event dedupe index. The same objects, under the same names, as migration
    d0e1f2a3b4c5 creates. create_all builds the new beacon_pending table
    itself. A no-op once in place."""
    insp = sa.inspect(engine)
    tables = set(insp.get_table_names())
    if "campaign_targets" not in tables:
        return
    need_column = "gophish_rid" not in {c["name"] for c in insp.get_columns("campaign_targets")}
    have = unique_column_sets(insp, "campaign_targets")
    need_pair = ("campaign_id", "employee_id") not in have
    need_rid = ("tenant_id", "gophish_rid") not in have
    need_dedupe = "interaction_events" in tables and "ix_interaction_events_dedupe" not in {
        ix["name"] for ix in insp.get_indexes("interaction_events")}
    if not (need_column or need_pair or need_rid or need_dedupe):
        return
    with _begin(engine) as conn:
        ddl_limits(conn)
        if need_dedupe:
            conn.execute(sa.text(
                "CREATE INDEX ix_interaction_events_dedupe ON interaction_events "
                "(campaign_id, employee_id, event_type, occurred_at)"))
        if need_column:
            conn.execute(sa.text("ALTER TABLE campaign_targets ADD COLUMN gophish_rid VARCHAR(64)"))
        if need_pair:
            dedupe_campaign_targets(conn)
            conn.execute(sa.text(
                "CREATE UNIQUE INDEX uq_campaign_targets_campaign_employee "
                "ON campaign_targets (campaign_id, employee_id)"))
        if need_rid:
            conn.execute(sa.text(
                "CREATE UNIQUE INDEX uq_campaign_targets_tenant_rid "
                "ON campaign_targets (tenant_id, gophish_rid)"))


def employee_email_is_unique(insp) -> bool:
    """True once (tenant_id, email) is enforced, by whichever path built it."""
    return ("tenant_id", "email") in unique_column_sets(insp, "employees")


def ensure_roster_integrity(engine) -> list[dict]:
    """For databases built with create_all: make (tenant, email) unique -
    normalising and merging existing duplicates first - and add the
    (tenant, external_ref) campaign index. A no-op once both exist, so it is
    safe on every startup. Returns the merges it made."""
    insp = sa.inspect(engine)
    tables = set(insp.get_table_names())
    if "employees" not in tables:
        return []
    need_unique = not employee_email_is_unique(insp)
    need_index = "campaigns" in tables and not any(
        ix["name"] == CAMPAIGN_REF_INDEX for ix in insp.get_indexes("campaigns"))
    merges: list[dict] = []
    if not (need_unique or need_index):
        return merges
    with _begin(engine) as conn:
        ddl_limits(conn)
        if need_unique:
            normalise_employee_emails(conn)
            merges = merge_duplicate_employees(conn)
            conn.execute(sa.text(
                "CREATE UNIQUE INDEX uq_employees_tenant_email ON employees (tenant_id, email)"))
        if need_index:
            conn.execute(sa.text(
                "CREATE INDEX ix_campaigns_tenant_external_ref ON campaigns (tenant_id, external_ref)"))
    return merges
