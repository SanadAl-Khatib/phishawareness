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
3. a text far over its cap - more than RAW_TIMES its cap, or its NFKC form so (N3380: U+FDFA is 18
   characters there) - fails before any cleaning (it bounds the work);
4. NUL anywhere fails the draft (Postgres cannot store it);
5. each text cleaned (`clean`) - and a text emptied by it fails the draft;
6. the length caps (schema.CAPS), on what is left.

`clean(text)`: the stripping, repeated until nothing changes (at most MAX_PASSES passes; a text that has not
settled by then fails the draft as "unstable"). One pass, in order:

- NFKC first - it maps the fullwidth and compatibility forms (dots, "@", digits, letters) to their plain ones
  - but for the fullwidth full stop U+FF0E, which is kept for the next rule (`normalized`);
- control, bidi and zero-width characters removed: a line break or a tab becomes a space, every other
  character of Unicode's categories Cc (control), Cf (format - the bidi controls U+202A-202E, U+2066-2069,
  U+200E-200F and U+061C, the zero-width U+200B-200D, U+2060 and U+FEFF, the soft hyphen, the tag
  characters), Cs (a lone surrogate), Co (private use) and Cn (unassigned) is removed, and so is every
  Default_Ignorable_Code_Point - the variation selectors, the Mongolian free ones included, the combining
  grapheme joiner, the Khmer inherent vowels, the Hangul fillers (N3331: wider than the plan's named ranges
  - the safe side; N3360); a combining mark that follows no letter is removed too (N3361);
- HTML tags (`<` then a letter, `/`, `!` or `?`, up to the next `>`) stripped, then any angle bracket left;
  character references (`&name;`, `&#64;`, `&#x40;`, the numeric ones with or without their `;`, and the
  named ones HTML5 reads without it - LEGACY_REFERENCES, "&nbsp", "&lt", N3435) and
  percent-escapes (`%2E`, `%E3%80%82` - "%" and two hex digits, N3365) stripped, never decoded - so none can
  make an address -, and template braces `{{`, `}}`, `{%`, `%}`: these three again until none is left, at
  most MARKUP_ROUNDS rounds a pass - the rest is the next pass's (N3381: a reference nested 19 deep took 19
  passes; N3401, K-e3-3: a nest of braces unwrapped by a pair a round took 1,200 rounds in one pass);
- the CJK full stops - U+3002, U+FF61 (NFKC's U+3002) and U+FF0E - read as a domain's dot, written ".",
  where a browser would read one and a reader would too (SR-14). After a CJK letter (`_wide`) each is the
  full stop that ends a sentence in Japanese and Chinese - whatever follows it: a CJK word (no space after
  it), an acronym or a word in ASCII and a space, a KATAKANA MIDDLE DOT, an IDEOGRAPHIC COMMA, a bracket, the
  end (N3400, K-e3-1; N3430, gate-1: "...PC " and "...PC" + U+30FB emptied ja and zh drafts) - but before one
  of COMMON_TLDS written in lower case that ends there ("<CJK label>" U+3002 "com": an acronym that starts a
  sentence is written in capitals). After a letter or digit of no CJK script: a dot before an ASCII letter
  or digit ("evil" U+3002 "com", "10" U+3002 "0" ...), before a label that starts with a letter or digit of
  no CJK script and does not run into one (an IDN label before an ASCII TLD, a Hindi or Russian one), and
  before a CJK or Hangul word that STARTS with a TLD of CJK_TLDS - the longest that fits ("evil" U+3002 +
  the Chinese for "China", N3431, gate-5: a browser maps the stop to "." and the TLD is real; N3326, the
  eighth check's kh2-1: a reader splits a run of CJK letters into words, so "it-helpdesk" U+3002 + "China"
  + "to complete the verification" is an address and a sentence; N3480's whole word no more) - but after an
  ACRONYM, the label whole two to five ASCII capitals ("PDF", "HR", "VPN", "OA", "IT"), the stop ends a
  sentence whatever follows it (N3326, N3502; the seventh check's gate-1: "...PDF" U+3002 "the company
  requires ..."). Such a dot is BOUNDED (N3326): a space is put after the TLD word where a letter, a digit, a
  mark, "-" or "_" runs on from it (N3500), and before the label where a CJK letter or a CJK full stop that
  ends a sentence is glued to it (N3501; not before a combining mark, the CJK letter's own), so the domain
  rule strips the label and the TLD word alone, never the CJK text on either side. Before any other CJK
  word the stop ends a sentence. Not read as a dot, the costs: an IDN of CJK labels written with the stop
  (a reader reads two sentences), a TLD in capitals after a CJK label ("<CJK label>" U+3002 "COM"), an
  address whose label is an acronym ("ACME" U+3002 + "China", "IT" U+3002 + "the company" - after a CJK
  letter too, "<CJK label>IT" U+3002 + "China"); read as one, the costs on the safe side - the two cannot be
  told apart: a word that is no acronym (in lower or mixed case, one letter or more than five, with a
  digit, "-" or "_", a number, another script's) ending a sentence before one that starts with a CJK_TLDS
  word loses that word and the TLD word ("Windows 11" U+3002 + "network" + "security department will ..."
  keeps "Windows" and "security department will ..."); where the TLD word ends at a delimiter the domain
  rule's token goes on to the next space, as any address's ("...file" U+3002 "the company, today" loses ",
  today"; a path after the TLD word goes with it), and where a quotation mark or a bracket stands before
  the label its run goes back to the last space - in Chinese or Japanese the rest of the run either side (a
  zh paragraph quoting such an address is emptied: the draft fails);
- the defanged forms a person reads as an address - "[.]", "(dot)", "[at]", "(at)", "[:]", ... in any
  script's brackets, the ornate parentheses either way round among them (_DEFANGED, N3386, N3405, N3435), and
  in the quotation marks only glued between two letters or digits of no wide script, a CJK full stop in them
  only before a TLD of COMMON_TLDS in lower case ("evil" + guillemets round "." + "com" - _QUOTED, N3481, the
  seventh check's gate-2: a sentence boundary written with quotes and a quoted dot in prose keep their words;
  the cost, a quoted form with a space round it and one glued to a CJK letter are kept), "<label> dot <TLD>"
  with one of COMMON_TLDS after it where the label is an address's
  (a hyphen or a digit in it, or no word of PROSE_BEFORE_DOT: "the dot com bubble" stays - N3433) and
  "<label> . <TLD>" (N3434) - read as the dot, "@" or colon they stand for; but not a form with spaces round
  it that prose names a mark with ("a dot (.) where", "the colon (:) in", "Look (at) the" - the mark's name a
  whole word, N3435) nor one glued between two CJK letters (N3405);
- every address stripped, with what follows it up to the next space: a scheme without `//` of those a link can
  open (http, https, ws, wss and ftp - a browser reads `https:host` as `https://host`, N3365 -, mailto, tel,
  sms, data, javascript, file, ..., and the apps' - APP_SCHEMES and the "ms-" family, N3387 - only when
  something follows its colon, so "the data: figures" and "the https: prefix" stay); any scheme
  `[a-z][a-z0-9+.-]*:` followed by a slash or a backslash (a browser reads `http:/x` and `http:\\x` as
  `http://x`) - each scheme with any run of digits, `.`, `+` and `-` before it (N3339: "...javascript:",
  "-mailto:"); `www.`; a token holding an "@" (every email address); an IPv6 literal (with "::" or eight
  groups, bracketed or not, with its port) and an IPv4 one (four short numbers, which slip under the phone
  rule, and the WHATWG forms with a hex part - "0x7f.1", "0x0a000005", N3384 -, a dot lookalike a dot there
  too, N3403); a vanity number ("1-800-FLOWERS", "0800-HELPDESK", "(800) FLOWERS", "800 FLOWERS" - _VANITY,
  N3404, N3432: never an English number compound or count - "800-word", "+100 BONUS POINTS", "0800 HOURS",
  "1800 STAFF"); a domain - a run of
  letters (any script's, with their marks - an IDN written in its own letters is a domain too, N3331, N3362),
  digits, symbols and punctuation that are not ASCII (a browser opens "snowman.net" as an IDN host, N3383),
  `.`, `-` and `_` in which a part between two dots - or two dots: three are an ellipsis (N3385) -, or after
  the last, reads as a TLD (it starts with a label of two to 63 letters, digits and marks that starts with a
  letter - "com", "xn--p1ai", and "com-", "com2", "c0m" too) and the last part before it that is not empty
  holds a letter, a digit or such a symbol (N3363: "evil-.com", "evil..com"; a dot lookalike - DOT_LOOKALIKES,
  N3386 - is a dot here): stripped from where the run starts, whatever starts it (N3339: "...evil.com",
  "_dmarc.example.com", "x-.evil.com"); a phone-like number - a run of numbers (every character with a numeric
  value: any script's digits, the circled and dingbat ones, the CJK numerals - N3388) and gaps holding 7 or
  more numbers, each gap GLUED - no space in it: of characters that are no letter, number or mark nor of a
  comma's or a colon's kind nor a currency sign (every other symbol and punctuation mark, N3364's dashes,
  slashes and middle dots among them), of modifier letters and letters drawn as a dash, and marks - or SPACED:
  spaces and the joiners alone (JOINERS: the dashes, slashes, dots, brackets, lines and blanks a number is
  written with), so "2026 & 2027" and an amount beside its currency sign keep their figures (PHONE_SEPARATORS,
  DASH_LETTERS, N3388, N3402);
- spaces collapsed, the ends trimmed.

The time (N3339, N3381): each pattern tries only where a run of the characters it reads starts - a scheme's
run of letters, digits, `+`, `.` and `-` once, whatever leads it -, a scheme's letters are folded in ASCII
alone, and no Python loop reads a text character by character: each character's kind is read once and kept
(`_Table`), and the domain rule is one pattern over the kinds, each part read from its start once. So a pass
is linear, and so is each round of the markup's, at most MARKUP_ROUNDS a pass (N3401); the passes at most
MAX_PASSES - a text at most RAW_TIMES its cap (its NFKC form too) costs a few milliseconds at worst, and a
nest deeper than the rounds of all the passes fails the draft at once (the tests' slowest drafts: well under
a tenth of a second, ready or failed).
"""
from __future__ import annotations

import html.entities
import re
import unicodedata

from app.ai import schema

SCHEMA, COUNT, LENGTH, NUL, EMPTIED, UNSTABLE = "schema", "count", "length", "nul", "emptied", "unstable"
EXTRA = "extra"                 # a field not in the schema, never named by its own key
RAW_TIMES = 4                   # a text (or its NFKC form) over this many times its cap fails uncleaned
MAX_PASSES = 5                  # passes of the stripping before a text that keeps changing fails (N3381)
MARKUP_ROUNDS = 8               # the markup's rounds in a pass, at most - the rest is the next pass's (N3401)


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
# the CJK full stops (N3400): U+3002 IDEOGRAPHIC FULL STOP - NFKC's form of U+FF61, the halfwidth one - and
# U+FF0E FULLWIDTH FULL STOP, which NFKC would make "." and `normalized` keeps
CJK_STOPS = (chr(0x3002), chr(0xFF0E))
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
# The dots a reader takes for a domain's that NFKC leaves (N3386): of Unicode's confusables.txt (UTS #39 - as
# I know it; not fetched, no request leaves this PC; each name and category checked with unicodedata 15.0.0)
# the ones for FULL STOP that are no digit - SYRIAC SUPRALINEAR and SUBLINEAR FULL STOP, LISU LETTER TONE MYA
# TI, VAI FULL STOP, KHAROSHTHI PUNCTUATION DOT, MUSICAL SYMBOL COMBINING AUGMENTATION DOT -, and of those for
# MIDDLE DOT the ones no word writes inside it - BULLET, HYPHENATION POINT, BULLET OPERATOR, DOT OPERATOR,
# RUNIC SINGLE PUNCTUATION, WORD SEPARATOR MIDDLE DOT, AEGEAN WORD SEPARATOR DOT - and RAISED DOT. Not taken:
# MIDDLE DOT itself and the GREEK ANO TELEIA NFKC maps to it (Catalan's "col.legi"), the KATAKANA MIDDLE DOT
# and its halfwidth form (Japanese words), CANADIAN SYLLABICS FINAL MIDDLE DOT and LATIN LETTER SINOLOGICAL
# DOT (letters). Each is read as a dot by the domain rule only - the text keeps it.
DOT_LOOKALIKES = frozenset(map(chr, (0x0701, 0x0702, 0xA4F8, 0xA60E, 0x10A50, 0x1D16D, 0x2022, 0x2027, 0x2219,
                                     0x22C5, 0x16EB, 0x2E31, 0x10101, 0x2E33)))
# A phone number's groups (N3388, K-e2-5; N3402, K-e3-6): its separators are every character that is no
# letter, digit or mark nor of a comma's or a colon's kind, every modifier letter (Unicode's Lm - a tatweel, a
# length or tone mark, KATAKANA-HIRAGANA PROLONGED SOUND MARK, typed for the hyphen in Japanese numbers: no
# word writes one between two digits) and these letters drawn as a stroke, which NFKC leaves (names checked
# with unicodedata 15.0.0): HANGUL JUNGSEONG EU (NFKC's form of HANGUL LETTER EU and its halfwidth one),
# LATIN EPIGRAPHIC LETTER SIDEWAYS I, COPTIC CAPITAL LETTER DIALECT-P NI, BOPOMOFO LETTER I, CANADIAN
# SYLLABICS FINAL SHORT HORIZONTAL STROKE and FINAL DOUBLE SHORT VERTICAL STROKES, LATIN LETTER DENTAL CLICK,
# RUNIC LETTER ISAZ IS ISS I, TIFINAGH LETTER YAN, LISU LETTER I, the DEVANAGARI, SHARADA and NANDINAGARI
# HEADSTROKEs, and the Duployan affixes drawn as a line (U+1BC70-1BC75, U+1BC86, U+1BC88, U+1BC96, U+1BC98).
# Never a separator: the comma's kind (",", ARABIC COMMA, ARABIC THOUSANDS SEPARATOR, IDEOGRAPHIC COMMA -
# "1,250,000") nor the colon's (":", RATIO, MODIFIER LETTER COLON - a time), nor a currency sign (an amount's
# own, N3402).
# And the letters drawn as a dot (N3435, gate-10): LATIN LETTER SINOLOGICAL DOT and CANADIAN SYLLABICS FINAL
# MIDDLE DOT (DOT_LETTERS) - a phone number's separators and an IPv4 literal's dots; the domain rule reads
# them as letters still (DOT_LOOKALIKES' reason).
DOT_LETTERS = frozenset(map(chr, (0xA78F, 0x1427)))
DASH_LETTERS = frozenset(map(chr, (0x30FC, 0x1173, 0xA7F7, 0x2CBA, 0x3127, 0x1428, 0x1426, 0x01C0, 0x16C1,
                                   0x2D4F, 0xA4F2, 0xA8FB, 0x111DC, 0x119E3, 0x1BC70, 0x1BC71, 0x1BC72,
                                   0x1BC73, 0x1BC74, 0x1BC75, 0x1BC86, 0x1BC88, 0x1BC96, 0x1BC98)))
DASH_LETTERS |= DOT_LETTERS
# The joiners (N3402, K-e3-2): what a number is written with when spaces stand around its separators - besides
# the spaces, the dashes and connectors (Pd, Pc), the letters drawn as a dash, the dots and ASCII's - / ( ) +
# _ ~ | backslash: the minus signs (MINUS SIGN, MODIFIER LETTER MINUS SIGN, HEAVY MINUS SIGN), the slashes
# (FRACTION SLASH, DIVISION SLASH, BIG SOLIDUS), the middle dots no lookalike takes (MIDDLE DOT, KATAKANA
# MIDDLE DOT), and the lines and blanks K-e2-5 named: HYPHEN BULLET, SWUNG DASH, DOUBLE VERTICAL LINE, BROKEN
# BAR, HORIZONTAL LINE EXTENSION, VERTICAL LINE EXTENSION, DIVIDES, CJK STROKE H, BRAILLE PATTERN BLANK,
# ARABIC FULL STOP, ARABIC DECIMAL SEPARATOR, the LIGHT, MEDIUM and HEAVY VERTICAL BARs, the box drawing
# block (U+2500-257F), and the bullets and dots a business card spaces a number with (N3435, gate-10): BLACK
# and WHITE CIRCLE, WHITE BULLET, BLACK and WHITE SMALL SQUARE, BLACK and WHITE SQUARE, Z NOTATION SPOT, RING
# POINT, TIBETAN MARK INTERSYLLABIC TSHEG, STRAIGHTNESS. Any other symbol or punctuation mark ("&", "!", "#",
# an arrow, a star) parts a number only glued between its digits ("555&123&4567"), never with a space beside
# it ("2026 & 2027").
JOINERS = frozenset(map(chr, (0x2212, 0x02D7, 0x2796, 0x2044, 0x2215, 0x29F8, 0x00B7, 0x30FB, 0x2043, 0x2053,
                              0x2016, 0x00A6, 0x23AF, 0x23D0, 0x2223, 0x31D0, 0x2800, 0x06D4, 0x066B, 0x2758,
                              0x2759, 0x275A, *range(0x2500, 0x2580), 0x25CF, 0x25CB, 0x25E6, 0x25AA, 0x25AB,
                              0x25A0, 0x25A1, 0x2981, 0x2E30, 0x0F0B, 0x23E4)))
COMMAS, COLONS = frozenset(map(chr, (0x060C, 0x066C, 0x3001))), frozenset(map(chr, (0x2236, 0xA789)))
CACHE_MAX = 20_000              # characters whose value a table keeps (past it, each is worked out each time)


class _Table(dict):
    """A str.translate table that fills itself as it is read: each character's value is worked out once by
    `value` and kept (up to CACHE_MAX characters), so a pass reads a text's characters in C, never in a
    Python loop of its own (N3381)."""

    def __init__(self, value):
        super().__init__()
        self._value = value

    def __missing__(self, code: int) -> str | None:
        value = self._value(chr(code))
        if len(self) < CACHE_MAX:
            self[code] = value
        return value


def _seen(ch: str) -> str | None:
    """What is left of a character that can be seen: a line break or a tab is a space; a control, format,
    unassigned, private-use or surrogate character, or a Default_Ignorable one, is removed (None)."""
    if ch in _AS_SPACE:
        return " "
    if ch in _IGNORABLE or unicodedata.category(ch)[0] == "C":
        return None
    return ch


def _kind(ch: str) -> str:
    """A character's kind, one ASCII character the rules' patterns read (N3381): "a" a letter, "k" a letter
    with a numeric value (the CJK numerals), "d" a modifier letter or a letter drawn as a dash (Lm,
    DASH_LETTERS), "9" a decimal digit, "n" another number (a circled or a dingbat one, ...), "m" a combining
    mark, "j" a joiner that is not ASCII (Pd, Pc, JOINERS), "y" a currency sign that is not ASCII (Sc), "s"
    another symbol or punctuation mark that is not ASCII, "," and ":" a comma's and a colon's kind (COMMAS,
    COLONS), " " a space, "c" anything else (none is left after `_visible`); an ASCII symbol or punctuation
    mark is its own kind - and a dot lookalike is "." (DOT_LOOKALIKES)."""
    if ch in DOT_LOOKALIKES:
        return "."
    if ch.isspace():
        return " "
    if ch.isalpha():
        if ch.isnumeric():
            return "k"
        return "d" if ch in DASH_LETTERS or unicodedata.category(ch) == "Lm" else "a"
    if ch.isdecimal():
        return "9"
    if ch.isnumeric():
        return "n"
    if ch in COMMAS or ch in COLONS:
        return "," if ch in COMMAS else ":"
    if ch.isascii():
        return ch if ch.isprintable() else "c"
    category = unicodedata.category(ch)
    if category[0] == "M":
        return "m"
    if category == "Sc":
        return "y"
    if category in ("Pd", "Pc") or ch in JOINERS:
        return "j"
    return "s" if category[0] in "SP" else "c"


_SEEN, _KINDS = _Table(_seen), _Table(_kind)
_LONE_MARKS = re.compile(r"(?<![akdm])m+")     # marks after no letter (nor after a letter's own marks)


def _cut(text: str, spans) -> str:
    """`text` without the spans (start, end) given, in order and apart."""
    pieces, at = [], 0
    for start, end in spans:
        pieces.append(text[at:start])
        at = end
    pieces.append(text[at:])
    return "".join(pieces)


def _visible(text: str) -> str:
    """`text` without what cannot be seen - and without a combining mark that follows no letter (N3361): after
    a digit, a dot, a space or at the start a mark can only hide what is around it (a keycap's U+20E3 on each
    digit of a phone number)."""
    text = text.translate(_SEEN)
    kinds = text.translate(_KINDS)
    if "m" not in kinds:
        return text
    return _cut(text, (found.span() for found in _LONE_MARKS.finditer(kinds)))


def normalized(text: str) -> str:
    """`text` in NFKC - but for U+FF0E, the fullwidth full stop, which NFKC would make "." (N3400: in
    Japanese and Chinese it ends a sentence; `_stops` reads it as a dot only where a domain's would stand).
    Split at it, each part normalised: it composes with nothing, so the parts' forms are the whole's."""
    if CJK_STOPS[1] not in text:
        return unicodedata.normalize("NFKC", text)
    return CJK_STOPS[1].join(unicodedata.normalize("NFKC", part) for part in text.split(CJK_STOPS[1]))


def _wide(ch: str) -> bool:
    """A letter or number of the scripts written with no space between words - Han, Hiragana, Katakana (its
    prolonged sound mark too), Hangul, Bopomofo, Yi: those Unicode's East Asian Width (UAX #11) calls Wide or
    Fullwidth (N3400)."""
    return (ch.isalpha() or ch.isnumeric()) and unicodedata.east_asian_width(ch) in ("W", "F")


def _stop_kind(ch: str) -> str:
    """A character's kind for the CJK full stops' rule: "S" a stop, "A" an ASCII letter or digit, "w" a wide
    letter or number (`_wide`), "l" another letter, digit or mark, "h" "-" or "_", " " anything else."""
    if ch in CJK_STOPS:
        return "S"
    if ch.isascii():
        return "A" if ch.isalnum() else "h" if ch in "-_" else " "
    if _wide(ch):
        return "w"
    return "l" if ch.isalnum() or unicodedata.category(ch)[0] == "M" else " "


_STOP_KINDS = _Table(_stop_kind)
# The CJK and Hangul TLDs a browser reads after a label and a CJK full stop (N3431, gate-5): first written
# from memory, then compared with the public suffix list in the console's packages (tldts 7.4.16; the final
# security review, ai-sim-3, which added "government", Taiwan's variant and PCCW's traditional name) - the
# country codes (China in both scripts, Hong Kong, Macao in both, Taiwan in three, Singapore, Korea) and the
# generic ones (company, network in both scripts, online, Chinese website, mall, shop, trademark, group, "I
# love you", mobile twice, games, enterprise, entertainment, fashion, weibo, gossip, public interest,
# health, information, Guangdong, Foshan, government, government affairs, shopping, web shop, website, web
# address, charity, organisation twice, world, books in both scripts, Catholic, the brands' - ICBC, CITIC,
# Kerry twice, Volkswagen, Unicom, PCCW in both scripts, Nokia, Philips, Google, Amazon, Temasek, Shangri-La
# -, news, "dot look", recruiting, restaurant, food, jewellery, home electronics, mail order, expert; in kana:
# com, "everyone", cloud, store, sale, fashion, point, Google, Amazon; in Hangul: Korea, Samsung, dot com, dot
# net). A wide word that STARTS with one of them - the longest that fits (N3503) - after a stop that follows a
# label that is not wide and is no acronym, is read as a TLD, the run cut after it (N3326) - the safe side:
# the list may miss one, never makes a sentence of an address it holds. The cost: some of them also start
# sentences, "company" and "government" often, so a sentence that ends in an ASCII word before one loses both
# words.
CJK_TLDS = tuple("".join(map(chr, word)) for word in (
    (0x4E2D, 0x56FD), (0x4E2D, 0x570B), (0x9999, 0x6E2F), (0x6FB3, 0x9580), (0x6FB3, 0x95E8),
    (0x53F0, 0x6E7E), (0x53F0, 0x7063), (0x65B0, 0x52A0, 0x5761), (0x516C, 0x53F8), (0x7F51, 0x7EDC),
    (0x7DB2, 0x7D61), (0x5728, 0x7EBF), (0x4E2D, 0x6587, 0x7F51), (0x5546, 0x57CE), (0x5546, 0x5E97),
    (0x5546, 0x6807), (0x96C6, 0x56E2), (0x6211, 0x7231, 0x4F60), (0x624B, 0x673A), (0x79FB, 0x52A8),
    (0x6E38, 0x620F), (0x4F01, 0x4E1A), (0x5A31, 0x4E50), (0x65F6, 0x5C1A), (0x5FAE, 0x535A),
    (0x516B, 0x5366), (0x516C, 0x76CA), (0x5065, 0x5EB7), (0x4FE1, 0x606F), (0x5E7F, 0x4E1C),
    (0x4F5B, 0x5C71), (0x653F, 0x52A1), (0x8D2D, 0x7269), (0x7F51, 0x5E97), (0x7F51, 0x7AD9),
    (0x7F51, 0x5740), (0x6148, 0x5584), (0x673A, 0x6784), (0x7EC4, 0x7EC7, 0x673A, 0x6784), (0x4E16, 0x754C),
    (0x4E66, 0x7C4D), (0x5929, 0x4E3B, 0x6559), (0x5DE5, 0x884C), (0x4E2D, 0x4FE1), (0x5609, 0x91CC),
    (0x5609, 0x91CC, 0x5927, 0x9152, 0x5E97), (0x5927, 0x4F17, 0x6C7D, 0x8F66), (0x8054, 0x901A),
    (0x7535, 0x8BAF, 0x76C8, 0x79D1), (0x8BFA, 0x57FA, 0x4E9A), (0x98DE, 0x5229, 0x6D66), (0x8C37, 0x6B4C),
    (0x4E9A, 0x9A6C, 0x900A), (0x6DE1, 0x9A6C, 0x9521), (0x9999, 0x683C, 0x91CC, 0x62C9), (0x65B0, 0x95FB),
    (0x70B9, 0x770B), (0x62DB, 0x8058), (0x9910, 0x5385), (0x98DF, 0x54C1), (0x73E0, 0x5B9D),
    (0x5BB6, 0x96FB), (0x901A, 0x8CA9), (0x5927, 0x62FF), (0x30B3, 0x30E0), (0x307F, 0x3093, 0x306A),
    (0x30AF, 0x30E9, 0x30A6, 0x30C9), (0x30B9, 0x30C8, 0x30A2), (0x30BB, 0x30FC, 0x30EB),
    (0x30D5, 0x30A1, 0x30C3, 0x30B7, 0x30E7, 0x30F3), (0x30DD, 0x30A4, 0x30F3, 0x30C8),
    (0x30B0, 0x30FC, 0x30B0, 0x30EB), (0x30A2, 0x30DE, 0x30BE, 0x30F3), (0x66F8, 0x7C4D), (0xD55C, 0xAD6D),
    (0xC0BC, 0xC131), (0xB2F7, 0xCEF4), (0xB2F7, 0xB137),
    (0x653F, 0x5E9C), (0x81FA, 0x7063), (0x96FB, 0x8A0A, 0x76C8, 0x79D1)))      # ai-sim-3
# the CJK_TLDS word a wide run starts with, the longest first ("Kerry Hotel" before "Kerry" - N3503)
_CJK_TLD = re.compile("|".join(sorted(CJK_TLDS, key=len, reverse=True)))
# an acronym that ends a sentence: the label whole, two to five ASCII capitals - "PDF", "HR", "VPN" (N3326)
_ACRONYM = re.compile(r"[A-Z]{2,5}")
# the stops' rule, on the kinds (N3400, N3430, N3431, N3326): a stop between two ASCII letters or digits;
# after no wide letter, before a label that starts with a letter or digit of no wide script and does not run
# into a wide one - each read whole (possessive), so the time is linear; and the two the text decides
# (`_stops`): after a wide letter before an ASCII letter (a dot before a lower-case TLD of COMMON_TLDS), after
# a label of no wide script - its letters, digits, marks, "-" and "_", read whole from where it starts
# (`label`), ending in a letter, digit or mark - before a wide letter (a dot when the label is no acronym and
# a word of CJK_TLDS starts there)
_STOP_AS_DOT = re.compile(r"(?<=A)S(?=A)|(?<!w)S(?=[Al][Alh]*+(?!w))|(?P<wide>(?<=w)S(?=A))"
                          r"|(?P<tld>(?<![Alh])(?P<label>[Alh]++)(?<=[Al])S(?=w))")


def _stops(text: str) -> str:
    """`text` with each CJK full stop that stands where a domain's dot would written "." (N3400, N3430,
    N3431, N3326); every other one kept as it is. A dot before a CJK TLD word is bounded (N3326): a space
    after the TLD word where a letter, digit, mark, "-" or "_" runs on from it (N3500), and one before the
    label where a wide letter, or a CJK full stop not read as a dot, is glued to it - but a label that starts
    with a combining mark, the wide letter's own (N3501)."""
    if CJK_STOPS[0] not in text and CJK_STOPS[1] not in text:
        return text
    pieces, at, dotted = [], 0, -1
    for found in _STOP_AS_DOT.finditer(text.translate(_STOP_KINDS)):
        if found.group("tld") is None:
            if found.group("wide") is not None and not _LOWER_TLD.match(text, found.end()):
                continue                               # a sentence that starts with an acronym or a word
            pieces += [text[at:found.start()], "."]
            at = dotted = found.end()                  # where a label of the same host would start
            continue
        start, stop = found.span("label")
        tld = None if _ACRONYM.fullmatch(text, start, stop) else _CJK_TLD.match(text, found.end())
        if tld is None:
            continue                                   # a sentence after an acronym, or before no TLD word
        apart = (start > 0 and start != dotted and _STOP_KINDS[ord(text[start - 1])] in "wS"
                 and unicodedata.category(text[start])[0] != "M")      # a mark is the letter's before it
        glued = tld.end() < len(text) and _STOP_KINDS[ord(text[tld.end()])] in "wAlh"
        pieces += [text[at:start], " " if apart else "", text[start:stop], ".", tld.group(),
                   " " if glued else ""]
        at = tld.end()
    return "".join(pieces) + text[at:] if pieces else text


# --- the patterns -------------------------------------------------------------------------------------------
_TAG = re.compile(r"<[A-Za-z/!?][^<>]*>")
_ANGLE = re.compile(r"[<>]")
# the named references HTML5 decodes without their ";" (N3435, gate-11: "&nbsp123" is a no-break space and
# "123", "&lta" a "<" and "a") - its own table's names that end in no ";"
LEGACY_REFERENCES = frozenset(name for name in html.entities.html5 if not name.endswith(";"))
_REFERENCE = re.compile(r"&(?:#[0-9]+;?|#[xX][0-9a-fA-F]+;?|[A-Za-z][A-Za-z0-9]*;|%s)"
                        % "|".join(sorted(LEGACY_REFERENCES, key=len, reverse=True)))
_PERCENT = re.compile(r"%[0-9A-Fa-f]{2}")
_BRACES = re.compile(r"\{\{|\}\}|\{%|%\}")

# A scheme's and a host literal's letters are ASCII (a browser reads no other), so their case is folded in
# ASCII alone (N3381: the Unicode folding cost a third of a pass on a text that is not ASCII).
_NOT_IN_A_SCHEME = r"(?<![A-Za-z0-9+.\-])"
# the WHATWG special schemes first (N3365): a browser reads "https:host" as "https://host", and decodes its
# host
NAMED_SCHEMES = ("http", "https", "ws", "wss", "ftp",
                 "mailto", "tel", "sms", "data", "javascript", "file", "vbscript", "callto", "sip", "sips",
                 "im", "xmpp", "skype", "facetime", "whatsapp", "intent", "blob", "magnet", "geo")
# the schemes of the apps a link opens with no slash after the colon (N3387, K-e2-9) - from IANA's URI scheme
# registry and the platforms' own documents as I know them (not fetched: no request leaves this PC), by what
# they open - and Microsoft's whole "ms-" family (ms-settings, ms-msdt, ms-word, ms-officecmd, ...). Not
# taken, words a sloppy lure may glue to a colon ("News:Your account"): news, feed, market, line, aim, its,
# res, chrome, jar, lightning, mumble, steam, maps, about.
APP_SCHEMES = ("search-ms", "msteams", "microsoft-edge", "shell", "mk", "ms-its", "mhtml", "hcp", "onenote",
               "tg", "zoommtg", "zoomus", "slack", "discord", "sgnl", "viber", "weixin", "fb-messenger",
               "irc", "ircs", "irc6", "ymsgr", "gtalk", "ts3server", "facetime-audio", "smb", "nfs", "afp",
               "sftp", "ftps", "ssh", "telnet", "rdp", "vnc", "rlogin", "tn3270", "ldap", "ldaps", "dav",
               "davs", "view-source", "filesystem", "webcal", "webcals", "itpc", "pcast", "rtsp", "rtsps",
               "rtmp", "rtmps", "mms", "ed2k", "gopher", "nntp", "snews", "git", "svn", "cvs", "spotify",
               "itms", "itms-apps", "itms-services", "itms-appss", "macappstore", "vscode", "vscode-insiders",
               "jetbrains", "chrome-extension", "moz-extension", "bitcoin", "bitcoincash", "ethereum",
               "litecoin", "dogecoin", "monero", "payto", "upi")
_LEADING = r"[0-9+.\-]*"               # what may lead a scheme in its own run, stripped with it (N3339)
_SCHEME_NAMED = re.compile(_NOT_IN_A_SCHEME + _LEADING + r"(?ai:ms-[a-z0-9+.\-]*[a-z0-9]|"
                           + "|".join(sorted(NAMED_SCHEMES + APP_SCHEMES, key=len, reverse=True)) + r"):\S+")
_SCHEME_SLASH = re.compile(_NOT_IN_A_SCHEME + _LEADING + r"[A-Za-z][A-Za-z0-9+.\-]*:[/\\]\S*")
_WWW = re.compile(r"(?ai:www)\.\S*")
_AT = re.compile(r"(?<!\S)[^\s@]*@\S*")
_IPV6 = re.compile(r"\[?(?<![0-9A-Za-z:.])[0-9A-Fa-f:.]*(?:::|(?:[0-9A-Fa-f]{1,4}:){7}[0-9A-Fa-f]{1,4})"
                   r"[0-9A-Fa-f:.]*\]?(?::[0-9]{1,5})?")
_IPV4 = re.compile(r"(?<!\d)\d{1,3}(?:\.\d{1,3}){3}(?::\d{1,5})?(?!\d)")
# the WHATWG parser's IPv4 forms (N3384, K-e2-4): one to four parts, each decimal, octal ("0" first) or hex
# ("0x"), the last as large as what it stands for - stripped when a part is hex ("0x7f.1", "0xc0.0xa8.1.1",
# "0x0a000005"); the decimal and octal short forms are how prose writes numbers ("3.5 days", "version 2.4.1")
_IPV4_PART = r"(?:0[xX][0-9A-Fa-f]*|[0-9]+)"
_IPV4_HEX = re.compile(r"(?<![0-9A-Za-z_.])(?:%s\.){0,3}%s\.?(?::[0-9]{1,5})?(?![0-9A-Za-z_.])"
                       % (_IPV4_PART, _IPV4_PART))
# the defanged forms of a dot, an "@" and a scheme's colon, which a person reads as what they stand for
# (N3386, K-e2-6): "[.]", "(.)", "{.}", "[dot]", "(dot)", "[at]", "(at)", "[@]", "[:]", "[://]" - any case,
# with spaces inside and around (taken with it: "it-desk (at) acme (dot) net" is one address), in any
# script's brackets (N3405, K-e3-5: the CJK corner and lenticular ones, the mathematical angle ones, ... -
# Unicode's opening and closing punctuation, Ps and Pe, every one of them in these two ranges of the BMP),
# and the ornate parentheses either way round (written in their visual order, U+FD3E opens), a CJK full stop
# for the dot too. The quotation marks that look like brackets - Pi and Pf, each opening or closing (N3435,
# gate-6: German and Danish quote outwards - "evil" + guillemets round "." + "com") - only glued (_QUOTED,
# N3481: a form with one on either side, no space inside or outside it, between two letters or digits of no
# wide script); with a space round them they write prose - a sentence boundary (a closing quote, ".", a
# space, an opening one; the Chinese with U+3002 between), a dot named in quotes ("an extra" + quoted "." +
# "in")
_QUOTES = "".join(chr(c) for c in range(0x3100) if unicodedata.category(chr(c)) in ("Pi", "Pf"))
_OPENING, _CLOSING = ("".join(chr(c) for block in (range(0x3100), range(0xFD00, 0x10000)) for c in block
                              if unicodedata.category(chr(c)) == kind) + extra
                      for kind, extra in (("Ps", chr(0xFD3E)), ("Pe", chr(0xFD3F))))
_INNER = r"(://|\.|[%s]|(?ai:dot)|@|(?ai:at)|:)" % "".join(CJK_STOPS)
_DEFANGED = re.compile(r"(?<!\s)(\s*+)([%s])\s*%s\s*[%s](\s*)"
                       % (re.escape(_OPENING), _INNER, re.escape(_CLOSING)))
_QUOTED = re.compile(r"([%s])%s([%s])"
                     % (re.escape(_OPENING + _QUOTES), _INNER, re.escape(_CLOSING + _QUOTES)))
_ANY_QUOTE = re.compile("[%s]" % re.escape(_QUOTES))
# The commonest TLDs, no English word among them ("in", "me", "us", "it", "is", "at", "to", "no" are left
# out): a defanged dot written as a word, or with spaces round it after a word naming a mark, is read as a dot
# only before one of them (or a number) - N3405
COMMON_TLDS = ("com", "net", "org", "edu", "gov", "mil", "int", "info", "biz", "co", "io", "app", "dev",
               "xyz", "online", "site", "top", "uk", "eu", "de", "fr", "ru", "cn", "jp", "au", "ca", "nl",
               "sa", "ae", "qa", "kw", "bh", "eg")
# the words prose names a dot or a colon with before showing it in brackets - English, German, French,
# Spanish, Portuguese, Italian, Dutch, Turkish ("a dot (.)", "einen Punkt (.)", "le point (.)")
PUNCTUATION_NAMES = frozenset(("dot", "dots", "stop", "period", "point", "points", "colon", "sign", "symbol",
                               "mark", "character", "fullstop", "punkt", "doppelpunkt", "zeichen", "punto",
                               "puntos", "ponto", "pontos", "punt", "nokta"))
_TLDS = "|".join(COMMON_TLDS)
# the words after a mark named in prose that are no TLD there, though in COMMON_TLDS - Spanish, French and
# Portuguese "de", French "au" (N3435, gate-9: "un punto (.) de m" + a-acute + "s")
PROSE_TLDS = ("de", "au")
# the words of English prose that come before "dot" (N3433, gate-3: "the dot com bubble", "polka dot top",
# "red dot online", "Update dot net"): the articles, possessives, quantifiers, prepositions, conjunctions
# and pronouns, the colours, a few shapes and places, the IT verbs - before "dot" and a TLD word, each is
# prose; any other label, or one with a hyphen or a digit, is an address's
PROSE_BEFORE_DOT = frozenset((
    "a", "an", "the", "this", "that", "these", "those", "my", "your", "our", "his", "her", "its",
    "their", "one", "each", "every", "any", "no", "some", "same", "other", "another", "which", "what",
    "whose", "of", "on", "in", "at", "to", "by", "for", "with", "from", "into", "onto", "per", "via",
    "and", "or", "but", "nor", "so", "than", "is", "are", "was", "were", "be", "been", "as", "like",
    "when", "where", "if", "it", "we", "you", "they", "old", "new", "early", "late", "red", "green",
    "blue", "black", "white", "yellow", "orange", "purple", "pink", "grey", "gray", "brown", "gold",
    "silver", "small", "big", "large", "tiny", "little", "single", "first", "last", "next", "middle",
    "centre", "center", "bright", "dark", "polka", "blinking", "flashing", "coloured", "colored",
    "status", "update", "install", "download", "upgrade", "use", "using", "learn", "remember", "join",
    "build", "run", "classic"))
_SPACED_DOT = re.compile(r"(?<=[^\W_])[ ]+[.%s][ ]+(?=(?ai:%s)(?![\w\-]))" % ("".join(CJK_STOPS), _TLDS))
# one of COMMON_TLDS in lower case, ending there - an address's after a CJK label and a CJK full stop (N3430)
_LOWER_TLD = re.compile(r"(?:%s)(?![A-Za-z0-9_\-])" % _TLDS)
_TLD_NEXT = re.compile(r"(?ai:%s)(?![\w\-])|\d"
                       % "|".join(tld for tld in COMMON_TLDS if tld not in PROSE_TLDS))
_DOT_WORD = re.compile(r"(?<![\w\-])([\w\-]++)\s++(?ai:dot)\s++(?=(?ai:%s)(?![\w\-]))" % _TLDS)
_ANY_OPENING = re.compile("[%s]" % re.escape(_OPENING))
_LAST_WORD = re.compile(r"(?<![\w\-.])[^\W\d_]+\Z")         # a whole word: no label's end (N3435)
_STOPS = "".join(CJK_STOPS)
# the label after a spaced "(at)" followed by a dot - glued, bracketed, a word, or spaced before a TLD of
# COMMON_TLDS (N3434, gate-4: "it-desk (at) acme-payroll .net")
_LABEL_THEN_DOT = re.compile(r"[\w\-]+(?:[.%s]\w|\s*[.%s]\s*(?:%s)(?![\w\-])"
                             r"|\s*[%s]\s*(?:\.|[%s]|(?ai:dot))\s*[%s]|\s+(?ai:dot)\s+\w)"
                             % (_STOPS, _STOPS, "(?ai:%s)" % _TLDS, re.escape(_OPENING), _STOPS,
                                re.escape(_CLOSING)))
# each pattern with what a text must hold for it to match - a text without it is not scanned
_ADDRESSES = ((_SCHEME_NAMED, ":"), (_SCHEME_SLASH, ":"), (_WWW, "."), (_AT, "@"), (_IPV6, ":"))
# an IPv4 literal is read with the dot lookalikes as dots (N3403, K-e3-7: "10" LISU TONE MYA TI "0" ... is
# 10.0.0.5 to a reader, as the domain rule reads "acme-payroll" + it + "net")
_AS_DOTS = str.maketrans(dict.fromkeys(DOT_LOOKALIKES | DOT_LETTERS, "."))          # and N3435's
# A vanity number (N3404, K-e3-4; N3432, gate-2 and gate-7: one rule that strips the keypad's numbers and
# keeps the number compounds and counts of English prose). Its prefix, either PHONE-SHAPED - "+" and a
# country code before a group of digits ("+1 800", "+44 800", "+1 (800)"); "1", a separator or a space, and
# a North American code of 8 and two digits, bracketed or not ("1-800", "1 800", "1.800", "1 (800)"); such a
# code in brackets ("(800)"); a UK free or local-rate code (08 or 03 and two digits) before a separator
# ("0800-", "0845.") - or a CODE ALONE: a toll-free one (800, 833, 844, 855, 866, 877, 888), "1" glued to it
# ("1800"), Australia's 1300 and 1800, a UK code before a space or glued ("0800 ", "0800H"). Never after a
# letter, a digit, "+", "." or "," (a larger number: "2,800", "1.800") or a currency sign ("$800"). Then its
# groups of digits or letters (`_vanity_end`), apart by spaces, brackets and the separators
# (VANITY_SEPARATORS: "-", ".", "/", "_", the middle dots, every dash - an en dash, a non-breaking hyphen
# (NFKC's U+2010) - and the minus signs): a group of letters in capitals (any script's: "FL" + Greek Omicron
# + "WERS"), or of any case after a separator when the prefix is phone-shaped ("1-800-Flowers"; "1 800
# Mitarbeiter" is 1,800 people, "800-word" and "1300-strong" are compounds). A vanity number when, after a
# phone-shaped prefix, its groups hold a group of letters and SUBSCRIBER_KEYS keys or more ("+1 800 HR
# HELP"; "1-800-HR" is six to dial, N3404); after a code alone, its first group is a word of WORD_KEYS
# capitals or more (six after 1300: "1300 SMILES") - or, after a separator, its groups are digits and
# capitals that make as many ("800-PAYROLL", "800-555-HELP"): "800 FLOWERS" is stripped, "800 STAFF", "800
# POINTS", "0800 HOURS" and "1800 FREE POINTS" are counts and times. Stripped from the prefix to the end of
# the group that makes the keys. Cost: a count of seven capitals after a code alone ("OUR 1300-STRONG TEAM",
# "AT 0800 TOMORROW" - a text in capitals) is read as a vanity number; one of six letters after 800 or 1800
# is not ("800 HELPME")
SUBSCRIBER_KEYS = 6             # a vanity number's keys after a phone-shaped prefix, at least (N3432)
WORD_KEYS = 7                   # its one word after a code alone, at least - but after 1300 (N3432)
VANITY_SEPARATORS = "".join(sorted({".", "-", "/", "_", chr(0xB7), chr(0x30FB), chr(0x2212), chr(0x2796),
                                    chr(0x02D7), *(chr(c) for c in range(0x10000)
                                                   if unicodedata.category(chr(c)) == "Pd")}))
_CURRENCY = "".join(chr(c) for c in range(0x10000) if unicodedata.category(chr(c)) == "Sc")
_VSEP = "[%s]" % re.escape(VANITY_SEPARATORS)
_VGAP = r"(?:[ ()]|%s)" % _VSEP
_VANITY = re.compile(
    r"(?<![\w+.,%s])(?:(?P<shaped>\+\d{1,3}+%s+\(?\d++\)?|1(?:[ ]*%s[ ]*|[ ]+)\(?8\d\d\)?"
    r"|1[ ]*\(8\d\d\)|\(8\d\d\)|0[38]\d\d(?=[ ]*%s))"
    r"|(?P<alone>1?8(?:00|33|44|55|66|77|88)|1[38]00|0[38]\d\d))(?!\d)"
    r"(?=(?:%s*+\d++){0,3}+%s*+[^\W\d_])"         # letters within its first groups: else no vanity number
    % (re.escape(_CURRENCY), _VGAP, _VSEP, _VSEP, _VGAP, _VGAP))
_VANITY_GROUP = re.compile(r"(%s*)(\d+|[^\W\d_]+)" % _VGAP)
TLD_LETTERS = (2, 63)
class _Separators:
    """`ch in PHONE_SEPARATORS`: whether a character can part a phone number's digit groups - N3388's rule (no
    letter but the modifier letters and DASH_LETTERS, no digit or other number, no mark, no comma's or colon's
    kind) and no currency sign (N3402), read on its kind; N3364's list (every dash and underscore, the minus
    signs, the slashes, the middle dots) is in it. With a space beside it, only a joiner does (N3402)."""

    def __contains__(self, ch: str) -> bool:
        return len(ch) == 1 and _KINDS[ord(ch)] not in "ak9nm,:cy$"


PHONE_SEPARATORS = _Separators()
# on the kinds: a number (any with a numeric value), then gaps and numbers, ending with a number; a gap is
# GLUED - no space in it: any separators, marks among them (a mark on a dash letter or a numeral hides
# nothing, K-e3-6) - or SPACED: spaces and the joiners alone (N3402); each read whole (possessive), so the
# time is linear
_GLUED, _SPACED = r"[^ak9n,:cy$ ]*+", r"[ jdm.\-/()+_~|\\]*+"
_PHONE = re.compile(r"[+(]?[9kn](?:(?:%s|%s)[9kn])*" % (_GLUED, _SPACED))
PHONE_DIGITS = 7
_SPACES = re.compile(r"\s+")


# The domain rule, read on the text's kinds (`_kind`; N3381 - one pattern, no Python loop of its own). A
# domain's run: letters, digits, combining marks (which `_visible` leaves only after a letter - a vowel sign,
# a virama, an accent NFKC cannot compose, N3362), ".", "-" and "_". It holds a domain when a part after a dot
# reads as a TLD - its label (letters, digits and marks from its start) is 2 to 63 long and starts with a
# letter, whatever follows it ("com", "xn--p1ai", a script's own letters with their marks - and "com-",
# "com_", "com2", "c0m") - and the last part before it that is not empty holds a letter or a digit
# ("evil.com", "evil-.com", "evil_.com", "evil..com"; not ".NET", "-.com" - N3363). The match starts where its
# run starts, whatever starts it (N3339: "...evil.com", "_dmarc.example.com"); the token is cut from there.
# Each part is read from its start once (the atomic group), so the time is linear.
_DOMAIN = re.compile(
    r"(?<![akd9nmsjy._\-])[akd9nmsjy._\-]*?"            # from where the run starts
    r"(?<![akd9nmsjy_\-])(?>[m_\-]*[akd9nsjy][akd9nmsjy_\-]*)"     # a part, whole, holding a letter, a
                                                                # digit or a symbol ("s", "j" or "y")
    r"\.\.?(?!\.)"                                      # its dot - or two; three are an ellipsis (N3385)
    r"[akd][akd9nm]{%d,%d}(?![akd9nm])" % (TLD_LETTERS[0] - 1, TLD_LETTERS[1] - 1))   # the TLD's label


def _no_domains_nor_phones(text: str) -> str:
    """`text` with each token that holds a domain cut where the domain's run starts, then without each run of
    numbers and separators holding PHONE_DIGITS numbers or more - both read on the kinds."""
    kinds = text.translate(_KINDS)
    spans, end = [], 0
    for found in _DOMAIN.finditer(kinds):
        if found.start() < end:
            continue                                   # in a token already cut
        end = kinds.find(" ", found.end())
        end = len(kinds) if end < 0 else end
        spans.append((found.start(), end))
    if spans:
        text, kinds = _cut(text, spans), _cut(kinds, spans)
    phones = [found.span() for found in _PHONE.finditer(kinds)
              if sum(map(found.group().count, "9kn")) >= PHONE_DIGITS]
    return _cut(text, phones) if phones else text


def _ipv4s(text: str) -> str:
    """`text` without its IPv4 literals - four short numbers, and the WHATWG forms with a hex part - read with
    the dot lookalikes as dots (N3403)."""
    dotted = text.translate(_AS_DOTS) if any(dot in text for dot in DOT_LOOKALIKES | DOT_LETTERS) else text
    if "." not in dotted and "0x" not in dotted and "0X" not in dotted:
        return text
    spans = [found.span() for found in _IPV4.finditer(dotted)]
    if spans:
        text, dotted = _cut(text, spans), _cut(dotted, spans)
    if "0x" in dotted or "0X" in dotted:
        text = _cut(text, [found.span() for found in _IPV4_HEX.finditer(dotted)
                           if "0x" in found.group().lower()])
    return text


def _vanity_end(text: str, match: re.Match) -> int | None:
    """Where the vanity number whose prefix `match` found ends - None when it is none (N3432): its groups read
    one by one, at most four - each after a gap of spaces, brackets and VANITY_SEPARATORS (glued: the first
    alone)."""
    shaped = match.group("shaped") is not None
    keys = SUBSCRIBER_KEYS if shaped else WORD_KEYS - (match.group() == "1300")
    counted, letters, dashed, at = 0, False, False, match.end()
    for n in range(4):
        group = _VANITY_GROUP.match(text, at)
        if group is None:
            return None
        gap, word = group.groups()
        separated = gap.strip(" ()") != ""
        if n == 0:
            dashed = separated
        elif not gap or not (shaped or dashed):
            return None                # glued after the first; a code alone and a space: its first word only
        if word.isdigit():
            if not (shaped or dashed):
                return None
        elif not ((word.isupper() and len(word) >= 2) or (shaped and separated)):
            return None                # no keypad's word: "1 800 Mitarbeiter", "800-word", "+1 FOR"
        else:
            letters = True
        counted += len(word)
        at = group.end()
        if counted >= keys:
            return at if letters else None          # all digits: the phone rule's
    return None


def _vanities(text: str) -> str:
    """`text` without its vanity numbers (N3432) - each prefix tried once, in a run another left whole too."""
    spans, end = [], 0
    for found in _VANITY.finditer(text):
        if found.start() < end:
            continue                                   # in a vanity number already cut
        stop = _vanity_end(text, found)
        if stop is not None:
            spans.append((found.start(), stop))
            end = stop
    return _cut(text, spans) if spans else text


def _dot_word(match: re.Match) -> str:
    """"<label> dot <TLD>" read as "<label>.<TLD>" where the label is an address's - no word of
    PROSE_BEFORE_DOT, which holds no hyphen nor digit (N3433) - else as it is."""
    label = match.group(1)
    return label + "." if label.lower() not in PROSE_BEFORE_DOT else match.group()


def _stands(inner: str) -> str:
    """The dot, "@" or colon a defanged form's inside stands for."""
    return {"dot": ".", "at": "@"}.get(inner.lower(), "." if inner in CJK_STOPS else inner)


def _in_a_label(ch: str) -> bool:
    """A letter or digit of no wide script - or a mark, which `_visible` leaves only after a letter
    (N3481)."""
    return (ch.isalnum() or unicodedata.category(ch)[0] == "M") and not _wide(ch)


def _quoted(match: re.Match) -> str:
    """What a form with a quotation mark on either side stands for, where it is glued between two letters or
    digits of no wide script - a CJK full stop in it only before a TLD of COMMON_TLDS in lower case that ends
    there, as one after a CJK letter is read (N3430) - else the form as it is (N3481); a form of brackets
    alone is left for `_defanged`."""
    opening, inner, closing = match.group(1, 2, 3)
    if opening not in _QUOTES and closing not in _QUOTES:
        return match.group()
    text, start, end = match.string, match.start(), match.end()
    if not (0 < start and end < len(text) and _in_a_label(text[start - 1]) and _in_a_label(text[end])):
        return match.group()                           # prose: a space, a CJK letter or a mark beside it
    if inner in CJK_STOPS and not _LOWER_TLD.match(text, end):
        return match.group()                           # a quoted sentence's end between two quoted words
    return _stands(inner)


def _defanged(match: re.Match) -> str:
    """What a defanged form stands for - or the form as it is, where prose names a mark (N3405, K-e3-8): with
    spaces round it, a dot after a word naming a mark and before no TLD of COMMON_TLDS nor a number ("a dot
    (.) where", "a full stop [.] at"), an "@" in no square bracket with no dot after the label that follows it
    ("Look (at) the"), a colon before no slash ("the colon (:) in"); glued between two CJK letters, any (a
    Japanese red flag's "dot" + "(.)" + "no", as N3400 reads a CJK full stop there)."""
    before, opening, inner, after = match.group(1, 2, 3, 4)
    stands = _stands(inner)
    text, start, end = match.string, match.start(), match.end()
    if before and after:
        if stands == ".":
            word = _LAST_WORD.search(text, max(0, start - 40), start)
            if word and word.group().lower() in PUNCTUATION_NAMES and not _TLD_NEXT.match(text, end):
                return match.group()
        elif stands == "@":
            if opening != "[" and not _LABEL_THEN_DOT.match(text, end):
                return match.group()
        elif stands == ":" and not text.startswith("/", end):
            return match.group()
    elif 0 < start and end < len(text) and _wide(text[start - 1]) and _wide(text[end]):
        return match.group()
    return stands


def _markup(text: str) -> str:
    """`text` without HTML tags and angle brackets, then without character references, percent-escapes and
    template braces - again until none is left, at most MARKUP_ROUNDS rounds (N3381, N3401): stripping one
    can make another whole ("&&amp;amp;", "%%2E2E", "&a%2Emp;", "}{}}{}"), and each round is a pattern's scan,
    not a pass of the gate; what is left after the last round is the next pass's - a text still changing
    after MAX_PASSES passes fails. No tag can be made again: no angle bracket is left."""
    text = _ANGLE.sub("", _TAG.sub("", text))
    for _ in range(MARKUP_ROUNDS):
        after = _BRACES.sub("", _PERCENT.sub("", _REFERENCE.sub("", text)))
        if after == text:
            break
        text = after
    return text


def _one_pass(text: str) -> str:
    text = _stops(_markup(_visible(normalized(text))))
    if "dot" in text.lower():
        text = _DOT_WORD.sub(_dot_word, text)
    if " ." in text or " " + CJK_STOPS[0] in text or " " + CJK_STOPS[1] in text:
        text = _SPACED_DOT.sub(".", text)
    if _ANY_QUOTE.search(text):
        text = _QUOTED.sub(_quoted, text)              # before the brackets: "(at)" reads the dot after it
    if _ANY_OPENING.search(text):
        text = _DEFANGED.sub(_defanged, text)
    for pattern, needs in _ADDRESSES:
        if needs in text:
            text = pattern.sub("", text)
    text = _vanities(_ipv4s(text))
    text = _no_domains_nor_phones(text)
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
        bound = RAW_TIMES * schema.CAPS[name]
        if len(text) > bound or len(normalized(text)) > bound:
            raise GateFailed(LENGTH, name)          # the NFKC form too: U+FDFA is 18 characters (N3380)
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
