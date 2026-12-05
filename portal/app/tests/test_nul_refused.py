"""A NUL character (0x00) in a request's text is refused before it reaches the portal's database - on
SQLite here, on Postgres in test_nul_refused_on_postgres.py, the same cases (nul_cases.py; Phase 8,
review S56-2, N1806). SQLite would have stored it: a sign-in or a look-up answered as if the text were
any other. A NUL the request did not bring - a person's record in PhishAwareness, a ticket webhook's
answer, a text kept from before - is said for what it is (N1816, review S56b-1 and C56b-3)."""
import asyncio

import pytest
from sqlalchemy import create_engine, text
from starlette.requests import Request

from app import main
from app.tests import nul_cases


@pytest.mark.parametrize("case", nul_cases.ENGINE, ids=lambda case: case.__name__)
def test_the_engine_gives_no_text_with_a_nul_to_the_driver(case):
    case()


@pytest.mark.parametrize("case", nul_cases.THROUGH_THE_APP, ids=lambda case: case.__name__)
def test_a_request_whose_text_holds_a_nul_is_refused_as_malformed(fake_pa, case):
    case()


@pytest.mark.parametrize("case", nul_cases.STORED_ON_SQLITE, ids=lambda case: case.__name__)
def test_a_text_kept_from_before_the_guard_is_not_called_the_requests(fake_pa, case):
    case()


def _request(path="/api/portal/x", query=b"", body=None, read=True, headers=()):
    """A request as the server hands it to the application - the path decoded, as servers give it - and
    its body, when it has one, read as the application reads a JSON body (`request.body()`), or not."""
    sent = [{"type": "http.request", "body": body or b"", "more_body": False}]

    async def receive():
        return sent.pop(0) if sent else {"type": "http.disconnect"}
    fields = [(name.encode(), value.encode()) for name, value in headers]
    if body is not None:
        fields.append((b"content-length", str(len(body)).encode()))
    request = Request({"type": "http", "method": "POST", "path": path, "query_string": query,
                       "headers": fields}, receive)
    if body is not None and read:
        asyncio.run(request.body())
    return request


BROUGHT = [   # what the request brought, and whether a NUL was in it
    ("a path", {"path": "/api/portal/a\x00b"}, True),
    ("a query's value", {"query": b"q=%00"}, True),
    ("a query's name", {"query": b"%00=1"}, True),
    ("a JSON value", {"body": b'{"a": ["x\\u0000"]}'}, True),
    ("a JSON key", {"body": b'{"x\\u0000": 1}'}, True),
    ("a JSON body without one", {"body": b'{"a": "x", "q": "%00"}'}, False),
    ("the six characters \\u0000 in JSON", {"body": b'{"a": "\\\\u0000"}'}, False),
    ("a body read as text, with one", {"body": b"a\x00b"}, True),
    ("a body read as text, without", {"body": b"ab"}, False),
    ("a body read another way - a form, a file, a stream", {"body": b"title=a", "read": False}, True),
    ("a body sent in chunks, not read", {"headers": [("transfer-encoding", "chunked")]}, True),
    ("nothing but a path and a query without one", {"query": b"q=1"}, False),
]


@pytest.mark.parametrize("given, brought", [b[1:] for b in BROUGHT], ids=[b[0] for b in BROUGHT])
def test_what_the_request_brought_is_told_from_what_it_did_not(given, brought):
    """Only a request seen whole - its path, its query and a JSON body read again - with no NUL in it
    met a text it did not bring; a body the application read another way counts as the request's
    (N1816)."""
    assert main.brought_nul(_request(**given)) is brought


def test_every_engine_refuses_it_not_only_the_portals(tmp_path):
    """Registered on every Engine - as the foreign-keys listener beside it: a test's engine refuses it
    too."""
    other = create_engine(f"sqlite:///{(tmp_path / 'other.db').as_posix()}")
    try:
        with other.connect() as conn:
            nul_cases.refused_by_the_engine(lambda: conn.execute(text("SELECT :x"), {"x": "\x00"}))
    finally:
        other.dispose()
