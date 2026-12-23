"""The answer's schema - what a draft from Claude is (Phase 9c, K5 - PLAN_PHASE9C_BUILD.md 5.4; the gate's
3.2; CP-15).

`SCHEMA`: the JSON schema sent with every draft's request (`output_config.format`, claude.draft_request), so
that the answer is one JSON object of these fields and no other: `subject`, `sender_role`, `greeting` (written
with no name - our frame adds the person's first name), `paragraphs` (a list of texts), `button_label`,
`sign_off` - all required - and `red_flags` (a list of texts), optional, as the gate's 3.2 has it ("and,
optionally, red flags"); `additionalProperties: false`. Read only: callers send it as it is.

Structured outputs take no length limit and no complex array limit (the Claude API reference, "JSON Schema
Limitations"), so none is in the schema: the counts and the caps below are the output gate's (gate.py),
checked on what is left after its stripping. `FIELDS`: a gated draft's fields, in this order - what
ai_drafts.content holds (red_flags an empty list when none were given) and what the console's `Draft` shape
reads (5.6).
"""
from __future__ import annotations

TEXTS = ("subject", "sender_role", "greeting", "button_label", "sign_off")    # each one text
LISTS = ("paragraphs", "red_flags")                                           # each a list of texts
REQUIRED = ("subject", "sender_role", "greeting", "paragraphs", "button_label", "sign_off")
OPTIONAL = ("red_flags",)
FIELDS = REQUIRED + OPTIONAL


def _property(name: str) -> dict:
    return {"type": "array", "items": {"type": "string"}} if name in LISTS else {"type": "string"}


SCHEMA = {
    "type": "object",
    "properties": {name: _property(name) for name in FIELDS},
    "required": list(REQUIRED),
    "additionalProperties": False,
}

# the output gate's counts and caps (CP-15): how many items a list may hold, and each text's length at most
# (in characters, on what the gate leaves) - for a list, each item's
PARAGRAPHS = (1, 4)
RED_FLAGS = (2, 5)              # when given; none given (left out, or an empty list) is none
CAPS = {"subject": 120, "sender_role": 60, "greeting": 60, "paragraphs": 600, "button_label": 40,
        "sign_off": 80, "red_flags": 160}
