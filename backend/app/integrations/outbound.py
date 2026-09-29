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
"""
from __future__ import annotations

import ipaddress
import socket
import ssl
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from app.config import settings
from app.tenancy import is_only_tenant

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


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, "redirect refused", headers, fp)


def open_url(req: urllib.request.Request, timeout: float, verify: bool):
    """urlopen for integration calls: allowlisted host, no redirects."""
    check_url(req.full_url)
    handlers = [_NoRedirect()]
    if not verify:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        handlers.append(urllib.request.HTTPSHandler(context=ctx))
    return urllib.request.build_opener(*handlers).open(req, timeout=timeout)
