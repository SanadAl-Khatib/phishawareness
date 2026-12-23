"""The way back for an organisation whose secrets this server cannot decrypt - saved under another
ENCRYPTION_KEY (the second review's R1; the manager's N3050 - Phase 9b, chat 65): Manage -> Integration,
where the warning of a portal call refused for an unreadable token sends the operator for a new one
(routes_portal._token_unreadable), answers it as it answers any organisation. Before, its three endpoints -
GET .../manage/integration, POST .../manage/integration/rotate and GET .../manage/integration/status - each
loaded the organisation's whole row, which decrypts every secret column of it: one this server cannot read
made all three a 500 for exactly that organisation, and the rotate is the only writer of a portal token. Now
the flags are read from what the columns store, never decrypted (a value this server cannot read is a value
set), and a rotate is written by the organisation's id - the bind encrypts it, nothing is decrypted.

The set-up is test_requests_secret_it_cannot_read.py's - F1's two organisations, each with its portal token
saved under this server's key and one organisation administrator; a secret saved under another key written
straight into its column with SQL."""
from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

import app.db.base as base
from app.crypto import CryptoError
from app.db import models as m
from app.main import app
from app.tests import test_requests_secret_it_cannot_read as shared
from app.tests.accounts import headers_for, login, make_user, own_code

# the shared set-up's fixtures - F1's two organisations, their portal tokens, the app's log heard by caplog -
# and its names
orgs, portal_orgs, _heard_here = shared.orgs, shared.portal_orgs, shared._heard_here
ANN, BO, NOT_FOUND, TOKEN, WRONG = shared.ANN, shared.BO, shared.NOT_FOUND, shared.TOKEN, shared.WRONG
_said, _under_another_key = shared._said, shared._under_another_key


WEBHOOK = "webhook-secret-0123456789abcdef"     # each organisation's own, saved under this server's key
ROTATE = "rotate_secret"                         # the audit row of a rotation (manage/integration.py)


@pytest.fixture
def wired(portal_orgs):
    """portal_orgs, each organisation's webhook secret saved too and its beacon token saved empty (through the
    model, while every secret can still be read): of the three secrets the Integration screen shows, two set
    and one not. An empty value is stored as it is - crypto.encrypt passes None and "" through - so a secret
    not set is NULL or "" in its column, never a Fernet token."""
    for tid in portal_orgs:
        with base.SessionLocal() as s:
            tenant = s.get(m.Tenant, tid)
            tenant.webhook_secret, tenant.ingest_token = WEBHOOK, ""
            s.commit()
    return portal_orgs


def _admin(client, tid: str) -> tuple[str, dict]:
    """A new organisation administrator of `tid`: (their address, an Authorization header)."""
    admin = make_user(tid, "org_admin")
    return admin["email"], {"Authorization": f"Bearer {login(client, admin)}"}


def _integration(client, tid: str, auth: dict) -> tuple:
    """What Manage -> Integration shows of the organisation, by both its reads: the config's three flags (the
    webhook secret, the beacon token, the portal token), the values it shows (only right after a rotate -
    none here), whether its two addresses name the organisation; the health's two flags and its counts
    (campaigns linked to GoPhish and in all, events of no integration source, each source's events)."""
    url = f"/api/v1/tenants/{tid}/manage/integration"
    config, health = client.get(url, headers=auth), client.get(f"{url}/status", headers=auth)
    assert (config.status_code, health.status_code) == (200, 200), (config.text, health.text)
    c, h = config.json(), health.json()
    return ((c["webhook_secret_set"], c["ingest_token_set"], c["portal_service_token_set"]),
            (c["webhook_secret"], c["ingest_token"], c["portal_service_token"]),
            all(address.endswith(f"?tenant_id={tid}") for address in (c["webhook_url"], c["beacon_url"])),
            (h["webhook_secret_set"], h["ingest_token_set"]),
            (h["linked_campaigns"], h["total_campaigns"], h["other_events"],
             [(one["source"], one["total_events"]) for one in h["sources"]]))


def _rotated(client, tid: str, auth: dict, field: str) -> str:
    """POST .../manage/integration/rotate: the new value of `field`, as its answer shows it - once."""
    r = client.post(f"/api/v1/tenants/{tid}/manage/integration/rotate", headers=auth,
                    json={"field": field, "code": own_code(auth)})
    assert r.status_code == 200, r.text
    answer = r.json()
    assert (answer["tenant_id"], answer["field"], len(answer["value"])) == (tid, field, 43), answer
    return answer["value"]


def _kept(tid: str, column: str) -> tuple[str, str]:
    """(what the organisation's secret `column` holds, as stored; what it reads as) - the column alone."""
    with base.SessionLocal() as s:
        raw = s.execute(text(f"SELECT {column} FROM tenants WHERE id = :id"), {"id": tid}).scalar()
        value = s.execute(select(getattr(m.Tenant, column)).where(m.Tenant.id == tid)).scalar()
    return raw, value


def _rotations(tid: str) -> list[tuple[str, dict]]:
    """The organisation's audit rows of a rotation: (actor, detail), by the field rotated."""
    a = m.AuditLog
    with base.SessionLocal() as s:
        return sorted(((actor, detail) for actor, detail in s.execute(
            select(a.actor, a.detail).where(a.tenant_id == tid, a.action == ROTATE))),
            key=lambda row: row[1]["field"])


# By hand, before any rotate (both organisations): the webhook secret and the portal token set, the beacon
# token empty - not set - on both reads; nothing shown; F1's two campaigns, Winter and Spring, neither linked
# to GoPhish; its four events (Ann's three, Bo's report) seeded with no metadata - of no integration source -,
# none from GoPhish or the beacon.
COUNTS = (0, 2, 4, [("gophish", 0), ("beacon", 0)])
SHOWN = ((True, False, True), (None, None, None), True, (True, False), COUNTS)


def test_the_integration_screen_answers_it_and_its_new_portal_token_lets_the_portal_in(wired, caplog):
    """N3050 (the second review's R1): the portal's token itself cannot be read - the warning sends the
    operator to Manage -> Integration for a new one, and that screen answers as for any organisation: its
    flags read from what the columns hold, never decrypted (a value this server cannot read is a value set),
    and the rotate writes the new token by the organisation's id - the bind encrypts it, nothing is
    decrypted. The way back, end to end: the portal's calls with the new token answer 200, the token it had
    is a wrong one, and the organisation's row reads whole again.

    By hand: SHOWN, before the rotate and after it; the rotate's answer - the organisation, the field and a
    new value of 43 characters (secrets.token_urlsafe(32)), stored encrypted under this server's key - and
    its audit row naming the administrator and the field; the portal then reads Ann and Bo; the old token
    401 with a wrong token's words, logged for neither organisation (both tokens read now)."""
    readable, unreadable = wired
    _under_another_key(unreadable, ("portal_service_token",))
    caplog.set_level(logging.WARNING)
    client = TestClient(app)
    said = {}
    for tid in wired:
        email, auth = _admin(client, tid)
        before = _integration(client, tid, auth)
        token = _rotated(client, tid, auth, "portal_service_token")
        caplog.clear()
        portal = f"/api/v1/tenants/{tid}/portal/employees"
        new = client.get(portal, headers={"X-Portal-Token": token})
        old = client.get(portal, headers={"X-Portal-Token": TOKEN})
        raw, read = _kept(tid, "portal_service_token")
        with base.SessionLocal() as s:
            whole = s.get(m.Tenant, tid).portal_service_token      # the row reads whole again
        said[tid] = (before, _integration(client, tid, auth), new.status_code,
                     sorted(one["email"] for one in new.json()), (old.status_code, old.json()), _said(caplog),
                     raw.startswith("gAAAAA") and token not in raw, read == whole == token, _rotations(tid),
                     email)
    for tid, (*answers, rotations, email) in said.items():
        assert answers == [SHOWN, SHOWN, 200, [ANN, BO], (401, WRONG), [], True, True], tid
        assert rotations == [(email, {"field": "portal_service_token"})], tid


def test_the_integration_screen_answers_it_with_another_secret_unreadable(wired):
    """N3050: its webhook secret unreadable - and its GoPhish key and its two directory passwords - the
    Integration screen answers as for any organisation, each flag right, and the webhook secret and the
    beacon token can each be replaced from it: their way back too. Only what was rotated is written: the
    organisation's other secrets stay as they were (each still fails when it is read), and its portal goes
    on with its token.

    By hand: SHOWN before; after the two rotates every flag set - the config's three, the health's two -,
    nothing shown, the same counts; each column read alone gives its new value, stored encrypted under this
    server's key; two audit rows, one per field, naming the administrator."""
    readable, unreadable = wired
    _under_another_key(unreadable, ("webhook_secret", "gophish_api_key", "entra_client_secret",
                                    "ldap_bind_password"))
    client = TestClient(app)
    said, new = {}, {}
    for tid in wired:
        email, auth = _admin(client, tid)
        before = _integration(client, tid, auth)
        new[tid] = {field: _rotated(client, tid, auth, field) for field in ("ingest_token", "webhook_secret")}
        kept = [(raw.startswith("gAAAAA"), value not in raw, read == value)
                for (raw, read), value in ((_kept(tid, field), value) for field, value in new[tid].items())]
        portal = client.get(f"/api/v1/tenants/{tid}/portal/employees", headers={"X-Portal-Token": TOKEN})
        said[tid] = (before, _integration(client, tid, auth), kept, portal.status_code,
                     _rotations(tid) == [(email, {"field": field}) for field in new[tid]])
    after = ((True, True, True), (None, None, None), True, (True, True), COUNTS)
    assert said[unreadable] == said[readable] == (SHOWN, after, [(True, True, True)] * 2, 200, True)
    with base.SessionLocal() as s:
        tenant = s.get(m.Tenant, readable)        # the ordinary organisation's row reads whole
        assert (tenant.ingest_token, tenant.webhook_secret) == (new[readable]["ingest_token"],
                                                                new[readable]["webhook_secret"])
    with base.SessionLocal() as s:
        for column in ("gophish_api_key", "entra_client_secret", "ldap_bind_password"):
            with pytest.raises(CryptoError):
                getattr(s.get(m.Tenant, unreadable), column)       # as they were


def test_an_organisation_that_does_not_exist_is_still_refused(fresh_db):
    """What the read by the id keeps of the row's: no such organisation - 404 "tenant not found" for the
    Integration screen's two reads and its rotate (a super administrator may name any organisation), and
    nothing written - no audit row."""
    client = TestClient(app)
    boss, gone = headers_for(client, None, "super_admin"), "no-such-organisation"
    integration = f"/api/v1/tenants/{gone}/manage/integration"
    answers = [client.get(integration, headers=boss), client.get(f"{integration}/status", headers=boss),
               client.post(f"{integration}/rotate", headers=boss,
                           json={"field": "portal_service_token", "code": own_code(boss)})]
    assert [(r.status_code, r.json()) for r in answers] == [(404, NOT_FOUND)] * 3
    assert _rotations(gone) == []
