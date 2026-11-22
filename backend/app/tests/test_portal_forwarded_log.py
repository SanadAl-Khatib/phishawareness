"""A sign-in forwarded by a portal that security.portal_forwarded cannot prove
is logged (Phase 7a, FX28 - review SF3, the backend's line).

Only a request carrying the organisation's own portal service token may name
the admin's address and browser; one that does not is dropped - /verify then
records the caller's own address, with no network (N124). That is the stale
token the portal sees as its 401s (a token rotated in the console before the
portal's Settings, or none left for that organisation): the operator now reads
it here too - the organisation it named and why, never a token or the address
it forwarded. A proved forwarding, and a sign-in that forwards nothing, say
nothing.
"""
import io
import logging
import re

import pytest

import app.db.base as base
from app.api import security
from app.db import models as m
from app.logging_config import LOGGER_NAME, configure_logging

TOKEN = "portal-service-token-0123456789abcdef"
OLD_TOKEN = "an-old-portal-token-0123456789abcdef"
ADMIN_IP = "198.51.100.23"


@pytest.fixture(autouse=True)
def _heard_here(monkeypatch):
    """The app's own namespace stops at its handler once configure_logging ran
    (any test that started the app): let caplog hear it too."""
    monkeypatch.setattr(logging.getLogger(LOGGER_NAME), "propagate", True)


@pytest.fixture
def tid(fresh_db):
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Acme", portal_service_token=TOKEN)
        s.add(tenant)
        s.commit()
        return tenant.id


def _forwarding(tid, token):
    return {security.PORTAL_TOKEN_HEADER: token, security.PORTAL_TENANT_HEADER: tid,
            security.PORTAL_CLIENT_IP_HEADER: ADMIN_IP, security.PORTAL_CLIENT_UA_HEADER: "Firefox"}


def _forwarded(headers):
    with base.SessionLocal() as db:
        return security.portal_forwarded(headers, db)


def _said(caplog) -> list:
    return [r for r in caplog.records if r.name == security.log.name]


def _never_a_secret(caplog) -> None:
    for text in (TOKEN, OLD_TOKEN, ADMIN_IP):
        assert text not in caplog.text


def test_a_forwarding_with_a_rotated_token_is_dropped_and_logged(tid, caplog):
    caplog.set_level(logging.WARNING)
    assert _forwarded(_forwarding(tid, OLD_TOKEN)) is None
    assert len(_said(caplog)) == 1
    [line] = _said(caplog)
    assert line.levelname == "WARNING" and tid in line.getMessage()
    assert "not the organisation's portal service token" in line.getMessage()
    _never_a_secret(caplog)


def test_a_forwarding_for_an_organisation_without_a_portal_token_is_logged_too(fresh_db, caplog):
    caplog.set_level(logging.WARNING)
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Acme")
        s.add(tenant)
        s.commit()
        bare = tenant.id
    assert _forwarded(_forwarding(bare, OLD_TOKEN)) is None
    assert len(_said(caplog)) == 1
    [line] = _said(caplog)
    assert bare in line.getMessage() and "no portal service token" in line.getMessage()
    _never_a_secret(caplog)


def test_a_proved_forwarding_and_a_sign_in_forwarding_nothing_say_nothing(tid, caplog):
    caplog.set_level(logging.DEBUG)
    assert _forwarded(_forwarding(tid, TOKEN)) == (ADMIN_IP, "Firefox", tid)
    assert _forwarded({}) is None
    assert _said(caplog) == []


def test_the_line_reaches_the_apps_log_stream(tid):
    """Review RS2: the app's handler is on its own namespace (configure_logging, as
    at start-up under uvicorn) - the line goes through it, with its time, level and
    name, not to Python's last-resort handler as a bare message."""
    [handler] = configure_logging().handlers
    stream = io.StringIO()
    before = handler.setStream(stream)
    try:
        assert _forwarded(_forwarding(tid, OLD_TOKEN)) is None
    finally:
        if before is not None:
            handler.setStream(before)
    lines = stream.getvalue().splitlines()
    assert len(lines) == 1
    assert re.match(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3} WARNING +phishawareness\.security: a sign-in "
                    r"forwarded by a portal for the organisation", lines[0]), lines[0]
    assert TOKEN not in lines[0] and OLD_TOKEN not in lines[0] and ADMIN_IP not in lines[0]
