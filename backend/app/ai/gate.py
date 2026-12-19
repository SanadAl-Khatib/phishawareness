"""The output gate - what of Claude's answer may be kept (Phase 9c, K5 - PLAN_PHASE9C_BUILD.md 5.4; the gate's
3.2 and 4.4; SR-14, CP-15).

Every draft passes here before it is stored - Claude's, and the simulated provider's too (simulated.py) - and
a draft that fails is stored "failed" with the rule's name (`GateFailed.kind`, ai_drafts.error_kind) and never
reaches approval. `check(content)`: the gated draft - the answer's fields (schema.FIELDS, in that order;
red_flags an empty list when none were given) - or GateFailed. In this order:

1. the schema: one object; every required field, no other; each text a text, each list a list of texts
   (an answer's own key is never named in the kind: "extra");
2. the counts (schema.PARAGRAPHS, schema.RED_FLAGS): no item is ever dropped - an emptied one fails the draft
   (5.) - so the counts on what is left are the counts given, checked first;
3. a text far over its cap - more than RAW_TIMES its cap - fails before any cleaning (it bounds the work);
4. NUL anywhere fails the draft (Postgres cannot store it);
5. each text cleaned (`clean`) - and a text emptied by it fails the draft;
6. the length caps (schema.CAPS), on what is left.

`clean(text)`: the stripping, repeated until nothing changes (at most MAX_PASSES passes; a text that has not
settled by then fails the draft as "unstable"). One pass, in order:

- NFKC first - it maps the fullwidth and compatibility forms (dots, "@", digits, letters) to their plain ones
  -, then U+3002 and U+FF61, the two ideographic full stops NFKC leaves (it maps U+FF61 to U+3002), to "."
  (SR-14): what a browser would read as a domain's dot is a dot here too;
- control, bidi and zero-width characters removed: a line break or a tab becomes a space, every other
  character of Unicode's categories Cc (control), Cf (format - the bidi controls U+202A-202E, U+2066-2069,
  U+200E-200F and U+061C, the zero-width U+200B-200D, U+2060 and U+FEFF, the soft hyphen, the tag
  characters), Cs (a lone surrogate), Co (private use) and Cn (unassigned) is removed, and so are the
  variation selectors (N3331: wider than the plan's named ranges - the safe side);
- HTML tags (`<` then a letter, `/`, `!` or `?`, up to the next `>`) stripped, then any angle bracket left;
  character references (`&name;`, `&#64;`, `&#x40;`, the numeric ones with or without their `;`) stripped,
  never decoded - so none can make an address;
- template braces `{{`, `}}`, `{%`, `%}` stripped;
- every address stripped, with what follows it up to the next space: a scheme without `//` of those a link
  can open (mailto, tel, sms, data, javascript, file, ... - only when something follows its colon, so "the
  data: figures" stays); any scheme `[a-z][a-z0-9+.-]*:` followed by a slash or a backslash (a browser reads
  `http:/x` and `http:\\x` as `http://x`); `www.`; a token holding an "@" (every email address); an IPv6
  literal (with "::" or eight groups, bracketed or not, with its port) and an IPv4 one (four short numbers,
  which slip under the phone rule); a domain - labels of letters (any script's - an IDN written in its own
  letters is a domain too, N3331), digits, `-` and `_`, then a TLD of two or more letters or an `xn--` label;
  a phone-like number - a run of digits (any script's) and the separators space ( ) . + - holding 7 or more
  digits;
- spaces collapsed, the ends trimmed.

The patterns are written so that each tries only where a token starts, so a long text costs linear time.
"""
from __future__ import annotations

import re
import unicodedata

from app.ai import schema

SCHEMA, COUNT, LENGTH, NUL, EMPTIED, UNSTABLE = "schema", "count", "length", "nul", "emptied", "unstable"
EXTRA = "extra"                 # a field not in the schema, never named by its own key
RAW_TIMES = 4                   # a text longer than this many times its cap fails before any cleaning
MAX_PASSES = 20                 # passes of the stripping before a text that keeps changing fails


class GateFailed(Exception):
    """A draft the gate refused: the rule (SCHEMA, COUNT, LENGTH, NUL, EMPTIED, UNSTABLE) and the field."""

    def __init__(self, rule: str, field: str | None = None):
        self.rule = rule
        self.field = field
        super().__init__(self.kind)

    @property
    def kind(self) -> str:
        """What the draft row keeps (ai_drafts.error_kind, String(40)): `gate_<rule>` or
        `gate_<rule>:<field>`."""
        return f"gate_{self.rule}" + (f":{self.field}" if self.field else "")


# --- the characters -----------------------------------------------------------------------------------------
_DOTS = {0x3002: ".", 0xFF61: "."}
_AS_SPACE = frozenset(["\t", "\n", "\x0b", "\x0c", "\r", chr(0x85), chr(0x2028), chr(0x2029)])
_VARIATION = frozenset([*map(chr, range(0xFE00, 0xFE10)), *map(chr, range(0xE0100, 0xE01F0))])


def _visible(text: str) -> str:
    out = []
    for ch in text:
        if ch in _AS_SPACE:
            out.append(" ")
        elif unicodedata.category(ch)[0] != "C" and ch not in _VARIATION:
            out.append(ch)
    return "".join(out)


# --- the patterns -------------------------------------------------------------------------------------------
_TAG = re.compile(r"<[A-Za-z/!?][^<>]*>")
_ANGLE = re.compile(r"[<>]")
_REFERENCE = re.compile(r"&(?:#[0-9]+;?|#[xX][0-9a-fA-F]+;?|[A-Za-z][A-Za-z0-9]*;)")
_BRACES = re.compile(r"\{\{|\}\}|\{%|%\}")

_NOT_IN_A_SCHEME = r"(?<![a-z0-9+.\-])"
NAMED_SCHEMES = ("mailto", "tel", "sms", "data", "javascript", "file", "vbscript", "callto", "sip", "sips",
                 "im", "xmpp", "skype", "facetime", "whatsapp", "intent", "blob", "magnet", "geo")
_SCHEME_NAMED = re.compile(_NOT_IN_A_SCHEME + r"(?:" + "|".join(NAMED_SCHEMES) + r"):\S+", re.IGNORECASE)
_SCHEME_SLASH = re.compile(_NOT_IN_A_SCHEME + r"[a-z][a-z0-9+.\-]*:[/\\]\S*", re.IGNORECASE)
_WWW = re.compile(r"www\.\S*", re.IGNORECASE)
_AT = re.compile(r"(?<!\S)[^\s@]*@\S*")
_IPV6 = re.compile(r"\[?(?<![0-9a-z:.])[0-9a-f:.]*(?:::|(?:[0-9a-f]{1,4}:){7}[0-9a-f]{1,4})[0-9a-f:.]*\]?"
                   r"(?::[0-9]{1,5})?", re.IGNORECASE)
_IPV4 = re.compile(r"(?<!\d)\d{1,3}(?:\.\d{1,3}){3}(?::\d{1,5})?(?!\d)")
_LABEL = r"[^\W_](?:[\w-]*[^\W_])?"
_DOMAIN = re.compile(r"(?<![\w.\-])(?:" + _LABEL + r"\.)+(?:xn--[a-z0-9\-]+|[^\W\d_]{2,63})(?![\w\-])\S*",
                     re.IGNORECASE)
_PHONE = re.compile(r"[+(]?\d(?:[ ().+\-]*\d)*")
PHONE_DIGITS = 7
_SPACES = re.compile(r"\s+")


def _phone(match: re.Match) -> str:
    return "" if sum(ch.isdecimal() for ch in match.group()) >= PHONE_DIGITS else match.group()


def _one_pass(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_DOTS)
    text = _visible(text)
    text = _ANGLE.sub("", _TAG.sub("", text))
    text = _REFERENCE.sub("", text)
    text = _BRACES.sub("", text)
    for pattern in (_SCHEME_NAMED, _SCHEME_SLASH, _WWW, _AT, _IPV6, _IPV4, _DOMAIN):
        text = pattern.sub("", text)
    text = _PHONE.sub(_phone, text)
    return _SPACES.sub(" ", text).strip()


class Unsettled(ValueError):
    """A text the stripping kept changing for MAX_PASSES passes."""


def clean(text: str) -> str:
    """`text` as the gate leaves it - the stripping repeated until nothing changes."""
    for _ in range(MAX_PASSES):
        after = _one_pass(text)
        if after == text:
            return text
        text = after
    raise Unsettled(f"still changing after {MAX_PASSES} passes")


# --- the draft ----------------------------------------------------------------------------------------------
def _shape(content) -> None:
    if not isinstance(content, dict):
        raise GateFailed(SCHEMA)
    if any(name not in schema.FIELDS for name in content):
        raise GateFailed(SCHEMA, EXTRA)
    for name in schema.REQUIRED:
        if name not in content:
            raise GateFailed(SCHEMA, name)
    for name, value in content.items():
        if name in schema.LISTS:
            if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
                raise GateFailed(SCHEMA, name)
        elif not isinstance(value, str):
            raise GateFailed(SCHEMA, name)


def _counted(name: str, items: list) -> None:
    low, high = schema.PARAGRAPHS if name == "paragraphs" else schema.RED_FLAGS
    if name == "red_flags" and not items:
        return                                  # none given
    if not low <= len(items) <= high:
        raise GateFailed(COUNT, name)


def _texts(content: dict):
    """(field, text) for every text of the draft, a list's items one by one."""
    for name in schema.FIELDS:
        value = content.get(name, [])
        for text in (value if name in schema.LISTS else [value]):
            yield name, text


def _cleaned(name: str, text: str) -> str:
    try:
        left = clean(text)
    except Unsettled:
        raise GateFailed(UNSTABLE, name) from None
    if not left:
        raise GateFailed(EMPTIED, name)
    if len(left) > schema.CAPS[name]:
        raise GateFailed(LENGTH, name)
    return left


def check(content) -> dict:
    """The gated draft of `content` (an answer's parsed JSON) - or GateFailed, naming its rule and field."""
    _shape(content)
    for name in schema.LISTS:
        if name in content:
            _counted(name, content[name])
    for name, text in _texts(content):
        if len(text) > RAW_TIMES * schema.CAPS[name]:
            raise GateFailed(LENGTH, name)
    for name, text in _texts(content):
        if "\x00" in text:
            raise GateFailed(NUL, name)
    gated = {}
    for name in schema.FIELDS:
        value = content.get(name, [])
        if name in schema.LISTS:
            gated[name] = [_cleaned(name, item) for item in value]
        else:
            gated[name] = _cleaned(name, value)
    return gated
