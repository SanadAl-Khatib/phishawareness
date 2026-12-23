"""The API description tells the truth about refusals that may carry no
`code` (Phase 6b review FX25 / P6).

StepRefusedOut requires `code`, but some answers documented with it never
carry one: the rate limiter's 429 ({"detail"} only) wherever a code is
typed, a step-up's 403 for a request without the session's CSRF value, and
the reset's 403 for an administrator who may not reset that account. Those
answers are described as either shape (anyOf ErrorOut / StepRefusedOut); the
answers that always carry a code keep StepRefusedOut alone.
"""
import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.db import models as m
from app.main import app
from app.tests.accounts import code_for, make_user, sign_in

SPEC = app.openapi()
MANAGE = "/api/v1/tenants/{tenant_id}/manage"
RESET = f"{MANAGE}/users/{{user_id}}/reset-two-step"
OWN_CODE = [f"{MANAGE}/users", "/api/v1/organisations", f"{MANAGE}/service-tokens",
            f"{MANAGE}/integration/rotate"]


def _answer(path, status, method="post"):
    return SPEC["paths"][path][method]["responses"][str(status)]["content"]["application/json"]["schema"]


def _named(schema):
    return schema["$ref"].rsplit("/", 1)[1]


@pytest.mark.parametrize("path, status", [
    ("/api/v1/auth/login/code", 429), ("/api/v1/auth/totp/start", 429), ("/api/v1/auth/totp/confirm", 429),
    ("/api/v1/auth/two-step/recovery-codes", 403), ("/api/v1/auth/two-step/recovery-codes", 429),
    ("/api/v1/auth/two-step/replace/start", 403), ("/api/v1/auth/two-step/replace/confirm", 403),
    (RESET, 403), (RESET, 429), *[(path, status) for path in OWN_CODE for status in (403, 429)],
])
def test_a_refusal_that_may_carry_no_code_is_described_as_either_shape(path, status):
    assert sorted(_named(s) for s in _answer(path, status)["anyOf"]) == ["ErrorOut", "StepRefusedOut"]


def test_a_higher_roles_refusals_are_described_as_either_shape_too():
    account = f"{MANAGE}/users/{{user_id}}"
    for status in (403, 429):
        shapes = _answer(account, status, "patch")["anyOf"]
        assert sorted(_named(s) for s in shapes) == ["ErrorOut", "StepRefusedOut"]
    assert _named(_answer(account, 503, "patch")) == "ErrorOut"


@pytest.mark.parametrize("path, status", [
    ("/api/v1/auth/login/code", 401), ("/api/v1/auth/totp/confirm", 409),
    ("/api/v1/auth/two-step/replace/confirm", 409), ("/api/v1/auth/verify", 403),
])
def test_a_refusal_that_always_carries_a_code_stays_one_shape(path, status):
    assert _named(_answer(path, status)) == "StepRefusedOut"


@pytest.fixture
def org(fresh_db, dev_mail):
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Northwind")
        s.add(tenant)
        s.commit()
        return tenant.id


def test_the_bodies_without_a_code_are_real(org):
    """What the description now allows for: a step-up without the session's
    CSRF value, and a reset by an administrator who may not reset that
    account - each a 403 with "detail" alone."""
    op = make_user(org, "operator")
    other = make_user(org, "operator")
    browser = TestClient(app)
    sign_in(browser, op["email"], op["password"])
    no_csrf = browser.post("/api/v1/auth/two-step/recovery-codes", json={"code": code_for(op["totp_secret"])})
    assert no_csrf.status_code == 403 and set(no_csrf.json()) == {"detail"}
    reset = browser.post(f"/api/v1/tenants/{org}/manage/users/{other['id']}/reset-two-step",
                         json={"code": code_for(op["totp_secret"])},
                         headers={"X-CSRF-Token": browser.cookies["pa_csrf"]})
    assert reset.status_code == 403 and set(reset.json()) == {"detail"}


def test_every_code_a_refusal_sends_is_in_the_description():
    """Re-review RR1: FX14 added `not_this_sign_in` and `wrong_step` but not
    to StepRefusedOut's enum - a client generated from the description
    rejected those bodies. Every code a StepRefused is raised with (read from
    the source, so the next new one cannot drift) is in the enum."""
    import re
    from pathlib import Path

    import app as package
    call = re.compile(r'StepRefused\(\s*[^,()]+(?:\([^()]*\))?\s*,\s*[^,]+,\s*"([a-z_]+)"')
    sent = set()
    for path in Path(package.__file__).parent.rglob("*.py"):
        if "tests" not in path.parts:
            sent |= set(call.findall(path.read_text(encoding="utf-8")))
    enum = set(SPEC["components"]["schemas"]["StepRefusedOut"]["properties"]["code"]["enum"])
    assert {"start_again", "wrong_code", "not_this_sign_in", "wrong_step"} <= sent    # the scan finds them
    assert sent <= enum, sorted(sent - enum)
