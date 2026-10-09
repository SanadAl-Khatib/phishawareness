"""Server-side portal sessions (Phase 6a-2; the portal half of audit H1, N9,
the cookie half of M15): app/sessions.py on a SQLite file. The rules are the
backend's (its app/accounts/sessions.py), copied - both packages are `app`.
The clock is passed in (`now=`) - the module never reads it when told the time.
"""
import hashlib
import hmac
import logging
import sqlite3
import time
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import event, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.attributes import set_committed_value

import app.db as dbm
from app import models as m
from app import sessions
from app.config import settings

T = datetime(2026, 10, 9, 9, 0, tzinfo=timezone.utc)
EMP, ADM = sessions.EMPLOYEE, sessions.ADMIN
FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:131.0) Gecko/20100101 Firefox/131.0"
BACKEND_TOKEN = "pas_" + "b" * 43


@pytest.fixture
def db(file_db):
    s = dbm.SessionLocal()
    yield s
    s.close()


def _issue(db, subject="u1", kind=EMP, at=T, **kw):
    token, row = sessions.issue(db, kind, subject, now=at, **kw)
    db.commit()
    return token, row


def _ended(db, token, kind=EMP, at=T) -> str:
    with pytest.raises(sessions.Ended) as caught:
        sessions.find(db, token, kind, now=at)
    return caught.value.code


def _stored(engine, column, session_id):
    with engine.connect() as c:
        return c.execute(text(f"SELECT {column} FROM portal_sessions WHERE id = :i"),
                         {"i": session_id}).scalar()


def test_the_database_keeps_only_a_keyed_hash_of_the_token(db, file_db):
    token, row = _issue(db, ip="203.0.113.9", ua=FIREFOX)
    assert token.startswith("pps_") and len(token) == 4 + 43
    keyed = hmac.new(settings.SECRET_KEY.encode(), token.encode(), hashlib.sha256).hexdigest()
    assert row.token_hash == keyed != hashlib.sha256(token.encode()).hexdigest()
    with file_db.connect() as c:
        stored = [str(v) for r in c.execute(text("SELECT * FROM portal_sessions")) for v in r]
    assert not [v for v in stored if token[4:] in v]
    assert sessions.find(db, token, EMP, now=T).id == row.id


def test_a_new_secret_key_ends_every_session(db, monkeypatch):
    token, _ = _issue(db)
    monkeypatch.setattr(settings, "SECRET_KEY", "another-signing-key-0123456789abcdefgh")
    assert _ended(db, token) == "signed_out"


def test_a_session_ends_after_30_minutes_without_a_request(db):
    token, _ = _issue(db)
    assert sessions.find(db, token, EMP, now=T + timedelta(minutes=29, seconds=59))
    assert _ended(db, token, at=T + timedelta(minutes=30)) == "idle"


def test_a_session_ends_8_hours_after_sign_in_however_busy(db):
    token, _ = _issue(db)
    for minutes in range(20, 8 * 60, 20):          # a request every 20 minutes, to 7:40
        at = T + timedelta(minutes=minutes)
        sessions.touch(db, sessions.find(db, token, EMP, now=at), now=at)
    assert sessions.find(db, token, EMP, now=T + timedelta(hours=7, minutes=59, seconds=59))
    assert _ended(db, token, at=T + timedelta(hours=8)) == "expired"


def test_last_seen_is_written_at_most_once_a_minute_and_committed_at_once(db, file_db):
    token, row = _issue(db)
    writes = []

    def count(_conn, _cursor, statement, *_):
        if statement.lstrip().upper().startswith("UPDATE PORTAL_SESSIONS"):
            writes.append(statement)
    event.listen(file_db, "before_cursor_execute", count)
    try:
        done = [sessions.touch(db, sessions.find(db, token, EMP, now=T + s), now=T + s)
                for s in (timedelta(seconds=10), timedelta(seconds=59),
                          timedelta(seconds=60), timedelta(seconds=90))]
    finally:
        event.remove(file_db, "before_cursor_execute", count)
    assert done == [False, False, True, False] and len(writes) == 1
    db.rollback()                              # the request's own work is undone ...
    assert str(_stored(file_db, "last_seen_at", row.id)).startswith("2026-10-09 09:01:00")


class _Records(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        self.lines.append((record.levelno, record.getMessage()))


def test_a_touch_that_cannot_be_written_is_logged_and_the_request_goes_on(db, file_db):
    token, row = _issue(db)
    later = T + timedelta(minutes=5)
    found = sessions.find(db, token, EMP, now=later)
    told = _Records()
    sessions.log.addHandler(told)
    holder = file_db.connect()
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
    assert sessions.find(db, token, EMP, now=later)        # the session still works


def test_after_a_failed_touch_the_session_does_not_wait_again_for_a_while(db, file_db):
    """One request tries; the next ones skip until TOUCH_RETRY has passed (the
    backend's review FX2) - not every request waiting and logging while a long
    sync holds the database."""
    token, _ = _issue(db)
    later = T + timedelta(minutes=5)
    soon = later + timedelta(seconds=5)
    told = _Records()
    sessions.log.addHandler(told)
    holder = file_db.connect()
    holder.exec_driver_sql("BEGIN IMMEDIATE")
    try:
        assert sessions.touch(db, sessions.find(db, token, EMP, now=later), now=later) is False
        again = sessions.find(db, token, EMP, now=soon)
        started = time.monotonic()
        assert sessions.touch(db, again, now=soon) is False
        assert time.monotonic() - started < 0.2            # no second wait
    finally:
        holder.rollback()
        holder.close()
        sessions.log.removeHandler(told)
    assert len(told.lines) == 1                            # one warning, not one per request
    retry = later + sessions.TOUCH_RETRY
    assert sessions.touch(db, sessions.find(db, token, EMP, now=retry), now=retry) is True


def test_staying_signed_in_tries_even_within_the_pause(db, file_db):
    """"Stay signed in" is asked for: it tries the write although a failed one
    pauses the session's ordinary requests (the backend's re-review L1)."""
    token, _ = _issue(db)
    later = T + timedelta(minutes=5)
    holder = file_db.connect()
    holder.exec_driver_sql("BEGIN IMMEDIATE")
    try:
        assert sessions.touch(db, sessions.find(db, token, EMP, now=later), now=later) is False
    finally:
        holder.rollback()
        holder.close()
    soon = later + timedelta(seconds=5)
    assert sessions.touch(db, sessions.find(db, token, EMP, now=soon), now=soon) is False
    assert sessions.touch(db, sessions.find(db, token, EMP, now=soon), now=soon, stay=True) is True


def test_failed_touches_at_the_same_moment_never_break_a_request(db, file_db, monkeypatch):
    """The back-off's clean-up must not walk the shared dict while another
    request's failed touch adds to it ("dictionary changed size during
    iteration" - a 500). Here the other entry is added from inside the walk."""
    class Racing(datetime):
        def __rsub__(self, other):
            sessions._touch_failed[f"other-{len(sessions._touch_failed)}"] = other
            return datetime.__rsub__(self, other)
    monkeypatch.setattr(sessions, "_touch_failed",
                        {"stale": Racing(2026, 10, 9, 8, 0, tzinfo=timezone.utc)})
    token, _ = _issue(db)
    later = T + timedelta(minutes=5)
    holder = file_db.connect()
    holder.exec_driver_sql("BEGIN IMMEDIATE")              # this touch fails: busy
    try:
        assert sessions.touch(db, sessions.find(db, token, EMP, now=later), now=later) is False
    finally:
        holder.rollback()
        holder.close()
    assert sessions._touch_failed[sessions.find(db, token, EMP, now=later).id] == later


def test_a_touch_never_commits_the_requests_own_changes(db):
    """It commits the caller's session (no second connection), so it runs
    before the request's own work - never with changes pending."""
    token, _ = _issue(db)
    later = T + timedelta(minutes=5)
    found = sessions.find(db, token, EMP, now=later)
    db.add(m.Policy(title="Half-done work"))
    with pytest.raises(RuntimeError):
        sessions.touch(db, found, now=later)
    db.rollback()
    assert db.query(m.Policy).filter_by(title="Half-done work").count() == 0


def test_a_slower_request_never_moves_last_seen_back(db, file_db):
    token, row = _issue(db)
    early = sessions.find(db, token, EMP, now=T + timedelta(minutes=2))
    assert sessions.touch(db, sessions.find(db, token, EMP, now=T + timedelta(minutes=5)),
                          now=T + timedelta(minutes=5))
    set_committed_value(early, "last_seen_at", T)     # what the slower request had read
    sessions.touch(db, early, now=T + timedelta(minutes=2))
    assert str(_stored(file_db, "last_seen_at", row.id)).startswith("2026-10-09 09:05:00")


def test_signing_out_ends_one_session_and_says_why(db):
    token, row = _issue(db)
    other, _ = _issue(db, "u2")
    assert sessions.revoke(db, row.id, "signed_out", now=T) is True
    db.commit()
    assert _ended(db, token) == "signed_out"
    assert sessions.find(db, other, EMP, now=T)
    assert sessions.revoke(db, row.id, "signed_out", now=T) is False    # once only


def test_revoke_all_ends_every_session_of_one_person_only(db):
    """An employee and an administrator are different people even when their
    ids look alike: the kind is part of who."""
    mine, _ = _issue(db, "u1")
    admin, _ = _issue(db, "u1", ADM)
    other, _ = _issue(db, "u2")
    assert sessions.revoke_all(db, EMP, "u1", "password_changed", now=T) == 1
    db.commit()
    assert _ended(db, mine) == "password_changed"
    assert sessions.find(db, admin, ADM, now=T)
    assert sessions.find(db, other, EMP, now=T)


def test_a_session_revoked_meanwhile_is_seen_as_revoked_even_if_already_loaded(db):
    token, _ = _issue(db)
    db.expunge_all()                               # a request starts with nothing loaded
    loaded = sessions.find(db, token, EMP, now=T)  # the request's own check
    assert sessions.revoke_all(db, EMP, "u1", "removed", now=T) == 1
    assert loaded.revoked_at is None               # the loaded copy is stale ...
    assert _ended(db, token) == "removed"          # ... find() is not fooled


def test_a_new_sign_in_replaces_the_earlier_one_of_the_same_person(db):
    first, first_row = _issue(db)
    admin, _ = _issue(db, "u1", ADM)
    second, second_row = _issue(db, at=T + timedelta(minutes=5))
    assert _ended(db, first, at=T + timedelta(minutes=5)) == "signed_in_elsewhere"
    db.refresh(first_row)
    assert first_row.replaced_by == second_row.id
    assert sessions.find(db, second, EMP, now=T + timedelta(minutes=5))
    assert sessions.find(db, admin, ADM, now=T + timedelta(minutes=5))


def test_a_session_that_had_already_run_out_keeps_that_reason(db, file_db):
    idle, idle_row = _issue(db, "u1")
    expired, expired_row = _issue(db, "u2")
    _issue(db, "u1", at=T + timedelta(minutes=31))
    with file_db.begin() as c:                  # busy all day, but signed in 8 h ago
        c.execute(text("UPDATE portal_sessions SET last_seen_at = :t WHERE id = :i"),
                  {"t": T + timedelta(hours=8), "i": expired_row.id})
    _issue(db, "u2", at=T + timedelta(hours=8, minutes=1))
    db.refresh(idle_row)
    db.refresh(expired_row)
    assert (idle_row.revoked_reason, idle_row.replaced_by) == ("idle", None)
    assert (expired_row.revoked_reason, expired_row.replaced_by) == ("expired", None)


def test_where_a_newer_sign_in_came_from_is_told_to_the_old_browser(db):
    _, old = _issue(db)
    _issue(db, at=T + timedelta(minutes=5), ip="198.51.100.7", ua=FIREFOX)
    db.refresh(old)
    assert sessions.where_signed_in(db, old) == {
        "at": "2026-10-09T09:05:00+00:00", "browser": "Firefox on Windows",
        "network": "198.51.100.0/24"}
    signed_out, _ = _issue(db, "u2")
    row = sessions.find(db, signed_out, EMP, now=T)
    sessions.revoke(db, row.id, "signed_out", now=T)
    db.commit()
    db.refresh(row)
    assert sessions.where_signed_in(db, row) is None
    assert sessions.where_signed_in(db, None) is None


@pytest.mark.parametrize("token", [None, "", "abc", "pps_short", 42, "pps_" + "A" * 43,
                                   "pas_" + "A" * 43, "xyz_" + "A" * 43,
                                   "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1MSJ9.c2lnbmF0dXJl"])
def test_a_malformed_unknown_or_old_style_token_is_signed_out(db, token):
    """An unknown token, the backend's (pas_), or a JWT from before Phase 6a-2:
    all simply signed out."""
    _issue(db)
    assert _ended(db, token) == "signed_out"


def test_a_token_of_the_other_kind_is_signed_out(db):
    employee, _ = _issue(db)
    admin, _ = _issue(db, "a1", ADM)
    assert _ended(db, employee, kind=ADM) == "signed_out"
    assert _ended(db, admin, kind=EMP) == "signed_out"


def test_only_one_active_session_per_person_and_kind_in_the_database(db):
    """The partial unique index: the database itself says the newest sign-in
    wins, whatever a caller forgets."""
    _, row = _issue(db)
    twin = m.PortalSession(kind=EMP, subject="u1", stage=sessions.ACTIVE,
                           token_hash="x" * 64, created_at=T, last_seen_at=T,
                           expires_at=T + sessions.ABSOLUTE)
    db.add(twin)
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()
    sessions.revoke(db, row.id, "signed_out", now=T)
    db.add(m.PortalSession(kind=EMP, subject="u1", stage=sessions.ACTIVE,
                           token_hash="y" * 64, created_at=T, last_seen_at=T,
                           expires_at=T + sessions.ABSOLUTE))
    db.commit()                                    # once the first one has ended


def test_a_session_row_gives_no_access_unless_it_says_active(db):
    """Fail-safe default: a row written without a stage is not signed in."""
    token = sessions.PREFIX + "P" * 43
    row = m.PortalSession(kind=EMP, subject="u1", token_hash=sessions.hash_token(token),
                          created_at=T, last_seen_at=T, expires_at=T + sessions.ABSOLUTE)
    db.add(row)
    db.commit()
    assert row.stage != sessions.ACTIVE
    assert _ended(db, token) == "signed_out"


def test_two_sign_ins_of_one_person_at_once_both_finish_and_the_later_wins(file_db, monkeypatch):
    """The person is locked BEFORE the earlier sessions are read: the second
    sign-in waits, then sees and ends the first. Without the lock both read
    "no session yet" and the database refuses the second one's row - a 500.
    Each sign-in, once it has read the earlier sessions, pauses inside the
    lock, so the other one arrives while it is held (the backend's
    sign_in_at_once)."""
    import threading
    real = sessions._end_earlier

    def slow(*args, **kw):
        real(*args, **kw)
        time.sleep(0.4)
    monkeypatch.setattr(sessions, "_end_earlier", slow)
    made, failed = {}, []

    def sign_in(name, after):
        time.sleep(after)
        s = dbm.SessionLocal()
        try:
            made[name] = sessions.issue(s, EMP, "u1")[1].id
            s.commit()
        except Exception as exc:          # what the request would turn into a 500
            failed.append(exc)
        finally:
            s.close()
    first = threading.Thread(target=sign_in, args=("first", 0))
    second = threading.Thread(target=sign_in, args=("second", 0.1))
    first.start(), second.start()
    first.join(), second.join()
    assert failed == []
    s = dbm.SessionLocal()
    try:
        rows = {r.id: r for r in s.query(m.PortalSession).all()}
    finally:
        s.close()
    assert rows[made["first"]].revoked_reason == "signed_in_elsewhere"
    assert rows[made["first"]].replaced_by == made["second"]
    assert rows[made["second"]].revoked_at is None


def test_the_person_is_locked_before_anything_is_read(db, file_db):
    """A sign-in and a reset of one person wait for each other: the lock is the
    database's write lock, taken by the first statement - even for a person
    with no session yet (a no-op UPDATE that matches nothing still takes it)."""
    sessions.lock_subject(db, EMP, "nobody-yet")
    other = sqlite3.connect(file_db.url.database, timeout=0)
    try:
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            other.execute("BEGIN IMMEDIATE")
    finally:
        db.rollback()
        other.close()


def test_where_a_session_was_signed_in_from_is_kept_short(db):
    _, row = _issue(db, ip="203.0.113.9", ua=FIREFOX + " " + "x" * 1000)
    assert (row.ip, row.ip_prefix, row.ua_family) == (
        "203.0.113.9", "203.0.113.0/24", "Firefox on Windows")
    assert len(row.ua) == 300 and row.ua.startswith(FIREFOX)


def test_an_administrators_session_keeps_the_backend_token_encrypted(db, file_db):
    """The PhishAwareness session behind a portal admin session is a
    credential: Fernet-encrypted in the row, never in a browser."""
    token, row = _issue(db, "pa-user-1", ADM, email="ops@acme.test", role="org_admin",
                        tenant_id="T1", backend_token=BACKEND_TOKEN)
    raw = _stored(file_db, "backend_token", row.id)
    assert raw and BACKEND_TOKEN not in raw and BACKEND_TOKEN[4:] not in raw
    found = sessions.find(db, token, ADM, now=T)
    assert (found.backend_token, found.email, found.role, found.tenant_id) == (
        BACKEND_TOKEN, "ops@acme.test", "org_admin", "T1")
    assert found.backend_checked_at == T


@pytest.mark.parametrize("how", ["revoke", "revoke_all", "newer"])
def test_an_ended_admin_session_forgets_the_backend_token(db, file_db, how):
    token, row = _issue(db, "pa-user-1", ADM, backend_token=BACKEND_TOKEN)
    if how == "revoke":
        sessions.revoke(db, row.id, "signed_out", now=T)
    elif how == "revoke_all":
        sessions.revoke_all(db, ADM, "pa-user-1", "access_changed", now=T)
    else:
        sessions.issue(db, ADM, "pa-user-1", now=T + timedelta(minutes=1),
                       backend_token="pas_" + "c" * 43)
    db.commit()
    assert _stored(file_db, "backend_token", row.id) is None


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
