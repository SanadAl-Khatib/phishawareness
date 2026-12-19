"""The install's AI provider as the code knows it, with no call to it (Phase 9c, K3-K4 -
PLAN_PHASE9C_BUILD.md 5.3 and 5.5).

`drafts_on()`: the switch AI_DRAFTS (config.py; N3127) - on only when unset or an on word, any other value
off. A value that is neither an on nor an off word is said once, the first time the process reads the
switch (N3167): the AI provider's status reads it, and so does every call (K6).
"""
from __future__ import annotations

import threading

from app.config import settings
from app.logging_config import get_logger

log = get_logger(__name__)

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
