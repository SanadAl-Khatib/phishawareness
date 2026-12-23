"""Server-side portal sessions (Phase 6a-2; the portal half of audit H1, N9,
M15's cookie half; decision "Sessions"). The rules are the backend's
(backend app/accounts/sessions.py), copied: both packages are `app`.

* A sign-in gets a token - "pps_" + 256 random bits - that lives only in the
  browser's httpOnly cookie. The database keeps HMAC-SHA256(PORTAL_SECRET_KEY,
  token): a copy of the database signs no one in, and a new key ends every
  session (no stored hash matches any more).
* Two kinds of people sign in here: an EMPLOYEE (a portal account; subject =
  portal_users.id) and an ADMINISTRATOR (a PhishAwareness account checked
  through its /auth/verify; subject = the PhishAwareness user id). They are
  different people even when the ids look alike, with separate cookies - one
  browser may hold one session of each.
* A session ends IDLE after its last request and ABSOLUTE after the sign-in,
  however busy it is - or when it is revoked: signed out, replaced by a newer
  sign-in of the same person, or ended because the account changed (a new
  password, the person left the organisation, access changed).
* last_seen_at is written at most once per TOUCH_EVERY, on the request's own
  connection and committed at once (db.side_write), waiting at most
  TOUCH_WAIT_MS for the database: a touch that cannot be written is logged and
  the request goes on (that session's requests then skip it for TOUCH_RETRY -
  but an explicit "Stay signed in" always tries). So a session may end up to
  TOUCH_EVERY before IDLE after its last request - never later.
* A person has at most ONE active, unrevoked session of each kind (the partial
  unique index): issue() ends the earlier one first - the newest sign-in wins.
  It takes the person's lock before it reads, so two sign-ins at the same
  moment wait for each other.
* Every way a token can be unusable that its owner did not cause - malformed,
  unknown (a new key), the other kind's, a JWT from before 6a-2 - is the same
  "signed_out"; the reasons the owner should hear are Ended.code.
* An employee's sign-in has two steps (Phase 6c): the password starts an
  UNFINISHED sign-in - PENDING (the authenticator's code still to come, for
  PENDING_FOR) or ENROL (two-step sign-in still to be set up, ENROL_FOR) -
  which opens nothing and is not subject to IDLE; promote() turns it into
  an active session with a NEW token, and only then does the newest
  sign-in win. An administrator's code is checked by PhishAwareness.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import logging
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import case, literal, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import set_committed_value

from app import models as m
from app.config import settings
from app.timeutil import as_utc

log = logging.getLogger(__name__)

PREFIX = "pps_"
IDLE = timedelta(minutes=30)
ABSOLUTE = timedelta(hours=8)
PENDING_FOR = timedelta(minutes=5)       # an unfinished sign-in waiting for its code (6c)
ENROL_FOR = timedelta(minutes=30)        # ... or for two-step sign-in to be set up, and its key
TOUCH_EVERY = timedelta(minutes=1)
TOUCH_WAIT_MS = 500
TOUCH_RETRY = timedelta(seconds=10)      # after a failed write, that session's requests skip it
_touch_failed: dict[str, datetime] = {}  # session id -> when writing its last seen time failed
UA_MAX = 300
_TOKEN = re.compile(r"pps_[A-Za-z0-9_-]{43}")       # PREFIX + secrets.token_urlsafe(32)

EMPLOYEE = m.SESSION_EMPLOYEE
ADMIN = m.SESSION_ADMIN
KINDS = (EMPLOYEE, ADMIN)
ACTIVE = m.SESSION_ACTIVE
PENDING = m.SESSION_PENDING
ENROL = m.SESSION_ENROL
ACTIVE_ONLY = (ACTIVE,)
# password right, the second step still to come (6c): opens nothing yet - see promote()
UNFINISHED = (PENDING, ENROL)
_LIFE = {ACTIVE: ABSOLUTE, PENDING: PENDING_FOR, ENROL: ENROL_FOR}

# why a session ended - the 401's "code" (app/security.py)
SIGNED_OUT = "signed_out"
IDLE_OUT = "idle"
EXPIRED = "expired"
SIGNED_IN_ELSEWHERE = "signed_in_elsewhere"
PASSWORD_CHANGED = "password_changed"
ACCESS_CHANGED = "access_changed"
REMOVED = "removed"
TWO_STEP_REQUIRED = "two_step_required"  # the 6c upgrade ended it once (db.init_db)
DIFFERENT_BROWSER = "different_browser"  # used from another browser than it signed in with (7a, N6 i)
NETWORK_CODE_FAILED = "network_code_failed"  # wrong codes typed for it from a network it had not used (N19)
ENDED_BY_OWNER = "ended_by_owner"        # ended from the account's Security page (7a, N18)
REPORTED = "reported"                    # the owner said a sign-in wasn't them (7a, N9)
# not an end - the session waits for the owner's code on a network it has not used (7a, N19)
CONFIRM_AGAIN = "confirm_again"
# how an unfinished sign-in ended (6c)
COMPLETED = "completed"                  # it became a session (promote)
OUTSIDE_COUNTRY = "outside_country"      # Block stopped it: outside the trusted countries (Phase 7b, N190)
TOO_MANY_CODES = "too_many_codes"        # it used up its tries (miss)


class Ended(Exception):
    """The session cannot be used; `code` says why. `session` is the ended
    row when there is one (an unknown token has none)."""

    def __init__(self, code: str, session: m.PortalSession | None = None):
        super().__init__(code)
        self.code = code
        self.session = session


def _now() -> datetime:
    return datetime.now(timezone.utc)


def hash_token(token: str) -> str:
    return hmac.new(settings.SECRET_KEY.encode("utf-8"), token.encode("ascii"),
                    hashlib.sha256).hexdigest()


def _kind(kind: str) -> str:
    if kind not in KINDS:
        raise ValueError(f"unknown session kind {kind!r}")
    return kind


def _ran_out(row: m.PortalSession, now: datetime) -> str | None:
    """EXPIRED / IDLE_OUT when the session's time is up at `now`, else None.
    An unfinished sign-in is never touched - its own end (PENDING_FOR,
    ENROL_FOR) is its only limit, not IDLE (G57). A last request IDLE or more
    ahead of `now` was made while the clock was ahead: that session is over
    too, or it would run until the clock is there again (N3850). A clock put
    back by less signs out nobody who is at work."""
    if now >= as_utc(row.expires_at):
        return EXPIRED
    if row.stage not in UNFINISHED and abs(now - as_utc(row.last_seen_at)) >= IDLE:
        return IDLE_OUT
    return None


def _short(value, limit: int) -> str | None:
    return value[:limit] if isinstance(value, str) and value else None


def issue(db: Session, kind: str, subject: str, *, stage: str = ACTIVE, ip: str | None = None,
          ua: str | None = None, now: datetime | None = None, email: str | None = None,
          role: str | None = None, tenant_id: str | None = None,
          backend_token: str | None = None,
          pa_base_url: str | None = None,
          reported_at: datetime | None = None) -> tuple[str, m.PortalSession]:
    """A new session for `subject` of `kind` - active, or (6c) an unfinished
    sign-in at `stage`; returns (raw token, row),
    flushed in the caller's transaction. The raw token goes into the cookie
    and nowhere else - never log it or store it. The person's earlier active
    session of this kind ends first: SIGNED_IN_ELSEWHERE (pointing at the new
    one), or IDLE_OUT / EXPIRED when it had already run out. An
    administrator's session also keeps who PhishAwareness says they are and
    that PhishAwareness session's token (checked now) - and which
    PhishAwareness it is at, and when it says the admin last said "This
    wasn't me" (Phase 7a, N129)."""
    kind = _kind(kind)
    if stage not in _LIFE:
        raise ValueError(f"unknown session stage {stage!r}")
    lock_subject(db, kind, subject)
    now = now or _now()                  # after the lock: a sign-in that waited starts now
    token = PREFIX + secrets.token_urlsafe(32)
    row = m.PortalSession(
        id=str(uuid.uuid4()), kind=kind, subject=subject, stage=stage,
        token_hash=hash_token(token), created_at=now, last_seen_at=now,
        expires_at=now + _LIFE[stage], ip=_short(ip, 45), ua=_short(ua, UA_MAX),
        ua_family=ua_family(ua), ip_prefix=ip_prefix(ip), email=email, role=role,
        tenant_id=tenant_id, backend_token=backend_token,
        backend_checked_at=now if backend_token else None, pa_base_url=pa_base_url,
        reported_at=reported_at)
    if stage == ACTIVE:                  # an unfinished sign-in ends nothing (promote)
        _end_earlier(db, kind, subject, row.id, now)
    db.add(row)
    db.flush()
    return token, row


def promote(db: Session, session_id, *, ip: str | None = None, ua: str | None = None,
            now: datetime | None = None) -> tuple[str, m.PortalSession]:
    """Complete an unfinished sign-in - its code was right, or two-step
    sign-in has just been set up: a NEW active session with a NEW token
    (returned like issue()'s; the token that existed before the second step
    never reaches a session), in the caller's transaction. Only now does the
    newest sign-in win: the person's earlier session of the kind ends. Their
    other unfinished sign-ins go on (two devices signing in at once both
    finish; the later one wins). Raises Ended unless `session_id` is an
    unfinished sign-in that is still live; the person's lock comes first, so
    of two completions of one sign-in exactly one gets the session."""
    row = db.get(m.PortalSession, session_id)
    if row is None:
        raise Ended(SIGNED_OUT)
    lock_subject(db, row.kind, row.subject)
    row = db.execute(select(m.PortalSession).where(m.PortalSession.id == session_id)
                     .execution_options(populate_existing=True)).scalar_one_or_none()
    now = now or _now()                  # after the lock, as issue() does
    if row is None or row.stage not in UNFINISHED:
        raise Ended(SIGNED_OUT)
    if row.revoked_at is not None:
        raise Ended(row.revoked_reason or SIGNED_OUT, row)
    ran_out = _ran_out(row, now)
    if ran_out:
        raise Ended(ran_out, row)
    token, session = issue(db, row.kind, row.subject, ip=ip, ua=ua, now=now)
    row.revoked_at, row.revoked_reason, row.replaced_by = now, COMPLETED, session.id
    db.flush()
    return token, session


def miss(db: Session, session_id, limit: int, *, now: datetime | None = None) -> bool:
    """A wrong code on an unfinished sign-in: counted, and with the `limit`th
    the sign-in ends (TOO_MANY_CODES) - in ONE statement, so a burst of them
    counts `limit` and no more. True: that sign-in is over (now, earlier, or
    there is no such unfinished sign-in) - the person starts again with
    their password."""
    s = m.PortalSession
    live = (s.id == session_id, s.stage.in_(UNFINISHED), s.revoked_at.is_(None))
    last = s.mfa_failures + 1 >= limit
    db.execute(update(s).where(*live).values(
        mfa_failures=s.mfa_failures + 1,
        revoked_at=case((last, literal(now or _now(), type_=s.revoked_at.type)),
                        else_=s.revoked_at),
        revoked_reason=case((last, TOO_MANY_CODES), else_=s.revoked_reason),
    ).execution_options(synchronize_session=False))
    return db.execute(select(s.id).where(*live)).scalar() is None


def lock_subject(db: Session, kind: str, subject: str) -> None:
    """One change to a person's sessions at a time: a sign-in, and every path
    that ends them (a reset, the sync), take this FIRST (the backend's review
    FX1). The portal's database is SQLite: a no-op UPDATE of the person's
    session rows takes the database's write lock - even when it matches none,
    for a person with no session yet - as the transaction's first write (the
    driver begins the transaction at the first write, so reads before it do
    not count). Another database would lock only the rows it matches; the
    partial unique index still refuses a second active session there."""
    db.execute(update(m.PortalSession)
               .where(m.PortalSession.kind == kind, m.PortalSession.subject == subject)
               .values(subject=m.PortalSession.subject)
               .execution_options(synchronize_session=False))


def _end_earlier(db: Session, kind: str, subject: str, new_id: str, now: datetime) -> None:
    earlier = db.execute(select(m.PortalSession).where(
        m.PortalSession.kind == kind, m.PortalSession.subject == subject,
        m.PortalSession.stage == ACTIVE, m.PortalSession.revoked_at.is_(None))
    ).scalars().all()
    for old in earlier:
        ran_out = _ran_out(old, now)
        old.revoked_at = now
        old.revoked_reason = ran_out or SIGNED_IN_ELSEWHERE
        old.replaced_by = None if ran_out else new_id
        old.backend_token = None         # its PhishAwareness session is not needed any more
    db.flush()          # before the new row: the one-active-session index


def find(db: Session, token, kind: str, *, now: datetime | None = None,
         stages=ACTIVE_ONLY) -> m.PortalSession:
    """The usable session for `token` of `kind`; raises Ended otherwise. Only
    a session in one of `stages` counts (by default: fully signed in)."""
    if not isinstance(token, str) or not _TOKEN.fullmatch(token):
        raise Ended(SIGNED_OUT)
    row = db.execute(select(m.PortalSession)
                     .where(m.PortalSession.token_hash == hash_token(token))
                     .execution_options(populate_existing=True)).scalar_one_or_none()
    if row is None or row.kind != _kind(kind) or row.stage not in tuple(stages):
        raise Ended(SIGNED_OUT)
    if row.revoked_at is not None:
        raise Ended(row.revoked_reason or SIGNED_OUT, row)
    ran_out = _ran_out(row, now or _now())
    if ran_out:
        raise Ended(ran_out, row)
    return row


def why_ended(row: m.PortalSession, now: datetime | None = None) -> str | None:
    """Why `row` can no longer be used (its revoked reason, or IDLE_OUT /
    EXPIRED) - None while it can. (The backend's.)"""
    if row.revoked_at is not None:
        return row.revoked_reason or SIGNED_OUT
    return _ran_out(row, now or _now())


def live(db: Session, kind: str, subject: str, stages, *,
         now: datetime | None = None) -> list[m.PortalSession]:
    """The person's sessions of `kind` in `stages` that can still be used,
    newest first (the Security page - Phase 7a, N17)."""
    now = now or _now()
    rows = db.execute(select(m.PortalSession).where(
        m.PortalSession.kind == _kind(kind), m.PortalSession.subject == subject,
        m.PortalSession.stage.in_(tuple(stages)), m.PortalSession.revoked_at.is_(None))
        .order_by(m.PortalSession.created_at.desc())).scalars()
    return [row for row in rows if _ran_out(row, now) is None]


def where_signed_in(db: Session, ended: m.PortalSession | None) -> dict | None:
    """For a session ended by a newer sign-in: when, from which browser
    family and which network that sign-in came - what the old browser is
    told. None when there is no record of it (any more)."""
    if ended is None or ended.revoked_reason != SIGNED_IN_ELSEWHERE or not ended.replaced_by:
        return None
    newer = db.get(m.PortalSession, ended.replaced_by)
    if newer is None:
        return None
    return {"at": as_utc(newer.created_at).isoformat(), "browser": newer.ua_family,
            "network": newer.ip_prefix}


def touch_due(row: m.PortalSession, now: datetime | None = None) -> bool:
    """Whether the session's last-seen time is due to be written (it is
    written at most once per TOUCH_EVERY)."""
    return (now or _now()) - as_utc(row.last_seen_at) >= TOUCH_EVERY


def touch(db: Session, row: m.PortalSession, *, now: datetime | None = None,
          stay: bool = False) -> bool:
    """Note a request on the session - at most once per TOUCH_EVERY - on the
    request's own connection, committed at once (db.side_write: no second
    pooled connection, at most TOUCH_WAIT_MS for the write lock), so before
    the request's own work. True when written. A database that is busy or
    failing is logged, never raised: the request goes on, and this session
    does not try again for TOUCH_RETRY. `stay`: the person asked to stay
    signed in (keepalive) - it tries even within that pause."""
    from app import db as dbm
    now = now or _now()
    if not touch_due(row, now):
        return False
    failed = _touch_failed.get(row.id)
    if not stay and failed is not None and now - failed < TOUCH_RETRY:
        return False
    try:
        dbm.side_write(db, lambda conn: conn.execute(
            update(m.PortalSession)
            .where(m.PortalSession.id == row.id, m.PortalSession.last_seen_at < now)
            .values(last_seen_at=now)), TOUCH_WAIT_MS)
    except SQLAlchemyError as exc:
        # requests run on many threads: walk a copy (taken in one step), so
        # another request's failed touch added meanwhile is no 500
        for key, at in list(_touch_failed.items()):
            if now - at >= TOUCH_RETRY:
                _touch_failed.pop(key, None)
        _touch_failed[row.id] = now
        log.warning("session %s: its last seen time could not be written (%s: %s) - the "
                    "request goes on", row.id, type(exc).__name__, getattr(exc, "orig", exc))
        return False
    _touch_failed.pop(row.id, None)
    set_committed_value(row, "last_seen_at", now)       # the caller's row, not a change
    return True


def revoke(db: Session, session_id: str, reason: str, *, now: datetime | None = None) -> bool:
    """End one session (in the caller's transaction); False if it had ended."""
    result = db.execute(
        update(m.PortalSession)
        .where(m.PortalSession.id == session_id, m.PortalSession.revoked_at.is_(None))
        .values(revoked_at=now or _now(), revoked_reason=reason, backend_token=None)
        .execution_options(synchronize_session=False))
    return result.rowcount == 1


def revoke_all(db: Session, kind: str, subject: str, reason: str, *,
               now: datetime | None = None) -> int:
    """End every session of one person (`subject` of `kind`) in the caller's
    transaction - so they end together with the change that caused it;
    returns how many. Its UPDATE of the person's rows is lock_subject's own
    statement with a change: it takes the same lock."""
    kind = _kind(kind)
    result = db.execute(
        update(m.PortalSession)
        .where(m.PortalSession.kind == kind, m.PortalSession.subject == subject,
               m.PortalSession.revoked_at.is_(None))
        .values(revoked_at=now or _now(), revoked_reason=reason, backend_token=None)
        .execution_options(synchronize_session=False))
    return result.rowcount


def revoke_others(db: Session, kind: str, subject: str, keep_id: str, reason: str, *,
                  now: datetime | None = None) -> int:
    """End every session of one person but `keep_id` - the one they are using
    right now - in the caller's transaction; returns how many. For a change
    the person made themselves (a new authenticator, 6c): whoever else is
    signed in, or half-way through a sign-in, is out. Takes the person's
    lock first."""
    kind = _kind(kind)
    lock_subject(db, kind, subject)
    result = db.execute(
        update(m.PortalSession)
        .where(m.PortalSession.kind == kind, m.PortalSession.subject == subject,
               m.PortalSession.id != keep_id, m.PortalSession.revoked_at.is_(None))
        .values(revoked_at=now or _now(), revoked_reason=reason, backend_token=None)
        .execution_options(synchronize_session=False))
    return result.rowcount


# --- where a session was signed in from (shown to its owner) -------------------
def ip_prefix(ip) -> str | None:
    """The network, never a place: the /24 of an IPv4 address, the /48 of an
    IPv6 one (no GeoIP - decision "New-device alerts")."""
    if not isinstance(ip, str):
        return None
    try:
        addr = ipaddress.ip_address(ip.strip())
    except ValueError:
        return None
    if addr.version == 6 and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    bits = 24 if addr.version == 4 else 48
    return str(ipaddress.ip_network(f"{addr}/{bits}", strict=False))


# order matters: Edge and Opera also say Chrome; Chrome also says Safari;
# iOS also says Mac OS X; Android and ChromeOS also say Linux
_BROWSERS = (("Edge", re.compile(r"\bEdg(?:e|A|iOS)?/")),
             ("Opera", re.compile(r"\bOPR/|\bOpera\b")),
             ("Samsung Internet", re.compile(r"\bSamsungBrowser/")),
             ("Firefox", re.compile(r"\bFirefox/|\bFxiOS/")),
             ("Chrome", re.compile(r"\bChrome/|\bCriOS/")),
             ("Safari", re.compile(r"\bVersion/[\d.]+.*\bSafari/")))
_SYSTEMS = (("iOS", re.compile(r"\b(?:iPhone|iPad|iPod)\b")),
            ("Android", re.compile(r"\bAndroid\b")),
            ("ChromeOS", re.compile(r"\bCrOS\b")),
            ("Windows", re.compile(r"\bWindows\b")),
            ("macOS", re.compile(r"\bMac OS X\b|\bMacintosh\b")),
            ("Linux", re.compile(r"\bLinux\b")))


def ua_family(ua) -> str | None:
    """"Firefox on Windows" - the browser and system families only, never
    versions or anything that could fingerprint a device."""
    if not isinstance(ua, str) or not ua.strip():
        return None
    ua = ua[:512]
    browser = next((name for name, rx in _BROWSERS if rx.search(ua)), None)
    if browser is None:
        return "Unknown browser"
    system = next((name for name, rx in _SYSTEMS if rx.search(ua)), None)
    return f"{browser} on {system}" if system else browser


# a "desktop site" switch makes a phone's browser name another system: an
# iPhone's or iPad's then says macOS, an Android phone's Linux
_DESKTOP_SITE = {"iOS": "macOS", "Android": "Linux"}


def same_browser(a: str | None, b: str | None) -> bool:
    """Do two browser families (ua_family's) name the same browser? The
    browser exactly, and the system too - except that a "desktop site"
    switch makes iOS say macOS and Android say Linux (Phase 7, N6). None (no
    User-Agent) matches only None. The User-Agent is the browser's own
    claim: this tells a different browser apart, it proves nothing. (The
    backend's, copied.)"""
    if a is None or b is None:
        return a is b
    browser_a, _, system_a = a.partition(" on ")
    browser_b, _, system_b = b.partition(" on ")
    return (browser_a == browser_b
            and _DESKTOP_SITE.get(system_a, system_a) == _DESKTOP_SITE.get(system_b, system_b))
