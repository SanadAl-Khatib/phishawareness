"""
Client for the PhishAwareness REST API (the /portal surface). Authenticates
with a per-tenant SERVICE TOKEN (header X-Portal-Token) instead of holding
a human operator/admin login - see routes_portal.py on the PhishAwareness
side for the matching require_portal_token dependency. This is the ONLY
channel between the two services for automation; login_verify() below is a
separate, unrelated concern (see its own docstring).
"""
from __future__ import annotations

import ipaddress
import logging
import re
from datetime import date, datetime

import httpx
from sqlalchemy import Text, type_coerce

from app import models as m
from app.accounts import devices
from app.config import settings
from app.crypto import CryptoError, decrypt
from app.logging_config import one_line
from app.timeutil import as_utc

log = logging.getLogger(__name__)


class PAError(Exception):
    """PhishAwareness refused or could not be asked. `kind` says which (review
    SF-2 - a missing token, a wrong tenant and a bad token were all logged as
    "unreachable"): "not_configured" (no service token or tenant id),
    "network" (no answer), "http" (an error status: `status`, the server's
    "detail" and - when it gave one - its "code", which names a refusal for a
    machine) or "answer" (a 2xx answer that is not what was asked for).
    Without a kind: "http" when there is a status, else "network".
    `sent`, for a "network" failure: the request had gone out whole when it
    failed - a read timed out, the connection was cut before the answer -
    so PhishAwareness may have done what was asked (may_have_been_done)."""

    KINDS = ("not_configured", "network", "http", "answer")

    def __init__(self, message: str, *, status: int | None = None, detail=None,
                 kind: str | None = None, code=None, sent: bool = False):
        super().__init__(message)
        self.status = status
        self.detail = detail
        self.code = code
        self.sent = sent
        self.kind = kind or ("http" if status is not None else "network")
        if self.kind not in self.KINDS:
            raise ValueError(f"unknown PAError kind {kind!r}")


def describe(exc: PAError) -> str:
    """One line for a log: the kind of failure, with PhishAwareness's status
    and "detail" when it answered - printable characters only, at most 200
    (the detail is the server's text). Never the address that was asked about:
    it travels as a query parameter, which no message contains."""
    if exc.kind == "not_configured":
        text = f"not configured: {exc.detail or 'no service token or tenant id'}"
    elif exc.kind == "network":
        text = f"no answer: {exc.detail or exc}"
    elif exc.kind == "answer":
        text = f"unusable answer: {exc.detail or exc}"
    else:
        text = f"HTTP {exc.status}" + (f": {exc.detail}" if exc.detail else "")
    return one_line(text)


def failure_text(exc: Exception) -> str:
    """What stopped a call before its answer, for a message, a log line or
    the ticket log: its name and - for a failure of the network or of the
    answer only - its text. A request that could not be built is named by
    its kind alone: h11's refusal names the whole header value - the service
    token, the ticketing header - with the character it refuses written as an
    escape, so no search for the secret finds it there (the final review's
    po-app-4); an address or a body may hold one too."""
    kind = type(exc).__name__
    if isinstance(exc, (httpx.LocalProtocolError, UnicodeError)):
        return f"{kind}: a header's name or value holds a character that cannot be sent - type it again"
    return f"{kind}: {exc}" if isinstance(exc, httpx.HTTPError) else kind


def not_on_roster(exc: PAError) -> bool:
    """PhishAwareness answered that the address is on no roster record - not
    a missing tenant or token (also 404s), not an outage."""
    return exc.status == 404 and exc.detail == "employee not found"


def may_have_been_done(exc: PAError) -> bool:
    """May PhishAwareness have done what the failed call asked? Yes when the
    request reached it whole and no usable answer came back: it went out and
    the answer was lost (a "network" failure, `sent`), a server failed with a
    5xx - PhishAwareness's own after it acted (its floor write stores the
    floor before it recomputes: a failure there answers 500), or a gateway's
    in front of it while it worked on or after it broke off -, or a 2xx came
    that is not its answer (kind "answer": from PhishAwareness, it was done).
    No when nothing reached it - not configured, no connection, a request
    cut short - or it refused before acting (a 4xx: the token, the record,
    the value). The Python review's S2."""
    if exc.kind == "network":
        return exc.sent
    if exc.kind == "http":
        return exc.status is not None and exc.status >= 500
    return exc.kind == "answer"


class PAUnavailable(PAError):
    """PhishAwareness could not be reached, or answered with something
    unusable. The message is deliberately generic: login_verify()'s caller is
    the unauthenticated admin login, which must not echo internal detail."""


class PASetUpFirst(PAError):
    """PhishAwareness knows the account and its password, but two-step
    sign-in is not set up for it yet - that is done in the console (Phase
    6b). Only a right password is told so."""


class PANotForThePortal(PAError):
    """PhishAwareness knows the account and its password, but this portal
    could never admit it - said before the code was looked at, so none was
    spent and no session started (review FX21). `why`: "role" (not an
    administrator or operator) or "other_organisation"."""

    REASONS = ("role", "other_organisation")

    def __init__(self, why: str):
        super().__init__("this account cannot sign in to this portal", status=403)
        self.why = why


class PATwoStepUnreadable(PAError):
    """PhishAwareness knows the account and its password, but cannot read its
    authenticator's key (N3760): no code was checked, none counted, no
    session started. `detail`: its sentence, passed on as it came; None when
    it gave none."""

    def __init__(self, detail: str | None):
        super().__init__("the account's two-step sign-in cannot be read", status=403, detail=detail,
                         code="two_step_unreadable")


class PANeedsApproval(PAError):
    """PhishAwareness knows the account, its password and its code, but the
    sign-in came from outside the organisation's trusted countries under
    Block (Phase 7b, N190): it started no session, the code is used, the
    administrators were told. `detail`: its sentence, passed on as it came
    (it names no country - N324); None when it gave none (N405).
    `recovery_used`: the code it used up was a recovery code - its answer
    said so with the boolean true, nothing else counts (C1, N645); an older
    PhishAwareness never says it."""

    def __init__(self, detail: str | None, *, recovery_used: bool = False):
        super().__init__("the sign-in needs an administrator's approval", status=403, detail=detail,
                         code="needs_approval")
        self.recovery_used = recovery_used


class PASessionEnded(PAError):
    """PhishAwareness says the administrator's portal session there has
    ended: `code` says why (its 401's code), `where` the newer sign-in."""

    def __init__(self, code: str, where: dict | None = None):
        super().__init__("the PhishAwareness session has ended", status=401, kind="http")
        self.code = code
        self.where = where


# an administrator reads it (Test connection, a sync's log line): what is wrong, and both ways out
TOKEN_UNREADABLE = ("the stored service token cannot be read (PORTAL_ENCRYPTION_KEY may have changed "
                    "since it was saved) - type it again in Settings, or put the old key back")


class PAConn:
    """`unreadable`: a service token is stored and this server cannot decrypt
    it (another PORTAL_ENCRYPTION_KEY) - the connection has none, and says why
    (_req): it is not "none set" (the final review's po-auth-3)."""

    def __init__(self, base_url, tenant_id, token, verify_tls=True, *, unreadable=False):
        self.base_url = (base_url or "").rstrip("/")
        self.tenant_id = tenant_id or ""
        self.token = "" if unreadable else token or ""
        self.verify_tls = verify_tls
        self.unreadable = unreadable

    @property
    def portal_base(self) -> str:
        return f"/api/v1/tenants/{self.tenant_id}/portal"


def connection(base_url, tenant_id, token, *, unreadable: bool = False) -> PAConn:
    """The PA connection these stored values make: each one unset falls back
    to its config.py boot value - but a stored token that is `unreadable`
    never to PA_SERVICE_TOKEN: another token would be used without a word."""
    base = base_url or settings.PA_BASE_URL
    tid = tenant_id or settings.PA_TENANT_ID
    token = token or settings.PA_SERVICE_TOKEN
    # a secret mounted from a file usually ends with a newline (re-review RR2)
    return PAConn(base, (tid or "").strip(), (token or "").strip(), settings.PA_VERIFY_TLS,
                  unreadable=unreadable)


def resolve_conn(db, *, strict: bool = False) -> PAConn:
    """Effective PA connection: DB Setting overrides config.py boot values.
    A stored service token this server cannot decrypt makes one without a
    token, marked `unreadable`: an administrator's sign-in, each check of
    their session and Settings need no token, and they are how a new one is
    typed. `strict`: raises the CryptoError instead - the upkeep job, whose
    log lines say so in words of their own. The address and the token are
    read in ONE statement: by two, a save that ended between them sent the
    new address's token to the address before it (N4040)."""
    c = m.Setting
    s = db.query(c.pa_base_url, c.pa_tenant_id, type_coerce(c.pa_service_token, Text).label("stored")) \
        .filter(c.id == "singleton").first()
    if s is None:
        return connection(None, None, None)
    try:
        token = decrypt(s.stored)            # decrypted here, nowhere else
    except CryptoError:
        if strict:
            raise
        return connection(s.pa_base_url, s.pa_tenant_id, None, unreadable=True)
    return connection(s.pa_base_url, s.pa_tenant_id, token)


def forwarded_client(service: PAConn | None, client_ip: str | None,
                     user_agent: str | None, device: str | None = None) -> dict:
    """The headers that tell /auth/verify where the ADMIN signs in from - the
    portal server's own address and browser say nothing about them (backend
    review S5): their address and User-Agent, proved by this portal's service
    token and organisation - and their browser's device cookie (Phase 7a,
    N5): its value, "" when the browser has none of ours (PhishAwareness then
    makes one). None without a token, an organisation or a real IP address
    (the backend would not believe them anyway)."""
    if service is None or not (service.token and service.tenant_id):
        return {}
    try:
        ip = str(ipaddress.ip_address((client_ip or "").strip()))
    except ValueError:
        return {}
    # header values as bytes: the browser's User-Agent may hold any byte; the
    # cut may end in a space, which h11 refuses to send (review PY-L2)
    return {"X-Portal-Token": service.token.encode("utf-8"),
            "X-Portal-Tenant": service.tenant_id.encode("utf-8"),
            "X-Portal-Client-IP": ip,
            "X-Portal-Client-UA": (user_agent or "")[:512].strip().encode("latin-1", "replace"),
            # only a value in the strict format goes: plain ASCII, nothing else rides along
            "X-Portal-Client-Device": devices.well_formed(device) or ""}


def login_verify(base_url: str, email: str, password: str, verify_tls=True, *,
                 client_ip: str | None = None, user_agent: str | None = None,
                 service: PAConn | None = None, code: str = "", device: str | None = None) -> dict:
    """Verify a human admin's PhishAwareness credentials (delegated login).
    This is unrelated to the service token above: it's a check against
    PhishAwareness's /auth/verify, used only to authenticate an admin into
    the PORTAL's admin UI. /auth/verify (Phase 6a-1) checks the password
    exactly as the console's sign-in does but starts a PORTAL ADMIN session
    there - never a console one, which (newest sign-in wins) would sign the
    admin out of the console. The answer carries that session's token
    (`session_token`) and the account's id (`user_id`) for the portal's own
    admin session (Phase 6a-2) - an answer without them is unusable. The
    password is never persisted. With `service` (this portal's connection),
    the admin's own address and browser go along (forwarded_client) - and
    `device`, their browser's device cookie (Phase 7a): the answer's
    `device` is the one to set (null: none was looked at).
    `code` is what the admin typed as their second step - the authenticator
    app's code or a recovery code (Phase 6b): PhishAwareness checks it with
    the password, in this one call; the portal never judges a code.

    `base_url` must come from server-side configuration, never from the
    request (audit C1). Failures are logged here in full and raised with
    generic messages (audit M10): the caller is anonymous, and echoing the
    address or the connection error would turn the login into a network
    probe. Raises PAError for a rejected sign-in (whichever of the three was
    wrong), PASetUpFirst when the account has no two-step sign-in yet,
    PANeedsApproval when Block stopped it (Phase 7b - all three were right),
    PATwoStepUnreadable when its authenticator's key cannot be read there,
    PAUnavailable otherwise."""
    url = f"{base_url.rstrip('/')}/api/v1/auth/verify"
    try:
        r = httpx.post(url, data={"username": email, "password": password, "code": code},
                       headers=forwarded_client(service, client_ip, user_agent, device),
                       timeout=10.0, verify=verify_tls)
    except (httpx.HTTPError, httpx.InvalidURL) as e:
        # its headers carry the service token: its name only when it could not be built (failure_text)
        log.warning("admin login: PhishAwareness unreachable at %s: %s", url, failure_text(e))
        raise PAUnavailable("PhishAwareness is unavailable") from None
    if r.status_code == 403 and _says(r, "set_up_first"):
        raise PASetUpFirst("two-step sign-in is not set up")
    if r.status_code == 403 and _says(r, "not_for_the_portal") \
            and r.json().get("why") in PANotForThePortal.REASONS:
        raise PANotForThePortal(r.json()["why"])
    if r.status_code == 403 and _says(r, "needs_approval"):
        stopped = r.json()
        raise PANeedsApproval(_sentence(stopped), recovery_used=stopped.get("recovery_used") is True)
    if r.status_code == 403 and _says(r, "two_step_unreadable"):
        raise PATwoStepUnreadable(_sentence(r.json()))
    if r.status_code in (400, 401, 403, 422):
        raise PAError("incorrect email, password or code")
    if r.status_code != 200:
        log.warning("admin login: PhishAwareness at %s answered HTTP %s",
                    url, r.status_code)
        raise PAUnavailable("PhishAwareness is unavailable")
    try:
        info = r.json()
    except ValueError as e:
        log.warning("admin login: non-JSON reply from %s", url)
        raise PAUnavailable("PhishAwareness is unavailable") from e
    if not (isinstance(info, dict) and isinstance(info.get("role"), str)
            and _filled(info.get("session_token")) and _filled(info.get("user_id"))):
        log.warning("admin login: unexpected reply shape from %s", url)
        raise PAUnavailable("PhishAwareness is unavailable")
    return info


def _says(r, code: str) -> bool:
    """Does this refusal's JSON body carry `code`?"""
    try:
        body = r.json()
    except ValueError:
        return False
    return isinstance(body, dict) and body.get("code") == code


def _sentence(body: dict) -> str | None:
    """A refusal's own sentence; None when it holds no words."""
    detail = body.get("detail")
    return detail if isinstance(detail, str) and detail.strip() else None


def _filled(value) -> bool:
    return isinstance(value, str) and bool(value)


# an admin request waits for this answer: a PhishAwareness that does not
# answer must not hold it (and a server worker) for long (review CR-M3)
SESSION_CHECK_TIMEOUT = 3.0


def portal_session(base_url: str, token: str, verify_tls=True) -> dict:
    """Ask PhishAwareness whether the admin's portal session there (started
    by /auth/verify) still stands: GET /api/v1/auth/portal-session with that
    session's own token. Its answer (role, tenant_id, email, user_id) is who
    the admin is now. Raises PASessionEnded(code, where) when it has ended,
    PAUnavailable when PhishAwareness cannot say (no answer, busy, not
    JSON). The token is never logged."""
    url = f"{base_url.rstrip('/')}/api/v1/auth/portal-session"
    try:
        r = httpx.get(url, headers={"Authorization": f"Bearer {token}"},
                      timeout=SESSION_CHECK_TIMEOUT, verify=verify_tls)
    except (httpx.HTTPError, httpx.InvalidURL) as e:
        log.warning("admin session check: PhishAwareness unreachable at %s: %s", url,
                    type(e).__name__)
        raise PAUnavailable("PhishAwareness is unavailable") from None
    try:
        body = r.json()
    except ValueError:
        body = None
    if r.status_code == 401:
        body = body if isinstance(body, dict) else {}
        code = body.get("code") if isinstance(body.get("code"), str) else "signed_out"
        where = body.get("where") if isinstance(body.get("where"), dict) else None
        raise PASessionEnded(code, where)
    if r.status_code != 200 or not (isinstance(body, dict) and isinstance(body.get("role"), str)):
        log.warning("admin session check: PhishAwareness at %s answered HTTP %s%s", url,
                    r.status_code, "" if r.status_code != 200 else " without an answer")
        raise PAUnavailable("PhishAwareness is unavailable")
    return body


_unreadable_said = False         # the log has said once that a report's time could not be read


def reported_at(answer: dict, heard: datetime) -> datetime | None:
    """When the administrator last said "This wasn't me" at PhishAwareness,
    by THIS portal's clock (Phase 7a, N129): the answer of the sign-in
    (login_verify) and of each check (portal_session) carries `reported_at`
    and PhishAwareness's own `now`; `heard` is when it came - the time is
    moved by the difference, as two servers' clocks may differ. The networks
    of the admin's portal sign-ins made before it are new again (N19, N121).
    None: never said (null), a PhishAwareness from before it (no such field),
    or an answer whose times cannot be read - then nothing is set aside, and
    the log says so once: never a failed request over it."""
    global _unreadable_said
    said, now = answer.get("reported_at"), answer.get("now")
    if said is None:
        return None
    try:
        return as_utc(datetime.fromisoformat(said)) + (heard - as_utc(datetime.fromisoformat(now)))
    except (TypeError, ValueError, OverflowError):
        if not _unreadable_said:
            _unreadable_said = True
            log.warning("PhishAwareness's answer gives an unreadable time for an administrator's "
                        "\"This wasn't me\" (reported_at %.40r, now %.40r): no earlier sign-in's "
                        "network is set aside (said once)", said, now)
        return None


def allowed(answer: dict) -> list[dict]:
    """The administrator's active allowances as a check answered them
    (Phase 7b, N342 - "Allow until" at PhishAwareness): each {"scope":
    "listed" | "any", "countries": codes (listed) or None, "until": an ISO
    time}. An entry of another shape is left out - a broken answer never
    lets anyone through; none at all (an older PhishAwareness) is none."""
    found = answer.get("allowed")
    kept = []
    for a in found if isinstance(found, list) else ():
        if not isinstance(a, dict) or a.get("scope") not in ("listed", "any"):
            continue
        codes = a.get("countries")
        if a["scope"] == "listed" and not (isinstance(codes, list) and codes and all(
                isinstance(c, str) and (_CODE.match(c) or c == "unknown") for c in codes)):
            continue
        try:
            as_utc(datetime.fromisoformat(a.get("until")))
        except (TypeError, ValueError):
            continue
        kept.append({"scope": a["scope"], "countries": codes if a["scope"] == "listed" else None,
                     "until": a["until"]})
    return kept


def _answered(r, what: str, done: tuple[str, ...]) -> None:
    """A 200 that tells PhishAwareness something its administrators must
    hear of is done only when it is PhishAwareness's own answer (FX114 - the
    re-review's RQB-2, N634): its `status` is one of `done`. Anything else -
    no JSON, another shape - may come from something in front of it (a
    proxy's page, a wrong address): not told - PAUnavailable (kind "answer"),
    so the caller retries or refuses as when PhishAwareness does not answer."""
    try:
        said = r.json()
    except ValueError:
        said = None
    if not (isinstance(said, dict) and said.get("status") in done):
        raise PAUnavailable(f"{what}: not PhishAwareness's answer", status=r.status_code,
                            detail=f"{what}: not PhishAwareness's answer", kind="answer")


def portal_outside(base_url: str, token: str, verify_tls=True, *, network: str, browser: str | None,
                   country: str, second: str | None) -> None:
    """Tell PhishAwareness that its administrator's running session was used
    from a network outside the organisation's trusted countries (Phase 7b,
    N193): POST /api/v1/auth/portal-session/outside with that session's own
    token - the network and browser as the portal names them, where the
    network is (`country` the files', `second` the lookup's, when it placed
    it). PhishAwareness puts it on record and tells. Raises PASessionEnded
    (the session there has ended), PAUnavailable (not told - also for a 200
    that is not its answer, FX114). The token is never logged."""
    url = f"{base_url.rstrip('/')}/api/v1/auth/portal-session/outside"
    body = {"network": network, "browser": browser, "country": country}
    if second is not None:
        body["second"] = second
    try:
        r = httpx.post(url, json=body, headers={"Authorization": f"Bearer {token}"},
                       timeout=SESSION_CHECK_TIMEOUT, verify=verify_tls)
    except (httpx.HTTPError, httpx.InvalidURL) as e:
        raise PAUnavailable(f"no answer ({type(e).__name__})") from None
    if r.status_code == 401:
        try:
            ended = r.json()
        except ValueError:
            ended = None
        ended = ended if isinstance(ended, dict) else {}
        raise PASessionEnded(ended.get("code") if isinstance(ended.get("code"), str) else "signed_out",
                             ended.get("where") if isinstance(ended.get("where"), dict) else None)
    if r.status_code != 200:
        raise PAUnavailable(f"HTTP {r.status_code}", status=r.status_code)
    _answered(r, "portal-session/outside", ("ok",))


DAY_FULL = "day_full"            # PhishAwareness's 429 code: its day of wider allowances is full (FX1)
NOT_SENT = "not_sent"            # its 503 code: none of the administrators could be emailed (FX34)
_REFUSED = (403, 404, 422)       # its own refusals of the call (FX34): an answer, not a missing one


def portal_allowed(base_url: str, token: str, verify_tls=True, *, organisation: str, employee: str,
                   scope: str, countries: list[str] | None, until: date, stopped_from: list[str],
                   again: bool = False) -> None:
    """Tell PhishAwareness that its administrator gave an employee an "Allow
    until" WIDER than the stopped sign-in it was given on (Phase 7b, N213,
    N374) - "any", or a list with a country the entry did not have: POST
    /api/v1/auth/portal-session/allowed with that admin's own session token
    (the giver is that session's account there). PhishAwareness tells the
    organisation's other administrators - the portal does not know them
    (N83). `organisation`: the one this portal serves; `until`: the
    organisation's last day of it. Told, or told of exactly this within the
    hour (`throttled`): returns. Raises PASessionEnded (the session there
    has ended), PAError with the code DAY_FULL (the organisation's
    administrators were told of as many wider allowances in the last 24
    hours as PhishAwareness tells in a day - FX1, N422: not told), PAError
    with the code NOT_SENT (none of them could be emailed - FX34: not told),
    a PAError of its own refusal (403, 404, 422 - FX34), PAUnavailable (no
    answer: not told - also a 200 that is not its answer, FX114). The token
    is never logged."""
    url = f"{base_url.rstrip('/')}/api/v1/auth/portal-session/allowed"
    body = {"organisation": organisation, "employee": employee, "scope": scope, "countries": countries,
            "until": until.isoformat(), "stopped_from": list(stopped_from),
            "again": again}            # taken away here since it was told: told again (FX80, N509)
    try:
        r = httpx.post(url, json=body, headers={"Authorization": f"Bearer {token}"},
                       timeout=SESSION_CHECK_TIMEOUT, verify=verify_tls)
    except (httpx.HTTPError, httpx.InvalidURL) as e:
        raise PAUnavailable(f"no answer ({type(e).__name__})") from None
    if r.status_code == 401:
        try:
            ended = r.json()
        except ValueError:
            ended = None
        ended = ended if isinstance(ended, dict) else {}
        raise PASessionEnded(ended.get("code") if isinstance(ended.get("code"), str) else "signed_out",
                             ended.get("where") if isinstance(ended.get("where"), dict) else None)
    if r.status_code == 429:
        try:
            said = r.json()
        except ValueError:
            said = None
        if isinstance(said, dict) and said.get("code") == DAY_FULL:
            raise PAError("PhishAwareness tells no more wider allowances today", status=429, code=DAY_FULL)
    if r.status_code == 503 or r.status_code in _REFUSED:
        try:
            said = r.json()
        except ValueError:
            said = None
        said = said if isinstance(said, dict) else {}
        if r.status_code in _REFUSED or said.get("code") == NOT_SENT:
            raise PAError(f"HTTP {r.status_code}", status=r.status_code, detail=said.get("detail"),
                          code=said.get("code"))
    if r.status_code != 200:
        raise PAUnavailable(f"HTTP {r.status_code}", status=r.status_code)
    _answered(r, "portal-session/allowed", ("ok", "throttled"))


def portal_logout(base_url: str, token: str, verify_tls=True, *, why: str | None = None,
                  browser: str | None = None, network: str | None = None) -> None:
    """Tell PhishAwareness the admin signed out of the portal (or was not
    let in): POST /api/v1/auth/portal-session/logout with that session's
    token. `why` (Phase 7a, N6 (i)): the portal ended the session itself -
    "different_browser" - with the browser and network it saw; then
    PhishAwareness tells the admin and their administrators. Raises
    PAUnavailable when it could not be told - also for a 200 that is not its
    answer (FX114) - the caller logs it; that session then ends on its own
    (idle, at most 30 minutes)."""
    url = f"{base_url.rstrip('/')}/api/v1/auth/portal-session/logout"
    reason = {"json": {"why": why, "browser": browser, "network": network}} if why else {}
    try:
        r = httpx.post(url, headers={"Authorization": f"Bearer {token}"}, timeout=10.0,
                       verify=verify_tls, **reason)
    except (httpx.HTTPError, httpx.InvalidURL) as e:
        raise PAUnavailable(f"no answer ({type(e).__name__})") from None
    if r.status_code != 200:
        # its status, so the log says "HTTP 500" - not "no answer" (review CR-L4)
        raise PAUnavailable(f"HTTP {r.status_code}", status=r.status_code)
    _answered(r, "portal-session/logout", ("logged_out",))


class PAStepRefused(PAError):
    """PhishAwareness refused an administrator's own code (6c step-up): 403
    `code` "wrong_code", or 429 "locked" - `retry_after` (seconds, as text)
    and `until`. Passed on to the admin as it came."""

    def __init__(self, status: int, code: str, detail: str, *, retry_after: str | None = None,
                 until: str | None = None):
        super().__init__("the code was refused", status=status, detail=detail)
        self.code = code
        self.retry_after = retry_after
        self.until = until


STEP_UP_TIMEOUT = 10.0


def portal_step_up(base_url: str, token: str, code: str, employee: str | None,
                   verify_tls=True, *, at: str = "reset_two_step") -> None:
    """Ask PhishAwareness whether `code` is the administrator's own, now -
    before the admin changes an employee's two-step sign-in (6c: a reset) or
    this portal's PhishAwareness connection (`at="connection"`, P10):
    POST /api/v1/auth/portal-session/step-up with that admin's portal session
    token. It is checked there, on the admin's account (the portal has no
    copy of an admin's key), and used up. Raises PAStepRefused (403 / 429,
    as it came), PASessionEnded (the session there has ended), PAUnavailable
    (no usable answer). Neither the token nor the code is logged."""
    url = f"{base_url.rstrip('/')}/api/v1/auth/portal-session/step-up"
    try:
        r = httpx.post(url, json={"code": code, "at": at, "employee": employee},
                       headers={"Authorization": f"Bearer {token}"}, timeout=STEP_UP_TIMEOUT,
                       verify=verify_tls)
    except (httpx.HTTPError, httpx.InvalidURL) as e:
        log.warning("admin step-up: PhishAwareness unreachable at %s: %s", url, type(e).__name__)
        raise PAUnavailable("PhishAwareness is unavailable") from None
    try:
        body = r.json()
    except ValueError:
        body = None
    if r.status_code == 401:
        body = body if isinstance(body, dict) else {}
        raise PASessionEnded(body.get("code") if isinstance(body.get("code"), str) else "signed_out",
                             body.get("where") if isinstance(body.get("where"), dict) else None)
    if r.status_code in (403, 429) and isinstance(body, dict) and isinstance(body.get("code"), str):
        until = body.get("until") if isinstance(body.get("until"), str) else None
        raise PAStepRefused(r.status_code, body["code"], str(body.get("detail") or ""),
                            retry_after=r.headers.get("Retry-After"), until=until)
    if r.status_code != 200 or not (isinstance(body, dict) and body.get("status") == "ok"):
        log.warning("admin step-up: PhishAwareness at %s answered HTTP %s", url, r.status_code)
        raise PAUnavailable("PhishAwareness is unavailable", status=r.status_code)


# httpx's failures before a request went out whole - no connection made, a
# request it could not send, a write cut short: PhishAwareness never had it
# all (it reads a request whole before its route runs), so it did nothing
_NOT_SENT = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout, httpx.ProxyError,
             httpx.UnsupportedProtocol, httpx.LocalProtocolError, httpx.WriteError,
             httpx.WriteTimeout)


def went_out(e: Exception) -> bool:
    """Had the request gone out whole when `e` stopped the call? An httpx
    failure after it was written - a read timed out, the connection was cut
    before the answer, the answer could not be read: yes. One before
    (_NOT_SENT), or a failure that is not httpx's own (the request was never
    made - a URL or a value it refused): no."""
    return isinstance(e, httpx.HTTPError) and not isinstance(e, _NOT_SENT)


def _req(conn: PAConn, method: str, path: str, *, timeout: float = 15.0, **kw):
    if conn.unreadable:
        raise PAError(f"PhishAwareness connection: {TOKEN_UNREADABLE}", kind="not_configured",
                      detail=TOKEN_UNREADABLE)
    if not (conn.token and conn.tenant_id):
        raise PAError("PhishAwareness connection is not configured "
                      "(missing service token or tenant id)", kind="not_configured")
    url = f"{conn.base_url}{path}"
    headers = kw.pop("headers", {})
    headers["X-Portal-Token"] = conn.token
    try:
        r = httpx.request(method, url, headers=headers,
                          timeout=timeout, verify=conn.verify_tls, **kw)
    except Exception as e:
        # the service token never reaches a message, a log line or a chained
        # traceback (re-review RR2, failure_text) - nor one that a peer echoed
        text = failure_text(e)
        for secret in {conn.token, conn.token.strip()} - {""}:
            text = text.replace(secret, "[service token]")
        raise PAError(f"{method} {path}: {text}", kind="network", detail=text,
                      sent=went_out(e)) from None
    if r.status_code >= 400:
        try:
            body = r.json()
        except Exception:        # not JSON: no detail to report
            body = None
        body = body if isinstance(body, dict) else {}       # nor when it is not an object
        raise PAError(f"{method} {path} -> {r.status_code}: {r.text[:200]}",
                      status=r.status_code, detail=body.get("detail"), kind="http", code=body.get("code"))
    if not r.content:
        return {}
    try:
        return r.json()
    except ValueError:   # a proxy / captive-portal page answering 200 (review SF-1)
        raise PAError(f"{method} {path} -> {r.status_code}: the answer is not JSON",
                      status=r.status_code, detail="the answer is not JSON",
                      kind="answer") from None


def _conn(db) -> PAConn:
    """`db` may also be an already resolved PAConn - so a caller can close
    its session before the network call (the sign-up worker does)."""
    return db if isinstance(db, PAConn) else resolve_conn(db)


def _record(answer, what: str) -> dict:
    """One employee record, or PAError - callers read it with .get(). A record
    names its employee and says plainly whether they are active: an empty 2xx
    body (a proxy, a wrong base URL) came back as {} and was read as an active
    person at 0 / Low (re-review RR1)."""
    if not (isinstance(answer, dict) and isinstance(answer.get("employee_id"), str)
            and answer["employee_id"] and isinstance(answer.get("active"), bool)):
        raise PAError(f"{what}: PhishAwareness did not answer with one record", status=200,
                      detail=f"{what}: not one record", kind="answer")
    return answer


# --- typed helpers over the PhishAwareness /portal endpoints -------------
LIST_TIMEOUT = 60.0          # the whole roster in one answer: about 8 s for 12,000 people


def list_signals(db) -> list[dict]:
    """Every ACTIVE person of the roster. Each names their record and their
    address, or the answer is none (PAError): the sync closes the accounts of
    people who are not in it."""
    conn = _conn(db)
    answer = _req(conn, "GET", f"{conn.portal_base}/employees", timeout=LIST_TIMEOUT)
    if not (isinstance(answer, list) and all(
            isinstance(one, dict) and _filled(one.get("employee_id")) and _filled(one.get("email"))
            for one in answer)):
        raise PAError("GET employees: PhishAwareness did not answer with the staff list", status=200,
                      detail="employees: not the staff list", kind="answer")
    return answer


def same_address(a: str, b: str) -> bool:
    """One address, as both apps keep them: without its case and the spaces around it."""
    return a.strip().lower() == b.strip().lower()


def get_by_email(db, email: str) -> dict:
    """The record of `email`. An answer that names another address is none (a
    proxy that handed out somebody else's): the sync closes an account, or
    gives it to another person, by what this says."""
    conn = _conn(db)
    record = _record(_req(conn, "GET", f"{conn.portal_base}/employees/by-email",
                          params={"email": email}), "by-email")
    named = record.get("email")
    if isinstance(named, str) and not same_address(named, email):
        raise PAError("by-email: PhishAwareness answered about another address", status=200,
                      detail="by-email: an answer about another address", kind="answer")
    return record


def set_risk_floor(db, pa_employee_id: str, value) -> dict:
    conn = _conn(db)
    return _record(_req(conn, "POST",
                        f"{conn.portal_base}/employees/{pa_employee_id}/risk-floor",
                        json={"value": value}), "risk-floor")


def set_inperson_flag(db, pa_employee_id: str, on: bool, reason=None) -> dict:
    conn = _conn(db)
    return _record(_req(conn, "POST",
                        f"{conn.portal_base}/employees/{pa_employee_id}/inperson-flag",
                        json={"on": on, "reason": reason}), "inperson-flag")


def test_connection(db) -> dict:
    conn = resolve_conn(db)
    out = {"base_url": conn.base_url, "tenant_id": conn.tenant_id,
           "token_set": bool(conn.token)}
    try:
        data = _req(conn, "GET", f"{conn.portal_base}/employees")
        if not isinstance(data, list):   # an empty or odd 2xx is no roster (final review #3)
            raise PAError("GET employees: PhishAwareness did not answer with a list",
                          status=200, detail="employees: not a list", kind="answer")
        out.update(ok=True, employees=len(data))
    except PAError as e:
        out.update(ok=False, error=str(e))
    return out


COUNTRY_MODES = ("off", "alert", "block")
MAX_COUNTRIES = 30                       # the setting holds 1 to 30 (the backend's MAX_COUNTRIES)
MAX_TIME_ZONE = 64
_CODE = re.compile(r"[A-Z]{2}\Z")


def sign_in_countries(db) -> dict:
    """The organisation's trusted countries as PhishAwareness has them saved
    (Phase 7b, N194, N340): GET .../portal/sign-in-countries with the service
    token. Returns {"mode", "countries", "time_zone", "second_source"} -
    checked first (N349): a mode of the three; Alert and Block with 1 to 30
    two-letter codes (none would put every network outside); a time zone's
    name, or none; the tick, true or false. PAError otherwise:
    "not_configured", "network", "http" (404: a PhishAwareness older than the
    setting, or no such organisation) or "answer" - not that shape: it is not
    taken."""
    conn = _conn(db)
    answer = _req(conn, "GET", f"{conn.portal_base}/sign-in-countries")
    ok = isinstance(answer, dict)
    mode, codes = (answer.get("mode"), answer.get("countries")) if ok else (None, None)
    zone, tick = (answer.get("time_zone"), answer.get("second_source")) if ok else (None, None)
    if not (mode in COUNTRY_MODES and isinstance(codes, list) and len(codes) <= MAX_COUNTRIES
            and all(isinstance(code, str) and _CODE.match(code) for code in codes)
            and (codes or mode == "off")
            and (zone is None or (isinstance(zone, str) and 0 < len(zone) <= MAX_TIME_ZONE))
            and isinstance(tick, bool)):
        raise PAError("GET sign-in-countries: PhishAwareness did not answer with the setting",
                      status=200, detail="sign-in-countries: not the setting", kind="answer")
    return {"mode": mode, "countries": list(codes), "time_zone": zone, "second_source": tick}


ALERT_DONE = ("sent", "throttled")
DAY_BUDGET = "day"          # a throttled alert's `why`: its kinds' day budget was spent - not told (FX2)


def security_alert(db, *, kind: str, email: str, browser: str | None, network: str | None,
                   at, country: str | None = None, second: str | None = None) -> tuple[str, str | None]:
    """Tell the organisation's administrators of a high-risk event on an
    employee's sign-in (Phase 7a, N12) - through PhishAwareness, which knows
    who they are and words the email: POST .../portal/security-alerts with
    the service token. `kind`: one of sign_in_watch.HIGH_RISK; `browser` and
    `network`: the portal's own words for them; `at`: when it happened.
    Returns PhishAwareness's "status" - "sent", or "throttled" (either way
    it is done with) - and, for "throttled", why when it said so: "hour"
    (told of within the hour) or DAY_BUDGET (Phase 7b, FX2, N423); PAError
    otherwise (422: no active employee with that address on the roster)."""
    conn = _conn(db)
    body = {"kind": kind, "email": email, "browser": browser, "network": network, "at": at.isoformat()}
    if country is not None:                  # the country kinds only (Phase 7b, N341): where the network is
        body["country"] = country
    if second is not None:
        body["second"] = second
    answer = _req(conn, "POST", f"{conn.portal_base}/security-alerts", json=body)
    status = answer.get("status") if isinstance(answer, dict) else None
    if status not in ALERT_DONE:
        raise PAError("POST security-alerts: PhishAwareness did not say sent or throttled",
                      status=200, detail="security-alerts: no status", kind="answer")
    why = answer.get("why") if status == "throttled" else None
    return status, why if isinstance(why, str) else None


SUMMARY_DONE = ("sent", "throttled")


def review_summary(db, *, entries: int, high: int, employees: int, no_country_data: bool,
                   not_asked: int, no_lookup_service: bool = False) -> str:
    """Give PhishAwareness the portal's daily summary for the organisation's
    administrators (Phase 7b, N200, N378): numbers and flags only - how many
    employee entries are new on the Activity page, how many of them are high
    risk, about how many employees; no country data here while the check is
    on; how often this portal's lookup service could not be asked yesterday;
    the lookup ticked while this portal has none (FX22 - sent only when true:
    an older PhishAwareness refuses a field it does not know).
    PhishAwareness knows who the administrators are (N83) and words the
    email: POST .../portal/review-summary with the service token. Returns
    "sent", or "throttled" (said today already - by another of this portal's
    processes); PAError otherwise (404: a PhishAwareness older than the
    summary, or no such organisation; 503: no administrator could be
    emailed)."""
    conn = _conn(db)
    body = {"entries": entries, "high": high, "employees": employees, "no_country_data": no_country_data,
            "not_asked": not_asked}
    if no_lookup_service:
        body["no_lookup_service"] = True
    answer = _req(conn, "POST", f"{conn.portal_base}/review-summary", json=body)
    status = answer.get("status") if isinstance(answer, dict) else None
    if status not in SUMMARY_DONE:
        raise PAError("POST review-summary: PhishAwareness did not say sent or throttled",
                      status=200, detail="review-summary: no status", kind="answer")
    return status
