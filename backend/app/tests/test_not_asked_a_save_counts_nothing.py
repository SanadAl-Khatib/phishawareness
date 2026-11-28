"""FX125 (the final review's FS-1, its aside; N636): the setting page's save asks the lookup about the saver's
own network - a save is no sign-in, so its question never counts in the "could not be asked" number, which
counts the sign-ins and the running sessions' networks that went on by the registry files alone: neither
refused unsent nor sent and failed. A fake provider replaces the opener; nothing is sent outside."""
from __future__ import annotations

import threading

import pytest

from app.api.manage import sign_in_countries as route
from app.countries import lookup
from app.tests import test_sign_in_countries_lookup as save
from app.tests.test_sign_in_countries import FR, Browser

clock, org, table, provider = save.clock, save.org, save.table, save.provider       # their fixtures


def _pool_idle(seconds=10):
    """Every task given to the lookup's workers before now has finished (a refusal is counted by one)."""
    meet = threading.Barrier(lookup.WORKERS + 1)
    held = [lookup._POOL.submit(meet.wait, seconds) for _ in range(lookup.WORKERS)]
    meet.wait(seconds)
    for one in held:
        one.result(seconds)


def _down(provider, monkeypatch):
    def down(req, timeout=None):
        provider.requests.append(req.full_url.rsplit("/", 1)[1])
        raise OSError("the service cannot be reached")
    monkeypatch.setattr(provider, "open", down)


@pytest.mark.parametrize("how", ["refused unsent", "sent and failed"])
def test_a_saves_question_that_brings_no_answer_counts_nothing(org, table, provider, monkeypatch, how):
    if how == "refused unsent":
        monkeypatch.setattr(lookup, "ACCOUNT_DAILY_MAX", 0)          # the saver's quota
    else:
        _down(provider, monkeypatch)
    r = Browser(org["boss"], FR).put(org["tid"], **save.BLOCK, **save.TICKED)
    assert (r.status_code, r.json()["warning"]) == (200, route.NO_ANSWER)      # saved by the files
    assert provider.requests == ([] if how == "refused unsent" else ["2.1.2.0"])
    _pool_idle()
    assert lookup.state().not_asked_today == 0
