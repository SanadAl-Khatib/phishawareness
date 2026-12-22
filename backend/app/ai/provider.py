"""The install's AI provider as the code knows it, with no call to it (Phase 9c, K3-K4 -
PLAN_PHASE9C_BUILD.md 5.3 and 5.5).

`MODELS`: the models the super administrator may choose (decision 6, the user's "Opus 5.5 + Sonnet 5.5"; the
5.6 of each since 22 Dec 2026, the user's yes - F-a, N3541: both take the draft's request as it is), the
first the default - the one a new row starts with (models.AI_DEFAULT_MODEL). `DEFAULTS`: the form as it
stands before any save - read from the model's own column defaults, so the two never differ.

`BOUNDS`: each cap's lowest and highest value (N3106) - people per run 1 to PER_RUN_CEILING (10, a ceiling
in code: a run never reaches more, whatever is stored), drafts a day 1-200, US cents a day 200-2000: the
dollar cap's floor is $2.00 (K-f-2, N3371 - N3106 said $0.10), as one draft's worst case (caps.py, N3107) is
about $1.00 with no event, $1.02 with the demo's four and $1.38 with ten at their longest in Latin letters
(cost.worst_case; N3598) - a cap under it refused every draft for ever while the Test call still passed. Ten
at their longest in Chinese ones come to about $2.03: a cap at the floor refuses that one draft, and says to
raise it.

`key_problem(value)`: what is wrong with a key typed in (SR-11), or None - accepted only in an API key's
form: `sk-ant-api`, two digits, `-`, or `sk-ant-usr-`, then 80-300 characters of [A-Za-z0-9_-]. The second
is the Claude Console's API key linked to a user account (K-h, N3450): seen on 20 Dec 2026 under Settings >
Keys > API keys, the form the Console now issues ("A key acts as the user or service account it's linked
to"), `sk-ant-usr-` then about 95 characters with dashes and underscores inside - the save refused it until
then. Anthropic's SDK 2.x sends the key as `Authorization: Bearer`, so another kind of credential pasted here
(an OAuth token, an Admin key) would be sent as one: every other `sk-ant-` kind is refused as not an API key.
A value of an API key's kind (`sk-ant-api...`, `sk-ant-usr...`) out of its form is malformed: its message
says how a key looks (N3451).

`utc_day(now)`: the day the day counts (`ai_days`) are kept by - the UTC day, as the country lookup's (N3108).

`drafts_on()`: the switch AI_DRAFTS (config.py; N3127) - on only when unset or an on word, any other value
off. A value that is neither an on nor an off word is said once, the first time the process reads the
switch (N3167): the AI provider's status reads it, and so does every call (K6).
"""
from __future__ import annotations

import re
import threading
import unicodedata
from datetime import date, datetime, timezone

from app.config import settings
from app.db import models as m
from app.logging_config import get_logger

log = get_logger(__name__)

MODELS = (("claude-sonnet-5-5", "Claude Sonnet 5.5"),      # the default (the user's choice; F-a, N3535)
          ("claude-sonnet-5-6", "Claude Sonnet 5.6"),
          ("claude-opus-5-5", "Claude Opus 5.5"),
          ("claude-opus-5-6", "Claude Opus 5.6"))          # its account keeps 30 days of data, else a 400
CAPS = ("per_run_cap", "daily_draft_cap", "daily_cost_cap_cents")
PER_RUN_CEILING = 10                  # people a run reaches at most, whatever the cap says (decision 7)
BOUNDS = {"per_run_cap": (1, PER_RUN_CEILING), "daily_draft_cap": (1, 200),
          "daily_cost_cap_cents": (200, 2000)}       # $2.00 at least: one draft's worst case fits (N3371)
TICKED_MAX = 500                      # organisations one save may tick (one IN list on SQLite)


def _column_default(name: str):
    return m.AIProvider.__table__.c[name].default.arg


DEFAULTS = {"model": _column_default("model"), **{name: _column_default(name) for name in CAPS}}

ANTHROPIC_PREFIX = "sk-ant-"
API_KINDS = ("api", "usr")            # after sk-ant-: the API key's kind, the user-linked one's (N3450)
KEY_FORM = re.compile(r"sk-ant-(?:api[0-9]{2}|usr)-[A-Za-z0-9_-]{80,300}")
SPACES, NOT_AN_API_KEY, MALFORMED = "spaces", "not_an_api_key", "malformed"


def key_problem(value: str) -> str | None:
    """What is wrong with `value` as the install's Claude key, or None: SPACES - a space, a line break or
    another invisible character (Unicode's separators and control, format, unassigned and private-use
    characters - categories Z and C) anywhere in it; NOT_AN_API_KEY - another kind of Anthropic credential
    (`sk-ant-` followed by neither `api` nor `usr`); MALFORMED - anything else not in an API key's form.
    Nothing of the value is ever said: the caller answers with a sentence of its own."""
    if any(ch.isspace() or unicodedata.category(ch)[0] in "ZC" for ch in value):
        return SPACES
    if value.startswith(ANTHROPIC_PREFIX) and not value.startswith(
            tuple(ANTHROPIC_PREFIX + kind for kind in API_KINDS)):
        return NOT_AN_API_KEY
    return None if KEY_FORM.fullmatch(value) else MALFORMED


def utc_day(now: datetime) -> date:
    """The day `now` counts on: its UTC day (N3108)."""
    return now.astimezone(timezone.utc).date()

_switch_lock = threading.Lock()
_switch_said = False          # whether a value not known has been said in this process


def drafts_on() -> bool:
    """Whether calls to Claude may be made at all (AI_DRAFTS). A value that is neither an on nor an off word
    is off - and said once, as a WARNING, the first time it is read."""
    global _switch_said
    if settings.AI_DRAFTS_NOT_KNOWN is not None and not _switch_said:
        with _switch_lock:
            if not _switch_said:
                _switch_said = True
                log.warning("AI_DRAFTS=%r is neither an on nor an off word - Claude's drafts, its Test call "
                            "and its sample drafts are off (unset, 1, true, yes or on turns them on; 0, "
                            "false, no or off turns them off)", settings.AI_DRAFTS_NOT_KNOWN)
    return settings.AI_DRAFTS
