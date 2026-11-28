"""A wider allowance removed and given again within the hour is told to PhishAwareness as given again (Phase
7b, the re-review's RS1 - FX80; the manager's call N509; the backend's side is its
test_portal_allowed_again.py): the telling carries `again` - true when an allowance of that same widening
(the same administrator, employee and countries) given within the hour - and its margin - has been removed
and none to that end is active (FX111, N631: its every row in test_allow_again_errs_towards_telling.py);
false for a first telling and for a plain repeat. The real portal client (pa.portal_allowed) runs; only
httpx.post (the outermost I/O) answers, as PhishAwareness does."""
from __future__ import annotations

from datetime import timedelta

import httpx
import pytest

from app import pa_client as pa
from app.tests import test_admin_allow_until as allow
from app.tests import test_employee_sign_in_countries as c

mail_env, table, clock, people = c.mail_env, c.table, c.clock, c.people          # their fixtures
REAL_PORTAL_ALLOWED = pa.portal_allowed                 # taken before fake_pa replaces it
WIDER = {"scope": "chosen", "countries": ["US", "JP"]}


def _tellings(monkeypatch) -> list[dict]:
    """What the portal tells PhishAwareness, each answered "ok"."""
    calls: list[dict] = []

    def post(url, **kw):
        assert url.endswith("/api/v1/auth/portal-session/allowed"), url
        calls.append(kw["json"])
        return allow._Answer(200, {"status": "ok"})
    monkeypatch.setattr(pa, "portal_allowed", REAL_PORTAL_ALLOWED)
    monkeypatch.setattr(httpx, "post", post)
    return calls


def test_a_widening_given_again_after_its_removal_is_told_as_again(fake_pa, people, monkeypatch):
    entry = allow._blocked()
    boss, boss2 = allow._admin(fake_pa), allow._admin(fake_pa, email=allow.BOSS2)
    calls = _tellings(monkeypatch)
    first = allow._allow(boss, entry, **WIDER)
    assert first.status_code == 200, first.text
    assert allow._remove(boss2, first.json()["allowance"]["id"]).status_code == 200
    assert allow._allow(boss, entry, **WIDER).status_code == 200
    assert [x.get("again", "absent") for x in calls] == [False, True]


def test_a_repeat_of_the_one_given_again_is_a_plain_repeat(fake_pa, people, monkeypatch):
    entry = allow._blocked()
    boss, boss2 = allow._admin(fake_pa), allow._admin(fake_pa, email=allow.BOSS2)
    calls = _tellings(monkeypatch)
    first = allow._allow(boss, entry, **WIDER)
    assert allow._remove(boss2, first.json()["allowance"]["id"]).status_code == 200
    assert allow._allow(boss, entry, **WIDER).status_code == 200            # again: told as such
    assert allow._allow(boss, entry, **WIDER).status_code == 200            # ... and this one is a repeat
    assert [x.get("again", "absent") for x in calls] == [False, True, False]


# FX111 (N631): another LAST DAY after a removal is told as again now (test_allow_again_errs_towards_telling),
# and "past the hour" means past its five minutes' margin too
@pytest.mark.parametrize("other", ["giver", "countries", "scope", "past the hour"])
def test_another_widening_after_a_removal_is_no_again(fake_pa, people, clock, monkeypatch, other):
    entry = allow._blocked()
    boss, boss2 = allow._admin(fake_pa), allow._admin(fake_pa, email=allow.BOSS2)
    calls = _tellings(monkeypatch)
    first = allow._allow(boss2 if other == "giver" else boss, entry, **WIDER)
    assert allow._remove(boss2, first.json()["allowance"]["id"]).status_code == 200
    body = {"countries": {**WIDER, "countries": ["US", "DE"]},
            "scope": {"scope": "any", "code": "123456"}}.get(other, WIDER)
    if other == "past the hour":
        clock[0] += timedelta(minutes=66)
        boss = allow._admin(fake_pa)                     # a fresh sign-in, past the hour and its margin
    assert allow._allow(boss, entry, **body).status_code == 200
    assert [x.get("again", "absent") for x in calls] == [False, False]


def test_a_plain_repeat_is_not_told_as_again(fake_pa, people, monkeypatch):
    entry = allow._blocked()
    boss = allow._admin(fake_pa)
    calls = _tellings(monkeypatch)
    assert allow._allow(boss, entry, **WIDER).status_code == 200
    assert allow._allow(boss, entry, **WIDER).status_code == 200
    assert [x.get("again", "absent") for x in calls] == [False, False]
