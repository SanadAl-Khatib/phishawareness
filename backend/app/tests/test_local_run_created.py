"""Phase 9c, R1 (PLAN_PHASE9C_BUILD.md section 7; decisions 5, 20, 39, 42, 47; SR-05, CP-08, CP-09, TR-02):
POST /api/v1/tenants/{tid}/sim/runs - a local run and its audience.

A manager (super admin, org admin, operator - decision 42 (1); department viewers 403) names the run, its
tier and its vector, and one department or picked people. The run is made only for an organisation the super
admin ticked (`ai_provider_tenants`) that has a company profile (409, each with its own sentence - decision
39 (1)), only of `credential_harvest` or `link_only` (decision 47), only for the organisation's own people
(one query by organisation: any other id is refused with a sentence that names nothing of it - SR-05),
active, each on a reserved domain (the text after the address's last "@", lower-cased, ends with .example,
.test, .invalid or .localhost; a second "@" refused - SR-05), 1 to min(the saved per-run cap, 10) of them (a
larger department refused with its size). It makes the campaign (no GoPhish link, status draft), its
sim_runs row, one target a person - the run's vector, the effective tier through the Tier-3 fallback, our
own rid (secrets.token_urlsafe(16): 22 characters - decision 20 (1)) - and one audit row (CP-08). Refused:
nothing made.
"""
import re
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.api import sim_runs
from app.db import models as m
from app.main import app
from app.tests.accounts import make_user, sign_in
from app.tests.local_runs import NOTHING, made, organisation, per_run_cap, person, runs_path, signed_in

RUN_FIELDS = {"id", "name", "tier", "vector", "status", "department", "people", "created_at", "created_by",
              "sent_at", "sent_by", "halted_at", "halted_by", "completed_at", "completed_by",
              "drafting_since", "drafts", "kept"}
PERSON_FIELDS = {"employee_id", "full_name", "department", "effective_tier"}
RID = re.compile(r"[A-Za-z0-9_-]{22}")     # secrets.token_urlsafe(16): 16 bytes, URL-safe base64, no padding


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


@pytest.fixture
def acme(fresh_db):
    return organisation("Acme")


@pytest.fixture
def operator(acme):
    return signed_in(acme, "operator")


def _body(**kw):
    return {"name": "Spring check", "tier": 2, "vector": "credential_harvest", **kw}


def _make(client, tenant_id, auth, **kw):
    """POST a run: the usual body with `kw` in it."""
    return client.post(runs_path(tenant_id), headers=auth, json=_body(**kw))


def _targets(campaign_id):
    with base.SessionLocal() as s:
        return {t.employee_id: (t.assigned_vector.value, t.effective_tier, t.gophish_rid, t.tenant_id)
                for t in s.query(m.CampaignTarget).filter_by(campaign_id=campaign_id)}


def _audit_rows():
    with base.SessionLocal() as s:
        return [(r.tenant_id, r.actor, r.detail) for r in
                s.query(m.AuditLog).filter_by(action="create_sim_run").order_by(m.AuditLog.created_at)]


# --- the run as made -----------------------------------------------------------------------------------
def test_a_run_of_picked_people_is_made_with_its_campaign_run_row_targets_and_audit_row(client, acme,
                                                                                       operator):
    auth, account = operator
    ann = person(acme, "Ann Lee", manager_email="boss@acme.example")
    bob = person(acme, "Bob Ray", department="Sales")          # no manager on file: Tier 3 falls back to 2
    r = _make(client, acme, auth, tier=3, employee_ids=[bob, ann])
    assert r.status_code == 201, r.text
    run = r.json()
    assert set(run) == RUN_FIELDS
    assert (run["name"], run["tier"], run["vector"], run["status"], run["department"]) == \
        ("Spring check", 3, "credential_harvest", "draft", None)
    assert run["people"] == [                                     # by name
        {"employee_id": ann, "full_name": "Ann Lee", "department": "Finance", "effective_tier": 3},
        {"employee_id": bob, "full_name": "Bob Ray", "department": "Sales", "effective_tier": 2}]
    assert all(set(p) == PERSON_FIELDS for p in run["people"])
    assert run["created_by"] == account["email"]
    assert datetime.fromisoformat(run["created_at"]).tzinfo is not None
    assert [run[k] for k in ("sent_at", "sent_by", "halted_at", "halted_by", "completed_at",
                             "completed_by", "drafting_since")] == [None] * 7
    assert (run["drafts"], run["kept"]) == ([], [])              # until R2
    with base.SessionLocal() as s:
        campaign = s.get(m.Campaign, run["id"])
        assert (campaign.tenant_id, campaign.name, campaign.tier, campaign.attack_vector, campaign.status,
                campaign.external_ref) == (acme, "Spring check", 3, m.AttackVector.credential_harvest,
                                           m.CampaignStatus.draft, None)
        row = s.get(m.SimRun, run["id"])
        assert (row.tenant_id, row.department, row.created_by, row.sent_at, row.drafting_since) == \
            (acme, None, account["email"], None, None)
        assert row.created_at == campaign.created_at == datetime.fromisoformat(run["created_at"])
    targets = _targets(run["id"])
    assert {k: v[:2] for k, v in targets.items()} == {ann: ("credential_harvest", 3),
                                                       bob: ("credential_harvest", 2)}
    assert {v[3] for v in targets.values()} == {acme}


def test_a_department_run_takes_the_departments_active_people_only(client, acme, operator):
    ann = person(acme, "Ann Lee")
    cat = person(acme, "Cat Moss")
    person(acme, "Dan Left", active=False)                       # left: not in the run (N3113)
    person(acme, "Eve Sales", department="Sales")
    r = _make(client, acme, operator[0], department="Finance")
    assert r.status_code == 201, r.text
    assert r.json()["department"] == "Finance"
    assert [p["employee_id"] for p in r.json()["people"]] == [ann, cat]
    with base.SessionLocal() as s:
        assert s.get(m.SimRun, r.json()["id"]).department == "Finance"
    assert set(_targets(r.json()["id"])) == {ann, cat}


@pytest.mark.parametrize("tier, with_manager, without_manager", [(1, 1, 1), (2, 2, 2), (3, 3, 2)])
def test_each_target_carries_the_runs_tier_through_the_tier_3_fallback(client, acme, operator, tier,
                                                                       with_manager, without_manager):
    ann = person(acme, manager_email="boss@acme.example")
    bob = person(acme)
    r = _make(client, acme, operator[0], tier=tier, employee_ids=[ann, bob])
    assert r.status_code == 201, r.text
    want = {ann: with_manager, bob: without_manager}
    assert {k: v[1] for k, v in _targets(r.json()["id"]).items()} == want
    assert {p["employee_id"]: p["effective_tier"] for p in r.json()["people"]} == want


@pytest.mark.parametrize("vector", ["credential_harvest", "link_only"])
def test_a_run_takes_credential_harvest_or_link_only(client, acme, operator, vector):
    ann = person(acme)
    r = _make(client, acme, operator[0], vector=vector, employee_ids=[ann])
    assert r.status_code == 201, r.text
    assert r.json()["vector"] == vector
    assert _targets(r.json()["id"])[ann][0] == vector
    with base.SessionLocal() as s:
        assert s.get(m.Campaign, r.json()["id"]).attack_vector == m.AttackVector(vector)


def test_each_person_gets_our_own_rid_of_22_characters_never_the_same_and_never_in_the_answer(
        client, acme, operator):
    """decision 20 (1): secrets.token_urlsafe(16), in gophish_rid - one per person, distinct within a run and
    from another run's of the same people; it is the traced link's ?rid=, so no answer of R1 carries it."""
    people = [person(acme) for _ in range(10)]
    first = _make(client, acme, operator[0], employee_ids=people)
    second = _make(client, acme, operator[0], employee_ids=people)
    assert first.status_code == second.status_code == 201
    rids = [v[2] for answer in (first, second) for v in _targets(answer.json()["id"]).values()]
    assert len(rids) == 20 and all(RID.fullmatch(rid) for rid in rids)
    assert len(set(rids)) == 20
    for answer in (first, second):
        assert not any(rid in answer.text for rid in rids)


def test_the_create_writes_one_audit_row_naming_the_run_and_its_people_by_id(client, acme, operator):
    auth, account = operator
    ann, bob = person(acme), person(acme)
    r = _make(client, acme, auth, tier=1, vector="link_only", employee_ids=[bob, ann])
    assert r.status_code == 201, r.text
    assert _audit_rows() == [(acme, account["email"], {
        "run": r.json()["id"], "name": "Spring check", "tier": 1, "vector": "link_only", "department": None,
        "people": sorted([ann, bob])})]


def test_the_name_is_kept_without_the_spaces_around_it(client, acme, operator):
    r = _make(client, acme, operator[0], name="  Spring  ", employee_ids=[person(acme)])
    assert r.status_code == 201, r.text
    assert r.json()["name"] == "Spring"


# --- the organisation: ticked, with a profile -----------------------------------------------------------
def test_an_organisation_the_super_admin_did_not_tick_is_refused(client, acme):
    """Another organisation's tick is not this one's."""
    other = organisation("Bolt", ticked=False)
    auth, _ = signed_in(other, "operator")
    r = _make(client, other, auth, employee_ids=[person(other)])
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.NOT_TICKED})
    assert made() == NOTHING


def test_an_organisation_without_a_company_profile_is_refused_with_its_own_sentence(client, acme):
    """decision 39 (1): no editor - an organisation without a profile cannot draft. Another organisation's
    profile is not this one's."""
    other = organisation("Bolt", profile=False)
    auth, _ = signed_in(other, "operator")
    r = _make(client, other, auth, employee_ids=[person(other)])
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.NO_PROFILE})
    assert sim_runs.NO_PROFILE != sim_runs.NOT_TICKED
    assert made() == NOTHING


# --- the people: the organisation's own, active, on a reserved domain -----------------------------------
def test_another_organisations_person_is_refused_naming_nothing_of_it(client, acme, operator):
    other = organisation("Bolt")
    theirs = person(other, "Zed Quill", email="zed.quill@bolt.example")
    ours = person(acme)
    answers = [_make(client, acme, operator[0], employee_ids=ids)
               for ids in ([theirs], [ours, theirs], ["no-such-person-id"])]
    assert [a.status_code for a in answers] == [422, 422, 422]
    assert answers[0].json() == answers[1].json() == answers[2].json() == {"detail": sim_runs.NOT_OURS}
    for word in ("Zed", "Quill", "bolt", "Bolt", theirs):
        assert word not in answers[0].text
    assert made() == NOTHING


def test_a_person_who_left_is_refused_by_name(client, acme, operator):
    gone = person(acme, "Dan Left", active=False)
    r = _make(client, acme, operator[0], employee_ids=[person(acme), gone])
    assert r.status_code == 422
    assert "Dan Left" in r.json()["detail"]
    assert made() == NOTHING


@pytest.mark.parametrize("email", [
    "ann@acme.com",                     # a real domain
    "ann@acme.example.com",             # a reserved name inside it, not at its end
    "ann@acme.contest",                 # ends with "test", not ".test"
    "ann@example",                      # the bare word, no dot before it
    "ann@real.com@acme.example",        # a second "@": refused, whatever follows the last one
    "acme.example",                     # no "@" at all
    "@acme.example",                    # nothing before the "@"
])
def test_an_address_off_the_reserved_domains_refuses_the_run(client, acme, operator, email):
    off = person(acme, "Ann Off", email=email)
    r = _make(client, acme, operator[0], employee_ids=[person(acme), off])
    assert r.status_code == 422, r.text
    assert "Ann Off" in r.json()["detail"]
    assert made() == NOTHING


@pytest.mark.parametrize("email", ["ann@acme.example", "ann@acme.test", "ann@acme.invalid",
                                   "ann@acme.localhost",
                                   "Ann.Lee@Mail.ACME.Example"])    # its domain lower-cased first
def test_an_address_on_a_reserved_domain_is_taken(client, acme, operator, email):
    r = _make(client, acme, operator[0], employee_ids=[person(acme, email=email)])
    assert r.status_code == 201, r.text


def test_a_department_with_one_address_off_the_reserved_domains_is_refused(client, acme, operator):
    person(acme)
    person(acme, "Ann Off", email="ann@acme.com")
    r = _make(client, acme, operator[0], department="Finance")
    assert r.status_code == 422
    assert "Ann Off" in r.json()["detail"]
    assert made() == NOTHING


# --- how many: 1 to min(the saved cap, 10) --------------------------------------------------------------
def test_ten_people_are_taken_and_eleven_refused(client, acme, operator):
    people = [person(acme) for _ in range(11)]
    r = _make(client, acme, operator[0], employee_ids=people)
    assert r.status_code == 422
    assert "10" in r.json()["detail"] and "11" in r.json()["detail"]
    assert made() == NOTHING
    assert _make(client, acme, operator[0], employee_ids=people[:10]).status_code == 201


def test_the_saved_cap_below_ten_is_the_limit(client, acme, operator):
    per_run_cap(3)
    people = [person(acme) for _ in range(4)]
    r = _make(client, acme, operator[0], employee_ids=people)
    assert r.status_code == 422
    assert "3" in r.json()["detail"] and "4" in r.json()["detail"]
    assert made() == NOTHING
    assert _make(client, acme, operator[0], employee_ids=people[:3]).status_code == 201


def test_a_saved_cap_above_ten_still_stops_at_ten(client, acme, operator):
    per_run_cap(50)
    r = _make(client, acme, operator[0], employee_ids=[person(acme) for _ in range(11)])
    assert r.status_code == 422
    assert made() == NOTHING


def test_a_larger_department_is_refused_with_its_size(client, acme, operator):
    for _ in range(11):
        person(acme)
    person(acme, active=False)                                   # who left is not counted
    r = _make(client, acme, operator[0], department="Finance")
    assert r.status_code == 422
    assert "11" in r.json()["detail"] and "10" in r.json()["detail"]
    assert made() == NOTHING


def test_a_department_of_ten_is_taken(client, acme, operator):
    for _ in range(10):
        person(acme)
    r = _make(client, acme, operator[0], department="Finance")
    assert r.status_code == 201, r.text
    assert len(r.json()["people"]) == 10


def test_a_department_with_no_active_person_is_refused(client, acme, operator):
    person(acme, active=False)
    person(organisation("Bolt"))                     # another organisation's Finance is not this one's
    for department in ("Finance", "Nowhere"):
        r = _make(client, acme, operator[0], department=department)
        assert (r.status_code, r.json()) == (422, {"detail": sim_runs.DEPARTMENT_EMPTY})
    assert made() == NOTHING


# --- the vector and the body ----------------------------------------------------------------------------
@pytest.mark.parametrize("vector", ["attachment_download", "chatbot", "mixed", "phone_call"])
def test_every_other_vector_is_refused(client, acme, operator, vector):
    r = _make(client, acme, operator[0], vector=vector, employee_ids=[person(acme)])
    assert r.status_code == 422
    assert made() == NOTHING


def test_one_person_picked_twice_is_refused_as_such(client, acme, operator):
    ann = person(acme)
    r = _make(client, acme, operator[0], employee_ids=[ann, ann])
    assert r.status_code == 422
    assert [e["loc"][-1] for e in r.json()["detail"]] == ["employee_ids"]
    assert "once" in r.json()["detail"][0]["msg"]
    assert made() == NOTHING


@pytest.mark.parametrize("change", [
    {"department": "Finance"},                              # both audiences (Ann picked too)
    {"employee_ids": None},                                 # neither
    {"employee_ids": []},                                   # nobody
    {"employee_ids": None, "department": ""},
    {"tier": 0}, {"tier": 4}, {"tier": "2"}, {"tier": True}, {"tier": 2.5},
    {"name": ""}, {"name": "   "}, {"name": "n" * 201},
])
def test_a_body_of_the_wrong_shape_is_refused_by_its_schema(client, acme, operator, change):
    """FastAPI's own 422 (a list, never echoing what was sent) - each of them, before any guard of the
    route: the body is otherwise a good one, picking Ann, a real person of the organisation (None: a field
    left out)."""
    ann = person(acme)
    body = _body(employee_ids=[ann])
    for field, value in change.items():
        if value is None:
            body.pop(field)
        else:
            body[field] = value
    r = client.post(runs_path(acme), headers=operator[0], json=body)
    assert r.status_code == 422, (change, r.text)
    assert isinstance(r.json()["detail"], list), r.text
    assert made() == NOTHING


# --- who may --------------------------------------------------------------------------------------------
@pytest.mark.parametrize("role", ["org_admin", "operator", "super_admin"])
def test_the_managers_may_make_a_run(client, acme, role):
    auth, account = signed_in(None if role == "super_admin" else acme, role)
    r = _make(client, acme, auth, employee_ids=[person(acme)])
    assert r.status_code == 201, r.text
    assert r.json()["created_by"] == account["email"]


def test_a_department_viewer_is_refused(client, acme):
    auth, _ = signed_in(acme, "dept_viewer")
    r = _make(client, acme, auth, employee_ids=[person(acme)])
    assert r.status_code == 403
    assert made() == NOTHING


def test_signed_out_is_refused(client, acme):
    r = client.post(runs_path(acme), json=_body(employee_ids=[person(acme)]))
    assert r.status_code == 401
    assert made() == NOTHING


def test_another_organisations_manager_is_refused(client, acme):
    auth, _ = signed_in(organisation("Bolt"), "org_admin")
    r = _make(client, acme, auth, employee_ids=[person(acme)])
    assert r.status_code == 403
    assert made() == NOTHING


def test_an_organisation_that_does_not_exist_is_not_found(client, fresh_db):
    auth, _ = signed_in(None, "super_admin")
    r = _make(client, "no-such-organisation", auth, employee_ids=["x"])
    assert (r.status_code, r.json()) == (404, {"detail": "tenant not found"})     # the route's own check
    assert made() == NOTHING


def test_by_cookie_the_create_needs_the_sessions_csrf_value(client, acme):
    account = make_user(acme, "operator")
    browser = TestClient(app)
    sign_in(browser, account["email"], account["password"])
    body = _body(employee_ids=[person(acme)])
    assert browser.post(runs_path(acme), json=body).status_code == 403
    assert made() == NOTHING
    r = browser.post(runs_path(acme), json=body, headers={"X-CSRF-Token": browser.cookies["pa_csrf"]})
    assert r.status_code == 201, r.text
