"""The sign-in notices after the server's clock was ahead (critic-8 and py-4, the part in the accounts' files;
design call N3784; test_clock_put_back.py is the rest): what was told or listed next month holds back nothing
now, and what was told seconds ahead still does."""
from datetime import timedelta

import pytest

import app.db.base as base
from app.accounts import sign_in_watch, wrong_passwords
from app.api import routes_auth
from app.db import models as m
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import make_user

tid, clock = watch.tid, watch.clock
K = m.SignInEventKind
MOMENTS = pytest.mark.parametrize("ahead, counts", [
    (timedelta(days=30), False), (timedelta(seconds=40), True), (-timedelta(minutes=10), True)])


def _event(user, at, kind, **values):
    with base.SessionLocal() as s:
        s.add(m.SignInEvent(user_id=user["id"], kind=kind, app=m.SessionApp.console, created_at=at,
                            notified_at=at, **values))
        s.commit()


@MOMENTS
def test_a_notice_of_the_future_is_not_told_lately(tid, clock, ahead, counts):
    user, now = make_user(tid, "operator"), clock[0]
    _event(user, now + ahead, K.new_device)
    _event(user, now + ahead, K.outside_country, detail={"outside": ["FR"]})
    since = now - timedelta(hours=1)
    with base.SessionLocal() as s:
        assert sign_in_watch._mailed_since(s, user["id"], K.new_device, since) is counts
        assert sign_in_watch._told_of(s, user["id"], K.outside_country, since, ["FR"]) is counts


@MOMENTS
def test_a_sessions_events_of_the_future_do_not_fill_its_hour(tid, clock, ahead, counts):
    user, now = make_user(tid, "operator"), clock[0]
    for _ in range(sign_in_watch.OUTSIDE_PER_SESSION_HOUR):
        _event(user, now + ahead, K.outside_country, session_id="s1")
    with base.SessionLocal() as s:
        assert sign_in_watch._session_full(s, user["id"], "s1", now) is counts


@MOMENTS
def test_a_widening_of_the_future_is_not_told_today(tid, clock, ahead, counts):
    with base.SessionLocal() as s:
        s.add(m.AuditLog(tenant_id=tid, actor="x", action=routes_auth.WIDER_ACTION,
                         created_at=clock[0] + ahead))
        s.commit()
        assert len(routes_auth._widened(s, tid, clock[0])) == counts


@MOMENTS
def test_heavy_guessing_listed_in_the_future_is_listed_again(tid, clock, monkeypatch, ahead, counts):
    user, now = make_user(tid, "operator"), clock[0]
    _event(user, now + ahead, K.heavy_guessing, listed_at=now + ahead)
    _event(user, now, K.wrong_password, count=wrong_passwords.HEAVY)
    minute = type("Minute", (), {"family": None, "network": None})()
    with base.SessionLocal() as s:
        wrong_passwords._heavy_guessing(s, user["id"], now, m.SessionApp.console, minute, now)
        s.commit()
        listed = s.query(m.SignInEvent).filter_by(user_id=user["id"], kind=K.heavy_guessing).count()
        assert listed == 2 - counts
