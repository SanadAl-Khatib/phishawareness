"""
Outbound ticket integration. The portal only SENDS a structured JSON envelope
to a webhook the org configures (e.g. a Jira automation inbound webhook). What
happens to the ticket afterwards is entirely the org's business - we log the
attempt and the response, and stop there.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

import httpx

from app import models as m
from app import pa_client as pa
from app.crypto import CryptoError
from app.db import _holds_nul
from app.logging_config import one_line
from app.outbound import HostNotAllowed, check_webhook_url

log = logging.getLogger(__name__)

# what the ticket's row keeps in place of a text holding a NUL character, which no
# database is given (the webhook's answer, or a value of what was sent - N1816)
NOT_KEPT = "(not kept: it held a NUL character (0x00))"
# never sent without its header: the ticketing system would refuse it, a person's data in it
HEADER_UNREADABLE = ("not sent: the stored auth header cannot be read (PORTAL_ENCRYPTION_KEY may have "
                     "changed since it was saved) - type it again under Ticketing, or put the old key back")


def _kept(value):
    """`value` as the ticket's row can keep it: each text holding a NUL - in a
    dict too - replaced by NOT_KEPT; the rest as it is."""
    if isinstance(value, dict):
        return {key: _kept(item) for key, item in value.items()}
    return NOT_KEPT if _holds_nul(value) else value


def _write(db, row, event: str) -> None:
    """The ticket's row, written. A text it would keep that holds a NUL - the
    webhook's answer, a text of what was sent - is kept as NOT_KEPT instead:
    the row, its `ok` and its status are written as the webhook gave them, so
    a ticket that went out is never sent again for want of its row (N1816,
    review S56b-1 (b)); the log says what was not kept."""
    if _holds_nul(row.response_snippet):
        log.warning("ticket %s: the webhook's answer held a NUL character (0x00) - kept as a note, not as "
                    "it was: %s", event, one_line(row.response_snippet))
        row.response_snippet = NOT_KEPT
    if _holds_nul(row.payload):
        row.payload = _kept(row.payload)
        log.warning("ticket %s: a text of what was sent held a NUL character (0x00) - kept as a note, not "
                    "as it was", event)
    db.add(row)
    db.commit()


def _cfg(db):
    return db.query(m.TicketConfig).filter_by(id="singleton").first()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def build_inperson_payload(user, days: int, reason: str) -> dict:
    """A neutral, self-describing envelope. Maps cleanly onto a Jira issue
    (summary/description) or any other ticketing schema via field mapping."""
    return {
        "event": "inperson_awareness_required",
        "source": "PhishAwareness Awareness & Remediation Portal",
        "generated_at": _now_iso(),
        "severity": "high",
        "summary": f"In-person security awareness required: {user.full_name}",
        "employee": {
            "name": user.full_name,
            "email": user.email,
            "department": user.department,
            "job_title": user.job_title,
        },
        "risk": {
            "hrs": user.last_hrs,
            "band": user.last_band,
            "elevated_since": user.elevated_since.isoformat() if user.elevated_since else None,
            "days_elevated": days,
        },
        "reason": reason,
        "recommended_action": "Schedule a mandatory in-person security "
                              "awareness session; automated remediation has "
                              "not lowered this person's risk.",
        "phishawareness_employee_id": user.pa_employee_id,
    }


def _send(db, payload: dict, event: str, user=None) -> dict:
    cfg = _cfg(db)
    row = m.TicketLog(
        user_id=getattr(user, "id", None),
        user_email=getattr(user, "email", None),
        event=event, payload=payload)

    if not cfg or not cfg.enabled or not cfg.webhook_url:
        row.ok = False
        row.response_snippet = "ticketing disabled or no webhook configured"
        _write(db, row, event)
        return {"ok": False, "disabled": True, "reason": row.response_snippet}

    try:
        check_webhook_url(cfg.webhook_url)     # saved before the check existed
    except HostNotAllowed as e:
        row.ok = False
        row.response_snippet = str(e)[:300]
        _write(db, row, event)
        return {"ok": False, "reason": row.response_snippet}

    headers = {"Content-Type": "application/json"}
    try:
        if cfg.auth_header_name and cfg.auth_header_value:      # deferred: decrypted here
            headers[cfg.auth_header_name] = cfg.auth_header_value
    except CryptoError:
        row.ok = False
        row.response_snippet = HEADER_UNREADABLE
        _write(db, row, event)
        return {"ok": False, "reason": row.response_snippet}
    try:
        # no redirects, and no proxy from the environment: a proxy would
        # resolve names the check above could not see
        r = httpx.post(cfg.webhook_url, json=payload, headers=headers, timeout=10.0,
                       follow_redirects=False, trust_env=False)
        row.status_code = r.status_code
        row.ok = 200 <= r.status_code < 300
        row.response_snippet = (r.text or "")[:300]
    except Exception as e:
        row.ok = False
        row.response_snippet = f"error: {pa.failure_text(e)}"[:300]     # never the header's value
    _write(db, row, event)
    return {"ok": row.ok, "status_code": row.status_code,
            "response": row.response_snippet}


def raise_inperson_ticket(db, user, days: int, reason: str) -> dict:
    return _send(db, build_inperson_payload(user, days, reason),
                 "inperson_awareness_required", user)


def send_test(db) -> dict:
    payload = {
        "event": "test",
        "source": "PhishAwareness Awareness & Remediation Portal",
        "generated_at": _now_iso(),
        "summary": "Test ticket from the Remediation Portal",
        "message": "If you can see this in your ticketing system, the outbound "
                   "webhook integration is working.",
    }
    return _send(db, payload, "test", None)
