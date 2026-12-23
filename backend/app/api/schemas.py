"""
API request/response schemas.

Safety boundary: the event schema accepts only behavioural *metadata* -
this endpoint must never become a capture sink. It has no field for a
password, a secret or a raw credential: one sent beside an event's own
fields is dropped, never stored, and a name in `event_metadata` that is or
holds a credential's word is refused.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator
from datetime import date, datetime
from typing import Annotated, Literal, Optional, Union

from pydantic import AfterValidator, BaseModel, Field, field_validator, model_validator

from app.accounts.service_tokens import SCOPES as SERVICE_TOKEN_SCOPES
from app.db.maintenance import normalise_email
from app.timeutil import as_utc


def _kept_in_utc(at: datetime) -> datetime:
    try:
        return as_utc(at)
    except OverflowError:
        raise ValueError("this time falls before the year 1 or after the year 9999 in UTC") from None


# A time that a request brings, in UTC as it is stored (N3780): one that cannot be converted, such as some
# programs' empty date with a local offset (0001-01-01T00:00:00+03:00), is refused with its field. Its
# conversion failed at the write otherwise, a plain 500.
RequestTime = Annotated[datetime, AfterValidator(_kept_in_utc)]

_FORBIDDEN_KEYS = {
    "password", "passwd", "pwd", "secret", "otp", "mfa_code", "token",
    "credential", "credentials", "pass", "pin", "cvv", "card",
}
# An event's metadata: a name in it is refused when one of its words is one of _FORBIDDEN_KEYS - its words as
# "user_password", "login-pwd", "userPassword", "smsOTP" and "pwd2" show them, so "typing", "passed",
# "postcard" and "prompt_tokens" are none - and when it holds one of the long ones anywhere ("userpassword").
_WORDS = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
_ANYWHERE = re.compile("password|passwd|pwd|credential|secret(?!ar)")       # not a secretary's
# It is read this deep and this far, and refused past that: what is not read cannot be passed.
METADATA_LEVELS = 6         # objects and lists in one another, the metadata itself the first
METADATA_ITEMS = 200        # names and list entries, all together
# ... and no name longer than this, as it was sent: counted before anything is made of it, for NFKC's time
# grows with the square of a name of mixed combining marks, and nobody else is answered meanwhile (N3667).
METADATA_NAME = 100
METADATA_TOO_MUCH = (f"event_metadata says where an event came from: at most {METADATA_LEVELS} levels deep, "
                     f"with at most {METADATA_ITEMS} names and list entries in all, and no name longer than "
                     f"{METADATA_NAME} characters")


def _credential_word(name: str) -> str | None:
    """The word of a credential that `name` is or holds, if any: its words with a capital starting one, and
    without ("oTp" is one word)."""
    name = unicodedata.normalize("NFKC", name)
    words = "_".join(["", *_WORDS.findall(name), "", *_WORDS.findall(name.lower()), ""]).lower()
    held = [w for w in sorted(_FORBIDDEN_KEYS) if f"_{w}_" in words] or _ANYWHERE.findall(name.lower())
    return held[0] if held else None


def _names_in(metadata: dict) -> Iterator[str]:
    """Every name in an event's metadata, at every depth - read a level at a time, so its depth costs no
    stack. A ValueError past METADATA_LEVELS, METADATA_ITEMS or METADATA_NAME."""
    level, items = [metadata], 0
    for _ in range(METADATA_LEVELS):
        items += sum(map(len, level))
        if items > METADATA_ITEMS:
            raise ValueError(METADATA_TOO_MUCH)
        for x in level:
            for name in map(str, x if isinstance(x, dict) else ()):
                if len(name) > METADATA_NAME:
                    raise ValueError(METADATA_TOO_MUCH)
                yield name
        level = [y for x in level for y in (x.values() if isinstance(x, dict) else x)
                 if isinstance(y, (dict, list))]
    if level:
        raise ValueError(METADATA_TOO_MUCH)


EVENT_TYPES = {
    "opened", "clicked", "dwell", "field_focus", "typed_no_submit",
    "submitted", "download", "chatbot_turn", "chatbot_disclosure", "reported",
}


class EventIn(BaseModel):
    campaign_id: str
    employee_id: str
    event_type: str
    value: Optional[float] = None          # dwell seconds, etc.
    breached: Optional[bool] = None        # only for `submitted`: known from a leak, its sender says
    occurred_at: Optional[RequestTime] = None
    event_metadata: Optional[dict] = None

    @field_validator("event_type")
    @classmethod
    def _known_type(cls, v: str) -> str:
        if v not in EVENT_TYPES:
            raise ValueError(f"unknown event_type '{v}'")
        return v

    @field_validator("event_metadata")
    @classmethod
    def _no_credentials(cls, v: Optional[dict]) -> Optional[dict]:
        """No name in it is or holds a credential's word, at any depth (the final review's CC-1: only the
        top level's whole names were looked at). The refusal says the word - never the name or the value
        sent. What a value says under an innocent name cannot be known."""
        for name in _names_in(v or {}):
            if word := _credential_word(name):
                raise ValueError(
                    f"credential-like field '{word}' is not accepted; this "
                    "platform never receives or stores secrets (only the "
                    "booleans `submitted` and `breached`)."
                )
        return v


class EventBatchIn(BaseModel):
    events: list[EventIn] = Field(default_factory=list)


class IngestResult(BaseModel):
    ingested: int
    rejected: int = 0
    tenant_id: str


class CampaignScoreOut(BaseModel):
    campaign_id: str
    tier: int
    vector: str
    compromise_depth: float
    campaign_risk_severity: float
    campaign_risk_susceptibility: float
    penetration_ratio: float
    reported: bool
    breached: bool
    reasons: list[str]


class EmployeeScoreOut(BaseModel):
    employee_id: str
    full_name: str
    department: str
    seniority_level: Optional[str] = None
    hrs: float
    hrs_band: str
    susceptibility_index: float
    org_risk: float
    campaigns_scored: int
    summary: str


class SeedRequest(BaseModel):
    # Bounded (audit H13): one request could otherwise generate an
    # arbitrarily large tenant (development only, super administrator only).
    n_employees: int = Field(60, ge=1, le=1000)
    n_campaigns: int = Field(8, ge=1, le=50)
    seed: Optional[int] = 42
    tenant_name: str = Field("Northwind Trading Co.", min_length=1, max_length=200)


class LinkGoPhishRequest(BaseModel):
    external_ref: str = Field(max_length=120)  # the GoPhish campaign_id to associate with this campaign


class SeedResult(BaseModel):
    tenant_id: str
    tenant_name: str
    employees: int
    campaigns: int
    events: int


# ============================================================
# Management-layer schemas (campaigns, roster, users)
# ============================================================
VALID_TIERS = {1, 2, 3}
VALID_VECTORS = {"link_only", "credential_harvest", "attachment_download", "chatbot", "mixed"}
VALID_SENIORITY = {"Staff", "Manager", "Director", "Exec"}
VALID_STATUS = {"draft", "scheduled", "running", "completed", "halted"}
ROLES_BY_RANK = ("dept_viewer", "operator", "org_admin", "super_admin")      # the lowest first
VALID_ROLES = set(ROLES_BY_RANK)


# ---- campaigns ----
class CampaignCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    tier: int
    attack_vector: str
    status: str = "draft"
    scheduled_at: Optional[RequestTime] = None
    external_ref: Optional[str] = Field(default=None, max_length=120)

    @field_validator("tier")
    @classmethod
    def _tier(cls, v):
        if v not in VALID_TIERS:
            raise ValueError("tier must be 1, 2, or 3")
        return v

    @field_validator("attack_vector")
    @classmethod
    def _vec(cls, v):
        if v not in VALID_VECTORS:
            raise ValueError(f"attack_vector must be one of {sorted(VALID_VECTORS)}")
        return v

    @field_validator("status")
    @classmethod
    def _status(cls, v):
        if v not in VALID_STATUS:
            raise ValueError(f"status must be one of {sorted(VALID_STATUS)}")
        return v


class CampaignUpdate(BaseModel):
    name: Optional[str] = Field(default=None, max_length=200)
    tier: Optional[int] = None
    attack_vector: Optional[str] = None
    status: Optional[str] = None
    scheduled_at: Optional[RequestTime] = None
    external_ref: Optional[str] = Field(default=None, max_length=120)

    @field_validator("tier")
    @classmethod
    def _tier(cls, v):
        if v is not None and v not in VALID_TIERS:
            raise ValueError("tier must be 1, 2, or 3")
        return v

    @field_validator("attack_vector")
    @classmethod
    def _vec(cls, v):
        if v is not None and v not in VALID_VECTORS:
            raise ValueError(f"attack_vector must be one of {sorted(VALID_VECTORS)}")
        return v

    @field_validator("status")
    @classmethod
    def _status(cls, v):
        if v is not None and v not in VALID_STATUS:
            raise ValueError(f"status must be one of {sorted(VALID_STATUS)}")
        return v


class CampaignOut(BaseModel):
    id: str
    name: str
    tier: int
    attack_vector: str
    status: str
    scheduled_at: Optional[datetime] = None
    external_ref: Optional[str] = None
    created_at: Optional[datetime] = None
    targets: int = 0
    events: int = 0                   # all but the sends; a person's dwell rows once (N3328)
    # how many people were sent it (Phase 9c, D3); None: no send on record of a campaign that has recipients
    # or events - not known (N3608)
    sent: Optional[int] = None
    local_run: bool = False           # a local run (Simulations): its status, tier and vector are its own
    notice: Optional[str] = None      # something an admin should correct


# ---- Campaign alerts: what this account has seen (Phase 8, N1404) ----
SEEN_MAX_CAMPAIGNS = 50               # the alerts name six (N1653)
SEEN_MAX_FIGURE = 1_000_000


# A campaign's id as the model makes every one (models._uuid: str(uuid.uuid4()) - lower-case hex,
# 8-4-4-4-12): an id of any other shape names no campaign, and is refused at the edge (S-2, N1665) - a NUL
# in it was a 500 on Postgres, whose driver refuses one.
CAMPAIGN_ID_SHAPE = r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"


class CampaignSeenIn(BaseModel):
    """A campaign the alerts showed, with the `submitted` figure they showed."""
    campaign_id: str = Field(pattern=CAMPAIGN_ID_SHAPE)
    submitted: int = Field(ge=0, le=SEEN_MAX_FIGURE)


class CampaignsSeenIn(BaseModel):
    """What Campaign alerts showed: at most 50 campaigns, each with the figure shown (none: nothing
    done) - and the department the read gave its figures for (N1511: None, or not said, for the whole
    organisation)."""
    campaigns: list[CampaignSeenIn] = Field(max_length=SEEN_MAX_CAMPAIGNS)
    department: Optional[str] = Field(default=None, max_length=120)      # as the read gave it (N1511)


class CampaignsSeen(BaseModel):
    """The same answer whatever was stored (N1502, N1654)."""
    status: Literal["seen"]


# ---- employees / roster ----
class EmployeeCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=200)
    department: str = Field(min_length=1, max_length=120)
    job_title: str = Field(min_length=1, max_length=160)
    manager_email: Optional[str] = Field(default=None, max_length=200)
    seniority_level: Optional[str] = None
    office_location: Optional[str] = Field(default=None, max_length=160)
    primary_tools: Optional[str] = Field(default=None, max_length=300)

    @field_validator("seniority_level")
    @classmethod
    def _sl(cls, v):
        if v not in (None, "") and v not in VALID_SENIORITY:
            raise ValueError(f"seniority_level must be one of {sorted(VALID_SENIORITY)}")
        return v or None

    # One spelling per address (audit H10): trimmed and lower-cased before the
    # length checks run, so Jane@Corp.com and jane@corp.com can never become
    # two employees. A blank manager_email (e.g. an empty CSV cell) is None.
    @field_validator("email", mode="before")
    @classmethod
    def _email(cls, v):
        return normalise_email(v)

    @field_validator("manager_email", mode="before")
    @classmethod
    def _manager_email(cls, v):
        return normalise_email(v) or None


class EmployeeUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, max_length=200)
    email: Optional[str] = Field(default=None, max_length=200)
    department: Optional[str] = Field(default=None, max_length=120)
    job_title: Optional[str] = Field(default=None, max_length=160)
    manager_email: Optional[str] = Field(default=None, max_length=200)
    seniority_level: Optional[str] = None
    office_location: Optional[str] = Field(default=None, max_length=160)
    primary_tools: Optional[str] = Field(default=None, max_length=300)
    active: Optional[bool] = None       # False = departed (audit M6)

    @field_validator("seniority_level")
    @classmethod
    def _sl(cls, v):
        if v not in (None, "") and v not in VALID_SENIORITY:
            raise ValueError(f"seniority_level must be one of {sorted(VALID_SENIORITY)}")
        return v

    @field_validator("email", mode="before")
    @classmethod
    def _email(cls, v):
        return normalise_email(v)

    @field_validator("manager_email", mode="before")
    @classmethod
    def _manager_email(cls, v):
        return normalise_email(v) or None


class EmployeeOut(BaseModel):
    id: str
    full_name: str
    email: str
    department: str
    job_title: str
    manager_email: Optional[str] = None
    seniority_level: Optional[str] = None
    office_location: Optional[str] = None
    primary_tools: Optional[str] = None
    active: bool = True


class ImportResult(BaseModel):
    created: int
    updated: int
    skipped: int
    errors: list[str] = Field(default_factory=list)


# ---- a code typed ----
class CodeIn(BaseModel):
    """The authenticator app's code (six digits) - or, at the sign-in's code
    step, one of the account's recovery codes."""
    code: str = Field(min_length=1, max_length=64)


# ---- users ----
class UserInvite(CodeIn):
    """An invitation: the person chooses their own password through the
    emailed link (Phase 5b-1) - no password is ever set or shown here.
    `code`: the one YOUR authenticator shows now."""
    email: str = Field(max_length=320)
    role: str
    department_scope: Optional[str] = Field(default=None, max_length=120)

    @field_validator("role")
    @classmethod
    def _role(cls, v):
        if v not in VALID_ROLES:
            raise ValueError(f"role must be one of {sorted(VALID_ROLES)}")
        return v


class UserUpdate(BaseModel):
    """A new role, a new department, or both. `code`: the one YOUR authenticator
    shows now, for a role that ranks above the account's present one; for
    anything else it is not looked at."""
    role: Optional[str] = None
    department_scope: Optional[str] = Field(default=None, max_length=120)
    code: Optional[str] = Field(default=None, min_length=1, max_length=64)

    @field_validator("role")
    @classmethod
    def _role(cls, v):
        if v is not None and v not in VALID_ROLES:
            raise ValueError(f"role must be one of {sorted(VALID_ROLES)}")
        return v


class UserOut(BaseModel):
    id: str
    email: str
    role: str
    department_scope: Optional[str] = None
    created_at: Optional[datetime] = None
    status: str = "active"           # invited | active | disabled
    confirmed: bool = False          # a link has proved the address
    two_step: bool = False           # two-step sign-in is set up (an authenticator)



# --- service tokens (Phase 6a-1; Gate 1 Q4) -----------------------------------


def _no_control_characters(name: str, what: str) -> None:
    """A name that is written to the audit log with a refused code too: a character that a database or its
    driver refuses there, a NUL or half a surrogate pair (Cs), is refused here, with its field (N3907)."""
    if any(unicodedata.category(c) in ("Cc", "Cf", "Cs") for c in name):
        raise ValueError(f"{what} cannot contain control characters")


class ServiceTokenIn(CodeIn):
    name: str = Field(max_length=80)
    scopes: list[str] = Field(min_length=1, max_length=len(SERVICE_TOKEN_SCOPES))
    expires_in_days: int = Field(default=365, ge=1, le=365)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("give the token a name (what uses it)")
        _no_control_characters(v, "a token's name")
        return v

    @field_validator("scopes")
    @classmethod
    def _scopes(cls, v: list[str]) -> list[str]:
        unknown = sorted(set(v) - set(SERVICE_TOKEN_SCOPES))
        if unknown:
            raise ValueError(f"unknown scope(s): {', '.join(unknown)}")
        return [scope for scope in SERVICE_TOKEN_SCOPES if scope in v]     # one order


class ServiceTokenOut(BaseModel):
    id: str
    name: str
    scopes: list[str]
    created_by: Optional[str] = None
    created_at: datetime
    expires_at: datetime
    last_used_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
    status: Literal["active", "revoked", "expired"]     # by the server's clock (FX16)


class ServiceTokenMade(BaseModel):
    id: str
    name: str
    scopes: list[str]
    expires_at: datetime
    token: str                       # shown ONCE - only its SHA-256 is kept

class UserInvited(UserOut):
    outbox: bool                     # development: the invitation is in the dev outbox


class LinkSent(BaseModel):
    """An invitation or a reset link went out (no password is ever returned)."""
    sent_to: str
    outbox: bool


# --- Self-service integration (Integration tab) --------------------------
class IntegrationConfigOut(BaseModel):
    """What the Integration tab shows. Secrets are returned masked unless
    just (re)generated, so they render once and are never re-exposed."""
    tenant_id: str
    webhook_url: str
    webhook_secret_set: bool
    ingest_token_set: bool
    beacon_url: str
    portal_service_token_set: bool = False
    webhook_secret: Optional[str] = None     # present ONLY right after rotate
    ingest_token: Optional[str] = None        # present ONLY right after rotate
    portal_service_token: Optional[str] = None  # present ONLY right after rotate


class SecretRotateRequest(CodeIn):
    field: str                                # "webhook_secret" | "ingest_token" | "portal_service_token"

    @field_validator("field")
    @classmethod
    def _known_field(cls, v: str) -> str:
        if v not in ("webhook_secret", "ingest_token", "portal_service_token"):
            raise ValueError(
                "field must be 'webhook_secret', 'ingest_token', or 'portal_service_token'")
        return v


class SecretRotateResult(BaseModel):
    tenant_id: str
    field: str                                # "webhook_secret" | "ingest_token" | "portal_service_token"
    value: str                                # the new secret, shown once


# ---- scoring settings (Manage -> Settings) ----
class ScoringSettingsOut(BaseModel):
    """Effective scoring configuration and the server defaults it inherits
    from. `source` says whether the live value is the tenant override or the
    server default, so the console can show what's actually driving scores."""
    tenant_id: str
    aggregation: str                          # effective: average | peak | blend
    blend_alpha: float                        # effective, 0..1
    aggregation_source: str                   # "tenant" | "default"
    alpha_source: str                         # "tenant" | "default"
    default_aggregation: str
    default_blend_alpha: float
    options: list[str] = ["average", "peak", "blend"]


# --- trusted countries (Phase 7b, N185-N187) ------------------------------------
class CountryOut(BaseModel):
    code: str                                 # ISO 3166-1 alpha-2
    name: str                                 # "France (FR)" (countries.name_of)


class YourAddressOut(BaseModel):
    """The caller's own network now, by the registries' table: `country` a
    code, "private" or "unknown" (outside) - None when the request has no
    address, or there is no country data and the network is not private."""
    country: Optional[str] = None
    name: Optional[str] = None                # "Jordan (JO)", "a private network", "an unknown country"
    # the lookup service's remembered answer, when the organisation ticked it (N209): a code, or
    # "none" (the service names no country) - None when it has none (yet); never waited for
    second: Optional[str] = None
    second_name: Optional[str] = None         # "France (FR)", "no country"


class CountryDataOut(BaseModel):
    """The registries' table (N184): none - Alert and Block cannot be saved."""
    has_data: bool
    date: Optional[str] = None                # the file's date, YYYY-MM-DD
    is_old: bool                              # more than 7 days old: still used


class LookupStateOut(BaseModel):
    """The lookup service's state, for the setting page (N208): the one
    provider this server can ask (named even when it has none set up), the
    credit line its terms require wherever its answers are shown, with its
    link; whether this server has it set up (the provider and its key -
    never its key); when its last answer came (any process; None: none is
    kept); and how many times it could not be asked yesterday (UTC) - those
    sign-ins and signed-in sessions were checked with the registry files
    only."""
    provider: str                             # "IPinfo Lite"
    credit: str                               # "IP address data is powered by IPinfo"
    credit_url: str                           # "https://ipinfo.io"
    service: bool                             # as lookup_service
    last_answer: Optional[datetime] = None
    not_asked_yesterday: int


class SignInCountriesOut(BaseModel):
    """An organisation's trusted countries as saved (no row: Off), and what
    the setting page says around them."""
    tenant_id: str
    mode: Literal["off", "alert", "block"]
    countries: list[CountryOut]
    time_zone: Optional[str] = None
    second_source: bool
    updated_at: Optional[datetime] = None
    updated_by: Optional[str] = None
    your_address: YourAddressOut
    data: CountryDataOut
    install_off: bool                         # SIGN_IN_COUNTRIES=off: every organisation is Off (N196)
    install_switch_unknown: bool              # a value the switch does not know: taken as on (F6, N436)
    lookup_service: bool                      # COUNTRY_LOOKUP is set on this server (N209's tick box)
    warning: Optional[str] = None             # a save: the lookup did not answer in time (N209)
    changed: bool                             # this save wrote it, and told the others (FX49, N503)
    lookup: LookupStateOut                    # the lookup service's state (N208)
    portal_token: bool                        # it has a portal token: a portal can read it (FX18, N501)
    portal_read_at: Optional[datetime] = None  # when its portal last read it (FX18) - None: never noted


class SignInCountriesIn(BaseModel):
    """The whole setting, and the saver's own authenticator code (a step-up).
    Off: no countries. Alert / Block: 1 to 30 codes of the names table, no
    repeats, and a time zone zoneinfo knows."""
    mode: Literal["off", "alert", "block"]
    countries: list[str] = Field(default_factory=list, max_length=30)
    time_zone: Optional[str] = Field(default=None, max_length=64)
    second_source: bool = False
    code: str = Field(min_length=1, max_length=64)

    @field_validator("countries")
    @classmethod
    def _codes(cls, v: list[str]) -> list[str]:
        from app.countries import NAMES
        unknown = [c for c in v if c not in NAMES]
        if unknown:
            raise ValueError(f"not a country code: {', '.join(c[:8] for c in unknown[:5])}")
        if len(set(v)) != len(v):
            raise ValueError("a country is listed twice")
        return v

    @field_validator("time_zone")
    @classmethod
    def _zone(cls, v: Optional[str]) -> Optional[str]:
        from app.accounts.trusted_countries import is_time_zone
        if v is not None and not is_time_zone(v):
            raise ValueError("not a time zone this server knows (an IANA name such as Europe/Paris)")
        return v

    @model_validator(mode="after")
    def _whole(self) -> "SignInCountriesIn":
        if self.mode == "off":
            if self.countries:
                raise ValueError("Off takes no countries")
        else:
            if not self.countries:
                raise ValueError("Alert and Block need at least one country")
            if self.time_zone is None:
                raise ValueError("Alert and Block need a time zone")
        return self


class SignInCountriesRefusedOut(BaseModel):
    """409: nothing was saved, and the code was not used. A refusal by the
    lookup service's answer (`own_network_outside_lookup`, FX33) carries that
    answer as "your address now" has it: `second`, a code, and `second_name`."""
    detail: str
    code: Literal["no_country_data", "own_network_outside", "own_network_outside_lookup", "no_lookup_service",
                  "no_address"]
    second: Optional[str] = None              # own_network_outside_lookup only: the service's answer, a code
    second_name: Optional[str] = None         # ... and its name, "France (FR)"


class ScoringSettingsUpdate(BaseModel):
    """Set or clear the tenant's scoring override. Pass null for a field to
    revert it to the server default. `blend_alpha` only matters for blend."""
    aggregation: Optional[str] = None
    blend_alpha: Optional[float] = None

    @field_validator("aggregation")
    @classmethod
    def _agg(cls, v):
        if v is not None and v not in ("average", "peak", "blend"):
            raise ValueError("aggregation must be average, peak, or blend")
        return v

    @field_validator("blend_alpha")
    @classmethod
    def _alpha(cls, v):
        if v is not None and not (0.0 <= v <= 1.0):
            raise ValueError("blend_alpha must be between 0 and 1")
        return v


# ---- integration health (Manage -> Integration) ----
# Its counts are of the events stored, `last_event_at` the newest one's time: what is told again, or a stay
# only made longer (recipients.record_landing_events), adds none - so the console says "last new" (N3669)
class SourceHealth(BaseModel):
    source: str                               # "gophish" | "beacon"
    total_events: int
    events_24h: int
    last_event_at: Optional[datetime] = None
    event_types: dict[str, int] = {}


class IntegrationStatusOut(BaseModel):
    """Live connectivity view: proves from the console whether real GoPhish
    webhook and landing-beacon traffic is actually reaching the platform."""
    tenant_id: str
    webhook_secret_set: bool
    ingest_token_set: bool
    linked_campaigns: int                     # campaigns with an external_ref
    total_campaigns: int                      # that could be: local runs left out (never linked)
    sources: list[SourceHealth]               # integration sources only (gophish, beacon)
    # events that came neither from GoPhish nor from the landing beacon: the events API's (a service token's),
    # imported, seeded/synthetic, and a local run's own sends, landing page and inbox (Phase 9c, D3)
    other_events: int = 0
    last_event_at: Optional[datetime] = None


# ---- GoPhish sync (single-console integration) ----
class GoPhishConfigIn(BaseModel):
    """Set the tenant's GoPhish REST API connection. api_key is write-only
    (never returned); pass null/empty to leave a field unchanged is NOT the
    behaviour - omit the field to leave it, send empty string to clear it.
    verify_tls is the exception (a bool has no natural "empty" state): omit
    it to leave unchanged, send it explicitly as `null` to clear back to the
    server-wide default, or true/false to set this tenant's own override."""
    base_url: Optional[str] = Field(default=None, max_length=300)
    api_key: Optional[str] = None
    verify_tls: Optional[bool] = None


class GoPhishStatusOut(BaseModel):
    configured: bool
    base_url: str
    reachable: bool
    campaign_count: int
    error: Optional[str] = None
    api_key_set: bool = False        # this tenant's own key (the server-wide one is not)
    source: Optional[str] = None     # "tenant" own key, "server" server-wide, None unusable
    verify_tls: bool = True          # effective (resolved) value actually in use
    # this tenant's raw setting; None = inherits the server default
    verify_tls_override: Optional[bool] = None


class GoPhishCampaignView(BaseModel):
    id: Optional[int] = None
    name: Optional[str] = None
    status: Optional[str] = None
    launch_date: Optional[str] = None
    stats: dict = {}
    linked: bool = False


class GoPhishSyncResult(BaseModel):
    campaigns_synced: int
    employees_created: int
    events_ingested: int
    skipped_existing: int
    details: list = []
    # what GoPhish sent that holds a NUL character, which no database is given (N1816), or is longer than its
    # column (N3779) - and the campaigns GoPhish did not give (N3966); the details have each one's reason
    recipients_not_synced: int = 0
    campaigns_not_synced: int = 0
    # campaigns whose date was corrected to GoPhish's launch: their people's scores move (N3774)
    campaigns_redated: int = 0
    # campaigns that kept their date: they have events from before GoPhish launched the campaign of their
    # number (N3862); the details name them
    campaigns_date_kept: int = 0
    # campaigns that have lost their GoPhish number: in GoPhish, set up anew, it is another campaign's now,
    # which has one of its own here (N3960); the details name them
    campaigns_unlinked: int = 0
    # people GoPhish lists who were removed from the roster: not made again, nothing of theirs counted (N3860)
    recipients_removed: int = 0


# --- first-run setup and recovery (Phase 5b-1) -----------------------------
class SetupStatus(BaseModel):
    needed: bool           # show the setup screen (no super admin yet, or a recovery)


class SetupStart(BaseModel):
    code: str = Field(max_length=64)
    email: str = Field(max_length=320)


class SetupStarted(BaseModel):
    sent_to: str
    expires_hours: int
    outbox: bool           # development: the email is in the dev outbox, not sent


# --- account links: the "set your password" page (Phase 5b-1) ---------------
class LinkToken(BaseModel):
    token: str = Field(max_length=256)


class LinkInfo(BaseModel):
    purpose: str                     # setup | invite | reset
    email: str
    organisation: Optional[str] = None
    expires_at: datetime


class LinkComplete(BaseModel):
    token: str = Field(max_length=256)
    password: str = Field(max_length=1024)


class LinkCompleted(BaseModel):
    email: str
    purpose: str


class ForgotPassword(BaseModel):
    email: str = Field(max_length=320)


class ForgotAnswer(BaseModel):
    message: str


# --- organisations (Phase 5b-1, super administrator) -------------------------
class OrganisationCreate(CodeIn):
    name: str
    admin_email: str = Field(max_length=320)

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        v = v.strip()
        if not v:
            raise ValueError("an organisation needs a name")
        if len(v) > 200:
            raise ValueError("an organisation name has at most 200 characters")
        _no_control_characters(v, "an organisation name")
        return v


class OrganisationOut(BaseModel):
    id: str
    name: str
    created_at: Optional[datetime] = None
    users: int                       # active console accounts
    invited: int                     # invitations not accepted yet
    employees: int                   # active people on the roster


class OrganisationCreated(OrganisationOut):
    outbox: bool                     # development: the invitation is in the dev outbox


# --- the account routes' refusals, as the API description shows them (5b-1 review FA-M2)
class ErrorOut(BaseModel):
    """Every refusal of the account routes: one sentence, to show as it is."""
    detail: str


# --- sessions (Phase 6a-1; review FX21: the API description says it as it is) ---
class EndedWhere(BaseModel):
    """The newer sign-in that ended this one - as far as the server knows it."""
    at: Optional[datetime] = None
    browser: Optional[str] = None            # e.g. "Firefox on Windows"
    network: Optional[str] = None            # e.g. "203.0.113.0/24"


class SessionEndedOut(BaseModel):
    """401 from a route that needs a session (api/security.py SessionEnded):
    why it ended - the sentence to show, and its code for the screen."""
    detail: str
    code: Literal["signed_out", "idle", "expired", "signed_in_elsewhere", "password_changed",
                  "access_changed", "removed", "different_browser", "reported", "ended_by_owner",
                  "network_code_failed", "confirm_again", "outside_country"]
    where: Optional[EndedWhere] = None       # signed in elsewhere: when, which browser, which network


class ProfileOut(BaseModel):
    """The signed-in account, and the 8-hour end of its sign-in."""
    role: str
    tenant_id: Optional[str] = None
    email: str
    department_scope: Optional[str] = None
    signed_in_until: datetime


class SessionOut(ProfileOut):
    """Who is signed in and until when; `now` is the server's clock."""
    idle_until: datetime
    now: datetime


_REPORTED_AT = ("When the account last said \"This wasn't me\" (Phase 7a, N129) - null: never, in the "
                "90 days of sign-in records kept. The portal sets aside the networks of its admin "
                "sign-ins made before it.")
_PORTAL_NOW = "This server's clock - the portal reads reported_at by it (two servers' clocks may differ)."


class VerifyOut(ProfileOut):
    """The portal admin's sign-in: the token is for the portal SERVER to keep."""
    user_id: str
    session_token: str
    device: Optional[str] = Field(None, description=(
        "The device cookie for the portal to set in the admin's browser (Phase 7a) - null when the "
        "portal forwarded no X-Portal-Client-Device header."))
    reported_at: Optional[datetime] = Field(None, description=_REPORTED_AT)
    now: datetime = Field(description=_PORTAL_NOW)


class PortalAllowance(BaseModel):
    """One of the admin's active allowances (Phase 7b, N191): `scope`
    "listed" (`countries`) or "any"; `until` - its end (UTC)."""
    scope: Literal["listed", "any"]
    countries: Optional[list[str]] = None
    until: datetime


_ALLOWED = ("The admin's active allowances - \"Allow until\" (Phase 7b, N191, N342), newest first; empty: "
            "none. The portal lets its admin's running session through Block on a network outside the "
            "trusted countries when one of them covers it: `any`, or a `listed` one holding every country "
            "that is outside (N212).")


class PortalSessionOut(ProfileOut):
    user_id: str
    idle_until: datetime
    reported_at: Optional[datetime] = Field(None, description=_REPORTED_AT)
    now: datetime = Field(description=_PORTAL_NOW)
    allowed: list[PortalAllowance] = Field(default=[], description=_ALLOWED)


# --- the sign-in's two steps (Phase 6b; decision "2FA") -------------------------
class SignInStep(BaseModel):
    """The password was right - nobody is signed in yet. What this sign-in
    still needs (the authenticator's code, or setting two-step sign-in up),
    and until when it can be finished."""
    next: Literal["code", "set_up"]
    expires_at: datetime
    email: str


class SignedInOut(ProfileOut):
    """Signed in. `recovery_codes_left` only when a recovery code was used."""
    recovery_codes_left: Optional[int] = None


class TwoStepSecret(BaseModel):
    """What the person adds to their authenticator app: the QR code (rows of
    modules, "1" dark, without the quiet zone - the page draws it) or the
    same secret to type, in groups of four."""
    secret: str
    uri: str
    qr: list[str]


class NewAppKey(TwoStepSecret):
    """The key of the new authenticator app (replacing one): it waits for this
    session until `until` - then it is gone, and so it is after a few wrong
    codes."""
    until: datetime


class CancelledOut(BaseModel):
    status: Literal["cancelled"]


class PortalStepUpIn(CodeIn):
    """What the portal asks before its administrator changes an employee's
    two-step sign-in (Phase 6c) or the portal's PhishAwareness connection
    (P10), or before the admin's portal session goes on from a network it
    had not used (Phase 7a, N19), or before the admin allows an employee to
    sign in from any country - "allow_any" (Phase 7b, N213, N343): the
    admin's own code, what it is for, and whose account it concerns - as the
    portal names it, for the record."""
    at: Literal["reset_two_step", "connection", "network", "allow_any"]
    employee: str | None = Field(default=None, max_length=200)


class PortalLogoutIn(BaseModel):
    """Why the portal ended its administrator's session (Phase 7a - the
    portal checks its admins' browsers and networks): it saw the session used
    from another browser (N6 (i)), or the admin's code was wrong too often on
    a network the session had not used (N19) - that browser and network, as
    the portal names them (a browser family, a /24 or /48)."""
    why: Literal["different_browser", "network_code_failed"]
    browser: str | None = Field(default=None, max_length=60)
    network: str | None = Field(default=None, max_length=50)


class PortalOutsideIn(BaseModel):
    """What the portal saw (Phase 7b, N193): its administrator's running
    session was used from a network outside the organisation's trusted
    countries - the portal checks its admins' requests itself, by its own
    country data, and this server sees only the portal server. The network
    and browser as the portal names them (a /24 or /48, a browser family);
    where the network is: `country` - the registries' files, a two-letter
    code or "unknown"; `second` - the lookup service, when it placed it - any
    two upper-case letters, of the names table or not (N424)."""
    network: str = Field(max_length=50)
    browser: str | None = Field(default=None, max_length=60)
    country: str = Field(max_length=7)
    second: str | None = Field(default=None, max_length=2)

    @model_validator(mode="after")
    def _where(self) -> "PortalOutsideIn":
        import ipaddress

        from app.countries import UNKNOWN, is_code
        try:
            net = ipaddress.ip_network(self.network)
        except ValueError:
            raise ValueError("network: a network as the portal names it (a /24 or a /48)") from None
        if str(net) != self.network or net.prefixlen != (24 if net.version == 4 else 48):
            raise ValueError("network: a network as the portal names it (a /24 or a /48)")
        if not is_code(self.country) and self.country != UNKNOWN:
            raise ValueError('country: a two-letter code, or "unknown"')
        if self.second is not None and not is_code(self.second):
            raise ValueError("second: a two-letter code")
        return self


class PortalAllowedIn(BaseModel):
    """What the portal tells (Phase 7b, N213, N374): its administrator - this
    session's account - allowed an employee to sign in to the portal from
    MORE countries than the stopped sign-in came from ("any", or a "listed"
    one with a country the entry did not have), so the organisation's other
    administrators hear of it here: the portal does not know their addresses
    (N83). The portal's words, closed: `organisation` - the one the portal
    serves (an organisation administrator's own); `employee` - their address;
    `scope` and its `countries` (1 to 30 codes, listed only - of the names
    table, or of `stopped_from`); `until` - the organisation's last day of it;
    `stopped_from` - the countries the sign-in was stopped from (one or two:
    codes, of the names table or not, or "unknown" - N424); `again` - this
    same widening was given within the hour and taken away at the portal
    since (FX80, N509): told again, never `throttled`."""
    organisation: str = Field(min_length=1, max_length=36)
    employee: str = Field(max_length=200)
    scope: Literal["listed", "any"]
    countries: Optional[list[str]] = Field(default=None, max_length=30)
    until: date
    stopped_from: list[str] = Field(min_length=1, max_length=2)
    again: bool = False

    @model_validator(mode="after")
    def _closed(self) -> "PortalAllowedIn":
        from app.countries import NAMES, UNKNOWN, is_code
        from app.db.maintenance import normalise_email
        from app.mail.mailer import InvalidMail, check_address
        try:
            self.employee = check_address(normalise_email(self.employee))
        except InvalidMail:
            raise ValueError("employee: one plain email address") from None
        stopped = self.stopped_from
        if len(set(stopped)) != len(stopped) or any(not is_code(c) and c != UNKNOWN for c in stopped):
            raise ValueError('stopped_from: one or two country codes, or "unknown", each once')
        if self.scope == "any":
            if self.countries is not None:
                raise ValueError('countries go with the scope "listed" only')
            return self
        codes, own = self.countries or [], {c for c in stopped if is_code(c)}    # the entry's own: N424
        if not codes or len(set(codes)) != len(codes) or any(c not in NAMES and c not in own for c in codes):
            raise ValueError("countries: 1 to 30 country codes, each once")
        if set(codes) <= set(stopped):
            raise ValueError("not wider than the countries the sign-in was stopped from")
        return self


class StepUpOut(BaseModel):
    """The code was the administrator's own, now - and it is used up."""
    status: Literal["ok"]


class PortalAllowedOut(BaseModel):
    """`ok`: the organisation's other administrators were emailed (or there
    is none to tell). `throttled`: they were told of this same widening -
    the same giver, employee, countries (none: all countries) and last day
    - within the hour, so it is not told again (Phase 7b, FX1, N422).
    Either way the portal may keep the allowance: its administrators heard
    of it."""
    status: Literal["ok", "throttled"]


class TwoStepSetUp(ProfileOut):
    """Two-step sign-in is set up and the person is signed in. The recovery
    codes are shown this once - the server keeps only their hashes."""
    recovery_codes: list[str]


class StepRefusedOut(BaseModel):
    """A refusal of the sign-in's second step (api/security.py StepRefused):
    the sentence to show and what it is - `start_again`: this sign-in is
    over, the password comes first again."""
    detail: str
    code: Literal["start_again", "wrong_code", "locked", "no_secret", "set_up_first", "not_for_the_portal",
                  "not_this_sign_in", "wrong_step", "needs_approval", "two_step_unreadable"]
    tries_left: Optional[int] = None         # wrong_code: tries this sign-in (or new app's key) still has
    until: Optional[datetime] = None         # locked: when codes are checked again
    why: Optional[Literal["role", "other_organisation"]] = None    # not_for_the_portal: what rules it out
    recovery_used: Optional[Literal[True]] = None    # needs_approval: that code was a recovery code - used up


class TwoStepState(BaseModel):
    """The signed-in person's own two-step sign-in."""
    recovery_codes_left: int


class RecoveryCodesOut(BaseModel):
    """Ten new recovery codes, shown this once."""
    recovery_codes: list[str]


class TwoStepReset(BaseModel):
    """The account whose two-step sign-in was reset."""
    reset: str


class PasswordRules(BaseModel):
    password: list[str]


class PasswordProblems(BaseModel):
    """422 from /account/link/complete: every rule the new password breaks, as
    the messages to show, in a fixed order."""
    detail: PasswordRules


_REFUSALS = {
    400: "The request cannot be done as asked - the message says why (for a link: one "
         "message whatever the reason).",
    401: "Not signed in, or the account can no longer sign in (why, in `code`). Two codes are no end - "
         "the session waits: `confirm_again`, the owner's code for a network it has not used; "
         "`outside_country`, a network outside the organisation's trusted countries under Block - an "
         "administrator must allow it (the request did nothing; the session goes on from a trusted "
         "network).",
    403: "Not allowed - the message says why (for setup: the code is not right).",
    404: "Not found, or not open (setup is closed; an id that does not exist).",
    409: "Conflict - the message says what (an address or name already taken, an account "
         "not in a state that allows it, no setup code open).",
    429: "Too many attempts from this address - try again shortly.",
    500: "It could not be done - the message says what was taken back; the server log has "
         "the rest.",
    502: "The mail server did not accept the email - nothing half-made was kept.",
    503: "Not possible right now - no email configured, the password check unavailable, "
         "or a busy database; try again later.",
}


def refusals(*codes: int) -> dict:
    """A route's `responses=`: each refusal code with its body - ErrorOut, or
    SessionEndedOut for the 401 of a route that needs a session."""
    return {code: {"model": SessionEndedOut if code == 401 else ErrorOut,
                   "description": _REFUSALS[code]} for code in codes}


def own_code_refusals(*codes: int) -> dict:
    """refusals(*codes), and those of a route that asks for the acting
    person's own authenticator code before it makes anything
    (api/two_step.py own_code): no session, a refused code, a busy database."""
    return {**refusals(401, 503, *codes),
            403: {"model": ErrorOrStepRefused,
                  "description": "Not allowed (`detail` only) - or the code is not right (`wrong_code`), or "
                                 "your authenticator cannot be read on this server (`two_step_unreadable`): "
                                 "nothing was made."},
            429: {"model": ErrorOrStepRefused,
                  "description": "Too many wrong codes for YOUR account (`locked`, with `until`)."}}


# a 401 from /auth/login or /auth/verify: no session yet - the same sentence for every account
SIGN_IN_REFUSALS = {
    401: {"model": ErrorOut, "description": "Incorrect email or password - the same answer "
                                            "for every account that cannot sign in."},
    429: {"model": ErrorOut, "description": _REFUSALS[429]},
    503: {"model": ErrorOut, "description": _REFUSALS[503]},
}

# a refusal that may come without `code` (review P6): the rate limiter's 429
# ({"detail"} only), a 403 for a missing CSRF value or role - or a step's refusal
ErrorOrStepRefused = Union[ErrorOut, StepRefusedOut]

# the sign-in's second step (the code, setting two-step sign-in up)
STEP_REFUSALS = {
    401: {"model": StepRefusedOut,
          "description": "The code is not right (`wrong_code`, with the tries this sign-in has "
                         "left), or this sign-in is over (`start_again`)."},
    403: {"model": StepRefusedOut,
          "description": "The request does not carry the CSRF value of the sign-in this browser is in "
                         "the middle of (`not_this_sign_in`) - nothing was checked, counted or ended. "
                         "Or the code was right but the sign-in came from outside the organisation's "
                         "trusted countries under Block (`needs_approval`): it has ended, the code is "
                         "used, the administrators were told; `recovery_used` (true) when that code "
                         "was a recovery code - it is used up (absent otherwise)."},
    409: {"model": StepRefusedOut,
          "description": "No secret is waiting for this sign-in (`no_secret`) - ask for it first; or "
                         "the sign-in is at the other step (`wrong_step`) - it goes on there."},
    429: {"model": ErrorOrStepRefused,
          "description": "Too many attempts from this address (`detail` only) - or too many wrong "
                         "codes for this account (`locked`, with `until`)."},
    503: {"model": ErrorOut, "description": _REFUSALS[503]},
}

# a signed-in person changing their own two-step sign-in, behind a code (a step-up)
# --- a person's own Security page (Phase 7a, N17; api/routes_security.py) ------------------
SignInApp = Literal["console", "portal_admin"]


class SecuritySession(BaseModel):
    """A running sign-in of the person - `this_one`: the one asking."""
    id: str
    app: SignInApp
    this_one: bool
    browser: Optional[str] = None
    network: Optional[str] = None
    signed_in_at: datetime
    last_seen_at: datetime


class SecurityUnfinished(BaseModel):
    """A sign-in that got the password and waits for the code (or the set-up)."""
    id: str
    app: SignInApp
    browser: Optional[str] = None
    network: Optional[str] = None
    started_at: datetime


class SecurityDevice(BaseModel):
    """A browser a sign-in of the person completed from (its first browser,
    its latest network)."""
    id: str
    app: SignInApp
    browser: Optional[str] = None
    network: Optional[str] = None
    first_seen_at: datetime
    last_seen_at: datetime


class SecuritySignIn(BaseModel):
    """A completed sign-in - `ended`: why it no longer works (None: it does)."""
    app: SignInApp
    browser: Optional[str] = None
    network: Optional[str] = None
    at: datetime
    ended: Optional[str] = None


class Place(BaseModel):
    """A country as the lists say it (Phase 7b, N195): `code` - two letters,
    or "private" / "unknown" - and `name`: "France (FR)", "a private
    network", "an unknown country"."""
    code: str
    name: str


class EventCountry(BaseModel):
    """Where an event's network is (Phase 7b, N339). `outside_country` and
    `blocked_country` say it as it was then: `files` - the registries'
    answer; `lookup` - the lookup service's, when it was asked and placed it
    (N205); `outside` - the countries that were outside the trusted ones
    (one or two: what "these countries" allows, N212). Every other kind: the
    registries' answer for its network now (`files` only)."""
    files: Optional[Place] = None
    lookup: Optional[Place] = None
    outside: list[Place] = []


class SecurityEvent(BaseModel):
    """Something the sign-in watch noticed (accounts/sign_in_watch.py)."""
    kind: str
    app: SignInApp
    browser: Optional[str] = None
    network: Optional[str] = None
    at: datetime
    count: int
    # an `unfinished` sign-in that can still be completed: waiting for its code, not
    # stopped (G2-F 2) - false for every other kind
    waiting: bool = False
    # where its network is (Phase 7b) - None: no network, or no country data
    country: Optional[EventCountry] = None
    # how an outside kind's event came about (W1, N508): a sign-in, a running session's request, or the
    # lookup service's late answer - None for every other kind
    how: Optional[Literal["sign_in", "session", "late"]] = None


class SecurityWrongPasswords(BaseModel):
    """The wrong passwords typed for the account in one minute (Q5): how many,
    and the first one's browser and network."""
    app: SignInApp
    browser: Optional[str] = None
    network: Optional[str] = None
    at: datetime
    count: int


class SecurityPage(BaseModel):
    """What signed in to the account, from where - the last 90 days, newest
    100 of each list."""
    sessions: list[SecuritySession]
    unfinished: list[SecurityUnfinished]
    devices: list[SecurityDevice]
    sign_ins: list[SecuritySignIn]
    events: list[SecurityEvent]
    wrong_passwords: list[SecurityWrongPasswords]


class SecurityDone(BaseModel):
    """It was done: a sign-in ended, a device forgotten, "This wasn't me"."""
    status: Literal["ended", "forgotten", "reported"]


class WasntMeDone(SecurityDone):
    """"This wasn't me" was done - and whether its reset link went (FX27, N128)."""
    link: Literal["sent", "not_sent"]


# --- the administrators' "To review" list (Phase 7a, N20; api/routes_review.py) ----------
class AllowanceOut(BaseModel):
    """An allowance: `scope` "listed" (these or chosen countries: `countries`)
    or "any"; `until` - its end (UTC); who gave it."""
    id: str
    scope: Literal["listed", "any"]
    countries: Optional[list[str]] = None
    until: datetime
    granted_by: str


class ReviewEntry(BaseModel):
    """Something the sign-in watch noticed about an account the administrator
    looks after - `high`: one of the high-risk kinds. `country`: where its
    network is (Phase 7b; None - no network, or no country data).
    `allowances`: the active ones given on this entry ("Allow until", Phase
    7b - each with its Remove: POST /api/v1/review/allowances/{id}/remove).
    `time_zone`: the entry's organisation's, as its sign-in countries
    setting holds it - null when it names none (its days are UTC's) - FX66."""
    id: str
    account: str
    role: str
    organisation: Optional[str] = None
    kind: str
    high: bool
    app: SignInApp
    browser: Optional[str] = None
    network: Optional[str] = None
    at: datetime
    count: int
    reviewed_at: Optional[datetime] = None
    reviewed_by: Optional[str] = None
    note: Optional[str] = None
    country: Optional[EventCountry] = None
    allowances: list[AllowanceOut] = []
    time_zone: Optional[str] = None
    how: Optional[Literal["sign_in", "session", "late"]] = None        # W1 (N508): as SecurityEvent's


class ReviewList(BaseModel):
    """The entries, newest 100: `open` / `reviewed` - the last 90 days';
    `allowed` - those an allowance is active on, reviewed or not and whatever
    their age."""
    entries: list[ReviewEntry]


class ReviewIn(BaseModel):
    """What the administrator found, if they say (optional)."""
    note: Optional[str] = Field(default=None, max_length=500)


class ReviewDone(BaseModel):
    """The entry is off the list."""
    status: Literal["reviewed"]


class AllowIn(BaseModel):
    """"Allow until" on a blocked entry (Phase 7b, N191, N212, N213): `scope`
    "these" - the countries that were outside at the entry -, "chosen" - the
    `countries`, 1 to 30 codes of the names table or of the entry's own (N424:
    the route checks that) - or "any" - with `code`,
    YOUR authenticator's code now (a wrong one counts on your account);
    `until`: a date of the organisation's own days, from today to 30 days on
    (allowed to its end); `note`: what you found, as when you mark it
    reviewed."""
    scope: Literal["these", "chosen", "any"]
    countries: Optional[list[str]] = Field(default=None, max_length=30)
    until: date
    note: Optional[str] = Field(default=None, max_length=500)
    code: Optional[str] = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def _the_list(self) -> "AllowIn":
        if self.scope != "chosen":
            if self.countries is not None:
                raise ValueError('countries go with the scope "chosen" only')
            return self
        from app.countries import is_code
        if not self.countries:
            raise ValueError("choose 1 to 30 countries")
        unknown = [c for c in self.countries if not is_code(c)]
        if unknown:
            raise ValueError(f"not a country code: {', '.join(c[:8] for c in unknown[:5])}")
        if len(set(self.countries)) != len(self.countries):
            raise ValueError("a country is listed twice")
        return self


class AllowDone(BaseModel):
    """The allowance is given; the entry is reviewed (if it was not)."""
    status: Literal["allowed"]
    allowance: AllowanceOut


class AllowanceRemoved(BaseModel):
    """The allowance is removed: from the next sign-in or request it lets
    nothing through; its owner is told."""
    status: Literal["removed"]


SECURITY_END_REFUSALS = {
    **refusals(401, 404, 503),
    409: {"model": ErrorOut, "description": "That is the sign-in asking - it ends by signing out."},
}


# POST /auth/session/confirm (Phase 7a, N19): the code for a network the sign-in has not used
NETWORK_CONFIRM_REFUSALS = {
    401: {"model": SessionEndedOut,
          "description": "No usable session (why, in `code`) - or this wrong code was the 5th from "
                         "this network, and the sign-in has ended (`network_code_failed`). "
                         "`outside_country` is no end: this network is outside the organisation's "
                         "trusted countries under Block - an administrator must allow it; no code was "
                         "looked at."},
    403: {"model": ErrorOrStepRefused,
          "description": "The code is not right (`wrong_code`) - this network stays paused; the 5th "
                         "wrong code from it ends the sign-in. (A 403 without `code`: the request "
                         "does not carry the session's CSRF value.)"},
    409: {"model": StepRefusedOut,
          "description": "Two-step sign-in is not set up for this account (`set_up_first`) - "
                         "sign in again."},
    429: {"model": StepRefusedOut,
          "description": "Too many wrong codes for this account (`locked`, with `until`)."},
    503: {"model": ErrorOut, "description": _REFUSALS[503]},
}

STEP_UP_REFUSALS = {
    **refusals(401),
    403: {"model": ErrorOrStepRefused,
          "description": "The code is not right (`wrong_code`) - nothing changed, and you stay "
                         "signed in. When confirming a new app: with the tries its key has left "
                         "(`tries_left`; 0 - the key is gone, start again). (A 403 without `code`: "
                         "the request does not carry the session's CSRF value.)"},
    409: {"model": StepRefusedOut,
          "description": "No new authenticator is waiting to be confirmed (`no_secret`) - none was "
                         "begun, its time is up, or it was given up or begun again."},
    429: {"model": ErrorOrStepRefused,
          "description": "Too many attempts from this address (`detail` only) - or too many wrong "
                         "codes for this account (`locked`, with `until`)."},
    503: {"model": ErrorOut, "description": _REFUSALS[503]},
}
