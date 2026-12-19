"""Phase 9c, R3 (PLAN_PHASE9C_BUILD.md section 7; N3110; SR-06, SR-14): the address of a local run's traced
link - SIM_LANDING_BASE (config.py) and app/api/sim_runs.landing_base() / message_link().

* The link is `<base>/sim/l?rid=<rid>`, our own landing page on this PC - the only link a message has.
* The base is taken only as http://127.0.0.1:<port> or http://[::1]:<port> (a port 1-65535, as written:
  no leading zero) - never localhost (the console's cookies' host, SR-06), never PUBLIC_BASE_URL, never a
  path, a query, a fragment, a user or another scheme.
* Unset or empty: http://127.0.0.1:8000, the API's own address on this PC, and nothing said.
* Any other value is not used: the links take the default, and one WARNING says so, once in the process,
  never quoting the value (it may hold a user and a password) - design call N3200: not a refusal at start,
  since the setting matters to local runs alone and the default is always a safe one.

A backend reads its settings once, at import: a child Python reads them for each environment (the suite's,
never a .env file), as test_ai_drafts_switch.py does.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.api import sim_runs
from app.config import settings
from app.logging_config import LOGGER_NAME

BACKEND = Path(__file__).resolve().parents[2]
DEFAULT = "http://127.0.0.1:8000"
RID = "AbCdEfGhIjKlMnOpQrSt_-"            # the shape of secrets.token_urlsafe(16): 22 characters

_CHILD = """\
import importlib, json, os, sys
import app.config as config
seen = []
for env in json.loads(sys.argv[1]):
    os.environ.pop("SIM_LANDING_BASE", None)
    os.environ.update(env)
    seen.append(importlib.reload(config).settings.SIM_LANDING_BASE)
print(json.dumps(seen))
"""

READ = [
    ({}, ""),                                                          # unset
    ({"SIM_LANDING_BASE": ""}, ""),
    ({"SIM_LANDING_BASE": " http://[::1]:8123 "}, "http://[::1]:8123"),   # spaces round it go
    ({"SIM_LANDING_BASE": "http://localhost:8000"}, "http://localhost:8000"),   # kept as set: refused at use
]

TAKEN = ["http://127.0.0.1:8000", "http://127.0.0.1:1", "http://127.0.0.1:65535", "http://127.0.0.1:5173",
         "http://[::1]:8000", "http://[::1]:8123"]

NOT_TAKEN = [
    "http://localhost:8000",                    # the console's cookies' host (SR-06)
    "http://LOCALHOST:8000",
    "https://127.0.0.1:8000",                   # another scheme
    "HTTP://127.0.0.1:8000",                    # the scheme as written
    "ftp://127.0.0.1:8000",
    "javascript:alert(1)",
    "http://127.0.0.1",                         # no port
    "http://127.0.0.1:",
    "http://127.0.0.1:0",                       # a port 1-65535 only
    "http://127.0.0.1:65536",
    "http://127.0.0.1:99999",
    "http://127.0.0.1:08000",                   # a leading zero
    "http://127.0.0.1:8000/",                   # a path, even an empty one
    "http://127.0.0.1:8000/sim",
    "http://127.0.0.1:8000?rid=x",              # a query
    "http://127.0.0.1:8000#x",                  # a fragment
    "http://127.0.0.1:8000\n",                  # a line break after it
    "http://user:secret@127.0.0.1:8000",        # a user and a password
    "http://127.0.0.2:8000",                    # another loopback address: the base names this PC's own
    "http://127a0b0c1:8000",                    # the dots are dots
    "http://127.0.0.1.phish.example:8000",
    "http://[::2]:8000",
    "http://[0:0:0:0:0:0:0:1]:8000",            # ::1 written out: as written only
    "http://::1:8000",                          # IPv6 without its brackets
    "http://phish.example",
    "http://0.0.0.0:8000",
]


def test_the_setting_as_a_backend_reads_it():
    env = {k: v for k, v in os.environ.items() if k != "SIM_LANDING_BASE"}
    assert env["USE_DOTENV"] == "0"                     # never a .env file
    r = subprocess.run([sys.executable, "-c", _CHILD, json.dumps([given for given, _ in READ])], env=env,
                       cwd=BACKEND, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    for (given, read), seen in zip(READ, json.loads(r.stdout), strict=True):
        assert seen == read, given


@pytest.fixture
def heard(monkeypatch, caplog):
    """The app's own log heard by caplog (its namespace stops at its handler once the app has started), and
    the landing base not yet said in this process."""
    monkeypatch.setattr(logging.getLogger(LOGGER_NAME), "propagate", True)
    monkeypatch.setattr(sim_runs, "_landing_said", False)
    caplog.set_level(logging.DEBUG)
    return caplog


def _said(caplog) -> list[tuple[str, str]]:
    return [(r.levelname, r.getMessage()) for r in caplog.records if r.name == sim_runs.log.name]


@pytest.mark.parametrize("value", TAKEN)
def test_a_base_on_this_pcs_own_address_is_taken_as_it_is(heard, monkeypatch, value):
    monkeypatch.setattr(settings, "SIM_LANDING_BASE", value)
    assert sim_runs.landing_base() == value
    assert sim_runs.message_link(RID) == f"{value}/sim/l?rid={RID}"
    assert _said(heard) == []


def test_unset_the_base_is_the_apis_own_address_on_this_pc_and_nothing_is_said(heard, monkeypatch):
    """Unset and empty both read as "" (the child above)."""
    monkeypatch.setattr(settings, "SIM_LANDING_BASE", "")
    assert [sim_runs.landing_base() for _ in range(2)] == [DEFAULT, DEFAULT]
    assert sim_runs.message_link(RID) == f"{DEFAULT}/sim/l?rid={RID}"
    assert _said(heard) == []


@pytest.mark.parametrize("value", NOT_TAKEN)
def test_any_other_base_is_not_used_and_said_once_without_its_value(heard, monkeypatch, value):
    monkeypatch.setattr(settings, "SIM_LANDING_BASE", value)
    assert [sim_runs.landing_base() for _ in range(3)] == [DEFAULT] * 3
    assert sim_runs.message_link(RID) == f"{DEFAULT}/sim/l?rid={RID}"
    assert _said(heard) == [("WARNING", sim_runs.LANDING_NOT_TAKEN)]      # one line, a fixed sentence
    assert "{" not in sim_runs.LANDING_NOT_TAKEN and "secret" not in heard.text


def test_the_public_base_url_is_never_the_links(heard, monkeypatch):
    """N3110: PUBLIC_BASE_URL is the address shown for GoPhish's beacon and webhook - never a local run's."""
    monkeypatch.setattr(settings, "PUBLIC_BASE_URL", "http://127.0.0.1:9999")
    monkeypatch.setattr(settings, "SIM_LANDING_BASE", "")
    assert sim_runs.message_link(RID) == f"{DEFAULT}/sim/l?rid={RID}"


def test_the_rid_is_written_into_the_link_safely():
    """Our rids are URL-safe already (token_urlsafe); whatever a target holds, it stays one query value."""
    assert sim_runs.message_link("a b&c=d#e").endswith("/sim/l?rid=a%20b%26c%3Dd%23e")
