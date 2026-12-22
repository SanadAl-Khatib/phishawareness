"""
ORM models - the locked Capstone 2 schema.

Design rules honoured here:
  * `tenant_id` on EVERY tenant-scoped table (multi-tenancy is a later
    flip, not a rewrite).
  * Three-band employee schema (required / recommended / optional).
  * NO credential storage anywhere. On a submission we record only the
    booleans `submitted` (implicit as an event row) and `breached`.
    There is deliberately no password/secret column in this schema.
"""

from __future__ import annotations

import enum
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    ColumnElement,
    Date,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy import false as sa_false
from sqlalchemy import true as sa_true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.crypto import EncryptedSecret
from app.db.base import Base
from app.db.types import TZDateTime


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --- enums ---------------------------------------------------------------
class SeniorityLevel(str, enum.Enum):
    Staff = "Staff"
    Manager = "Manager"
    Director = "Director"
    Exec = "Exec"


class AttackVector(str, enum.Enum):
    link_only = "link_only"
    credential_harvest = "credential_harvest"
    attachment_download = "attachment_download"
    chatbot = "chatbot"
    mixed = "mixed"


class CampaignStatus(str, enum.Enum):
    draft = "draft"
    scheduled = "scheduled"
    running = "running"
    completed = "completed"
    halted = "halted"


class EventType(str, enum.Enum):
    opened = "opened"
    clicked = "clicked"
    dwell = "dwell"
    field_focus = "field_focus"
    typed_no_submit = "typed_no_submit"
    submitted = "submitted"
    download = "download"
    chatbot_turn = "chatbot_turn"
    chatbot_disclosure = "chatbot_disclosure"
    reported = "reported"
    sent = "sent"      # who was sent a campaign (Phase 9c, D1; scoring.engine.ignored_campaign)


class UserRole(str, enum.Enum):
    super_admin = "super_admin"
    org_admin = "org_admin"
    operator = "operator"
    dept_viewer = "dept_viewer"


class UserStatus(str, enum.Enum):
    invited = "invited"      # waiting for its setup/invite link to set a password
    active = "active"
    disabled = "disabled"    # kept for the record, can never sign in


class LinkPurpose(str, enum.Enum):
    setup = "setup"          # confirms the super admin's address (24 h)
    invite = "invite"        # a new account sets its own password (72 h)
    reset = "reset"          # a password reset (1 h)


class SetupPurpose(str, enum.Enum):
    first_run = "first_run"  # no super admin yet: a new code at every start
    recovery = "recovery"    # app.admin_recovery: a replacement super admin (1 h)


class SessionApp(str, enum.Enum):
    console = "console"            # the operator console
    portal_admin = "portal_admin"  # an administrator signed in to the portal


class SessionStage(str, enum.Enum):
    pending = "pending"  # password right, the second step (2FA code) still to come
    enrol = "enrol"      # password right, 2FA still to be set up - no data access
    active = "active"    # signed in


# --- tenancy -------------------------------------------------------------
class Tenant(Base):
    __tablename__ = "tenants"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=_now)
    # The six EncryptedSecret columns are deferred: a load of the row names none
    # of them, and a read of one loads - and decrypts - that one alone. Loading
    # all six with the row, one value this server cannot read (saved under an
    # ENCRYPTION_KEY it no longer has) stopped whatever only wanted the
    # organisation's name. In the model, not in a query: a query's defer() is
    # undone by a rollback (N3750). Read one while the row is a session's -
    # never first on a detached one - and only where its value is wanted:
    # whether it is set is asked of the column (manage/common._secrets_set).
    # Self-service integration credentials (managed from the Integration tab).
    # webhook_secret: per-tenant HMAC secret for the GoPhish webhook
    #                 (falls back to the env secret, then dev-accept, if unset).
    # ingest_token:   write-only token the landing-page beacon presents to
    #                 post interaction *metadata* (never credentials).
    webhook_secret: Mapped[str | None] = mapped_column(EncryptedSecret, nullable=True, deferred=True)
    ingest_token: Mapped[str | None] = mapped_column(EncryptedSecret, nullable=True, deferred=True)
    # Per-tenant scoring configuration, editable from the console (Manage ->
    # Settings). NULL means "use the server default" (env HRS_AGGREGATION /
    # HRS_BLEND_ALPHA). Keeping this on the tenant lets each org tune the
    # aggregation model without a redeploy; recompute applies the change.
    hrs_aggregation: Mapped[str | None] = mapped_column(String(16), nullable=True)
    hrs_blend_alpha: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Per-tenant GoPhish REST API connection (Manage -> Integration -> GoPhish
    # sync). base_url points at the tenant's GoPhish admin server; api_key is
    # write-only (status shown as a boolean, value never returned). An own key
    # is used against base_url, or the server GOPHISH_API_URL when base_url is
    # NULL. Without one, the server GOPHISH_API_KEY applies only on a
    # single-tenant install and only against the server URL (audit C4; see
    # gophish_sync.connection).
    gophish_base_url: Mapped[str | None] = mapped_column(String(300), nullable=True)
    gophish_api_key: Mapped[str | None] = mapped_column(EncryptedSecret, nullable=True, deferred=True)
    # NULL -> inherit the server-wide GOPHISH_VERIFY_TLS default; an explicit
    # true/false lets this tenant verify (or skip) TLS on its own GoPhish
    # server independently of every other tenant sharing this deployment.
    gophish_verify_tls: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    # Least-privilege service token the Awareness & Remediation Portal
    # presents (header X-Portal-Token) to authenticate its automation calls
    # to the /portal surface - scoped to exactly that surface, unlike the
    # full operator/admin JWT this replaced. Write-only, rotatable, encrypted
    # at rest like every other secret column here.
    portal_service_token: Mapped[str | None] = mapped_column(EncryptedSecret, nullable=True, deferred=True)
    # Microsoft Entra ID (Azure AD) directory connection (Manage -> Integration
    # -> Directory). client_secret is write-only (status shown as a boolean).
    # All or nothing; all NULL -> the server ENTRA_* values, on a single-tenant
    # install only (N3, app.tenancy). Used only to READ
    # directory user metadata into the roster; no user credentials are stored.
    entra_tenant_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    entra_client_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    entra_client_secret: Mapped[str | None] = mapped_column(EncryptedSecret, nullable=True, deferred=True)
    # On-prem Active Directory over LDAP (alternative directory source).
    # bind_password is write-only. All or nothing; all NULL -> the server LDAP_*
    # values, on a single-tenant install only (N3). Reads directory metadata only.
    ldap_uri: Mapped[str | None] = mapped_column(String(200), nullable=True)
    ldap_bind_dn: Mapped[str | None] = mapped_column(String(300), nullable=True)
    ldap_bind_password: Mapped[str | None] = mapped_column(EncryptedSecret, nullable=True, deferred=True)
    ldap_base_dn: Mapped[str | None] = mapped_column(String(300), nullable=True)
    ldap_user_filter: Mapped[str | None] = mapped_column(String(400), nullable=True)

    employees: Mapped[list["Employee"]] = relationship(
        back_populates="tenant", cascade="all, delete-orphan")
    campaigns: Mapped[list["Campaign"]] = relationship(
        back_populates="tenant", cascade="all, delete-orphan")


class CompanyProfile(Base):
    __tablename__ = "company_profiles"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True, nullable=False)
    # required
    org_name: Mapped[str] = mapped_column(String(200), nullable=False)
    industry: Mapped[str] = mapped_column(String(120), nullable=False)
    sending_domain: Mapped[str] = mapped_column(String(200), nullable=False)
    locale: Mapped[str] = mapped_column(String(20), default="en")
    # optional (high value)
    logo_url: Mapped[str | None] = mapped_column(String(500))
    brand_color: Mapped[str | None] = mapped_column(String(20))
    footer_style: Mapped[str | None] = mapped_column(Text)
    key_contacts: Mapped[dict | None] = mapped_column(JSON)  # {role: email}
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=_now)


class CompanyEvent(Base):
    """Contextual hooks the (external) lure generator can reference."""
    __tablename__ = "company_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    event_date: Mapped[datetime | None] = mapped_column(TZDateTime())
    tags: Mapped[list | None] = mapped_column(JSON)  # ["O365 migration", ...]


# --- people --------------------------------------------------------------
class Employee(Base):
    __tablename__ = "employees"
    # One person per email within a tenant (audit H10): every event, score
    # and campaign target joins on it. Emails are stored lower-cased and
    # trimmed (see app.db.maintenance.normalise_email). A unique INDEX, not a
    # constraint: migrations and the create_all startup path must build the
    # same object, or switching a database to Alembic breaks.
    __table_args__ = (
        Index("uq_employees_tenant_email", "tenant_id", "email", unique=True),
        Index("uq_employees_tenant_directory_id", "tenant_id", "directory_id", unique=True),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False)
    # hard-required
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    email: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    department: Mapped[str] = mapped_column(String(120), nullable=False)
    job_title: Mapped[str] = mapped_column(String(160), nullable=False)
    # strongly recommended (unlocks Tier 3)
    manager_email: Mapped[str | None] = mapped_column(String(200))
    seniority_level: Mapped[SeniorityLevel | None] = mapped_column(
        Enum(SeniorityLevel, native_enum=False, length=20))
    # optional enrichment
    office_location: Mapped[str | None] = mapped_column(String(160))
    start_date: Mapped[datetime | None] = mapped_column(TZDateTime())
    primary_tools: Mapped[str | None] = mapped_column(String(300))
    current_projects: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=_now)
    # --- signals written by the Awareness & Remediation Portal (separate app) ---
    # risk_floor: a baseline HRS the score is held at-or-above (e.g. a new hire
    #   set to Moderate after onboarding, until real behaviour supersedes it).
    # needs_inperson_awareness: set when a user is stuck High/Critical too long;
    #   surfaced as a badge and used to raise an external ticket.
    risk_floor: Mapped[float | None] = mapped_column(Float, nullable=True)
    needs_inperson_awareness: Mapped[bool] = mapped_column(Boolean, default=False)
    # --- lifecycle (audit M6) ---
    # directory_id: the directory's own stable id for this person (Entra
    #   object id, AD objectGUID) - a changed email updates the same record.
    # active: False once the directory no longer lists the person (or their
    #   account is disabled). History stays; they drop out of scores,
    #   dashboards, targeting and the portal until they are active again.
    directory_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True,
                                         server_default=sa_true())
    deactivated_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    inperson_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    inperson_since: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)

    tenant: Mapped["Tenant"] = relationship(back_populates="employees")
    events: Mapped[list["InteractionEvent"]] = relationship(
        back_populates="employee", cascade="all, delete-orphan")


# --- campaigns -----------------------------------------------------------
class Campaign(Base):
    __tablename__ = "campaigns"
    # every GoPhish webhook/sync/beacon lookup filters on both columns
    __table_args__ = (
        Index("ix_campaigns_tenant_external_ref", "tenant_id", "external_ref"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    tier: Mapped[int] = mapped_column(Integer, nullable=False)  # 1,2,3
    attack_vector: Mapped[AttackVector] = mapped_column(
        Enum(AttackVector, native_enum=False, length=30), nullable=False)
    status: Mapped[CampaignStatus] = mapped_column(
        Enum(CampaignStatus, native_enum=False, length=20),
        default=CampaignStatus.draft)
    # optional link to an external simulator's campaign (e.g. a GoPhish
    # campaign_id) so inbound webhook events can be mapped to this campaign.
    external_ref: Mapped[str | None] = mapped_column(String(120), index=True)
    scheduled_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=_now)

    tenant: Mapped["Tenant"] = relationship(back_populates="campaigns")
    targets: Mapped[list["CampaignTarget"]] = relationship(
        back_populates="campaign", cascade="all, delete-orphan")
    events: Mapped[list["InteractionEvent"]] = relationship(
        back_populates="campaign", cascade="all, delete-orphan")
    # a local run's row (Phase 9c, S2): the database deletes it with the campaign (ON DELETE CASCADE) -
    # passive, so the ORM never loads it to delete it, on SQLite as on Postgres
    sim_run: Mapped["SimRun | None"] = relationship(
        back_populates="campaign", cascade="all, delete-orphan", passive_deletes=True)


class CampaignTarget(Base):
    """A specific employee in a campaign. `assigned_vector` resolves the
    concrete vector for 'mixed' campaigns (per-recipient randomisation).

    For a GoPhish campaign `gophish_rid` is GoPhish's own random per-recipient
    id: the only thing the public landing-page beacon may identify someone by
    (audit C2). Recorded from the launch result, the sync and the signed
    webhook - see app.integrations.recipients. For a local run (Phase 9c: its
    campaign has a SimRun row) it is OUR random per-recipient id, made when
    the run is created - secrets.token_urlsafe(16), 22 characters (decision
    20): the `?rid=` of the run's traced link, never shown to Claude. Going
    back to 9b, migration f0a1b2c3d4e5's downgrade empties the local runs'
    rids first (SR-17)."""
    __tablename__ = "campaign_targets"
    __table_args__ = (
        Index("uq_campaign_targets_campaign_employee", "campaign_id", "employee_id",
              unique=True),
        Index("uq_campaign_targets_tenant_rid", "tenant_id", "gophish_rid", unique=True),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("campaigns.id"), nullable=False)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True, nullable=False)
    assigned_vector: Mapped[AttackVector] = mapped_column(
        Enum(AttackVector, native_enum=False, length=30), nullable=False)
    effective_tier: Mapped[int] = mapped_column(Integer, nullable=False)  # after fallback
    gophish_rid: Mapped[str | None] = mapped_column(String(64), nullable=True)

    campaign: Mapped["Campaign"] = relationship(back_populates="targets")


class BeaconPending(Base):
    """Landing-page beacon events for a GoPhish rid not known yet - the page
    often loads before GoPhish's own webhook reports the recipient. Applied
    when the rid arrives; kept at most a day and capped per tenant, because
    the beacon's token is public (see app.integrations.beacon)."""
    __tablename__ = "beacon_pending"
    __table_args__ = (
        Index("ix_beacon_pending_tenant_rid", "tenant_id", "gophish_rid"),
        Index("ix_beacon_pending_tenant_received", "tenant_id", "received_at"),  # TTL purge
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False)
    gophish_rid: Mapped[str] = mapped_column(String(64), nullable=False)
    events: Mapped[list] = mapped_column(JSON, nullable=False)  # [{"type", "seconds"?}]
    received_at: Mapped[datetime] = mapped_column(TZDateTime(), default=_now)


# --- events (the scoring inputs) ----------------------------------------
class InteractionEvent(Base):
    """One behavioural signal. Carries only metadata - never a credential.

    `value`   : dwell seconds (for `dwell`); otherwise null. The landing
                beacon keeps a person's stays in a campaign in two rows at
                most - the first, and the first above the 10 s that score -,
                each dated when it came and raised to the longest since
                (recipients.record_landing_events; N3690).
    `breached`: only meaningful on `submitted`: whether the password is
                known from a leak, as the script that sent the event says -
                no page of this repository makes that check, and GoPhish's
                events, the beacon's and a local run's leave it empty. The
                password itself never reaches the server.
    """
    __tablename__ = "interaction_events"
    # the "stored already?" lookup every ingestion path makes (audit M4)
    __table_args__ = (
        Index("ix_interaction_events_dedupe",
              "campaign_id", "employee_id", "event_type", "occurred_at"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True, nullable=False)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("campaigns.id"), nullable=False)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True, nullable=False)
    event_type: Mapped[EventType] = mapped_column(
        Enum(EventType, native_enum=False, length=30), nullable=False)
    value: Mapped[float | None] = mapped_column(Float)
    breached: Mapped[bool | None] = mapped_column(Boolean)
    occurred_at: Mapped[datetime] = mapped_column(TZDateTime(), default=_now)
    event_metadata: Mapped[dict | None] = mapped_column(JSON)

    campaign: Mapped["Campaign"] = relationship(back_populates="events")
    employee: Mapped["Employee"] = relationship(back_populates="events")


def known_event_kinds() -> ColumnElement[bool]:
    """The condition every read of the events goes by (the MLE review's M3; the manager's N3005): an event of
    a kind this version does not know - a newer version's, read after going back to this one (Phase 9c plans
    "sent", with no migration: GATE1_PHASE9B.md 4.4) - is left out as if it were not there. The column holds
    any text (a VARCHAR, no database check, on SQLite and on Postgres), and a value no EventType member names
    fails its read (LookupError). The deletes take every kind: a row goes with its campaign or person."""
    return InteractionEvent.event_type.in_(list(EventType))


# --- computed scores (cache of engine output) ---------------------------
# One cached row per (campaign, employee) and per employee (audit H14): a
# recompute replaces the tenant's rows, and two overlapping recomputes could
# otherwise both insert. Unique INDEXES, like the other uniqueness rules.
class CampaignScoreRow(Base):
    __tablename__ = "campaign_scores"
    __table_args__ = (
        Index("uq_campaign_scores_campaign_employee", "campaign_id", "employee_id", unique=True),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True, nullable=False)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("campaigns.id"), nullable=False)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True, nullable=False)
    compromise_depth: Mapped[float] = mapped_column(Float, nullable=False)
    campaign_risk_severity: Mapped[float] = mapped_column(Float, nullable=False)
    campaign_risk_susceptibility: Mapped[float] = mapped_column(Float, nullable=False)
    penetration_ratio: Mapped[float] = mapped_column(Float, nullable=False)
    reported: Mapped[bool] = mapped_column(Boolean, default=False)
    breached: Mapped[bool] = mapped_column(Boolean, default=False)
    reasons: Mapped[list | None] = mapped_column(JSON)
    computed_at: Mapped[datetime] = mapped_column(TZDateTime(), default=_now)


class EmployeeScoreRow(Base):
    __tablename__ = "employee_scores"
    __table_args__ = (
        Index("uq_employee_scores_tenant_employee", "tenant_id", "employee_id", unique=True),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True, nullable=False)
    hrs: Mapped[float] = mapped_column(Float, nullable=False)
    hrs_band: Mapped[str] = mapped_column(String(20), nullable=False)
    susceptibility_index: Mapped[float] = mapped_column(Float, nullable=False)
    org_risk: Mapped[float] = mapped_column(Float, nullable=False)
    campaigns_scored: Mapped[int] = mapped_column(Integer, default=0)
    # Of them, those engaged with - a click or deeper (engine.CampaignScore.engaged): counted with the
    # scores at each recompute, so the portal's sync compares counts of one moment (Phase 9b, N2926). NULL
    # - not known - in a row stored before the column was added, until the organisation's next recompute:
    # the portal then goes by campaigns_scored (N2921). Migration d8e9f0a1b2c3.
    campaigns_engaged: Mapped[int | None] = mapped_column(Integer, nullable=True)
    summary: Mapped[str | None] = mapped_column(Text)
    computed_at: Mapped[datetime] = mapped_column(TZDateTime(), default=_now)


# --- Campaign alerts: what each account has seen (Phase 8, N1404) ----------
class CampaignAlertsSeen(Base):
    """What an account has been shown of a campaign's submissions in Campaign
    alerts (the user's answer N1404: remembered on the server, per account):
    the campaign's `submitted` figure as the campaigns read serves it to that
    account, at the last opening that showed it (api/routes_dashboard.py
    `campaigns_seen`). No row: nothing seen. One row per account and
    campaign; it goes with its account, its campaign and its organisation
    (each key cascades), and when what the account is served changes
    (manage/users.update_user, N1504). A figure - no name, no address."""
    __tablename__ = "campaign_alerts_seen"
    __table_args__ = (
        Index("ix_campaign_alerts_seen_campaign_id", "campaign_id"),     # the campaign's cascade
        Index("ix_campaign_alerts_seen_tenant_id", "tenant_id"),         # the organisation's cascade
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    campaign_id: Mapped[str] = mapped_column(
        ForeignKey("campaigns.id", ondelete="CASCADE"), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    seen: Mapped[int] = mapped_column(Integer, nullable=False)


# --- dashboard users (our app's own auth; NOT harvested creds) ----------
class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str | None] = mapped_column(ForeignKey("tenants.id"), index=True)  # null = super_admin
    email: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    # NULL until the account's setup/invite link sets one - such an account
    # can never sign in
    password_hash: Mapped[str | None] = mapped_column(String(255))
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, native_enum=False, length=20), nullable=False)
    department_scope: Mapped[str | None] = mapped_column(String(120))  # for dept_viewer
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=_now)
    # A new account starts invited (fail-safe: a code path that forgets to set
    # the status creates an account nobody can sign in to). The DATABASE
    # default is "active": it only ever applied to the accounts that existed
    # when the column was added.
    status: Mapped[UserStatus] = mapped_column(
        Enum(UserStatus, native_enum=False, length=20), nullable=False,
        default=UserStatus.invited, server_default=UserStatus.active.value)
    # when a setup/invite link proved the address; NULL for accounts made
    # before email confirmation existed
    confirmed_at: Mapped[datetime | None] = mapped_column(TZDateTime())


# one account per address, whatever its case (migration d6e7f8a9b0c1; review
# DB-M4) - also serves the sign-in / "Forgot password?" lookups by lower(email).
# A later SQLite batch migration on users drops it silently: re-create it there
# (see that migration's docstring).
Index("uq_users_email_lower", func.lower(User.email), unique=True)


class AccountLink(Base):
    """A single-use, expiring link emailed to an account (setup, invite,
    password reset). The raw token exists only in the email; the database
    keeps its SHA-256, so a copy of the database cannot be used to sign in."""
    __tablename__ = "account_links"
    __table_args__ = (
        Index("uq_account_links_token_hash", "token_hash", unique=True),
        Index("ix_account_links_user_purpose", "user_id", "purpose"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    purpose: Mapped[LinkPurpose] = mapped_column(
        Enum(LinkPurpose, native_enum=False, length=20), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str | None] = mapped_column(String(200))    # actor, like AuditLog.actor
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)
    expires_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    revoked_at: Mapped[datetime | None] = mapped_column(TZDateTime())


SETUP_CODE_ROW = "current"


class SetupCode(Base):
    """The one-time code printed on the server console: it creates the first
    super admin, or (app.admin_recovery) a replacement for a lost one. At
    most one row, and only the code's SHA-256 is stored."""
    __tablename__ = "setup_codes"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=SETUP_CODE_ROW)
    purpose: Mapped[SetupPurpose] = mapped_column(
        Enum(SetupPurpose, native_enum=False, length=20), nullable=False)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)
    expires_at: Mapped[datetime | None] = mapped_column(TZDateTime())   # NULL: first run
    failed_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0,
                                                 server_default="0")


# a person's one live session per app: stage active and not revoked
ACTIVE_SESSION = "stage = 'active' AND revoked_at IS NULL"


class AuthSession(Base):
    """A server-side sign-in (audit H1; decision "Sessions"). The raw token
    exists only in the browser's cookie; the row keeps HMAC-SHA256(SECRET_KEY,
    token), so a copy of the database cannot sign anyone in and a new
    SECRET_KEY ends every session (app/accounts/sessions.py). The partial
    unique index allows each person at most ONE active, unrevoked session per
    app: the database itself enforces "the newest sign-in wins"."""
    __tablename__ = "auth_sessions"
    __table_args__ = (
        Index("uq_auth_sessions_token_hash", "token_hash", unique=True),
        Index("ix_auth_sessions_user_app", "user_id", "app"),
        Index("uq_auth_sessions_one_active", "user_id", "app", unique=True,
              sqlite_where=text(ACTIVE_SESSION), postgresql_where=text(ACTIVE_SESSION)),
    )
    # the session's id names it in audit rows and on screens - never a credential
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    app: Mapped[SessionApp] = mapped_column(
        Enum(SessionApp, native_enum=False, length=20), nullable=False)
    # fail-safe default: a code path that forgets the stage gives no access
    stage: Mapped[SessionStage] = mapped_column(
        Enum(SessionStage, native_enum=False, length=20), nullable=False,
        default=SessionStage.pending)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)
    last_seen_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)
    expires_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False)  # absolute end
    # where it was signed in from (shown to the owner; Phase 7's alerts)
    ip: Mapped[str | None] = mapped_column(String(45))
    ua: Mapped[str | None] = mapped_column(String(300))
    ua_family: Mapped[str | None] = mapped_column(String(60))
    ip_prefix: Mapped[str | None] = mapped_column(String(50))
    mfa_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0,
                                              server_default="0")
    revoked_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    revoked_reason: Mapped[str | None] = mapped_column(String(30))
    replaced_by: Mapped[str | None] = mapped_column(String(36))   # the session that won


class ServiceToken(Base):
    """What a script signs in with (Phase 6a-1; Gate 1 Q4) - never a person's
    session. One organisation, named scopes, a fixed expiry. The raw token
    ("pa_svc_" + 256 random bits) is shown once; the database keeps its
    SHA-256, so a copy of the database opens nothing (and a new SECRET_KEY
    does not stop the organisation's scripts). app/accounts/service_tokens.py"""
    __tablename__ = "service_tokens"
    __table_args__ = (
        Index("uq_service_tokens_token_hash", "token_hash", unique=True),
        Index("ix_service_tokens_tenant_id", "tenant_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    scopes: Mapped[list] = mapped_column(JSON, nullable=False)
    created_by: Mapped[str | None] = mapped_column(String(200))    # actor, like AuditLog.actor
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)
    expires_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    revoked_at: Mapped[datetime | None] = mapped_column(TZDateTime())


class UserTotp(Base):
    """A person's authenticator app (Phase 6b; decision "2FA": required for
    every account). `secret` is what the app and the server share - stored
    encrypted, and re-keyed with the other secrets (app/crypto.py walks the
    models) - and counts only once `confirmed_at` is set: until the person has
    typed a code made from it, a secret waits in `pending_secret`, for the one
    sign-in it was shown to (`pending_session_id`).
    `last_used_step` makes every code single-use; the failure fields lock code
    checking for a while after too many wrong codes. app/accounts/mfa.py"""
    __tablename__ = "user_totp"
    __table_args__ = (
        Index("uq_user_totp_user_id", "user_id", unique=True),
    )
    # an `id` of its own: the key rotation reads and writes secrets by id
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    secret: Mapped[str | None] = mapped_column(EncryptedSecret)
    confirmed_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    last_used_step: Mapped[int | None] = mapped_column(BigInteger)
    pending_secret: Mapped[str | None] = mapped_column(EncryptedSecret)
    # the one sign-in that was shown the waiting secret - only it may confirm it
    # (no foreign key: sessions are deleted after a while, like audit rows' ids)
    pending_session_id: Mapped[str | None] = mapped_column(String(36))
    # since when it waits, and the wrong codes it took: it waits a while and
    # takes a few (review S2)
    pending_since: Mapped[datetime | None] = mapped_column(TZDateTime())
    pending_misses: Mapped[int] = mapped_column(Integer, nullable=False, default=0,
                                                server_default="0")
    failed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0,
                                              server_default="0")
    failed_since: Mapped[datetime | None] = mapped_column(TZDateTime())
    # the same count over a day: for a guesser who stays under the quick one (review S1)
    failed_day_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0,
                                                  server_default="0")
    failed_day_since: Mapped[datetime | None] = mapped_column(TZDateTime())
    # the END of the last lock - kept once it is over: a lock that follows it
    # within a day lasts longer (`lock_level`: how many have followed each other)
    locked_until: Mapped[datetime | None] = mapped_column(TZDateTime())
    lock_level: Mapped[int] = mapped_column(Integer, nullable=False, default=0,
                                            server_default="0")
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)


class RecoveryCode(Base):
    """One of a person's ten recovery codes (Phase 6b; decision "2FA"): what
    signs them in once when the authenticator app is not at hand. The raw
    code is shown once; the row keeps its SHA-256 - without SECRET_KEY, so a
    key rotation locks no one out (80 random bits need no pepper).
    app/accounts/mfa.py"""
    __tablename__ = "recovery_codes"
    __table_args__ = (
        Index("uq_recovery_codes_user_code", "user_id", "code_hash", unique=True),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)
    used_at: Mapped[datetime | None] = mapped_column(TZDateTime())


# --- new-device alerts (Phase 7a) -----------------------------------------
class Device(Base):
    """A browser a person completed a sign-in from (Phase 7a, N1/N2): one row
    per person, app and device cookie - the same browser may be another
    person's device too (a shared computer). The raw cookie exists only in
    the browser; the row keeps its SHA-256 (app/accounts/devices.py).
    `ua_family`: the browser it was first seen as; `ip_prefix` and
    `last_seen_at`: its latest completed sign-in."""
    __tablename__ = "devices"
    __table_args__ = (
        Index("uq_devices_user_app_cookie", "user_id", "app", "cookie_hash", unique=True),
        Index("ix_devices_last_seen_at", "last_seen_at"),        # the 90-day cleanup
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    app: Mapped[SessionApp] = mapped_column(
        Enum(SessionApp, native_enum=False, length=20), nullable=False)
    cookie_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    ua_family: Mapped[str | None] = mapped_column(String(60))
    ip_prefix: Mapped[str | None] = mapped_column(String(50))
    first_seen_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)
    last_seen_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)
    # a right code on a network inside a trusted country: trusted until the end of that day (Phase 7b, N188)
    trusted_until: Mapped[datetime | None] = mapped_column(TZDateTime())


class SignInEventKind(str, enum.Enum):
    """What the sign-in watch noticed (app/accounts/sign_in_watch.py)."""
    new_device = "new_device"          # a completed sign-in from a browser not seen before
    new_network = "new_network"        # ... from a known one, on a network not used for 90 days
    copied_device = "copied_device"    # ... with a device cookie another browser was given
    tries_used_up = "tries_used_up"    # the password was right, then too many wrong codes
    code_lock = "code_lock"            # wrong codes locked the account's code checks
    different_browser = "different_browser"   # a session was used from another browser - ended
    network_code_failed = "network_code_failed"   # ... wrong codes from a network it had not used - ended
    wasnt_me = "wasnt_me"              # the person said a sign-in wasn't them (the Security page)
    device_forgotten = "device_forgotten"   # the person forgot one of their devices (the Security page)
    unfinished = "unfinished"          # the password was right - the second step may never come (N7)
    bad_code = "bad_code"              # the portal's one-call sign-in: the password right, the code wrong
    network_paused = "network_paused"  # a session was asked for the code on a new network (N19)
    wrong_password = "wrong_password"  # wrong passwords for the account in one minute - `count` (Q5)
    heavy_guessing = "heavy_guessing"  # wrong_passwords.HEAVY of them within an hour (Q5) - listed
    wasnt_me_mail_failed = "wasnt_me_mail_failed"   # "This wasn't me": its reset link not sent - listed
    outside_country = "outside_country"   # signed in from outside the trusted countries (Phase 7b, N189)
    blocked_country = "blocked_country"   # ... and stopped there: Block (N190)


# the job's queue of emails still to send, and the administrators' "To review" list
EVENT_DUE = "notified_at IS NULL AND notify_after IS NOT NULL"
EVENT_TO_REVIEW = "listed_at IS NOT NULL AND reviewed_at IS NULL"
EVENT_LISTED = "listed_at IS NOT NULL"      # ... open or reviewed, newest first (review DB5)


class SignInEvent(Base):
    """Something about a person's sign-ins worth telling them or their
    administrators (Phase 7a, N7/N8/N14/N20): where it came from, when the
    email about it is due (`notify_after`) and was sent (`notified_at` - the
    throttles read these), when it went into the administrators' daily
    summary, and when it was put on their "To review" list and reviewed - by
    whom, with a note. `session_id` names the sign-in with no foreign key:
    sessions are deleted after 90 days (like AuditLog's)."""
    __tablename__ = "sign_in_events"
    __table_args__ = (
        Index("ix_sign_in_events_user_kind", "user_id", "kind", "created_at"),   # throttles, Security page
        Index("ix_sign_in_events_created_at", "created_at"),                      # the 90-day cleanup
        Index("ix_sign_in_events_due", "notify_after",
              sqlite_where=text(EVENT_DUE), postgresql_where=text(EVENT_DUE)),
        Index("ix_sign_in_events_to_review", "listed_at",
              sqlite_where=text(EVENT_TO_REVIEW), postgresql_where=text(EVENT_TO_REVIEW)),
        Index("ix_sign_in_events_listed", "created_at",                         # the list, either state
              sqlite_where=text(EVENT_LISTED), postgresql_where=text(EVENT_LISTED)),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    app: Mapped[SessionApp] = mapped_column(
        Enum(SessionApp, native_enum=False, length=20), nullable=False)
    kind: Mapped[SignInEventKind] = mapped_column(
        Enum(SignInEventKind, native_enum=False, length=30), nullable=False)
    session_id: Mapped[str | None] = mapped_column(String(36))
    ua_family: Mapped[str | None] = mapped_column(String(60))
    ip_prefix: Mapped[str | None] = mapped_column(String(50))
    count: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    detail: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)
    notify_after: Mapped[datetime | None] = mapped_column(TZDateTime())
    notified_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    summarised_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    listed_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    reviewed_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    reviewed_by: Mapped[str | None] = mapped_column(String(200))     # actor, like AuditLog.actor
    review_note: Mapped[str | None] = mapped_column(String(500))


class SessionNetwork(Base):
    """A network (/24, /48 - sessions.ip_prefix) a running session was asked
    about or confirmed on with a code (Phase 7a, N19), and the wrong codes
    typed from it. Deleted with its session."""
    __tablename__ = "session_networks"
    __table_args__ = (
        Index("uq_session_networks_session_prefix", "session_id", "ip_prefix", unique=True),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("auth_sessions.id", ondelete="CASCADE"), nullable=False)
    ip_prefix: Mapped[str] = mapped_column(String(50), nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)
    confirmed_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    misses: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")


# --- trusted countries (Phase 7b) ------------------------------------------
class CountryMode(str, enum.Enum):
    off = "off"
    alert = "alert"      # a sign-in from outside completes, and is told (N189)
    block = "block"      # ... waits for an administrator's "Allow until" (N190)


class AllowanceScope(str, enum.Enum):
    listed = "listed"    # the countries listed with it (N212: "these countries only" or "chosen countries")
    any = "any"          # all countries


class SignInCountries(Base):
    """An organisation's trusted countries (Phase 7b, N185/N209): no row =
    Off. `countries`: ISO 3166-1 alpha-2 codes; `time_zone`: an IANA name
    (the end of the day for N188); `second_source`: also ask the lookup
    service (N201). Who saved it last, and when."""
    __tablename__ = "sign_in_countries"
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True)
    mode: Mapped[CountryMode] = mapped_column(
        Enum(CountryMode, native_enum=False, length=10), nullable=False)
    countries: Mapped[list] = mapped_column(JSON, nullable=False)
    time_zone: Mapped[str | None] = mapped_column(String(64))
    second_source: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False,
                                                server_default=sa_false())
    updated_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)
    updated_by: Mapped[str | None] = mapped_column(String(200))     # actor, like AuditLog.actor
    # when the organisation's portal last read it (FX18, N501): its proved GET notes it - NULL, never noted
    portal_read_at: Mapped[datetime | None] = mapped_column(TZDateTime())


SIGN_IN_ALLOWANCE_ACTIVE = "removed_at IS NULL"


class SignInAllowance(Base):
    """"Allow until <date>" (Phase 7b, N191/N212): a person may sign in from
    outside the trusted countries - the `countries` listed, or any - until
    `until`, unless removed first. `event_id`: the "To review" entry it was
    given on - the 90-day cleanup of events keeps it while the allowance is
    active (its Remove is there, N214), and may delete it after (SET NULL)."""
    __tablename__ = "sign_in_allowances"
    __table_args__ = (
        Index("ix_sign_in_allowances_active", "user_id", "until",                # a person's active ones
              sqlite_where=text(SIGN_IN_ALLOWANCE_ACTIVE), postgresql_where=text(SIGN_IN_ALLOWANCE_ACTIVE)),
        Index("ix_sign_in_allowances_event_id", "event_id"),                    # the entry's own, SET NULL
        # the foreign key's own (FX27, N510): lock_person's key update and the cascade search by it
        Index("ix_sign_in_allowances_user_id", "user_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    scope: Mapped[AllowanceScope] = mapped_column(
        Enum(AllowanceScope, native_enum=False, length=10), nullable=False)
    countries: Mapped[list | None] = mapped_column(JSON)
    until: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False)
    granted_by: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)
    removed_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    removed_by: Mapped[str | None] = mapped_column(String(200))
    event_id: Mapped[str | None] = mapped_column(ForeignKey("sign_in_events.id", ondelete="SET NULL"))


class NetworkCountry(Base):
    """What the lookup service answered for a network (/24, /48), remembered
    for a day (Phase 7b, N204): `country` NULL = it had none."""
    __tablename__ = "network_countries"
    __table_args__ = (
        Index("ix_network_countries_answered_at", "answered_at"),             # the 7-day cleanup
    )
    network: Mapped[str] = mapped_column(String(50), primary_key=True)
    country: Mapped[str | None] = mapped_column(String(2))
    flag: Mapped[str | None] = mapped_column(String(20))
    answered_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)


class CountryLookupDay(Base):
    """One day (UTC) of the lookup service (Phase 7b, N208, step 3b): how
    many questions were sent, and how many could not be asked. The daily cap
    reads it; so will the daily summary. Rows go after 90 days."""
    __tablename__ = "country_lookup_days"
    day: Mapped[date] = mapped_column(Date(), primary_key=True)
    asked: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    not_asked: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))


# --- audit log (guardrail) ----------------------------------------------
AUDIT_TENANT_FK = "fk_audit_log_tenant_id_tenants"


class AuditLog(Base):
    __tablename__ = "audit_log"
    __table_args__ = (
        # an organisation's rows of one action since a time - N12's alert
        # throttle (review DB2): never the organisation's whole log
        Index("ix_audit_log_tenant_action_created", "tenant_id", "action", "created_at"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    # NULL for install-wide actions; otherwise a real tenant (audit L6). No
    # ON DELETE rule: a tenant's audit history must not silently vanish.
    tenant_id: Mapped[str | None] = mapped_column(
        ForeignKey("tenants.id", name=AUDIT_TENANT_FK), index=True)
    actor: Mapped[str | None] = mapped_column(String(200))
    action: Mapped[str] = mapped_column(String(200), nullable=False)
    detail: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=_now)
    # which sign-in wrote the row (Phase 6a-1). No foreign key on session_id:
    # old sessions can be deleted (90-day retention) without touching history.
    # Indexed (Phase 7a): the super administrator's visit note looks rows up by
    # session (oversight._noted_before - once per sign-in, organisation and process).
    session_id: Mapped[str | None] = mapped_column(String(36), index=True)
    ip: Mapped[str | None] = mapped_column(String(45))
    user_agent: Mapped[str | None] = mapped_column(String(300))


# --- the AI provider (Phase 9c, S1 - PLAN_PHASE9C_BUILD.md section 3; migration e9f0a1b2c3d4) ---------
AI_PROVIDER_ROW = "install"                 # the one row's id, always (SR-12) - as SETUP_CODE_ROW
# the model a new row starts with: the user's choice after the key sitting (20 Dec 2026; F-a, N3535) -
# decision 13's was claude-opus-5-5; migration a2b3c4d5e6f7 changes the default, never a saved row
AI_DEFAULT_MODEL = "claude-sonnet-5-5"


# The key's one read (N3327, K-h3 - the eighth adversarial check's kh2-2; S1's column, its run-time
# guard): the column's own type decrypts only inside `ai_key_read()`, which app.ai.client.key_for_call
# alone opens for its `select(AIProvider.api_key)` (the scan, test_ai_one_entry_point.py, keeps it there).
# Any other load of the column - an entity with undefer("*") or db.get(..., options=[undefer("*")]),
# db.refresh(row, ["api_key"]), a Core select of the table or its Column, through the metadata or
# sqlalchemy.inspect - raises AIKeyRefused before any plaintext exists, whatever the column holds. The
# writes (an INSERT, an assignment, an UPDATE's value) and a read of what is stored (type_coerce(api_key,
# String()), a raw SQL read - crypto's re-keying) never run the type's result processing. A context
# variable: per thread, so a block in one request opens nothing in another; reset when the block ends, an
# error's end too.
_AI_KEY_READ: ContextVar[bool] = ContextVar("ai_key_read", default=False)


class AIKeyRefused(RuntimeError):
    """The install's Claude key decrypted outside its one read (N3327) - the code's fault, never the user's
    (not a CryptoError: client.key_for_call reads that as a key to enter again)."""


@contextmanager
def ai_key_read() -> Iterator[None]:
    """The key's one read: inside this block alone AIProvider.api_key decrypts (client.key_for_call's)."""
    token = _AI_KEY_READ.set(True)
    try:
        yield
    finally:
        _AI_KEY_READ.reset(token)


class AIKeySecret(EncryptedSecret):
    """EncryptedSecret for the install's Claude key alone: decrypted only inside `ai_key_read()` (N3327) -
    refused before crypto.decrypt is reached. The same TEXT column and the same Fernet token (no migration);
    re-keyed with the other secrets (crypto._secret_columns finds it as an EncryptedSecret)."""
    cache_ok = True

    def process_result_value(self, value, dialect):
        if not _AI_KEY_READ.get():
            raise AIKeyRefused("the AI provider's key is read only by app.ai.client.key_for_call (N3327)")
        return super().process_result_value(value, dialect)


class AIProviderKind(str, enum.Enum):
    """The install's AI provider (decision 13): Claude, through Anthropic's API - this version's only one."""
    anthropic = "anthropic"


class AIProvider(Base):
    """The install's AI provider (Phase 9c; decisions 5-7, 12, 13, 45): ONE row for the whole install, its id
    always AI_PROVIDER_ROW - a second first save meets the primary key instead of making a second row (SR-12).
    Made by the super admin's first save; no row: no key, the defaults.

    `api_key`: the super admin's Claude key, write-only - stored encrypted, and re-keyed with the other
    secrets (app/crypto.py walks the models and reads each table's rows by `id`). Deferred WITH raiseload, in
    the model (a query's defer() is undone by a rollback - TR-19): a row loaded for its status never decrypts
    it, and reading `row.api_key` on it raises, so no status read, serialiser or audit diff can decrypt it
    unseen (SR-12). The client factory reads it alone - `select(AIProvider.api_key)`, inside `ai_key_read()`:
    its type, AIKeySecret, decrypts nowhere else, so a load that undoes the deferral (undefer("*"),
    refresh(row, ["api_key"]), a select of the table) raises AIKeyRefused (N3327); the status asks only
    whether it is set - `type_coerce(AIProvider.api_key, String())`, never decrypted. Who set it (an email,
    as the audit log names actors) and when.

    The model; the caps - people per run, drafts a (UTC) day, US cents a day (decision 7, N3106); who saved
    the form last. The last Test: when, whether it answered, how long it took, with which model, and a status
    word - never the key or the API's text (K7). `call_slot_a_at`, `call_slot_b_at`: the install's two Claude
    calls in flight - each taken with its start time by a conditional UPDATE of this row, free when NULL or
    older than 5 minutes (K6; N3128, SR-08)."""
    __tablename__ = "ai_provider"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=AI_PROVIDER_ROW)
    provider: Mapped[AIProviderKind] = mapped_column(
        Enum(AIProviderKind, native_enum=False, length=20), nullable=False,
        default=AIProviderKind.anthropic, server_default=AIProviderKind.anthropic.value)
    model: Mapped[str] = mapped_column(String(64), nullable=False, default=AI_DEFAULT_MODEL,
                                       server_default=AI_DEFAULT_MODEL)
    api_key: Mapped[str | None] = mapped_column(AIKeySecret, nullable=True, deferred=True,
                                                deferred_raiseload=True)
    key_set_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    key_set_by: Mapped[str | None] = mapped_column(String(200))     # actor, like AuditLog.actor
    per_run_cap: Mapped[int] = mapped_column(Integer, nullable=False, default=10, server_default=text("10"))
    daily_draft_cap: Mapped[int] = mapped_column(Integer, nullable=False, default=50,
                                                 server_default=text("50"))
    daily_cost_cap_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=500,
                                                      server_default=text("500"))
    updated_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)
    updated_by: Mapped[str | None] = mapped_column(String(200))     # actor, like AuditLog.actor
    last_test_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    last_test_ok: Mapped[bool | None] = mapped_column(Boolean)
    last_test_ms: Mapped[int | None] = mapped_column(Integer)
    last_test_model: Mapped[str | None] = mapped_column(String(64))
    last_test_detail: Mapped[str | None] = mapped_column(String(120))     # a status word
    call_slot_a_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    call_slot_b_at: Mapped[datetime | None] = mapped_column(TZDateTime())


class AIProviderTenant(Base):
    """An organisation the super admin allowed to draft with Claude (Phase 9c, decision 5): no row - not
    allowed; none by default (the demo seed ticks nothing, N3115). Who ticked it (an email) and when. It goes
    with its organisation (ON DELETE CASCADE): a tick never holds an organisation back."""
    __tablename__ = "ai_provider_tenants"
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True)
    ticked_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)
    ticked_by: Mapped[str] = mapped_column(String(200), nullable=False)     # actor, like AuditLog.actor


class AIDay(Base):
    """One day (UTC, as the country lookup's - N3108) of Claude's use (Phase 9c, decision 7): the drafts
    counted - Test calls and sample drafts too (decision 45) - the settled cost, and the worst cases reserved
    for the calls in flight, in millionths of a US dollar. The caps reserve here before each call and settle
    after it (K6, N3107). Rows go after 90 days, with the upkeep's daily cleanup (R7)."""
    __tablename__ = "ai_days"
    day: Mapped[date] = mapped_column(Date(), primary_key=True)
    drafts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    cost_micro_usd: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0,
                                                server_default=text("0"))
    reserved_micro_usd: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0,
                                                    server_default=text("0"))


# --- local runs (Phase 9c, S2 - PLAN_PHASE9C_BUILD.md section 3; migration f0a1b2c3d4e5) -----------------
class DraftKind(str, enum.Enum):
    """Whom of a run's people a draft is for (decision 4): `main` - the run's own tier; `tier2_fallback` - a
    Tier 3 run's people with no manager on file, who get a Tier 2 draft (decision 4 (1), N3120)."""
    main = "main"
    tier2_fallback = "tier2_fallback"


class DraftProvider(str, enum.Enum):
    """Who wrote a draft (decision 15): Claude, or the offline simulated provider - the same answer every time
    for a tier and vector, always labelled "Simulated - not written by Claude"."""
    anthropic = "anthropic"
    simulated = "simulated"


class DraftStatus(str, enum.Enum):
    """A draft's state (R2): `ready` - it passed the output gate and waits for its approval; `refused` -
    Claude declined (its category kept); `failed` - an error, a stop at max_tokens or a rule of the output
    gate (its name kept) - never approved; `approved` - for its run, its content never changes after (SR-04).
    """
    ready = "ready"
    refused = "refused"
    failed = "failed"
    approved = "approved"


class SimRun(Base):
    """What marks a campaign as a local run (Phase 9c; decision 1 (1), 6 (a): a table of its own, not a column
    of campaigns - the user's yes to N3123): one row a campaign, gone with it (ON DELETE CASCADE). The run's
    tier, vector, name and status stay the campaign's own (draft -> running -> completed or halted); its
    targets carry our own rid in gophish_rid (decision 20). The department of a department run; who created
    it, sent it, halted it and completed it, and when (emails - decision 44: removing an account never fails
    on them). `drafting_since`: the run's one draft in flight - free when NULL or older than 5 minutes (K6;
    N3128, SR-08). The events a draft uses are kept with each draft (AIDraft.events_used - CP-24)."""
    __tablename__ = "sim_runs"
    __table_args__ = (
        Index("ix_sim_runs_tenant_id", "tenant_id"),          # an organisation's runs (R1's list)
    )
    campaign_id: Mapped[str] = mapped_column(
        ForeignKey("campaigns.id", ondelete="CASCADE"), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False)
    department: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)
    created_by: Mapped[str] = mapped_column(String(200), nullable=False)     # actor, like AuditLog.actor
    sent_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    sent_by: Mapped[str | None] = mapped_column(String(200))
    halted_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    halted_by: Mapped[str | None] = mapped_column(String(200))
    completed_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    completed_by: Mapped[str | None] = mapped_column(String(200))
    drafting_since: Mapped[datetime | None] = mapped_column(TZDateTime())

    campaign: Mapped["Campaign"] = relationship(back_populates="sim_run")


class AIDraft(Base):
    """A run's draft (Phase 9c, R2): its organisation and run (gone with the run's campaign); its kind, tier
    and vector; who wrote it (Claude or the simulated provider) and its status; the model asked and the model
    that served; the usage per attempt (from usage.iterations) and the estimated cost in millionths of a US
    dollar; the stop reason, a refusal's category, an error's kind, how long it took; `content` - the gated
    fields only (K5's output gate; NULL for a draft that failed or was refused); `events_used` - the ids of
    the organisation's events given to Claude (CP-24). `kept_from_id`/`kept_from_at` - the earlier approved
    draft of the organisation this one is a copy of, and its date ("kept from <date>", decision 34, N3118):
    emptied if that draft goes. Who made it and approved it, and when (emails - decision 44)."""
    __tablename__ = "ai_drafts"
    __table_args__ = (
        Index("ix_ai_drafts_campaign_id", "campaign_id"),      # a run's drafts; its campaign's cascade
        Index("ix_ai_drafts_tenant_id", "tenant_id"),          # an organisation's approved drafts (N3118)
        Index("ix_ai_drafts_kept_from_id", "kept_from_id"),    # the copies emptied when their draft goes
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[DraftKind] = mapped_column(Enum(DraftKind, native_enum=False, length=20), nullable=False)
    tier: Mapped[int] = mapped_column(Integer, nullable=False)
    vector: Mapped[AttackVector] = mapped_column(Enum(AttackVector, native_enum=False, length=30),
                                                 nullable=False)
    provider: Mapped[DraftProvider] = mapped_column(Enum(DraftProvider, native_enum=False, length=20),
                                                    nullable=False)
    status: Mapped[DraftStatus] = mapped_column(Enum(DraftStatus, native_enum=False, length=20),
                                                nullable=False)
    model_asked: Mapped[str | None] = mapped_column(String(64))
    model_served: Mapped[str | None] = mapped_column(String(64))
    usage: Mapped[list | None] = mapped_column(JSON)
    cost_micro_usd: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0,
                                                server_default=text("0"))
    stop_reason: Mapped[str | None] = mapped_column(String(40))
    refusal_category: Mapped[str | None] = mapped_column(String(40))
    error_kind: Mapped[str | None] = mapped_column(String(40))
    elapsed_ms: Mapped[int | None] = mapped_column(Integer)
    content: Mapped[dict | None] = mapped_column(JSON)
    events_used: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    kept_from_id: Mapped[str | None] = mapped_column(ForeignKey("ai_drafts.id", ondelete="SET NULL"))
    kept_from_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)
    created_by: Mapped[str] = mapped_column(String(200), nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(TZDateTime())
    approved_by: Mapped[str | None] = mapped_column(String(200))


class SimMessage(Base):
    """Each person's email of a local run (Phase 9c, decision 2; R3): one a person and run. Gone with its
    run's campaign, its target and its person (the roster's delete - no merge ever meets a message, N3126);
    its `draft_id` emptied if its draft goes. Our frame's parts, plain text: the From line (`sender_name`,
    `sender_address`), the subject, and `body` - {greeting, paragraphs, button_label, sign_off}. No link: the
    link is made on read from the target's rid (R3). When it was sent."""
    __tablename__ = "sim_messages"
    __table_args__ = (
        # one a person and run - and the run's messages (its campaign's cascade) by its first column
        Index("uq_sim_messages_campaign_employee", "campaign_id", "employee_id", unique=True),
        Index("ix_sim_messages_target_id", "target_id"),        # its target's cascade
        Index("ix_sim_messages_employee_id", "employee_id"),    # its person's cascade (the roster's delete)
        Index("ix_sim_messages_draft_id", "draft_id"),          # emptied when its draft goes
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False)
    target_id: Mapped[str] = mapped_column(ForeignKey("campaign_targets.id", ondelete="CASCADE"),
                                           nullable=False)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), nullable=False)
    draft_id: Mapped[str | None] = mapped_column(ForeignKey("ai_drafts.id", ondelete="SET NULL"))
    sender_name: Mapped[str] = mapped_column(String(200), nullable=False)
    sender_address: Mapped[str] = mapped_column(String(200), nullable=False)
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[dict] = mapped_column(JSON, nullable=False)
    sent_at: Mapped[datetime] = mapped_column(TZDateTime(), nullable=False, default=_now)

    target: Mapped["CampaignTarget"] = relationship()
    employee: Mapped["Employee"] = relationship()
    draft: Mapped["AIDraft | None"] = relationship()
