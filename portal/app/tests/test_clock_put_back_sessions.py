"""A server's clock that was ahead and is right again (out-4 and py-5 of the check of the fixes; design call
N3850; what the job and the emails remember is in test_clock_put_back.py): a session last seen next month
never ran out, and PhishAwareness was not asked about it until then - an administrator who had been removed
went on reading. The in-person step, its ticket and the sign-in limit waited for next month too.

And the other side: somebody at work when the clock is put back a few minutes stays signed in."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app.db as dbm
from app import middleware, security, sessions
from app import models as m
from app import remediation as rem
from app.config import settings
from app.main import app
from app.tests import test_admin_sessions as admins
from app.tests.accounts import admin_sign_in, make_employee, sign_in
from app.tests.conftest import auth

pytestmark = pytest.mark.usefixtures("file_db")
clock = admins.clock                         # that module's clock of the sessions
MONTH = timedelta(days=30)
T = datetime(2026, 6, 16, 12, tzinfo=timezone.utc)
ANN = "ann@acme.test"


@pytest.mark.parametrize("ahead, ended", [
    (MONTH, "idle"), (timedelta(minutes=30), "idle"), (timedelta(minutes=29), None),
    (timedelta(minutes=3), None), (timedelta(0), None), (-timedelta(minutes=29), None),
    (-timedelta(minutes=30), "idle")])
def test_a_session_last_seen_in_the_future_has_run_out_like_one_long_past(ahead, ended):
    row = SimpleNamespace(stage=sessions.ACTIVE, last_seen_at=T + ahead, expires_at=T + MONTH * 2,
                          revoked_at=None)
    assert sessions.why_ended(row, T) == ended
    row.stage = sessions.PENDING                       # an unfinished sign-in has its own end alone
    assert sessions.why_ended(row, T) is None


def test_an_administrator_removed_meanwhile_does_not_go_on_reading(client, fake_pa, clock):
    clock.advance(days=30)
    admin_sign_in(client)
    fake_pa.end(fake_pa.last_token, "removed")
    clock.advance(days=-30)
    assert client.get(admins.OVERVIEW).status_code == 401


def test_a_few_minutes_back_phishawareness_is_asked_and_the_answer_counts(client, fake_pa, clock):
    """Ten minutes: the session goes on, and the last check is no reason to wait those ten minutes."""
    clock.advance(minutes=10)
    admin_sign_in(client)
    clock.advance(minutes=-10)
    assert client.get(admins.OVERVIEW).status_code == 200 and len(fake_pa.checks) == 1
    fake_pa.end(fake_pa.last_token, "removed")
    clock.advance(minutes=1)
    r = client.get(admins.OVERVIEW)
    assert (r.status_code, r.json()["code"]) == (401, "removed")


@pytest.mark.parametrize("back, answer", [(3, 200), (10, 503)])
def test_without_an_answer_a_check_in_the_future_is_trusted_as_long_as_one_in_the_past(
        client, fake_pa, clock, back, answer):
    admin_sign_in(client)
    fake_pa.reachable = False
    clock.advance(minutes=-back)
    assert client.get(admins.OVERVIEW).status_code == answer


def test_a_check_that_failed_in_the_future_does_not_keep_the_next_ones_away(client, fake_pa, clock,
                                                                            monkeypatch):
    monkeypatch.setattr(security, "_check_failed", {})
    clock.advance(minutes=10)
    admin_sign_in(client)
    fake_pa.reachable = False
    clock.advance(minutes=1)
    assert client.get(admins.OVERVIEW).status_code == 200          # asked in vain, noted
    fake_pa.reachable = True
    clock.advance(minutes=-11)
    assert client.get(admins.OVERVIEW).status_code == 200 and len(fake_pa.checks) == 2


def test_an_employee_at_work_stays_signed_in_when_the_clock_is_put_back_three_minutes(client, fake_pa, clock):
    make_employee(fake_pa, ANN)
    token = sign_in(client, ANN)["session"]
    clock.advance(minutes=-3)
    assert client.get("/api/portal/me", headers=auth(token)).status_code == 200
    clock.advance(days=-30)
    assert client.get("/api/portal/me", headers=auth(token)).status_code == 401


# --- the in-person step -----------------------------------------------------------------------
@pytest.fixture
def high(client, fake_pa, monkeypatch):
    """Ann, High; what the in-person step would do is noted, and it works."""
    uid = make_employee(fake_pa, ANN)
    fake_pa.set_state(ANN, hrs=60, campaigns=1, engaged=1)
    fake_pa.emps[ANN]["risk_floor"] = 35.0
    asked = []
    monkeypatch.setattr(rem, "_escalate_inperson",
                        lambda db, user, days, pa_flagged=False: asked.append(days) or True)

    def sync(now, **account) -> list:
        with dbm.SessionLocal() as db:
            for name, value in account.items():
                setattr(db.get(m.PortalUser, uid), name, value)
            db.commit()
            asked.clear()
            rem.sync_all(db, now)
            return list(asked)
    return sync


@pytest.mark.parametrize("ahead, first", [(timedelta(days=180), T), (timedelta(seconds=40), None)])
def test_weeks_at_high_that_began_in_the_future_begin_now(high, ahead, first):
    assert high(T, elevated_since=T + ahead) == []
    with dbm.SessionLocal() as db:
        assert db.query(m.PortalUser).one().elevated_since == (first or T + ahead)
    assert high(T + timedelta(days=30, minutes=1)) == [30]


@pytest.mark.parametrize("ahead, tried", [(MONTH, [40]), (timedelta(seconds=40), []),
                                          (-timedelta(minutes=30), []), (-timedelta(hours=1), [40])])
def test_a_try_in_the_future_does_not_hold_the_next_one_back(high, ahead, tried):
    assert high(T, elevated_since=T - timedelta(days=40), escalation_attempted_at=T + ahead) == tried


# --- the sign-in limit ------------------------------------------------------------------------
def test_the_limit_is_over_after_a_minute_whatever_the_clock_did(monkeypatch):
    """Sixty tries in the last minute of a clock that was ahead refused an office until the next month."""
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 1)
    wall, runs = [T.timestamp() + MONTH.total_seconds()], [1_000.0]
    monkeypatch.setattr(middleware.time, "time", lambda: wall[0])
    monkeypatch.setattr(middleware, "_clock", lambda: runs[0])

    def tried() -> int:
        return TestClient(app, client=("192.0.2.9", 50000)).post(
            "/api/portal/auth/login", json={"email": "x@y.test", "password": "n"}).status_code
    assert [tried(), tried()] == [401, 429]
    wall[0], runs[0] = T.timestamp(), runs[0] + 61
    assert [tried(), tried()] == [401, 429]
