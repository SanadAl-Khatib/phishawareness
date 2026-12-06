"""A log line never holds a NUL character (0x00) (Phase 8, the manager's reading of 3e6fd37; as the
backend's test of the same name). The portal's mask() keeps only the characters an address can have
since 5c (review RF16 - test_mail.py); what N1816's lines could still carry is the guard's `where`,
which names the statement by its first word as written: when the statement's own text holds the NUL
there, the word held it too. The refusal now shows it as "?" (app/db.py `NulInText`). On SQLite: what
is logged does not depend on the engine (the guard runs before the driver)."""
import asyncio
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text
from starlette.requests import Request

import app.db as dbm
from app import main
from app.main import app
from app.tests.accounts import make_employee
from app.tests.nul_cases import _admin, _pa, logged_by, refused_by_the_engine

NUL = "\x00"
FIRST_WORD = "SEL" + NUL + "ECT 1"         # a statement whose own first word holds the NUL


def test_the_refusals_where_holds_no_nul():
    """`where` names the statement by its first word, as written. The NUL is shown as "?"; the rest is
    as before."""
    with dbm.engine.connect() as conn:
        refusal = refused_by_the_engine(lambda: conn.exec_driver_sql(FIRST_WORD))
    assert refusal.where == "SEL?ECT, in its own text"
    assert NUL not in str(refusal)


def test_the_handlers_line_holds_no_nul():
    """The line for a NUL the request did not bring names the request's method and path - it brought
    none, or it would be refused as its own - and the refusal's `where` (main.py)."""
    with dbm.engine.connect() as conn:
        refusal = refused_by_the_engine(lambda: conn.exec_driver_sql(FIRST_WORD))

    async def receive():
        return {"type": "http.disconnect"}
    request = Request({"type": "http", "method": "GET", "path": "/api/portal/somewhere", "query_string": b"",
                       "headers": []}, receive)
    lines, listening = logged_by(main, "error")
    with listening:
        answer = asyncio.run(main._nul_in_text(request, refusal))
    assert answer.status_code == 500
    assert lines == ["GET /api/portal/somewhere met a NUL character (0x00) in a text the request did not "
                     "bring: SEL?ECT, in its own text"]


def test_the_syncs_line_holds_no_nul(fake_pa):
    """The sync's line names the person by their masked address and says where the guard met the NUL
    (remediation.py, N1816) - here a person's sync that meets a statement whose own first word holds
    one, as no sync does today."""
    from app import remediation
    client = TestClient(app)
    make_employee(_pa(), "ann@acme.test")
    headers = _admin(client)

    def meets_one(db, user, now):
        db.execute(text(FIRST_WORD))
    lines, listening = logged_by(remediation)
    with patch.object(remediation, "sync_user", meets_one), listening:
        r = client.post("/api/portal/admin/sync", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["not_synced"] == 1
    assert lines == ["sync: a***@acme.test was not synced - a text for them holds a NUL character (0x00): "
                     "SEL?ECT, in its own text"]
