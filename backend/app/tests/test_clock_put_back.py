"""What was done while the server's clock was ahead is no "done lately" once it is right again (the final
security review, py-4 and critic-8; design call N3784). Every "at most once a day" and "at most three an hour"
is asked of rows with their time, and the question had no upper end: a row of next month counted as of this
hour for a month. The nightly recompute stored nothing, an employee's high-risk alert was "told within the
hour", and "Forgot password?" said that an email was on its way and sent none - for as long as the clock had
been ahead.

A row up to a minute ahead still counts: it is another process's, whose clock runs a little before this
one's."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app import countries
from app.accounts import upkeep
from app.api import routes_portal
from app.config import settings
from app.db import models as m
from app.main import app
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import make_user, sent_mail
from app.tests.test_portal_security_alerts import RITA, _alert, _employees
from app.tests.test_sign_in_watch import PORTAL_TOKEN

tid, clock = watch.tid, watch.clock          # their fixtures: Northwind with a portal token, a set clock
DAY = timedelta(days=1)
AHEAD, A_LITTLE = 30 * DAY, timedelta(seconds=40)
T = datetime(2026, 6, 16, 12, tzinfo=timezone.utc)


def _row(tenant_id, action, at, **detail):
    with base.SessionLocal() as s:
        s.add(m.AuditLog(tenant_id=tenant_id, actor="x", action=action, created_at=at, detail=detail))
        s.commit()


# --- the requests' own looks -------------------------------------------------------------------------------
@pytest.mark.parametrize("ahead, sent", [(AHEAD, True), (A_LITTLE, False), (-timedelta(minutes=30), False)])
def test_an_alert_told_in_the_future_does_not_hold_one_back_now(tid, clock, ahead, sent):
    make_user(tid, "org_admin")
    _employees(tid, (RITA, True))
    _row(tid, routes_portal.ALERT_ACTION, clock[0] + ahead, email=RITA, kind="copied_device", admins=1)
    said = _alert(tid).json()
    assert said == ({"status": "sent", "admins": 1} if sent
                    else {"status": "throttled", "admins": 0, "why": "hour"})


def test_the_days_alerts_told_in_the_future_spend_nothing_of_today(tid, clock):
    make_user(tid, "org_admin")
    _employees(tid, (RITA, True))
    for i in range(routes_portal.ALERTS_A_DAY):
        _row(tid, routes_portal.ALERT_ACTION, clock[0] + AHEAD, email=f"p{i}@x.test", kind="copied_device")
    assert _alert(tid).json()["status"] == "sent"


@pytest.mark.parametrize("ahead, status", [(AHEAD, "sent"), (A_LITTLE, "throttled"), (-DAY / 2, "throttled")])
def test_the_portals_summary_of_a_day_in_the_future_is_not_todays(tid, clock, ahead, status):
    make_user(tid, "org_admin")
    _row(tid, routes_portal.SUMMARY_ACTION, clock[0] + ahead)
    r = TestClient(app).post(f"/api/v1/tenants/{tid}/portal/review-summary",
                             headers={"X-Portal-Token": PORTAL_TOKEN},
                             json={"entries": 2, "employees": 1, "high": 0})
    assert (r.status_code, r.json()["status"]) == (200, status), r.text


@pytest.mark.parametrize("ahead, mails", [(AHEAD, 1), (A_LITTLE, 0), (-timedelta(minutes=10), 0)])
def test_links_asked_for_in_the_future_do_not_use_up_this_hours(tid, dev_mail, ahead, mails):
    from app.api.routes_account import FORGOT_PER_HOUR, SELF_SERVICE
    user = make_user(tid, "operator")
    now = datetime.now(timezone.utc)
    with base.SessionLocal() as s:
        s.add_all(m.AccountLink(user_id=user["id"], purpose=m.LinkPurpose.reset, token_hash=str(i) * 64,
                                created_by=SELF_SERVICE, created_at=now + ahead, expires_at=now + ahead + DAY)
                  for i in range(FORGOT_PER_HOUR))
        s.commit()
    r = TestClient(app).post("/api/v1/account/forgot", json={"email": user["email"]})
    assert r.status_code == 202
    from app.mail import mailer
    assert mailer.wait_until_sent()
    assert len(sent_mail(user["email"])) == mails


# --- the upkeep's claims -----------------------------------------------------------------------------------
@pytest.mark.parametrize("ahead, said", [(AHEAD, 1), (A_LITTLE, 0), (-DAY / 2, 0)])
def test_an_organisations_lines_said_in_the_future_are_said_today(tid, clock, monkeypatch, ahead, said):
    monkeypatch.setattr(countries, "_table", None)
    monkeypatch.setattr(upkeep, "_now", lambda: clock[0])
    make_user(tid, "org_admin")
    with base.SessionLocal() as s:
        s.add(m.SignInCountries(tenant_id=tid, mode=m.CountryMode.alert, countries=["FR"],
                                time_zone="Europe/Paris"))
        s.commit()
    _row(tid, upkeep.COUNTRY_CLAIM, clock[0] + ahead)
    assert upkeep.summarise(clock[0]) == said


@pytest.mark.parametrize("ahead, sent", [(AHEAD, 1), (A_LITTLE, 0), (-timedelta(minutes=30), 0)])
def test_a_delayed_email_told_in_the_future_does_not_hold_back_todays(tid, clock, dev_mail, monkeypatch,
                                                                      ahead, sent):
    monkeypatch.setattr(upkeep, "_now", lambda: clock[0])
    user = make_user(tid, "operator")
    with base.SessionLocal() as s:
        for told, due, age in ((clock[0] + ahead, None, DAY), (None, clock[0], timedelta(minutes=30))):
            s.add(m.SignInEvent(user_id=user["id"], kind=m.SignInEventKind.bad_code,
                                app=m.SessionApp.portal_admin, created_at=clock[0] - age, notified_at=told,
                                notify_after=due))
        s.commit()
    assert upkeep.deliver(clock[0]) == sent


# --- the nightly recompute and the job's own times ---------------------------------------------------------
@pytest.fixture
def server(fresh_db, monkeypatch):
    """A server's clock to move (`at[0]`), the nightly step on, and what its other daily steps did."""
    at, ran = [T], []
    monkeypatch.setattr(upkeep, "_now", lambda: at[0])
    monkeypatch.setattr(upkeep, "_failures", {})
    monkeypatch.setattr(settings, "NIGHTLY_RECOMPUTE", True)
    monkeypatch.setattr(settings, "NIGHTLY_RECOMPUTE_AT", "02:00")
    monkeypatch.setattr(upkeep, "cleanup", lambda now: ran.append(("cleanup", now)) or {})
    monkeypatch.setattr(upkeep, "summarise", lambda now: ran.append(("summary", now)) or 0)
    with base.SessionLocal() as s:
        t = m.Tenant(name="Acme")
        s.add(t)
        s.flush()
        c = m.Campaign(tenant_id=t.id, name="C", tier=2, attack_vector=m.AttackVector.credential_harvest,
                       created_at=T)
        e = m.Employee(tenant_id=t.id, full_name="Ann", email="ann@acme.example", department="F",
                       job_title="C")
        s.add_all([c, e])
        s.flush()
        for kind in (m.EventType.opened, m.EventType.clicked, m.EventType.submitted):
            s.add(m.InteractionEvent(tenant_id=t.id, campaign_id=c.id, employee_id=e.id, event_type=kind,
                                     occurred_at=T))
        s.commit()
    return at, ran


def _run(at, job, when) -> float:
    """The server's clock reads `when`: the job runs. The score it leaves."""
    at[0] = when
    job.run_once(when)
    with base.SessionLocal() as s:
        return round(s.query(m.EmployeeScoreRow.hrs).scalar(), 1)


def _job(started):
    return upkeep.Job(started=started, zone=timezone.utc)


def test_the_nightly_recompute_goes_on_once_the_clock_is_right_again(server):
    """By hand: 61.1 on the day; a day later 61.1 x 0.5 ** (1 / 180) = 60.9; 180 days ahead half of it."""
    at, _ = server
    job = _job(T - DAY)
    assert _run(at, job, T) == 61.1
    assert _run(at, job, T + 180 * DAY) == 30.6                         # 61.1 / 2 = 30.55
    assert _run(at, job, T + DAY) == 60.9                               # it stayed 30.6 for 179 nights
    assert _run(at, job, T + 2 * DAY) == 60.6                           # 61.1 x 0.5 ** (2 / 180)


def test_a_server_started_while_the_clock_was_ahead_goes_on_too(server):
    at, ran = server
    job = _job(T + 180 * DAY)
    assert _run(at, job, T + 180 * DAY + timedelta(minutes=5)) == 30.5  # 61.1 x 0.5 ** (180.003 / 180)
    ran.clear()
    job.run_once(T + DAY)                                               # its first minute, counted anew
    assert _run(at, job, T + DAY + timedelta(minutes=5)) == 60.9
    assert [what for what, _ in ran] == ["cleanup", "summary"]


def test_the_cleanup_and_the_summary_run_on_the_day_the_clock_is_right_again(server):
    at, ran = server
    job = _job(T - DAY)
    for when in (T, T + AHEAD, T + timedelta(hours=1), T + timedelta(hours=2), T + DAY + timedelta(hours=2)):
        _run(at, job, when)
    assert [(what, when - T) for what, when in ran] == [
        (what, after) for after in (timedelta(0), AHEAD, timedelta(hours=1), DAY + timedelta(hours=2))
        for what in ("cleanup", "summary")]


def test_a_clock_a_few_seconds_back_changes_nothing(server):
    """A time server's small correction is no clock that was ahead."""
    at, ran = server
    job = _job(T - DAY)
    _run(at, job, T)
    _run(at, job, T - A_LITTLE)
    assert len(ran) == 2


def test_a_night_another_process_just_did_is_not_done_again(server, monkeypatch):
    """Its run began after this one's: its row is later than this run's own moment, and no future one."""
    at, _ = server
    with base.SessionLocal() as s:
        tenant = s.query(m.Tenant.id).scalar()
    _row(tenant, upkeep.NIGHTLY, T + timedelta(minutes=20))
    at[0] = T + timedelta(minutes=21)                                   # this run has gone on since T
    _job(T - DAY)._nightly(T)
    with base.SessionLocal() as s:
        assert s.query(m.EmployeeScoreRow).count() == 0


def test_a_failure_said_in_the_future_does_not_keep_todays_silent(server, monkeypatch):
    said = []
    monkeypatch.setattr(upkeep.log, "error", lambda *a, **kw: said.append(a))
    for when in (T, T + AHEAD, T + timedelta(hours=1), T + timedelta(hours=2)):
        upkeep._failed("a step", when, "Broken")
    assert len(said) == 3


def test_a_wal_said_and_emptied_in_the_future_is_said_again(server, monkeypatch):
    at, _ = server
    said = []
    monkeypatch.setattr(upkeep.log, "warning", lambda *a, **kw: said.append(a))
    job = _job(T - DAY)
    job.wal_emptied, job.wal_said = T + AHEAD, T + AHEAD
    monkeypatch.setattr(upkeep, "checkpoint", lambda now: False)
    _run(at, job, T + upkeep.WAL_STUCK)
    assert len(said) == 1
