"""An administrator's ended session never names "the portal's Security page" (Phase 7a, review R2a-1).

An administrator's account is a PhishAwareness account: their Security is in the console
(Gate 2, G2-F 1 - `security.ADMIN_ENDED_SENTENCES`). When PhishAwareness itself answers that
the session has ended - `different_browser` or `network_code_failed`, while the portal's own row
is still live - the 401 the administrator reads is theirs too: from the portal's check (a change,
or a read after the minute) and from an answer to the admin's own code (the network code, an
employee's reset).
"""
import pytest
from fastapi.testclient import TestClient

from app import pa_client as pa
from app import security
from app.main import app
from app.tests.accounts import make_employee
from app.tests.test_admin_session_networks import (
    CAFE,
    _confirm,
    _from,
    _signed_in,
    clock,
    mail_env,
)
from app.tests.test_admin_two_step import _admin, _reset

__all__ = ["clock", "mail_env"]          # the fixtures, used by name

OVERVIEW = "/api/portal/admin/overview"
SETTINGS = "/api/portal/admin/settings"
CODES = ["different_browser", "network_code_failed"]


def _theirs(r, code):
    assert (r.status_code, r.json().get("code")) == (401, code)
    assert r.json()["detail"] == security.ADMIN_ENDED_SENTENCES[code]
    assert "portal's Security page" not in r.json()["detail"]


@pytest.mark.parametrize("code", CODES)
def test_a_change_answers_the_administrators_sentence(fake_pa, clock, code):
    browser = _signed_in()
    clock.advance(seconds=10)
    fake_pa.end(fake_pa.last_token, code)
    r = browser.put(SETTINGS, json={"inperson_after_days": 12},
                    headers={security.CSRF_HEADER: browser.cookies.get(security.ADMIN_CSRF_COOKIE)})
    _theirs(r, code)


@pytest.mark.parametrize("code", CODES)
def test_a_read_after_the_minute_answers_the_administrators_sentence(fake_pa, clock, code):
    browser = _signed_in()
    fake_pa.end(fake_pa.last_token, code)
    clock.advance(seconds=61)
    _theirs(browser.get(OVERVIEW), code)


@pytest.mark.parametrize("code", CODES)
def test_the_network_codes_answer_gives_the_administrators_sentence(fake_pa, code):
    away = _from(_signed_in(), CAFE)
    fake_pa.step_up_refusal = pa.PASessionEnded(code)
    _theirs(_confirm(away), code)


@pytest.mark.parametrize("code", CODES)
def test_an_employees_reset_gives_the_administrators_sentence(fake_pa, code):
    client = TestClient(app)
    uid = make_employee(fake_pa, "ann@acme.test")
    h = _admin(client, fake_pa, email="boss@acme.test")
    fake_pa.step_up_refusal = pa.PASessionEnded(code)
    _theirs(_reset(client, h, uid), code)
