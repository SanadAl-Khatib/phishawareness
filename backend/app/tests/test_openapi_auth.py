"""Review FX21: the API description tells the truth about signing in - how a
request proves who it is (a Bearer token; the console's session cookie), what
a 401 says once a session has ended, and what the session answers carry. A
generated client or the /docs page could not have known any of it."""
from __future__ import annotations

import pytest

from app.api.security import ENDED_SENTENCES
from app.main import app

SIGN_IN = {"/api/v1/auth/login", "/api/v1/auth/verify"}       # a 401 there: wrong email or password
PROFILE = {"role", "tenant_id", "email", "department_scope", "signed_in_until"}
TIMES = ("signed_in_until", "idle_until", "now", "expires_at")
# the sign-in's second step (Phase 6b): a 401 there is about the unfinished sign-in
STEPS = {"/api/v1/auth/login/state", "/api/v1/auth/login/code", "/api/v1/auth/totp/start",
         "/api/v1/auth/totp/confirm"}
STEP = {"next", "expires_at", "email"}


def _answer(spec, path, method, code):
    return spec["paths"][path][method]["responses"][str(code)]["content"]["application/json"]["schema"]


def _component(spec, schema):
    return spec["components"]["schemas"][schema["$ref"].rsplit("/", 1)[1]]


def test_requests_prove_who_they_are_with_a_bearer_token_not_a_password_flow():
    schemes = app.openapi()["components"]["securitySchemes"]
    assert [(s["type"], s["scheme"].lower()) for s in schemes.values()] == [("http", "bearer")]


def test_an_ended_session_is_described_with_its_code_and_where():
    spec = app.openapi()
    ended = _component(spec, _answer(spec, "/api/v1/auth/session", "get", 401))
    assert set(ended["required"]) == {"detail", "code"}
    assert sorted(ended["properties"]["code"]["enum"]) == sorted(ENDED_SENTENCES)
    where = next(s for s in ended["properties"]["where"]["anyOf"] if "$ref" in s)
    assert set(_component(spec, where)["properties"]) == {"at", "browser", "network"}


def test_every_401_that_means_an_ended_session_is_described_so():
    spec = app.openapi()
    seen = set()
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            if "401" in op["responses"]:
                want = ("ErrorOut" if path in SIGN_IN else
                        "StepRefusedOut" if path in STEPS else "SessionEndedOut")
                assert _answer(spec, path, method, 401) == {"$ref": f"#/components/schemas/{want}"}, \
                    (method, path)
                seen.add(path)
    assert {"/api/v1/auth/session", "/api/v1/auth/session/keepalive", "/api/v1/auth/portal-session",
            "/api/v1/organisations", *SIGN_IN, *STEPS} <= seen


@pytest.mark.parametrize(("path", "method", "fields"), [
    ("/api/v1/auth/login", "post", STEP),
    ("/api/v1/auth/login/state", "get", STEP),
    ("/api/v1/auth/login/code", "post", PROFILE | {"recovery_codes_left"}),
    ("/api/v1/auth/totp/start", "post", {"secret", "uri", "qr"}),
    ("/api/v1/auth/totp/confirm", "post", PROFILE | {"recovery_codes"}),
    ("/api/v1/auth/session", "get", PROFILE | {"idle_until", "now"}),
    ("/api/v1/auth/session/keepalive", "post", PROFILE | {"idle_until", "now"}),
    ("/api/v1/auth/verify", "post", PROFILE | {"user_id", "session_token", "device", "reported_at", "now"}),
    ("/api/v1/auth/portal-session", "get", PROFILE | {"user_id", "idle_until", "reported_at", "now",
                                                      "allowed"}),          # Phase 7b (N342)
])
def test_the_session_answers_are_described_as_they_are_sent(path, method, fields):
    spec = app.openapi()
    out = _component(spec, _answer(spec, path, method, 200))
    assert set(out["properties"]) == fields
    for name in fields & set(TIMES):
        assert out["properties"][name]["format"] == "date-time", name


def test_a_refused_second_step_is_described_with_its_code():
    """Phase 6b: the code step and the set-up step answer {"detail", "code"}
    plus what the page needs - never the 401 of an ended session."""
    spec = app.openapi()
    # (a 429 may come without `code` - the rate limiter's: test_openapi_refusal_shapes.py)
    for path, method, status in (("/api/v1/auth/login/code", "post", 401),
                                 ("/api/v1/auth/totp/confirm", "post", 409),
                                 ("/api/v1/auth/verify", "post", 403)):
        refused = _component(spec, _answer(spec, path, method, status))
        assert set(refused["required"]) == {"detail", "code"}, (path, status)
        assert sorted(refused["properties"]["code"]["enum"]) == [
            "locked", "needs_approval", "no_secret", "not_for_the_portal", "not_this_sign_in", "set_up_first",
            "start_again", "two_step_unreadable", "wrong_code", "wrong_step"]
        assert {"tries_left", "until", "why"} <= set(refused["properties"])
    step = _component(spec, _answer(spec, "/api/v1/auth/login", "post", 200))
    assert step["properties"]["next"]["enum"] == ["code", "set_up"]
    form = spec["paths"]["/api/v1/auth/verify"]["post"]["requestBody"]["content"]
    body = _component(spec, form["application/x-www-form-urlencoded"]["schema"])
    assert {"username", "password", "code"} <= set(body["properties"])
