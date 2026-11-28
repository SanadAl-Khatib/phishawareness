"""C1 (Phase 7b's Gate 2, the manager's call N645), the portal: a sign-in that Block stopped after a
RECOVERY code says that the code is used up. The 403 `needs_approval` answer carries
`"recovery_used": true` at the top level of its body - beside `detail` and `code` - when the code just
used was a recovery code; otherwise the key is ABSENT (never false, never null). Two places here: the
employee's code step, judged by this portal (the real sign-in runs, as in the FX17 test of
test_employee_sign_in_countries.py), and the administrator's sign-in, which PhishAwareness judges
(/auth/verify): the portal passes PhishAwareness's key on - the boolean true, nothing else - in its own
403. PhishAwareness is the outermost I/O there: its answer is played at `httpx.post`, as the Block tests
of test_admin_code.py play it. An older PhishAwareness sends no key: the portal then says nothing of it."""
from __future__ import annotations

import pytest

import app.db as dbm
from app import models as m
from app import pa_client as pa
from app.accounts import mfa
from app.tests import test_admin_code as admin
from app.tests import test_employee_sign_in_countries as c
from app.tests.accounts import code_for, recovery_codes_for, secret_of

mail_env, table, clock, people = c.mail_env, c.table, c.clock, c.people      # their fixtures

USED_UP = {"detail": c.NEEDS, "code": "needs_approval", "recovery_used": True}
NOT_SAID = {"detail": c.NEEDS, "code": "needs_approval"}


# --- an employee: this portal judges the code ------------------------------------------------------
def test_an_employees_recovery_code_block_stopped_is_said_to_be_used_up(people):
    c._set("block")
    [code, *_] = recovery_codes_for(c._id(c.ANN))
    r = c._code_step(c.US_IP, code=code)[2]
    assert (r.status_code, r.json()) == (403, USED_UP)
    assert r.json()["recovery_used"] is True                       # the boolean (a 1 would compare equal)
    with dbm.SessionLocal() as db:
        assert mfa.recovery_codes_left(db, c._id(c.ANN)) == 9      # what it says is so: the code is spent


def test_an_employees_authenticator_code_block_stopped_says_nothing_of_recovery_codes(people):
    c._set("block")
    r = c._code_step(c.US_IP, code=code_for(secret_of(c.ANN)))[2]
    assert (r.status_code, r.json()) == (403, NOT_SAID)            # the key absent - never false, never null


def test_an_employees_set_up_block_stopped_says_nothing_of_recovery_codes(people):
    """The set-up step has no recovery code to spend: its refusal stays as it is."""
    c._set("block")
    r = c._set_up_step(c.US_IP)[2]
    assert (r.status_code, r.json()) == (403, NOT_SAID)
    with dbm.SessionLocal() as db:
        assert db.query(m.PortalRecoveryCode).filter_by(user_id=c._id(c.NEW)).count() == 0


# --- an administrator: PhishAwareness judges the code (/auth/verify) and says it ------------------
def test_an_administrators_used_up_recovery_code_is_passed_on(client, monkeypatch):
    sent = admin._answering(monkeypatch, 403, {"detail": admin.STOPPED, "code": "needs_approval",
                                               "recovery_used": True})
    r = client.post(admin.LOGIN, json={**admin.WHO, "code": "abcd-efgh-jklm-npqr"})
    assert sent["url"].endswith("/api/v1/auth/verify")               # the real call was made
    assert (r.status_code, r.json()) == (403, {"detail": admin.STOPPED, "code": "needs_approval",
                                               "recovery_used": True})
    assert r.json()["recovery_used"] is True
    assert admin._sessions() == 0 and "set-cookie" not in r.headers


def test_an_administrators_used_up_recovery_code_without_a_sentence_is_said_in_the_portals_words(
        client, monkeypatch):
    admin._answering(monkeypatch, 403, {"code": "needs_approval", "recovery_used": True})
    r = client.post(admin.LOGIN, json={**admin.WHO, "code": "abcd-efgh-jklm-npqr"})
    assert (r.status_code, r.json()) == (403, USED_UP) and r.json()["recovery_used"] is True


@pytest.mark.parametrize("extra", [{}, {"recovery_used": False}, {"recovery_used": None},
                                   {"recovery_used": "true"}, {"recovery_used": 1},
                                   {"recovery_used": [True]}])
def test_anything_but_the_boolean_true_is_not_passed_on(client, monkeypatch, extra):
    """An older PhishAwareness sends no key; whatever else came, the portal's own 403 keeps the
    contract: the key is the boolean true or absent."""
    admin._answering(monkeypatch, 403, {"detail": admin.STOPPED, "code": "needs_approval", **extra})
    r = client.post(admin.LOGIN, json={**admin.WHO, "code": "123456"})
    assert (r.status_code, r.json()) == (403, {"detail": admin.STOPPED, "code": "needs_approval"})


@pytest.mark.parametrize("extra, used", [({"recovery_used": True}, True), ({}, False),
                                         ({"recovery_used": 1}, False), ({"recovery_used": "true"}, False)])
def test_the_client_tells_a_used_up_recovery_code_apart(monkeypatch, extra, used):
    admin._answering(monkeypatch, 403, {"detail": admin.STOPPED, "code": "needs_approval", **extra})
    with pytest.raises(pa.PANeedsApproval) as stopped:
        pa.login_verify("https://pa.example", "ops@acme.test", "hunter2", code="abcd-efgh-jklm-npqr")
    assert (stopped.value.detail, getattr(stopped.value, "recovery_used", None)) == (admin.STOPPED, used)
