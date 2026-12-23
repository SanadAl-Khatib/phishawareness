"""Phase 9c, R3 (PLAN_PHASE9C_BUILD.md section 7; BD-16, SR-05, N3110): GET
/api/v1/tenants/{tid}/sim/runs/{id}/messages - a run's messages as the demo inbox shows them (`[Message]`).

* Each person's message in our frame, by name: its From line, subject and body as the send stored them;
  `link` - made here from SIM_LANDING_BASE and the person's target's rid (sim_messages stores no link): the
  only link of the message, `<base>/sim/l?rid=<22 characters>`; `simulated` - whether the simulated provider
  wrote its draft; `kept_from_at` - its draft's; `sent_at`; `opened_at` and `reported_at` null until the
  inbox records them (R8: test_local_run_opened_and_reported.py).
* Empty before the send; still read after a halt or a complete.
* The managers only; department viewers 403; another organisation's run 404 (BD-16); a run's read holds its
  own messages only.
"""
import re
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.api import sim_runs
from app.config import settings
from app.db import models as m
from app.main import app
from app.tests.local_runs import (
    CONTENT,
    draft,
    make_run,
    organisation,
    person,
    runs_path,
    send,
    sent_run,
    signed_in,
)

FIELDS = {"id", "employee_id", "full_name", "sender_name", "sender_address", "subject", "body", "link",
          "simulated", "kept_from_at", "sent_at", "opened_at", "reported_at"}
BODY = {"greeting", "paragraphs", "button_label", "sign_off"}
LINK = re.compile(r"http://127\.0\.0\.1:8000/sim/l\?rid=([A-Za-z0-9_-]{22})")
KEPT = datetime(2026, 11, 2, 15, 30, tzinfo=timezone.utc)


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


@pytest.fixture
def acme(fresh_db):
    return organisation("Acme")


@pytest.fixture
def operator(acme):
    return signed_in(acme, "operator")


@pytest.fixture
def base_default(monkeypatch):
    monkeypatch.setattr(settings, "SIM_LANDING_BASE", "")


def _read(client, tenant_id, run_id, auth):
    return client.get(runs_path(tenant_id, f"/{run_id}/messages"), headers=auth)


def _rids(run_id):
    with base.SessionLocal() as s:
        return {t.employee_id: t.gophish_rid for t in s.query(m.CampaignTarget).filter_by(campaign_id=run_id)}


def _strings(value):
    """Every text in an answer, however deep."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def test_before_the_send_a_run_has_no_message(client, acme, operator):
    run = make_run(client, acme, operator[0], [person(acme)])
    draft(run["id"])
    r = _read(client, acme, run["id"], operator[0])
    assert (r.status_code, r.json()) == (200, [])


def test_each_persons_message_in_our_frame_with_its_link(client, acme, operator, base_default):
    auth, _ = operator
    person(acme, "Mia Stone", email="mia.stone@acme.example")
    ann = person(acme, "Ann Lee", manager_email="mia.stone@acme.example")
    bob = person(acme, "Bob Ray")
    run = make_run(client, acme, auth, [bob, ann], tier=3)
    main = draft(run["id"], provider="anthropic", model_asked="claude-opus-5-5")
    fallback = draft(run["id"], "tier2_fallback", kept_from_at=KEPT,
                     content={**CONTENT, "sender_role": "IT Service Desk", "greeting": "Hi"})
    sent = send(client, acme, run["id"], auth).json()
    r = _read(client, acme, run["id"], auth)
    assert r.status_code == 200, r.text
    got = r.json()
    assert [msg["employee_id"] for msg in got] == [ann, bob]                       # by name
    assert all(set(msg) == FIELDS and set(msg["body"]) == BODY for msg in got)
    with base.SessionLocal() as s:
        stored = {row.employee_id: row for row in s.query(m.SimMessage).filter_by(campaign_id=run["id"])}
    rids = _rids(run["id"])
    for msg in got:
        row = stored[msg["employee_id"]]
        assert (msg["id"], msg["sender_name"], msg["sender_address"], msg["subject"], msg["body"]) == \
            (row.id, row.sender_name, row.sender_address, row.subject, row.body)
        assert msg["link"] == f"http://127.0.0.1:8000/sim/l?rid={rids[msg['employee_id']]}"
        assert LINK.fullmatch(msg["link"])
        assert datetime.fromisoformat(msg["sent_at"]) == datetime.fromisoformat(sent["sent_at"])
        assert (msg["opened_at"], msg["reported_at"]) == (None, None)     # neither recorded
    ann_msg, bob_msg = got
    assert (ann_msg["full_name"], ann_msg["sender_name"], ann_msg["simulated"], ann_msg["kept_from_at"]) == \
        ("Ann Lee", "Mia Stone", False, None)
    assert (bob_msg["full_name"], bob_msg["sender_name"], bob_msg["simulated"]) == \
        ("Bob Ray", "IT Service Desk", True)
    assert datetime.fromisoformat(bob_msg["kept_from_at"]) == KEPT
    assert (ann_msg["body"]["greeting"], bob_msg["body"]["greeting"]) == ("Hello Ann,", "Hi Bob")
    assert (stored[ann].draft_id, stored[bob].draft_id) == (main, fallback)


def test_the_messages_are_by_name_whatever_their_ids(client, acme, operator):
    """Ann's id sorts last and Bob's first: by name, Ann's message comes first all the same."""
    ann, bob = "ffffffff-0000-4000-8000-000000000001", "00000000-0000-4000-8000-000000000002"
    with base.SessionLocal() as s:
        for eid, name in ((ann, "Ann Lee"), (bob, "Bob Ray")):
            s.add(m.Employee(id=eid, tenant_id=acme, full_name=name, department="Finance", job_title="Clerk",
                             email=f"{name.split()[0].lower()}@acme.example"))
        s.commit()
    run = sent_run(client, acme, operator[0], [bob, ann])
    got = _read(client, acme, run["id"], operator[0]).json()
    assert [msg["employee_id"] for msg in got] == [ann, bob]


def test_each_persons_link_carries_their_own_rid(client, acme, operator, base_default):
    people = [person(acme) for _ in range(5)]
    run = sent_run(client, acme, operator[0], people)
    got = _read(client, acme, run["id"], operator[0]).json()
    rids = _rids(run["id"])
    assert {msg["employee_id"]: LINK.fullmatch(msg["link"]).group(1) for msg in got} == rids
    assert len(set(rids.values())) == 5


def test_the_link_is_the_only_link_of_a_message(client, acme, operator, base_default):
    """The frame's link is the only link: nothing else in a message holds an address of the web, our
    landing page or the rid - and the link appears once in the whole answer."""
    ann = person(acme)
    run = sent_run(client, acme, operator[0], [ann])
    r = _read(client, acme, run["id"], operator[0])
    msg = r.json()[0]
    rid = _rids(run["id"])[ann]
    others = [text for key, value in msg.items() if key != "link" for text in _strings(value)]
    for text in others:
        for word in ("http", "://", "www.", "/sim/l", "rid=", rid):
            assert word not in text, (word, text)
    assert r.text.count(rid) == 1 and r.text.count("/sim/l") == 1


@pytest.mark.parametrize("value, link_base", [
    ("http://[::1]:8123", "http://[::1]:8123"),
    ("http://127.0.0.1:5000", "http://127.0.0.1:5000"),
    ("http://localhost:8000", "http://127.0.0.1:8000"),        # not taken: the default (N3200)
    ("https://phish.example", "http://127.0.0.1:8000"),
])
def test_the_link_is_made_from_the_landing_base_on_read(client, acme, operator, monkeypatch, value,
                                                         link_base):
    """sim_messages stores no link: the base in force when the inbox is read makes it."""
    ann = person(acme)
    run = sent_run(client, acme, operator[0], [ann])
    monkeypatch.setattr(settings, "SIM_LANDING_BASE", value)
    msg = _read(client, acme, run["id"], operator[0]).json()[0]
    assert msg["link"] == f"{link_base}/sim/l?rid={_rids(run['id'])[ann]}"


@pytest.mark.parametrize("how", ["halt", "complete"])
def test_a_halted_or_completed_runs_messages_are_still_read(client, acme, operator, how):
    run = sent_run(client, acme, operator[0], [person(acme)])
    assert client.post(runs_path(acme, f"/{run['id']}/{how}"), headers=operator[0]).status_code == 200
    r = _read(client, acme, run["id"], operator[0])
    assert r.status_code == 200 and len(r.json()) == 1


def test_a_runs_read_holds_its_own_messages_only(client, acme, operator, base_default):
    ann, bob = person(acme), person(acme)
    first = sent_run(client, acme, operator[0], [ann, bob])
    second = sent_run(client, acme, operator[0], [ann])
    assert len(_read(client, acme, first["id"], operator[0]).json()) == 2
    got = _read(client, acme, second["id"], operator[0]).json()
    assert [msg["employee_id"] for msg in got] == [ann]
    assert LINK.fullmatch(got[0]["link"]).group(1) == _rids(second["id"])[ann] != _rids(first["id"])[ann]


def test_a_message_whose_draft_is_gone_is_not_labelled_simulated(client, acme, operator):
    """The message keeps its text when its draft goes (draft_id SET NULL): it is no longer known to be the
    simulated provider's (design call N3204)."""
    run = sent_run(client, acme, operator[0], [person(acme)])
    with base.SessionLocal() as s:
        s.query(m.AIDraft).filter_by(campaign_id=run["id"]).delete()
        s.commit()
    msg = _read(client, acme, run["id"], operator[0]).json()[0]
    assert (msg["simulated"], msg["kept_from_at"], msg["subject"]) == (False, None, CONTENT["subject"])


# --- who may -----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("role", ["org_admin", "operator", "super_admin"])
def test_the_managers_may_read_the_messages(client, acme, operator, role):
    run = sent_run(client, acme, operator[0], [person(acme)])
    auth, _ = signed_in(None if role == "super_admin" else acme, role)
    r = _read(client, acme, run["id"], auth)
    assert r.status_code == 200 and len(r.json()) == 1


def test_a_department_viewer_cannot_read_the_messages(client, acme, operator):
    """Decision 42 (1): a department viewer sees the run's campaign like any campaign, never its messages."""
    run = sent_run(client, acme, operator[0], [person(acme)])
    auth, _ = signed_in(acme, "dept_viewer")
    assert _read(client, acme, run["id"], auth).status_code == 403


def test_signed_out_cannot_read_the_messages(client, acme, operator):
    run = sent_run(client, acme, operator[0], [person(acme)])
    assert client.get(runs_path(acme, f"/{run['id']}/messages")).status_code == 401


def test_another_organisations_manager_cannot_read_the_messages(client, acme, operator):
    run = sent_run(client, acme, operator[0], [person(acme)])
    auth, _ = signed_in(organisation("Bolt"), "org_admin")
    assert _read(client, acme, run["id"], auth).status_code == 403


def test_another_organisations_run_is_not_found(client, acme, operator):
    run = sent_run(client, acme, operator[0], [person(acme)])
    bolt = organisation("Bolt")
    auth, _ = signed_in(bolt, "org_admin")
    r = _read(client, bolt, run["id"], auth)
    assert (r.status_code, r.json()) == (404, {"detail": sim_runs.RUN_NOT_FOUND})


def test_a_campaign_that_is_not_a_local_run_has_no_messages_here(client, acme, operator):
    with base.SessionLocal() as s:
        campaign = m.Campaign(tenant_id=acme, name="A GoPhish one", tier=2,
                              attack_vector=m.AttackVector.credential_harvest,
                              created_at=datetime.now(timezone.utc) - timedelta(days=1))
        s.add(campaign)
        s.commit()
        cid = campaign.id
    r = _read(client, acme, cid, operator[0])
    assert (r.status_code, r.json()) == (404, {"detail": sim_runs.RUN_NOT_FOUND})
