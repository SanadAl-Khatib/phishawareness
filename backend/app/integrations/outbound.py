"""
Outbound calls to services an operator or tenant admin configures - GoPhish
and on-prem LDAP (audit H8, M3).

* Host allowlist: a tenant admin types these URLs, so without one the
  backend could be pointed at any host on the operator's network (cloud
  metadata, internal admin panels) - a server-side request forgery probe.
  Allowed: loopback, the hosts of the server-wide GOPHISH_API_URL and
  LDAP_URI, and INTEGRATION_HOST_ALLOWLIST (comma-separated host names;
  ".example.com" or "*.example.com" also allows its subdomains; "*" allows
  any host).
* No redirects: urllib follows them and re-sends the Authorization header
  to whatever host the redirect names.
* TLS: verified by default except on loopback, where GoPhish's own
  self-signed admin certificate is the norm (M3).
"""
from __future__ import annotations

import ipaddress
import ssl
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from app.config import settings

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


def _allowlist() -> list[str]:
    entries = [e.strip().lower() for e in (settings.INTEGRATION_HOST_ALLOWLIST or "").split(",")]
    entries = [e[1:] if e.startswith("*.") else e for e in entries if e]
    return entries + [h for h in (host_of(settings.GOPHISH_API_URL or ""),
                                  host_of(settings.LDAP_URI or "")) if h]


def host_allowed(host: str) -> bool:
    if not host:
        return False
    if is_loopback(host):
        return True
    for entry in _allowlist():
        if entry in ("*", host):
            return True
        if entry.startswith(".") and (host.endswith(entry) or host == entry[1:]):
            return True
    return False


def check_url(url: str) -> str:
    """The URL unchanged if its scheme and host may be called, else
    HostNotAllowed. The host is the one the URL really connects to, so
    "https://allowed@elsewhere" is judged as "elsewhere"."""
    try:
        scheme = urlsplit(url).scheme.lower()
    except ValueError:
        scheme = ""
    host = host_of(url)
    if scheme not in _SCHEMES or not host_allowed(host):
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
