"""The local runs' landing route - the traced link's page and its beacon, on this PC only (Phase 9c, area R:
R4, PLAN_PHASE9C_BUILD.md section 7; decisions 3, 18, 19; N3110, N3111).

`GET /sim/l?rid=` - the page a local run's link opens - `POST /sim/l?rid=` - its form sent - and
`POST /sim/seen` - what the page's script saw - outside /api/v1 and out of the API description: a page, not
the JSON API.

On this PC only, checked in code (decision 19 (1), SR-06): every request is 404 - exactly as an unknown
address - unless its client is a loopback address, its Host header names exactly the landing base's own host
(sim_runs.landing_base(): 127.0.0.1 or [::1]) with any port, and it carries no header a proxy adds:
routes_dev's (Via included; imported, not copied - TR-14), any X-Forwarded one, the other well-known ones
(FORWARDING - N3544). Asked as the router looks for a route (OnThisPC, N3543): for any other request these
are not there, so another method, a trailing slash and the rate limit answer as at an unknown address too -
never 405, a redirect or 429. So the page never loads on `localhost`, the host whose
cookies hold the console's session (cookies are host-only and not split by port; decision 18 (1)), nor on a
DNS-rebinding page's own name. Not routes_dev's development clause - this is the demo's - nor its
Sec-Fetch-Site rule: the link is opened from the demo inbox, on the console's site.
The limit of it: a forwarder on this PC that adds no header and sends the base's own Host on - nginx's bare
proxy_pass, HAProxy without "option forwardfor", netsh portproxy, ssh -L, socat - cannot be told from a
browser here: whoever reaches it gets the pages. To record anything still takes a run's own link (its rid,
128 random bits), while that run is running.

A console session's or sign-in's cookie - pa_session, pa_csrf, pa_pending, pa_pending_csrf, plain or
__Host-, whatever the ENV, or the legacy pair - gets the teaching page and nothing is recorded; pa_device
alone is no session (it opens nothing) and is taken (SR-06, TR-09).

It records only for a running local run (TR-25): the rid - one, of the beacon's shape - is looked up joined
to sim_runs under recipients.local_run_recording() (the campaign running AND the run's own row sent and not
ended - N3210); no match, or more than one (a rid is unique only within an organisation), gets the same
teaching page and nothing is recorded. GET records "clicked" once (record_landing_events, source "landing" -
TR-01, N3112) and serves our fixed page - static/sim_landing.html, based on instrumentation/
example_landing.html, its fields without names so a sent form carries an empty body; a link_only run the
teaching page at once. POST records "submitted" once - record_landing_events asked to store it once -
reads no body and refuses one (the teaching page, nothing recorded), and answers the teaching page. The
"already stored?" read that decides comes after the person's target row is held (recipients.hold_target), so
two requests at once store one event (R-c-1); a request with nothing new to store - a repeat open or send -
takes no hold, and answers at once whoever holds the database's lock (rd-2, N3440). Whether the run still
records is asked again there too: a run ended while the request waited gets the teaching page, nothing
recorded (N3575). Each event stored writes an audit row, as the beacon's do (N3216). No text of Claude's ever
reaches a page: both are fixed files.

Each page has its own headers (SR-13): the Content-Security-Policy of R4 with a new nonce each answer - the
nonce alone in script-src, no 'self' - `Referrer-Policy: no-referrer`, `Cache-Control: no-store`
(security_headers.secure keeps what a route sets). The beacon's settings are one `<script nonce>` from
json.dumps with <, >, & and U+2028 / U+2029 written as \\uXXXX: the same-origin address of its signals, the
organisation and the token the beacon checks for it (beacon.beacon_token - its column alone; unreadable: the
page carries none and it is said in the log). The rid is never in the page: its script reads `?rid=`.

The page asks for no other file (N3740; 9c's rehearsal, 22 Dec 2026: a browser set to block trackers strictly
never requested the script while it was a file called beacon.js, and the stay, the field and the typing were
missing without a word). Its script is static/beacon.js, a byte-equal copy of instrumentation/beacon.js
(BD-14), held inline under the answer's nonce without its opening comment - page_script(), which refuses a
script that could end its own tag, so the app does not start with one. Its signals go to SIGNALS, an address
of this route's own whose name no tracker list looks for: the beacon's own function (beacon.ingest_beacon -
its models, token, rid rule, stores, audit row and answer, nothing copied) behind this page's gate - this PC
only, and with a session's cookie the same answer and nothing recorded (N3741) - in the beacon's rate-limit
group (N3742). The public address stays as it is, for the pages GoPhish hosts.
"""
from __future__ import annotations

import json
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.routing import APIRoute
from sqlalchemy.orm import Session
from starlette.routing import Match

from app.api.routes_dev import _PROXY_HEADERS
from app.api.security import CSRF_COOKIE, LEGACY_COOKIES, PENDING_COOKIE, PENDING_CSRF_COOKIE, SESSION_COOKIE
from app.api.sim_runs import landing_base
from app.db import models as m
from app.db.base import get_db
from app.integrations import beacon
from app.integrations.recipients import local_run_recording, record_landing_events
from app.mail.mailer import is_loopback_host

STATIC = Path(__file__).resolve().parents[1] / "static"
NONCE_MARK = "{{nonce}}"            # in both pages: each <script> and <style> tag's nonce
SETTINGS_MARK = "{{settings}}"      # in the landing page once: the beacon's settings, as a JSON object
SCRIPT_MARK = "{{script}}"          # in the landing page once: static/beacon.js, as page_script() gives it
# what the page's script must never hold, in any case: the tag's end, a comment's start, a CDATA section's
# end - and the start of a mark, which would be filled in it
NEVER_INLINE = ("</script", "<!--", "]]>", "{{")


def page_script(source: str) -> str:
    """static/beacon.js as the page holds it, inside a <script>: without its opening comment, which shows how
    to embed it and so holds `</script>`. RuntimeError - at the import: the app does not start - when it does
    not begin with that comment, or when what is left could end its own tag (NEVER_INLINE)."""
    comment, end, script = source.partition("*/")
    if not comment.startswith("/*") or not end:
        raise RuntimeError("static/beacon.js does not begin with its /* ... */ comment")
    held = [text for text in NEVER_INLINE if text in script.lower()]
    if held:
        raise RuntimeError(f"static/beacon.js cannot stand inside the landing page: its code holds {held}")
    return script.strip()


LANDING_PAGE = (STATIC / "sim_landing.html").read_text(encoding="utf-8").replace(
    SCRIPT_MARK, page_script((STATIC / "beacon.js").read_text(encoding="utf-8")))
TEACHING_PAGE = (STATIC / "sim_teaching.html").read_text(encoding="utf-8")

SIGNALS = "/sim/seen"               # where the page's signals go; same-origin: connect-src 'self'
RID = re.compile(r"[A-Za-z0-9_-]{1,64}")                 # the beacon's own rid shape (beacon.BeaconBatch)
# a console session's or sign-in's cookies, in both spellings whatever the ENV (security.cookie_name), and the
# legacy pair - never pa_device (SR-06, TR-09)
SESSION_COOKIES = tuple(f"{prefix}{name}" for name in (SESSION_COOKIE, CSRF_COOKIE, PENDING_COOKIE,
                                                       PENDING_CSRF_COOKIE)
                        for prefix in ("", "__Host-")) + LEGACY_COOKIES
# what a <script> must never hold as itself (SR-13): the tag's end, a comment's start, and the two line ends
# older JavaScript took for a line break - each written as its \uXXXX escape
_ESCAPES = (("<", "\\u003c"), (">", "\\u003e"), ("&", "\\u0026"), (chr(0x2028), "\\u2028"),
            (chr(0x2029), "\\u2029"))
# what else a proxy, a load balancer or a CDN names the client, the first host or its own pass by, beside
# routes_dev's and every X-Forwarded one (R-c-3, N3544) - lower case, as the headers are read
FORWARDING = ("x-original-forwarded-for", "x-original-host", "x-client-ip", "x-cluster-client-ip",
              "x-arr-clientip", "true-client-ip", "cf-connecting-ip", "cf-connecting-ipv6", "cf-ray",
              "cdn-loop", "fastly-client-ip", "fly-client-ip", "x-azure-clientip",
              "x-envoy-external-address", "x-amzn-trace-id")
ACTOR = "landing-route"             # the audit rows' actor: the route, not a person (as the beacon's)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def landing_host() -> str:
    """The one host the route answers: the landing base's own, as a Host header names it - "127.0.0.1" or
    "[::1]" (landing_base() is always one of the two, with a port)."""
    return urlsplit(landing_base()).netloc.rsplit(":", 1)[0]


def _through_a_proxy(headers) -> bool:
    """Whether a proxy says it passed the request on (N3544) - one that says nothing cannot be told apart."""
    return any(name in _PROXY_HEADERS or name in FORWARDING or name.startswith("x-forwarded")
               for name in headers.keys())


def on_this_pc(request: Request) -> bool:
    """Whether the request comes from this PC (decision 19 (1), SR-06): a loopback client, the Host header
    exactly landing_host() with any port (or none), no proxy header (design call N3215)."""
    host = re.escape(landing_host()) + r"(?::[0-9]{1,5})?"
    return (request.client is not None and is_loopback_host(request.client.host)
            and re.fullmatch(host, request.headers.get("host", "")) is not None
            and not _through_a_proxy(request.headers))


class OnThisPC(APIRoute):
    """A route that is there for this PC alone (R-c-2, N3543): for any other request it matches nothing, so
    the router goes on to its one answer for an unknown address - whatever the method, with a slash at the end
    or not. A check inside the route comes too late: the router itself answers another method (405, naming
    those there are) and a trailing slash (a redirect to the page)."""
    def matches(self, scope):
        match, child_scope = super().matches(scope)
        if match is not Match.NONE and not on_this_pc(Request(scope)):
            return Match.NONE, {}
        return match, child_scope


router = APIRouter(prefix="/sim", tags=["simulations-landing"], include_in_schema=False, route_class=OnThisPC)


def policy(nonce: str) -> str:
    """The pages' Content-Security-Policy (R4, SR-13): the nonce alone runs a script or a style."""
    return (f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; connect-src 'self'; "
            "form-action 'self'; img-src 'none'; frame-ancestors 'none'; base-uri 'none'")


def settings_json(tenant_id: str, token: str | None) -> str:
    """The beacon's settings as the page's first script writes them: a JSON object - the same-origin address
    (SIGNALS), the organisation, the token (null: none) - with each of _ESCAPES written as its escape, so no
    value can end the script or start a comment in it (SR-13). Read back by JSON.parse and by a browser as
    the same values."""
    text = json.dumps({"endpoint": SIGNALS, "tenantId": tenant_id, "token": token},
                      ensure_ascii=False)
    for char, escaped in _ESCAPES:
        text = text.replace(char, escaped)
    return text


def _html(template: str, settings: str | None = None) -> HTMLResponse:
    """A page with a new nonce in its tags and in its own headers; the settings put in after the nonce, so no
    value of theirs is ever read as a mark."""
    nonce = secrets.token_urlsafe(16)
    page = template.replace(NONCE_MARK, nonce)
    if settings is not None:
        page = page.replace(SETTINGS_MARK, settings)
    return HTMLResponse(page, headers={"Content-Security-Policy": policy(nonce),
                                       "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"})


def teaching() -> HTMLResponse:
    """"This was a phishing simulation" - every answer that records nothing, and the end of a visit."""
    return _html(TEACHING_PAGE)


def _signed_in(request: Request) -> bool:
    """Does the request carry a console session's or sign-in's cookie (any value, an empty one too)?"""
    return any(name in request.cookies for name in SESSION_COOKIES)


def _has_body(request: Request) -> bool:
    """Does the request bring a body (decision 3: the page's fields have no name, so its form posts none)? A
    Content-Length that is not 0, or any Transfer-Encoding (a chunked body) - the body itself never read
    (design call N3217)."""
    h = request.headers
    return bool(h.getlist("transfer-encoding")) or any(v.strip() != "0" for v in h.getlist("content-length"))


def _target(db: Session, request: Request) -> tuple[m.CampaignTarget, m.AttackVector] | None:
    """The running local run's person this request's rid names - with the run's vector - or None: no rid,
    more than one, one not of the beacon's shape, no match, or more than one match (TR-25). One query, from
    the runs: their targets are found by their campaign."""
    rids = request.query_params.getlist("rid")
    if len(rids) != 1 or not RID.fullmatch(rids[0]):
        return None
    t, c, r = m.CampaignTarget, m.Campaign, m.SimRun
    found = (db.query(t, c.attack_vector).select_from(r).join(c, c.id == r.campaign_id)
             .join(t, t.campaign_id == c.id)
             .filter(t.gophish_rid == rids[0], c.tenant_id == r.tenant_id, t.tenant_id == r.tenant_id,
                     local_run_recording())
             .limit(2).all())
    return (found[0][0], found[0][1]) if len(found) == 1 else None


def _audit(db: Session, target: m.CampaignTarget, event: str) -> None:
    """An event the route stored, on the record (SR-10's rule: the house audits event writes, as the
    beacon's) - the run, the person, the event; never a rid."""
    db.add(m.AuditLog(tenant_id=target.tenant_id, actor=ACTOR, action="ingest_landing_event",
                      detail={"run": target.campaign_id, "employee": target.employee_id, "event": event}))


@router.get("/l", response_class=HTMLResponse)
def landing_page(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    """The page of a local run's link (R4): "clicked" recorded once, then our sign-in page with the beacon -
    or, for a link_only run, the teaching page at once; anything else the teaching page, nothing recorded."""
    found = None if _signed_in(request) else _target(db, request)
    if found is None:
        return teaching()
    target, vector = found
    now = _now()
    token = beacon.beacon_token(db, target.tenant_id) if vector == m.AttackVector.credential_harvest else None
    stored = record_landing_events(db, target, [{"type": "clicked"}], now, source="landing")
    if stored:
        _audit(db, target, "clicked")
    db.commit()
    if token is None or stored is None:         # link_only - or the run ended while this waited (N3575)
        return teaching()
    if token.unreadable is not None:
        beacon.note_unreadable(target.tenant_id, token.unreadable, now)
    return _html(LANDING_PAGE, settings_json(target.tenant_id, token.value))


@router.post("/l", response_class=HTMLResponse)
def landing_form(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    """The page's form sent (R4): "submitted" recorded once for a credential_harvest run's person - asked of
    record_landing_events as a kind stored once (it adds a "submitted" at every call otherwise - TR-01), so
    the check and the store are one step under the person's row lock (R-c-1) - and the teaching page. A
    request with a body, a session's cookie, or a rid that records nothing: the teaching page, nothing
    recorded; a link_only run has no form, and a post for it records nothing (N3218)."""
    found = None if _signed_in(request) or _has_body(request) else _target(db, request)
    if found is not None and found[1] == m.AttackVector.credential_harvest:
        target = found[0]
        if record_landing_events(db, target, [{"type": "submitted"}], _now(), source="landing",
                                 once=("submitted",)):
            _audit(db, target, "submitted")
        db.commit()
    return teaching()


@router.post(SIGNALS.removeprefix(router.prefix), status_code=202)
def landing_signals(request: Request, batch: beacon.BeaconBatch, tenant_id: str = Query(...),
                    db: Session = Depends(get_db)) -> dict:
    """What the page's script saw (N3740): the beacon's own function, with the beacon's own models - it takes,
    refuses, stores and answers what the public address does. A session's cookie, as for the page: the answer
    of a signal recorded, and nothing recorded (N3741)."""
    if _signed_in(request):
        return beacon.ACCEPTED
    return beacon.ingest_beacon(batch, tenant_id, db)
