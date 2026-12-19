"""Phase 9c, K-c (PLAN_PHASE9C_BUILD.md 5.5's switch, built with the AI provider's status, which says it;
N3127; SR-10, TR-16): AI_DRAFTS, the switch of every call to Claude - its drafts, the Test call, the sample
drafts.

* On only when unset or an on word (config.SWITCH_ON: 1, true, yes or on - any case, spaces round it; empty,
  set with nothing after "=", is as unset).
* An off word (config.SWITCH_OFF) is off - and so is ANY other value: for a switch that stops spending and
  data leaving this PC, off is the safe side (unlike UPKEEP, NIGHTLY_RECOMPUTE and SIGN_IN_COUNTRIES, where a
  value not known is on). AI_DRAFTS=of - off with a letter missing - is off.
* A value that is neither is kept as it was set (settings.AI_DRAFTS_NOT_KNOWN) and said once: one WARNING the
  first time the process reads the switch (app/ai/provider.drafts_on), never again; nothing is said of a value
  it knows (design call N3167).

A backend reads its settings once, at import: a child Python reads them for each environment (the suite's,
never a .env file), as test_upkeep_switch_words.py does."""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.ai import provider
from app.config import settings
from app.logging_config import LOGGER_NAME

BACKEND = Path(__file__).resolve().parents[2]

# Each environment, and what a backend started with it reads: (AI_DRAFTS, the value kept as not known)
READ = [
    ({}, (True, None)),                                    # unset: on
    ({"AI_DRAFTS": ""}, (True, None)),                     # set but empty: as unset
    ({"AI_DRAFTS": "1"}, (True, None)),
    ({"AI_DRAFTS": "true"}, (True, None)),
    ({"AI_DRAFTS": " Yes "}, (True, None)),                # any case, spaces round it
    ({"AI_DRAFTS": "ON"}, (True, None)),
    ({"AI_DRAFTS": "0"}, (False, None)),
    ({"AI_DRAFTS": "False"}, (False, None)),
    ({"AI_DRAFTS": " no "}, (False, None)),
    ({"AI_DRAFTS": "off"}, (False, None)),
    ({"AI_DRAFTS": "of"}, (False, "of")),                  # neither: off, and kept as set (SR-10)
    ({"AI_DRAFTS": "enabled"}, (False, "enabled")),        # not an on word either: off
    ({"AI_DRAFTS": " y "}, (False, " y ")),                # kept as set, spaces and all
]

# The child: for each environment AI_DRAFTS set as given (unset otherwise), app.config read again
_CHILD = """\
import importlib, json, os, sys
import app.config as config
seen = []
for env in json.loads(sys.argv[1]):
    os.environ.pop("AI_DRAFTS", None)
    os.environ.update(env)
    s = importlib.reload(config).settings
    seen.append([s.AI_DRAFTS, s.AI_DRAFTS_NOT_KNOWN])
print(json.dumps(seen))
"""

NOT_KNOWN = ("AI_DRAFTS={value!r} is neither an on nor an off word - Claude's drafts, its Test call and its "
             "sample drafts are off (unset, 1, true, yes or on turns them on; 0, false, no or off turns them "
             "off)")


def test_the_switch_as_a_backend_reads_it():
    env = {k: v for k, v in os.environ.items() if k != "AI_DRAFTS"}
    assert env["USE_DOTENV"] == "0"                     # never a .env file
    r = subprocess.run([sys.executable, "-c", _CHILD, json.dumps([given for given, _ in READ])], env=env,
                       cwd=BACKEND, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    for (given, read), seen in zip(READ, json.loads(r.stdout), strict=True):
        assert tuple(seen) == read, given


def test_the_suites_own_switch_is_off_and_known():
    """The conftest sets AI_DRAFTS=off (K2): no test calls Claude, and nothing is kept as not known."""
    assert (settings.AI_DRAFTS, settings.AI_DRAFTS_NOT_KNOWN) == (False, None)


@pytest.fixture
def heard(monkeypatch, caplog):
    """The app's own log heard by caplog (its namespace stops at its handler once the app has started), and
    the switch not yet read in this process."""
    monkeypatch.setattr(logging.getLogger(LOGGER_NAME), "propagate", True)
    monkeypatch.setattr(provider, "_switch_said", False)
    caplog.set_level(logging.DEBUG)
    return caplog


def _said(caplog) -> list[tuple[str, str]]:
    return [(r.levelname, r.getMessage()) for r in caplog.records if r.name == provider.log.name]


@pytest.mark.parametrize("value", ["of", " maybe "])
def test_a_value_not_known_is_off_and_said_once(heard, monkeypatch, value):
    monkeypatch.setattr(settings, "AI_DRAFTS", False)
    monkeypatch.setattr(settings, "AI_DRAFTS_NOT_KNOWN", value)
    assert [provider.drafts_on() for _ in range(3)] == [False, False, False]
    assert _said(heard) == [("WARNING", NOT_KNOWN.format(value=value))]


@pytest.mark.parametrize("on", [True, False], ids=["on", "off"])
def test_a_value_it_knows_is_read_as_it_is_and_nothing_is_said(heard, monkeypatch, on):
    monkeypatch.setattr(settings, "AI_DRAFTS", on)
    monkeypatch.setattr(settings, "AI_DRAFTS_NOT_KNOWN", None)
    assert [provider.drafts_on() for _ in range(2)] == [on, on]
    assert _said(heard) == []
