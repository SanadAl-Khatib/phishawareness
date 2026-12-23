"""Phase 9c, K4 (PLAN_PHASE9C_BUILD.md 5.3; decision 45 (1), N3105): POST /api/v1/ai-provider/key/remove - the
install's Claude key removed, with the super administrator's fresh authenticator code.

* The super administrator only (every other role 403, no session 401), by cookie with the session's CSRF
  value.
* The body is `{code}`: missing or empty - refused (FastAPI's own 422), nothing counted; wrong or used already
  - refused as a wrong code, counted on the account and on the record (`step_up_refused`, at
  "ai_provider_key_removal"); the key kept either way. With no key set: refused (409) before the code, the
  code unused.
* Removed: the column emptied (the client factory then finds no key), who set it and when gone, the form's
  saver the remover; on the record as `ai_key_removed` (tenant_id NULL); the answer is the status, key_set
  false. A key this server cannot read is removed like any - nothing reads it.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.tests import ai_provider_cases as cases
from app.tests.accounts import sign_in
from app.tests.ai_provider_cases import (
    REMOVE,
    Console,
    audit,
    holds_any,
    made_up_key,
    misses,
    raw_key,
    saved_row,
    stored_key,
    under_another_key,
)

own_key, clock, install = cases.own_key, cases.clock, cases.install        # the shared fixtures

NO_KEY = "There is no key to remove."
WRONG_CODE = "That code is not right. Type the code your authenticator app shows now."


def _key_saved(console: Console) -> str:
    key = made_up_key()
    r = console.put(key=key, code=console.code())
    assert r.status_code == 200, r.text
    return key


def _saver():
    import app.db.base as base
    from app.db import models as m
    with base.SessionLocal() as s:
        row = s.get(m.AIProvider, m.AI_PROVIDER_ROW)
        return row.key_set_at, row.key_set_by, row.updated_by


# --- who may remove it -------------------------------------------------------------------------------------
@pytest.mark.parametrize("who", ["boss", "op", "viewer"])
def test_every_role_but_the_super_administrator_is_refused(install, who):
    key = _key_saved(Console(install["root"]))
    other = Console(install[who])
    r = other.remove(code=other.code())
    assert r.status_code == 403 and set(r.json()) == {"detail"}, r.text
    assert stored_key() == key


def test_a_request_with_no_session_is_refused_as_signed_out(install):
    key = _key_saved(Console(install["root"]))
    r = TestClient(app).post(REMOVE, json={"code": "123456"})
    assert (r.status_code, r.json()["code"]) == (401, "signed_out")
    assert stored_key() == key


def test_by_cookie_a_removal_needs_the_sessions_csrf_value(install):
    root = Console(install["root"])
    _key_saved(root)
    browser = TestClient(app)
    sign_in(browser, install["root"]["email"], install["root"]["password"])
    code = root.code()
    r = browser.post(REMOVE, json={"code": code})
    assert r.status_code == 403 and "csrf" in r.json()["detail"].lower()
    assert stored_key() is not None and misses(install["root"]) == 0
    r = browser.post(REMOVE, json={"code": code}, headers={"X-CSRF-Token": browser.cookies["pa_csrf"]})
    assert r.status_code == 200, r.text
    assert stored_key() is None


# --- the code ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("body", [{}, {"code": ""}, {"code": None}], ids=["no code", "empty", "null"])
def test_without_a_code_nothing_is_removed_or_counted(install, body):
    root = Console(install["root"])
    key = _key_saved(root)
    r = root.remove(**body)
    assert r.status_code == 422 and [e["loc"][-1] for e in r.json()["detail"]] == ["code"], r.text
    assert stored_key() == key and misses(install["root"]) == 0 and audit("step_up_refused") == []


def test_a_wrong_code_removes_nothing_and_counts_on_the_account(install):
    root = Console(install["root"])
    key = _key_saved(root)
    r = root.remove(code="000000")
    assert (r.status_code, r.json()) == (403, {"detail": WRONG_CODE, "code": "wrong_code"}), r.text
    assert stored_key() == key and misses(install["root"]) == 1
    assert audit("step_up_refused") == [(None, install["root"]["email"], "step_up_refused",
                                         {"at": "ai_provider_key_removal"})]
    assert audit("ai_key_removed") == []


def test_a_code_works_once(install):
    root = Console(install["root"])
    code = root.code()
    key = made_up_key()
    assert root.put(key=key, code=code).status_code == 200            # used here
    r = root.remove(code=code)
    assert (r.status_code, r.json()["code"]) == (403, "wrong_code"), r.text
    assert stored_key() == key


def test_with_no_key_set_it_is_refused_before_the_code(install):
    root = Console(install["root"])
    code = root.code()
    r = root.remove(code=code)
    assert (r.status_code, r.json()) == (409, {"detail": NO_KEY}), r.text
    saved_row()                                                       # a row, but no key in it
    assert root.remove(code=code).json() == {"detail": NO_KEY}
    assert misses(install["root"]) == 0 and audit("step_up_refused") == []
    assert root.put(tenant_ids=[install["tid"]], code=code).status_code == 200      # the code was not used


# --- removed -----------------------------------------------------------------------------------------------
def test_the_key_is_removed_recorded_and_the_status_says_so(install, clock):
    root, root2 = Console(install["root"]), Console(install["root2"])
    key = _key_saved(root)
    r = root2.remove(code=root2.code())
    assert r.status_code == 200, r.text
    j = r.json()
    assert (j["key_set"], j["key_set_at"], j["key_set_by"], j["updated_by"]) == (
        False, None, None, install["root2"]["email"])
    assert holds_any(r.text, key) == []
    assert stored_key() is None and raw_key() is None                 # the factory finds no key (K5)
    assert _saver() == (None, None, install["root2"]["email"])
    assert audit("ai_key_removed") == [(None, install["root2"]["email"], "ai_key_removed", None)]
    assert root.remove(code=root.code()).json() == {"detail": NO_KEY}               # gone: nothing to remove


def test_the_rest_of_the_form_stays(install):
    root = Console(install["root"])
    assert root.put(model="claude-sonnet-5-5", per_run_cap=3, tenant_ids=[install["tid"]], key=made_up_key(),
                    code=root.code()).status_code == 200
    j = root.remove(code=root.code()).json()
    assert (j["model"], j["per_run_cap"], [t["id"] for t in j["ticked"]]) == (
        "claude-sonnet-5-5", 3, [install["tid"]])


def test_a_key_it_cannot_read_is_removed_unread(install):
    old = made_up_key()
    under_another_key(old)
    root = Console(install["root"])
    r = root.remove(code=root.code())
    assert r.status_code == 200 and r.json()["key_set"] is False, r.text
    assert raw_key() is None and holds_any(r.text, old) == []


# --- the description ---------------------------------------------------------------------------------------
def test_the_removal_is_described_with_its_refusals():
    spec = app.openapi()
    op = spec["paths"][REMOVE]["post"]
    assert {"200", "401", "403", "409", "422", "429", "503"} <= set(op["responses"])
    body = op["requestBody"]["content"]["application/json"]["schema"]["$ref"].rsplit("/", 1)[1]
    assert spec["components"]["schemas"][body]["required"] == ["code"]
    assert set(spec["components"]["schemas"][body]["properties"]) == {"code"}
