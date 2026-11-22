"""Where a network stands, by both sources (Phase 7b, N205) - app/countries/
standing.py. The other app's app/tests/test_country_standing.py is the same
text byte for byte. The country data is the made-up sample of
test_countries.py (2.1.2.0/24 is in France, 5.1.4.0/24 in Germany, 3.200.1.0/24
in the US); nothing is asked outside."""
from __future__ import annotations

from pathlib import Path

import pytest

from app import countries
from app.countries import PRIVATE, UNKNOWN, lookup, parse, standing
from app.countries.standing import INSIDE, OUTSIDE, SKIPPED, Standing, stand

SAMPLE = Path(__file__).parent / "fixtures" / "delegated-sample.txt"
FR, DE, US = "2.1.2.0/24", "5.1.4.0/24", "3.200.1.0/24"
UNLISTED, OFFICE = "9.9.9.0/24", "10.1.2.0/24"
TRUSTED = ("FR", "DE")


@pytest.fixture(scope="module")
def table():
    return parse(SAMPLE.read_text(encoding="ascii").splitlines())


def both(network, answer, table, *, available=True, codes=TRUSTED):
    return stand(True, codes, network, second_source=True, available=available, answer=answer,
                 table=table)


def test_the_words_of_the_answers():
    assert standing.NO_COUNTRY == lookup.NO_COUNTRY == "none"
    assert (INSIDE, OUTSIDE, SKIPPED) == ("inside", "outside", "skipped")


# --- Off, no address, no data ------------------------------------------------------------------
def test_off_has_nothing_outside_and_nothing_to_ask(table):
    for network in (FR, US, UNLISTED, OFFICE):
        assert stand(False, TRUSTED, network, second_source=True, available=True, answer="US",
                     table=table) == Standing(INSIDE)


def test_no_address_at_all_is_inside(table):
    for network in (None, ""):
        assert both(network, "US", table) == Standing(INSIDE)


def test_no_data_is_skipped_and_nothing_is_asked():
    assert both(FR, "US", None) == Standing(SKIPPED)
    assert stand(True, TRUSTED, US, table=None) == Standing(SKIPPED)


def test_without_data_a_private_network_is_still_inside(monkeypatch):
    monkeypatch.setattr(countries, "_table", None)
    assert both(OFFICE, None, None) == Standing(INSIDE, PRIVATE)


# --- the files alone ---------------------------------------------------------------------------
def test_the_files_alone(table):
    assert stand(True, TRUSTED, FR, table=table) == Standing(INSIDE, "FR")
    assert stand(True, TRUSTED, US, table=table) == Standing(OUTSIDE, "US", outside=("US",))
    assert stand(True, TRUSTED, UNLISTED, table=table) == Standing(OUTSIDE, UNKNOWN,
                                                                   outside=(UNKNOWN,))
    assert stand(True, TRUSTED, OFFICE, table=table) == Standing(INSIDE, PRIVATE)


def test_the_answer_is_not_used_without_the_tick(table):
    got = stand(True, TRUSTED, FR, second_source=False, available=True, answer="US", table=table)
    assert got == Standing(INSIDE, "FR")


def test_the_table_in_use_is_read_when_none_is_given(table, monkeypatch):
    monkeypatch.setattr(countries, "_table", None)
    countries.install(table)
    assert stand(True, TRUSTED, DE) == Standing(INSIDE, "DE")


# --- both sources (N205's four cases) -----------------------------------------------------------
def test_inside_by_both(table):
    assert both(FR, "DE", table) == Standing(INSIDE, "FR", "DE", ask=True)
    assert both(FR, "FR", table) == Standing(INSIDE, "FR", "FR", ask=True)


def test_outside_by_the_service_alone(table):
    assert both(FR, "US", table) == Standing(OUTSIDE, "FR", "US", ("US",), True)


def test_outside_by_the_files_alone_is_outside_whatever_the_service_says(table):
    assert both(US, "FR", table) == Standing(OUTSIDE, "US", "FR", ("US",))
    assert both(US, lookup.NO_COUNTRY, table) == Standing(OUTSIDE, "US", lookup.NO_COUNTRY, ("US",))
    assert both(US, None, table) == Standing(OUTSIDE, "US", outside=("US",))


def test_outside_by_both_names_both(table):
    assert both(US, "JP", table) == Standing(OUTSIDE, "US", "JP", ("US", "JP"))
    assert both(US, "US", table) == Standing(OUTSIDE, "US", "US", ("US",))
    assert both(UNLISTED, "JP", table) == Standing(OUTSIDE, UNKNOWN, "JP", (UNKNOWN, "JP"))


def test_no_answer_yet_the_files_decide(table):
    assert both(FR, None, table) == Standing(INSIDE, "FR", ask=True)


def test_the_services_no_country_is_no_opinion(table):
    assert both(FR, lookup.NO_COUNTRY, table) == Standing(INSIDE, "FR", lookup.NO_COUNTRY,
                                                           ask=True)


# --- who is asked ------------------------------------------------------------------------------
def test_only_a_network_the_files_put_inside_by_a_code_is_asked(table):
    assert both(FR, None, table).ask is True
    assert both(DE, "US", table).ask is True
    for network in (US, UNLISTED, OFFICE):
        assert both(network, None, table).ask is False, network
    assert both(FR, None, None).ask is False                       # no data


def test_nothing_is_asked_without_a_service_or_the_tick(table):
    assert both(FR, None, table, available=False) == Standing(INSIDE, "FR")
    assert both(FR, "US", table, available=False) == Standing(OUTSIDE, "FR", "US", ("US",))
    assert stand(True, TRUSTED, FR, second_source=False, available=True,
                 table=table).ask is False
