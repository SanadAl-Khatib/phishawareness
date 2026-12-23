"""Which country a network is in (Phase 7b, trusted countries - N180-N184,
N195; twin of the other app's app/countries).

The country comes from the five regional registries' delegated-extended data
(N180), read into a table in memory (delegated.py) - nothing is sent out and
no database is read. It is where a block is REGISTERED, not where it is used.

country_of(network) answers for a network as sessions.ip_prefix gives it (the
/24 of an IPv4 address, the /48 of an IPv6 one), at its first address (N181):
- a country's two-letter code ("FR");
- PRIVATE for a private network - private, loopback, link-local, IPv6
  unique-local and carrier NAT: inside, whatever the organisation trusts
  (N182);
- UNKNOWN when the files name no country there - an unlisted, available or
  reserved block, or a region (EU, AP): outside (N182);
- None when there is nothing to compare: no address at all (N34), or no data
  loaded yet (N184 - the callers ask the data's state first).
DEV_LOOPBACK_COUNTRY gives loopback a country, in development only (N197).
The data is kept current by refresh.py (step 2).
"""
from __future__ import annotations

import ipaddress

from app.countries._here import log, settings
from app.countries.delegated import ParseError, Table, parse
from app.countries.names import NAMES, PRIVATE, UNKNOWN, is_code, name_of

__all__ = ["NAMES", "PRIVATE", "UNKNOWN", "ParseError", "Table", "country_of", "current",
           "dev_loopback_country", "install", "is_code", "name_of", "parse"]

# exactly these count as inside (N182) - not ipaddress's is_private, which also
# takes in documentation, benchmarking and other reserved ranges
INSIDE = tuple(ipaddress.ip_network(n) for n in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",     # private
    "127.0.0.0/8", "::1/128",                            # loopback
    "169.254.0.0/16", "fe80::/10",                       # link-local
    "fc00::/7",                                          # IPv6 unique-local
    "100.64.0.0/10",                                     # carrier NAT
))

LOOPBACK = (ipaddress.ip_network("127.0.0.0/8"), ipaddress.ip_network("::1/128"))

_table: Table | None = None
_dev_refused = False


def current() -> Table | None:
    """The table in use - None until one is loaded."""
    return _table


def install(table: Table | None) -> None:
    """Use `table` from now on - one assignment: a lookup sees the old table
    or the new one, never half of either."""
    global _table
    _table = table


def dev_loopback_country() -> str | None:
    """DEV_LOOPBACK_COUNTRY (N197): the country a loopback address has, so the
    browser check on one machine can see Alert and Block - a code of the names
    table, else none; refused outside development (N3768 - said once)."""
    global _dev_refused
    code = settings.DEV_LOOPBACK_COUNTRY.strip().upper()
    if not code:
        return None
    if not settings.is_development():
        if not _dev_refused:
            _dev_refused = True
            log.error("DEV_LOOPBACK_COUNTRY is set outside development - it is not used")
        return None
    return code if code in NAMES else None


def _network(network: str):
    net = ipaddress.ip_network(network.strip(), strict=False)
    mapped = getattr(net.network_address, "ipv4_mapped", None)
    if mapped is not None:                         # ::ffff:a.b.c.d is the IPv4 address
        net = ipaddress.ip_network(mapped)
    return net


def country_of(network: str | None, table: Table | None = None) -> str | None:
    """The country of `network` (see the module's text): a code, PRIVATE,
    UNKNOWN, or None for nothing to compare. `table`: the one in use unless
    given."""
    if not network:
        return None
    try:
        net = _network(network)
    except ValueError:                             # not a network: no country is known for it
        return UNKNOWN
    if any(net.overlaps(inside) for inside in INSIDE):   # overlaps: ::/48, ip_prefix's of ::1, holds ::1
        if any(net.overlaps(lo) for lo in LOOPBACK):
            dev = dev_loopback_country()
            if dev:
                return dev
        return PRIVATE
    table = table if table is not None else _table
    if table is None:
        return None
    return table.find(net.network_address) or UNKNOWN
