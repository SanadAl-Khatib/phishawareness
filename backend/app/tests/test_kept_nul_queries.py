"""The queries SECURITY.md gives for finding a text stored with a NUL character (0x00) before the
guard find it, and nothing else - run on SQLite here as a reader would copy them; Postgres's in
test_postgres.py (Phase 8, review S56c-3; kept_nul_queries.py). No test ran them before.

The query for a json column reads the stored text itself and needs no JSON function: the review read
in SQLite's source that its JSON functions before 3.45 stop a string at the escape \\u0000 - json_tree's
atom and key would hold no NUL there, and the query the document gave before found nothing on such a
build (not run here: this PC has no such SQLite). Without a JSON function it runs on any SQLite the
backend's Python can use."""
import app.db.base as base
from app.tests import kept_nul_queries as kept

NUL = "\x00"


def _found(query: str, ids: list[str]) -> set:
    """The ids, among `ids`, of the rows a query that answers rowids finds."""
    with base.engine.connect() as conn:
        rowids = {row[0] for row in conn.exec_driver_sql(query)}
        marks = ", ".join("?" * len(ids))
        return {row_id for rowid, row_id in conn.exec_driver_sql(
            f"SELECT rowid, id FROM audit_log WHERE id IN ({marks})", tuple(ids)) if rowid in rowids}


def test_the_text_column_query_finds_a_kept_nul_and_nothing_else(fresh_db):
    with base.SessionLocal() as s:
        ids = kept.audit_rows(s, "kept_nul_text")
    hit, look_alike, *_ = ids.values()
    kept.keep_as_before(base.engine, "audit_log", "action", {hit: "a" + NUL + "b", look_alike: "a\\u0000b"})
    query = kept.filled(kept.documented()["sqlite_text"], "audit_log", "action")
    assert _found(query, list(ids.values())) == {hit}


def test_the_json_column_query_finds_a_kept_nul_and_nothing_else(fresh_db):
    with base.SessionLocal() as s:
        ids = kept.audit_rows(s, "kept_nul_json")
    kept.keep_as_before(base.engine, "audit_log", "detail",
                        {ids[case]: kept.json_text(value) for case, (value, _) in kept.JSON_ROWS.items()})
    query = kept.filled(kept.documented()["sqlite_json"], "audit_log", "detail")
    held = {ids[case] for case, (_, nul) in kept.JSON_ROWS.items() if nul}
    assert _found(query, list(ids.values())) == held


def test_the_json_column_query_needs_no_json_function():
    """It must not hang on how a JSON function decodes the escape \\u0000 - which SQLite changed (the
    review: before 3.45 a string stops there): the stored text is searched, never decoded."""
    assert "json_" not in kept.documented()["sqlite_json"].lower()
