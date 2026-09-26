"""
Where the portal may send what an admin configures - the ticketing webhook
(audit H8, portal side).

The webhook URL is typed by an admin, and every escalation is POSTed to it
with the configured auth header, the answer's first 300 bytes stored for
the admin to read: without a check it probes the network the portal runs in
(cloud metadata, internal services). Ticketing systems are usually hosted,
so public hosts are allowed; an internal one (loopback, private, link-local
or reserved addresses - by literal or by what its name resolves to) must be
listed in PORTAL_TICKET_HOST_ALLOWLIST (names; ".zone" includes its
subdomains). Names are checked when resolved here, not pinned for the
connection itself: DNS rebinding remains a residual.
"""
from __future__ import annotations

import ipaddress
import socket

import httpx

from app.config import settings


class HostNotAllowed(ValueError):
    pass


def _addresses(host: str) -> set:
    try:
        return {ipaddress.ip_address(ai[4][0].split("%")[0])
                for ai in socket.getaddrinfo(host, None)}
    except (OSError, ValueError):
        return set()


def _listed(host: str) -> bool:
    for entry in (settings.TICKET_HOST_ALLOWLIST or "").split(","):
        entry = entry.strip().lower()
        entry = entry[1:] if entry.startswith("*.") else entry
        if entry and (entry == host or (entry.startswith(".") and
                                        (host.endswith(entry) or host == entry[1:]))):
            return True
    return False


_NAT64 = ipaddress.ip_network("64:ff9b::/96")


def _public(addr) -> bool:
    if addr.version == 6 and addr in _NAT64:          # an IPv4 address in disguise
        addr = ipaddress.IPv4Address(int(addr) & 0xFFFFFFFF)
    return addr.is_global


def check_webhook_url(url: str) -> str:
    """The URL unchanged if the portal may post to it, else HostNotAllowed.
    The host is taken exactly as httpx will send it (IDNA 2008), since
    getaddrinfo spells some non-ASCII names differently."""
    try:
        parsed = httpx.URL(url)
        scheme, host = parsed.scheme.lower(), parsed.raw_host.decode("ascii").lower()
    except (httpx.InvalidURL, UnicodeError, ValueError):
        scheme, host = "", ""
    host = host.strip("[]")
    ok = scheme in ("http", "https") and bool(host)
    if ok and not _listed(host):
        try:
            addrs = {ipaddress.ip_address(host)}
        except ValueError:
            addrs = ({ipaddress.ip_address("127.0.0.1")} if host.rstrip(".") == "localhost"
                     else _addresses(host))
        # a name that does not resolve here is refused too: behind an HTTP
        # proxy, the proxy might resolve it - to an internal host
        ok = bool(addrs) and all(_public(a) for a in addrs)
    if not ok:
        raise HostNotAllowed(
            f"{host or url} is internal or not a web address; list it in "
            "PORTAL_TICKET_HOST_ALLOWLIST to allow it (allowlist)")
    return url
