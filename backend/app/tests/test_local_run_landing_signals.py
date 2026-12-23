"""Phase 9c, chat 73 (I-e; design calls N3740-N3742): POST /sim/seen, where a local run's landing page tells
what it saw - the stay, a field chosen, typing. An address of the landing's own: at 9c's rehearsal a browser
set to block trackers strictly never asked for the page's script, a file called beacon.js, so the page holds
the script itself and its signals go to a name no tracker list looks for.

* It is the beacon's own function (integrations/beacon.ingest_beacon) behind the landing page's gate: what the
  public address answers and stores, this one answers and stores - each refusal too, word for word - and it
  takes nothing the public one refuses.
* On this PC only, as the page (test_local_run_landing.py holds its 404s beside the page's). A console
  session's or sign-in's cookie: the same 202, nothing recorded.
* A run that is not running, a link_only run's stay, an unknown rid: the same 202 as a signal recorded.
* It spends the beacon's budget, never the page's.
"""
import re

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.api import ratelimit, sim_landing
from app.config import settings
from app.db import models as m
from app.main import app
from app.tests.local_runs import organisation, person, runs_path, sent_run, signed_in

SEEN = "/sim/seen"
PUBLIC = "/api/v1/integrations/beacon/events"
TOKEN = "acme-own-beacon-token-0123456789"
ACCEPTED = (202, {"status": "accepted"})
SESSIONS = ("pa_session", "pa_csrf", "pa_pending", "pa_pending_csrf")
COOKIES = (*SESSIONS, *(f"__Host-{c}" for c in SESSIONS), "access_token", "csrf_token")
FOCUS, TYPED, STAY = {"type": "field_focus"}, {"type": "typed_no_submit"}, {"type": "dwell", "seconds": 12}


def pc(client: str = "127.0.0.1") -> TestClient:
    return TestClient(app, base_url="http://127.0.0.1:8000", client=(client, 50000))


@pytest.fixture(autouse=True)
def _default_base(monkeypatch):
    monkeypatch.setattr(settings, "SIM_LANDING_BASE", "")


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


@pytest.fixture
def acme(fresh_db):
    tid = organisation("Acme")
    with base.SessionLocal() as s:
        s.get(m.Tenant, tid).ingest_token = TOKEN
        s.commit()
    return tid


@pytest.fixture
def operator(acme):
    return signed_in(acme, "operator")[0]


def _sent(client, tid, auth, **kw):
    """A run of one person, sent: (its id, the person's id, their rid)."""
    who = person(tid)
    run_id = sent_run(client, tid, auth, [who], **kw)["id"]
    with base.SessionLocal() as s:
        return run_id, who, s.query(m.CampaignTarget).filter_by(campaign_id=run_id).one().gophish_rid


@pytest.fixture
def running(client, acme, operator):
    return _sent(client, acme, operator)


def _tell(tid, rid, *events, at=SEEN, token=TOKEN, browser=None, **kw):
    r = (browser or pc()).post(f"{at}?tenant_id={tid}",
                               json={"token": token, "rid": rid, "events": list(events)}, **kw)
    return r.status_code, r.json()


def _events(run_id):
    """The run's events but its send's own: (kind, value, metadata)."""
    with base.SessionLocal() as s:
        return sorted(((e.event_type.value, e.value, e.event_metadata) for e in
                       s.query(m.InteractionEvent).filter_by(campaign_id=run_id)
                       .filter(m.InteractionEvent.event_type != m.EventType.sent)), key=lambda e: e[0])


def _audits(tid):
    with base.SessionLocal() as s:
        rows = s.query(m.AuditLog).filter_by(tenant_id=tid, action="ingest_beacon_events")
        return sorted(((a.actor, a.detail) for a in rows), key=lambda row: row[1]["count"])


def _waiting():
    with base.SessionLocal() as s:
        return s.query(m.BeaconPending).count()


# --- what it stores ----------------------------------------------------------------------------------------
def test_what_the_page_saw_is_stored_as_the_beacons_with_its_audit_rows(running, acme):
    run_id, who, rid = running
    assert _tell(acme, rid, FOCUS) == ACCEPTED
    assert _tell(acme, rid, STAY, TYPED) == ACCEPTED
    assert _tell(acme, rid, FOCUS) == ACCEPTED                              # stored once
    source = {"source": "beacon"}
    assert _events(run_id) == [("dwell", 12.0, source), ("field_focus", None, source),
                               ("typed_no_submit", None, source)]
    row = {"campaign": run_id, "employee": who}
    assert _audits(acme) == [("landing-beacon", {**row, "count": 1}), ("landing-beacon", {**row, "count": 2})]


def test_the_address_the_page_carries_is_this_one_and_no_tracker_list_looks_for_its_name(running):
    _, _, rid = running
    page = pc().get(f"/sim/l?rid={rid}").text
    [told] = re.findall(r'"endpoint": "([^"]+)"', page)
    assert told == SEEN == sim_landing.SIGNALS
    for word in ("beacon", "track", "analytic", "event", "collect", "pixel", "stat", "log", "ping", "metric",
                 "telemetry", "count", "visit"):
        assert word not in SEEN, word


# --- it takes nothing the beacon would refuse ---------------------------------------------------------------
def _batch(rid, **changed):
    return {"token": TOKEN, "rid": rid, "events": [FOCUS], **changed}


BAD = {
    "a wrong token": lambda rid: _batch(rid, token="another"),
    "no token": lambda rid: _batch(rid, token=None),
    "a form sent": lambda rid: _batch(rid, events=[{"type": "submitted"}]),
    "an email opened": lambda rid: _batch(rid, events=[{"type": "opened"}]),
    "a report": lambda rid: _batch(rid, events=[{"type": "reported"}]),
    "a good one beside a bad one": lambda rid: _batch(rid, events=[FOCUS, {"type": "submitted"}]),
    "a password in the event": lambda rid: _batch(rid, events=[{**FOCUS, "password": "x"}]),
    "a text in the event": lambda rid: _batch(rid, events=[{**FOCUS, "note": "x"}]),
    "a password beside the events": lambda rid: _batch(rid, password="x"),
    "an email address": lambda rid: _batch(rid, email="ann@acme.example"),
    "seconds on a field": lambda rid: _batch(rid, events=[{**FOCUS, "seconds": 3}]),
    "a stay below none": lambda rid: _batch(rid, events=[{"type": "dwell", "seconds": -1}]),
    "a stay above a day": lambda rid: _batch(rid, events=[{"type": "dwell", "seconds": 86401}]),
    "no events": lambda rid: _batch(rid, events=[]),
    "too many events": lambda rid: _batch(rid, events=[FOCUS] * 51),
    "no rid": lambda rid: {"token": TOKEN, "events": [FOCUS]},
    "a rid of another shape": lambda rid: _batch(rid + "<"),
    "a rid too long": lambda rid: _batch("A" * 65),
    "not an object": lambda rid: [FOCUS],
}


@pytest.mark.parametrize("what", BAD)
def test_what_the_beacon_refuses_it_refuses_in_the_same_words(running, acme, what):
    run_id, _, rid = running
    here, there = (pc().post(f"{at}?tenant_id={acme}", json=BAD[what](rid)) for at in (SEEN, PUBLIC))
    assert here.status_code == there.status_code == (401 if "token" in what else 422)
    assert here.json() == there.json()
    assert _events(run_id) == [] and _audits(acme) == [] and _waiting() == 0


@pytest.mark.parametrize("query", ["", "?tenant_id=nowhere", "?tenant_id=%00"])
def test_an_organisation_missing_or_unknown_is_refused_as_the_beacon_does(running, query):
    run_id, _, rid = running
    here, there = (pc().post(f"{at}{query}", json=_batch(rid)) for at in (SEEN, PUBLIC))
    assert here.status_code == there.status_code in (401, 422)
    assert here.json() == there.json()
    assert _events(run_id) == [] and _waiting() == 0


def test_another_organisations_token_or_run_records_nothing(running, acme, client):
    run_id, _, rid = running
    bolt = organisation("Bolt")
    with base.SessionLocal() as s:
        s.get(m.Tenant, bolt).ingest_token = "bolts-own-token"
        s.commit()
    assert _tell(acme, rid, FOCUS, token="bolts-own-token")[0] == 401
    assert _tell(bolt, rid, FOCUS, token="bolts-own-token") == ACCEPTED        # an unknown rid, there
    assert _events(run_id) == []


# --- it records only for a running run, and says so nowhere ------------------------------------------------
@pytest.mark.parametrize("end", ["halt", "complete"])
def test_an_ended_runs_signals_get_the_same_answer_and_are_not_recorded(client, running, acme, operator, end):
    run_id, _, rid = running
    r = client.post(runs_path(acme, f"/{run_id}/{end}"), headers=operator)
    assert r.status_code == 200, r.text
    assert _tell(acme, rid, FOCUS, STAY) == ACCEPTED
    assert _events(run_id) == [] and _audits(acme) == [] and _waiting() == 0


def test_a_link_only_runs_signals_but_its_click_are_not_recorded(client, acme, operator):
    run_id, _, rid = _sent(client, acme, operator, vector="link_only")
    assert _tell(acme, rid, FOCUS, STAY, TYPED) == ACCEPTED
    assert _events(run_id) == []


def test_an_unknown_rid_gets_the_same_answer(running, acme):
    assert _tell(acme, "NobodysRid0123456789ab", FOCUS) == ACCEPTED
    assert _events(running[0]) == []


# --- the page's gate ---------------------------------------------------------------------------------------
@pytest.mark.parametrize("cookie", COOKIES)
def test_a_session_or_sign_in_cookie_the_same_answer_and_nothing_recorded(running, acme, cookie):
    """As the page's own GET and POST (N3741): a browser signed in on this host records nothing, nor waits."""
    run_id, _, rid = running
    for value in ("x", ""):
        assert _tell(acme, rid, FOCUS, headers={"Cookie": f"{cookie}={value}"}) == ACCEPTED, value
    assert _tell(acme, "NobodysRid0123456789ab", FOCUS, headers={"Cookie": f"{cookie}=x"}) == ACCEPTED
    assert _events(run_id) == [] and _audits(acme) == [] and _waiting() == 0


def test_the_device_cookie_alone_is_no_session(running, acme):
    run_id, _, rid = running
    assert _tell(acme, rid, FOCUS, headers={"Cookie": "pa_device=d" + "0" * 40}) == ACCEPTED
    assert [kind for kind, *_ in _events(run_id)] == ["field_focus"]


# --- its budget --------------------------------------------------------------------------------------------
def test_it_spends_the_beacons_budget_and_never_the_pages(running, acme, monkeypatch):
    _, _, rid = running
    assert (sim_landing.SIGNALS, "beacon", 10) in ratelimit.GROUPS
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 1)                 # ten a minute, for each
    ratelimit._reset()
    try:
        page = [pc().get(f"/sim/l?rid={rid}").status_code for _ in range(11)]
        assert page == [200] * 10 + [429]
        assert [_tell(acme, rid, FOCUS)[0] for _ in range(6)] == [202] * 6
        assert [_tell(acme, rid, FOCUS, at=PUBLIC)[0] for _ in range(4)] == [202] * 4
        assert _tell(acme, rid, FOCUS)[0] == _tell(acme, rid, FOCUS, at=PUBLIC)[0] == 429
        # off this PC it is an unknown address: never limited
        assert {_tell(acme, rid, FOCUS, browser=pc("203.0.113.9"))[0] for _ in range(12)} == {404}
    finally:
        ratelimit._reset()
