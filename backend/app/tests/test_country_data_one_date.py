"""FX62 (the manager's question 5, answered by agent A; design call N523): the
registries' file's date is a real date, and the setting page reads the table
in use ONCE.

* A file whose version line's date is no day of the calendar (20261399) is
  refused as any other bad file - the table in use stays (before: it was
  installed, and every read of its date raised ValueError: the setting page
  answered 500, and the daily step's state lines failed with it).
* A saved table's date is checked as a day when it is loaded already (the
  early review's S6, _as_parsed) - pinned here once more by the setting page.
* The setting page's `data` - has_data, date, is_old - comes from ONE read of
  the table in use: a table installed between two reads (a server's first
  download finishing at that moment) no longer answers has_data true with no
  date.
The made-up sample of test_countries.py; nothing is downloaded."""
from __future__ import annotations

import pytest

from app import countries
from app.countries import refresh
from app.countries.delegated import ParseError, parse
from app.tests import test_sign_in_countries as page
from app.tests.test_sign_in_countries import FR, SAMPLE, Browser

clock, org, table = page.clock, page.org, page.table        # its fixtures
GOOD = SAMPLE.read_text(encoding="ascii")


def _dated(day: str) -> list[str]:
    """The sample with its version line's date (the file's own) set to `day`."""
    return GOOD.replace("|31|19821213|20261110|", f"|31|19821213|{day}|").splitlines()


@pytest.mark.parametrize("day", ["20261399", "20260230", "00000000"])
def test_a_file_whose_date_is_no_day_is_refused(day):
    with pytest.raises(ParseError, match="date"):
        parse(_dated(day))


def test_the_table_in_use_stays_and_the_page_still_answers(org, table, clock, monkeypatch, tmp_path):
    monkeypatch.setattr(refresh, "data_dir", lambda: tmp_path)
    before = countries.current()
    with pytest.raises(ParseError):
        refresh.install_lines(_dated("20261399"), None)
    assert countries.current() is before
    r = Browser(org["boss"], FR).get(org["tid"])
    assert (r.status_code, r.json()["data"]["date"]) == (200, "2026-11-10")


def test_a_saved_table_whose_date_is_no_day_is_not_used(org, clock, monkeypatch, tmp_path):
    """S6's check, seen from the page: no data, and the page answers."""
    monkeypatch.setattr(countries, "_table", None)
    monkeypatch.setattr(refresh, "data_dir", lambda: tmp_path)
    good = parse(GOOD.splitlines())
    good.date = "20261399"
    refresh._save(good, "0" * 64, tmp_path / refresh.TABLE)
    monkeypatch.setattr(refresh, "_loaded_stamp", None)
    assert refresh.load() is False and countries.current() is None
    r = Browser(org["boss"], FR).get(org["tid"])
    assert (r.status_code, r.json()["data"]) == (200, {"has_data": False, "date": None, "is_old": False})


def test_the_page_reads_the_table_in_use_once(org, clock, monkeypatch):
    """The first download finishes between two reads: the page's three values
    are still one table's."""
    monkeypatch.setattr(countries, "_table", None)
    arriving = parse(GOOD.splitlines())
    real, reads = countries.current, []

    def current():
        reads.append(1)
        found = real()
        if found is None:
            countries.install(arriving)                      # in use from the next read on
        return found
    monkeypatch.setattr(countries, "current", current)
    data = Browser(org["boss"], FR).get(org["tid"]).json()["data"]
    assert data == {"has_data": False, "date": None, "is_old": False}
    assert Browser(org["boss2"], FR).get(org["tid"]).json()["data"] == {
        "has_data": True, "date": "2026-11-10", "is_old": False}
