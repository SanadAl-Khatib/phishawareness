"""The registries' "delegated-extended" file, read into a compact table
(Phase 7b, N180-N182; twin of the other app's app/countries/delegated.py).

A line is `registry|cc|type|start|value|date|status|opaque-id[|extensions]`:
`ipv4` gives the first address and a COUNT of addresses (not always a power of
two); `ipv6` the first address and a prefix length; `asn` lines are not read.
The version line(s) (`2|nro|...`), the summary lines (`...|summary`), `#`
comments and blank lines are skipped. The NRO's combined file and the five
registries' own files share the format, so one parse reads either - or the
five one after the other.

Only blocks a holder has (`allocated`, `assigned`) with a country's code are
kept: an `available` or `reserved` block, the region codes EU and AP (and ZZ),
and a held block with no code at all (the real file has one), are not a
country - an address there finds nothing, "unknown" (N182). IPv6 is kept by
its first 64 bits: the registries delegate nothing smaller than a /64.

The table is three arrays per family (first, last, the code's index), sorted,
with neighbouring blocks of one country merged; a lookup is one `bisect`.
"""
from __future__ import annotations

import ipaddress
import re
from array import array
from bisect import bisect_right
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime

REGISTRIES = ("afrinic", "apnic", "arin", "lacnic", "ripencc")   # each must be in a whole file
HELD = ("allocated", "assigned")          # a holder has it; available / reserved: no country
NOT_A_COUNTRY = ("EU", "AP", "ZZ")        # regions and "none": an address there is unknown
_CODE = re.compile(r"[A-Z]{2}\Z")
_VERSION = re.compile(r"\d+(\.\d+)?\Z")
_DATE = re.compile(r"\d{8}\Z")


class ParseError(ValueError):
    """The file is not a whole delegated-extended file: what is wrong, with
    the line's number - never the line itself."""


@dataclass
class Table:
    """The blocks of one file (or of five), ready for lookups."""
    v4_first: array = field(default_factory=lambda: array("I"))
    v4_last: array = field(default_factory=lambda: array("I"))
    v4_code: array = field(default_factory=lambda: array("H"))
    v6_first: array = field(default_factory=lambda: array("Q"))    # the first 64 bits
    v6_last: array = field(default_factory=lambda: array("Q"))
    v6_code: array = field(default_factory=lambda: array("H"))
    codes: tuple[str, ...] = ()
    counts: dict[str, int] = field(default_factory=dict)  # registry -> its ipv4 + ipv6 lines (the 80 % check)
    date: str = ""                       # YYYYMMDD: the oldest version line's end date

    def __len__(self) -> int:
        return len(self.v4_first) + len(self.v6_first)

    def find(self, address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> str | None:
        """The country of the block holding `address`, None when no held
        block of a country does."""
        if address.version == 4:
            key, first, last, code = int(address), self.v4_first, self.v4_last, self.v4_code
        else:
            key, first, last, code = int(address) >> 64, self.v6_first, self.v6_last, self.v6_code
        i = bisect_right(first, key) - 1
        if i >= 0 and key <= last[i]:
            return self.codes[code[i]]
        return None


def _block(kind: str, start: str, value: str) -> tuple[int, int]:
    """(first, last) of a block, IPv6 by its first 64 bits; ValueError when wrong."""
    if kind == "ipv4":
        first, count = int(ipaddress.IPv4Address(start)), int(value)
        if count < 1 or first + count > 1 << 32:
            raise ValueError("a count out of range")
        return first, first + count - 1
    net = ipaddress.IPv6Network(f"{start}/{int(value)}")      # strict: the start is the prefix's first
    if net.prefixlen > 64:
        raise ValueError("an IPv6 block smaller than a /64")
    return int(net.network_address) >> 64, int(net.broadcast_address) >> 64


def _arrays(blocks: list[tuple[int, int, int]], what: str, typecode: str) -> tuple[array, array, array]:
    """Sorted, checked for overlaps, neighbours of one country merged."""
    blocks.sort()
    first, last, code = array(typecode), array(typecode), array("H")
    for start, end, c in blocks:
        if last and start <= last[-1]:
            raise ParseError(f"two {what} blocks overlap")
        if last and start == last[-1] + 1 and code[-1] == c:
            last[-1] = end
            continue
        first.append(start)
        last.append(end)
        code.append(c)
    return first, last, code


def is_day(text: str) -> bool:
    """YYYYMMDD and a day of the calendar (FX62): the file's date is read as
    one wherever it is used - one that is not would fail every reader."""
    if not _DATE.match(text):
        return False
    try:
        datetime.strptime(text, "%Y%m%d")
    except ValueError:
        return False
    return True


def parse(lines: Iterable[str | bytes]) -> Table:
    """The table of the lines of one delegated-extended file - or of several
    one after the other. ParseError when a line is wrong, when one of the five
    registries is missing or when blocks overlap."""
    codes: dict[str, int] = {}
    v4: list[tuple[int, int, int]] = []
    v6: list[tuple[int, int, int]] = []
    counts: dict[str, int] = {}
    dates: list[str] = []
    for number, line in enumerate(lines, 1):
        if isinstance(line, bytes):
            try:
                line = line.decode("ascii")
            except UnicodeDecodeError:
                raise ParseError(f"line {number} is not plain text") from None
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        p = line.split("|")
        if _VERSION.match(p[0]):                         # version|registry|serial|records|start|end|offset
            if len(p) < 6 or not _DATE.match(p[5]):
                raise ParseError(f"line {number}: a version line without its date")
            if not is_day(p[5]):                      # FX62: 20261399 is eight digits, and no day
                raise ParseError(f"line {number}: a version line whose date is not a day")
            dates.append(p[5])
            continue
        if len(p) >= 6 and p[5] == "summary":
            continue
        if len(p) < 7:
            raise ParseError(f"line {number} has {len(p)} fields, not 7 or more")
        registry, cc, kind, start, value, _date, status = p[:7]
        if kind not in ("ipv4", "ipv6"):
            if kind == "asn":
                continue
            raise ParseError(f"line {number}: an unknown type")
        counts[registry] = counts.get(registry, 0) + 1
        try:
            first, last = _block(kind, start, value)
        except ValueError:
            raise ParseError(f"line {number}: not a valid {kind} block") from None
        if status not in HELD or cc in NOT_A_COUNTRY or not cc:   # the real file has a held block without one
            continue
        if not _CODE.match(cc):
            raise ParseError(f"line {number}: not a country code")
        (v4 if kind == "ipv4" else v6).append((first, last, codes.setdefault(cc, len(codes))))
    missing = [r for r in REGISTRIES if not counts.get(r)]
    if missing:
        raise ParseError(f"no blocks of {', '.join(missing)}")
    if not dates:
        raise ParseError("no version line")
    table = Table(codes=tuple(codes), counts={r: counts[r] for r in sorted(counts)}, date=min(dates))
    table.v4_first, table.v4_last, table.v4_code = _arrays(v4, "IPv4", "I")
    table.v6_first, table.v6_last, table.v6_code = _arrays(v6, "IPv6", "Q")
    return table
