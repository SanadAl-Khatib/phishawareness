"""
Portal ORM models - the portal's OWN schema (separate database from
PhishAwareness). Employees live here with their own logins; the only link
to PhishAwareness is `PortalUser.pa_employee_id` and the risk snapshot we
cache from the API. No lure content and no credentials from simulations are
ever stored here.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.crypto import EncryptedSecret
from app.db import Base, TZDateTime


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


# status values for a PortalUser lifecycle
STATUS_ONBOARDING = "onboarding"   # must finish mandatory awareness first
STATUS_ACTIVE = "active"           # baseline pushed, in good standing
STATUS_REMEDIATION = "remediation" # has outstanding remediation to clear
STATUS_FLAGGED = "flagged"         # stuck elevated -> in-person + ticket raised
STATUS_DEPARTED = "departed"       # left the organisation (inactive in PhishAwareness)

# module kinds
KIND_ONBOARDING = "onboarding"
KIND_REMEDIATION = "remediation"
KIND_POLICY = "policy"

# assignment reasons
REASON_ONBOARDING = "onboarding"
REASON_FAILURE = "phishing_failure"
REASON_POLICY = "new_policy"
REASON_ESCALATION = "escalation"
REASON_MANUAL = "manual"
REASONS = (REASON_ONBOARDING, REASON_FAILURE, REASON_POLICY, REASON_ESCALATION, REASON_MANUAL)
KINDS = (KIND_ONBOARDING, KIND_REMEDIATION, KIND_POLICY)

# account link purposes (Phase 5c)
LINK_ACTIVATION = "activation"   # roster-only sign-up: using it creates the account (H3)
LINK_CONFIRM = "confirm"         # an account made before 5c confirms its address (Q1)
LINK_RESET = "reset"             # forgot password
LINK_PURPOSES = (LINK_ACTIVATION, LINK_CONFIRM, LINK_RESET)


class PortalUser(Base):
    """An employee who signs in to the portal to do training."""
    __tablename__ = "portal_users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String(200), nullable=False, unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    department: Mapped[str] = mapped_column(String(120), default="Unassigned")
    job_title: Mapped[str] = mapped_column(String(160), default="Employee")
    seniority_level: Mapped[str | None] = mapped_column(String(20), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default=STATUS_ONBOARDING)

    # link + cached risk snapshot from PhishAwareness (for change detection)
    pa_employee_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    last_hrs: Mapped[float] = mapped_column(Float, default=0.0)
    last_band: Mapped[str] = mapped_column(String(20), default="Low")
    last_campaigns_scored: Mapped[int] = mapped_column(Integer, default=0)
    # ... and of them, those PhishAwareness says the person ENGAGED with - clicked or deeper: a rise
    # while High / Critical is a fresh failure (Phase 9b, N2920). NULL: not known - an account from
    # before it (db._patch_schema), a PhishAwareness that sends none (an older one), or the null it sends
    # since its F2 fix (N2926) for a person whose stored scores are from before its first recompute after
    # its upgrade; remediation.sync_user then goes by the scored campaigns for that sync (N2921)
    last_campaigns_engaged: Mapped[int | None] = mapped_column(Integer, nullable=True)
    elevated_since: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    inperson_escalated: Mapped[bool] = mapped_column(Boolean, default=False)
    # set while an in-person escalation is waiting to be retried (M2)
    escalation_attempted_at: Mapped[datetime | None] = mapped_column(
        TZDateTime(), nullable=True)
    onboarded_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=_now)
    # when the address was proven (an activation or confirmation link used);
    # NULL only for accounts made before Phase 5c, which cannot sign in
    # until they confirm (Gate 1 Q1)
    confirmed_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)

    assignments: Mapped[list["Assignment"]] = relationship(
        back_populates="user", cascade="all, delete-orphan")
    acks: Mapped[list["PolicyAck"]] = relationship(
        back_populates="user", cascade="all, delete-orphan")


# One account per address whatever its case (added to an existing portal.db
# by db._patch_schema, which refuses case duplicates first).
Index("uq_portal_users_email_lower", func.lower(PortalUser.email), unique=True)


class AccountLink(Base):
    """A single-use, expiring link emailed to an employee (Phase 5c):
    activation (roster-only sign-up - there is no account yet, so a link
    belongs to the ADDRESS it was sent to), address confirmation for an
    account made before 5c, or a password reset. The raw token exists only in
    the email; the database keeps its SHA-256 (app/accounts/links.py)."""
    __tablename__ = "portal_account_links"
    __table_args__ = (
        Index("uq_portal_account_links_token_hash", "token_hash", unique=True),
        Index("ix_portal_account_links_email_purpose", "email", "purpose"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    purpose: Mapped[str] = mapped_column(String(20), nullable=False)   # LINK_PURPOSES
    email: Mapped[str] = mapped_column(String(200), nullable=False)    # where it was sent
    # the account a confirm/reset link is for; none for an activation link
    user_id: Mapped[str | None] = mapped_column(
        ForeignKey("portal_users.id", ondelete="CASCADE"), nullable=True,
        index=True)                     # the cascade and lookups by account (RF21)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)
    expires_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)


SESSION_EMPLOYEE = "employee"    # an employee: subject = portal_users.id
SESSION_ADMIN = "admin"          # an administrator: subject = their PhishAwareness user id
SESSION_ACTIVE = "active"        # signed in
# the fail-safe default - and, since 6c, a password-right sign-in whose code is
# still to come; an "enrol" one sets two-step sign-in up first. Neither opens anything.
SESSION_PENDING = "pending"
SESSION_ENROL = "enrol"
_ONE_ACTIVE = "stage = 'active' AND revoked_at IS NULL"


class PortalSession(Base):
    """A server-side sign-in to the portal (Phase 6a-2; the portal half of audit
    H1, M15's cookie half). The raw token exists only in the browser's
    httpOnly cookie; the row keeps HMAC-SHA256(SECRET_KEY, token), so a copy of
    the database signs no one in and a new PORTAL_SECRET_KEY ends every
    session (app/sessions.py). The partial unique index allows each person at
    most ONE active, unrevoked session of each kind: the database itself
    enforces "the newest sign-in wins". An administrator's row also keeps
    who PhishAwareness said they are at the last check, and that
    PhishAwareness session's own token (encrypted - it is a credential)."""
    __tablename__ = "portal_sessions"
    __table_args__ = (
        Index("uq_portal_sessions_token_hash", "token_hash", unique=True),
        Index("ix_portal_sessions_kind_subject", "kind", "subject"),
        Index("uq_portal_sessions_one_active", "kind", "subject", unique=True,
              sqlite_where=text(_ONE_ACTIVE), postgresql_where=text(_ONE_ACTIVE)),
    )
    # the session's id names it in logs - never a credential
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    subject: Mapped[str] = mapped_column(String(64), nullable=False)
    # fail-safe default: a code path that forgets the stage gives no access
    stage: Mapped[str] = mapped_column(String(20), nullable=False, default=SESSION_PENDING)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)
    last_seen_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)
    expires_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False)   # absolute end
    # where it was signed in from (told to the old browser when a newer one wins)
    ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    ua: Mapped[str | None] = mapped_column(String(300), nullable=True)
    ua_family: Mapped[str | None] = mapped_column(String(60), nullable=True)
    ip_prefix: Mapped[str | None] = mapped_column(String(50), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    revoked_reason: Mapped[str | None] = mapped_column(String(30), nullable=True)
    replaced_by: Mapped[str | None] = mapped_column(String(36), nullable=True)  # the one that won
    # an unfinished sign-in's wrong codes (6c): it gets a few (sessions.miss)
    mfa_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0,
                                              server_default="0")
    # administrators only: PhishAwareness's answer at the last check
    email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    role: Mapped[str | None] = mapped_column(String(30), nullable=True)
    tenant_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    # deferred: read only when PhishAwareness is asked (one it cannot decrypt -
    # a new PORTAL_ENCRYPTION_KEY set without the rotation script, which moves
    # every row's (6c) - then signs the admin out, never fails a lookup)
    backend_token: Mapped[str | None] = mapped_column(EncryptedSecret, nullable=True,
                                                      deferred=True)
    backend_checked_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    # the PhishAwareness that session is at (signed in there): its token goes
    # nowhere else - a changed address in Settings ends it (review SEC-L2)
    pa_base_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # when the admin last said "This wasn't me" at PhishAwareness, by THIS
    # portal's clock (Phase 7a, N129 - pa_client.reported_at): the networks of
    # their sign-ins made before it are new again (N19). As the sign-in's
    # answer said, then each check's; None: none said
    reported_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    # the admin's active allowances as PhishAwareness's last check answered them (Phase 7b,
    # N342 - pa_client.allowed: scope, countries, until): the portal lets their running
    # session through Block with them (security._admin_covered); None: not read yet
    allowed: Mapped[list | None] = mapped_column(JSON, nullable=True)


class PortalSessionNetwork(Base):
    """A network a session was used from that it had not used (Phase 7a, N19;
    app/accounts/networks.py): noted at the first request it paused, confirmed
    by the owner's code typed from there (`confirmed_at` - from then on this
    session may be used from it), or refused: `misses` wrong codes from it -
    TRIES end the session. The session's own network (its sign-in's) needs no
    row. Goes with its session (ON DELETE CASCADE)."""
    __tablename__ = "portal_session_networks"
    __table_args__ = (
        Index("uq_portal_session_networks_session_network", "session_id", "ip_prefix", unique=True),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("portal_sessions.id", ondelete="CASCADE"), nullable=False)
    ip_prefix: Mapped[str] = mapped_column(String(50), nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)
    confirmed_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    misses: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")


class PortalUserTotp(Base):
    """An employee's authenticator app (Phase 6c; decision "2FA": required for
    every account) - the portal's twin of the backend's user_totp, read and
    written by app/accounts/mfa.py (a pinned copy of the backend's).
    `secret` is what the app and the portal share - stored encrypted, and
    moved to a new key with every other secret (app/crypto.py walks the
    models) - and counts only once `confirmed_at` is set: until the person has
    typed a code made from it, a secret waits in `pending_secret`, for the one
    sign-in it was shown to (`pending_session_id`). `last_used_step` makes
    every code single-use; the failure fields lock code checking for a while
    after too many wrong codes."""
    __tablename__ = "portal_user_totp"
    __table_args__ = (
        Index("uq_portal_user_totp_user_id", "user_id", unique=True),
    )
    # an `id` of its own: the key rotation reads and writes secrets by id
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("portal_users.id", ondelete="CASCADE"), nullable=False)
    secret: Mapped[str | None] = mapped_column(EncryptedSecret, nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    last_used_step: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    pending_secret: Mapped[str | None] = mapped_column(EncryptedSecret, nullable=True)
    # the one sign-in that was shown the waiting secret - only it may confirm it
    # (no foreign key: sessions are deleted after a while)
    pending_session_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    # since when it waits, and the wrong codes it took: it waits a while and takes a few
    pending_since: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    pending_misses: Mapped[int] = mapped_column(Integer, nullable=False, default=0,
                                                server_default="0")
    failed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0,
                                              server_default="0")
    failed_since: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    # the same count over a day: for a guesser who stays under the quick one
    failed_day_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0,
                                                  server_default="0")
    failed_day_since: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    # the END of the last lock - kept once it is over: a lock that follows it
    # within a day lasts longer (`lock_level`: how many have followed each other)
    locked_until: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    lock_level: Mapped[int] = mapped_column(Integer, nullable=False, default=0,
                                            server_default="0")
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)


class PortalRecoveryCode(Base):
    """One of an employee's ten recovery codes (Phase 6c): what signs them in
    once when the authenticator app is not at hand. The raw code is shown
    once; the row keeps its SHA-256 - without a key, so a key rotation locks
    no one out (80 random bits need no pepper). app/accounts/mfa.py"""
    __tablename__ = "portal_recovery_codes"
    __table_args__ = (
        Index("uq_portal_recovery_codes_user_code", "user_id", "code_hash", unique=True),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("portal_users.id", ondelete="CASCADE"), nullable=False)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)
    used_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)


class PortalDevice(Base):
    """A browser an employee completed a sign-in from (Phase 7a, N1/N2): one
    row per employee and device cookie - the same browser may be another
    employee's device too (a shared computer). The raw cookie exists only in
    the browser; the row keeps its SHA-256 (app/accounts/devices.py).
    `ua_family`: the browser it was first seen as; `ip_prefix` and
    `last_seen_at`: its latest completed sign-in. An administrator's devices
    are PhishAwareness's (N5) - none here. `trusted_until` (Phase 7b, N188):
    a right code typed on it from inside the trusted countries trusts it until
    the end of the organisation's day - N19 then asks for no code on another
    network inside them until then; NULL = not trusted (db._patch_schema adds
    the column to an existing portal.db)."""
    __tablename__ = "portal_devices"
    __table_args__ = (
        Index("uq_portal_devices_user_cookie", "user_id", "cookie_hash", unique=True),
        Index("ix_portal_devices_last_seen_at", "last_seen_at"),        # the 90-day cleanup
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("portal_users.id", ondelete="CASCADE"), nullable=False)
    cookie_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    ua_family: Mapped[str | None] = mapped_column(String(60), nullable=True)
    ip_prefix: Mapped[str | None] = mapped_column(String(50), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)
    last_seen_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)
    trusted_until: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)


# the job's queue of emails still to send, the administrators' list, and what
# still waits to be told to the administrators through PhishAwareness (N12)
EVENT_DUE = "notified_at IS NULL AND notify_after IS NOT NULL"
EVENT_TO_REVIEW = "listed_at IS NOT NULL AND reviewed_at IS NULL"
EVENT_ADMINS_DUE = "admins_told_at IS NULL AND admins_after IS NOT NULL"
EVENT_LISTED = "listed_at IS NOT NULL"      # the Activity list, open or reviewed (review DB5)


class PortalSignInEvent(Base):
    """Something about an employee's sign-ins worth telling them or their
    administrators (Phase 7a, N7/N8/N14/N20; app/accounts/sign_in_watch.py):
    where it came from, when the email about it is due (`notify_after`) and
    was sent (`notified_at` - the throttles read these), when it was put on
    the administrators' list (the Activity list) and reviewed - by whom,
    with a note - and, for the high-risk ones (Q2), since when the
    administrators are to hear of it through PhishAwareness (`admins_after`)
    and when PhishAwareness took it (`admins_told_at`): an outbox (N12) - and
    when an Activity entry went into the administrators' daily summary
    (`summarised_at` - Phase 7b, N200: upkeep.summarise; an existing
    portal.db gains it in db._patch_schema) and by which summary run
    (`summary_run` - FX88, N622: a fresh random value per run; patched in
    the same way).
    `kind` is a plain string (the watch's names). `session_id` names the
    sign-in with no foreign key: sessions are deleted after 90 days."""
    __tablename__ = "portal_sign_in_events"
    __table_args__ = (
        Index("ix_portal_sign_in_events_user_kind", "user_id", "kind", "created_at"),
        Index("ix_portal_sign_in_events_created_at", "created_at"),          # the 90-day cleanup
        Index("ix_portal_sign_in_events_due", "notify_after",
              sqlite_where=text(EVENT_DUE), postgresql_where=text(EVENT_DUE)),
        Index("ix_portal_sign_in_events_to_review", "listed_at",
              sqlite_where=text(EVENT_TO_REVIEW), postgresql_where=text(EVENT_TO_REVIEW)),
        Index("ix_portal_sign_in_events_admins_due", "admins_after",
              sqlite_where=text(EVENT_ADMINS_DUE), postgresql_where=text(EVENT_ADMINS_DUE)),
        # an existing portal.db gains it in db._patch_schema
        Index("ix_portal_sign_in_events_listed", "created_at",
              sqlite_where=text(EVENT_LISTED), postgresql_where=text(EVENT_LISTED)),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("portal_users.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    session_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    ua_family: Mapped[str | None] = mapped_column(String(60), nullable=True)
    ip_prefix: Mapped[str | None] = mapped_column(String(50), nullable=True)
    count: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)
    notify_after: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    notified_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    listed_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    review_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    admins_after: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    admins_told_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    summarised_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    summary_run: Mapped[str | None] = mapped_column(String(36), nullable=True)   # which run claimed it (FX88)


# "Allow until" (Phase 7b, N212): the countries listed with it ("these countries only" or
# "chosen countries" - one stored shape), or any country
ALLOW_LISTED = "listed"
ALLOW_ANY = "any"
SIGN_IN_ALLOWANCE_ACTIVE = "removed_at IS NULL"


class PortalSignInAllowance(Base):
    """"Allow until <date>" for an employee (Phase 7b, N191/N212; the backend's
    sign_in_allowances, for the portal): the employee may sign in from outside
    the trusted countries - the `countries` listed (scope ALLOW_LISTED), or
    any (ALLOW_ANY) - until `until`, unless removed first. Given on the
    Activity review by the portal's organisation administrators: PhishAwareness
    accounts, so `granted_by` and `removed_by` are their addresses. An
    administrator's own allowances are PhishAwareness's (N193, N342) - none
    here. `event_id`: the Activity entry it was given on - the 90-day cleanup
    keeps that entry while the allowance is active (its Remove is there,
    N214), and may delete it after (SET NULL). The cleanup deletes an
    allowance 90 days after it ended (N198)."""
    __tablename__ = "portal_sign_in_allowances"
    __table_args__ = (
        CheckConstraint("scope IN ('listed', 'any')", name="ck_portal_sign_in_allowances_scope"),
        Index("ix_portal_sign_in_allowances_active", "user_id", "until",          # an employee's active ones
              sqlite_where=text(SIGN_IN_ALLOWANCE_ACTIVE), postgresql_where=text(SIGN_IN_ALLOWANCE_ACTIVE)),
        Index("ix_portal_sign_in_allowances_event_id", "event_id"),              # the entry's own, SET NULL
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("portal_users.id", ondelete="CASCADE"), nullable=False)
    scope: Mapped[str] = mapped_column(String(10), nullable=False)
    countries: Mapped[list | None] = mapped_column(JSON, nullable=True)
    until: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False)
    granted_by: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)
    removed_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    removed_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    event_id: Mapped[str | None] = mapped_column(
        ForeignKey("portal_sign_in_events.id", ondelete="SET NULL"), nullable=True)


class PortalAuditLog(Base):
    """What was done to an employee's account, by whom and from where (Phase
    6c; Phase 6 Gate 1 Q6: resets must be audited) - an administrator's reset
    of two-step sign-in, a lock after too many wrong codes, a recovery code
    used. Read by the administrators' Activity list. No foreign keys (P5): a
    row outlives the account and the session it names, as in the backend's
    audit_log."""
    __tablename__ = "portal_audit_log"
    __table_args__ = (
        Index("ix_portal_audit_log_at", "at"),
        Index("ix_portal_audit_log_subject_id", "subject_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    # who did it: an administrator (their PhishAwareness id and address), the
    # employee themself, or no one (the portal itself)
    actor_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    actor_email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # whose account: a portal_users id, and its address at the time
    subject_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    subject_email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    session_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class PortalNetworkCountry(Base):
    """What the lookup service answered for a network (/24, /48), remembered
    for a day (Phase 7b, N204; the backend's network_countries): `country`
    NULL = it had none. The cleanup deletes rows older than 7 days."""
    __tablename__ = "portal_network_countries"
    __table_args__ = (
        Index("ix_portal_network_countries_answered_at", "answered_at"),   # the 7-day cleanup
    )
    network: Mapped[str] = mapped_column(String(50), primary_key=True)
    country: Mapped[str | None] = mapped_column(String(2), nullable=True)
    flag: Mapped[str | None] = mapped_column(String(20), nullable=True)
    answered_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)


class PortalCountryLookupDay(Base):
    """One day (UTC) of the lookup service (Phase 7b, N208, step 3b; the
    backend's country_lookup_days): how many questions were sent, and how
    many could not be asked. The daily cap reads it. Rows go after 90 days."""
    __tablename__ = "portal_country_lookup_days"
    day: Mapped[date] = mapped_column(Date(), primary_key=True)
    asked: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    not_asked: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))


class Module(Base):
    """A training module: on-page lesson (+ optional embedded video / external
    open-source resource) gated by a minimum dwell, followed by an exam."""
    __tablename__ = "modules"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    key: Mapped[str] = mapped_column(String(80), nullable=False, unique=True, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    kind: Mapped[str] = mapped_column(String(20), default=KIND_REMEDIATION)
    level: Mapped[int] = mapped_column(Integer, default=1)  # remediation ladder
    lesson_html: Mapped[str] = mapped_column(Text, default="")
    resource_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    video_embed_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    min_seconds: Mapped[int] = mapped_column(Integer, default=60)
    pass_threshold: Mapped[float] = mapped_column(Float, default=0.7)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=_now)

    questions: Mapped[list["Question"]] = relationship(
        back_populates="module", cascade="all, delete-orphan",
        order_by="Question.order")


class Question(Base):
    __tablename__ = "questions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    module_id: Mapped[str] = mapped_column(ForeignKey("modules.id"), index=True, nullable=False)
    order: Mapped[int] = mapped_column(Integer, default=0)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    choices: Mapped[list] = mapped_column(JSON, nullable=False)   # list[str]
    correct_index: Mapped[int] = mapped_column(Integer, nullable=False)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)

    module: Mapped["Module"] = relationship(back_populates="questions")


class Policy(Base):
    """An org policy employees must read and agree to. Uploading a new policy
    (or a new version) can automatically assign a remediation module."""
    __tablename__ = "policies"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    version: Mapped[str] = mapped_column(String(40), default="1.0")
    body_html: Mapped[str] = mapped_column(Text, default="")
    file_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    file_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    requires_ack: Mapped[bool] = mapped_column(Boolean, default=True)
    triggers_remediation: Mapped[bool] = mapped_column(Boolean, default=True)
    remediation_module_key: Mapped[str | None] = mapped_column(String(80), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=_now)

    acks: Mapped[list["PolicyAck"]] = relationship(
        back_populates="policy", cascade="all, delete-orphan")


class PolicyAck(Base):
    __tablename__ = "policy_acks"
    __table_args__ = (UniqueConstraint("policy_id", "user_id", name="uq_ack"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    policy_id: Mapped[str] = mapped_column(ForeignKey("policies.id"), index=True, nullable=False)
    user_id: Mapped[str] = mapped_column(ForeignKey("portal_users.id"), index=True, nullable=False)
    acknowledged_at: Mapped[datetime] = mapped_column(TZDateTime(), default=_now)

    policy: Mapped["Policy"] = relationship(back_populates="acks")
    user: Mapped["PortalUser"] = relationship(back_populates="acks")


class Assignment(Base):
    """A module assigned to a user, with server-tracked dwell (watched_seconds)
    so 'non-skippable' is enforced on the server, not just the UI."""
    __tablename__ = "assignments"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("portal_users.id"), index=True, nullable=False)
    module_id: Mapped[str] = mapped_column(ForeignKey("modules.id"), index=True, nullable=False)
    reason: Mapped[str] = mapped_column(String(30), default=REASON_MANUAL)
    status: Mapped[str] = mapped_column(String(20), default="assigned")  # assigned|in_progress|completed
    watched_seconds: Mapped[int] = mapped_column(Integer, default=0)
    # Server clock anchor for dwell credit: a heartbeat only earns the time
    # that really passed since this moment (see routes_employee.heartbeat).
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(
        TZDateTime(), nullable=True)
    best_score: Mapped[float] = mapped_column(Float, default=0.0)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    # Consecutive failed exam attempts since the lesson was last studied;
    # reaching the limit sends the employee back to re-study the lesson.
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    assigned_at: Mapped[datetime] = mapped_column(TZDateTime(), default=_now)
    completed_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)

    user: Mapped["PortalUser"] = relationship(back_populates="assignments")
    module: Mapped["Module"] = relationship()


class ExamAttempt(Base):
    __tablename__ = "exam_attempts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    assignment_id: Mapped[str] = mapped_column(ForeignKey("assignments.id"), index=True, nullable=False)
    user_id: Mapped[str] = mapped_column(ForeignKey("portal_users.id"), index=True, nullable=False)
    module_id: Mapped[str] = mapped_column(ForeignKey("modules.id"), index=True, nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    answers: Mapped[list | None] = mapped_column(JSON, nullable=True)
    attempted_at: Mapped[datetime] = mapped_column(TZDateTime(), default=_now)


class TicketConfig(Base):
    """Singleton: the outbound webhook to the org's ticketing system."""
    __tablename__ = "ticket_config"
    id: Mapped[str] = mapped_column(String(20), primary_key=True, default="singleton")
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    webhook_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    auth_header_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # deferred, as pa_service_token below: read only where a ticket is sent or Ticketing is shown
    auth_header_value: Mapped[str | None] = mapped_column(EncryptedSecret, nullable=True, deferred=True)
    system_label: Mapped[str] = mapped_column(String(80), default="Jira")
    updated_at: Mapped[datetime] = mapped_column(TZDateTime(), default=_now)


class TicketLog(Base):
    __tablename__ = "ticket_log"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    user_email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    event: Mapped[str] = mapped_column(String(60), default="inperson_awareness_required")
    payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ok: Mapped[bool] = mapped_column(Boolean, default=False)
    response_snippet: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=_now)


class Setting(Base):
    """Singleton: PhishAwareness connection + escalation parameters, editable
    from the admin Settings screen. NULL falls back to config.py boot values."""
    __tablename__ = "settings"
    id: Mapped[str] = mapped_column(String(20), primary_key=True, default="singleton")
    pa_base_url: Mapped[str | None] = mapped_column(String(300), nullable=True)
    pa_tenant_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    # Least-privilege service token issued by PhishAwareness (Manage ->
    # Integration -> rotate "portal_service_token"), scoped to only the
    # /portal signal surface - replaces a stored human operator email+
    # password, which granted this automation the full operator/admin JWT
    # blast radius. Write-only, encrypted at rest like every secret here.
    # deferred: read only where it is used (pa_client.resolve_conn) - the start
    # and every other load of the row go on when this server cannot decrypt it
    # (another PORTAL_ENCRYPTION_KEY), so it can be typed again in Settings
    pa_service_token: Mapped[str | None] = mapped_column(EncryptedSecret, nullable=True, deferred=True)
    onboarding_floor: Mapped[float | None] = mapped_column(Float, nullable=True)
    inperson_after_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(TZDateTime(), default=_now)
    # Phase 7b (N194): the organisation's trusted countries as PhishAwareness last
    # answered (mode, countries, time_zone, second_source) and when - read by the
    # upkeep job at every run (app/accounts/trusted_countries.py); NULL = never read,
    # or PhishAwareness has no such setting: Off. An existing portal.db gains both
    # columns in db._patch_schema.
    sign_in_countries: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    sign_in_countries_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    # S5 (N426): since when PhishAwareness has answered, in its own words, that it has
    # no such setting (a 404) - NULL once a read works; a day of it and the copy goes
    sign_in_countries_gone_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
