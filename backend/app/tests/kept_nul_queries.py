"""The queries SECURITY.md gives for finding a text that was stored with a NUL character (0x00)
before the guard (its part "Input validation": N1816, N2021), read from the document as written - so a
test runs what a reader would copy - and run on the engine each is for (Phase 8, review S56c-3):
on SQLite by test_kept_nul_queries.py, on Postgres by test_postgres.py.

Rows are written through the driver's own connection: the guard (app/db/base.py) refuses to give a
NUL to any engine, which is the point - these rows stand for what SQLite kept before it."""
import json
import re
from pathlib import Path

from app.db import models as m

SECURITY = Path(__file__).resolve().parents[3] / "SECURITY.md"
NUL = "\x00"

# a json column's values, as Python's json writes them (the house's JSON type): which hold a NUL
# - in a value, in a key, after a backslash of their own - and which only look as if they did
JSON_ROWS = {
    "a NUL in a value": ({"note": "a" + NUL + "b"}, True),
    "a NUL in a key": ({"a" + NUL: 1}, True),
    "a backslash, then a NUL": ({"note": "\\" + NUL}, True),
    "the six characters \\u0000 as text": ({"note": "\\u0000"}, False),
    "two backslashes, then u0000": ({"note": "\\\\u0000"}, False),
    "nothing of the kind": ({"note": "ok"}, False),
}


def documented() -> dict:
    """The three queries of the part "Input validation": SQLite's for a text column and for a json
    column, and Postgres's for a json column - each with <table> and <column> to fill in."""
    text = " ".join(SECURITY.read_text(encoding="utf-8").split())        # its lines joined
    start = text.index("never reaches either app's database")
    found = re.findall(r"`(SELECT [^`]+)`", text[start:text.index(" ### ", start)])
    assert len(found) == 3, found
    postgres = next(q for q in found if "::text" in q)
    sqlite_text = next(q for q in found if "x'00'" in q)
    sqlite_json = next(q for q in found if q not in (postgres, sqlite_text))
    return {"sqlite_text": sqlite_text, "sqlite_json": sqlite_json, "postgres_json": postgres}


def filled(query: str, table: str, column: str) -> str:
    return query.replace("<table>", table).replace("<column>", column)


def audit_rows(session, action: str) -> dict:
    """One audit row per case of JSON_ROWS, written clean through the engine: {case: id}."""
    rows = {case: m.AuditLog(action=action, detail={"note": "clean"}) for case in JSON_ROWS}
    session.add_all(rows.values())
    session.commit()
    return {case: row.id for case, row in rows.items()}


def keep_as_before(engine, table: str, column: str, values: dict) -> None:
    """{row id: value} written into `column` through the driver's own connection, which no engine
    listener sees - as SQLite kept a text before the guard."""
    raw = engine.raw_connection()
    try:
        mark = "?" if engine.dialect.paramstyle == "qmark" else "%s"
        cur = raw.cursor()
        for row_id, value in values.items():
            cur.execute(f"UPDATE {table} SET {column} = {mark} WHERE id = {mark}", (value, row_id))
        raw.commit()
    finally:
        raw.close()


def json_text(value) -> str:
    return json.dumps(value)
