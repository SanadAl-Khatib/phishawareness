"""C1 (Phase 7b's Gate 2, the manager's call N645): a sign-in that Block stopped after a RECOVERY code
says that the code is used up. The 403 `needs_approval` answer carries `"recovery_used": true` at the
top level of its body - beside `detail` and `code`, where a refusal's other extra keys ride - when the
code just used was a recovery code; otherwise the key is ABSENT (never false, never null). Two places
make it here: the console's code step (/auth/login/code) and the portal administrators' /auth/verify
(the portal passes it on). The real sign-ins run - those of test_country_sign_in.py and
test_country_verify.py, whose FX17 tests are the model; only the client's address, the clock and the
mail transport (the dev outbox) are replaced."""
from __future__ import annotations

import pytest

import app.db.base as base
from app.accounts import mfa
from app.main import app
from app.tests import test_country_sign_in as console
from app.tests import test_country_verify as admins
from app.tests.accounts import code_for, make_user, recovery_codes_for

org, table, clock = admins.org, admins.table, admins.clock     # their fixtures: Northwind with a portal token

USED_UP = {"detail": admins.NEEDS, "code": "needs_approval", "recovery_used": True}
NOT_SAID = {"detail": admins.NEEDS, "code": "needs_approval"}


def _console(user, code):
    return console._code_step(user, console.US, code)[2]


def _verify(user, code):                     # the portal proves the administrator's own address
    return admins._verify(user, forwarded=admins.US, code=code)


def _verify_unproved(user, code):            # no proof: the caller's own address is judged (N193)
    return admins._verify(user, caller=admins.US, code=code)


SIGN_INS = {"console": _console, "verify": _verify, "verify_unproved": _verify_unproved}


@pytest.mark.parametrize("where", SIGN_INS)
def test_a_recovery_code_block_stopped_is_said_to_be_used_up(org, where):
    admins._set(org["tid"], "block")
    amy = admins._who(org, "amy")
    [code, *_] = recovery_codes_for(amy)
    r = SIGN_INS[where](amy, code)
    assert (r.status_code, r.json()) == (403, USED_UP)
    assert r.json()["recovery_used"] is True                       # the boolean (a 1 would compare equal)
    with base.SessionLocal() as s:
        assert mfa.recovery_codes_left(s, amy["id"]) == 9          # what it says is so: the code is spent


@pytest.mark.parametrize("where", SIGN_INS)
def test_the_authenticators_code_block_stopped_says_nothing_of_recovery_codes(org, where):
    admins._set(org["tid"], "block")
    amy = admins._who(org, "amy")
    r = SIGN_INS[where](amy, code_for(amy["totp_secret"]))
    assert (r.status_code, r.json()) == (403, NOT_SAID)            # the key absent - never false, never null


def test_setting_two_step_up_block_stopped_says_nothing_of_recovery_codes(org):
    """The set-up step has no recovery code to spend: its refusal stays as it is."""
    admins._set(org["tid"], "block")
    new = make_user(org["tid"], "operator", email="new@northwind.test", two_step=False)
    r = console._set_up_step(new, console.US)[2]
    assert (r.status_code, r.json()) == (403, NOT_SAID)


@pytest.mark.parametrize("path", ["/api/v1/auth/login/code", "/api/v1/auth/verify"])
def test_the_api_description_says_the_key_and_when_it_is_there(path):
    spec = app.openapi()
    answer = spec["paths"][path]["post"]["responses"]["403"]
    refused = spec["components"]["schemas"][answer["content"]["application/json"]["schema"]["$ref"]
                                             .rsplit("/", 1)[1]]
    assert "recovery_used" not in refused.get("required", [])
    assert refused["properties"].get("recovery_used", {}).get("anyOf") == [{"const": True, "type": "boolean"},
                                                                           {"type": "null"}]
    assert "`recovery_used`" in answer["description"]
