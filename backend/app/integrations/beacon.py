"""
Landing-page beacon ingestion - the metadata front door.

GoPhish emits only the coarse backbone (opened / clicked / submitted /
reported). The signals that light up the compromise-depth ladder - how long
someone lingered, whether they *focused* a credential field, whether they
*typed* without submitting - have to come from the simulation landing page
itself. This endpoint accepts exactly those signals and nothing else.

PRIVACY - the whole reason this is safe to run:
  * It records that an interaction *happened*, never its content.
  * The ONLY numeric payload accepted is `dwell` seconds. Every other event
    carries no value at all. A request is rejected outright if any event
    smells like a credential (a password/secret field, or a non-dwell event
    trying to smuggle a string value).
  * Nothing here can store a keystroke or a form value, by construction - it
    never reads one. The client beacon is built the same way.

INTEGRITY (audit C2): the beacon's token sits in a public landing page, so
anyone who receives a simulation can read it. It used to identify the person
by a plain `email` field and accept `submitted` - so anyone could put a
"submitted credentials" event on any colleague's record. Now:
  * the recipient is identified ONLY by GoPhish's random per-recipient id
    (`rid`, in the landing-page URL), which a colleague cannot guess - or,
    for a local run (Phase 9c), by OUR random per-recipient id, made when the
    run is created (decision 20), whose events are recorded only while the
    run runs (recipients.local_run_recording - R5);
  * `submitted` is refused - the HMAC-signed GoPhish webhook is its only
    source;
  * the answer is the same whether or not the rid is known (no oracle), and
    events for a rid GoPhish hasn't reported yet wait - a day at most,
    capped per tenant - until the webhook, sync or launch records it.

The organisation is found by its id, and its existence and its beacon token
are read by their columns alone (beacon_token - N2984, SR-13, TR-05): loading
its whole row decrypts all six secret columns, so one this server cannot read
(the LDAP password, the GoPhish key) made every beacon post of that
organisation a 500. The token itself unreadable: the post is refused as a
wrong token's is - never the server-wide token, never unsigned - and said in
the log at once, then at most once a day per organisation (note_unreadable).
"""

from __future__ import annotations

import hmac
import threading
from datetime import datetime, timedelta, timezone
from typing import NamedTuple

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session, load_only

from app.config import settings
from app.db import models as m
from app.db.base import get_db
from app.integrations.recipients import PENDING_TTL, record_landing_events, records_landing
from app.logging_config import get_logger, one_line
from app.tenancy import shared_credential_allowed

log = get_logger(__name__)

_BAD_TOKEN = "invalid beacon token"

router = APIRouter(prefix="/api/v1/integrations/beacon", tags=["integrations"])

# Only the rich, content-free signals the landing page can observe. Note the
# absence of `opened` (the tracking pixel's job), `submitted` (the signed
# webhook's job - never a public endpoint's) and anything chatbot/download
# (their own adapters). `clicked` is accepted because loading the landing
# page *is* the click-through.
ALLOWED_EVENTS = {"clicked", "dwell", "field_focus", "typed_no_submit"}

# Beacon batches waiting for their rid, per tenant. The token is public, so
# this bounds what junk rids can make the database hold.
PENDING_CAP_PER_TENANT = 5000

_ACCEPTED = {"status": "accepted"}

# the line of an organisation whose beacon token this server cannot read: at once, then at most once
# this often per organisation (the routes_portal._token_unreadable pattern; N3211)
UNREADABLE_LOG_EVERY = timedelta(days=1)
_unreadable_lock = threading.Lock()
_unreadable: dict[str, list] = {}       # organisation id -> [when its line was last said, requests left out]


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Token(NamedTuple):
    """What beacon_token read: whether the organisation exists; the token its beacon posts must carry - None
    when none is needed (unsigned posts, development only) or none can be given; why its own token cannot
    be read (CryptoError's own words, a setting's name, never a value) - None when it could."""
    known: bool
    value: str | None
    unreadable: str | None


def beacon_token(db: Session, tenant_id: str) -> Token:
    """The token the beacon checks for this organisation (SR-13, TR-05) - its own, or the server-wide
    BEACON_INGEST_TOKEN where tenancy.shared_credential_allowed holds (audit M14) - and whether it exists,
    from ONE read of its id's row with the token's column alone (N2984): no other secret is decrypted. The
    shared rule asks for the organisation by its id alone (load_only: nothing else of it is read). Also what
    a local run's landing page embeds (R4), so the token embedded is the one accepted here."""
    from app.crypto import CryptoError
    try:
        row = db.execute(select(m.Tenant.ingest_token).where(m.Tenant.id == tenant_id)).first()
    except CryptoError as unreadable:
        return Token(known=True, value=None, unreadable=str(unreadable))
    if row is None:
        return Token(known=False, value=None, unreadable=None)
    if row.ingest_token:
        return Token(known=True, value=row.ingest_token, unreadable=None)
    organisation = db.query(m.Tenant).options(load_only(m.Tenant.id)).filter_by(id=tenant_id).first()
    if organisation is None:            # gone between the two reads
        return Token(known=False, value=None, unreadable=None)
    shared = settings.BEACON_INGEST_TOKEN if shared_credential_allowed(organisation) else None
    return Token(known=True, value=shared or None, unreadable=None)


def note_unreadable(tenant_id: str, why: str, now: datetime) -> None:
    """Say that this organisation's beacon token cannot be read with this server's key - at once, then at most
    once UNREADABLE_LOG_EVERY per organisation, with how many requests were left out since its last line (the
    beacon's posts and the landing page's - R4 - say the same fact). Only an organisation on record is ever
    noted, so the record grows no larger than the organisations. Its id, the count and `why` - never a
    secret."""
    with _unreadable_lock:
        seen = _unreadable.get(tenant_id)
        if seen is not None and now - seen[0] < UNREADABLE_LOG_EVERY:
            seen[1] += 1
            return
        left_out = seen[1] if seen is not None else 0
        _unreadable[tenant_id] = [now, 0]
    more = f" - {left_out} more such requests since the last such line" if left_out else ""
    log.warning("the beacon token of organisation %s cannot be read (%s): its beacon posts are refused as a "
                "wrong token is, and its local runs' landing pages carry none - list the old key in "
                "ENCRYPTION_OLD_KEYS, or set a new beacon token (Manage -> Integration)%s",
                tenant_id, why, more)


# Substrings that must never appear as an event field. If we see one, the
# sender is trying to push content we refuse to store - reject the batch.
_CREDENTIAL_MARKERS = ("password", "passwd", "pwd", "secret", "credential",
                       "otp", "token", "ssn", "card", "cvv", "value")


class BeaconEvent(BaseModel):
    model_config = {"extra": "forbid"}          # reject any unexpected field
    type: str
    seconds: float | None = Field(default=None, ge=0, le=86400)

    @field_validator("type")
    @classmethod
    def _known(cls, v: str) -> str:
        if v not in ALLOWED_EVENTS:
            raise ValueError(f"event type '{v}' not accepted by the beacon")
        return v

    @field_validator("seconds")
    @classmethod
    def _seconds_only_for_dwell(cls, v, info):
        # `seconds` is meaningful only for dwell; forbid it elsewhere so no
        # event can carry a smuggled scalar.
        if v is not None and info.data.get("type") != "dwell":
            raise ValueError("only 'dwell' may carry seconds")
        return v


class BeaconBatch(BaseModel):
    model_config = {"extra": "forbid"}
    token: str | None = None
    # GoPhish's per-recipient id ({{.RId}}, ?rid= in the landing-page URL)
    rid: str = Field(..., min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    events: list[BeaconEvent] = Field(..., min_length=1, max_length=50)


# The endpoint's own legitimate keys - never flag these as credential-shaped.
_ALLOWED_KEYS = {"token", "rid", "events", "type", "seconds"}


def _reject_credential_shapes(raw: dict) -> None:
    """Defence in depth: any *unexpected* key resembling a credential rejects
    the batch. (The schema already forbids extra fields; this is belt-and-
    suspenders and skips our own known keys so `token` isn't self-flagged.)"""
    def walk(obj):
        if isinstance(obj, dict):
            for k, val in obj.items():
                kl = str(k).lower()
                if kl not in _ALLOWED_KEYS and any(
                        mark in kl for mark in _CREDENTIAL_MARKERS):
                    raise HTTPException(
                        422, "beacon rejects credential-like fields")
                walk(val)
        elif isinstance(obj, list):
            for item in obj:
                walk(item)
    walk(raw)


def _compact_events(events: list[dict]) -> list[dict]:
    """One entry per event type - dwell keeps the longest - so however many
    batches arrive for a rid, what waits for it stays a handful of entries."""
    kept: dict[str, dict] = {}
    for ev in events:
        kind = ev["type"]
        if kind not in kept or (kind == "dwell" and
                                (ev.get("seconds") or 0) > (kept[kind].get("seconds") or 0)):
            kept[kind] = ev
    return list(kept.values())


def _queue_pending(db, tenant_id: str, rid: str, events: list[dict],
                   now: datetime) -> None:
    """Hold events for a rid GoPhish hasn't reported yet (the landing page
    often loads before GoPhish's own webhook arrives). One row per rid, merged
    - repeat batches can't multiply rows. Expired rows are purged first; past
    the per-tenant cap, new rids are dropped (rate limiting bounds how fast
    anyone holding the public token can reach it)."""
    db.query(m.BeaconPending).filter(
        m.BeaconPending.tenant_id == tenant_id,
        m.BeaconPending.received_at < now - PENDING_TTL,
    ).delete(synchronize_session=False)
    row = db.query(m.BeaconPending).filter_by(tenant_id=tenant_id, gophish_rid=rid).first()
    if row is not None:
        row.events = _compact_events(list(row.events) + events)
        return
    if db.query(m.BeaconPending).filter_by(tenant_id=tenant_id).count() >= PENDING_CAP_PER_TENANT:
        log.warning("beacon pending queue full for tenant %s; batch dropped", tenant_id)
        return
    db.add(m.BeaconPending(tenant_id=tenant_id, gophish_rid=rid,
                           events=_compact_events(events), received_at=now))


# A plain `def`: FastAPI runs it in its threadpool, so the blocking database
# work never stalls the event loop for every other request.
@router.post("/events", status_code=202)
def ingest_beacon(
    batch: BeaconBatch,
    tenant_id: str = Query(..., description="target tenant for these events"),
    db: Session = Depends(get_db),
):
    # 1) resolve tenant, then token-gate. Prefer the per-tenant beacon token set
    #    from Manage -> Integration; fall back to the server-wide env token; if
    #    neither is set, accept unsigned (development only) - read by their
    #    columns alone (beacon_token, N2984). Its own token unreadable: refused,
    #    never the server-wide token nor unsigned (SR-13).
    #    Every refusal gets the same answer, so the endpoint doesn't reveal
    #    which tenant ids exist (audit M14); the reason goes to the log.
    now = _now()
    found = beacon_token(db, tenant_id)
    if not found.known:
        log.info("beacon refused: unknown tenant %s", one_line(tenant_id))   # the caller's text (N2108)
        raise HTTPException(401, _BAD_TOKEN)
    if found.unreadable is not None:
        note_unreadable(tenant_id, found.unreadable, now)
        raise HTTPException(401, _BAD_TOKEN)
    token = found.value
    if token:
        if not hmac.compare_digest((batch.token or "").encode(), token.encode()):
            raise HTTPException(401, _BAD_TOKEN)
    elif settings.is_production():
        # Fail closed in production: never accept unsigned beacon posts there,
        # nor the shared token on an install hosting several organisations.
        log.warning("beacon refused: tenant %s has no beacon token of its own", tenant_id)
        raise HTTPException(401, _BAD_TOKEN)

    # 2) defence in depth against credential-shaped payloads
    _reject_credential_shapes(batch.model_dump())

    # 3) the recipient this rid belongs to - or wait for GoPhish to report it;
    #    a local run's that is not running (a draft, halted or completed run):
    #    nothing (R5). Every way the caller gets the same answer, so the
    #    endpoint can't be used to test which rids exist.
    events = [ev.model_dump(exclude_none=True) for ev in batch.events]
    target = db.query(m.CampaignTarget).filter_by(
        tenant_id=tenant_id, gophish_rid=batch.rid).first()
    if target is None:
        _queue_pending(db, tenant_id, batch.rid, events, now)
    else:
        stored = (record_landing_events(db, target, events, now)
                  if records_landing(db, target.campaign_id) else 0)
        if stored:
            db.add(m.AuditLog(
                tenant_id=tenant_id, actor="landing-beacon",
                action="ingest_beacon_events",
                detail={"campaign": target.campaign_id,
                        "employee": target.employee_id, "count": stored},
            ))
    db.commit()
    return _ACCEPTED
