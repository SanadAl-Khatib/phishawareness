"""The rest of F1 (the manager's N2984 - Phase 9b's round, chat 65): an organisation whose secret columns this
server cannot decrypt - saved under another ENCRYPTION_KEY - is served like any other where a request only
checks that the organisation exists, or reads one of its secrets. Before, each of these loaded the
organisation's whole row, and loading it decrypts its six EncryptedSecret columns (crypto.decrypt raises
CryptoError on a value saved under another key): event ingestion by JSON and by CSV (api/routes.py
ingest_events, _ingest_csv_rows), every Manage module's check that the organisation exists
(api/manage/common._require_tenant), the portal's token check (api/routes_portal.require_portal_token) - so
every endpoint of the portal's router - and security.portal_service_token, which caught the error but so took
ANY unreadable secret for an unreadable token (a sign-in the portal forwards was then "not proved"). Now each
reads only what it needs: the id; the portal's token, with the other five secret columns deferred (a handler
that reads one still gets it); the portal's alert and summary take the organisation's lock by its id (N2985),
as the summary's and the recompute's locks already do (FX60, F1). When the portal's token ITSELF cannot be
read, the portal's calls are refused as a wrong token's are - 401, the same words - and each is logged once,
naming the organisation, never a secret: never a 500.

F1's set-up (test_scoring_secret_it_cannot_read.py): two organisations with the same people, campaigns and
events; the secret columns of one are written straight into the columns with SQL, saved under another key.
Only the mail transport is replaced (the development outbox)."""
from __future__ import annotations

import io
import logging

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select, text

import app.db.base as base
from app.api import routes_portal, security
from app.crypto import CryptoError
from app.db import models as m
from app.logging_config import LOGGER_NAME
from app.main import app
from app.scoring import service
from app.tests import test_scoring_secret_it_cannot_read as f1
from app.tests.accounts import headers_for, make_user

orgs = f1.orgs                                       # its fixture: the two organisations of F1's set-up
ANN, BO, EXPECTED, SECRETS, T = f1.ANN, f1.BO, f1.EXPECTED, f1.SECRETS, f1.T
TOKEN = "portal-service-token-0123456789abcdef"     # each organisation's own, saved under this server's key
OTHER = tuple(c for c in SECRETS if c != "portal_service_token")    # the other five (SECRETS: all six)
WRONG = {"detail": "invalid or missing portal service token"}      # the portal's answer to a wrong token
NOT_FOUND = {"detail": "tenant not found"}
ADMIN_IP = "198.51.100.23"


@pytest.fixture(autouse=True)
def _heard_here(monkeypatch):
    """The app's own namespace stops at its handler once configure_logging ran (any test that started the
    app): let caplog hear it too."""
    monkeypatch.setattr(logging.getLogger(LOGGER_NAME), "propagate", True)


@pytest.fixture
def portal_orgs(orgs, dev_mail):
    """F1's two organisations, each with its portal token saved under this server's key (through the model,
    while every secret can still be read) and one active organisation administrator - the alert's and the
    summary's one reader."""
    for tid in orgs:
        with base.SessionLocal() as s:
            s.get(m.Tenant, tid).portal_service_token = TOKEN
            s.commit()
        make_user(tid, "org_admin")
    return orgs


def _under_another_key(tid: str, columns) -> list[str]:
    """The organisation's `columns` hold values saved under ANOTHER key - written straight into the columns
    with SQL, never through the model; what they hold now is returned. The premise, checked: loading the
    organisation's whole row fails, as the four checks' loads did."""
    other = Fernet(Fernet.generate_key())
    values = {c: other.encrypt(f"{c} under another key".encode()).decode() for c in columns}
    with base.SessionLocal() as s:
        s.execute(text(f"UPDATE tenants SET {', '.join(f'{c} = :{c}' for c in columns)} WHERE id = :id"),
                  {**values, "id": tid})
        s.commit()
    with base.SessionLocal() as s, pytest.raises(CryptoError):
        s.get(m.Tenant, tid)
    return list(values.values())


def _ids(tid: str) -> tuple[dict, dict]:
    """({address: employee id}, {campaign name: id}) of the organisation."""
    p, c = m.Employee, m.Campaign
    with base.SessionLocal() as s:
        people = dict(s.execute(select(p.email, p.id).where(p.tenant_id == tid)).all())
        campaigns = dict(s.execute(select(c.name, c.id).where(c.tenant_id == tid)).all())
    return people, campaigns


def _events(tid: str) -> list[tuple[str, str, str]]:
    """The organisation's events as (address, campaign, kind), sorted."""
    e, p, c = m.InteractionEvent, m.Employee, m.Campaign
    with base.SessionLocal() as s:
        return sorted((email, name, kind.value) for email, name, kind in s.execute(
            select(p.email, c.name, e.event_type).join(p, p.id == e.employee_id)
            .join(c, c.id == e.campaign_id).where(e.tenant_id == tid)))


# By hand: F1's four events - Ann clicked Winter, clicked and submitted Spring; Bo reported Winter - and the
# one each test ingests for Bo.
F1_EVENTS = [(ANN, "Spring", "clicked"), (ANN, "Spring", "submitted"), (ANN, "Winter", "clicked"),
             (BO, "Winter", "reported")]


def test_its_events_are_ingested_by_json(orgs):
    """POST .../events: Bo clicks Spring - one event, ingested, none rejected (api/routes.py
    ingest_events)."""
    client = TestClient(app)
    auth = {tid: headers_for(client, tid, "org_admin") for tid in orgs}
    _under_another_key(orgs[1], SECRETS)
    for tid in orgs:
        people, campaigns = _ids(tid)
        one = {"campaign_id": campaigns["Spring"], "employee_id": people[BO], "event_type": "clicked",
               "occurred_at": T.isoformat()}
        r = client.post(f"/api/v1/tenants/{tid}/events", headers=auth[tid], json={"events": [one]})
        assert (r.status_code, r.json()) == (200, {"ingested": 1, "rejected": 0, "tenant_id": tid}), r.text
    assert _events(orgs[1]) == _events(orgs[0]) == sorted([*F1_EVENTS, (BO, "Spring", "clicked")])


def test_its_events_are_ingested_by_csv(orgs):
    """POST .../events/csv: Bo opens Winter - one row, ingested, none rejected (api/routes.py
    _ingest_csv_rows)."""
    client = TestClient(app)
    auth = {tid: headers_for(client, tid, "org_admin") for tid in orgs}
    _under_another_key(orgs[1], SECRETS)
    for tid in orgs:
        people, campaigns = _ids(tid)
        rows = ("campaign_id,employee_id,event_type,occurred_at\n"
                f"{campaigns['Winter']},{people[BO]},opened,{T.isoformat()}\n")
        r = client.post(f"/api/v1/tenants/{tid}/events/csv", headers=auth[tid],
                        files={"file": ("events.csv", io.BytesIO(rows.encode()), "text/csv")})
        assert (r.status_code, r.json()) == (200, {"ingested": 1, "rejected": 0, "tenant_id": tid}), r.text
    assert _events(orgs[1]) == _events(orgs[0]) == sorted([*F1_EVENTS, (BO, "Winter", "opened")])


def test_the_manage_modules_answer_it(orgs):
    """Every Manage module that checks the organisation (manage/common._require_tenant: campaigns, roster,
    service tokens, users) answers it as it answers the ordinary one - its reads, and a write of two of them
    that loads nothing more of the organisation. By hand: F1's campaigns, Winter and Spring (tier 1, a
    credential harvest, completed, no targets, two events each); Ann and Bo (Finance, Clerk), never scored -
    the export's figures empty, 0 campaigns; no service token yet; the one organisation administrator; the
    campaign made a draft, the token made shown once ("pa_svc_" and its random part)."""
    client = TestClient(app)
    auth = {tid: headers_for(client, tid, "org_admin") for tid in orgs}
    _under_another_key(orgs[1], SECRETS)
    said = {}
    for tid in orgs:
        url = f"/api/v1/tenants/{tid}/manage"
        got = [client.get(f"{url}/{what}", headers=auth[tid])
               for what in ("campaigns", "employees", "export/employees.csv", "service-tokens", "users")]
        made = [client.post(f"{url}/campaigns", headers=auth[tid],
                            json={"name": "Autumn", "tier": 2, "attack_vector": "credential_harvest"}),
                client.post(f"{url}/service-tokens", headers=auth[tid],
                            json={"name": "the ingest script", "scopes": ["events:write"]})]
        assert [r.status_code for r in got + made] == [200] * 5 + [201] * 2, [r.text for r in got + made]
        campaigns, roster, export, tokens, users = got
        said[tid] = (sorted((c["name"], c["tier"], c["attack_vector"], c["status"], c["targets"], c["events"])
                            for c in campaigns.json()),
                     [(e["email"], e["full_name"], e["department"], e["job_title"], e["active"])
                      for e in roster.json()],
                     sorted(export.text.splitlines()), tokens.json(), [u["role"] for u in users.json()],
                     tuple(made[0].json()[k] for k in ("name", "tier", "attack_vector", "status")),
                     (made[1].json()["name"], made[1].json()["scopes"], made[1].json()["token"][:7]))
    head = ("full_name,email,department,job_title,seniority_level,hrs,hrs_band,susceptibility_index,org_risk,"
            "campaigns_scored")
    assert said[orgs[1]] == said[orgs[0]] == (
        [("Spring", 1, "credential_harvest", "completed", 0, 2),
         ("Winter", 1, "credential_harvest", "completed", 0, 2)],
        [(ANN, "Ann", "Finance", "Clerk", True), (BO, "Bo", "Finance", "Clerk", True)],
        sorted([head, f"Ann,{ANN},Finance,Clerk,,,,,,0", f"Bo,{BO},Finance,Clerk,,,,,,0"]), [], ["org_admin"],
        ("Autumn", 2, "credential_harvest", "draft"), ("the ingest script", ["events:write"], "pa_svc_"))


def _portal_calls(tid: str) -> list[tuple[str, str, dict]]:
    """Every endpoint of the portal's router, each as the portal calls it: (method, path, the request's
    keywords)."""
    people, _ = _ids(tid)
    p = f"/api/v1/tenants/{tid}/portal"
    return [("GET", f"{p}/employees", {}),
            ("GET", f"{p}/employees/by-email", {"params": {"email": ANN}}),
            ("POST", f"{p}/employees/{people[BO]}/risk-floor", {"json": {"value": 35}}),
            ("POST", f"{p}/employees/{people[ANN]}/inperson-flag", {"json": {"on": True, "reason": "stuck"}}),
            ("POST", f"{p}/security-alerts", {"json": {"kind": "copied_device", "email": ANN,
                                                      "browser": "Chrome on Windows",
                                                      "network": "198.51.100.0/24"}}),
            ("POST", f"{p}/review-summary", {"json": {"entries": 1, "high": 0, "employees": 1}}),
            ("GET", f"{p}/sign-in-countries", {})]


def _signal(one: dict, name: str) -> tuple:
    return (one["email"], one["organisation"] == name, one["hrs"], one["hrs_band"], one["campaigns_scored"],
            one["campaigns_engaged"], one["risk_floor"], one["needs_inperson_awareness"],
            one["inperson_reason"], one["inperson_since"] is not None, one["active"])


def test_the_portal_serves_it(portal_orgs, monkeypatch):
    """Every endpoint of the portal's router answers it, with its own token, as it answers the ordinary one -
    though its other five secrets cannot be read. What each reads of the organisation: the two lists and the
    two writes its name (_signal: the session's identity map holds the dependency's row), the risk floor
    its two scoring settings too (F1), the alert and the summary its name - under its lock, by its id now
    (N2985) - and the countries' setting its id.

    By hand: nobody scored yet - 0.0, Low, 0 campaigns (no score row); Bo's floor of 35 re-folds the scores,
    at T (the scoring service's clock, as F1's Recompute test sets it): his own 0.0 (a report alone: -10,
    clamped) is raised to 35.0 - Moderate (25 to 49) - with his one campaign scored, none engaged with;
    Ann's as F1's EXPECTED derives them - 33.0, Moderate, 2 campaigns scored, both engaged with - marked
    for in-person awareness, the reason kept, the time stamped; the alert and the summary sent to the one
    administrator; the countries' setting Off - none saved."""
    names = {portal_orgs[0]: "Readable", portal_orgs[1]: "Unreadable"}
    monkeypatch.setattr(service, "datetime", f1._AtT)
    _under_another_key(portal_orgs[1], OTHER)
    client = TestClient(app)
    said = {}
    for tid in portal_orgs:
        rs = [client.request(method, path, headers={"X-Portal-Token": TOKEN}, **kw)
              for method, path, kw in _portal_calls(tid)]
        assert [r.status_code for r in rs] == [200] * 7, [r.text for r in rs]
        listed, ann, floor, inperson, alert, summary, countries = (r.json() for r in rs)
        said[tid] = (sorted(_signal(one, names[tid]) for one in listed), _signal(ann, names[tid]),
                     _signal(floor, names[tid]), _signal(inperson, names[tid]), alert, summary, countries)
    nobody = (True, 0.0, "Low", 0, 0, None, False, None, False, True)
    assert said[portal_orgs[1]] == said[portal_orgs[0]] == (
        [(ANN, *nobody), (BO, *nobody)], (ANN, *nobody),
        (BO, True, 35.0, "Moderate", 1, 0, 35.0, False, None, False, True),
        (ANN, True, *(EXPECTED[ANN][i] for i in (0, 1, 4, 5)), None, True, "stuck", True, True),
        {"status": "sent", "admins": 1}, {"status": "sent", "admins": 1},
        {"mode": "off", "countries": [], "time_zone": None, "second_source": False})


def _said(caplog) -> list:
    return [r for r in caplog.records if r.name == routes_portal.log.name]


def test_its_portal_token_unreadable_is_refused_as_a_wrong_token(portal_orgs, caplog):
    """The portal's own token saved under another key: every endpoint of the router refuses the call as it
    refuses a wrong token - 401, the same words - never a 500; each call logged once, a warning that names the
    organisation and why, never a token (the one the portal sent, the one stored). The ordinary
    organisation's calls with a wrong token: the same answer, nothing logged."""
    readable, unreadable = portal_orgs
    stored = _under_another_key(unreadable, ("portal_service_token",))
    caplog.set_level(logging.WARNING)
    client = TestClient(app, raise_server_exceptions=False)
    heard = []
    for (method, path, kw), (wrong_method, wrong_path, wrong_kw) in zip(_portal_calls(unreadable),
                                                                       _portal_calls(readable), strict=True):
        caplog.clear()
        r = client.request(method, path, headers={"X-Portal-Token": TOKEN}, **kw)
        assert r.status_code == 401, (method, path, r.status_code, r.text)
        assert r.json() == WRONG
        heard.append(caplog.text)
        [line] = _said(caplog)
        assert line.levelname == "WARNING" and unreadable in line.getMessage()
        assert "its portal service token cannot be read under this server's key" in line.getMessage()
        caplog.clear()
        r = client.request(wrong_method, wrong_path, headers={"X-Portal-Token": TOKEN[::-1]}, **wrong_kw)
        assert (r.status_code, r.json(), _said(caplog)) == (401, WRONG, [])
    for secret in (TOKEN, TOKEN[::-1], *stored):
        assert not any(secret in said for said in heard)


def _forwarding(tid: str) -> dict:
    return {security.PORTAL_TOKEN_HEADER: TOKEN, security.PORTAL_TENANT_HEADER: tid,
            security.PORTAL_CLIENT_IP_HEADER: ADMIN_IP, security.PORTAL_CLIENT_UA_HEADER: "Firefox"}


def test_its_portal_token_is_read_alone(portal_orgs):
    """security.portal_service_token - what proves the sign-ins the portal forwards (portal_forwarded) and the
    rate limiter's portal calls (ratelimit._stored_digest): the token, whatever the other five hold; None,
    no proof, when the token itself cannot be read - as before."""
    readable, unreadable = portal_orgs
    _under_another_key(unreadable, OTHER)
    with base.SessionLocal() as s:
        assert [security.portal_service_token(s, tid) for tid in portal_orgs] == [TOKEN, TOKEN]
        assert security.portal_forwarded(_forwarding(unreadable), s) == (ADMIN_IP, "Firefox", unreadable)
    _under_another_key(unreadable, ("portal_service_token",))
    with base.SessionLocal() as s:
        assert security.portal_service_token(s, unreadable) is None
        assert security.portal_forwarded(_forwarding(unreadable), s) is None


def test_an_organisation_that_does_not_exist_is_still_refused(fresh_db):
    """What the checks by the id keep of the row's: no such organisation - 404 "tenant not found" for both
    ingestions and a Manage module (a super administrator may name any organisation) and for the portal; no
    portal token for it (None)."""
    client = TestClient(app)
    boss, gone = headers_for(client, None, "super_admin"), "no-such-organisation"
    rows = io.BytesIO(b"campaign_id,employee_id,event_type\n")
    answers = [client.post(f"/api/v1/tenants/{gone}/events", headers=boss, json={"events": []}),
               client.post(f"/api/v1/tenants/{gone}/events/csv", headers=boss,
                           files={"file": ("events.csv", rows, "text/csv")}),
               client.get(f"/api/v1/tenants/{gone}/manage/campaigns", headers=boss),
               client.get(f"/api/v1/tenants/{gone}/portal/employees", headers={"X-Portal-Token": TOKEN})]
    assert [(r.status_code, r.json()) for r in answers] == [(404, NOT_FOUND)] * 4
    with base.SessionLocal() as s:
        assert security.portal_service_token(s, gone) is None
