"""An employee's reset links and notices after the portal's clock was ahead (critic-8, the part in the
accounts' files; design call N3784; test_clock_put_back.py is the rest)."""
from datetime import datetime, timedelta, timezone

import pytest

import app.db as dbm
from app import models as m
from app import sessions
from app.accounts import sign_in_watch
from app.tests import test_forgot as f
from app.tests.accounts import make_employee

mail_env = f.mail_env
MOMENTS = pytest.mark.parametrize("ahead, counts", [
    (timedelta(days=30), False), (timedelta(seconds=40), True), (-timedelta(minutes=10), True)])


@MOMENTS
def test_links_asked_for_in_the_future_do_not_use_up_this_hours(client, fake_pa, ahead, counts):
    """Three of them, and "Forgot password?" said that an email was on its way and sent none."""
    make_employee(fake_pa, "ann@acme.test")
    at = datetime.now(timezone.utc) + ahead
    with dbm.SessionLocal() as db:
        db.add_all(m.AccountLink(email="ann@acme.test", purpose="reset", token_hash=str(i) * 64,
                                 created_at=at, expires_at=at + timedelta(hours=1)) for i in range(3))
        db.commit()
    assert f._forgot(client, "ann@acme.test").status_code == 202
    assert len(f._mail()) == (0 if counts else 1)


@MOMENTS
def test_a_notice_of_the_future_is_not_told_lately(fake_pa, ahead, counts):
    ann, now = make_employee(fake_pa, "ann@acme.test"), sessions._now()
    with dbm.SessionLocal() as db:
        for kind, detail in (("new_device", None), ("outside_country", {"outside": ["FR"]})):
            db.add(m.PortalSignInEvent(user_id=ann, kind=kind, created_at=now + ahead,
                                       notified_at=now + ahead, detail=detail))
        db.add_all(m.PortalSignInEvent(user_id=ann, kind="outside_country", session_id="s1",
                                       created_at=now + ahead)
                   for _ in range(sign_in_watch.OUTSIDE_PER_SESSION_HOUR))
        db.commit()
        since = now - timedelta(hours=1)
        assert sign_in_watch._mailed_since(db, ann, "new_device", since) is counts
        assert sign_in_watch._told_of(db, ann, "outside_country", since, ["FR"]) is counts
        assert sign_in_watch._session_full(db, ann, "s1", now) is counts
