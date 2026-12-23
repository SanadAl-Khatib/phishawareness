"""Phase 9c, R2 - a local run's draft approved (PLAN_PHASE9C_BUILD.md section 7 R2; decision 42 (1); SR-04,
CP-08; section 12's row "no send before approval ... every person's draft of their kind approved"):
POST /api/v1/tenants/{tid}/sim/runs/{id}/approve - body {draft: id} - answers `Run`.

* An approval names ONE draft and approves only it - a ready one (a refused or failed draft never), the
  newest of its kind (the one a send takes), once (a second approval, or two at once: 409 - the run's row
  held, as a send's claim holds it), only before the run is sent. The draft named is the run's own, found
  by its id, the run and the organisation in one query: another run's or organisation's - 422, naming
  nothing of it.
* A new draft of the same kind made after it makes that kind unapproved again (the send refuses) - an attempt
  that came to no draft (refused or failed, no content) is none: the ready or approved draft before it stays
  its kind's newest (N3325, re-3); an approved draft's content never changes. A kept copy starts ready and
  needs this run's approval.
* Never an approval the send then refuses (F-b): a draft written for another tier or vector than the run's -
  only a hand edit parts them (R7) - is refused with its own sentence (design call N3578), and so is a ready
  draft of an earlier output gate that today's refuses or would change (N3579).
* A new draft or a kept copy is the newest of its kind also when the PC's clock was put back since the last
  one (H-b, the final review's rundata-2; design call N3693): dated after it, under the run's hold - so the
  approval, the send and the page agree on it.
* `approved_by` is the approver's email; one audit row: who approved which draft (CP-08). The answer shows
  each draft in our frame as one person of the run will receive it (its preview).
* The managers approve - the creator among them (decision 42 (1)); department viewers 403.

Claude is the tests' mock HTTP client (K2's guard - ai_smoke_cases.claude); every key is made up in the test.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, func

import app.db.base as base
from app.ai import drafting
from app.api import sim_runs
from app.db import models as m
from app.main import app
from app.tests import ai_provider_cases, ai_smoke_cases
from app.tests.ai_provider_cases import made_up_key
from app.tests.ai_smoke_cases import message
from app.tests.local_runs import (
    CONTENT,
    EARLIER,
    EMPTIED,
    draft,
    make_run,
    messages,
    organisation,
    person,
    runs_path,
    send,
    sent_run,
    signed_in,
)

own_key, claude = ai_provider_cases.own_key, ai_smoke_cases.claude                   # the shared fixtures
SONNET = "claude-sonnet-5-5"
T0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
REFUSAL = message(model=SONNET, stop="refusal", stop_details={"type": "refusal", "category": "cyber"})


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


@pytest.fixture
def acme(fresh_db, own_key, claude):
    """A ticked organisation with a profile, the install's Claude key saved, AI_DRAFTS on, Claude the mock."""
    tid = organisation("Acme")
    with base.SessionLocal() as s:
        s.add(m.AIProvider(id=m.AI_PROVIDER_ROW, api_key=made_up_key(), model=SONNET))
        s.commit()
    return tid


@pytest.fixture
def operator(acme):
    return signed_in(acme, "operator")


def approve(client, tid, run_id, auth, draft_id):
    return client.post(runs_path(tid, f"/{run_id}/approve"), headers=auth, json={"draft": draft_id})


def post_draft(client, tid, run_id, auth, **body):
    return client.post(runs_path(tid, f"/{run_id}/draft"), headers=auth, json=body)


def row(draft_id) -> m.AIDraft:
    with base.SessionLocal() as s:
        return s.get(m.AIDraft, draft_id)


def audits(action="approve_sim_run_draft") -> list[tuple]:
    with base.SessionLocal() as s:
        return [(a.tenant_id, a.actor, a.detail) for a in
                s.query(m.AuditLog).filter_by(action=action).order_by(m.AuditLog.created_at, m.AuditLog.id)]


def a_run(client, tid, auth, people=None, **kw) -> dict:
    return make_run(client, tid, auth, people or [person(tid, "Ann Lee")], **kw)


# --- a new draft is the newest of its kind, whatever the clock says (N3693) ---------------------------------
NEW_DRAFTS = ["simulated", "claude", "kept"]


def _another(client, tid, auth, run_id, use) -> dict:
    """A draft made by `use` through the route - for "kept", a copy of an earlier run's -: the run."""
    body = {"use": use}
    if use == "kept":
        body["draft"] = draft(a_run(client, tid, auth, name="Autumn check")["id"], provider="anthropic")
    r = post_draft(client, tid, run_id, auth, **body)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("use", NEW_DRAFTS)
def test_a_draft_written_after_the_clock_was_put_back_is_the_newest(client, acme, operator, use):
    """An approved draft dated two minutes ahead of the clock - what a clock put back two minutes since leaves
    behind: the new one is after it, its kind is not approved again (SR-04), it can be approved, and the send
    takes it."""
    auth, _ = operator
    ann = person(acme, "Ann Lee")
    run = a_run(client, acme, auth, [ann])
    ahead = datetime.now(timezone.utc) + timedelta(minutes=2)
    before = draft(run["id"], at=ahead)
    shown = [(d["id"], d["status"]) for d in _another(client, acme, auth, run["id"], use)["drafts"]]
    assert shown[0] == (before, "approved") and [status for _, status in shown] == ["approved", "ready"]
    new = shown[1][0]
    assert row(new).created_at == ahead + timedelta(microseconds=1)
    r = send(client, acme, run["id"], auth)
    assert r.status_code == 409 and r.json()["detail"].startswith(sim_runs.NOT_APPROVED.split("{who}")[0])
    r = approve(client, acme, run["id"], auth, new)
    assert r.status_code == 200, r.text
    r = send(client, acme, run["id"], auth, drafts=[new])
    assert r.status_code == 200, r.text
    assert messages(run["id"])[ann]["draft_id"] == new


@pytest.mark.parametrize("use", NEW_DRAFTS)
def test_two_drafts_of_one_moment_stand_in_the_order_they_were_made(client, acme, operator, monkeypatch, use):
    """This PC's clock steps about every 2 ms (N3497): of two drafts of one step the later was the newest by
    its id alone, one time in two."""
    auth, _ = operator
    run = a_run(client, acme, auth)
    monkeypatch.setattr(drafting, "_now", lambda: T0)
    made = [_another(client, acme, auth, run["id"], use)["drafts"][-1]["id"] for _ in range(4)]
    assert len(set(made)) == 4
    assert [row(d).created_at for d in made] == [T0 + timedelta(microseconds=n) for n in range(4)]


@pytest.mark.parametrize("use", NEW_DRAFTS)
def test_a_draft_is_dated_by_the_clock_otherwise(client, acme, operator, monkeypatch, use):
    """After an older draft of its kind, and whatever the date of the other kind's."""
    auth, _ = operator
    run = a_run(client, acme, auth)
    draft(run["id"], at=T0 - timedelta(days=1))
    draft(run["id"], "tier2_fallback", at=T0 + timedelta(days=1))
    other = a_run(client, acme, auth, name="Another run")
    draft(other["id"], at=T0 + timedelta(days=1))
    monkeypatch.setattr(drafting, "_now", lambda: T0)
    drafts = _another(client, acme, auth, run["id"], use)["drafts"]
    assert [d["kind"] for d in drafts] == ["main", "main", "tier2_fallback"]
    assert row(drafts[1]["id"]).created_at == T0


# --- one draft, a ready one, the newest of its kind, once ---------------------------------------------------
def test_a_ready_draft_is_approved_by_its_id(client, acme, operator):
    auth, account = operator
    run = a_run(client, acme, auth)
    ready = draft(run["id"], status="ready", provider="anthropic", model_asked=SONNET, model_served=SONNET)
    before = datetime.now(timezone.utc)
    r = approve(client, acme, run["id"], auth, ready)
    assert r.status_code == 200, r.text
    (d,) = r.json()["drafts"]
    assert (d["id"], d["status"], d["approved_by"]) == (ready, "approved", account["email"])
    stored = row(ready)
    assert stored.status == m.DraftStatus.approved and stored.approved_by == account["email"]
    assert before <= stored.approved_at <= datetime.now(timezone.utc)
    assert stored.content == CONTENT                                         # its content as it was
    assert audits() == [(acme, account["email"], {
        "run": run["id"], "draft": ready, "kind": "main", "provider": "anthropic", "model_asked": SONNET,
        "model_served": SONNET, "rescued": False, "kept_from": None})]


def test_the_approval_shows_the_draft_as_one_person_of_the_run_will_receive_it(client, acme, operator):
    auth, _ = operator
    run = a_run(client, acme, auth, [person(acme, "Ann Lee")])
    ready = draft(run["id"], status="ready")
    (d,) = approve(client, acme, run["id"], auth, ready).json()["drafts"]
    assert d["preview"] == {"full_name": "Ann Lee", "sender_name": CONTENT["sender_role"],
                            "sender_address": "payroll.team@acme.example", "subject": CONTENT["subject"],
                            "body": {"greeting": "Hello Ann,", "paragraphs": CONTENT["paragraphs"],
                                     "button_label": CONTENT["button_label"],
                                     "sign_off": CONTENT["sign_off"]}}


def test_an_approval_is_given_once(client, acme, operator):
    auth, _ = operator
    run = a_run(client, acme, auth)
    ready = draft(run["id"], status="ready")
    assert approve(client, acme, run["id"], auth, ready).status_code == 200
    first = row(ready).approved_at
    r = approve(client, acme, run["id"], signed_in(acme, "org_admin")[0], ready)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.APPROVED_ALREADY})
    assert row(ready).approved_at == first and len(audits()) == 1


@pytest.mark.parametrize("status", ["refused", "failed"])
def test_a_refused_or_failed_draft_is_never_approved(client, acme, operator, status):
    auth, _ = operator
    run = a_run(client, acme, auth)
    bad = draft(run["id"], status=status, provider="anthropic", content=None)
    r = approve(client, acme, run["id"], auth, bad)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.NOT_READY.format(status=status)})
    assert row(bad).status == m.DraftStatus(status) and audits() == []


def test_only_the_newest_draft_of_its_kind_is_approved(client, acme, operator):
    auth, _ = operator
    run = a_run(client, acme, auth)
    older = draft(run["id"], status="ready", at=T0)
    newer = draft(run["id"], status="ready", at=T0 + timedelta(minutes=5))
    r = approve(client, acme, run["id"], auth, older)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.NOT_THE_NEWEST})
    assert row(older).status == m.DraftStatus.ready and row(newer).status == m.DraftStatus.ready
    assert approve(client, acme, run["id"], auth, newer).status_code == 200


@pytest.mark.parametrize("status", ["refused", "failed"])
def test_a_refused_or_failed_attempt_after_a_ready_draft_leaves_it_the_newest(client, acme, operator, status):
    """re-3 (N3325): an attempt that came to no draft - no content - is not the newest of its kind: the ready
    draft before it is still the one to approve, and the one sent."""
    auth, _ = operator
    run = a_run(client, acme, auth)
    ready = draft(run["id"], status="ready", at=T0)
    attempt = draft(run["id"], status=status, content=None, provider="anthropic",
                    at=T0 + timedelta(minutes=5))
    r = approve(client, acme, run["id"], auth, ready)
    assert r.status_code == 200, r.text
    assert row(ready).status == m.DraftStatus.approved and row(attempt).status == m.DraftStatus(status)
    assert send(client, acme, run["id"], auth).status_code == 200


def test_a_paid_ready_draft_is_still_approved_after_claude_refuses_a_new_one(client, acme, operator, claude):
    """re-3, the check's probe through the routes: Claude's ready draft, then a re-draft Claude refuses (the
    key sitting saw Claude Opus 5.5 decline) - the ready one is approved and sent; the refused attempt is
    never approved."""
    auth, _ = operator
    ann = person(acme, "Ann Lee")
    run = a_run(client, acme, auth, [ann])
    claude.answers = [message(model=SONNET)]
    (first,) = post_draft(client, acme, run["id"], auth).json()["drafts"]
    claude.answers = [REFUSAL]
    second = post_draft(client, acme, run["id"], auth).json()["drafts"][-1]
    assert (first["status"], second["status"]) == ("ready", "refused")
    r = approve(client, acme, run["id"], auth, second["id"])
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.NOT_READY.format(status="refused")})
    assert approve(client, acme, run["id"], auth, first["id"]).status_code == 200
    assert send(client, acme, run["id"], auth).status_code == 200
    assert messages(run["id"])[ann]["draft_id"] == first["id"] and len(claude.requests) == 2


def test_a_refused_attempt_after_the_approval_leaves_the_run_ready_to_send(client, acme, operator, claude):
    """re-3, the check's second probe: the simulated draft approved, then a Claude draft refused - the run is
    sent with the approved draft, and approving it again says it is approved already."""
    auth, _ = operator
    ann = person(acme, "Ann Lee")
    run = a_run(client, acme, auth, [ann])
    (simulated,) = post_draft(client, acme, run["id"], auth, use="simulated").json()["drafts"]
    assert approve(client, acme, run["id"], auth, simulated["id"]).status_code == 200
    claude.answers = [REFUSAL]
    drafts = post_draft(client, acme, run["id"], auth).json()["drafts"]
    assert [(d["provider"], d["status"]) for d in drafts] == [("simulated", "approved"),
                                                              ("anthropic", "refused")]
    r = approve(client, acme, run["id"], auth, simulated["id"])
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.APPROVED_ALREADY})
    assert send(client, acme, run["id"], auth).status_code == 200
    assert messages(run["id"])[ann]["draft_id"] == simulated["id"]


def test_the_newest_of_another_kind_does_not_stand_in_the_way(client, acme, operator):
    """A Tier 3 run: its own draft and the Tier 2 draft each approved, each the newest of its own kind."""
    auth, _ = operator
    boss = "zed.boss@acme.example"
    person(acme, "Zed Boss", email=boss)
    run = a_run(client, acme, auth, [person(acme, "Ann Lee", manager_email=boss), person(acme, "Bob Ray")],
                tier=3)
    main = draft(run["id"], "main", status="ready", at=T0)
    second = draft(run["id"], "tier2_fallback", status="ready", at=T0 + timedelta(minutes=1))
    assert approve(client, acme, run["id"], auth, main).status_code == 200
    assert approve(client, acme, run["id"], auth, second).status_code == 200
    assert send(client, acme, run["id"], auth).status_code == 200


def test_a_new_draft_of_the_kind_after_the_approval_makes_it_unapproved_and_changes_nothing_approved(
        client, acme, operator, claude):
    auth, _ = operator
    run = a_run(client, acme, auth)
    approved = draft(run["id"])                                               # approved (local_runs)
    claude.answers = [message(model=SONNET)]
    assert post_draft(client, acme, run["id"], auth).status_code == 200      # a new draft of the kind
    assert row(approved).status == m.DraftStatus.approved and row(approved).content == CONTENT
    r = send(client, acme, run["id"], auth)
    assert r.status_code == 409 and r.json()["detail"].startswith(sim_runs.NOT_APPROVED.split("{who}")[0])


# --- written for this run's tier and vector (F-b, N3578) ----------------------------------------------------
@pytest.mark.parametrize("change", [{"tier": 1}, {"tier": 3}, {"vector": "link_only"}],
                         ids=["a lower tier", "a higher tier", "another vector"])
def test_a_draft_written_for_another_tier_or_vector_is_not_approved(client, acme, operator, change):
    """The send refuses such a draft; the approval does before it, saying why - and a new one is approved."""
    auth, _ = operator
    run = a_run(client, acme, auth)                                           # Tier 2, credential_harvest
    other = draft(run["id"], status="ready", **change)
    r = approve(client, acme, run["id"], auth, other)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.NOT_FOR_THIS_RUN})
    assert row(other).status == m.DraftStatus.ready and row(other).approved_by is None and audits() == []
    assert approve(client, acme, run["id"], auth, draft(run["id"], status="ready")).status_code == 200


def test_the_tier_2_draft_of_a_tier_3_run_is_written_for_tier_2(client, acme, operator):
    auth, _ = operator
    run = a_run(client, acme, auth, tier=3)                                   # nobody has a manager on file
    at_tier_3 = draft(run["id"], "tier2_fallback", status="ready", tier=3)
    r = approve(client, acme, run["id"], auth, at_tier_3)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.NOT_FOR_THIS_RUN})
    at_tier_2 = draft(run["id"], "tier2_fallback", status="ready", tier=2)
    assert approve(client, acme, run["id"], auth, at_tier_2).status_code == 200


def test_an_older_draft_of_another_tier_hears_of_the_newer_one(client, acme, operator):
    """What helps most is said: there is a newer draft to approve."""
    auth, _ = operator
    run = a_run(client, acme, auth)
    older = draft(run["id"], status="ready", tier=1, at=T0)
    draft(run["id"], status="ready", at=T0 + timedelta(minutes=5))
    r = approve(client, acme, run["id"], auth, older)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.NOT_THE_NEWEST})


@pytest.mark.parametrize("content", [EMPTIED, EARLIER], ids=["refused by it", "changed by it"])
def test_a_ready_draft_todays_gate_does_not_pass_is_not_approved(client, acme, operator, content):
    """N3579: written before the gate changed and approved after it - the send would refuse it."""
    auth, _ = operator
    run = a_run(client, acme, auth)
    old = draft(run["id"], status="ready", content=content)
    r = approve(client, acme, run["id"], auth, old)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.FAILS_THE_GATE_TO_APPROVE})
    assert (row(old).status, row(old).content) == (m.DraftStatus.ready, content) and audits() == []


# --- the draft named is the run's own (SR-05) ---------------------------------------------------------------
@pytest.mark.parametrize("whose", ["another run's", "another organisation's", "none"])
def test_a_draft_that_is_not_the_runs_own_is_refused(client, acme, operator, whose):
    auth, _ = operator
    run = a_run(client, acme, auth)
    if whose == "another run's":
        other = draft(a_run(client, acme, auth, name="Other")["id"], status="ready")
    elif whose == "another organisation's":
        globex = organisation("Globex")
        other = draft(a_run(client, globex, signed_in(globex, "operator")[0])["id"], status="ready")
    else:
        other = "no-such-draft"
    r = approve(client, acme, run["id"], auth, other)
    assert (r.status_code, r.json()) == (422, {"detail": sim_runs.NOT_THIS_RUNS_DRAFT})
    if whose != "none":
        assert row(other).status == m.DraftStatus.ready
    assert audits() == []


# --- only before the send -----------------------------------------------------------------------------------
def test_a_sent_runs_draft_is_not_approved(client, acme, operator):
    auth, _ = operator
    run = sent_run(client, acme, auth, [person(acme)])
    late = draft(run["id"], status="ready")
    r = approve(client, acme, run["id"], auth, late)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.APPROVES_BEFORE_SEND.format(
        status="running")})
    assert row(late).status == m.DraftStatus.ready


def test_a_run_sent_as_its_draft_is_approved_is_not_approved(client, acme, operator, fresh_db):
    """The run's row sent when the approval holds it (a send's claim committed meanwhile - what Postgres's
    READ COMMITTED shows; here written in the request's own transaction right before its hold): refused,
    nothing approved."""
    auth, _ = operator
    run = a_run(client, acme, auth)
    ready = draft(run["id"], status="ready")

    def sent(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().startswith("UPDATE sim_runs SET created_by"):
            conn.connection.dbapi_connection.execute(
                "UPDATE sim_runs SET sent_at = '2026-12-20 09:00:00.000000' WHERE campaign_id = ?",
                (run["id"],))
    event.listen(fresh_db, "before_cursor_execute", sent)
    try:
        r = approve(client, acme, run["id"], auth, ready)
    finally:
        event.remove(fresh_db, "before_cursor_execute", sent)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.APPROVED_AFTER_SEND})
    assert row(ready).status == m.DraftStatus.ready and audits() == []


def test_a_run_gone_as_its_draft_is_approved_is_not_found(client, acme, operator, fresh_db):
    auth, _ = operator
    run = a_run(client, acme, auth)
    ready = draft(run["id"], status="ready")

    def gone(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().startswith("UPDATE sim_runs SET created_by"):
            raw = conn.connection.dbapi_connection
            raw.execute("DELETE FROM sim_runs WHERE campaign_id = ?", (run["id"],))
    event.listen(fresh_db, "before_cursor_execute", gone)
    try:
        r = approve(client, acme, run["id"], auth, ready)
    finally:
        event.remove(fresh_db, "before_cursor_execute", gone)
    assert (r.status_code, r.json()) == (404, {"detail": sim_runs.RUN_NOT_FOUND})
    assert row(ready).status == m.DraftStatus.ready


# --- the whole way: Claude's draft, a kept one, approved and sent -------------------------------------------
def test_claudes_draft_approved_is_the_one_sent(client, acme, operator, claude):
    auth, account = operator
    run = a_run(client, acme, auth, [person(acme, "Ann Lee")])
    claude.answers = [message(model=SONNET)]
    (d,) = post_draft(client, acme, run["id"], auth).json()["drafts"]
    assert send(client, acme, run["id"], auth).status_code == 409            # no send before approval
    assert approve(client, acme, run["id"], auth, d["id"]).status_code == 200
    r = send(client, acme, run["id"], auth)
    assert r.status_code == 200, r.text
    (msg,) = messages(run["id"]).values()
    assert (msg["draft_id"], msg["subject"]) == (d["id"], d["content"]["subject"])
    with base.SessionLocal() as s:
        actions = [a for (a,) in s.query(m.AuditLog.action).filter(m.AuditLog.tenant_id == acme)
                   .filter(m.AuditLog.action.in_(("draft_sim_run", "approve_sim_run_draft", "send_sim_run")))
                   .order_by(m.AuditLog.created_at)]
    assert actions == ["draft_sim_run", "approve_sim_run_draft", "send_sim_run"]


def test_a_kept_copy_needs_this_runs_approval(client, acme, operator):
    auth, _ = operator
    earlier = a_run(client, acme, auth, name="Autumn check")
    source = draft(earlier["id"], provider="anthropic", model_asked=SONNET, model_served=SONNET, at=T0)
    run = a_run(client, acme, auth, [person(acme, "Cy Doe")])
    (copy,) = post_draft(client, acme, run["id"], auth, use="kept", draft=source).json()["drafts"]
    assert copy["status"] == "ready" and send(client, acme, run["id"], auth).status_code == 409
    (approved,) = approve(client, acme, run["id"], auth, copy["id"]).json()["drafts"]
    assert audits()[0][2]["kept_from"] == source
    assert send(client, acme, run["id"], auth).status_code == 200
    j = client.get(runs_path(acme, f"/{run['id']}/messages"), headers=auth).json()
    assert [msg["kept_from_at"] for msg in j] == ["2026-12-01T09:00:00Z"]


# --- who may, and the body ----------------------------------------------------------------------------------
@pytest.mark.parametrize("role", ["org_admin", "operator", "super_admin"])
def test_the_managers_may_approve_the_creator_among_them(client, acme, operator, role):
    run = a_run(client, acme, operator[0])
    ready = draft(run["id"], status="ready")
    auth = operator[0] if role == "operator" else signed_in(None if role == "super_admin" else acme, role)[0]
    assert approve(client, acme, run["id"], auth, ready).status_code == 200


def test_a_department_viewer_another_organisations_manager_and_nobody_signed_in_cannot_approve(
        client, acme, operator):
    run = a_run(client, acme, operator[0])
    ready = draft(run["id"], status="ready")
    viewer = signed_in(acme, "dept_viewer")[0]
    globex = organisation("Globex")
    theirs = signed_in(globex, "operator")[0]
    assert approve(client, acme, run["id"], viewer, ready).status_code == 403
    assert approve(client, acme, run["id"], theirs, ready).status_code == 403
    assert approve(client, globex, run["id"], theirs, ready).status_code == 404
    assert client.post(runs_path(acme, f"/{run['id']}/approve"), json={"draft": ready}).status_code == 401
    assert row(ready).status == m.DraftStatus.ready


@pytest.mark.parametrize("body", [{}, {"draft": ""}, {"draft": "x" * 37}, {"draft": "x", "also": 1},
                                  {"draft": ["x"]}])
def test_a_body_of_the_wrong_shape_is_refused(client, acme, operator, body):
    auth, _ = operator
    run = a_run(client, acme, auth)
    r = client.post(runs_path(acme, f"/{run['id']}/approve"), headers=auth, json=body)
    assert r.status_code == 422 and isinstance(r.json()["detail"], list)      # FastAPI's list, no sentence
    with base.SessionLocal() as s:
        assert s.query(func.count(m.AuditLog.id)).filter_by(action="approve_sim_run_draft").scalar() == 0
