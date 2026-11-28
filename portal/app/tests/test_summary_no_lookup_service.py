"""FX22 (Phase 7b review: the silent-failure review's F9; N439; design call
N517): the portal's daily summary says when the organisation's setting has
the lookup service ticked while THIS portal has none set up - a closed flag,
`no_lookup_service`, which PhishAwareness words. Before, `effective()` dropped
the tick here, so nothing was counted, nothing was said, and the tick still
looked on. The flag is sent only when true: an older PhishAwareness refuses a
field it does not know. Only httpx (the outermost I/O) is faked."""
from __future__ import annotations

import pytest

from app import upkeep
from app.config import settings
from app.tests import test_portal_summary_job as job_tests
from app.tests.test_portal_summary_job import NOTHING, T0, _entry, _set, _told

backend, people, table, service = job_tests.backend, job_tests.people, job_tests.table, job_tests.service


@pytest.mark.parametrize("mode", ["alert", "block"])
def test_the_tick_with_no_service_here_is_said(backend, people, table, mode):
    _set(mode, second=True)
    assert upkeep.summarise(T0) == 0
    assert _told(backend) == [{**NOTHING, "no_lookup_service": True}]


def test_it_goes_with_the_entries(backend, people, table):
    _set("block", second=True)
    _entry(people["ann"])
    assert upkeep.summarise(T0) == 1
    assert _told(backend) == [{**NOTHING, "entries": 1, "high": 1, "employees": 1, "no_lookup_service": True}]


@pytest.mark.parametrize("how", ["a service here", "no tick", "mode off", "this portal's switch off"])
def test_not_said_with_a_service_without_the_tick_or_when_nothing_is_checked(backend, people, table,
                                                                              monkeypatch, how):
    _set("off" if how == "mode off" else "block", second=how != "no tick")
    if how == "a service here":
        monkeypatch.setattr(settings, "COUNTRY_LOOKUP", "ipinfo")
        monkeypatch.setattr(settings, "COUNTRY_LOOKUP_KEY", "test-lookup-token")
    elif how == "this portal's switch off":
        monkeypatch.setattr(settings, "SIGN_IN_COUNTRIES", "off")
    assert upkeep.summarise(T0) == 0 and backend.calls == []
