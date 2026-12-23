"""Phase 9c, R4's POST and R3's "halt and complete end the recording" (PLAN_PHASE9C_BUILD.md section 7;
decision 3; TR-01, TR-25; N3112): POST /sim/l?rid= - the landing page's form sent.

* It records "submitted" once - by a check of its own (record_landing_events adds one at every call) - its
  source "landing", with an audit row, and answers the teaching page; a second POST stores nothing.
* It reads no body and refuses one: a Content-Length above 0 or a chunked body - the teaching page, nothing
  recorded. The page's own form posts an empty body (its fields have no name).
* The same rules as the GET: on this PC only; a session's or sign-in's cookie refused; only a running local
  run of credential_harvest - a link_only run has no form, and a post for it records nothing.
* After halt and after complete, the route (GET and POST) and the beacon record nothing (R3, R4, R5).
"""
import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.db import models as m
from app.main import app
from app.tests.local_runs import draft, make_run, organisation, person, runs_path, send, signed_in

NOT_FOUND = {"detail": "Not Found"}
TOKEN = "acme-own-beacon-token-0123456789"
BEACON = "/api/v1/integrations/beacon/events?tenant_id={}"


def pc(client: str = "127.0.0.1") -> TestClient:
    return TestClient(app, base_url="http://127.0.0.1:8000", client=(client, 50000))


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


def _sent(client, tid, auth, vector="credential_harvest"):
    run = make_run(client, tid, auth, [person(tid, "Ann Lee")], vector=vector)
    draft(run["id"])
    assert send(client, tid, run["id"], auth).status_code == 200
    with base.SessionLocal() as s:
        [rid] = [t.gophish_rid for t in s.query(m.CampaignTarget).filter_by(campaign_id=run["id"])]
    return run["id"], rid


@pytest.fixture
def running(client, acme, operator):
    return _sent(client, acme, operator)


def _events(campaign_id):
    # the send's own "sent" rows - one a person, source "simulation" (Phase 9c, D1) - are not the route's or
    # the beacon's: test_ignored_campaigns.py holds them
    with base.SessionLocal() as s:
        return sorted((e.event_type.value, e.event_metadata) for e in
                      s.query(m.InteractionEvent).filter_by(campaign_id=campaign_id)
                      .filter(m.InteractionEvent.event_type != m.EventType.sent))


def _audits():
    with base.SessionLocal() as s:
        rows = s.query(m.AuditLog).filter_by(action="ingest_landing_event")
        return [(a.actor, a.detail["event"]) for a in rows]


def _post(rid, *, browser=None, **kw):
    return (browser or pc()).post(f"/sim/l?rid={rid}", **kw)


def _teaching(r) -> bool:
    return r.status_code == 200 and "This was a phishing simulation" in r.text and "<form" not in r.text \
        and "<script" not in r.text


def test_the_bodiless_post_records_submitted_once_and_answers_the_teaching_page(running):
    run_id, rid = running
    first = _post(rid)
    assert first.request.headers["content-length"] == "0"        # as the page's form posts it
    assert _teaching(first)
    for _ in range(2):
        assert _teaching(_post(rid))
    assert _events(run_id) == [("submitted", {"source": "landing"})]
    assert _audits() == [("landing-route", "submitted")]


def test_the_page_then_its_form_records_clicked_then_submitted(running):
    run_id, rid = running
    assert pc().get(f"/sim/l?rid={rid}").status_code == 200
    _post(rid, headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert _events(run_id) == [("clicked", {"source": "landing"}), ("submitted", {"source": "landing"})]


def _rids(run_id):
    with base.SessionLocal() as s:
        return {t.employee_id: t.gophish_rid for t in s.query(m.CampaignTarget).filter_by(campaign_id=run_id)}


def test_each_person_of_a_run_submits_for_themselves(client, acme, operator):
    ann, bob = person(acme, "Ann Lee"), person(acme, "Bob Ray")
    run = make_run(client, acme, operator, [ann, bob])
    draft(run["id"])
    assert send(client, acme, run["id"], operator).status_code == 200
    rids = _rids(run["id"])
    for who in (ann, bob):
        assert _teaching(_post(rids[who]))
    with base.SessionLocal() as s:
        stored = sorted(e.employee_id for e in s.query(m.InteractionEvent).filter_by(campaign_id=run["id"])
                        .filter(m.InteractionEvent.event_type != m.EventType.sent))     # as _events
    assert stored == sorted([ann, bob])


def test_one_persons_submission_in_one_run_is_not_another_runs(client, acme, operator):
    ann = person(acme, "Ann Lee")
    runs = []
    for name in ("Spring check", "Autumn check"):
        run = make_run(client, acme, operator, [ann], name=name)
        draft(run["id"])
        assert send(client, acme, run["id"], operator).status_code == 200
        runs.append(run["id"])
    for run_id in runs:
        assert _teaching(_post(_rids(run_id)[ann]))
    for run_id in runs:
        assert _events(run_id) == [("submitted", {"source": "landing"})]


def test_a_submission_already_recorded_by_any_source_is_not_stored_again(running):
    run_id, rid = running
    with base.SessionLocal() as s:
        target = s.query(m.CampaignTarget).filter_by(campaign_id=run_id).one()
        s.add(m.InteractionEvent(tenant_id=target.tenant_id, campaign_id=run_id,
                                 employee_id=target.employee_id, event_type=m.EventType.submitted,
                                 event_metadata={"source": "somewhere"}))
        s.commit()
    assert _teaching(_post(rid))
    assert _events(run_id) == [("submitted", {"source": "somewhere"})] and _audits() == []


@pytest.mark.parametrize("body", [{"content": b"email=a%40b.example&password=hunter2"},
                                  {"content": b"x"}, {"json": {"password": "hunter2"}},
                                  {"content": iter([b"chunk"])}])
def test_a_post_with_a_body_gets_the_teaching_page_and_nothing_is_recorded(running, body):
    run_id, rid = running
    r = _post(rid, **body)
    assert _teaching(r)
    assert "hunter2" not in r.text
    assert _events(run_id) == [] and _audits() == []


@pytest.mark.parametrize("headers", [{"Content-Length": "5"}, {"Content-Length": "00"},
                                     {"Content-Length": "abc"}, {"Transfer-Encoding": "chunked"},
                                     {"Transfer-Encoding": "gzip, chunked"},
                                     {"Transfer-Encoding": "identity"}])
def test_a_post_that_says_it_has_a_body_is_refused_unread(running, headers):
    """The framing alone decides - the body is never read."""
    run_id, rid = running
    assert _teaching(_post(rid, headers=headers))
    assert _events(run_id) == []


def test_a_post_with_a_session_cookie_records_nothing(running):
    run_id, rid = running
    for cookie in ("pa_session=x", "__Host-pa_csrf=y", "access_token=z", "pa_pending="):
        assert _teaching(_post(rid, headers={"Cookie": cookie})), cookie
    assert _events(run_id) == []
    assert _teaching(_post(rid, headers={"Cookie": "pa_device=d1"}))
    assert _events(run_id) == [("submitted", {"source": "landing"})]


@pytest.mark.parametrize("header", [("Host", "localhost:8000"), ("Host", "attacker.example"),
                                    ("Via", "1.1 proxy"), ("X-Forwarded-For", "127.0.0.1")])
def test_a_post_off_this_pc_is_404(running, header):
    run_id, rid = running
    r = _post(rid, headers=dict([header]))
    assert (r.status_code, r.json()) == (404, NOT_FOUND)
    assert (pc("203.0.113.9").post(f"/sim/l?rid={rid}").status_code) == 404
    assert _events(run_id) == []


def test_a_link_only_run_has_no_form_and_a_post_for_it_records_nothing(client, acme, operator):
    run_id, rid = _sent(client, acme, operator, vector="link_only")
    assert _teaching(_post(rid))
    assert _events(run_id) == []


@pytest.mark.parametrize("query", ["?rid=NobodysRid0123456789ab", "", "?rid=", "?rid=a&rid=b",
                                   "?rid=%3Cb%3E"])
def test_a_post_for_a_rid_that_records_nothing_answers_the_same(running, query):
    run_id, _ = running
    assert _teaching(pc().post(f"/sim/l{query}"))
    assert _events(run_id) == []


def test_a_draft_runs_post_records_nothing(client, acme, operator):
    run = make_run(client, acme, operator, [person(acme)])
    with base.SessionLocal() as s:
        [rid] = [t.gophish_rid for t in s.query(m.CampaignTarget).filter_by(campaign_id=run["id"])]
    assert _teaching(_post(rid))
    assert _events(run["id"]) == []


# --- R3: halt and complete end the recording - the route's GET and POST and the beacon ---------------------
@pytest.mark.parametrize("how", ["halt", "complete"])
def test_after_halt_and_after_complete_nothing_records(client, acme, operator, how):
    run_id, rid = _sent(client, acme, operator)
    assert pc().get(f"/sim/l?rid={rid}").status_code == 200          # while it runs: recorded
    before = _events(run_id)
    assert before == [("clicked", {"source": "landing"})]
    assert client.post(runs_path(acme, f"/{run_id}/{how}"), headers=operator).status_code == 200
    r = pc().get(f"/sim/l?rid={rid}")
    assert "This was a phishing simulation" in r.text and "<form" not in r.text
    assert _teaching(_post(rid))
    beacon = pc().post(BEACON.format(acme), json={"token": TOKEN, "rid": rid, "events": [
        {"type": "field_focus"}, {"type": "dwell", "seconds": 30}, {"type": "typed_no_submit"}]})
    assert beacon.status_code == 202
    assert _events(run_id) == before
