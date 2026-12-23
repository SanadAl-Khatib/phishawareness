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
read, the portal's calls are refused as a wrong token's are - 401, the same words - and logged, naming the
organisation and why, in the CryptoError's own words (the second review's R2: a key setting that holds no
key is said as such), never a secret: never a 500. Logged at once, then at most once an hour per organisation,
with how many of its calls were left out (N3040): a portal syncing every few minutes would say it at every
call. A sign-in its portal forwards meanwhile is logged as not proved because the token cannot be read (R2).

F1's set-up (test_scoring_secret_it_cannot_read.py): two organisations with the same people, campaigns and
events; the secret columns of one are written straight into the columns with SQL, saved under another key.
Only the mail transport is replaced (the development outbox) - and, for the warning's hour, the router's clock
(sessions._now)."""
from __future__ import annotations

import io
import logging
import threading
from datetime import timedelta

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import event, inspect, select, text

import app.db.base as base
from app.accounts import sessions
from app.api import routes_portal, security
from app.config import settings
from app.crypto import CryptoError
from app.db import models as m
from app.logging_config import LOGGER_NAME
from app.main import app
from app.scoring import service
from app.tests import test_scoring_secret_it_cannot_read as f1
from app.tests.accounts import headers_for, make_user, own_code

orgs = f1.orgs                                       # its fixture: the two organisations of F1's set-up
ANN, BO, EXPECTED, SECRETS, T = f1.ANN, f1.BO, f1.EXPECTED, f1.SECRETS, f1.T
TOKEN = "portal-service-token-0123456789abcdef"     # each organisation's own, saved under this server's key
OTHER = tuple(c for c in SECRETS if c != "portal_service_token")    # the other five (SECRETS: all six)
WRONG = {"detail": "invalid or missing portal service token"}      # the portal's answer to a wrong token
NOT_FOUND = {"detail": "tenant not found"}
ADMIN_IP = "198.51.100.23"
# why a secret cannot be read, as crypto.py's CryptoError says it (R2) - each names a setting, never a value:
UNDER_ANOTHER_KEY = "failed to decrypt a stored secret - ENCRYPTION_KEY may have changed since it was saved"
NO_KEY = "ENCRYPTION_OLD_KEYS holds a value that is not a Fernet key"         # crypto._fernet's, a setting's
NOT_A_KEY = "not-a-fernet-key"                   # an old key mistyped (the second review's probe 1, step 4)


@pytest.fixture(autouse=True)
def _heard_here(monkeypatch):
    """The app's own namespace stops at its handler once configure_logging ran (any test that started the
    app): let caplog hear it too."""
    monkeypatch.setattr(logging.getLogger(LOGGER_NAME), "propagate", True)


@pytest.fixture(autouse=True)
def _nothing_said_yet(monkeypatch):
    """No warning of an unreadable token said yet in this process (N3040), as when it starts."""
    monkeypatch.setattr(routes_portal, "_unreadable", {}, raising=False)


@pytest.fixture
def clock(monkeypatch):
    """The router's clock (sessions._now) at [the moment the test sets], T at first."""
    now = [T]
    monkeypatch.setattr(sessions, "_now", lambda: now[0])
    return now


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
    with SQL, never through the model; what they hold now is returned. The premise, checked: each of them
    fails when it is read (the row itself loads: N3750)."""
    other = Fernet(Fernet.generate_key())
    values = {c: other.encrypt(f"{c} under another key".encode()).decode() for c in columns}
    with base.SessionLocal() as s:
        s.execute(text(f"UPDATE tenants SET {', '.join(f'{c} = :{c}' for c in columns)} WHERE id = :id"),
                  {**values, "id": tid})
        s.commit()
    with base.SessionLocal() as s:
        for column in columns:
            with pytest.raises(CryptoError):
                getattr(s.get(m.Tenant, tid), column)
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
                            json={"name": "the ingest script", "scopes": ["events:write"],
                                  "code": own_code(auth[tid])})]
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
    (N2985) - and the countries' setting its id. The alert and the summary sent again answer throttled, as
    for any organisation (the second review's R3): those two answers come after a rollback, which expires the
    dependency's row (read again after one: the test below).

    By hand: nobody scored yet - 0.0, Low, 0 campaigns (no score row); Bo's floor of 35 re-folds the scores,
    at T (the scoring service's clock, as F1's Recompute test sets it): his own 0.0 (a report alone: -10,
    clamped) is raised to 35.0 - Moderate (25 to 49) - with his one campaign scored, none engaged with;
    Ann's as F1's EXPECTED derives them - 33.0, Moderate, 2 campaigns scored, both engaged with - marked
    for in-person awareness, the reason kept, the time stamped; the alert and the summary sent to the one
    administrator; the countries' setting Off - none saved. Again, at once: the alert about the same employee
    and kind within the hour - throttled, why "hour", no administrator told; the summary within its day -
    throttled, none told."""
    names = {portal_orgs[0]: "Readable", portal_orgs[1]: "Unreadable"}
    monkeypatch.setattr(service, "datetime", f1._AtT)
    _under_another_key(portal_orgs[1], OTHER)
    client = TestClient(app)
    said = {}
    for tid in portal_orgs:
        calls = _portal_calls(tid)
        rs = [client.request(method, path, headers={"X-Portal-Token": TOKEN}, **kw)
              for method, path, kw in calls + calls[4:6]]           # the alert and the summary twice
        assert [r.status_code for r in rs] == [200] * 9, [r.text for r in rs]
        listed, ann, floor, inperson, *rest = (r.json() for r in rs)
        said[tid] = (sorted(_signal(one, names[tid]) for one in listed), _signal(ann, names[tid]),
                     _signal(floor, names[tid]), _signal(inperson, names[tid]), *rest)
    nobody = (True, 0.0, "Low", 0, 0, None, False, None, False, True)
    assert said[portal_orgs[1]] == said[portal_orgs[0]] == (
        [(ANN, *nobody), (BO, *nobody)], (ANN, *nobody),
        (BO, True, 35.0, "Moderate", 1, 0, 35.0, False, None, False, True),
        (ANN, True, *(EXPECTED[ANN][i] for i in (0, 1, 4, 5)), None, True, "stuck", True, True),
        {"status": "sent", "admins": 1}, {"status": "sent", "admins": 1},
        {"mode": "off", "countries": [], "time_zone": None, "second_source": False},
        {"status": "throttled", "admins": 0, "why": "hour"}, {"status": "throttled", "admins": 0})


def test_its_row_is_read_after_a_rollback_as_before_it(portal_orgs):
    """The second review's R3, ended by the model (N3750, N3755): the token check hands its handlers the
    organisation's row, and a throttled alert and summary roll back, which expires it. Its name, read after
    either, came with the whole row - every secret decrypted, a CryptoError for the five this server cannot
    read here. It is loaded again without one."""
    _, unreadable = portal_orgs
    _under_another_key(unreadable, OTHER)
    seen = []

    def listen(conn, cursor, statement, parameters, context, executemany):
        seen.append(statement)
    alert = routes_portal.SecurityAlertIn(kind="copied_device", email=ANN)
    summary = routes_portal.PortalSummaryIn(entries=1, employees=1)
    with base.SessionLocal() as s:
        tenant = routes_portal.require_portal_token(unreadable, s, TOKEN)
        for tell, body in ((routes_portal.portal_security_alert, alert),
                           (routes_portal.portal_review_summary, summary)):
            assert [tell(unreadable, body, s, tenant)["status"] for _ in range(2)] == ["sent", "throttled"]
            assert "name" in inspect(tenant).expired_attributes          # its rollback expired the row
            seen.clear()
            event.listen(base.engine, "before_cursor_execute", listen)
            try:
                assert tenant.name == "Unreadable"
            finally:
                event.remove(base.engine, "before_cursor_execute", listen)
            assert len(seen) == 1 and not any(column in seen[0] for column in SECRETS), seen


def _said(caplog) -> list:
    return [r for r in caplog.records if r.name == routes_portal.log.name]


def _warning(tid: str, left_out: int = 0, why: str = UNDER_ANOTHER_KEY) -> str:
    """The warning of an unreadable token, by hand: N2987's words, with why it cannot be read as the
    CryptoError says it (the second review's R2 - changed on purpose: it gave one cause, "ENCRYPTION_KEY may
    have changed since it was saved", for every CryptoError) and N3040's count of the calls left out since its
    last line when there were any."""
    more = f" - {left_out} more such calls since the last such line" if left_out else ""
    return (f"a portal call for organisation {tid} was refused as a wrong token is: its portal service "
            f"token cannot be read ({why}) - list the old key in ENCRYPTION_OLD_KEYS, or generate a new "
            f"token (Manage -> Integration) and enter it in the portal's Settings{more}")


def test_an_old_key_that_is_no_key_is_said_as_such(portal_orgs, caplog, monkeypatch):
    """R2: the warning says the CryptoError's own message, which names a setting, never a value. An old key
    mistyped in ENCRYPTION_OLD_KEYS - as the warning's first remedy asks to list one - is no Fernet key: then
    no secret can be read, the ordinary organisation's own token neither, and the warning says that, not that
    ENCRYPTION_KEY may have changed (which the operator, having listed the key, would not believe); never the
    setting's value. The setting put right: the same call answers."""
    readable, _ = portal_orgs
    caplog.set_level(logging.WARNING)
    client = TestClient(app, raise_server_exceptions=False)
    path = f"/api/v1/tenants/{readable}/portal/employees"
    right = settings.ENCRYPTION_OLD_KEYS
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", NOT_A_KEY)
    r = client.get(path, headers={"X-Portal-Token": TOKEN})
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", right)
    assert (r.status_code, r.json()) == (401, WRONG)
    assert [(line.levelname, line.getMessage()) for line in _said(caplog)] == [
        ("WARNING", _warning(readable, why=NO_KEY))]
    assert NOT_A_KEY not in caplog.text and TOKEN not in caplog.text
    assert client.get(path, headers={"X-Portal-Token": TOKEN}).status_code == 200


def test_its_portal_token_unreadable_is_refused_as_a_wrong_token(portal_orgs, caplog, clock):
    """The portal's own token saved under another key: every endpoint of the router refuses the call as it
    refuses a wrong token - 401, the same words - never a 500; each call logged, a warning that names the
    organisation and why, never a token (the one the portal sent, the one stored) - the calls an hour apart
    here, as the warning is said at most once an hour per organisation (N3040; changed on purpose: each call
    was logged before). The ordinary organisation's calls with a wrong token: the same answer, nothing
    logged."""
    readable, unreadable = portal_orgs
    stored = _under_another_key(unreadable, ("portal_service_token",))
    caplog.set_level(logging.WARNING)
    client = TestClient(app, raise_server_exceptions=False)
    heard = []
    for hours, ((method, path, kw), (wrong_method, wrong_path, wrong_kw)) in enumerate(zip(
            _portal_calls(unreadable), _portal_calls(readable), strict=True)):
        clock[0] = T + timedelta(hours=hours)
        caplog.clear()
        r = client.request(method, path, headers={"X-Portal-Token": TOKEN}, **kw)
        assert r.status_code == 401, (method, path, r.status_code, r.text)
        assert r.json() == WRONG
        heard.append(caplog.text)
        [line] = _said(caplog)
        assert (line.levelname, line.getMessage()) == ("WARNING", _warning(unreadable)), (method, path)
        caplog.clear()
        r = client.request(wrong_method, wrong_path, headers={"X-Portal-Token": TOKEN[::-1]}, **wrong_kw)
        assert (r.status_code, r.json(), _said(caplog)) == (401, WRONG, [])
    for secret in (TOKEN, TOKEN[::-1], *stored):
        assert not any(secret in said for said in heard)


def test_its_unreadable_token_is_said_at_most_once_an_hour_per_organisation(portal_orgs, caplog, clock):
    """N3040 (the cheap builder's open question 3; the manager's call): a portal syncs every few minutes and
    makes several calls a run, each refused while its token cannot be read - the warning is said at once,
    then at most once an hour per organisation, with how many of its calls were left out since its last line.
    Every call is still refused as a wrong token is - 401, the same words - and no line holds a token.

    Both organisations' tokens unreadable here: A, then B; each call the next endpoint of the router in turn.
    By hand, an hour = 60 minutes:
      T              A      said - its first, nothing left out
      T + 30:00      A, B   A quiet (30:00 since its line, under the hour - 1 left out); B said: its own
      T + 59:59      A, B   A quiet (59:59 - 2 left out); B quiet (29:59 since its line - 1 left out)
      T + 1:00:00    A      said, 2 more - an hour since its line is not under the hour
      T + 1:30:00    B      said, 1 more - an hour since its own
      T + 2:00:00    A      said, none more - nothing left out since T + 1:00:00"""
    a, b = portal_orgs
    stored = [value for tid in (a, b) for value in _under_another_key(tid, ("portal_service_token",))]
    caplog.set_level(logging.WARNING)
    client = TestClient(app, raise_server_exceptions=False)
    calls = {tid: iter(_portal_calls(tid)) for tid in portal_orgs}
    heard = []

    def at(after: timedelta, *tids: str) -> None:
        clock[0] = T + after
        for tid in tids:
            method, path, kw = next(calls[tid])
            caplog.clear()
            r = client.request(method, path, headers={"X-Portal-Token": TOKEN}, **kw)
            assert (r.status_code, r.json()) == (401, WRONG), (method, path, r.text)
            heard.extend((line.levelname, line.getMessage()) for line in _said(caplog))

    at(timedelta(0), a)
    at(timedelta(minutes=30), a, b)
    at(timedelta(minutes=59, seconds=59), a, b)
    at(timedelta(hours=1), a)
    at(timedelta(hours=1, minutes=30), b)
    at(timedelta(hours=2), a)
    assert heard == [("WARNING", _warning(a)), ("WARNING", _warning(b)), ("WARNING", _warning(a, 2)),
                     ("WARNING", _warning(b, 1)), ("WARNING", _warning(a))]
    for secret in (TOKEN, *stored):
        assert not any(secret in said for _, said in heard)


class _Meeting(dict):
    """The record of the warnings said, made to meet: each look into it (get) is made, then waits up to MEET
    seconds for another look before it answers - so two calls at once that are not kept apart both look
    before either notes its line. Under the warning's lock no other look can come - a second call waits at
    the lock - so the first answers alone after MEET, notes its line, and the second looks after it. (Waiting
    before the look would not do: once both are let go, one runs on to its note before the other looks.)"""
    MEET = 2.0

    def __init__(self):
        super().__init__()
        self.meet = threading.Barrier(2, timeout=self.MEET)

    def get(self, key, default=None):
        seen = super().get(key, default)
        try:
            self.meet.wait()
        except threading.BrokenBarrierError:      # no other look came in time (or it broke before): alone
            pass
        return seen


def test_two_of_its_calls_refused_at_once_say_it_once(portal_orgs, caplog, clock, monkeypatch):
    """N3040, thread-safe: the warning's check and its note are one step under a lock, so two of the
    organisation's calls refused at once - each in a thread of its own, as the server's thread pool runs
    them - say it once; the other is counted. By hand: at T both refused, one line; at T + 1:00:00 a third -
    said, 1 more (the second call at T)."""
    _, unreadable = portal_orgs
    _under_another_key(unreadable, ("portal_service_token",))
    monkeypatch.setattr(routes_portal, "_unreadable", _Meeting(), raising=False)
    caplog.set_level(logging.WARNING)
    path = f"/api/v1/tenants/{unreadable}/portal/employees"
    answers = []

    def call() -> None:
        r = TestClient(app, raise_server_exceptions=False).get(path, headers={"X-Portal-Token": TOKEN})
        answers.append((r.status_code, r.json()))
    both = [threading.Thread(target=call) for _ in range(2)]
    for thread in both:
        thread.start()
    for thread in both:
        thread.join(30)
    assert answers == [(401, WRONG)] * 2
    assert [line.getMessage() for line in _said(caplog)] == [_warning(unreadable)]
    caplog.clear()
    clock[0] = T + timedelta(hours=1)
    r = TestClient(app, raise_server_exceptions=False).get(path, headers={"X-Portal-Token": TOKEN})
    assert (r.status_code, r.json()) == (401, WRONG)
    assert [line.getMessage() for line in _said(caplog)] == [_warning(unreadable, 1)]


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


def test_a_sign_in_its_portal_forwards_with_its_token_unreadable_says_why(portal_orgs, caplog):
    """R2's second half: a sign-in the portal forwards is not proved while the organisation's token cannot be
    read - the caller's own address is recorded, as before - and the log says the token cannot be read, and
    why, as the CryptoError says it; it said "there is no portal service token for that organisation (or no
    such organisation)". What portal_service_token answers its other caller, the rate limiter, is unchanged:
    None, no proof (above). Never a token or the address forwarded."""
    _, unreadable = portal_orgs
    stored = _under_another_key(unreadable, ("portal_service_token",))
    caplog.set_level(logging.WARNING)
    with base.SessionLocal() as s:
        assert security.portal_forwarded(_forwarding(unreadable), s) is None
    lines = [(r.levelname, r.getMessage()) for r in caplog.records if r.name == security.log.name]
    assert lines == [("WARNING", f"a sign-in forwarded by a portal for the organisation {unreadable!r} was "
                                 "not proved: its portal service token cannot be read "
                                 f"({UNDER_ANOTHER_KEY}) - the caller's own address is recorded, with no "
                                 "network")]
    for secret in (TOKEN, ADMIN_IP, *stored):
        assert secret not in caplog.text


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
