"""A log line never holds a NUL character (0x00) (Phase 8, the manager's reading of 3e6fd37). The lines
N1816 added name what held one: a directory's or GoPhish's record by its masked address - and the
address may be what held it -, and the request and the statement where the guard met one. mask() kept
an address's first letter and all of its domain as they came, so a NUL there went into the log as it
was - and so did a line break, which forges the next line. The backend's mask() now keeps only the
characters an address can have, as the portal's has since 5c (review RF16, security S2); and the
guard's refusal shows a NUL of the statement's own first word as "?" (app/db/base.py `NulInText`).
On SQLite: what is logged does not depend on the engine (the guard runs before the driver)."""
import asyncio
from unittest.mock import patch

import pytest
from starlette.requests import Request

import app.db.base as base
from app import main
from app.mail import mailer
from app.tests.nul_cases import _gophish_campaign, _org, logged_by, refused_by_the_engine

NUL = "\x00"


@pytest.mark.parametrize("address", [
    "ann@acme.test" + chr(13) + chr(10) + "2026-09-29 WARNING forged",
    "a b@c d.test",
    "ann@acme.test" + chr(27) + "[31m",
    chr(0x2028) + "@x.test",
    "a@" + "b" * 500,
    NUL + "ann@acme.test",
    "ann@ac" + NUL + "me.test",
])
def test_a_masked_address_is_one_plain_word(address):
    """As the portal's (review RF16): mask() kept the first letter and everything after the @ as they
    came - a crafted or a damaged address put a NUL into the line, broke it, or forged the next one."""
    out = mailer.mask(address)
    assert out.isascii() and all(c.isprintable() and not c.isspace() for c in out), repr(out)
    assert len(out) <= 210


def test_a_real_address_is_masked_as_before():
    assert mailer.mask("ann.archer@acme.test") == "a***@acme.test"


def _directory_user(name: str, mail: str) -> dict:
    return {"displayName": name, "mail": mail, "department": "IT", "jobTitle": "Engineer"}


def test_the_directory_syncs_line_holds_no_nul(fresh_db, dev_mail):
    """The record passed over is named by its masked address - which may be what held the NUL, at its
    first letter or in its domain (directory_sync.py, N1816)."""
    from app.integrations import directory_sync, entra
    tid, headers, client = _org()
    users = [_directory_user("First Letter", NUL + "first.dir@corp.example"),
             _directory_user("In The Domain", "domain.dir@corp" + NUL + ".example")]
    lines, listening = logged_by(directory_sync)
    with patch.object(entra, "fetch_users", lambda tenant, limit=None: users), listening:
        r = client.post(f"/api/v1/tenants/{tid}/manage/integration/entra/sync", headers=headers)
    assert r.status_code == 200, r.text
    said = f" not synced in tenant {tid}: its email holds a NUL character (0x00), which cannot be stored"
    assert lines == ["directory record f***@corp.example" + said, "directory record d***@corp.example" + said]


def test_the_gophish_syncs_line_holds_no_nul(fresh_db, dev_mail):
    """A recipient left out is named by their masked address - which may be what held the NUL
    (gophish_sync.py, N1816). The campaign's own line shows a NUL of its id as "?" already."""
    from app.integrations import gophish_sync
    tid, headers, client = _org()
    campaigns = [_gophish_campaign(9201, "Autumn drill", [
        ("rid-first", NUL + "first.gp@corp.example", {}),
        ("rid-domain", "domain.gp@corp" + NUL + ".example", {})])]
    lines, listening = logged_by(gophish_sync)
    with patch.object(gophish_sync, "list_campaigns", lambda tenant: campaigns), listening:
        r = client.post(f"/api/v1/tenants/{tid}/manage/integration/gophish/sync", headers=headers)
    assert r.status_code == 200, r.text
    left = (f" left out of campaign 9201 in tenant {tid}: their address holds a NUL character (0x00), "
            "which cannot be stored")
    assert lines == ["gophish sync: recipient f***@corp.example" + left,
                     "gophish sync: recipient d***@corp.example" + left]


def _first_word_refused():
    """The guard's refusal of a statement whose own first word holds the NUL - no route builds a
    statement from a text it was sent, but nothing would stop one."""
    with base.engine.connect() as conn:
        return refused_by_the_engine(lambda: conn.exec_driver_sql("SEL" + NUL + "ECT 1"))


def test_the_refusals_where_holds_no_nul(fresh_db):
    """`where` names the statement by its first word, as written: when its own text holds the NUL there,
    the word held it too. The NUL is shown as "?"; the rest is as before."""
    refusal = _first_word_refused()
    assert refusal.where == "SEL?ECT, in its own text"
    assert NUL not in str(refusal)


def test_the_handlers_line_holds_no_nul(fresh_db):
    """The line for a NUL the request did not bring names the request's method and path - it brought
    none, or it would be refused as its own - and the refusal's `where` (main.py)."""
    refusal = _first_word_refused()

    async def receive():
        return {"type": "http.disconnect"}
    request = Request({"type": "http", "method": "GET", "path": "/api/v1/somewhere", "query_string": b"",
                       "headers": []}, receive)
    lines, listening = logged_by(main, "error")
    with listening:
        answer = asyncio.run(main._nul_in_text(request, refusal))
    assert answer.status_code == 500
    assert lines == ["GET /api/v1/somewhere met a NUL character (0x00) in a text the request did not bring: "
                     "SEL?ECT, in its own text"]
