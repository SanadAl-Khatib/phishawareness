"""
Outbound ticket integration. The portal only SENDS a structured JSON envelope
to a webhook the org configures (e.g. a Jira automation inbound webhook). What
happens to the ticket afterwards is entirely the org's business - we log the
attempt and the response, and stop there.

The webhook is somebody else's server and the sync waits for it, one sync at a
time: the whole call ends CALL_S after it began, whatever step it is at, and
only the beginning of the answer is read (_post).
"""
from __future__ import annotations

import logging
import socket
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

import httpcore
import httpx
from sqlalchemy import Text, type_coerce

from app import models as m
from app import pa_client as pa
from app.crypto import CryptoError, decrypt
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
# the ticketing system may have made the ticket: nobody knows, and the next hour's try would make another (the
# final review's critic-7). Its beginning is what the ticket log's list shows
MAYBE_SENT = "may have arrived, so it is not sent again - look in the ticketing system ({why})"
GATEWAY_TIMEOUT = 504        # a gateway in front of it gave up waiting: the system had the ticket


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


def origin(url: str | None) -> str | None:
    """The server an address names, as httpx will reach it: scheme, host and
    port ("https://tickets.example:8443", the scheme's own port left out) -
    the stored auth header is that server's (the final review's po-app-5).
    None for no address; one httpx cannot read is only itself."""
    if not url:
        return None
    try:
        parsed = httpx.URL(url.strip())
        host = parsed.raw_host.decode("ascii").lower()
    except (httpx.InvalidURL, UnicodeError, ValueError):
        return url
    host = f"[{host}]" if ":" in host else host
    own = parsed.port in (None, {"http": 80, "https": 443}.get(parsed.scheme))
    return f"{parsed.scheme}://{host}" + ("" if own else f":{parsed.port}")


def _cfg(db):
    """The webhook as a ticket needs it: its address and the header saved for it, read in ONE statement - the
    header as it is stored, decrypted where it goes out. The address's name is looked up in between, and a
    save that ended meanwhile sent the new address's header to the address before it (N4040)."""
    c = m.TicketConfig
    return (db.query(c.enabled, c.webhook_url, c.auth_header_name,
                     type_coerce(c.auth_header_value, Text).label("auth_header"))
            .filter(c.id == "singleton").first())


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _escalation_id(user) -> str:
    """The same for every try of one escalation - this person, elevated since
    then -, another the next time: a ticketing system that kept a ticket and
    still said it failed can tell the repeat by it."""
    since = user.elevated_since.isoformat() if user.elevated_since else "-"
    return str(uuid.uuid5(uuid.NAMESPACE_OID, f"in-person escalation {user.id} {since}"))


def build_inperson_payload(user, days: int, reason: str) -> dict:
    """A neutral, self-describing envelope. Maps cleanly onto a Jira issue
    (summary/description) or any other ticketing schema via field mapping."""
    return {
        "event": "inperson_awareness_required",
        "escalation_id": _escalation_id(user),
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


# --- the call: an end, and a size (the final review's po-app-3) ----------------------------
CALL_S = 15.0            # the whole call: the connection, TLS, the request, the answer
READ_S = 10.0            # one silence within it
ANSWER_BYTES = 4096      # of the answer, as sent: its first 300 characters are kept
_clock = time.monotonic


class _Left:
    """The time left of one call. httpx's timeout is each single operation's:
    a byte every few seconds starts it again, and a name's every address has
    the whole of it."""

    def __init__(self, seconds: float):
        self._end = _clock() + seconds

    def __call__(self, timeout: float | None, over: type[Exception]) -> float:
        """How long the next operation may take: `timeout`, or what is left
        when that is less; raises `over` once nothing is."""
        left = self._end - _clock()
        if left <= 0:
            raise over("the whole call took too long")
        return left if timeout is None else min(timeout, left)


class _Stream(httpcore.NetworkStream):
    """A connection whose every read, write and TLS handshake is held to the time left."""

    def __init__(self, stream: httpcore.NetworkStream, left: _Left):
        self._stream, self._left = stream, left

    def read(self, max_bytes, timeout=None):
        return self._stream.read(max_bytes, self._left(timeout, httpcore.ReadTimeout))

    def write(self, buffer, timeout=None):
        self._stream.write(buffer, self._left(timeout, httpcore.WriteTimeout))

    def close(self):
        self._stream.close()

    def start_tls(self, ssl_context, server_hostname=None, timeout=None):
        return _Stream(self._stream.start_tls(ssl_context, server_hostname,
                                              self._left(timeout, httpcore.ConnectTimeout)), self._left)

    def get_extra_info(self, info):
        return self._stream.get_extra_info(info)


class _Backend(httpcore.NetworkBackend):
    """httpcore's own connections, held to the time left - the addresses of a
    name tried one after the other out of the same time."""

    def __init__(self, left: _Left, real: httpcore.NetworkBackend | None = None):
        self._left, self._real = left, real or httpcore.SyncBackend()

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        try:
            found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise httpcore.ConnectError(str(exc)) from exc
        failed: Exception = httpcore.ConnectError("the name has no address")
        for address in dict.fromkeys(entry[4][0] for entry in found):
            try:
                return _Stream(self._real.connect_tcp(
                    address, port, timeout=self._left(timeout, httpcore.ConnectTimeout),
                    local_address=local_address, socket_options=socket_options), self._left)
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as exc:
                failed = exc
        raise failed


class _Transport(httpx.HTTPTransport):
    """httpx's own transport - the host is the one check_webhook_url judged,
    the certificate checked as always - over connections with an end. Its
    constructor takes no network backend, so the pool is made here."""

    def __init__(self, seconds: float):
        checked = httpx.create_ssl_context(trust_env=False)      # reads the CA list: before the time starts
        self._pool = httpcore.ConnectionPool(ssl_context=checked, network_backend=_Backend(_Left(seconds)))


@dataclass(frozen=True)
class Answer:
    status_code: int
    text: str


def _post(url: str, *, json: dict, headers: dict) -> Answer:
    """POST the ticket: the answer's status and the beginning of its text.
    Raises httpx's errors when no status came. No redirects, and no proxy from
    the environment: a proxy would resolve names check_webhook_url could not
    see."""
    with httpx.Client(transport=_Transport(CALL_S), timeout=READ_S, follow_redirects=False,
                      trust_env=False) as client:
        with client.stream("POST", url, json=json,
                           headers={"Accept-Encoding": "identity", **headers}) as answer:
            return Answer(answer.status_code, _beginning(answer))


def _beginning(answer: httpx.Response) -> str:
    """The first ANSWER_BYTES of the answer as they were sent, as text. The
    status line has said what became of the ticket: a body that is slow or cut
    short changes nothing about it. Never unpacked - a few KB can hold any
    size."""
    raw = b""
    try:
        for part in answer.iter_raw():
            raw += part
            if len(raw) >= ANSWER_BYTES:
                break
    except httpx.HTTPError as exc:
        log.info("ticket: the webhook's answer (HTTP %s) broke off: %s", answer.status_code,
                 type(exc).__name__)
    if answer.headers.get("content-encoding", "identity").strip().lower() not in ("", "identity"):
        return "(a compressed answer - not read)"
    try:
        return raw[:ANSWER_BYTES].decode(answer.charset_encoding or "utf-8", "replace")
    except LookupError:                      # a character set Python does not know
        return raw[:ANSWER_BYTES].decode("utf-8", "replace")


def _send(db, payload: dict, event: str, user=None) -> dict:
    """Send one ticket and keep its row. {"ok", "status_code", "response"};
    `disabled`: ticketing is off; `maybe_sent`: the request had gone out whole
    when the call stopped - no answer in time, a cut or broken one, a gateway
    that gave up waiting - so the ticket may be there: never "ok", never to be
    sent again by itself."""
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
        if cfg.auth_header_name and cfg.auth_header:
            headers[cfg.auth_header_name] = decrypt(cfg.auth_header)
    except CryptoError:
        row.ok = False
        row.response_snippet = HEADER_UNREADABLE
        _write(db, row, event)
        return {"ok": False, "reason": row.response_snippet}
    maybe = False
    try:
        r = _post(cfg.webhook_url, json=payload, headers=headers)
        row.status_code = r.status_code
        row.ok = 200 <= r.status_code < 300
        row.response_snippet = (r.text or "")[:300]
        maybe = r.status_code == GATEWAY_TIMEOUT
        why = f"HTTP {r.status_code}"
    except Exception as e:
        row.ok = False
        why = pa.failure_text(e)                                  # never the header's value
        row.response_snippet = f"error: {why}"[:300]
        maybe = pa.went_out(e)
    if maybe:
        row.response_snippet = MAYBE_SENT.format(why=why)[:300]
    _write(db, row, event)
    return {"ok": row.ok, "status_code": row.status_code,
            "response": row.response_snippet, **({"maybe_sent": True} if maybe else {})}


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
