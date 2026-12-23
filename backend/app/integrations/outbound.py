"""
Outbound calls to services an operator or tenant admin configures - GoPhish
and on-prem LDAP (audit H8, M3).

* Host allowlist: a tenant admin types these URLs, so without one the
  backend could be pointed at any host on the operator's network (cloud
  metadata, internal admin panels) - a server-side request forgery probe.
  Allowed: the server-wide GOPHISH_API_URL / LDAP_URI endpoints (their own
  port), hosts in INTEGRATION_HOST_ALLOWLIST (comma-separated names;
  ".example.com" or "*.example.com" adds its subdomains; "*" any PUBLIC
  host), and loopback - except for tenants of an install hosting several
  organisations, who must not scan the server's own ports. A zone or "*"
  never reaches link-local addresses such as cloud metadata unless that
  exact address is listed. (Names are checked when resolved here, not
  pinned for the connection itself: DNS rebinding remains a residual.)
* No redirects: urllib follows them and re-sends the Authorization header
  to whatever host the redirect names.
* TLS: verified by default except on loopback, where GoPhish's own
  self-signed admin certificate is the norm (M3).
* One organisation's slow or endless service never holds the others up
  (be-data-3): what a call needs is read first and the request's database
  connection given back (before_call, N3771); a whole answer has one deadline
  and one size (N3772); and ten calls of an organisation may be under way at
  once (a_place, N3863).
"""
from __future__ import annotations

import ipaddress
import socket
import ssl
import threading
import time
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from urllib.parse import urlsplit

from sqlalchemy import Text, inspect, select, type_coerce
from sqlalchemy.orm.exc import ObjectDeletedError

from app.config import settings
from app.countries import fetch
from app.crypto import CryptoError, decrypt
from app.db.base import give_back
from app.db.models import Tenant
from app.tenancy import is_only_tenant

# A whole answer, from its status line to its last byte - an LDAP server's from the bind to the last page -
# may take this long, and be this large (N3772). GoPhish answers for a campaign with every recipient and event
# of it, about 700 bytes a person: one of about 70,000 people fits (they are asked for one by one, N3861).
ANSWER_S = 60
ANSWER_BYTES = 50 * 1024 * 1024
_ERROR_BYTES = 64 * 1024        # the body of an error answer, read for its message alone

_SCHEMES = {"http", "https", "ldap", "ldaps"}


class HostNotAllowed(ValueError):
    pass


def host_of(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


_DEFAULT_PORTS = {"http": 80, "https": 443, "ldap": 389, "ldaps": 636}


def _entries() -> list[str]:
    """INTEGRATION_HOST_ALLOWLIST: host names, ".zone" (or "*.zone"), "*"."""
    entries = [e.strip().lower() for e in (settings.INTEGRATION_HOST_ALLOWLIST or "").split(",")]
    return [e[1:] if e.startswith("*.") else e for e in entries if e]


def _host_port(url: str) -> tuple[str, int | None]:
    try:
        parts = urlsplit(url)
        return (parts.hostname or "").lower(), parts.port or _DEFAULT_PORTS.get(parts.scheme.lower())
    except ValueError:
        return "", None


def origin(url: str | None) -> tuple[str, str, int | None]:
    """Where a URL leads: its scheme, host and port - what a saved secret was saved for (N3782)."""
    try:
        scheme = urlsplit(url or "").scheme.lower()
    except ValueError:
        scheme = ""
    return scheme, *_host_port(url or "")


def _configured() -> set[tuple[str, int | None]]:
    """The server's own GoPhish and LDAP endpoints - exact host AND port."""
    return {_host_port(u) for u in (settings.GOPHISH_API_URL, settings.LDAP_URI) if u}


def _addresses(host: str) -> set:
    """What a host name resolves to right now (empty if it doesn't)."""
    try:
        return {ipaddress.ip_address(ai[4][0].split("%")[0])
                for ai in socket.getaddrinfo(host, None)}
    except (OSError, ValueError):
        return set()


def _ip(host: str):
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        return None


def host_allowed(host: str, port: int | None = None, shared: bool = False) -> bool:
    """May an integration call reach host:port? `shared` = the URL was typed
    by a tenant of an install hosting several organisations."""
    if not host:
        return False
    entries = _entries()
    if host in entries:
        return True                               # listed exactly by the operator
    if (host, port) in _configured():
        return True
    if is_loopback(host):
        # the sole tenant's admin runs the server; on a shared install a
        # tenant must not scan its ports
        return not shared
    ip = _ip(host)
    for entry in entries:
        zone = entry.startswith(".") and (host.endswith(entry) or host == entry[1:])
        if entry != "*" and not zone:
            continue
        addrs = {ip} if ip else _addresses(host)
        # cloud metadata and other link-local addresses: only when listed
        # exactly, never through a zone the tenant might control
        if any(a.is_link_local or a.is_unspecified or a.is_multicast for a in addrs):
            return False
        if shared and any(a.is_loopback for a in addrs):
            return False                          # the server's own ports, by another name
        # "*" means any PUBLIC host; internal ones must be listed
        if entry == "*" and not all(a.is_global for a in addrs):
            return False
        return True
    return False


def check_url(url: str, tenant=None) -> str:
    """The URL unchanged if its scheme and host may be called, else
    HostNotAllowed. The host is the one the URL really connects to, so
    "https://allowed@elsewhere" is judged as "elsewhere". Pass the tenant
    that typed the URL, if any."""
    try:
        scheme = urlsplit(url).scheme.lower()
    except ValueError:
        scheme = ""
    host, port = _host_port(url)
    shared = tenant is not None and not is_only_tenant(tenant)
    if scheme not in _SCHEMES or not host_allowed(host, port, shared):
        raise HostNotAllowed(
            f"{host or url} is not on this installation's integration host allowlist "
            "(INTEGRATION_HOST_ALLOWLIST)")
    return url


def verify_tls_default(url: str) -> bool:
    """GoPhish TLS verification when no tenant override applies: the
    server-wide GOPHISH_VERIFY_TLS if set, otherwise on for every host but
    loopback."""
    if settings.GOPHISH_VERIFY_TLS is not None:
        return settings.GOPHISH_VERIFY_TLS
    return not is_loopback(host_of(url))


# --- before the call: what it needs, and the database connection back ---------------------------------------
_PLAIN = ("id", "gophish_base_url", "gophish_verify_tls", "entra_tenant_id", "entra_client_id", "ldap_uri",
          "ldap_bind_dn", "ldap_base_dn", "ldap_user_filter")


class Caller:
    """An organisation as a call to a service of its own needs it: plain values in place of its row, which
    would lead back to the request's session - and so to a database connection - in the middle of the call
    (tenancy.is_only_tenant asks in a short session of its own for this one). The secrets named are
    decrypted here. One this server cannot read says so where it is wanted, as the row's own column does
    (N3751); one that was not named is a fault of ours, never "none set"."""

    def __init__(self, stored, secrets: tuple[str, ...]):
        self._unreadable = {}
        for name in _PLAIN:
            setattr(self, name, getattr(stored, name))
        for name in secrets:
            try:
                setattr(self, name, decrypt(getattr(stored, name)))
            except CryptoError as unreadable:
                self._unreadable[name] = str(unreadable)

    def __getattr__(self, name):            # asked only for what is not set above
        if name in vars(self).get("_unreadable", ()):
            raise CryptoError(self._unreadable[name])
        raise RuntimeError(f"{name} of the organisation was not read before the call")


def _of_one_moment(db, tenant, secrets: tuple[str, ...]):
    """The organisation's addresses, and the `secrets` as they are stored, in ONE statement (N4040). The row
    was read before and a secret, a deferred column, by a statement of its own: a save that ended between the
    two sent the new address's key to the address before it. As text: one this server cannot read must not
    fail the others."""
    t = Tenant
    stored = db.execute(select(*(getattr(t, name) for name in _PLAIN),
                               *(type_coerce(getattr(t, name), Text).label(name) for name in secrets))
                        .where(t.id == tenant.id)).first()
    if stored is None:
        raise ObjectDeletedError(inspect(tenant))       # as a deferred column says it
    return stored


def before_call(db, tenant, *secrets: str) -> Caller:
    """What the organisation's calls need - its addresses and the `secrets` named, as they are at one moment -
    read, and the request's connection given back before anything outside is asked (base.give_back; N3771):
    held through the call, fifteen requests that waited on one organisation's slow GoPhish were the whole
    pool. Whatever the route decides on after the call it reads again. The calls of this request count as the
    organisation's from here on (a_place)."""
    caller = Caller(_of_one_moment(db, tenant, secrets), secrets)
    give_back(db)
    _asker.set(caller.id)
    return caller


# --- how many calls of one organisation at once ------------------------------------------------------------
# Each call holds one of the server's 40 worker threads until its answer is there, ANSWER_S at most, and every
# ordinary request needs one: forty of one organisation's, waiting, stopped all the others (N3863). The
# console asks five things at once at the most: the page its status, and "Load content" four.
CALLS_AT_ONCE = 10
AT_ONCE = ("{n} other requests of your organisation are still waiting for an answer from GoPhish or the "
           "directory. Try again in a minute.")
_asker: ContextVar[str | None] = ContextVar("the organisation whose service is asked", default=None)
_under_way: dict[str, int] = {}         # organisation id -> its calls under way in this process
_places = threading.Lock()


class TooManyCalls(Exception):
    """The organisation has CALLS_AT_ONCE calls under way: this one was not made, and nothing was sent."""


@contextmanager
def a_place() -> Iterator[None]:
    """One call of the organisation that before_call named in this request, up to its answer's last byte."""
    org = _asker.get()
    with _places:
        taken = _under_way.get(org, 0)
        if org is not None and taken >= CALLS_AT_ONCE:
            raise TooManyCalls(AT_ONCE.format(n=taken))
        _under_way[org] = taken + 1
    try:
        yield
    finally:
        with _places:
            _under_way[org] -= 1
            if not _under_way[org]:
                del _under_way[org]


# --- the call ----------------------------------------------------------------------------------------------
class AnswerTooLarge(OSError):
    """An answer above its size (an OSError, as a reading that failed: ldap3 takes no other)."""


def deadline(per_read: float) -> fetch.Deadline:
    """The end of one whole answer, whose reads may each wait `per_read` seconds at most."""
    return fetch.Deadline(ANSWER_S, per_read, time.monotonic, f"{ANSWER_S} seconds")


def open_url(req: urllib.request.Request, timeout: float, verify: bool):
    """urlopen for integration calls: allowlisted host, and as open_checked."""
    check_url(req.full_url)
    return open_checked(req, timeout, verify)


def open_checked(req: urllib.request.Request, timeout: float, verify: bool = True):
    """A call whose host the caller has checked: no redirects, the whole answer under one deadline (the
    country downloads' opener, app/countries/fetch.py). Read it with read_answer."""
    ctx = ssl.create_default_context()
    if not verify:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    req.deadline = deadline(timeout)
    return fetch.opener(context=ctx).open(req, timeout=timeout)


def _too_large() -> AnswerTooLarge:
    return AnswerTooLarge(f"the answer is larger than {ANSWER_BYTES // (1024 * 1024)} MB")


def read_answer(answer) -> bytes:
    """The whole answer - AnswerTooLarge when it is above ANSWER_BYTES."""
    parts, size = [], 0
    while part := answer.read(64 * 1024):
        size += len(part)
        if size > ANSWER_BYTES:
            raise _too_large()
        parts.append(part)
    return b"".join(parts)


def read_error(answer) -> bytes:
    """The first bytes of an error answer's body: enough for its message."""
    return answer.read(_ERROR_BYTES)


class BoundedSocket:
    """A connected socket whose answers together have one deadline and one size: ldap3's, which has neither
    (a timeout of each read is all it knows). A reading past one of them raises an OSError, on which ldap3
    closes the connection."""

    def __init__(self, sock, until: fetch.Deadline):
        self._sock, self._until, self._left = sock, until, ANSWER_BYTES

    def recv(self, size: int) -> bytes:
        self._sock.settimeout(self._until.left())
        data = self._sock.recv(size)
        self._left -= len(data)
        if self._left < 0:
            raise _too_large()
        return data

    def __getattr__(self, name):
        return getattr(self._sock, name)
