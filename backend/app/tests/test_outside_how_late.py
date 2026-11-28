"""The lookup service's late answer is "late" (Phase 7b, W1's server half - the browser check's W1, extended;
the manager's call N508): a sign-in the registries' files let in, and the service's answer that comes after
it puts the network outside - Block: its later requests are refused; Alert: it is told. The lists said
"Signed in from outside" / "Stopped: a sign-in from outside" - the person did get in. Its entry's `how` is
"late" in both of the backend's lists ("To review", the owner's Security page); its event's detail says
`"late": true`. The real sign-in runs; the lookup service is the fake provider of
test_country_lookup_sign_in.py (the outermost I/O)."""
from __future__ import annotations

import threading

import pytest
from fastapi.testclient import TestClient

from app.db import models as m
from app.main import app
from app.tests import test_country_lookup_sign_in as lk
from app.tests.accounts import login

org, provider, late, clock, table = lk.org, lk.provider, lk.late, lk.clock, lk.table      # their fixtures
K = m.SignInEventKind


def _how(user, path: str, key: str) -> list[tuple[str, object]]:
    client = TestClient(app)
    r = client.get(path, headers={"Authorization": f"Bearer {login(client, user)}"})
    assert r.status_code == 200, r.text
    return [(e["kind"], e.get("how", "absent")) for e in r.json()[key]
            if e["kind"] in (K.outside_country.value, K.blocked_country.value)]


@pytest.mark.parametrize(("mode", "kind"), [("block", K.blocked_country), ("alert", K.outside_country)])
def test_the_late_answers_entry_is_late(org, provider, late, mode, kind):
    lk._set(org["tid"], mode)
    provider.gate = threading.Event()
    assert lk._sign_in(org["amy"], lk.FR).status_code == 200            # in by the files
    provider.country = "US"
    provider.gate.set()
    lk._until(lambda: late)
    lk._settle()
    [(_, detail)] = lk._events(org["amy"])
    assert detail.get("late") is True
    assert _how(org["boss"], "/api/v1/review", "entries") == [(kind.value, "late")]
    assert _how(org["amy"], "/api/v1/security", "events") == [(kind.value, "late")]
