"""A sign-in in two steps (Phase 6b step 4; decision "2FA"): between the
password and the code a sign-in is UNFINISHED - a session row in the pending
stage (the code is still to come) or the enrol stage (two-step sign-in is
still to be set up). app/accounts/sessions.py: such a row lives minutes, opens
nothing, gets a few tries, and is completed into a new, active session with a
new token. The clock is passed in (`now=`).
"""
from datetime import datetime, timedelta, timezone

import pytest

import app.db.base as base
from app.accounts import sessions
from app.db import models as m
from app.tests import mfa_cases
from app.tests.accounts import make_user
from app.timeutil import as_utc

T = datetime(2026, 10, 10, 9, 0, tzinfo=timezone.utc)
MIN, SEC = timedelta(minutes=1), timedelta(seconds=1)
CONSOLE, PORTAL = m.SessionApp.console, m.SessionApp.portal_admin
PENDING, ENROL, ACTIVE = m.SessionStage.pending, m.SessionStage.enrol, m.SessionStage.active
FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:131.0) Gecko/20100101 Firefox/131.0"
CHROME = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
          "Chrome/129.0.0.0 Safari/537.36")


@pytest.fixture
def db(fresh_db):
    s = base.SessionLocal()
    yield s
    s.close()


@pytest.fixture
def user(fresh_db):
    return make_user(None, "super_admin")


def _issue(db, user, stage, app=CONSOLE, at=T, **kw):
    token, row = sessions.issue(db, user["id"], app, stage=stage, now=at, **kw)
    db.commit()
    return token, row


def _ended(db, token, at, app=CONSOLE, stages=None) -> str:
    with pytest.raises(sessions.Ended) as caught:
        sessions.find(db, token, app, now=at, stages=stages or sessions.UNFINISHED)
    return caught.value.code


def _live(db, token, at, app=CONSOLE, stages=None):
    return sessions.find(db, token, app, now=at, stages=stages or sessions.UNFINISHED)


# --- how long --------------------------------------------------------------------
def test_an_unfinished_sign_in_lives_minutes_a_finished_one_hours(db, user):
    assert (sessions.PENDING_FOR, sessions.ENROL_FOR, sessions.ABSOLUTE) == (
        5 * MIN, 30 * MIN, timedelta(hours=8))
    assert sessions.UNFINISHED == (PENDING, ENROL)
    for stage, life in ((PENDING, 5 * MIN), (ENROL, 30 * MIN), (ACTIVE, timedelta(hours=8))):
        _, row = _issue(db, user, stage)
        assert as_utc(row.expires_at) == T + life


@pytest.mark.parametrize("stage, life", [(PENDING, 5 * MIN), (ENROL, 30 * MIN)])
def test_an_unfinished_sign_in_ends_by_itself(db, user, stage, life):
    token, row = _issue(db, user, stage)
    assert _live(db, token, T + life - SEC).id == row.id
    assert _ended(db, token, T + life) == sessions.EXPIRED


# --- completing ------------------------------------------------------------------
def test_completing_a_sign_in_gives_a_new_token_and_ends_the_unfinished_one(db, user):
    token, pending = _issue(db, user, PENDING, ip="203.0.113.9", ua=FIREFOX)
    at = T + MIN
    new_token, active = sessions.promote(db, pending.id, ip="198.51.100.7", ua=CHROME, now=at)
    db.commit()
    assert new_token != token and new_token.startswith("pas_")
    assert (active.stage, active.app, active.user_id) == (ACTIVE, CONSOLE, user["id"])
    assert active.id != pending.id
    assert (as_utc(active.created_at), as_utc(active.expires_at)) == (at, at + timedelta(hours=8))
    assert (active.ip, active.ua_family) == ("198.51.100.7", "Chrome on Windows")
    assert sessions.find(db, new_token, CONSOLE, now=at).id == active.id
    # the unfinished one is over, whatever is asked of its token - no session
    # is ever reached with the token that existed before the code was typed
    assert _ended(db, token, at) == sessions.COMPLETED
    assert _ended(db, token, at, stages=sessions.ACTIVE_ONLY) == sessions.SIGNED_OUT
    db.refresh(pending)
    assert (pending.stage, as_utc(pending.revoked_at), pending.replaced_by) == (
        PENDING, at, active.id)


def test_an_enrolment_is_completed_the_same_way(db, user):
    token, enrol = _issue(db, user, ENROL)
    new_token, active = sessions.promote(db, enrol.id, now=T + MIN)
    db.commit()
    assert active.stage == ACTIVE and sessions.find(db, new_token, CONSOLE, now=T + MIN)
    assert _ended(db, token, T + MIN) == sessions.COMPLETED
    # ... in the app the sign-in was for
    _, portal = _issue(db, user, PENDING, app=PORTAL)
    portal_token, portal_session = sessions.promote(db, portal.id, now=T + MIN)
    db.commit()
    assert portal_session.app == PORTAL
    assert sessions.find(db, portal_token, PORTAL, now=T + MIN).id == portal_session.id
    assert sessions.find(db, new_token, CONSOLE, now=T + MIN).id == active.id   # the console's stays


def test_only_a_completed_sign_in_ends_the_earlier_session(db, user):
    """The newest sign-in wins - once it is FINISHED: knowing the password
    alone signs nobody out."""
    old_token, old = _issue(db, user, ACTIVE)
    _, pending = _issue(db, user, PENDING, at=T + MIN)
    assert sessions.find(db, old_token, CONSOLE, now=T + MIN).id == old.id
    _, active = sessions.promote(db, pending.id, now=T + 2 * MIN)
    db.commit()
    with pytest.raises(sessions.Ended) as caught:
        sessions.find(db, old_token, CONSOLE, now=T + 2 * MIN)
    assert caught.value.code == sessions.SIGNED_IN_ELSEWHERE
    assert sessions.where_signed_in(db, caught.value.session)["at"] == (T + 2 * MIN).isoformat()
    db.refresh(old)
    assert old.replaced_by == active.id


def test_completing_a_sign_in_ends_the_persons_other_unfinished_ones(db, user):
    """Someone else who knows the password may have a sign-in waiting at the
    code or the set-up step: when the owner finishes theirs, those are over -
    in every app; other people's are not touched."""
    other = make_user(None, "super_admin")
    t_enrol, _ = _issue(db, user, ENROL)
    t_pending, _ = _issue(db, user, PENDING)
    t_portal, _ = _issue(db, user, PENDING, app=PORTAL)
    t_other, others = _issue(db, other, PENDING)
    t_spent, spent = _issue(db, user, PENDING)
    assert sessions.miss(db, spent.id, 1, now=T) is True     # over already, for its own reason
    _, mine = _issue(db, user, ENROL)
    at = T + MIN
    sessions.promote(db, mine.id, now=at)
    db.commit()
    assert _ended(db, t_spent, at) == sessions.TOO_MANY_CODES
    db.refresh(spent)
    assert as_utc(spent.revoked_at) == T
    assert _ended(db, t_enrol, at) == sessions.SUPERSEDED
    assert _ended(db, t_pending, at) == sessions.SUPERSEDED
    assert _ended(db, t_portal, at, app=PORTAL) == sessions.SUPERSEDED
    assert _live(db, t_other, at).id == others.id
    ended = db.query(m.AuthSession).filter_by(revoked_reason=sessions.SUPERSEDED).all()
    assert {as_utc(row.revoked_at) for row in ended} == {at} and len(ended) == 3


def test_only_a_live_unfinished_sign_in_can_be_completed(db, user):
    def refused(session_id, at=T):
        with pytest.raises(sessions.Ended) as caught:
            sessions.promote(db, session_id, now=at)
        db.rollback()
        return caught.value.code

    _, ended = _issue(db, user, PENDING)
    sessions.revoke(db, ended.id, sessions.PASSWORD_CHANGED, now=T)
    db.commit()
    assert refused(ended.id) == sessions.PASSWORD_CHANGED
    _, late = _issue(db, user, PENDING)
    assert refused(late.id, T + 5 * MIN) == sessions.EXPIRED
    _, finished = _issue(db, user, ACTIVE)
    assert refused(finished.id) == sessions.SIGNED_OUT        # not an unfinished sign-in
    assert refused("no-such-session") == sessions.SIGNED_OUT
    assert refused(None) == sessions.SIGNED_OUT
    live = db.query(m.AuthSession).filter_by(user_id=user["id"], stage=ACTIVE, revoked_at=None)
    assert [row.id for row in live] == [finished.id]         # nothing was issued


# --- tries -----------------------------------------------------------------------
def test_a_sign_in_ends_at_its_last_try(db, user):
    token, row = _issue(db, user, PENDING)
    for n in range(1, 5):
        assert sessions.miss(db, row.id, 5, now=T + n * SEC) is False
        db.commit()
        assert _live(db, token, T + n * SEC).mfa_failures == n
    assert sessions.miss(db, row.id, 5, now=T + 5 * SEC) is True
    db.commit()
    assert _ended(db, token, T + 5 * SEC) == sessions.TOO_MANY_CODES
    db.refresh(row)
    assert (row.mfa_failures, as_utc(row.revoked_at)) == (5, T + 5 * SEC)
    # ended is ended: nothing more is counted, and when it ended stays
    assert sessions.miss(db, row.id, 5, now=T + 9 * SEC) is True
    db.commit()
    db.refresh(row)
    assert (row.mfa_failures, as_utc(row.revoked_at)) == (5, T + 5 * SEC)


def test_a_sign_ins_tries_are_its_own(db, user):
    _, first = _issue(db, user, PENDING)
    token, second = _issue(db, user, PENDING)
    for n in range(5):
        sessions.miss(db, first.id, 5, now=T + n * SEC)
    db.commit()
    assert _live(db, token, T + MIN).mfa_failures == 0
    assert sessions.miss(db, "no-such-session", 5, now=T) is True     # nothing to try on
    # ... and a finished session is no unfinished sign-in: never counted, never ended
    signed_in, active = _issue(db, user, ACTIVE)
    assert sessions.miss(db, active.id, 1, now=T) is True
    db.commit()
    assert sessions.find(db, signed_in, CONSOLE, now=T).mfa_failures == 0


def test_a_sign_in_that_ended_otherwise_keeps_its_reason(db, user):
    token, row = _issue(db, user, PENDING)
    sessions.revoke(db, row.id, sessions.PASSWORD_CHANGED, now=T + SEC)
    db.commit()
    assert sessions.miss(db, row.id, 1, now=T + 2 * SEC) is True
    db.commit()
    assert _ended(db, token, T + 2 * SEC) == sessions.PASSWORD_CHANGED
    db.refresh(row)
    assert (row.mfa_failures, as_utc(row.revoked_at)) == (0, T + SEC)


# --- at the same moment ------------------------------------------------------------
@pytest.mark.parametrize("case", mfa_cases.SIGN_INS_AT_ONCE, ids=lambda case: case.__name__)
def test_at_the_same_moment(case, fresh_db, monkeypatch):
    """Two requests completing or missing ONE unfinished sign-in
    (app/tests/mfa_cases.py; test_postgres.py runs the same on Postgres)."""
    case(monkeypatch)
