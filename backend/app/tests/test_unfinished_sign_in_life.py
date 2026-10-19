"""An unfinished sign-in lasts its own time - IDLE is not its limit (Phase
6b review FX24 / P5).

Nothing ever touches an unfinished sign-in (no request counts as activity
before the second step is done), so the idle rule ended it IDLE after the
password - a set-up sign-in lived min(ENROL_FOR, IDLE), the same 30 minutes
today only by chance. Its own end (PENDING_FOR, ENROL_FOR) is now its only
limit; a session still ends IDLE after its last request.
"""
from datetime import datetime, timedelta, timezone

import pytest

import app.db.base as base
from app.accounts import sessions
from app.db import models as m
from app.tests.accounts import make_user

T0 = datetime(2026, 10, 10, 9, 0, tzinfo=timezone.utc)


def _issue(user, stage):
    with base.SessionLocal() as s:
        token, row = sessions.issue(s, user["id"], m.SessionApp.console, stage=stage, now=T0)
        s.commit()
        return token, row.id


def _find(token, at, stages):
    with base.SessionLocal() as s:
        return sessions.find(s, token, m.SessionApp.console, now=T0 + at, stages=stages).id


@pytest.mark.parametrize("stage", [m.SessionStage.enrol, m.SessionStage.pending])
def test_an_unfinished_sign_in_lasts_its_own_time_even_past_idle(fresh_db, monkeypatch, stage):
    monkeypatch.setitem(sessions._LIFE, stage, sessions.IDLE + timedelta(minutes=15))
    user = make_user(None, "super_admin", two_step=stage == m.SessionStage.pending)
    token, sid = _issue(user, stage)
    assert _find(token, sessions.IDLE + timedelta(minutes=10), (stage,)) == sid     # past IDLE: still on
    with pytest.raises(sessions.Ended) as ended:
        _find(token, sessions.IDLE + timedelta(minutes=15), (stage,))
    assert ended.value.code == sessions.EXPIRED                                     # its own end


def test_a_session_still_ends_idle_after_its_last_request(fresh_db):
    user = make_user(None, "super_admin")
    token, sid = _issue(user, m.SessionStage.active)
    assert _find(token, sessions.IDLE - timedelta(seconds=1), sessions.ACTIVE_ONLY) == sid
    with pytest.raises(sessions.Ended) as ended:
        _find(token, sessions.IDLE, sessions.ACTIVE_ONLY)
    assert ended.value.code == sessions.IDLE_OUT
