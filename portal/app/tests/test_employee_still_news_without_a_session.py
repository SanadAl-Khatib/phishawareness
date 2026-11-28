"""An employee's delayed sign-in event with no session (FX58): sign_in_watch.still_news
reads the session only when the event has one. Before, it asked for the session by a NULL
id, and SQLAlchemy warned "fully NULL primary key identity cannot load any object"
(SAWarning, which a later release may raise; CI's log showed it for
test_employee_delayed_email_backs_off.py) - here that warning is an error, made so by the
test itself: the suites run with pytest's warnings plugin off (-p no:warnings), which
would drop a filterwarnings mark. The sign-in watch writes network_paused and unfinished
with their session, so only such a row - a test's, or one written by hand - has none; it
is answered as before: a paused network is still news, an unfinished sign-in with no
session to show for it is not. The backend's twin is test_still_news_without_a_session.py."""
import warnings
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.exc import SAWarning

import app.db as dbm
from app import models as m
from app.accounts import sign_in_watch
from app.tests.accounts import make_employee

NOW = datetime(2026, 11, 10, 9, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize(("kind", "news"), [(sign_in_watch.NETWORK_PAUSED_KIND, True),
                                            (sign_in_watch.UNFINISHED_KIND, False)])
def test_an_event_without_a_session_is_answered_without_asking_for_one(fake_pa, kind, news):
    user_id = make_employee(fake_pa, "ann@acme.test")
    with dbm.SessionLocal() as db:
        row = m.PortalSignInEvent(user_id=user_id, kind=kind, session_id=None,
                                  detail={"step": "code"} if kind == sign_in_watch.UNFINISHED_KIND else None,
                                  ua_family="Chrome on Windows", ip_prefix="203.0.113.0/24",
                                  created_at=NOW - timedelta(minutes=20),
                                  notify_after=NOW - timedelta(minutes=5))
        db.add(row)
        db.flush()
        with warnings.catch_warnings():
            warnings.simplefilter("error", SAWarning)
            answer = sign_in_watch.still_news(db, row)
    assert answer is news
