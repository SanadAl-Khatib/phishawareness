"""An administrator's reset on a busy database (Phase 6b review FX22 / P2).

A directory sync or a roster import holds SQLite's write lock for its whole
run. A reset of someone's two-step sign-in waited about half a minute behind
it and then answered 500 without Retry-After. Now it waits as long as a
sign-in does (two_step.SIGN_IN_WAIT_MS) and says the server is busy - 503
with Retry-After - with nothing reset, counted or spent: the same code works
a moment later.
"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.accounts import mfa, sessions, totp
from app.api import two_step
from app.db import models as m
from app.main import app
from app.tests.accounts import make_user, sign_in


@pytest.fixture
def world(fresh_db, dev_mail, monkeypatch):
    now = [datetime(2026, 10, 10, 9, 0, 15, tzinfo=timezone.utc)]
    monkeypatch.setattr(sessions, "_now", lambda: now[0])
    monkeypatch.setattr(mfa, "_now", lambda: now[0])
    monkeypatch.setattr(totp, "_time", lambda: now[0].timestamp())
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Northwind")
        s.add(tenant)
        s.commit()
        tid = tenant.id
    return {"tid": tid, "now": now, "engine": fresh_db,
            "boss": make_user(tid, "org_admin"), "op": make_user(tid, "operator")}


def test_a_busy_database_is_said_so_and_resets_nothing(world, monkeypatch):
    boss, op = world["boss"], world["op"]
    world["now"][0] += timedelta(seconds=30)
    browser = TestClient(app)
    sign_in(browser, boss["email"], boss["password"])
    world["now"][0] += timedelta(seconds=30)
    code = {"code": totp.code_at(boss["totp_secret"], totp.step_at())}
    url = f"/api/v1/tenants/{world['tid']}/manage/users/{op['id']}/reset-two-step"
    headers = {"X-CSRF-Token": browser.cookies["pa_csrf"]}
    monkeypatch.setattr(two_step, "SIGN_IN_WAIT_MS", 300)
    with world["engine"].connect() as holder:
        holder.exec_driver_sql("BEGIN IMMEDIATE")          # a roster import holds the write lock
        r = browser.post(url, json=code, headers=headers)
        holder.exec_driver_sql("ROLLBACK")
    assert (r.status_code, r.headers.get("Retry-After")) == (503, "5")
    assert r.json() == {"detail": "The server is busy - try again in a moment."}
    with base.SessionLocal() as s:
        assert mfa.is_set_up(s, op["id"])                   # nothing reset
        assert s.query(m.UserTotp).filter_by(user_id=boss["id"]).one().failed_count == 0
        assert s.query(m.AuditLog).filter_by(action="reset_two_step").count() == 0
    again = browser.post(url, json=code, headers=headers)  # the code was not spent
    assert (again.status_code, again.json()) == (200, {"reset": op["id"]})
