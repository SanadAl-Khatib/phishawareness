"""Phase 9c, R3 (PLAN_PHASE9C_BUILD.md section 7; decisions 2, 4, 42; SR-04, SR-05, TR-01, TR-28, CP-08;
N3109): POST /api/v1/tenants/{tid}/sim/runs/{id}/send - a local run sent, each person's message in our fixed
frame.

* Body `{authorized: bool}` - the "authorised" tick, as a GoPhish launch asks it (422 without it); answers
  `Run`. The managers only (decision 42 (1)); department viewers 403; another organisation's run 404.
* Every person needs the approved draft of their kind: `main`, or `tier2_fallback` for each person whose
  effective tier AT SEND TIME is 2 in a Tier 3 run (recipients.effective_tier) - each kind's NEWEST draft,
  which must be approved: a newer draft of a kind makes the kind unapproved again (SR-04), and an attempt
  that came to no draft - refused or failed, no content - is none (the manager's call N3325, re-3). A
  kind's draft counts only for the run's vector and the kind's tier, and with its content. The refusal names
  who (409).
* Each draft sent passes the output gate as it is now and is left as it is by it (F-b, R-e2's Q2; design call
  N3579): one approved under an earlier gate that today's refuses or would change is not sent (409, its kind
  named), and the run stays a draft.
* The send names what it sends (F-b, R10-a's found item; design call N3580): `drafts` - the approved drafts
  the sender's page showed, one of each kind the run's people are sent - and a send that would take any
  other is refused (409, nothing sent). Omitted - an older client -, it is not asked.
* Checked again at the send: the organisation still ticked and with a profile (409 - decision 42 (1)'s
  "in an organisation the super administrator ticked"; design call N3201), each person still active and on
  a reserved domain (422, named - SR-05).
* One sim_messages row a person with its `draft_id`, the run's `sent_at` / `sent_by`, the campaign running,
  each target's effective tier as sent, one audit row naming the people by id (CP-08). A run is sent once: a
  second Send stores nothing (TR-01) - also when the campaign's status says draft again (as Manage's edit
  could set it until R7): the run's own row says it was sent.
* Our frame (N3109, TR-28): the From line - Tier 3: the person's own manager's name from this organisation's
  roster (or the manager's address when they are not on it), at the manager's address; Tiers 1-2 and the
  Tier 2 draft: the draft's sender role at a made-up address on the newest profile's sending domain; the
  greeting with the first word of the person's full name; the draft's subject, paragraphs, button label and
  sign-off as plain text; no link stored (the link is made on read - the messages read).
"""
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.ai import gate
from app.api import sim_runs
from app.db import models as m
from app.main import app
from app.tests.accounts import make_user, sign_in
from app.tests.local_runs import (
    CONTENT,
    EARLIER,
    EMPTIED,
    T_DRAFTS,
    draft,
    make_run,
    messages,
    organisation,
    person,
    runs_path,
    send,
    signed_in,
)

RUN_FIELDS = {"id", "name", "tier", "vector", "status", "department", "people", "created_at", "created_by",
              "sent_at", "sent_by", "halted_at", "halted_by", "completed_at", "completed_by",
              "drafting_since", "drafts", "kept"}
DRAFT_ROW_FIELDS = {"id", "kind", "tier", "provider", "status", "model_asked", "model_served",
                    "cost_micro_usd", "elapsed_ms", "stop_reason", "refusal_category", "error_kind",
                    "content", "kept_from_at", "created_at", "created_by", "approved_at", "approved_by",
                    "rescued", "preview"}                          # the last two R2's (N3462, N3463)
FALLBACK = {**CONTENT, "subject": "Your password expires today", "sender_role": "IT Service Desk",
            "greeting": "Hi", "button_label": "Keep my password"}
MAIN = sim_runs.KIND_LABELS[m.DraftKind.main]
TIER2 = sim_runs.KIND_LABELS[m.DraftKind.tier2_fallback]


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


@pytest.fixture
def acme(fresh_db):
    return organisation("Acme")


@pytest.fixture
def operator(acme):
    return signed_in(acme, "operator")


def _sends():
    with base.SessionLocal() as s:
        return [(r.tenant_id, r.actor, r.detail)
                for r in s.query(m.AuditLog).filter_by(action="send_sim_run").order_by(m.AuditLog.created_at)]


def _state(run_id):
    """What a send leaves: the campaign's status, the run's sent_at and sent_by, its messages, the send's
    audit rows, and the campaign's date - "made" while it is the create's (N3660)."""
    with base.SessionLocal() as s:
        row, campaign = s.get(m.SimRun, run_id), s.get(m.Campaign, run_id)
        return (campaign.status.value, row.sent_at, row.sent_by, len(messages(run_id)), len(_sends()),
                "made" if campaign.created_at == row.created_at else campaign.created_at)


NOT_SENT = ("draft", None, None, 0, 0, "made")


def _not_approved(*groups):
    """The refusal's sentence for (names, label) groups."""
    return {"detail": sim_runs.NOT_APPROVED.format(who="; ".join(f"{n} ({label})" for n, label in groups))}


def _set(model, key, **values):
    with base.SessionLocal() as s:
        row = s.get(model, key)
        for name, value in values.items():
            setattr(row, name, value)
        s.commit()


def _target(run_id, employee_id):
    with base.SessionLocal() as s:
        return s.query(m.CampaignTarget).filter_by(campaign_id=run_id, employee_id=employee_id).one()


# --- the send as made -----------------------------------------------------------------------------------
def test_a_run_with_its_draft_approved_is_sent_one_message_a_person(client, acme, operator):
    auth, account = operator
    ann, bob = person(acme, "Ann Lee"), person(acme, "Bob Ray")
    run = make_run(client, acme, auth, [bob, ann])
    main = draft(run["id"])
    r = send(client, acme, run["id"], auth)
    assert r.status_code == 200, r.text
    sent = r.json()
    assert set(sent) == RUN_FIELDS
    assert (sent["id"], sent["status"], sent["sent_by"]) == (run["id"], "running", account["email"])
    assert [p["employee_id"] for p in sent["people"]] == [ann, bob]
    with base.SessionLocal() as s:
        row = s.get(m.SimRun, run["id"])
        assert s.get(m.Campaign, run["id"]).status == m.CampaignStatus.running
        assert (row.sent_by, row.halted_at, row.completed_at) == (account["email"], None, None)
        assert datetime.fromisoformat(sent["sent_at"]) == row.sent_at
    stored = messages(run["id"])
    assert set(stored) == {ann, bob}
    for who in (ann, bob):
        assert (stored[who]["tenant_id"], stored[who]["campaign_id"], stored[who]["draft_id"]) == \
            (acme, run["id"], main)
        assert stored[who]["target_id"] == _target(run["id"], who).id
        assert stored[who]["sent_at"] == row.sent_at


def test_the_send_writes_one_audit_row_naming_the_run_its_people_by_id_and_its_drafts(client, acme,
                                                                                         operator):
    auth, account = operator
    ann = person(acme, "Ann Lee", manager_email="boss@acme.example")
    bob = person(acme, "Bob Ray")
    run = make_run(client, acme, auth, [bob, ann], tier=3)
    main, fallback = draft(run["id"]), draft(run["id"], "tier2_fallback")
    assert send(client, acme, run["id"], auth).status_code == 200
    assert _sends() == [(acme, account["email"], {"run": run["id"], "people": sorted([ann, bob]),
                                                  "drafts": {"main": main, "tier2_fallback": fallback}})]


def test_the_audit_row_names_only_the_kinds_sent(client, acme, operator):
    auth, _ = operator
    ann = person(acme)
    run = make_run(client, acme, auth, [ann], tier=3)        # no manager: the Tier 2 draft only
    fallback = draft(run["id"], "tier2_fallback")
    assert send(client, acme, run["id"], auth).status_code == 200
    assert _sends()[0][2]["drafts"] == {"tier2_fallback": fallback}


def test_the_answer_lists_the_runs_drafts_the_oldest_first_and_carries_no_rid(client, acme, operator):
    auth, _ = operator
    ann = person(acme)
    run = make_run(client, acme, auth, [ann])
    old = draft(run["id"], status="failed", content=None, error_kind="timeout", provider="anthropic",
                model_asked="claude-opus-5-5", cost_micro_usd=1234, elapsed_ms=150000)
    plain = {k: v for k, v in CONTENT.items() if k != "red_flags"}        # red flags are optional (5.4)
    new = draft(run["id"], content=plain)
    r = send(client, acme, run["id"], auth)
    assert r.status_code == 200, r.text
    drafts = r.json()["drafts"]
    assert [d["id"] for d in drafts] == [old, new]
    assert all(set(d) == DRAFT_ROW_FIELDS for d in drafts)
    assert {k: drafts[0][k] for k in ("kind", "tier", "provider", "status", "model_asked", "cost_micro_usd",
                                      "elapsed_ms", "error_kind", "content", "approved_at")} == {
        "kind": "main", "tier": 2, "provider": "anthropic", "status": "failed",
        "model_asked": "claude-opus-5-5", "cost_micro_usd": 1234, "elapsed_ms": 150000,
        "error_kind": "timeout", "content": None, "approved_at": None}
    assert (drafts[1]["status"], drafts[1]["provider"], drafts[1]["approved_by"]) == \
        ("approved", "simulated", "approver@accounts.test")
    assert drafts[1]["content"] == {**plain, "red_flags": []}
    assert r.json()["kept"] == []                               # none on offer once the run is sent (R2)
    assert _target(run["id"], ann).gophish_rid not in r.text


# --- the frame ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("tier", [1, 2])
def test_a_tier_1_or_2_message_is_from_the_sender_role_at_a_made_up_address_on_the_sending_domain(
        client, acme, operator, tier):
    """A manager on file changes nothing below Tier 3."""
    auth, _ = operator
    ann = person(acme, "Ann Lee", manager_email="mia.stone@acme.example")
    run = make_run(client, acme, auth, [ann], tier=tier)
    draft(run["id"])
    assert send(client, acme, run["id"], auth).status_code == 200
    got = messages(run["id"])[ann]
    assert (got["sender_name"], got["sender_address"], got["subject"]) == \
        ("Payroll Team", "payroll.team@acme.example", CONTENT["subject"])
    assert got["body"] == {"greeting": "Hello Ann,", "paragraphs": CONTENT["paragraphs"],
                           "button_label": "View payslip", "sign_off": "Kind regards,"}


def test_the_made_up_address_is_on_the_newest_profiles_sending_domain(client, acme, operator):
    auth, _ = operator
    with base.SessionLocal() as s:
        first = s.query(m.CompanyProfile).filter_by(tenant_id=acme).one()
        s.add(m.CompanyProfile(tenant_id=acme, org_name="Acme Trading", industry="Retail", locale="en",
                               sending_domain="mail.acme.example",
                               created_at=first.created_at + timedelta(days=1)))
        s.commit()
    ann = person(acme)
    run = make_run(client, acme, auth, [ann])
    draft(run["id"])
    assert send(client, acme, run["id"], auth).status_code == 200
    assert messages(run["id"])[ann]["sender_address"] == "payroll.team@mail.acme.example"


def test_a_tier_3_message_is_from_the_persons_own_manager_named_from_this_organisations_roster(client, acme,
                                                                                               operator):
    auth, _ = operator
    person(acme, "Mia Stone", email="mia.stone@acme.example", department="Sales")
    person(acme, "Rex Hall", email="rex.hall@acme.example", active=False)   # left: still their manager's name
    ann = person(acme, "Ann Lee", manager_email="mia.stone@acme.example")
    bob = person(acme, "Bob Ray", manager_email=" Rex.Hall@ACME.example ")   # spelled otherwise on file
    cat = person(acme, "Cat Moss", manager_email="ola.page@acme.example")    # not on this roster ...
    person(organisation("Bolt"), "Ola Page", email="ola.page@acme.example")  # ... only on another's
    run = make_run(client, acme, auth, [ann, bob, cat], tier=3)
    draft(run["id"])
    assert send(client, acme, run["id"], auth).status_code == 200
    got = messages(run["id"])
    assert {who: (got[who]["sender_name"], got[who]["sender_address"]) for who in (ann, bob, cat)} == {
        ann: ("Mia Stone", "mia.stone@acme.example"),
        bob: ("Rex Hall", "rex.hall@acme.example"),
        cat: ("ola.page@acme.example", "ola.page@acme.example")}
    assert {got[who]["body"]["greeting"] for who in (ann, bob, cat)} == {"Hello Ann,", "Hello Bob,",
                                                                          "Hello Cat,"}


def test_in_a_tier_3_run_the_people_with_no_manager_get_the_tier_2_draft_in_its_own_frame(client, acme,
                                                                                          operator):
    auth, _ = operator
    person(acme, "Mia Stone", email="mia.stone@acme.example")
    ann = person(acme, "Ann Lee", manager_email="mia.stone@acme.example")
    bob = person(acme, "Bob Ray")
    run = make_run(client, acme, auth, [ann, bob], tier=3)
    main, fallback = draft(run["id"]), draft(run["id"], "tier2_fallback", content=FALLBACK)
    assert send(client, acme, run["id"], auth).status_code == 200
    got = messages(run["id"])
    assert (got[ann]["draft_id"], got[ann]["sender_name"], got[ann]["subject"]) == \
        (main, "Mia Stone", CONTENT["subject"])
    assert tuple(got[bob][k] for k in ("draft_id", "sender_name", "sender_address", "subject")) == \
        (fallback, "IT Service Desk", "it.service.desk@acme.example", FALLBACK["subject"])
    assert got[bob]["body"] == {"greeting": "Hi Bob", "paragraphs": FALLBACK["paragraphs"],
                                "button_label": "Keep my password", "sign_off": "Kind regards,"}


def test_the_message_holds_the_drafts_text_as_it_is_and_no_link(client, acme, operator):
    """Claude's text as plain text: the frame adds nothing to it and takes nothing from it (what may be in it
    is the output gate's - a draft it would change is not sent, below); the message's one link is made on
    read, never stored."""
    auth, _ = operator
    ann = person(acme)
    text = {**CONTENT, "paragraphs": ["Tom & Jerry said \"so\" - it's 100% true; see {this} & that.",
                                      "Two (2) things: one, two."],
            "sign_off": "Thanks - the team"}
    run = make_run(client, acme, auth, [ann])
    draft(run["id"], content=text)
    assert send(client, acme, run["id"], auth).status_code == 200
    got = messages(run["id"])[ann]
    assert (got["body"]["paragraphs"], got["body"]["sign_off"]) == (text["paragraphs"], "Thanks - the team")
    rid = _target(run["id"], ann).gophish_rid
    stored = repr(got)
    for word in ("http", "://", "/sim/l", "rid", rid):
        assert word not in stored


@pytest.mark.parametrize("greeting, full_name, framed", [
    ("Hello,", "Ann Lee", "Hello Ann,"),               # before the closing punctuation
    ("Dear", "Ann Lee", "Dear Ann"),                   # after the last word when there is none
    ("Hi there!", "Ann Lee", "Hi there Ann!"),
    ("Good morning.", "Cher", "Good morning Cher."),   # a name of one word
    ("Hello ,", "  Ann   Marie  Lee ", "Hello Ann,"),  # the first word, whatever the spaces
    ("Hello!,", "Ann Lee", "Hello Ann!,"),
    ("Hi (all)", "Ann Lee", "Hi (all) Ann"),           # a bracket is not closing punctuation
    ("Hello,", "   ", "Hello,"),                       # a name of no word: the greeting as it is
    (chr(0x0645) + chr(0x0631) + chr(0x062D) + chr(0x0628) + chr(0x0627) + chr(0x060C), "Ann",
     chr(0x0645) + chr(0x0631) + chr(0x062D) + chr(0x0628) + chr(0x0627) + " Ann" + chr(0x060C)),
])
def test_the_greeting_takes_the_first_word_of_the_full_name(greeting, full_name, framed):
    """TR-28: there is no first-name column - the first word of `full_name`."""
    assert sim_runs.greeting_for(greeting, full_name) == framed


@pytest.mark.parametrize("role, domain, address", [
    ("IT Service Desk", "acme.example", "it.service.desk@acme.example"),
    ("Payroll & Benefits", "acme.example", "payroll.benefits@acme.example"),
    ("HR", " Acme.EXAMPLE ", "hr@acme.example"),                       # the domain as one address writes it
    ("S" + chr(0xE4) + "kerhet 24/7", "acme.example", "sakerhet.24.7@acme.example"),  # ASCII, accents off
    (chr(0x0645) + chr(0x0627) + chr(0x0644), "acme.example", "no-reply@acme.example"),  # no ASCII letter
    ("...", "acme.example", "no-reply@acme.example"),
    ("x" * 100, "acme.example", "x" * 64 + "@acme.example"),          # a local part at most 64
    ("IT Service Desk", "d" * 180 + ".example", "it.service@" + "d" * 180 + ".example"),   # within 200
])
def test_a_made_up_address_comes_from_the_sender_role(role, domain, address):
    assert sim_runs.made_up_address(role, domain) == address
    assert len(address) <= 200


def test_a_made_up_address_never_passes_the_columns_length():
    """A sending domain of 199 characters leaves no room: the address is cut at 200, never a 500."""
    address = sim_runs.made_up_address("IT Service Desk", "d" * 191 + ".example")
    assert len(address) == 200 and address.startswith("no-reply@")


# --- every person's draft of their kind, approved (SR-04) -----------------------------------------------
def test_no_send_before_a_draft_exists(client, acme, operator):
    auth, _ = operator
    people = [person(acme, "Ann Lee"), person(acme, "Bob Ray")]
    run = make_run(client, acme, auth, people)
    r = send(client, acme, run["id"], auth)
    assert (r.status_code, r.json()) == (409, _not_approved(("Ann Lee, Bob Ray", MAIN)))
    assert _state(run["id"]) == NOT_SENT


@pytest.mark.parametrize("status", ["ready", "refused", "failed"])
def test_no_send_before_the_draft_is_approved(client, acme, operator, status):
    auth, _ = operator
    run = make_run(client, acme, auth, [person(acme, "Ann Lee")])
    draft(run["id"], status=status, content=None if status != "ready" else CONTENT)
    r = send(client, acme, run["id"], auth)
    assert (r.status_code, r.json()) == (409, _not_approved(("Ann Lee", MAIN)))
    assert _state(run["id"]) == NOT_SENT


def test_a_newer_draft_of_the_kind_makes_it_unapproved_again(client, acme, operator):
    """SR-04: the send takes each kind's newest draft, which must be approved - a new draft after the
    approval needs its own approval."""
    auth, _ = operator
    run = make_run(client, acme, auth, [person(acme, "Ann Lee")])
    draft(run["id"])
    draft(run["id"], status="ready")
    r = send(client, acme, run["id"], auth)
    assert (r.status_code, r.json()) == (409, _not_approved(("Ann Lee", MAIN)))
    assert _state(run["id"]) == NOT_SENT


@pytest.mark.parametrize("status", ["refused", "failed"])
def test_a_refused_or_failed_attempt_after_the_approval_is_no_new_draft(client, acme, operator, status):
    """The eighth adversarial check's re-3 (the manager's call N3325): an attempt that came to no draft - a
    refusal, a failure: no content - is not "a new draft of the same kind", so the approved draft is still its
    kind's newest, and it is the one sent."""
    auth, _ = operator
    ann = person(acme, "Ann Lee")
    run = make_run(client, acme, auth, [ann])
    approved = draft(run["id"])
    draft(run["id"], status=status, content=None, provider="anthropic")
    r = send(client, acme, run["id"], auth)
    assert r.status_code == 200, r.text
    assert messages(run["id"])[ann]["draft_id"] == approved
    assert _sends()[0][2]["drafts"] == {"main": approved}


def test_the_newest_draft_is_the_one_sent_when_it_is_approved(client, acme, operator):
    auth, _ = operator
    ann = person(acme)
    run = make_run(client, acme, auth, [ann])
    draft(run["id"])                                     # approved, then re-drafted ...
    draft(run["id"], status="failed", content=None)
    newest = draft(run["id"])                            # ... and the new one approved
    assert send(client, acme, run["id"], auth).status_code == 200
    assert messages(run["id"])[ann]["draft_id"] == newest


def test_the_newest_is_by_when_it_was_made_not_by_when_it_was_written_down_or_its_id(client, acme,
                                                                                      operator):
    """The approved draft is made last but written down first, with the lowest id; the older ones, ready,
    are written after it with higher ids - by time it is the newest, by order or by id it is not."""
    auth, _ = operator
    ann = person(acme)
    run = make_run(client, acme, auth, [ann])
    newest = draft(run["id"], at=T_DRAFTS + timedelta(hours=1), id="00000000-0000-4000-8000-000000000000")
    for n in range(1, 4):
        draft(run["id"], status="ready", at=T_DRAFTS + timedelta(minutes=n),
              id=f"ffffffff-0000-4000-8000-00000000000{n}")
    assert send(client, acme, run["id"], auth).status_code == 200
    assert messages(run["id"])[ann]["draft_id"] == newest


def test_in_a_tier_3_run_the_tier_2_draft_must_be_approved_too(client, acme, operator):
    auth, _ = operator
    ann = person(acme, "Ann Lee", manager_email="boss@acme.example")
    bob = person(acme, "Bob Ray")
    cat = person(acme, "Cat Moss")
    run = make_run(client, acme, auth, [ann, bob, cat], tier=3)
    main = draft(run["id"])
    r = send(client, acme, run["id"], auth)                         # no Tier 2 draft yet
    assert (r.status_code, r.json()) == (409, _not_approved(("Bob Ray, Cat Moss", TIER2)))
    draft(run["id"], "tier2_fallback", status="ready")
    r = send(client, acme, run["id"], auth)                         # made, not approved
    assert (r.status_code, r.json()) == (409, _not_approved(("Bob Ray, Cat Moss", TIER2)))
    assert _state(run["id"]) == NOT_SENT
    fallback = draft(run["id"], "tier2_fallback")
    assert send(client, acme, run["id"], auth).status_code == 200
    assert {who: row["draft_id"] for who, row in messages(run["id"]).items()} == {
        ann: main, bob: fallback, cat: fallback}


def test_the_refusal_names_who_lacks_each_kind(client, acme, operator):
    auth, _ = operator
    ann = person(acme, "Ann Lee", manager_email="boss@acme.example")
    bob = person(acme, "Bob Ray")
    run = make_run(client, acme, auth, [bob, ann], tier=3)
    draft(run["id"], status="ready")
    draft(run["id"], "tier2_fallback", status="failed", content=None)
    r = send(client, acme, run["id"], auth)
    assert (r.status_code, r.json()) == (409, _not_approved(("Ann Lee", MAIN), ("Bob Ray", TIER2)))


def test_a_tier_3_run_whose_people_all_have_a_manager_needs_no_tier_2_draft(client, acme, operator):
    auth, _ = operator
    ann = person(acme, manager_email="boss@acme.example")
    run = make_run(client, acme, auth, [ann], tier=3)
    main = draft(run["id"])
    draft(run["id"], "tier2_fallback", status="ready")            # one lying about is no one's
    assert send(client, acme, run["id"], auth).status_code == 200
    assert messages(run["id"])[ann]["draft_id"] == main
    assert _sends()[0][2]["drafts"] == {"main": main}              # nor the audit row's


def test_a_tier_3_run_whose_people_have_no_manager_needs_the_tier_2_draft_alone(client, acme, operator):
    auth, _ = operator
    ann = person(acme)
    run = make_run(client, acme, auth, [ann], tier=3)
    fallback = draft(run["id"], "tier2_fallback")
    assert send(client, acme, run["id"], auth).status_code == 200
    assert messages(run["id"])[ann]["draft_id"] == fallback


def test_the_kind_follows_the_manager_on_file_at_the_send_not_at_the_create(client, acme, operator):
    """recipients.effective_tier at send time: a manager added since the create makes the person's message
    the run's own, from that manager, and their target's tier is the one sent."""
    auth, _ = operator
    person(acme, "Mia Stone", email="mia.stone@acme.example")
    bob = person(acme, "Bob Ray")
    run = make_run(client, acme, auth, [bob], tier=3)
    assert run["people"][0]["effective_tier"] == 2
    main = draft(run["id"])
    _set(m.Employee, bob, manager_email="mia.stone@acme.example")
    r = send(client, acme, run["id"], auth)
    assert r.status_code == 200, r.text
    assert r.json()["people"][0]["effective_tier"] == 3
    assert _target(run["id"], bob).effective_tier == 3
    got = messages(run["id"])[bob]
    assert (got["draft_id"], got["sender_name"]) == (main, "Mia Stone")


def test_a_run_not_sent_yet_says_the_tier_each_person_would_be_sent_now(client, acme, operator):
    """`people[].effective_tier` of a run read before its send (the thirteenth adversarial check's SM-1): by
    the manager on file now, as its previews and the kinds a draft may be written for - with the create's
    tier the page asked for a Tier 2 draft the server refused every time. After the send: the tier each was
    sent."""
    auth, _ = operator
    ann = person(acme, "Ann Lee", manager_email="boss@acme.example")
    bob = person(acme, "Bob Ray")
    run = make_run(client, acme, auth, [ann, bob], tier=3)

    def tiers():
        r = client.get(f"{runs_path(acme)}/{run['id']}", headers=auth)
        assert r.status_code == 200, r.text
        return {p["employee_id"]: p["effective_tier"] for p in r.json()["people"]}

    assert tiers() == {ann: 3, bob: 2}
    _set(m.Employee, bob, manager_email="boss@acme.example")
    assert tiers() == {ann: 3, bob: 3}
    _set(m.Employee, ann, manager_email=None)
    assert tiers() == {ann: 2, bob: 3}
    assert [_target(run["id"], who).effective_tier for who in (ann, bob)] == [3, 2]     # read, never written
    draft(run["id"])
    draft(run["id"], "tier2_fallback")
    assert send(client, acme, run["id"], auth).status_code == 200
    _set(m.Employee, ann, manager_email="boss@acme.example")
    _set(m.Employee, bob, manager_email=None)
    assert tiers() == {ann: 2, bob: 3}


def test_a_manager_taken_off_file_since_the_create_needs_the_tier_2_draft(client, acme, operator):
    auth, _ = operator
    ann = person(acme, "Ann Lee", manager_email="boss@acme.example")
    run = make_run(client, acme, auth, [ann], tier=3)
    draft(run["id"])
    _set(m.Employee, ann, manager_email=None)
    r = send(client, acme, run["id"], auth)
    assert (r.status_code, r.json()) == (409, _not_approved(("Ann Lee", TIER2)))
    assert _target(run["id"], ann).effective_tier == 3                 # nothing changed
    assert _state(run["id"]) == NOT_SENT


@pytest.mark.parametrize("change", [{"tier": 1}, {"tier": 3}, {"vector": "link_only"}],
                         ids=["another tier", "a higher tier", "another vector"])
def test_a_draft_written_for_another_tier_or_vector_is_not_the_runs(client, acme, operator, change):
    """A kind's draft is written for the run's vector and the kind's tier (as Manage could change a run's
    until R7)."""
    auth, _ = operator
    run = make_run(client, acme, auth, [person(acme, "Ann Lee")])          # Tier 2, credential_harvest
    draft(run["id"], **change)
    r = send(client, acme, run["id"], auth)
    assert (r.status_code, r.json()) == (409, _not_approved(("Ann Lee", MAIN)))


def test_a_tier_2_draft_is_not_the_main_draft(client, acme, operator):
    auth, _ = operator
    run = make_run(client, acme, auth, [person(acme, "Ann Lee")])          # Tier 2: the run's own draft
    draft(run["id"], "tier2_fallback")
    r = send(client, acme, run["id"], auth)
    assert (r.status_code, r.json()) == (409, _not_approved(("Ann Lee", MAIN)))


def test_a_tier_2_draft_of_another_tier_is_not_the_tier_2_draft(client, acme, operator):
    auth, _ = operator
    run = make_run(client, acme, auth, [person(acme, "Ann Lee")], tier=3)  # no manager: the Tier 2 draft
    draft(run["id"], "tier2_fallback", tier=3)
    r = send(client, acme, run["id"], auth)
    assert (r.status_code, r.json()) == (409, _not_approved(("Ann Lee", TIER2)))


def test_an_approved_draft_without_its_content_is_not_sent(client, acme, operator):
    auth, _ = operator
    run = make_run(client, acme, auth, [person(acme, "Ann Lee")])
    draft(run["id"], content=None)
    r = send(client, acme, run["id"], auth)
    assert (r.status_code, r.json()) == (409, _not_approved(("Ann Lee", MAIN)))


def test_another_runs_approved_draft_is_not_this_runs(client, acme, operator):
    auth, _ = operator
    ann = person(acme, "Ann Lee")
    first = make_run(client, acme, auth, [ann])
    second = make_run(client, acme, auth, [ann])
    draft(first["id"])
    r = send(client, acme, second["id"], auth)
    assert (r.status_code, r.json()) == (409, _not_approved(("Ann Lee", MAIN)))
    assert _state(second["id"]) == NOT_SENT


# --- today's output gate, asked again at the send (F-b, R-e2's Q2; N3579) ----------------------------------
@pytest.mark.parametrize("content", [EMPTIED, EARLIER], ids=["refused by it", "changed by it"])
def test_an_approved_draft_todays_gate_does_not_pass_is_not_sent(client, acme, operator, content):
    """Approved under an earlier gate: what was approved is what is sent (SR-04), so a text today's gate
    would change is refused as one it fails - nothing stored, the run still a draft; a new draft approved is
    sent."""
    if content is EARLIER:                                      # the premises
        assert gate.check(dict(EARLIER)) != EARLIER
    else:
        with pytest.raises(gate.GateFailed):
            gate.check(dict(EMPTIED))
    auth, _ = operator
    ann = person(acme, "Ann Lee")
    run = make_run(client, acme, auth, [ann])
    old = draft(run["id"], content=content)
    r = send(client, acme, run["id"], auth)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.FAILS_THE_GATE_TO_SEND.format(which=MAIN)})
    assert _state(run["id"]) == NOT_SENT
    with base.SessionLocal() as s:
        assert s.query(m.InteractionEvent).count() == 0
        kept = s.get(m.AIDraft, old)
        assert (kept.status, kept.content) == (m.DraftStatus.approved, content)      # as it was approved
    new = draft(run["id"])
    assert send(client, acme, run["id"], auth).status_code == 200
    assert messages(run["id"])[ann]["draft_id"] == new


def test_the_gates_refusal_names_each_kind_it_concerns(client, acme, operator):
    auth, _ = operator
    ann, bob = person(acme, "Ann Lee", manager_email="boss@acme.example"), person(acme, "Bob Ray")
    run = make_run(client, acme, auth, [ann, bob], tier=3)
    draft(run["id"])
    draft(run["id"], "tier2_fallback", content=EARLIER)
    r = send(client, acme, run["id"], auth)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.FAILS_THE_GATE_TO_SEND.format(which=TIER2)})
    draft(run["id"], content=EMPTIED)
    r = send(client, acme, run["id"], auth)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.FAILS_THE_GATE_TO_SEND.format(
        which=f"{MAIN}; {TIER2}")})
    assert _state(run["id"]) == NOT_SENT


def test_a_draft_nobody_is_sent_is_not_asked_of_the_gate(client, acme, operator):
    auth, _ = operator
    ann = person(acme, manager_email="boss@acme.example")
    run = make_run(client, acme, auth, [ann], tier=3)
    draft(run["id"])
    draft(run["id"], "tier2_fallback", content=EMPTIED)
    assert send(client, acme, run["id"], auth).status_code == 200


# --- the send names what it sends (F-b; N3580) --------------------------------------------------------------
def test_a_send_that_names_the_drafts_it_would_take_is_sent(client, acme, operator):
    auth, _ = operator
    ann, bob = person(acme, "Ann Lee", manager_email="boss@acme.example"), person(acme, "Bob Ray")
    run = make_run(client, acme, auth, [ann, bob], tier=3)
    main, fallback = draft(run["id"]), draft(run["id"], "tier2_fallback")
    r = send(client, acme, run["id"], auth, drafts=[fallback, main])               # in any order
    assert (r.status_code, r.json()["status"]) == (200, "running"), r.text
    assert {who: row["draft_id"] for who, row in messages(run["id"]).items()} == {ann: main, bob: fallback}


def test_a_draft_another_manager_approved_since_the_page_was_read_is_not_sent_unseen(client, acme, operator):
    """Two managers: the first reads the run with its approved draft; the second writes and approves another;
    the first's Send would send the second's draft, which their page never showed."""
    auth, _ = operator
    ann = person(acme, "Ann Lee")
    run = make_run(client, acme, auth, [ann])
    shown = draft(run["id"])
    theirs = draft(run["id"], content=FALLBACK)
    r = send(client, acme, run["id"], auth, drafts=[shown])
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.NOT_THE_DRAFTS_SHOWN})
    assert _state(run["id"]) == NOT_SENT
    assert send(client, acme, run["id"], auth, drafts=[theirs]).status_code == 200      # read again, sent
    assert messages(run["id"])[ann]["draft_id"] == theirs


@pytest.mark.parametrize("named", ["none", "one of the two", "one more", "another run's"])
def test_the_drafts_named_are_exactly_the_ones_it_would_take(client, acme, operator, named):
    auth, _ = operator
    ann, bob = person(acme, "Ann Lee", manager_email="boss@acme.example"), person(acme, "Bob Ray")
    run = make_run(client, acme, auth, [ann, bob], tier=3)
    older = draft(run["id"])
    both = [draft(run["id"]), draft(run["id"], "tier2_fallback")]
    others = draft(make_run(client, acme, auth, [bob])["id"])
    drafts = {"none": [], "one of the two": both[:1], "one more": [*both, older],
              "another run's": [both[0], others]}[named]
    r = send(client, acme, run["id"], auth, drafts=drafts)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.NOT_THE_DRAFTS_SHOWN})
    assert _state(run["id"]) == NOT_SENT


def test_a_draft_shown_for_someone_sent_another_kind_now_is_not_what_is_sent(client, acme, operator):
    """The kinds are the send's (each person's tier at the send): Bob's manager came on file since the page
    was read, so the Tier 2 draft it named is sent to nobody."""
    auth, _ = operator
    ann, bob = person(acme, "Ann Lee", manager_email="boss@acme.example"), person(acme, "Bob Ray")
    run = make_run(client, acme, auth, [ann, bob], tier=3)
    main, fallback = draft(run["id"]), draft(run["id"], "tier2_fallback")
    _set(m.Employee, bob, manager_email="boss@acme.example")
    r = send(client, acme, run["id"], auth, drafts=[main, fallback])
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.NOT_THE_DRAFTS_SHOWN})
    # read again, the Tier 2 draft has no preview - nobody is sent it now -, which tells the page (N3463)
    shown = client.get(runs_path(acme, f"/{run['id']}"), headers=auth).json()["drafts"]
    assert {d["id"]: d["preview"] is not None for d in shown} == {main: True, fallback: False}
    assert send(client, acme, run["id"], auth, drafts=[main]).status_code == 200


def test_a_draft_shown_for_someone_removed_since_is_not_what_is_sent(client, acme, operator):
    """Bob deleted from the roster since the page was read: nobody is left for the Tier 2 draft it named -
    the third cause the sentence names."""
    auth, _ = operator
    ann, bob = person(acme, "Ann Lee", manager_email="boss@acme.example"), person(acme, "Bob Ray")
    run = make_run(client, acme, auth, [ann, bob], tier=3)
    main, fallback = draft(run["id"]), draft(run["id"], "tier2_fallback")
    assert client.delete(f"/api/v1/tenants/{acme}/manage/employees/{bob}", headers=auth).status_code == 200
    r = send(client, acme, run["id"], auth, drafts=[main, fallback])
    assert (r.status_code, r.json()) == (409, {"detail": (
        "What would be sent is not what this page showed: another draft was approved since, someone is sent "
        "another draft now, or someone was removed from the run. Read the run again, then send what it "
        "shows. Nothing was sent.")})
    assert _state(run["id"]) == NOT_SENT
    assert send(client, acme, run["id"], auth, drafts=[main]).status_code == 200


def test_an_unapproved_newer_draft_is_told_as_such_whatever_is_named(client, acme, operator):
    auth, _ = operator
    run = make_run(client, acme, auth, [person(acme, "Ann Lee")])
    shown = draft(run["id"])
    draft(run["id"], status="ready")
    r = send(client, acme, run["id"], auth, drafts=[shown])
    assert (r.status_code, r.json()) == (409, _not_approved(("Ann Lee", MAIN)))


@pytest.mark.parametrize("body", [{"drafts": "x"}, {"drafts": [""]}, {"drafts": ["x" * 37]}, {"drafts": [1]},
                                  {"draft": "x"}])
def test_the_drafts_are_a_list_of_ids_and_no_other_field_is_taken(client, acme, operator, body):
    """A misspelt field is refused (FastAPI's 422), never a send that was not asked."""
    auth, _ = operator
    run = make_run(client, acme, auth, [person(acme)])
    draft(run["id"])
    r = send(client, acme, run["id"], auth, **body)
    assert r.status_code == 422 and isinstance(r.json()["detail"], list), r.text
    assert _state(run["id"]) == NOT_SENT


# --- the authorised tick ----------------------------------------------------------------------------------
def test_no_send_without_the_authorised_tick(client, acme, operator):
    auth, _ = operator
    run = make_run(client, acme, auth, [person(acme)])
    draft(run["id"])
    r = send(client, acme, run["id"], auth, authorized=False)
    assert (r.status_code, r.json()) == (422, {"detail": sim_runs.NOT_AUTHORISED})
    assert _state(run["id"]) == NOT_SENT


@pytest.mark.parametrize("body", [{}, {"authorized": "true"}, {"authorized": 1}, {"authorized": None}, None],
                         ids=["missing", "text", "a number", "null", "no body"])
def test_the_tick_is_a_true_or_false_and_nothing_else(client, acme, operator, body):
    """FastAPI's own 422 (a list, never echoing what was sent)."""
    auth, _ = operator
    run = make_run(client, acme, auth, [person(acme)])
    draft(run["id"])
    path = runs_path(acme, f"/{run['id']}/send")
    r = client.post(path, headers=auth) if body is None else client.post(path, headers=auth, json=body)
    assert r.status_code == 422 and isinstance(r.json()["detail"], list), r.text
    assert _state(run["id"]) == NOT_SENT


# --- the organisation and the people, checked again ---------------------------------------------------------
def test_an_organisation_no_longer_ticked_cannot_send(client, acme, operator):
    """Decision 42 (1): sending is done in an organisation the super administrator ticked (N3201)."""
    auth, _ = operator
    run = make_run(client, acme, auth, [person(acme)])
    draft(run["id"])
    with base.SessionLocal() as s:
        s.delete(s.get(m.AIProviderTenant, acme))
        s.commit()
    r = send(client, acme, run["id"], auth)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.NOT_TICKED_TO_SEND})
    assert _state(run["id"]) == NOT_SENT


def test_an_organisation_without_a_profile_cannot_send(client, acme, operator):
    auth, _ = operator
    run = make_run(client, acme, auth, [person(acme)])
    draft(run["id"])
    with base.SessionLocal() as s:
        s.query(m.CompanyProfile).filter_by(tenant_id=acme).delete()
        s.commit()
    r = send(client, acme, run["id"], auth)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.NO_PROFILE_TO_SEND})
    assert _state(run["id"]) == NOT_SENT


def test_a_person_who_left_since_the_create_refuses_the_send_by_name(client, acme, operator):
    auth, _ = operator
    ann, dan = person(acme, "Ann Lee"), person(acme, "Dan Left")
    run = make_run(client, acme, auth, [ann, dan])
    draft(run["id"])
    _set(m.Employee, dan, active=False)
    r = send(client, acme, run["id"], auth)
    assert (r.status_code, r.json()) == (422, {"detail": sim_runs.LEFT_TO_SEND.format(names="Dan Left")})
    assert _state(run["id"]) == NOT_SENT


@pytest.mark.parametrize("email", ["ann@acme.com", "ann@real.com@acme.example"])
def test_an_address_off_the_reserved_domains_since_the_create_refuses_the_send_by_name(client, acme, operator,
                                                                                       email):
    auth, _ = operator
    ann, bob = person(acme, "Ann Lee"), person(acme, "Bob Ray")
    run = make_run(client, acme, auth, [ann, bob])
    draft(run["id"])
    _set(m.Employee, ann, email=email)
    r = send(client, acme, run["id"], auth)
    assert (r.status_code, r.json()) == (422, {"detail": sim_runs.OFF_TO_SEND.format(names="Ann Lee")})
    assert _state(run["id"]) == NOT_SENT


# --- a run is sent once (TR-01) ---------------------------------------------------------------------------
def test_a_second_send_stores_nothing(client, acme, operator):
    auth, _ = operator
    run = make_run(client, acme, auth, [person(acme), person(acme)])
    draft(run["id"])
    assert send(client, acme, run["id"], auth).status_code == 200
    first = _state(run["id"])
    r = send(client, acme, run["id"], auth)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.SENT_ONCE.format(status="running")})
    assert _state(run["id"]) == first == ("running", first[1], first[2], 2, 1, first[1])


def test_a_run_whose_own_row_says_sent_is_not_sent_again_whatever_its_status_says(client, acme, operator):
    """Until R7, Manage's edit can set a run's campaign back to draft: the run's own row still says it was
    sent, and the send's write is made only while it does not (the guard of two sends at once, too)."""
    auth, _ = operator
    run = make_run(client, acme, auth, [person(acme)])
    draft(run["id"])
    assert send(client, acme, run["id"], auth).status_code == 200
    _set(m.Campaign, run["id"], status=m.CampaignStatus.draft)
    before = _state(run["id"])
    r = send(client, acme, run["id"], auth)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.SENT_ALREADY})
    assert _state(run["id"]) == before


# --- who may ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("role", ["org_admin", "operator", "super_admin"])
def test_the_managers_may_send(client, acme, operator, role):
    run = make_run(client, acme, operator[0], [person(acme)])
    draft(run["id"])
    auth, account = signed_in(None if role == "super_admin" else acme, role)
    r = send(client, acme, run["id"], auth)
    assert r.status_code == 200, r.text
    assert r.json()["sent_by"] == account["email"]


def test_a_department_viewer_cannot_send(client, acme, operator):
    run = make_run(client, acme, operator[0], [person(acme)])
    draft(run["id"])
    auth, _ = signed_in(acme, "dept_viewer")
    assert send(client, acme, run["id"], auth).status_code == 403
    assert _state(run["id"]) == NOT_SENT


def test_signed_out_cannot_send(client, acme, operator):
    run = make_run(client, acme, operator[0], [person(acme)])
    draft(run["id"])
    assert client.post(runs_path(acme, f"/{run['id']}/send"), json={"authorized": True}).status_code == 401
    assert _state(run["id"]) == NOT_SENT


def test_another_organisations_manager_cannot_send(client, acme, operator):
    run = make_run(client, acme, operator[0], [person(acme)])
    draft(run["id"])
    auth, _ = signed_in(organisation("Bolt"), "org_admin")
    assert send(client, acme, run["id"], auth).status_code == 403
    assert _state(run["id"]) == NOT_SENT


def test_another_organisations_run_is_not_found(client, acme, operator):
    """Tenancy: Bolt's manager, on Bolt's own path, names Acme's run - 404, before anything else is said
    (even without the authorised tick)."""
    run = make_run(client, acme, operator[0], [person(acme)])
    draft(run["id"])
    bolt = organisation("Bolt")
    auth, _ = signed_in(bolt, "org_admin")
    for authorized in (True, False):
        r = send(client, bolt, run["id"], auth, authorized=authorized)
        assert (r.status_code, r.json()) == (404, {"detail": sim_runs.RUN_NOT_FOUND})
    assert _state(run["id"]) == NOT_SENT


def test_by_cookie_the_send_needs_the_sessions_csrf_value(client, acme, operator):
    run = make_run(client, acme, operator[0], [person(acme)])
    draft(run["id"])
    account = make_user(acme, "operator")
    browser = TestClient(app)
    sign_in(browser, account["email"], account["password"])
    path = runs_path(acme, f"/{run['id']}/send")
    assert browser.post(path, json={"authorized": True}).status_code == 403
    assert _state(run["id"]) == NOT_SENT
    r = browser.post(path, json={"authorized": True}, headers={"X-CSRF-Token": browser.cookies["pa_csrf"]})
    assert r.status_code == 200, r.text
