"""Server-side sign-in sessions (Phase 6a-1; audit H1; decision "Sessions"):
app/accounts/sessions.py on a migrated SQLite file. The clock is passed in
(`now=`) - the module never reads it when told the time.
"""
import hashlib
import hmac
import logging
import time
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import event, text
from sqlalchemy.orm.attributes import set_committed_value

import app.db.base as base
from app.accounts import sessions
from app.config import settings
from app.db import models as m
from app.tests.accounts import make_user

T = datetime(2026, 10, 8, 9, 0, tzinfo=timezone.utc)
CONSOLE, PORTAL = m.SessionApp.console, m.SessionApp.portal_admin
FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:131.0) Gecko/20100101 Firefox/131.0"


@pytest.fixture
def db(fresh_db):
    s = base.SessionLocal()
    yield s
    s.close()


@pytest.fixture
def user(fresh_db):
    return make_user(None, "super_admin")


def _issue(db, user, app=CONSOLE, at=T, **kw):
    token, row = sessions.issue(db, user["id"], app, now=at, **kw)
    db.commit()
    return token, row


def _ended(db, token, app=CONSOLE, at=T, **kw) -> str:
    with pytest.raises(sessions.Ended) as caught:
        sessions.find(db, token, app, now=at, **kw)
    return caught.value.code


def test_the_database_keeps_only_a_keyed_hash_of_the_token(db, user):
    token, row = _issue(db, user, ip="203.0.113.9", ua=FIREFOX)
    assert token.startswith("pas_") and len(token) == 4 + 43
    keyed = hmac.new(settings.SECRET_KEY.encode(), token.encode(), hashlib.sha256).hexdigest()
    assert row.token_hash == keyed != hashlib.sha256(token.encode()).hexdigest()
    with base.engine.connect() as c:
        stored = [str(v) for r in c.execute(text("SELECT * FROM auth_sessions")) for v in r]
    assert not [v for v in stored if token[4:] in v]
    assert sessions.find(db, token, CONSOLE, now=T).id == row.id


def test_a_new_secret_key_ends_every_session(db, user, monkeypatch):
    token, _ = _issue(db, user)
    monkeypatch.setattr(settings, "SECRET_KEY", "another-signing-key-0123456789abcdefgh")
    assert _ended(db, token) == "signed_out"


def test_a_session_ends_after_30_minutes_without_a_request(db, user):
    token, _ = _issue(db, user)
    assert sessions.find(db, token, CONSOLE, now=T + timedelta(minutes=29, seconds=59))
    assert _ended(db, token, at=T + timedelta(minutes=30, seconds=1)) == "idle"


def test_a_session_ends_8_hours_after_sign_in_however_busy(db, user):
    token, row = _issue(db, user)
    for minutes in range(20, 8 * 60, 20):          # a request every 20 minutes, to 7:40
        at = T + timedelta(minutes=minutes)
        sessions.touch(db, sessions.find(db, token, CONSOLE, now=at), now=at)
    assert sessions.find(db, token, CONSOLE, now=T + timedelta(hours=7, minutes=59, seconds=59))
    assert _ended(db, token, at=T + timedelta(hours=8, seconds=1)) == "expired"


def test_last_seen_is_written_at_most_once_a_minute_and_committed_at_once(db, user):
    token, row = _issue(db, user)
    writes = []

    def count(_conn, _cursor, statement, *_):
        if statement.lstrip().upper().startswith("UPDATE AUTH_SESSIONS"):
            writes.append(statement)
    event.listen(base.engine, "before_cursor_execute", count)
    try:
        done = [sessions.touch(db, sessions.find(db, token, CONSOLE, now=T + s), now=T + s)
                for s in (timedelta(seconds=10), timedelta(seconds=59),
                          timedelta(seconds=61), timedelta(seconds=90))]
    finally:
        event.remove(base.engine, "before_cursor_execute", count)
    assert done == [False, False, True, False] and len(writes) == 1
    db.rollback()                              # the request's own work is undone ...
    with base.engine.connect() as c:           # ... the touch is not
        seen = c.execute(text("SELECT last_seen_at FROM auth_sessions WHERE id = :i"),
                         {"i": row.id}).scalar()
    assert str(seen).startswith("2026-10-08 09:01:01")


class _Records(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        self.lines.append((record.levelno, record.getMessage()))


def test_a_touch_that_cannot_be_written_is_logged_and_the_request_goes_on(db, user, fresh_db):
    token, row = _issue(db, user)
    later = T + timedelta(minutes=5)
    found = sessions.find(db, token, CONSOLE, now=later)
    told = _Records()
    sessions.log.addHandler(told)
    holder = fresh_db.connect()
    holder.exec_driver_sql("BEGIN IMMEDIATE")              # a long writer holds the lock
    try:
        started = time.monotonic()
        assert sessions.touch(db, found, now=later) is False
        waited = time.monotonic() - started    # TOUCH_WAIT_MS, not the engine's 30 s
    finally:
        holder.rollback()
        holder.close()
        sessions.log.removeHandler(told)
    assert waited < 5
    assert [level for level, _ in told.lines] == [logging.WARNING]
    assert "last seen" in told.lines[0][1] and row.id in told.lines[0][1]
    assert sessions.find(db, token, CONSOLE, now=later)      # the session still works


def test_after_a_failed_touch_the_session_does_not_wait_again_for_a_while(db, user, fresh_db):
    """Review FX2 (F4/D3): while a long writer held the lock, EVERY request of
    the session waited TOUCH_WAIT_MS and logged a warning; now one tries and
    the next ones skip until TOUCH_RETRY has passed."""
    token, row = _issue(db, user)
    later = T + timedelta(minutes=5)
    soon = later + timedelta(seconds=5)
    told = _Records()
    sessions.log.addHandler(told)
    holder = fresh_db.connect()
    holder.exec_driver_sql("BEGIN IMMEDIATE")              # a long writer holds the lock
    try:
        assert sessions.touch(db, sessions.find(db, token, CONSOLE, now=later), now=later) is False
        again = sessions.find(db, token, CONSOLE, now=soon)
        started = time.monotonic()
        assert sessions.touch(db, again, now=soon) is False
        assert time.monotonic() - started < 0.2            # no second wait
    finally:
        holder.rollback()
        holder.close()
        sessions.log.removeHandler(told)
    assert len(told.lines) == 1                            # one warning, not one per request
    retry = later + sessions.TOUCH_RETRY
    assert sessions.touch(db, sessions.find(db, token, CONSOLE, now=retry), now=retry) is True


def test_failed_touches_at_the_same_moment_never_break_a_request(db, user, fresh_db, monkeypatch):
    """Re-review L2: the back-off's clean-up walked the shared dict while
    another request's failed touch added to it - "dictionary changed size
    during iteration", a RuntimeError the touch did not catch: a 500 for a
    request that should have gone on. Here the other thread's entry is added
    at exactly that moment, from inside the walk."""
    class Racing(datetime):
        def __rsub__(self, other):
            sessions._touch_failed[f"other-{len(sessions._touch_failed)}"] = other
            return datetime.__rsub__(self, other)
    monkeypatch.setattr(sessions, "_touch_failed",
                        {"stale": Racing(2026, 10, 8, 8, 0, tzinfo=timezone.utc)})
    token, _ = _issue(db, user)
    later = T + timedelta(minutes=5)
    holder = fresh_db.connect()
    holder.exec_driver_sql("BEGIN IMMEDIATE")              # this touch fails: busy
    try:
        assert sessions.touch(db, sessions.find(db, token, CONSOLE, now=later), now=later) is False
    finally:
        holder.rollback()
        holder.close()
    assert sessions._touch_failed[sessions.find(db, token, CONSOLE, now=later).id] == later


def test_a_touch_never_commits_the_requests_own_changes(db, user):
    """It commits the caller's session (review FX2: no second connection), so
    it runs before the request's own work - never with changes pending."""
    token, _ = _issue(db, user)
    later = T + timedelta(minutes=5)
    found = sessions.find(db, token, CONSOLE, now=later)
    db.add(m.Tenant(name="Half-done work"))
    with pytest.raises(RuntimeError):
        sessions.touch(db, found, now=later)
    db.rollback()
    assert db.query(m.Tenant).filter_by(name="Half-done work").count() == 0


def test_a_slower_request_never_moves_last_seen_back(db, user):
    """Two requests at once: the one that read the session earlier writes
    last - it must not put an older time over a newer one."""
    token, row = _issue(db, user)
    early = sessions.find(db, token, CONSOLE, now=T + timedelta(minutes=2))
    assert sessions.touch(db, sessions.find(db, token, CONSOLE, now=T + timedelta(minutes=5)),
                          now=T + timedelta(minutes=5))
    set_committed_value(early, "last_seen_at", T)     # what the slower request had read
    sessions.touch(db, early, now=T + timedelta(minutes=2))
    with base.engine.connect() as c:
        seen = c.execute(text("SELECT last_seen_at FROM auth_sessions WHERE id = :i"),
                         {"i": row.id}).scalar()
    assert str(seen).startswith("2026-10-08 09:05:00")


def test_signing_out_ends_one_session_and_says_why(db, user):
    token, row = _issue(db, user)
    other, _ = _issue(db, make_user(None, "super_admin"))
    assert sessions.revoke(db, row.id, "signed_out", now=T) is True
    db.commit()
    assert _ended(db, token) == "signed_out"
    assert sessions.find(db, other, CONSOLE, now=T)
    assert sessions.revoke(db, row.id, "signed_out", now=T) is False    # once only


def test_revoke_all_ends_every_session_of_one_person_only(db, user):
    console, _ = _issue(db, user)
    portal, _ = _issue(db, user, app=PORTAL)
    other, _ = _issue(db, make_user(None, "super_admin"))
    assert sessions.revoke_all(db, user["id"], "password_changed", now=T) == 2
    db.commit()
    assert _ended(db, console) == _ended(db, portal, app=PORTAL) == "password_changed"
    assert sessions.find(db, other, CONSOLE, now=T)


def test_a_session_revoked_meanwhile_is_seen_as_revoked_even_if_already_loaded(db, user):
    """The request's database session may already hold the row - its own
    check loaded it (sessions do not expire on commit here): find() reads it
    afresh, never that stale copy."""
    token, _ = _issue(db, user)
    db.expunge_all()                               # a request starts with nothing loaded
    loaded = sessions.find(db, token, CONSOLE, now=T)     # the request's own check
    assert sessions.revoke_all(db, user["id"], "removed", now=T) == 1
    assert loaded.revoked_at is None               # the loaded copy is stale ...
    assert _ended(db, token) == "removed"          # ... find() is not fooled


def test_revoke_all_can_end_one_app_only(db, user):
    console, _ = _issue(db, user)
    portal, _ = _issue(db, user, app=PORTAL)
    assert sessions.revoke_all(db, user["id"], "access_changed", app=CONSOLE, now=T) == 1
    db.commit()
    assert _ended(db, console) == "access_changed"
    assert sessions.find(db, portal, PORTAL, now=T)


def test_a_new_sign_in_replaces_the_earlier_one_of_the_same_app(db, user):
    first, first_row = _issue(db, user)
    portal, _ = _issue(db, user, app=PORTAL)
    second, second_row = _issue(db, user, at=T + timedelta(minutes=5))
    assert _ended(db, first, at=T + timedelta(minutes=5)) == "signed_in_elsewhere"
    db.refresh(first_row)
    assert first_row.replaced_by == second_row.id
    assert sessions.find(db, second, CONSOLE, now=T + timedelta(minutes=5))
    assert sessions.find(db, portal, PORTAL, now=T + timedelta(minutes=5))


def test_a_session_that_had_already_run_out_keeps_that_reason(db, user):
    idle, idle_row = _issue(db, user)
    expired, expired_row = _issue(db, user, app=PORTAL)
    _issue(db, user, at=T + timedelta(minutes=31))
    with base.engine.begin() as c:              # busy all day, but signed in 8 h ago
        c.execute(text("UPDATE auth_sessions SET last_seen_at = :t WHERE id = :i"),
                  {"t": T + timedelta(hours=8), "i": expired_row.id})
    _issue(db, user, app=PORTAL, at=T + timedelta(hours=8, minutes=1))
    db.refresh(idle_row)
    db.refresh(expired_row)
    assert (idle_row.revoked_reason, idle_row.replaced_by) == ("idle", None)
    assert (expired_row.revoked_reason, expired_row.replaced_by) == ("expired", None)


def test_only_an_active_session_opens_the_app(db, user):
    token, row = _issue(db, user, stage=m.SessionStage.pending)
    assert _ended(db, token) == "signed_out"
    assert sessions.find(db, token, CONSOLE, now=T, stages=(m.SessionStage.pending,)).id == row.id


@pytest.mark.parametrize("token", [None, "", "abc", "pas_short", 42,
                                   "pas_" + "A" * 43, "xyz_" + "A" * 43])
def test_a_malformed_or_unknown_token_is_signed_out(db, user, token):
    _issue(db, user)
    assert _ended(db, token) == "signed_out"


def test_a_token_for_the_other_app_is_signed_out(db, user):
    token, _ = _issue(db, user)
    assert _ended(db, token, app=PORTAL) == "signed_out"


def test_where_a_session_was_signed_in_from_is_kept_short(db, user):
    _, row = _issue(db, user, ip="203.0.113.9", ua=FIREFOX + " " + "x" * 1000)
    assert (row.ip, row.ip_prefix, row.ua_family) == (
        "203.0.113.9", "203.0.113.0/24", "Firefox on Windows")
    assert len(row.ua) == 300 and row.ua.startswith(FIREFOX)


@pytest.mark.parametrize("ip, prefix", [
    ("203.0.113.9", "203.0.113.0/24"),
    ("::ffff:203.0.113.9", "203.0.113.0/24"),
    ("2001:db8:1:2::5", "2001:db8:1::/48"),
    ("testclient", None), ("", None), (None, None),
])
def test_the_network_is_the_ip_prefix_never_a_place(ip, prefix):
    assert sessions.ip_prefix(ip) == prefix


@pytest.mark.parametrize("ua, family", [
    (FIREFOX, "Firefox on Windows"),
    ("Mozilla/5.0 (X11; Linux x86_64; rv:131.0) Gecko/20100101 Firefox/131.0",
     "Firefox on Linux"),
    ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
     "Chrome/129.0.0.0 Safari/537.36", "Chrome on macOS"),
    ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
     "Chrome/129.0.0.0 Safari/537.36 Edg/129.0.0.0", "Edge on Windows"),
    ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
     "Chrome/129.0.0.0 Safari/537.36 OPR/114.0.0.0", "Opera on Windows"),
    ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, "
     "like Gecko) Version/17.6 Mobile/15E148 Safari/604.1", "Safari on iOS"),
    ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, "
     "like Gecko) CriOS/129.0.6668.69 Mobile/15E148 Safari/604.1", "Chrome on iOS"),
    ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) "
     "Version/17.6 Safari/605.1.15", "Safari on macOS"),
    ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) "
     "Chrome/129.0.0.0 Mobile Safari/537.36", "Chrome on Android"),
    ("Mozilla/5.0 (X11; CrOS x86_64 14541.0.0) AppleWebKit/537.36 (KHTML, like Gecko) "
     "Chrome/129.0.0.0 Safari/537.36", "Chrome on ChromeOS"),
    ("curl/8.4.0", "Unknown browser"), ("testclient", "Unknown browser"),
    ("", None), (None, None),
])
def test_the_browser_is_named_by_family_never_fingerprinted(ua, family):
    assert sessions.ua_family(ua) == family
