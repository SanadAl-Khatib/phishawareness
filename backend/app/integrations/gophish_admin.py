"""
GoPhish admin / write operations - the operator control surface that lets the
org run the full campaign lifecycle from our console.

Scope, deliberately: we ORCHESTRATE GoPhish's own REST API - build target
groups from our roster, and create / launch / schedule / complete / delete
campaigns that reference an email template, a landing page and a sending
profile the operator authored **inside GoPhish**. We do NOT author or clone
lure emails or landing pages here, and we never read or store credentials.
Every write is authorization-gated and audit-logged at the API layer.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from datetime import datetime
from typing import NamedTuple

from app.config import settings
from app.integrations import outbound
from app.integrations.gophish_sync import GoPhishError, connection, launched_at, resolve_conn
from app.tenancy import is_only_tenant


def _gophish_message(e: urllib.error.HTTPError) -> str | None:
    """GoPhish's own error text ({"message": ...}) - never the raw body,
    which from a host that isn't GoPhish could be anything (audit H8)."""
    try:
        msg = json.loads(outbound.read_error(e).decode()).get("message")
    except Exception:
        return None
    return msg[:200] if isinstance(msg, str) and msg else None


def _request(base, key, method, path, body=None, verify=True):
    if not base or not key:
        raise GoPhishError("GoPhish base URL or API key not configured")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        base + path, data=data, method=method,
        headers={"Authorization": "Bearer " + key,
                 "Content-Type": "application/json"})
    try:
        with outbound.open_url(req, timeout=25, verify=verify) as r:
            raw = outbound.read_answer(r).decode()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raise GoPhishError(f"GoPhish API error {e.code}: {_gophish_message(e) or e.reason}",
                           status=e.code) from e
    except urllib.error.URLError as e:
        raise GoPhishError(f"cannot reach GoPhish ({e.reason})") from e
    except (ValueError, TimeoutError, outbound.AnswerTooLarge) as e:
        raise GoPhishError(str(e)) from e


# --- pickers (read-only): content the operator authored in GoPhish --------
def list_templates(tenant):
    base, key, v = resolve_conn(tenant)
    rows = _request(base, key, "GET", "/api/templates/", None, v) or []
    return [{"id": t.get("id"), "name": t.get("name")} for t in rows]


def list_pages(tenant):
    base, key, v = resolve_conn(tenant)
    rows = _request(base, key, "GET", "/api/pages/", None, v) or []
    # surface capture flags so the console can WARN (and default to off)
    return [{"id": p.get("id"), "name": p.get("name"),
             "capture_credentials": bool(p.get("capture_credentials")),
             "capture_passwords": bool(p.get("capture_passwords"))}
            for p in rows]


def list_smtp(tenant):
    base, key, v = resolve_conn(tenant)
    rows = _request(base, key, "GET", "/api/smtp/", None, v) or []
    return [{"id": s.get("id"), "name": s.get("name"),
             "from_address": s.get("from_address")} for s in rows]


def list_groups(tenant):
    base, key, v = resolve_conn(tenant)
    rows = _request(base, key, "GET", "/api/groups/", None, v) or []
    return [{"id": g.get("id"), "name": g.get("name"),
             "targets": len(g.get("targets") or [])} for g in rows]


def group_emails(tenant, name: str) -> set[str] | None:
    """The (normalised) addresses in the GoPhish group called `name`, or
    None when there is no such group."""
    from app.db.maintenance import normalise_email
    base, key, v = resolve_conn(tenant)
    rows = _request(base, key, "GET", "/api/groups/", None, v)
    for g in rows if isinstance(rows, list) else []:
        if g.get("name") == name:
            return {normalise_email(t.get("email") or "") for t in g.get("targets") or []}
    return None


# --- target groups from OUR roster (write) --------------------------------
def _split_name(full):
    parts = (full or "").split()
    if not parts:
        return "", ""
    if len(parts) == 1:
        return parts[0], ""
    return parts[0], " ".join(parts[1:])


def push_group_from_roster(tenant, name, employees):
    """Create or update a GoPhish group whose targets ARE our roster (subset).
    Idempotent by group name."""
    targets = []
    for e in employees:
        fn, ln = _split_name(e.full_name)
        targets.append({"first_name": fn, "last_name": ln,
                        "email": e.email, "position": e.job_title or ""})
    base, key, v = resolve_conn(tenant)
    existing = None
    for g in (_request(base, key, "GET", "/api/groups/", None, v) or []):
        if g.get("name") == name:
            existing = g
            break
    payload = {"name": name, "targets": targets}
    if existing:
        payload["id"] = existing["id"]
        res = _request(base, key, "PUT", f"/api/groups/{existing['id']}", payload, v)
    else:
        res = _request(base, key, "POST", "/api/groups/", payload, v)
    return {"id": res.get("id"), "name": res.get("name"), "targets": len(targets)}


# --- campaigns (write): create/launch/schedule/complete/delete ------------
def create_campaign(tenant, spec: dict):
    """Create (and thereby launch or schedule) a campaign in GoPhish that
    references existing content by name. `spec` keys: name, template, page,
    smtp, group, url, launch_date?, send_by_date?. GoPhish launches on create
    (or at launch_date if it is in the future)."""
    base, key, v = resolve_conn(tenant)
    body = {
        "name": spec["name"],
        "template": {"name": spec["template"]},
        "page": {"name": spec["page"]},
        "smtp": {"name": spec["smtp"]},
        "url": spec["url"],
        "groups": [{"name": spec["group"]}],
    }
    if spec.get("launch_date"):
        body["launch_date"] = spec["launch_date"]
    if spec.get("send_by_date"):
        body["send_by_date"] = spec["send_by_date"]
    return _request(base, key, "POST", "/api/campaigns/", body, v)


def complete_campaign(tenant, campaign_id):
    base, key, v = resolve_conn(tenant)
    return _request(base, key, "GET", f"/api/campaigns/{campaign_id}/complete", None, v)


def delete_campaign(tenant, campaign_id):
    base, key, v = resolve_conn(tenant)
    return _request(base, key, "DELETE", f"/api/campaigns/{campaign_id}", None, v)


class LinkCheck(NamedTuple):
    problem: tuple[int, str] | None = None      # why it may not be linked: (HTTP status, reason)
    launched: datetime | None = None            # when GoPhish launched it, when GoPhish was asked


def link_check(tenant, gophish_id: str) -> LinkCheck:
    """Whether this tenant may link a local campaign to GoPhish campaign
    `gophish_id`, and when that one was launched - what the local one is
    dated by (N3774).

    GoPhish's webhooks are global: on a GoPhish server shared by several
    organisations each receives every campaign's events, and a link is what
    decides which campaign's events a tenant records. So the id must be one
    the tenant's own connection can see (GoPhish shows a user only their own
    campaigns). With no usable connection it cannot be checked: allowed in
    development and on a single-tenant install, refused in production when
    there are other organisations (C4 follow-up)."""
    conn = connection(tenant)
    if conn.problem:
        if not settings.is_development() and not is_only_tenant(tenant):
            return LinkCheck((409, conn.problem))
        return LinkCheck()
    if not (gophish_id.isascii() and gophish_id.isdigit()):
        return LinkCheck((422, "A GoPhish campaign id is a number."))
    try:
        summary = _request(conn.base_url, conn.api_key, "GET", f"/api/campaigns/{gophish_id}/summary",
                           None, conn.verify_tls)
    except GoPhishError as e:
        if e.status == 404:
            return LinkCheck((422, f"GoPhish campaign #{gophish_id} is not in this organisation's GoPhish."))
        raise
    return LinkCheck(launched=launched_at(summary) if isinstance(summary, dict) else None)
