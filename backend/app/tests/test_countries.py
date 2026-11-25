"""A country for a network, from the registries' delegated-extended file
(Phase 7b, step 1: N180-N182, N195). The twin of the portal's
app/tests/test_countries.py. The data is a made-up sample in the file's
format (fixtures/delegated-sample.txt) - no test downloads anything."""
from __future__ import annotations

from pathlib import Path

import pytest

from app import countries
from app.accounts.sessions import ip_prefix
from app.countries import NAMES, PRIVATE, UNKNOWN, ParseError, country_of, name_of, parse

SAMPLE = Path(__file__).parent / "fixtures" / "delegated-sample.txt"


def _lines() -> list[str]:
    return SAMPLE.read_text(encoding="ascii").splitlines()


@pytest.fixture(scope="module")
def table():
    return parse(_lines())


def _without(lines: list[str], *words: str) -> list[str]:
    return [line for line in lines if not any(w in line for w in words)]


# --- N181: the network's first address, in a block of the file --------------------------------
@pytest.mark.parametrize("network, country", [
    ("2.1.2.0/24", "FR"),                     # inside a /12 given as a count
    ("2.15.255.0/24", "FR"),                  # its last /24
    ("2.16.0.0/24", UNKNOWN),                 # just after it
    ("24.48.0.0/24", "CA"),                   # a count of 768: three /24s, not a power of two
    ("24.48.2.0/24", "CA"),                   # its third
    ("24.48.3.0/24", UNKNOWN),                # the next one is available - not a country
    ("5.1.4.0/24", "DE"),                     # 1280 addresses: five /24s
    ("5.1.5.0/24", "DE"),                     # the next block, of the same country
    ("5.1.6.0/24", "AT"),                     # the next, of another country: not merged into it
    ("41.0.5.0/24", "ZA"),
    ("177.0.2.0/24", "BR"),
    ("1.0.31.0/24", "JP"),                    # "allocated" (a registry's own file) is a holder's too
    ("3.200.1.0/24", "US"),
    ("2600:1234:5678::/48", "US"),            # IPv6: a prefix length
    ("2a00:1000:ffff::/48", "NL"),
    ("2a00:1001::/48", UNKNOWN),              # just after the /32
    ("2001:dc0:1::/48", "AU"),
    ("2800:100:7::/48", "AR"),
    ("2c0f:fe00:1::/48", "KE"),
])
def test_a_network_has_the_country_of_its_block(table, network, country):
    assert country_of(network, table) == country


def test_the_exact_address_gives_what_its_network_gives(table):
    for address in ("2.1.2.77", "24.48.2.255", "2600:1234:5678:9::1"):
        assert country_of(ip_prefix(address), table) == country_of(address, table) != UNKNOWN


def test_an_ipv4_address_written_as_ipv6_is_the_ipv4_address(table):
    assert country_of("::ffff:2.1.2.3", table) == "FR"
    assert country_of(ip_prefix("::ffff:24.48.1.9"), table) == "CA"


def test_a_slash_64_under_a_slash_48_is_not_the_slash_48s_country(table):
    # the registries delegate a few /64s (exchange points); a /48's first address decides
    assert country_of("2001:7fa:0:1::/64", table) == "HK"
    assert country_of(ip_prefix("2001:7fa:0:1::5"), table) == UNKNOWN


# --- N182: what is not a country ------------------------------------------------------------------
@pytest.mark.parametrize("network", [
    "24.48.4.0/24",                           # reserved, though its line names a country
    "41.0.6.0/24",                            # available
    "177.0.3.0/24",                           # reserved
    "2a00:2000:1::/48",                       # available
    "5.2.0.0/24",                             # EU: a region, not a country
    "1.0.32.0/24",                            # AP: a region
    "2001:de3::/48",                          # held, but no code at all (the real file has one)
    "0.0.0.0/24",                             # IANA's reserved, ZZ
    "9.9.9.0/24",                             # in no block at all
    "192.0.2.0/24", "198.18.0.0/24",          # documentation, benchmarking: special, but not inside
    "2001:db8::/48",                          # IPv6 documentation
    "2001::/48", "2002:c000:201::/48",        # Teredo and 6to4 are not unwrapped
    "100.128.0.0/24", "172.32.0.0/24",        # just outside carrier NAT and 172.16/12
    "not a network",
])
def test_what_names_no_country_is_unknown(table, network):
    assert country_of(network, table) == UNKNOWN


@pytest.mark.parametrize("address", [
    "10.1.2.3", "172.16.5.5", "172.31.255.9", "192.168.1.1",   # private
    "100.64.0.1", "100.127.255.200",                           # carrier NAT
    "127.0.0.1", "::1",                                        # loopback
    "169.254.3.4", "fe80::1:2",                                # link-local
    "fd12:3456:789a::1", "fc00::5",                            # unique-local
])
def test_a_private_network_is_inside(table, address):
    assert country_of(ip_prefix(address), table) == PRIVATE
    assert country_of(address, table) == PRIVATE


def test_no_address_has_nothing_to_compare(table):
    assert country_of(None, table) is None
    assert country_of("", table) is None


def test_without_data_only_a_private_network_is_known(monkeypatch):
    monkeypatch.setattr(countries, "_table", None)
    assert country_of("2.1.2.0/24") is None
    assert country_of("10.0.0.0/24") == PRIVATE


def test_the_table_in_use_is_the_one_installed(monkeypatch, table):
    monkeypatch.setattr(countries, "_table", None)
    countries.install(table)
    assert countries.current() is table
    assert country_of("2.1.2.0/24") == "FR"


# --- the file's format ----------------------------------------------------------------------------
def test_the_file_is_read_whole(table):
    assert table.date == "20261110"
    assert table.counts == {"afrinic": 3, "apnic": 6, "arin": 5, "iana": 2, "lacnic": 3, "ripencc": 7}
    assert len(table) == 14                   # 8 IPv4 (two DE blocks side by side are one) + 6 IPv6


def test_bytes_are_read_as_text():
    assert country_of("2.1.2.0/24", parse(line.encode() for line in _lines())) == "FR"


def test_five_files_one_after_the_other_are_one_table():
    lines = _lines()
    header = [line for line in lines if line.startswith(("2|", "nro|"))]
    per_registry = []
    for registry in ("afrinic", "apnic", "arin", "lacnic", "ripencc"):
        per_registry += [f"2|{registry}|20261109|9|19830101|20261109|+0000",
                         *[line for line in lines if line.startswith(registry + "|")]]
    five = parse(per_registry)
    assert header and five.date == "20261109"
    assert country_of("2a00:1000::/48", five) == "NL" and country_of("24.48.1.0/24", five) == "CA"


def test_the_oldest_version_line_dates_the_table():
    assert parse(["2|x|1|1|1|20261201|+0000", *_lines()]).date == "20261110"


@pytest.mark.parametrize("registry", ["afrinic", "apnic", "arin", "lacnic", "ripencc"])
def test_a_registry_missing_is_not_a_whole_file(registry):
    with pytest.raises(ParseError, match=registry):
        parse(_without(_lines(), registry + "|"))


def test_a_file_without_its_version_line_is_refused():
    with pytest.raises(ParseError, match="version"):
        parse(_without(_lines(), "2|nro|"))


@pytest.mark.parametrize("line, why", [
    ("arin|US|ipv4|3.0.0|256|20200101|assigned|x|e-stats", "line 2: not a valid ipv4"),
    ("arin|US|ipv4|3.0.0.0|0|20200101|assigned|x|e-stats", "line 2: not a valid ipv4"),
    ("arin|US|ipv4|255.255.255.0|512|20200101|assigned|x|e-stats", "line 2: not a valid ipv4"),
    ("arin|US|ipv6|2600::1|32|20200101|assigned|x|e-stats", "line 2: not a valid ipv6"),
    ("arin|US|ipv6|2600::|80|20200101|assigned|x|e-stats", "line 2: not a valid ipv6"),
    ("arin|usa|ipv4|8.0.0.0|256|20200101|assigned|x|e-stats", "line 2: not a country code"),
    ("arin|US|ipv5|8.0.0.0|256|20200101|assigned|x|e-stats", "line 2: an unknown type"),
    ("arin|US|ipv4|8.0.0.0", "line 2 has 4 fields"),
])
def test_a_wrong_line_is_refused_by_its_number(line, why):
    with pytest.raises(ParseError, match=why) as caught:
        parse([_lines()[0], line, *_lines()[1:]])
    assert "|" not in str(caught.value)       # the line's number, never its text


def test_a_wrong_line_of_no_country_is_refused_too():
    with pytest.raises(ParseError, match="not a valid ipv4"):
        parse([*_lines(), "arin|ZZ|ipv4|8.0.0|256|20200101|available|x|e-stats"])


def test_overlapping_blocks_are_refused():
    with pytest.raises(ParseError, match="IPv4 blocks overlap"):
        parse([*_lines(), "ripencc|IT|ipv4|2.8.0.0|256|20200101|assigned|x|e-stats"])
    with pytest.raises(ParseError, match="IPv6 blocks overlap"):
        parse([*_lines(), "ripencc|IT|ipv6|2a00:1000:5::|48|20200101|assigned|x|e-stats"])


def test_not_plain_text_is_refused():
    with pytest.raises(ParseError, match="line 1 is not plain text"):
        parse([b"\xff\xfe", *(line.encode() for line in _lines())])


# --- N195: the names --------------------------------------------------------------------------------
def test_screens_say_the_name_and_the_code():
    assert name_of("FR") == "France (FR)"
    assert name_of("GB") == "United Kingdom (GB)"
    assert name_of(PRIVATE) == "a private network"
    assert name_of(UNKNOWN) == "an unknown country"
    assert name_of("XK") == "Kosovo (XK)"                     # FX3, N424: the lookup service's code for it
    assert name_of("QZ") == "QZ"                              # a code the table does not hold: as itself


def test_the_portal_has_the_same_module_and_sample():
    here = Path(__file__).resolve().parents[1]
    portal = here.parents[1] / "portal" / "app"
    for rel in ("countries/__init__.py", "countries/delegated.py", "countries/names.py",
                "countries/refresh.py", "countries/__main__.py", "countries/lookup.py",
                "countries/standing.py", "countries/fetch.py", "tests/test_country_lookup.py",
                "tests/test_lookup_counts_by_the_asker.py",
                "tests/test_country_standing.py", "tests/test_country_fetch.py", "tests/drip.py",
                "tests/fixtures/delegated-sample.txt"):
        assert (portal / rel).read_bytes() == (here / rel).read_bytes(), rel


def test_the_names_are_iso_3166_1s_249_and_kosovo():
    assert len(NAMES) == 250 and NAMES["XK"] == "Kosovo"
    assert all(len(code) == 2 and code.isascii() and code.isupper() for code in NAMES)
    assert not set(NAMES) & {"EU", "AP", "ZZ", "UK"}


@pytest.mark.parametrize("code, ok", [
    ("FR", True), ("XK", True), ("QZ", True), ("fr", False), ("F", False), ("FRA", False), ("F1", False),
    ("\u00c9T", False), ("FR\n", False), ("unknown", False), (None, False), (12, False)])
def test_a_countrys_code_is_any_two_capital_letters(code, ok):
    """FX3, N424: what the registries' file and the lookup service give - of the names table or not."""
    assert countries.is_code(code) is ok
