"""Phase 9c, K4 (PLAN_PHASE9C_BUILD.md 5.3; decision 45 (1), N3105, N3106, SR-11, CP-06): PUT
/api/v1/ai-provider - one save of the AI provider's form: the model, the three caps, the organisations
allowed and, optionally, a new key.

* The super administrator only (every other role 403, no session 401), by cookie with the session's CSRF
  value, as every console write.
* The model and the caps are saved with the two-step session alone - no code - and each change is on the
  record (`ai_model_changed`, `ai_caps_changed`, with the old and new values; CP-06). A save that changes
  nothing writes nothing. A code sent with such a save is neither checked nor used (N3163).
* A new key, or a change of the organisations ticked, needs the code the super administrator's authenticator
  shows now (two_step.step_up, as Sign-in countries' save): missing - refused, nothing counted; wrong or used
  already - refused as a wrong code, counted on the account and on the record (`step_up_refused`); nothing
  saved either way. Right: saved, and on the record - `ai_organisations_changed` with the ids,
  `ai_key_set` with whether a key was replaced, never the key.
* The bounds (N3106): people per run 1-10, drafts a day 1-200, US cents a day 200-2000 (whole numbers only;
  the floor raised from 10 by K-f-2, N3371: one draft's worst case is about $0.92-$1.10, so a lower cap
  refused every draft for ever);
  the model one of the two offered; each organisation one that exists, listed once.
* The key: write-only - kept encrypted, never sent back (its pieces in no answer); blank keeps the one there
  is. Accepted only in an API key's form - `sk-ant-api`, two digits, `-`, or `sk-ant-usr-` (the Console's API
  key linked to a user account, seen 20 Dec 2026 - K-h, N3450), then 80-300 characters of [A-Za-z0-9_-]
  (SR-11); another `sk-ant-` kind (admin, oat, ort, sid, ...) refused with the plan's sentence, anything
  else - a value of an API key's kind out of its form among them - malformed with its own, a key with a space
  or a control character with its own - never quoting the value. Refused while this server's ENCRYPTION_KEY
  is a published value (an old key that is one does not stop it: the new key is encrypted with
  ENCRYPTION_KEY).
* Every refusal of the body comes before the code: the code is not used, and the same code then works.
* A key that cannot be read with this server's ENCRYPTION_KEY never stops a save: the model, the caps and the
  ticks are saved beside it, and a new key replaces it - nothing reads the old one.

Every key is a made-up value of the right form built in the test, never a real one.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import crypto
from app.ai import breaker
from app.config import settings
from app.main import app
from app.tests import ai_provider_cases as cases
from app.tests.accounts import code_for, sign_in
from app.tests.ai_provider_cases import (
    CAPS,
    NOW,
    OPUS,
    OPUS_56,
    SONNET,
    SONNET_56,
    URL,
    Console,
    audit,
    holds_any,
    made_up_key,
    misses,
    raw_key,
    saved_row,
    stored_key,
    ticks,
    under_another_key,
)

own_key, clock, install = cases.own_key, cases.clock, cases.install        # the shared fixtures

CODE_NEEDED = ("A new key, or a change of the organisations allowed, needs the code your authenticator app "
               "shows now. Nothing was saved.")
NOT_AN_API_KEY = "This is not an API key - create one under API keys in the Console. Nothing was saved."
MALFORMED = ("This is not a Claude API key: one starts with sk-ant-api and two digits and a dash, or with "
             "sk-ant-usr-, then 80 to 300 letters, digits, dashes or underscores. Copy it again from the "
             "Console. Nothing was saved.")
SPACES = ("A Claude API key holds no spaces, line breaks or other invisible characters - copy it again from "
          "the Console. Nothing was saved.")
PUBLISHED = ("This server's ENCRYPTION_KEY is a value published with PhishAwareness, so anyone with a copy "
             "of its database could read a key saved now. Give this install its own keys "
             "(backend/scripts/make_local_secrets.py - Start-PhishAwareness.bat runs it) and start it again, "
             "then save the key. Nothing was saved.")
NOT_AN_ORGANISATION = "An organisation in the list does not exist. Nothing was saved."
WRONG_CODE = "That code is not right. Type the code your authenticator app shows now."
SAVED = ("ai_model_changed", "ai_caps_changed", "ai_organisations_changed", "ai_key_set")


def _saved() -> list[tuple]:
    """The record of saves (tenant_id, actor, action, detail), by action."""
    return sorted(audit(*SAVED), key=lambda row: row[2])


def _form() -> tuple:
    """The form as stored now: (model, caps, updated_by) - None when there is no row."""
    import app.db.base as base
    from app.db import models as m
    with base.SessionLocal() as s:
        row = s.get(m.AIProvider, m.AI_PROVIDER_ROW)
        return None if row is None else (row.model, {k: getattr(row, k) for k in CAPS}, row.updated_by)


def _refused_with(r, status: int, detail: str) -> None:
    assert (r.status_code, r.json()) == (status, {"detail": detail}), r.text


# --- who may save ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("who", ["boss", "op", "viewer"])
def test_every_role_but_the_super_administrator_is_refused(install, who):
    r = Console(install[who]).put(model=OPUS)
    assert r.status_code == 403 and set(r.json()) == {"detail"}, r.text
    assert _form() is None and _saved() == []


def test_a_request_with_no_session_is_refused_as_signed_out(install):
    r = TestClient(app).put(URL, json={"model": OPUS, **CAPS, "tenant_ids": []})
    assert (r.status_code, r.json()["code"]) == (401, "signed_out")
    assert _form() is None


def test_by_cookie_a_save_needs_the_sessions_csrf_value(install):
    browser = TestClient(app)
    sign_in(browser, install["root"]["email"], install["root"]["password"])
    body = {"model": OPUS, **CAPS, "tenant_ids": []}
    r = browser.put(URL, json=body)
    assert r.status_code == 403 and "csrf" in r.json()["detail"].lower()
    assert _form() is None
    r = browser.put(URL, json=body, headers={"X-CSRF-Token": browser.cookies["pa_csrf"]})
    assert r.status_code == 200, r.text
    assert _form()[0] == OPUS


# --- the model and the caps: the session alone, each change on the record ----------------------------------
def test_the_model_alone_is_saved_without_a_code_and_recorded(install):
    root = Console(install["root"])
    r = root.put(model=OPUS)
    assert r.status_code == 200, r.text
    assert r.json()["model"] == OPUS and r.json()["updated_by"] == install["root"]["email"]
    assert _form() == (OPUS, CAPS, install["root"]["email"])
    assert _saved() == [(None, install["root"]["email"], "ai_model_changed", {"old": SONNET, "new": OPUS})]
    assert misses(install["root"]) == 0


def test_the_caps_alone_are_saved_without_a_code_and_recorded(install):
    new = {"per_run_cap": 4, "daily_draft_cap": 12, "daily_cost_cap_cents": 250}
    r = Console(install["root"]).put(**new)
    assert r.status_code == 200, r.text
    assert {k: r.json()[k] for k in CAPS} == new
    assert _form() == (SONNET, new, install["root"]["email"])
    assert _saved() == [(None, install["root"]["email"], "ai_caps_changed", {"old": CAPS, "new": new})]


def test_the_model_and_the_caps_together_are_two_records(install, clock):
    saved_row(model=OPUS, per_run_cap=3, updated_by="earlier@install.test")
    r = Console(install["root2"]).put(model=SONNET, per_run_cap=8)
    assert r.status_code == 200, r.text
    who = install["root2"]["email"]
    assert _saved() == [
        (None, who, "ai_caps_changed",
         {"old": {**CAPS, "per_run_cap": 3}, "new": {**CAPS, "per_run_cap": 8}}),
        (None, who, "ai_model_changed", {"old": OPUS, "new": SONNET})]
    j = r.json()
    from datetime import datetime
    assert (datetime.fromisoformat(j["updated_at"]), j["updated_by"]) == (NOW, who)


def test_a_save_that_changes_nothing_writes_nothing(install):
    root = Console(install["root"])
    assert root.put().status_code == 200                       # the defaults, as they stand: no row is made
    assert _form() is None
    saved_row(model=OPUS, updated_by="earlier@install.test")
    assert root.put(model=OPUS).status_code == 200
    assert _form() == (OPUS, CAPS, "earlier@install.test") and _saved() == []


@pytest.mark.parametrize("code", ["right", "wrong"])
def test_a_code_sent_with_a_save_that_needs_none_is_not_used(install, code):
    root = Console(install["root"])
    typed = root.code() if code == "right" else "000000"
    assert root.put(model=OPUS, code=typed).status_code == 200
    assert misses(install["root"]) == 0 and audit("step_up_refused") == []
    if code == "right":                                         # still unused: it ticks an organisation now
        assert root.put(model=OPUS, tenant_ids=[install["tid"]], code=typed).status_code == 200


# --- the bounds (N3106; the dollar cap's floor $2.00 - K-f-2, N3371) ------------------------------------
@pytest.mark.parametrize(("cap", "value"), [
    ("per_run_cap", 1), ("per_run_cap", 10), ("daily_draft_cap", 1), ("daily_draft_cap", 200),
    ("daily_cost_cap_cents", 200), ("daily_cost_cap_cents", 2000)])
def test_each_cap_is_saved_at_its_edges(install, cap, value):
    r = Console(install["root"]).put(**{cap: value})
    assert r.status_code == 200 and r.json()[cap] == value, r.text


@pytest.mark.parametrize(("cap", "value"), [
    ("per_run_cap", 0), ("per_run_cap", 11), ("daily_draft_cap", 0), ("daily_draft_cap", 201),
    ("daily_cost_cap_cents", 199), ("daily_cost_cap_cents", 10), ("daily_cost_cap_cents", 2001),
    ("per_run_cap", -1),
    ("per_run_cap", "5"), ("daily_draft_cap", 5.5), ("daily_cost_cap_cents", True), ("per_run_cap", None)])
def test_a_cap_out_of_its_bounds_or_not_a_whole_number_is_refused(install, cap, value):
    r = Console(install["root"]).put(**{cap: value})
    assert r.status_code == 422, r.text
    assert [e["loc"][-1] for e in r.json()["detail"]] == [cap]
    assert _form() is None and _saved() == []


@pytest.mark.parametrize("model", [SONNET, OPUS, SONNET_56, OPUS_56])
def test_each_model_offered_is_saved(install, model):
    saved_row(model=OPUS if model == SONNET else SONNET)
    assert Console(install["root"]).put(model=model).json()["model"] == model


@pytest.mark.parametrize("model", ["claude-haiku-5-5", "claude-opus-4-8", "", "CLAUDE-SONNET-5-5",
                                   "claude-sonnet-5-6-20261221", "claude-fable-5-2"])
def test_a_model_not_offered_is_refused(install, model):
    r = Console(install["root"]).put(model=model)
    assert r.status_code == 422 and [e["loc"][-1] for e in r.json()["detail"]] == ["model"], r.text
    assert _form() is None


# --- the organisations allowed: a code ----------------------------------------------------------------------
def test_ticking_an_organisation_needs_a_code_and_is_recorded(install):
    root = Console(install["root"])
    r = root.put(tenant_ids=[install["tid"], install["other"]], code=root.code())
    assert r.status_code == 200, r.text
    assert r.json()["ticked"] == [{"id": install["tid"], "name": "Northwind"},
                                  {"id": install["other"], "name": "Southwind"}]
    who = install["root"]["email"]
    assert ticks() == sorted([(install["tid"], who), (install["other"], who)])
    assert _saved() == [(None, who, "ai_organisations_changed",
                         {"old": [], "new": sorted([install["tid"], install["other"]])})]
    assert _form() == (SONNET, CAPS, who)                       # the form's row says who saved it


def test_unticking_needs_a_code_too_and_keeps_the_others_ticks(install):
    root, root2 = Console(install["root"]), Console(install["root2"])
    assert root.put(tenant_ids=[install["tid"], install["other"]], code=root.code()).status_code == 200
    _refused_with(root2.put(tenant_ids=[install["other"]]), 422, CODE_NEEDED)
    r = root2.put(tenant_ids=[install["other"]], code=root2.code())
    assert r.status_code == 200, r.text
    assert ticks() == [(install["other"], install["root"]["email"])]       # kept as it was ticked
    assert audit("ai_organisations_changed")[-1][1:] == (
        install["root2"]["email"], "ai_organisations_changed",
        {"old": sorted([install["tid"], install["other"]]), "new": [install["other"]]})


def test_the_same_ticks_again_need_no_code(install):
    root = Console(install["root"])
    assert root.put(tenant_ids=[install["tid"]], code=root.code()).status_code == 200
    r = root.put(tenant_ids=[install["tid"]], model=OPUS)
    assert r.status_code == 200, r.text
    assert len(audit("ai_organisations_changed")) == 1


@pytest.mark.parametrize("change", ["key", "ticks", "both"])
def test_without_its_code_a_coded_save_is_refused_and_nothing_counted(install, change):
    root = Console(install["root"])
    key = made_up_key()
    body = {"key": key} if change == "key" else {"tenant_ids": [install["tid"]]} if change == "ticks" else {
        "key": key, "tenant_ids": [install["tid"]]}
    for code in (None, ""):
        r = root.put(model=OPUS, **body, **({} if code is None else {"code": code}))
        _refused_with(r, 422, CODE_NEEDED)
        assert holds_any(r.text, key) == []
    assert _form() is None and ticks() == [] and _saved() == []
    assert misses(install["root"]) == 0 and audit("step_up_refused") == []


@pytest.mark.parametrize("change", ["key", "ticks", "both"])
def test_a_wrong_code_saves_nothing_and_counts_on_the_savers_account(install, change):
    root = Console(install["root"])
    key = made_up_key()
    body = {"key": key} if change == "key" else {"tenant_ids": [install["tid"]]} if change == "ticks" else {
        "key": key, "tenant_ids": [install["tid"]]}
    r = root.put(model=OPUS, code="000000", **body)
    assert (r.status_code, r.json()) == (403, {"detail": WRONG_CODE, "code": "wrong_code"}), r.text
    assert holds_any(r.text, key) == []
    assert _form() is None and ticks() == [] and _saved() == []
    assert misses(install["root"]) == 1
    changes = {"key": ["key"], "ticks": ["organisations"], "both": ["key", "organisations"]}[change]
    assert audit("step_up_refused") == [(None, install["root"]["email"], "step_up_refused",
                                         {"at": "ai_provider", "changes": changes})]


@pytest.mark.parametrize("change", ["key", "ticks"])
def test_a_code_works_once(install, change):
    root = Console(install["root"])
    code = root.code()
    first = {"key": made_up_key()} if change == "key" else {"tenant_ids": [install["tid"]]}
    again = {"key": made_up_key()} if change == "key" else {"tenant_ids": []}
    assert root.put(code=code, **first).status_code == 200
    r = root.put(code=code, **again)
    assert (r.status_code, r.json()["code"]) == (403, "wrong_code"), r.text
    if change == "key":
        assert stored_key() == first["key"]
    else:
        assert [tid for tid, _ in ticks()] == [install["tid"]]


@pytest.mark.parametrize("ids", [["no-such-organisation"], ["TENANT", "no-such-organisation"]])
def test_an_organisation_that_does_not_exist_is_refused_before_the_code(install, ids):
    root = Console(install["root"])
    code = root.code()
    ids = [install["tid"] if i == "TENANT" else i for i in ids]
    _refused_with(root.put(tenant_ids=ids, code=code), 422, NOT_AN_ORGANISATION)
    assert ticks() == [] and _form() is None
    assert root.put(tenant_ids=[install["tid"]], code=code).status_code == 200      # the code was not used


def test_an_organisation_whose_secrets_cannot_be_read_is_ticked_and_unticked_all_the_same(install):
    """The organisations are checked and written by their ids alone: loading a Tenant row decrypts its six
    secrets, and one saved under another ENCRYPTION_KEY would fail the save (N2984)."""
    from app.tests.test_requests_secret_it_cannot_read import _under_another_key
    _under_another_key(install["tid"], ["webhook_secret", "portal_service_token"])     # its row cannot load
    root = Console(install["root"])
    r = root.put(tenant_ids=[install["tid"], install["other"]], code=root.code())
    assert r.status_code == 200, r.text
    assert [t["name"] for t in r.json()["ticked"]] == ["Northwind", "Southwind"]
    r = root.put(tenant_ids=[install["other"]], code=root.code())
    assert r.status_code == 200, r.text
    assert [tid for tid, _ in ticks()] == [install["other"]]


def test_an_organisation_listed_twice_is_refused(install):
    root = Console(install["root"])
    r = root.put(tenant_ids=[install["tid"], install["tid"]], code=root.code())
    assert r.status_code == 422 and [e["loc"][-1] for e in r.json()["detail"]] == ["tenant_ids"], r.text
    assert ticks() == []


# --- the key -----------------------------------------------------------------------------------------------
def test_a_new_key_is_saved_encrypted_never_sent_back_and_recorded(install, clock):
    root = Console(install["root"])
    key = made_up_key()
    r = root.put(key=key, code=root.code())
    assert r.status_code == 200, r.text
    j = r.json()
    assert holds_any(r.text, key) == []
    from datetime import datetime
    assert (j["key_set"], datetime.fromisoformat(j["key_set_at"]), j["key_set_by"]) == (
        True, NOW, install["root"]["email"])
    assert stored_key() == key                                  # the client factory's read (K5)
    assert crypto.looks_encrypted(raw_key()) and key not in raw_key()
    assert _saved() == [(None, install["root"]["email"], "ai_key_set", {"replaced": False})]
    second = made_up_key()
    assert root.put(key=second, code=root.code()).status_code == 200
    assert stored_key() == second
    assert audit("ai_key_set")[-1][3] == {"replaced": True}


@pytest.mark.parametrize("blank", [None, ""], ids=["null", "empty"])
def test_a_blank_key_keeps_the_key_there_is_and_needs_no_code(install, blank):
    root = Console(install["root"])
    key = made_up_key()
    assert root.put(key=key, code=root.code()).status_code == 200
    r = root.put(key=blank, model=OPUS)
    assert r.status_code == 200 and r.json()["key_set"] is True, r.text
    assert stored_key() == key and len(audit("ai_key_set")) == 1


def test_a_key_and_ticks_in_one_save_take_one_code(install):
    root = Console(install["root"])
    key = made_up_key()
    r = root.put(key=key, tenant_ids=[install["tid"]], per_run_cap=5, code=root.code())
    assert r.status_code == 200, r.text
    assert [row[2] for row in _saved()] == ["ai_caps_changed", "ai_key_set", "ai_organisations_changed"]
    assert stored_key() == key and [tid for tid, _ in ticks()] == [install["tid"]]


API_KINDS = [pytest.param("api03", id="the API key"), pytest.param("api01", id="the API key of 01"),
             pytest.param("usr", id="the user-linked API key")]


@pytest.mark.parametrize("kind", API_KINDS)
@pytest.mark.parametrize("length", [80, 300])
def test_each_api_keys_form_is_accepted_at_its_edges(install, length, kind):
    """`sk-ant-api` and two digits, or `sk-ant-usr` (K-h, N3450): each with 80 and 300 characters after it."""
    root = Console(install["root"])
    key = made_up_key(length, kind=kind)
    assert root.put(key=key, code=root.code()).status_code == 200
    assert stored_key() == key


def test_the_consoles_user_linked_key_is_saved_dashes_and_underscores_inside_it(install):
    """K-h: the Console's API key linked to a user account (20 Dec 2026) - `sk-ant-usr-` and about 95
    characters, dashes and underscores among them (a made-up body here, never a real key) - saved, on the
    record, never sent back."""
    root = Console(install["root"])
    key = "sk-ant-usr-" + "Ab1_-" * 19                     # 95 characters after its kind
    r = root.put(key=key, code=root.code())
    assert r.status_code == 200 and r.json()["key_set"] is True
    assert holds_any(r.text, key) == []
    assert stored_key() == key and crypto.looks_encrypted(raw_key()) and key not in raw_key()
    assert _saved() == [(None, install["root"]["email"], "ai_key_set", {"replaced": False})]


def _not_api_keys() -> list:
    return [pytest.param(kind, id=kind) for kind in ("admin01", "oat01", "ort01", "sid01", "xyz99", "apx03",
                                                     "us", "usx01", "user", "USR", "API03", "adminusr")]


@pytest.mark.parametrize("kind", _not_api_keys())
def test_another_kind_of_anthropic_key_is_refused_with_the_plans_sentence(install, kind):
    root = Console(install["root"])
    code = root.code()
    key = made_up_key(kind=kind)
    r = root.put(key=key, code=code)
    _refused_with(r, 422, NOT_AN_API_KEY)
    assert holds_any(r.text, key) == [] and stored_key() is None and _saved() == []
    assert root.put(key=made_up_key(), code=code).status_code == 200           # the code was not used


def _malformed() -> list:
    # a body that never starts with a dash: "sk-ant-api03" + body would otherwise be a key of the form
    # (token_urlsafe's alphabet holds "-": one collection in 64 - K-h's find)
    body = "K" + made_up_key().split("-", 3)[3][1:]
    good = f"sk-ant-api03-{body}"
    return [pytest.param(value, id=name) for name, value in [
        ("79 characters", made_up_key(79)), ("301 characters", made_up_key(301)),
        ("one digit", f"sk-ant-api3-{body}"), ("three digits", f"sk-ant-api033-{body}"),
        ("no digits", f"sk-ant-api-{body}"),
        ("no dash after the digits", f"sk-ant-api03{body}"), ("letters for digits", f"sk-ant-apiAB-{body}"),
        # the user-linked form (K-h, N3450): a value of its kind out of its form says how a key looks
        ("a user-linked key of 79 characters", made_up_key(79, kind="usr")),
        ("a user-linked key of 301 characters", made_up_key(301, kind="usr")),
        ("a user-linked key with two digits", f"sk-ant-usr01-{body}"),
        ("no dash after usr", f"sk-ant-usr{body}"),
        ("a user-linked key with a plus", f"sk-ant-usr-{body[:-1]}+"),
        ("a user-linked key with a full stop", f"sk-ant-usr-{body[:40]}.{body[41:]}"),
        ("a plus", f"sk-ant-api03-{body[:-1]}+"), ("an equals sign", f"sk-ant-api03-{body[:-1]}="),
        ("a full stop", f"sk-ant-api03-{body[:40]}.{body[41:]}"),
        ("a letter with an accent", f"{good[:-1]}\u00e9"),
        ("a fullwidth letter", f"{good[:-1]}\uff21"), ("an Arabic digit", f"sk-ant-api\u0660\u0663-{body}"),
        ("the prefix in capitals", good.upper()), ("no prefix", body), ("another vendor's", f"sk-{body}"),
        ("the kind only", "sk-ant-api03-"), ("a word", "my-claude-key")]]


@pytest.mark.parametrize("value", _malformed())
def test_a_malformed_key_is_refused_with_its_own_message_never_quoting_it(install, value):
    root = Console(install["root"])
    code = root.code()
    r = root.put(key=value, code=code)
    _refused_with(r, 422, MALFORMED)
    assert value not in r.text and value[-8:] not in r.text
    assert stored_key() is None and _saved() == []
    assert root.put(key=made_up_key(), code=code).status_code == 200           # the code was not used


def _with_spaces() -> list:
    good = made_up_key()
    return [pytest.param(value, id=name) for name, value in [
        ("a line break after it", f"{good}\n"), ("a space before it", f" {good}"),
        ("a tab inside", f"{good[:30]}\t{good[30:]}"),
        ("a carriage return", f"{good}\r"), ("a NUL", f"{good[:50]}\x00{good[50:]}"),
        ("a no-break space", f"{good}\u00a0"), ("a zero-width space", f"{good[:20]}\u200b{good[20:]}"),
        ("a right-to-left mark", f"\u200f{good}"), ("a line separator", f"{good}\u2028"),
        ("Bearer in front", f"Bearer {good}"),
        ("a user-linked key with a line break after it", f"{made_up_key(kind='usr')}\n"),
        ("an OAuth token with a space", f" {made_up_key(kind='oat01')}")]]


@pytest.mark.parametrize("value", _with_spaces())
def test_a_key_with_spaces_or_control_characters_is_refused(install, value):
    root = Console(install["root"])
    code = root.code()
    r = root.put(key=value, code=code)
    _refused_with(r, 422, SPACES)
    assert value.strip() not in r.text and value.strip()[-8:] not in r.text
    assert stored_key() is None
    assert root.put(key=made_up_key(), code=code).status_code == 200           # the code was not used


def test_a_key_that_is_not_text_is_refused(install):
    root = Console(install["root"])
    r = root.put(key=12345, code=root.code())
    assert r.status_code == 422 and [e["loc"][-1] for e in r.json()["detail"]] == ["key"], r.text


# --- a new key closes Claude's breaker (K-f-4, N3372) -------------------------------------------------------
def _breaker_opened() -> None:
    """Claude's breaker opened as three failed calls open it (a wrong key's three 401s)."""
    for _ in range(breaker.AFTER):
        breaker.failed(NOW)
    assert breaker.is_open(NOW)


def test_a_new_key_saved_closes_claudes_breaker(install):
    """K-f-4: the wrong key's three 401s opened the breaker; the corrected key's Test is not refused for five
    minutes by them - the save of a new key starts the breaker again."""
    _breaker_opened()
    root = Console(install["root"])
    assert root.get().json()["breaker_open"] is True
    r = root.put(key=made_up_key(), code=root.code())
    assert r.status_code == 200 and r.json()["breaker_open"] is False, r.text
    assert breaker.is_open(NOW) is False


def test_a_model_changed_closes_claudes_breaker(install):
    """K-g-3 (N3409): three 404s - a model the key's organisation is not offered - opened the breaker, and the
    model the administrator then saves was refused its Test for five minutes: a model change starts the
    breaker again, as a new key does (both are what a refusal by the API depends on)."""
    root = Console(install["root"])
    saved_row(api_key=made_up_key())
    _breaker_opened()
    r = root.put(model=OPUS)
    assert r.status_code == 200 and r.json()["breaker_open"] is False, r.text
    assert breaker.is_open(NOW) is False


@pytest.mark.parametrize("save", ["the same model", "caps", "ticks", "a blank key", "a wrong code",
                                  "a malformed key", "the key removed", "a model refused"])
def test_a_save_without_a_new_key_or_model_leaves_the_breaker_as_it_is(install, save):
    root = Console(install["root"])
    saved_row(api_key=made_up_key())
    _breaker_opened()
    r = {"the same model": lambda: root.put(model=SONNET),
         "caps": lambda: root.put(daily_draft_cap=20),
         "ticks": lambda: root.put(tenant_ids=[install["tid"]], code=root.code()),
         "a blank key": lambda: root.put(key=""),
         "a wrong code": lambda: root.put(key=made_up_key(), code="000000"),
         "a malformed key": lambda: root.put(key="sk-ant-api03-short", code=root.code()),
         "the key removed": lambda: root.remove(code=root.code()),
         "a model refused": lambda: root.put(model=OPUS, key=made_up_key(), code="000000")}[save]()
    assert r.status_code == (200 if save in ("the same model", "caps", "ticks", "a blank key",
                                             "the key removed")
                             else 403 if save in ("a wrong code", "a model refused") else 422), r.text
    assert breaker.is_open(NOW) is True


# --- a published ENCRYPTION_KEY ---------------------------------------------------------------------------
def test_no_key_is_saved_while_the_encryption_key_is_a_published_one(install, own_key, monkeypatch):
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", settings._DEV_ENCRYPTION_KEY)
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", own_key)     # the accounts' secrets still read
    assert "ENCRYPTION_KEY" in settings.published_keys()
    root = Console(install["root"])
    code = root.code()
    key = made_up_key()
    r = root.put(key=key, code=code)
    _refused_with(r, 409, PUBLISHED)
    assert holds_any(r.text, key) == [] and _form() is None and _saved() == []
    assert misses(install["root"]) == 0
    # the rest of the form saves as ever (no key in it)
    assert root.put(model=OPUS, tenant_ids=[install["tid"]], code=code).status_code == 200


def test_a_published_old_key_does_not_stop_a_save(install, monkeypatch):
    """A new key is encrypted with ENCRYPTION_KEY alone; ENCRYPTION_OLD_KEYS only reads older values."""
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", settings._DEV_ENCRYPTION_KEY)
    assert settings.published_keys() == ["ENCRYPTION_OLD_KEYS"]
    root = Console(install["root"])
    key = made_up_key()
    assert root.put(key=key, code=root.code()).status_code == 200
    assert stored_key() == key


# --- a key this server cannot read never stops a save -----------------------------------------------------
def test_with_a_key_it_cannot_read_the_form_saves_and_a_new_key_replaces_it(install):
    old = made_up_key()
    held = under_another_key(old)
    root = Console(install["root"])
    r = root.put(model=OPUS, per_run_cap=2, tenant_ids=[install["tid"]], code=root.code())
    assert r.status_code == 200, r.text
    assert (r.json()["key_set"], r.json()["model"], r.json()["per_run_cap"]) == (True, OPUS, 2)
    assert raw_key() == held                                    # left as it was: nothing read it
    new = made_up_key()
    r = root.put(model=OPUS, per_run_cap=2, tenant_ids=[install["tid"]], key=new, code=root.code())
    assert r.status_code == 200, r.text
    assert stored_key() == new and holds_any(r.text, old) == [] and holds_any(r.text, new) == []
    assert audit("ai_key_set")[-1][3] == {"replaced": True}


def test_the_code_is_checked_against_the_savers_own_authenticator(install):
    """Another super administrator's code is a wrong code for this one."""
    root = Console(install["root"])
    r = root.put(tenant_ids=[install["tid"]], code=code_for(install["root2"]["totp_secret"]))
    assert (r.status_code, r.json()["code"]) == (403, "wrong_code")
    assert ticks() == [] and misses(install["root"]) == 1


# --- the description ---------------------------------------------------------------------------------------
def test_the_save_is_described_with_its_refusals():
    spec = app.openapi()
    op = spec["paths"][URL]["put"]
    assert {"200", "401", "403", "409", "422", "429", "503"} <= set(op["responses"])
    body = op["requestBody"]["content"]["application/json"]["schema"]["$ref"].rsplit("/", 1)[1]
    props = spec["components"]["schemas"][body]["properties"]
    assert set(props) == {"model", "per_run_cap", "daily_draft_cap", "daily_cost_cap_cents", "tenant_ids",
                          "key", "code"}
    assert set(spec["components"]["schemas"][body]["required"]) == {
        "model", "per_run_cap", "daily_draft_cap", "daily_cost_cap_cents", "tenant_ids"}
    out = op["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
    status = spec["paths"][URL]["get"]["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
    assert out == status
