"""Phase 9b, chat 65 (the two reviews' P4 = M8; the manager's call N3004): the upkeep job's switches -
UPKEEP and its nightly recompute's NIGHTLY_RECOMPUTE - are off with the words the country data's switch
takes (countries/refresh._OFF): 0, false, no or off, in any case, spaces round it. Until now only 0 / false /
no were off and anything else on, in silence: NIGHTLY_RECOMPUTE=off - as the lines beside it in
backend/.env.example are written - left the step on, and nothing said it was not understood.

* A value that is neither an on word (1, true, yes, on; empty, set with nothing after "=", is unset) nor an
  off word is taken as on - the safe side for a job that deletes old sign-in records and keeps the scores
  fresh - and said: one WARNING for each such setting when the job starts (upkeep.start), as a bad
  NIGHTLY_RECOMPUTE_AT is said at the job's first run. Not with the job off: nothing runs then.
* The root .env.example - docker compose passes NIGHTLY_RECOMPUTE and NIGHTLY_RECOMPUTE_AT to the backend
  from it - names both, with the off words, and says whose clock the hour is in Docker: the container's, UTC -
  neither backend/Dockerfile nor docker-compose.yml sets a time zone, and compose passes the backend only
  what it lists (held to both files below).
* backend/.env.example, the administrators' guide and SECURITY.md's checklist say the off words.

A backend as it starts reads its settings once, at import: a child Python reads them for each environment
(the suite's, never a .env file)."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import app.config as config
from app.accounts import upkeep
from app.config import settings
from app.countries import refresh
from app.tests.test_deploy_config import _services
from app.tests.test_upkeep_failure_names import _Heard

BACKEND = Path(__file__).resolve().parents[2]
ROOT = BACKEND.parent
SWITCHES = ("UPKEEP", "NIGHTLY_RECOMPUTE")

# Each environment, and what a backend started with it reads: (UPKEEP, NIGHTLY_RECOMPUTE, the values said)
READ = [
    ({}, (True, True, {})),                                                     # unset: both on
    ({"NIGHTLY_RECOMPUTE": "off"}, (True, False, {})),
    ({"NIGHTLY_RECOMPUTE": " Off "}, (True, False, {})),                        # any case, spaces round it
    ({"NIGHTLY_RECOMPUTE": "no"}, (True, False, {})),
    ({"NIGHTLY_RECOMPUTE": "on"}, (True, True, {})),
    ({"NIGHTLY_RECOMPUTE": ""}, (True, True, {})),                              # set but empty: as unset
    ({"NIGHTLY_RECOMPUTE": "disabled"}, (True, True, {"NIGHTLY_RECOMPUTE": "disabled"})),
    ({"UPKEEP": "off"}, (False, True, {})),
    ({"UPKEEP": " 0 "}, (False, True, {})),                                     # spaces round it: off too now
    ({"UPKEEP": "FALSE"}, (False, True, {})),
    ({"UPKEEP": "n"}, (True, True, {"UPKEEP": "n"})),
    ({"UPKEEP": "Yes", "NIGHTLY_RECOMPUTE": " nope "},
     (True, True, {"NIGHTLY_RECOMPUTE": " nope "})),                          # as set
    ({"UPKEEP": "enabled", "NIGHTLY_RECOMPUTE": "maybe"},
     (True, True, {"UPKEEP": "enabled", "NIGHTLY_RECOMPUTE": "maybe"})),
]

# The child: for each environment the two switches set as given (unset otherwise), app.config read again
_CHILD = """\
import importlib, json, os, sys
import app.config as config
seen = []
for env in json.loads(sys.argv[1]):
    for name in ("UPKEEP", "NIGHTLY_RECOMPUTE"):
        os.environ.pop(name, None)
    os.environ.update(env)
    s = importlib.reload(config).settings
    seen.append([s.UPKEEP, s.NIGHTLY_RECOMPUTE, s.SWITCHES_NOT_KNOWN])
print(json.dumps(seen))
"""


def _said(name: str, value: str) -> str:
    return (f"upkeep: {name}={value!r} is neither on nor off - it is taken as on (0, false, no or off "
            "turns it off)")


def test_the_switches_as_a_backend_reads_them():
    env = {k: v for k, v in os.environ.items() if k not in SWITCHES}
    assert env["USE_DOTENV"] == "0"                     # never a .env file
    r = subprocess.run([sys.executable, "-c", _CHILD, json.dumps([given for given, _ in READ])], env=env,
                       cwd=BACKEND, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    for (given, read), seen in zip(READ, json.loads(r.stdout), strict=True):
        assert tuple(seen) == read, given


def test_the_words_are_the_country_datas():
    assert (config.SWITCH_OFF, config.SWITCH_ON) == (refresh._OFF, refresh._ON)
    assert config.SWITCH_OFF == ("0", "false", "no", "off")


def test_the_job_says_each_value_it_does_not_know_when_it_starts(fresh_db, monkeypatch):
    said = _Heard()
    monkeypatch.setattr(upkeep, "log", said)
    monkeypatch.setattr(settings, "UPKEEP", True)
    monkeypatch.setattr(settings, "SWITCHES_NOT_KNOWN", {"UPKEEP": "enabled", "NIGHTLY_RECOMPUTE": " nope "})
    monkeypatch.setattr(upkeep.Job, "run_once", lambda self, now=None: None)
    upkeep.start()
    try:
        assert upkeep.wait_for_a_run(5)
        upkeep.start()                                  # it runs: not started again, nothing said again
    finally:
        upkeep.stop()
    assert said.records == [("WARNING", _said("UPKEEP", "enabled"), None),
                            ("WARNING", _said("NIGHTLY_RECOMPUTE", " nope "), None)]


def test_with_the_job_off_nothing_is_said(monkeypatch):
    said = _Heard()
    monkeypatch.setattr(upkeep, "log", said)
    monkeypatch.setattr(settings, "UPKEEP", False)
    monkeypatch.setattr(settings, "SWITCHES_NOT_KNOWN", {"NIGHTLY_RECOMPUTE": "maybe"})
    upkeep.start()
    assert not upkeep.running() and said.records == []


def test_nothing_is_said_of_a_value_it_knows(fresh_db, monkeypatch):
    """The suite's own switches - UPKEEP=0, NIGHTLY_RECOMPUTE=0 (conftest) - are off words: nothing kept."""
    assert settings.SWITCHES_NOT_KNOWN == {}
    said = _Heard()
    monkeypatch.setattr(upkeep, "log", said)
    monkeypatch.setattr(settings, "UPKEEP", True)
    monkeypatch.setattr(upkeep.Job, "run_once", lambda self, now=None: None)
    upkeep.start()
    try:
        assert upkeep.wait_for_a_run(5)
    finally:
        upkeep.stop()
    assert said.records == []


# --- the documents ----------------------------------------------------------------------------------------
def _text(path: Path) -> str:
    """A document, its lines joined - its wrapping is not what is held."""
    return " ".join(path.read_text(encoding="utf-8").split())


def _comments(path: Path) -> str:
    """An .env.example, each line's leading "#" taken off and the lines joined."""
    lines = [re.sub(r"^#", "", line) for line in path.read_text(encoding="utf-8").splitlines()]
    return " ".join(" ".join(lines).split())


def test_the_root_env_example_names_both_settings_compose_passes():
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    for line in ("# NIGHTLY_RECOMPUTE=1", "# NIGHTLY_RECOMPUTE_AT=02:00"):
        assert re.search(rf"^{re.escape(line)}$", example, re.M), line
    said = _comments(ROOT / ".env.example")
    assert ("Once a night the backend recomputes every organisation's scores, as Recompute does, at "
            "NIGHTLY_RECOMPUTE_AT (HH:MM, 24-hour) by the container's clock - UTC: neither "
            "backend/Dockerfile nor docker-compose.yml sets a time zone, and a TZ in this file does not "
            "reach the container. 0 (or false / no / off) = never; any other value is taken as on, and said "
            "in the log. NIGHTLY_RECOMPUTE=1 NIGHTLY_RECOMPUTE_AT=02:00") in said
    # held to the files: compose passes the two (with the app's defaults), no TZ and no env file; the image
    # sets no TZ
    backend = _services()["backend"]
    assert (backend["environment"]["NIGHTLY_RECOMPUTE"], backend["environment"]["NIGHTLY_RECOMPUTE_AT"]) == \
        ("${NIGHTLY_RECOMPUTE:-1}", "${NIGHTLY_RECOMPUTE_AT:-02:00}")
    assert "TZ" not in backend["environment"] and "env_file" not in backend
    dockerfile = (BACKEND / "Dockerfile").read_text(encoding="utf-8")
    assert not re.search(r"\bTZ\b", dockerfile)


def test_the_backend_env_example_and_the_guides_say_the_off_words():
    example = _comments(BACKEND / ".env.example")
    assert ("On unless 0 / false / no / off - off only for the tests (without it none of that happens); "
            "another value is taken as on, and said in the log when the job starts. UPKEEP=1") in example
    assert ("On unless 0 / false / no / off (and off with UPKEEP; another value is taken as on, and said in "
            "the log when the job starts); a bad time is said in the log and 02:00 used.") in example
    guide = _text(ROOT / "docs" / "Administration.md")
    assert ("`UPKEEP` turns the job off (`0`, `false`, `no`, `off`; another value is taken as on, and the "
            "log says so when the job starts). That is only for the tests: without it nothing above "
            "happens.") in guide
    security = _text(ROOT / "SECURITY.md")
    assert "(`UPKEEP`, `PORTAL_UPKEEP` - on unless 0 / false / no / off; off only in the tests)" in security
