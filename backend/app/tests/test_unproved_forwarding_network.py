"""An unproved portal forwarding names no network anywhere (Phase 7a, RS3 -
the focused re-review of FX8; design call N124 amended).

/verify comes from the portal SERVER. When its forwarding is not proved (no
portal service token yet, or one rotated in the console before the portal's
Settings), the caller's address is the portal server's: its network is no
admin's. The session already recorded none (N124); the wrong code's
`bad_code` event (and its delayed email), the lock event and the
administrators' alerts still named the portal server's network as the
admin's. Now one network serves the whole request - the forwarded one when the
forwarding is proved, else none.
"""
from datetime import timedelta

from fastapi.testclient import TestClient

import app.db.base as base
from app.accounts import mfa, sign_in_watch, upkeep
from app.db import models as m
from app.main import app
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import make_user

tid, clock = watch.tid, watch.clock      # its fixtures: an organisation with a portal token, a set clock
PORTAL_HOST = "100.64.7.7"               # the portal SERVER's address - its /24 is no admin's network
PORTAL_NET = "100[.]64[.]7[.]0/24"       # as an email writes it
AWAY, AWAY_NET = watch.AWAY, "198[.]51[.]100[.]0/24"
STOPPED, LOCKED = watch.NOTICE + sign_in_watch.STOPPED, watch.NOTICE + sign_in_watch.LOCKED


def _verify(user, tid, token, code="000000"):
    """The portal server signs its admin in with a wrong code, forwarding the admin's address."""
    return TestClient(app, client=(PORTAL_HOST, 4567)).post("/api/v1/auth/verify", headers={
        "X-Portal-Token": token, "X-Portal-Tenant": tid, "X-Portal-Client-IP": AWAY,
        "X-Portal-Client-UA": watch.FIREFOX}, data={"username": user["email"], "password": user["password"],
                                                    "code": code})


def _networks(user, kind):
    with base.SessionLocal() as s:
        return [row.ip_prefix for row in s.query(m.SignInEvent).filter_by(user_id=user["id"], kind=kind)]


def test_a_wrong_code_through_an_unproved_forwarding_names_no_network(tid, clock):
    admin = make_user(tid, "org_admin")
    assert _verify(admin, tid, "a-rotated-token").status_code == 401
    assert _networks(admin, m.SignInEventKind.bad_code) == [None]
    clock[0] += timedelta(minutes=16)
    upkeep.deliver(clock[0])
    assert watch._subjects(admin["email"]) == [STOPPED]
    [body] = watch._bodies(admin["email"])
    assert "unknown network" in body and PORTAL_NET not in body


def test_a_lock_through_an_unproved_forwarding_names_no_network(tid, clock):
    people = watch._org(tid)
    admin = people["admin"]
    for _ in range(mfa.LOCK_AFTER):
        assert _verify(admin, tid, "a-rotated-token").status_code == 401
    assert _networks(admin, m.SignInEventKind.code_lock) == [None]
    assert watch._subjects(admin["email"]) == [LOCKED]
    for who in ("admin", "admin2", "boss"):                         # the person and their administrators
        [body] = watch._bodies(people[who]["email"])
        assert "Network: unknown" in body and PORTAL_NET not in body


def test_a_proved_forwarding_names_the_admins_own_network(tid, clock):
    people = watch._org(tid)
    admin = people["admin"]
    assert _verify(admin, tid, watch.PORTAL_TOKEN).status_code == 401
    assert _networks(admin, m.SignInEventKind.bad_code) == ["198.51.100.0/24"]
    for _ in range(mfa.LOCK_AFTER - 1):
        _verify(admin, tid, watch.PORTAL_TOKEN)
    assert _networks(admin, m.SignInEventKind.code_lock) == ["198.51.100.0/24"]
    for who in ("admin", "admin2", "boss"):
        assert any(AWAY_NET in body for body in watch._bodies(people[who]["email"]))
