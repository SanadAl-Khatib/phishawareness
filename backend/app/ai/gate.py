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
  characters), Cs (a lone surrogate), Co (private use) and Cn (unassigned) is removed, and so is every
  Default_Ignorable_Code_Point - the variation selectors, the Mongolian free ones included, the combining
  grapheme joiner, the Khmer inherent vowels, the Hangul fillers (N3331: wider than the plan's named ranges
  - the safe side; N3360); a combining mark that follows no letter is removed too (N3361);
- HTML tags (`<` then a letter, `/`, `!` or `?`, up to the next `>`) stripped, then any angle bracket left;
  character references (`&name;`, `&#64;`, `&#x40;`, the numeric ones with or without their `;`) and
  percent-escapes (`%2E`, `%E3%80%82` - "%" and two hex digits, N3365) stripped, never decoded - so none can
  make an address;
- template braces `{{`, `}}`, `{%`, `%}` stripped;
- every address stripped, with what follows it up to the next space: a scheme without `//` of those a link can
  open (http, https, ws, wss and ftp - a browser reads `https:host` as `https://host`, N3365 -, mailto, tel,
  sms, data, javascript, file, ... - only when something follows its colon, so "the data: figures" and "the
  https: prefix" stay); any scheme `[a-z][a-z0-9+.-]*:` followed by a slash or a backslash (a browser reads
  `http:/x` and `http:\\x` as `http://x`) - each scheme with any run of digits, `.`, `+` and `-` before it
  (N3339: "...javascript:", "-mailto:"); `www.`; a token holding an "@" (every email address); an IPv6 literal
  (with "::" or eight groups, bracketed or not, with its port) and an IPv4 one (four short numbers, which slip
  under the phone rule); a domain - a run of letters (any script's, with their marks - an IDN written in its
  own letters is a domain too, N3331, N3362), digits, `.`, `-` and `_` in which a part between two dots, or
  after the last, reads as a TLD (it starts with a label of two to 63 letters, digits and marks that starts
  with a letter - "com", "xn--p1ai", and "com-", "com2", "c0m" too) and the last part before it that is not
  empty holds a letter or a digit (N3363: "evil-.com", "evil..com"): stripped from where the run starts,
  whatever starts it (N3339: "...evil.com", "_dmarc.example.com", "x-.evil.com"); a phone-like number - a run
  of digits (any script's) and separators holding 7 or more digits: a space ( ) . + as before, every dash and
  underscore, the minus signs, the slashes, the middle dots (PHONE_SEPARATORS, N3364);
- spaces collapsed, the ends trimmed.

A long text costs linear time (N3339 kept it): each pattern tries only where a run of the characters it reads
starts - a scheme's run of letters, digits, `+`, `.` and `-` once, whatever leads it - and the domain rule is
no pattern but one pass over each token's runs, split at their dots, each part's label read once.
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
# Unicode's Default_Ignorable_Code_Point (DerivedCoreProperties.txt 15.0.0, the version of this Python's
# unicodedata; 16.0 and 17.0 list the same ranges): invisible by definition, whatever their category - the
# variation selectors (FE00-FE0F, E0100-E01EF and the Mongolian free ones, 180B-180D and 180F), the combining
# grapheme joiner (034F), the Khmer inherent vowels (17B4-17B5), the Hangul fillers, ... A browser drops them
# from a host, so they could hide a domain, an IP literal or a phone number from the rules (N3360).
IGNORABLE_RANGES = ((0x00AD, 0x00AD), (0x034F, 0x034F), (0x061C, 0x061C), (0x115F, 0x1160), (0x17B4, 0x17B5),
                    (0x180B, 0x180F), (0x200B, 0x200F), (0x202A, 0x202E), (0x2060, 0x206F), (0x3164, 0x3164),
                    (0xFE00, 0xFE0F), (0xFEFF, 0xFEFF), (0xFFA0, 0xFFA0), (0xFFF0, 0xFFF8),
                    (0x1BCA0, 0x1BCA3), (0x1D173, 0x1D17A), (0xE0000, 0xE0FFF))
_IGNORABLE = frozenset(chr(c) for low, high in IGNORABLE_RANGES for c in range(low, high + 1))


def _is_mark(ch: str) -> bool:
    return unicodedata.category(ch)[0] == "M"


def _visible(text: str) -> str:
    """`text` without what cannot be seen - and without a combining mark that follows no letter (N3361): after
    a digit, a dot, a space or at the start a mark can only hide what is around it (a keycap's U+20E3 on each
    digit of a phone number)."""
    out = []
    after_letter = False                    # the last character kept is a letter (or one of its marks)
    for ch in text:
        if ch in _AS_SPACE:
            out.append(" ")
            after_letter = False
            continue
        if ch in _IGNORABLE:
            continue
        kind = unicodedata.category(ch)[0]
        if kind == "C":
            continue
        if kind == "M":
            if after_letter:
                out.append(ch)
            continue
        out.append(ch)
        after_letter = ch.isalpha()
    return "".join(out)


# --- the patterns -------------------------------------------------------------------------------------------
_TAG = re.compile(r"<[A-Za-z/!?][^<>]*>")
_ANGLE = re.compile(r"[<>]")
_REFERENCE = re.compile(r"&(?:#[0-9]+;?|#[xX][0-9a-fA-F]+;?|[A-Za-z][A-Za-z0-9]*;)")
_PERCENT = re.compile(r"%[0-9A-Fa-f]{2}")
_BRACES = re.compile(r"\{\{|\}\}|\{%|%\}")

_NOT_IN_A_SCHEME = r"(?<![a-z0-9+.\-])"
# the WHATWG special schemes first (N3365): a browser reads "https:host" as "https://host", and decodes its
# host
NAMED_SCHEMES = ("http", "https", "ws", "wss", "ftp",
                 "mailto", "tel", "sms", "data", "javascript", "file", "vbscript", "callto", "sip", "sips",
                 "im", "xmpp", "skype", "facetime", "whatsapp", "intent", "blob", "magnet", "geo")
_LEADING = r"[0-9+.\-]*"               # what may lead a scheme in its own run, stripped with it (N3339)
_SCHEME_NAMED = re.compile(_NOT_IN_A_SCHEME + _LEADING + r"(?:" + "|".join(NAMED_SCHEMES) + r"):\S+",
                           re.IGNORECASE)
_SCHEME_SLASH = re.compile(_NOT_IN_A_SCHEME + _LEADING + r"[a-z][a-z0-9+.\-]*:[/\\]\S*", re.IGNORECASE)
_WWW = re.compile(r"www\.\S*", re.IGNORECASE)
_AT = re.compile(r"(?<!\S)[^\s@]*@\S*")
_IPV6 = re.compile(r"\[?(?<![0-9a-z:.])[0-9a-f:.]*(?:::|(?:[0-9a-f]{1,4}:){7}[0-9a-f]{1,4})[0-9a-f:.]*\]?"
                   r"(?::[0-9]{1,5})?", re.IGNORECASE)
_IPV4 = re.compile(r"(?<!\d)\d{1,3}(?:\.\d{1,3}){3}(?::\d{1,5})?(?!\d)")
_TOKEN = re.compile(r"\S+")
TLD_LETTERS = (2, 63)
# what a reader takes for a gap between a number's digit groups (N3364): a space, a bracket, "." and "+" as
# before; every dash (Unicode's Pd - UnicodeData.txt 15.0.0, this Python's, and 16.0's U+10D6E) and every
# connector (Pc - the underscores); the minus signs, the slashes and the middle dots that NFKC leaves as they
# are (it maps U+207B, U+208B to U+2212, U+FF0F to "/", U+0387 to U+00B7, U+FF65 to U+30FB). Never a comma
# ("1,250,000 dollars") nor a colon (a time).
PHONE_SEPARATORS = frozenset(" ().+" + "".join(map(chr, (
    0x002D, 0x058A, 0x05BE, 0x1400, 0x1806, 0x2010, 0x2011, 0x2012, 0x2013, 0x2014, 0x2015, 0x2E17,   # Pd
    0x2E1A, 0x2E3A, 0x2E3B, 0x2E40, 0x2E5D, 0x301C, 0x3030, 0x30A0, 0xFE31, 0xFE32, 0xFE58, 0xFE63,
    0xFF0D, 0x10D6E, 0x10EAD,
    0x005F, 0x203F, 0x2040, 0x2054, 0xFE33, 0xFE34, 0xFE4D, 0xFE4E, 0xFE4F, 0xFF3F,                   # Pc
    0x2212, 0x02D7, 0x2796,                                                          # the minus signs
    0x002F, 0x2044, 0x2215, 0x29F8,                                                  # the slashes
    0x00B7, 0x2022, 0x2027, 0x2219, 0x22C5, 0x30FB))))                               # the middle dots
_PHONE = re.compile(r"[+(]?\d(?:[" + "".join(map(re.escape, sorted(PHONE_SEPARATORS))) + r"]*\d)*")
PHONE_DIGITS = 7
_SPACES = re.compile(r"\s+")


def _in_run(ch: str) -> bool:
    """A domain's character: a letter, a digit, ".", "-", "_" - or a combining mark, which `_visible` leaves
    only after a letter (a vowel sign, a virama, an accent NFKC cannot compose - N3362)."""
    return ch.isalnum() or ch in "._-" or _is_mark(ch)


def _runs(token: str):
    """(start, run) for each run of a domain's characters in `token`, in order."""
    start = None
    for i, ch in enumerate(token):
        if _in_run(ch):
            if start is None:
                start = i
        elif start is not None:
            yield start, token[start:i]
            start = None
    if start is not None:
        yield start, token[start:]


def _label(part: str) -> int:
    """How long the label that leads `part` is: its letters, digits and marks from the start - 0 when it does
    not start with a letter."""
    if not part[:1].isalpha():
        return 0
    n = 1
    while n < len(part) and (part[n].isalnum() or _is_mark(part[n])):
        n += 1
    return n


def _is_tld(part: str) -> bool:
    """A part after a dot that reads as a TLD: a label of 2 to 63 that starts with a letter, whatever follows
    it ("com", "xn--p1ai", a script's own letters with their marks - and "com-", "com_", "com2", "c0m" -
    N3363)."""
    return TLD_LETTERS[0] <= _label(part) <= TLD_LETTERS[1]


def _holds_domain(run: str) -> bool:
    """A run of a domain's characters holds a domain: some part after a dot reads as a TLD and the last part
    before it that is not empty holds a letter or a digit ("evil.com", "evil-.com", "evil_.com", "evil..com";
    not ".NET", "-.com" - N3363)."""
    before = None                           # the last part that is not empty
    for n, part in enumerate(run.split(".")):
        if n and before is not None and _is_tld(part) and any(ch.isalnum() for ch in before):
            return True
        if part:
            before = part
    return False


def _no_domain(match: re.Match) -> str:
    """The token without its first run that holds a domain, nor anything after it."""
    token = match.group()
    for start, run in _runs(token):
        if _holds_domain(run):
            return token[:start]
    return token


def _phone(match: re.Match) -> str:
    return "" if sum(ch.isdecimal() for ch in match.group()) >= PHONE_DIGITS else match.group()


def _one_pass(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_DOTS)
    text = _visible(text)
    text = _ANGLE.sub("", _TAG.sub("", text))
    text = _REFERENCE.sub("", text)
    text = _PERCENT.sub("", text)
    text = _BRACES.sub("", text)
    for pattern in (_SCHEME_NAMED, _SCHEME_SLASH, _WWW, _AT, _IPV6, _IPV4):
        text = pattern.sub("", text)
    text = _TOKEN.sub(_no_domain, text)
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
