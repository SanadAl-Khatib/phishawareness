"""How an entry of the outside kinds came about (Phase 7b, W1's server half - the browser check's W1; the
manager's call N508): `how` on every entry of `outside_country` and `blocked_country` in both of the backend's
lists - "To review" (GET /api/v1/review) and the owner's Security page (GET /api/v1/security): "sign_in" (a
sign-in's own check, as it happened), "session" (a running session's request) or "late" (the lookup
service's answer that came after the files let it through - test_outside_how_late.py); null on every other
kind. The front ends word the list's line by it. The real sign-ins and requests run; only the client's
address and the clocks are replaced."""
from __future__ import annotations

from datetime import timedelta

import app.db.base as base
from app.accounts import sign_in_watch
from app.db import models as m
from app.tests import test_country_running as run
from app.tests.test_session_networks import _from

tid, clock, people, _country_data = run.tid, run.clock, run.people, run._country_data     # their fixtures
K = m.SignInEventKind
OUTSIDE_KINDS = (K.outside_country.value, K.blocked_country.value)


def _how(entries) -> list[tuple[str, object]]:
    return [(e["kind"], e.get("how", "absent")) for e in entries if e["kind"] in OUTSIDE_KINDS]


def _review(boss_browser) -> list[tuple[str, object]]:
    r = boss_browser.get("/api/v1/review")
    assert r.status_code == 200, r.text
    return _how(r.json()["entries"])


def _security(browser) -> list[tuple[str, object]]:
    r = browser.get("/api/v1/security")
    assert r.status_code == 200, r.text
    return _how(r.json()["events"])


def test_a_sign_in_from_outside_is_a_sign_in(people, tid, clock):
    run._set(tid, "alert")
    amy = run._signed_in(people["amy"], clock, ip=run.US)                # Alert lets it in: on record
    assert _security(amy) == [(K.outside_country.value, "sign_in")]
    assert _review(run._signed_in(people["boss"], clock)) == [(K.outside_country.value, "sign_in")]


def test_a_running_sessions_use_from_outside_is_a_session(people, tid, clock):
    amy = run._signed_in(people["amy"], clock)                           # from home
    run._set(tid, "block")
    clock[0] += timedelta(minutes=2)
    assert run._code(run._keepalive(_from(amy, run.US))) == run.REFUSED_401
    assert _security(amy) == [(K.blocked_country.value, "session")]
    assert _review(run._signed_in(people["boss"], clock)) == [(K.blocked_country.value, "session")]


def test_every_other_kind_says_no_how(people, tid, clock):
    amy = run._signed_in(people["amy"], clock)
    with base.SessionLocal() as s:
        sign_in_watch._event(s, people["amy"]["id"], m.SessionApp.console, K.copied_device, session_id=None,
                             family="Chrome on Windows", network="198.51.100.0/24", now=clock[0], listed=True)
        s.commit()
    boss = run._signed_in(people["boss"], clock)
    [listed] = [e for e in boss.get("/api/v1/review").json()["entries"] if e["kind"] == K.copied_device.value]
    [seen] = [e for e in amy.get("/api/v1/security").json()["events"] if e["kind"] == K.copied_device.value]
    assert (listed.get("how", "absent"), seen.get("how", "absent")) == (None, None)
