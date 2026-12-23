"""
GoPhish webhook adapter.

GoPhish (the authorised-simulation engine) sends a webhook for each
recipient event. This endpoint receives those events and translates their
*metadata* into this platform's interaction events, so real campaigns feed
the same scoring pipeline as the synthetic demo.

SAFETY: GoPhish's "Submitted Data" event includes a `details.payload`
object containing the actual form fields the target typed - i.e. captured
credentials. This adapter parses the event only far enough to know *which
stage* was reached and **discards that payload entirely**. It records only
that a submission occurred; no submitted value is ever read into a variable
that is stored. (Best practice: also disable "Capture Passwords" in GoPhish
itself - see docs/GoPhish_Integration.md.)

GoPhish webhook payload (confirmed against the GoPhish user guide):
    { "campaign_id": 3, "email": "...", "time": "...",
      "message": "Clicked Link", "details": "<json string>" }
Signed with header  X-Gophish-Signature: sha256=<hmac-sha256 hex of body>.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import threading
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, undefer
from sqlalchemy.orm.exc import StaleDataError

from app.config import settings
from app.crypto import CryptoError
from app.db import models as m
from app.db.base import get_db
from app.db.maintenance import normalise_email
from app.integrations.gophish_sync import time_of
from app.integrations.lengths import too_long
from app.integrations.recipients import hold_target, linked_campaign, upsert_recipient
from app.logging_config import get_logger, one_line
from app.tenancy import shared_credential_allowed

log = get_logger(__name__)

_BAD_SIGNATURE = "invalid GoPhish webhook signature"
_MAX_BODY = 256 * 1024

router = APIRouter(prefix="/api/v1/integrations/gophish", tags=["integrations"])

# GoPhish event string -> our EventType value. "Email Sent" says who was sent
# the campaign (Phase 9c, D2 - decision 28): it scores nothing by itself, and a
# campaign with nothing but sends of someone's counts as ignored in their
# Susceptibility Index after 7 days (scoring.engine.ignored_campaign). An email
# that was not sent and a proxied request carry no signal: they map to None and
# are acknowledged but ignored.
EVENT_MAP = {
    "Email Sent": "sent",
    "Email Opened": "opened",
    "Clicked Link": "clicked",
    "Submitted Data": "submitted",
    "Email Reported": "reported",
    "Error Sending Email": None,
    "Proxied request": None,
}


# the line of an organisation whose webhook secret this server cannot read: at once, then at most once
# this often per organisation (beacon.note_unreadable's pattern; N3752)
UNREADABLE_LOG_EVERY = timedelta(days=1)
_unreadable_lock = threading.Lock()
_unreadable: dict[str, list] = {}       # organisation id -> [when its line was last said, webhooks left out]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _note_unreadable(tenant_id: str, why: str) -> None:
    """Say that this organisation's webhook secret cannot be read with this server's key - at once, then at
    most once UNREADABLE_LOG_EVERY per organisation, with how many webhooks were left out since its last line.
    Only an organisation on record is ever noted. Its id, the count and `why` - the CryptoError's own words,
    which name a setting, never a value."""
    now = _now()
    with _unreadable_lock:
        seen = _unreadable.get(tenant_id)
        if seen is not None and now - seen[0] < UNREADABLE_LOG_EVERY:
            seen[1] += 1
            return
        left_out = seen[1] if seen is not None else 0
        _unreadable[tenant_id] = [now, 0]
    more = f" - {left_out} more such webhooks since the last such line" if left_out else ""
    log.warning("the webhook secret of organisation %s cannot be read (%s): its GoPhish webhooks are refused "
                "as a wrong signature is - list the old key in ENCRYPTION_OLD_KEYS, or set a new webhook "
                "secret (Manage -> Integration) and enter it in GoPhish%s", tenant_id, why, more)


def verify_signature(secret: str, body: bytes, header: str | None) -> bool:
    """Validate the X-Gophish-Signature header (sha256=<hex>) over the raw body."""
    if not header:
        return False
    prefix, _, sig = header.partition("=")
    if prefix != "sha256" or not sig:
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    # bytes: of two texts compare_digest takes ASCII alone, and anyone may send another (be-data-6)
    return hmac.compare_digest(expected.encode(), sig.encode("utf-8", "surrogateescape"))


def _safe_rid(details_raw) -> str | None:
    """Extract ONLY the recipient id from `details`, discarding everything
    else (browser info and, crucially, any submitted form payload). One that
    is no text, or longer than its column, names nobody (N3779): None, and the
    event is its address's."""
    if not details_raw:
        return None
    try:
        details = details_raw if isinstance(details_raw, dict) else json.loads(details_raw)
        payload = details.get("payload") or {}
        rid = payload.get("rid")
        if isinstance(rid, list):
            rid = rid[0] if rid else None
        return rid if isinstance(rid, str) and not too_long(rid, m.CampaignTarget.gophish_rid) else None
    except (ValueError, AttributeError, TypeError):
        return None


@router.post("/webhook")
async def gophish_webhook(
    request: Request,
    tenant_id: str = Query(..., description="target tenant for these events"),
    x_gophish_signature: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    # The raw body is needed for the HMAC check; everything after reading it
    # is blocking database work, run in the threadpool so a slow write (e.g.
    # waiting on SQLite's lock during a sync) never stalls the event loop.
    # Anyone can post here, so the body is capped before it is read in full
    # (a GoPhish event is a few hundred bytes).
    if int(request.headers.get("content-length") or 0) > _MAX_BODY:
        raise HTTPException(413, "payload too large")
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > _MAX_BODY:
            raise HTTPException(413, "payload too large")
    return await run_in_threadpool(_ingest, body, tenant_id, x_gophish_signature, db)


def _ingest(body: bytes, tenant_id: str, x_gophish_signature: str | None, db: Session):
    # 1) authenticate the sender. Prefer the per-tenant webhook secret set from
    #    Manage -> Integration; fall back to the server-wide env secret; if
    #    neither is set, accept unsigned (development only).
    #    Every refusal gets the same answer, so the endpoint doesn't reveal
    #    which tenant ids exist (audit M14); the reason goes to the log.
    #    Its own secret unreadable: refused, never the server-wide secret nor
    #    unsigned (N3752, as the beacon's token - SR-13).
    try:
        tenant = (db.query(m.Tenant).options(undefer(m.Tenant.webhook_secret))
                  .filter_by(id=tenant_id).first())
    except CryptoError as unreadable:
        _note_unreadable(tenant_id, str(unreadable))
        raise HTTPException(401, _BAD_SIGNATURE) from None
    if tenant is None:
        log.info("webhook refused: unknown tenant %s", one_line(tenant_id))   # the caller's text (N2108)
        raise HTTPException(401, _BAD_SIGNATURE)
    secret = tenant.webhook_secret
    if not secret and shared_credential_allowed(tenant):
        secret = settings.GOPHISH_WEBHOOK_SECRET
    if secret:
        if not verify_signature(secret, body, x_gophish_signature):
            raise HTTPException(401, _BAD_SIGNATURE)
    elif not settings.is_development():
        # Fail closed in production: never accept unsigned webhooks there,
        # nor the shared secret on an install hosting several organisations.
        log.warning("webhook refused: tenant %s has no webhook secret of its own", tenant_id)
        raise HTTPException(401, _BAD_SIGNATURE)

    # 2) parse
    try:
        evt = json.loads(body)
    except ValueError:
        raise HTTPException(400, "invalid JSON body") from None

    message = evt.get("message")
    if message not in EVENT_MAP:
        # unknown event type: acknowledge so GoPhish doesn't retry-storm
        return {"status": "ignored", "reason": f"unmapped message '{message}'"}
    event_type = EVENT_MAP[message]
    if event_type is None:
        return {"status": "ignored", "reason": f"'{message}' carries no scoring signal"}

    # 3) resolve campaign (by external_ref) and employee (by email)
    gp_campaign = str(evt.get("campaign_id"))
    # GoPhish sends the address as typed in its target group; the roster
    # stores it normalised (audit H9) - an exact-case lookup dropped events.
    email = normalise_email(evt.get("email") or "")

    campaign, ref = linked_campaign(db, tenant_id, gp_campaign), gp_campaign
    # The recipient's rid names the person even after their address changed
    # in the directory (M6); the email is the fallback for a first event.
    # And it names their campaign, whatever number that has by now: GoPhish
    # gives a rid once. The GoPhish of before still tells of a campaign whose
    # number is another one's here (gophish_sync.take_number_off; N4024). A
    # local run's rid is ours, and no GoPhish tells of it.
    rid = _safe_rid(evt.get("details"))
    employee = None
    another_rid = False
    t = m.CampaignTarget
    if rid:
        c, e = m.Campaign, m.Employee
        known = (db.query(c, e).populate_existing().join(t, t.campaign_id == c.id)
                 .join(e, e.id == t.employee_id)
                 .filter(t.tenant_id == tenant_id, t.gophish_rid == rid, ~c.sim_run.has()).first())
        if known is not None:
            campaign, employee = known
            ref = campaign.external_ref
    if employee is None:
        employee = db.query(m.Employee).filter_by(
            tenant_id=tenant_id, email=email).first()
        # GoPhish gives a person one rid a campaign. One of this campaign's recipients who comes with another
        # comes from another campaign: a GoPhish set up anew counts from 1 again, and nothing has taken the
        # number off ours yet. The next sync does, and brings the event (gophish_sync.take_number_off; N3962).
        # The same rid is no other: this person's first two events came at the same moment (N4025)
        another_rid = bool(campaign is not None and employee is not None and rid and db.query(t.id).filter(
            t.campaign_id == campaign.id, t.employee_id == employee.id, t.gophish_rid != rid).first())

    if campaign is None or employee is None or another_rid:
        # Accept (200/202-style) so GoPhish doesn't retry-storm, but keep the
        # PUBLIC response generic: this endpoint is reachable by anyone holding
        # (or having leaked) the tenant's webhook secret, and repeating "no
        # employee with email X" would let them enumerate the roster.
        #
        # The operator still has to find out *which* campaign or recipient
        # failed, so the raw identifiers are recorded where only someone with
        # real access can read them: the server log, and the tenant's own audit
        # trail. Writing the audit row is safe on this path specifically
        # because the request is HMAC-verified against the tenant's secret.
        reasons = []
        if campaign is None:
            reasons.append("campaign_not_linked")
        if employee is None:
            reasons.append("employee_not_found")
        if another_rid:
            reasons.append("another_rid")
        # GoPhish's texts on one line - a line break in them cannot forge the
        # next (N2108); the audit row keeps them as they came
        log.warning(
            "gophish webhook unmapped: tenant=%s campaign_ref=%s email=%s "
            "message=%s reasons=%s",
            tenant_id, one_line(gp_campaign), one_line(email or "<none>"), message, ",".join(reasons))
        db.add(m.AuditLog(
            tenant_id=tenant_id, actor="gophish-webhook",
            action="ingest_gophish_event_unmapped",
            detail={"campaign_ref": gp_campaign, "email": email,
                    "message": message, "reasons": reasons},
        ))
        db.commit()
        return {"status": "unmapped", "reasons": reasons}

    # 4) details were read ONLY for the recipient id; any submitted payload is dropped

    occurred_at = time_of(evt.get("time")) or datetime.now(timezone.utc)

    # 5, 6) store it. The campaign or the person can be deleted from step 3 on:
    #    whichever write meets that first - the recipient's insert or its rid's
    #    update (a database error, N3604), or the hold, which finds no row -
    #    there is nothing to store it for, and nothing GoPhish should send again:
    #    a plain 200 (N3521). Any other database error is raised as before.
    campaign_id, employee_id = campaign.id, employee.id
    try:
        answer = _store(db, campaign, ref, employee, rid, event_type, message, occurred_at)
    except (IntegrityError, StaleDataError):
        db.rollback()
        if (db.query(m.Campaign.id).filter_by(id=campaign_id).first()
                and db.query(m.Employee.id).filter_by(id=employee_id).first()):
            raise
        answer = None
    if answer == RELINKED:
        db.rollback()
        log.info("gophish webhook ignored: tenant=%s campaign_ref=%s: its campaign was linked to another "
                 "GoPhish campaign meanwhile", tenant_id, one_line(gp_campaign))
        return RELINKED
    if answer is None:
        db.rollback()
        log.info("gophish webhook ignored: tenant=%s campaign_ref=%s: its campaign or recipient was "
                 "deleted meanwhile", tenant_id, one_line(gp_campaign))
        return {"status": "ignored", "reason": "its campaign or recipient was deleted meanwhile"}
    return answer


RELINKED = {"status": "ignored", "reason": "its campaign was linked to another GoPhish campaign meanwhile"}


def _still_linked(db: Session, campaign_id: str, ref: str | None) -> bool | None:
    """Has the campaign still the number `ref` it was looked up with (py-7; N3783) - or none, when it was
    known by a recipient's rid and its number is another one's by now (N4024)? None: it is gone.

    Postgres: its row is held until the commit, so that it stays so while the event is stored - FOR SHARE,
    which two webhooks hold at once and an edit of the link does not (manage.campaigns.hold_to_relink): that
    one waits here, or this request waits for it and reads its number. Before the recipients' rows, as there.
    SQLite has no row locks: the answer is certain once the transaction has written, and held the database
    since."""
    c = m.Campaign
    row = db.execute(select(c.external_ref).where(c.id == campaign_id).with_for_update(read=True)).first()
    return None if row is None else row.external_ref == ref


def _store(db: Session, campaign: m.Campaign, ref: str | None, employee: m.Employee, rid: str | None,
           event_type: str, message: str, occurred_at: datetime) -> dict | None:
    """The recipient on record and the event stored once, committed: the webhook's answer - RELINKED when the
    campaign has another number than `ref` by now, None when it or the recipient's row is gone (their campaign
    or they themselves deleted meanwhile)."""
    tenant_id = campaign.tenant_id

    def stored() -> bool:
        return db.query(m.InteractionEvent.id).filter_by(
            tenant_id=tenant_id, campaign_id=campaign.id, employee_id=employee.id,
            event_type=m.EventType(event_type), occurred_at=occurred_at).first() is not None

    # 4b) the campaign held as this number's, before anything is written - unless nothing will be: a repeat
    #    delivery takes no lock (N3520)
    known = db.query(m.CampaignTarget.gophish_rid).filter_by(campaign_id=campaign.id,
                                                             employee_id=employee.id).first()
    writes = known is None or (rid and known.gophish_rid != rid) or not stored()
    if writes and not (linked := _still_linked(db, campaign.id, ref)):
        return None if linked is None else RELINKED
    # 5) record the recipient - with the rid, the only key the public beacon
    #    may use - and apply any beacon events that were waiting for it (C2)
    target = upsert_recipient(db, campaign, employee, rid)

    # 6) GoPhish retries a webhook it thinks failed, and the sync pulls the
    #    same timeline: one event, one row (audit M4). Asked first, then
    #    again with the recipient's row held (hold_target): another delivery
    #    or a sync of the same event at the same moment waits there, or this
    #    one does (rd-4)
    duplicate = stored()
    if not duplicate:
        if not hold_target(db, target):
            return None
        duplicate = stored()
    if writes and not _still_linked(db, campaign.id, ref):        # SQLite: certain only now
        return RELINKED
    if duplicate:
        log.info("gophish webhook duplicate ignored: tenant=%s campaign=%s employee=%s "
                 "event=%s at=%s", tenant_id, campaign.id, employee.id, event_type,
                 occurred_at.isoformat())
        db.commit()
        return {"status": "duplicate", "event_type": event_type,
                "campaign_id": campaign.id, "employee_id": employee.id}

    db.add(m.InteractionEvent(
        tenant_id=tenant_id, campaign_id=campaign.id, employee_id=employee.id,
        event_type=event_type, value=None,
        breached=None,  # GoPhish says nothing of a leaked password, and no page here checks one
        occurred_at=occurred_at,
        # metadata records provenance only - NEVER the submitted form data
        event_metadata={"source": "gophish", "gophish_rid": rid,
                        "gophish_event": message},
    ))
    db.add(m.AuditLog(
        tenant_id=tenant_id, actor="gophish-webhook",
        action="ingest_gophish_event",
        detail={"event": event_type, "campaign": campaign.id,
                "employee": employee.id},
    ))
    db.commit()
    return {"status": "recorded", "event_type": event_type,
            "campaign_id": campaign.id, "employee_id": employee.id}
