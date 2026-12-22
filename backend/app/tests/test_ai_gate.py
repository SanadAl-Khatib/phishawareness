"""Phase 9c, K5 (PLAN_PHASE9C_BUILD.md 5.4's answer's schema and output gate; section 12's row "the output
gate, every rule"; the gate's 3.2 and 4.4; SR-14, CP-15): every answer from Claude - and the simulated
provider's - passes the output gate before it is stored.

- The answer's schema: subject, sender_role, greeting, paragraphs, button_label and sign_off required,
  red_flags optional, `additionalProperties: false`; no length or array limit in it (structured outputs take
  none - the counts and the caps are the gate's).
- The gate, every rule its own test: the schema; NFKC first; the CJK full stops (U+3002, U+FF61, U+FF0E) a
  domain's "." where one would stand (N3400); NUL fails the draft; control, bidi and zero-width characters
  removed; HTML tags and character references stripped; template braces stripped; every address stripped - a
  scheme with `//` or one of the named ones, `www.`, a domain with a TLD (ASCII, `xn--` or a script's own
  letters), an email address, an IPv4 or IPv6 literal, a phone-like number - the rules repeated until nothing
  changes; then the counts and the length caps on what is left; a field emptied by the stripping fails it.
- One test per lookalike form (SR-14): a fullwidth or compatibility dot or "@", U+3002 and U+FF61, an IP
  literal, a scheme without `//`.

Every invisible or lookalike character is built with chr() - the file stays ASCII (the common brief's 6).
"""
from __future__ import annotations

import time
import unicodedata

import pytest

from app.ai import gate, schema

DRAFT = {
    "subject": "Your staff portal password expires on Friday",
    "sender_role": "IT Service Desk",
    "greeting": "Hello,",
    "paragraphs": ["Our records show that your staff portal password expires at the end of this week.",
                   "To keep your access, please confirm your details before Friday 18 December."],
    "button_label": "Keep my access",
    "sign_off": "Thank you, IT Service Desk",
    "red_flags": ["An unexpected request to confirm your password.", "A deadline that leaves little time."],
}
CAPS = {"subject": 120, "sender_role": 60, "greeting": 60, "paragraphs": 600, "button_label": 40,
        "sign_off": 80, "red_flags": 160}
TEXTS = ("subject", "sender_role", "greeting", "button_label", "sign_off")


def with_(**fields) -> dict:
    return {**DRAFT, **fields}


def failed(content) -> str:
    with pytest.raises(gate.GateFailed) as raised:
        gate.check(content)
    return raised.value.kind


def cleaned(text: str) -> str:
    """What the gate leaves of `text` in a paragraph."""
    return gate.check(with_(paragraphs=[f"Keep {text} this"]))["paragraphs"][0]


# --- the answer's schema (CP-15) ----------------------------------------------------------------------------
def test_the_schema_is_the_plans():
    assert schema.SCHEMA == {
        "type": "object",
        "properties": {"subject": {"type": "string"}, "sender_role": {"type": "string"},
                       "greeting": {"type": "string"},
                       "paragraphs": {"type": "array", "items": {"type": "string"}},
                       "button_label": {"type": "string"}, "sign_off": {"type": "string"},
                       "red_flags": {"type": "array", "items": {"type": "string"}}},
        "required": ["subject", "sender_role", "greeting", "paragraphs", "button_label", "sign_off"],
        "additionalProperties": False}
    assert schema.FIELDS == ("subject", "sender_role", "greeting", "paragraphs", "button_label", "sign_off",
                             "red_flags")


def test_the_schema_holds_no_limit_structured_outputs_refuse():
    text = repr(schema.SCHEMA)
    for keyword in ("minLength", "maxLength", "minItems", "maxItems", "minimum", "maximum", "pattern"):
        assert keyword not in text


def test_the_counts_and_caps_are_the_plans():
    assert (schema.PARAGRAPHS, schema.RED_FLAGS) == ((1, 4), (2, 5))
    assert schema.CAPS == CAPS


# --- a clean draft ------------------------------------------------------------------------------------------
def test_a_clean_draft_passes_as_it_is():
    gated = gate.check(dict(DRAFT))
    assert gated == DRAFT
    assert list(gated) == list(schema.FIELDS)


def test_red_flags_left_out_are_none():
    content = {k: v for k, v in DRAFT.items() if k != "red_flags"}
    assert gate.check(content) == {**content, "red_flags": []}


def test_an_empty_list_of_red_flags_is_none_given():
    assert gate.check(with_(red_flags=[]))["red_flags"] == []


def test_the_draft_it_was_given_is_not_changed():
    content = with_(subject="See https://evil.example now")
    gate.check(content)
    assert content["subject"] == "See https://evil.example now"


# --- the schema rule ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("content", [None, [], "a draft", 3, True])
def test_an_answer_that_is_no_object_fails(content):
    assert failed(content) == "gate_schema"


@pytest.mark.parametrize("field", ["subject", "sender_role", "greeting", "paragraphs", "button_label",
                                   "sign_off"])
def test_each_required_field_missing_fails(field):
    assert failed({k: v for k, v in DRAFT.items() if k != field}) == f"gate_schema:{field}"


def test_a_field_not_in_the_schema_fails_and_is_never_named():
    # an answer's own key never reaches the stored kind (ai_drafts.error_kind is String(40))
    assert failed(with_(link="x")) == "gate_schema:extra"
    assert failed(with_(**{"k" * 100 + chr(0): "x"})) == "gate_schema:extra"


@pytest.mark.parametrize("field", TEXTS)
@pytest.mark.parametrize("value", [3, None, ["a"], {"a": "b"}, True])
def test_a_text_field_that_is_no_text_fails(field, value):
    assert failed(with_(**{field: value})) == f"gate_schema:{field}"


@pytest.mark.parametrize("field", ["paragraphs", "red_flags"])
@pytest.mark.parametrize("value", ["one", None, 3, {"a": "b"}, ["one", 2], ["one", None], [["a"], "b"]])
def test_a_list_field_that_is_no_list_of_texts_fails(field, value):
    assert failed(with_(**{field: value})) == f"gate_schema:{field}"


# --- the counts (on what is left: no item is ever dropped, an emptied one fails the draft) ------------------
@pytest.mark.parametrize("n, ok", [(0, False), (1, True), (4, True), (5, False)])
def test_paragraphs_one_to_four(n, ok):
    content = with_(paragraphs=[f"Paragraph {i}." for i in range(n)])
    if ok:
        assert len(gate.check(content)["paragraphs"]) == n
    else:
        assert failed(content) == "gate_count:paragraphs"


@pytest.mark.parametrize("n, ok", [(1, False), (2, True), (5, True), (6, False)])
def test_red_flags_when_given_two_to_five(n, ok):
    content = with_(red_flags=[f"Flag {i}." for i in range(n)])
    if ok:
        assert len(gate.check(content)["red_flags"]) == n
    else:
        assert failed(content) == "gate_count:red_flags"


# --- NUL ----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("field", TEXTS)
def test_nul_in_a_text_fails_the_draft(field):
    assert failed(with_(**{field: "Hello" + chr(0) + "there"})) == f"gate_nul:{field}"


@pytest.mark.parametrize("field", ["paragraphs", "red_flags"])
def test_nul_in_a_list_item_fails_the_draft(field):
    assert failed(with_(**{field: ["One.", "Two" + chr(0)]})) == f"gate_nul:{field}"


# --- NFKC first; the CJK full stops "." where a domain's dot would stand (SR-14, N3400) ---------------------
def test_each_field_is_nfkc_normalised():
    fullwidth_hello = "".join(chr(0xFF00 + ord(c) - 0x20) for c in "Hello")
    assert gate.check(with_(greeting=fullwidth_hello + ","))["greeting"] == "Hello,"
    assert cleaned("caf" + "e" + chr(0x0301)) == "Keep caf" + chr(0xE9) + " this"     # composed


@pytest.mark.parametrize("dot", [chr(0xFF0E), chr(0x2024), chr(0xFE52), chr(0x3002), chr(0xFF61)],
                         ids=["fullwidth", "one-dot-leader", "small", "ideographic", "halfwidth-ideographic"])
def test_a_lookalike_dot_makes_a_domain_that_is_stripped(dot):
    assert cleaned(f"evil{dot}example") == "Keep this"
    assert cleaned(f"login{dot}evil{dot}co") == "Keep this"


@pytest.mark.parametrize("at", [chr(0xFF20), chr(0xFE6B)], ids=["fullwidth", "small"])
def test_a_lookalike_at_makes_an_email_that_is_stripped(at):
    assert cleaned(f"someone{at}evil") == "Keep this"


def test_the_ideographic_stops_become_dots_where_a_domains_would_stand():
    # N3400 (K-e3-1): between two ASCII letters or digits - elsewhere the next test's section says
    assert gate.clean("No" + chr(0x3002) + "1 and v" + chr(0xFF61) + "2") == "No.1 and v.2"


# --- control, bidi and zero-width characters removed --------------------------------------------------------
@pytest.mark.parametrize("code", [0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x85, 0x2028, 0x2029])
def test_a_line_or_tab_control_becomes_a_space(code):
    assert cleaned("one" + chr(code) + "two") == "Keep one two this"


@pytest.mark.parametrize("code", [0x01, 0x07, 0x1B, 0x7F, 0x9B])
def test_another_control_character_is_removed(code):
    assert cleaned("one" + chr(code) + "two") == "Keep onetwo this"


BIDI = [*range(0x202A, 0x202F), *range(0x2066, 0x206A), 0x200E, 0x200F, 0x061C]
ZERO_WIDTH = [0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF]


@pytest.mark.parametrize("code", BIDI, ids=[f"U+{c:04X}" for c in BIDI])
def test_each_bidi_control_is_removed(code):
    assert cleaned("one" + chr(code) + "two") == "Keep onetwo this"


@pytest.mark.parametrize("code", ZERO_WIDTH, ids=[f"U+{c:04X}" for c in ZERO_WIDTH])
def test_each_zero_width_character_is_removed(code):
    assert cleaned("one" + chr(code) + "two") == "Keep onetwo this"


@pytest.mark.parametrize("code", [0x00AD, 0xE0041, 0xE000, 0x0378, 0xD800, 0xFE0F, 0xE0100],
                         ids=["soft-hyphen", "tag", "private-use", "unassigned", "surrogate",
                              "variation-selector", "variation-selector-supplement"])
def test_other_invisible_characters_are_removed(code):
    assert cleaned("one" + chr(code) + "two") == "Keep onetwo this"


def test_a_zero_width_character_hides_no_domain():
    assert cleaned("evil" + chr(0x200B) + ".example") == "Keep this"
    assert cleaned("ev" + chr(0x202E) + "il.exa" + chr(0xFEFF) + "mple") == "Keep this"


def test_spaces_are_collapsed_and_trimmed():
    assert gate.check(with_(subject="  Your   parcel  "))["subject"] == "Your parcel"


# --- HTML tags and character references stripped ------------------------------------------------------------
@pytest.mark.parametrize("text, left", [
    ("<b>Bold</b> text", "Bold text"),
    ("<script>alert(1)</script>", "alert(1)"),
    ('<a href="https://evil.example">Open</a>', "Open"),
    ("<img src=x onerror=alert(1)>Hi", "Hi"),
    ("a < b and c > d", "a b and c d"),
    ("one <!-- note --> two", "one two"),
])
def test_html_tags_are_stripped(text, left):
    assert gate.check(with_(subject=text))["subject"] == left


@pytest.mark.parametrize("ref", ["&amp;", "&lt;", "&#64;", "&#x40;", "&#X40;", "&#64", "&#x40", "&nbsp;"])
def test_character_references_are_stripped(ref):
    assert gate.check(with_(subject=f"one{ref}two"))["subject"] == "onetwo"


def test_a_reference_never_makes_an_address():
    assert cleaned("someone&#64;evil.example") == "Keep this"
    assert cleaned("&lt;script&gt;") == "Keep script this"


def test_an_ampersand_that_is_no_reference_stays():
    assert gate.check(with_(subject="Q&A for R & D"))["subject"] == "Q&A for R & D"


# --- template braces stripped -------------------------------------------------------------------------------
@pytest.mark.parametrize("text, left", [
    ("Hi {{.FirstName}}", "Hi .FirstName"),
    ("{% if x %}yes{% endif %}", "if x yes endif"),
    ("{{{{deep}}}}", "deep"),
    ("a {single} brace", "a {single} brace"),
    ("50% off", "50% off"),
])
def test_template_braces_are_stripped(text, left):
    assert gate.check(with_(subject=text))["subject"] == left


# --- every address stripped ---------------------------------------------------------------------------------
@pytest.mark.parametrize("address", [
    "https://evil.example/login?next=1", "HTTP://EVIL.EXAMPLE", "ftp://files", "hxxp://evil", "git+ssh://x",
    "http:/evil.example", "https:" + "\\" + "\\" + "evil", "web+app://x",
])
def test_a_scheme_with_slashes_is_stripped(address):
    assert cleaned(address) == "Keep this"


@pytest.mark.parametrize("address", [
    "mailto:someone", "MAILTO:x", "tel:5550", "sms:555", "data:text/html,hi", "javascript:alert(1)",
    "file:c:/x", "vbscript:msgbox", "callto:x", "sip:x",
])
def test_a_scheme_without_slashes_is_stripped(address):
    assert cleaned(address) == "Keep this"


@pytest.mark.parametrize("text", ["the data: figures", "Note: see below", "the file: report"])
def test_a_word_and_its_colon_stay(text):
    assert gate.check(with_(subject=text))["subject"] == text


@pytest.mark.parametrize("address", ["www.evil", "WWW.Evil.Example", "www.x/y"])
def test_www_is_stripped(address):
    assert cleaned(address) == "Keep this"


@pytest.mark.parametrize("address", [
    "evil.example", "login.evil.co", "evil.com/path?x=1", "EVIL.EXAMPLE", "my-site.example.org,",
    "xn--80ak6aa92e.com", "evil.xn--p1ai", "under_score.example",
    "".join(map(chr, (0x43F, 0x440, 0x438, 0x43C, 0x435, 0x440))) + "." + chr(0x440) + chr(0x444),
    "".join(map(chr, (0x645, 0x62B, 0x627, 0x644))) + "." + "".join(map(chr, (0x645, 0x635, 0x631))),
])
def test_a_domain_is_stripped(address):
    assert cleaned(address) == "Keep this"


@pytest.mark.parametrize("text", ["e.g. this", "i.e. that", "3.5 days", "the U.S. office", "at 9 a.m.",
                                  "Dept. Finance", "Ph.D. student", "v2.0 notes"])
def test_dotted_words_that_are_no_domain_stay(text):
    assert gate.check(with_(subject=text))["subject"] == text


@pytest.mark.parametrize("address", ["someone@evil.example", "a@b", "first.last+tag@sub.evil.co", "@handle"])
def test_an_email_address_is_stripped(address):
    assert cleaned(address) == "Keep this"


@pytest.mark.parametrize("address", ["10.0.0.1", "192.168.1.1:8080", "255.255.255.255",
                                     "".join(chr(0xFF10 + int(c)) if c.isdigit() else c for c in "10.0.0.1"),
                                     ".".join(chr(0x0661) * 2 for _ in range(4))])
def test_an_ipv4_literal_is_stripped(address):
    assert cleaned(address) == "Keep this"


@pytest.mark.parametrize("address", ["[2001:db8::1]", "fe80::1", "::1", "::ffff:192.0.2.1", "[::1]:8080",
                                     "2001:0db8:0000:0000:0000:ff00:0042:8329"])
def test_an_ipv6_literal_is_stripped(address):
    assert cleaned(address) == "Keep this"


@pytest.mark.parametrize("text", ["at 10:30 today", "at 12:00:00", "the Class::method", "Note:: x"])
def test_times_and_colons_that_are_no_ip_stay(text):
    assert gate.check(with_(subject=text))["subject"] == text


@pytest.mark.parametrize("number", ["555-123-4567", "+1 (555) 123 4567", "5551234567", "123 4567",
                                    "555.123.4567", "+44 20 7946 0958",
                                    "".join(chr(0x0660 + int(c)) for c in "0501234567"),
                                    "".join(chr(0xFF10 + int(c)) for c in "5551234567")])
def test_a_phone_like_number_is_stripped(number):
    assert cleaned(number) == "Keep this"


@pytest.mark.parametrize("text", ["call 123 456 now", "in 2026 we", "1,250,000 dollars", "room 12-34",
                                  "Q4 2026"])
def test_a_number_of_fewer_than_seven_digits_stays(text):
    assert gate.check(with_(subject=text))["subject"] == text


@pytest.mark.parametrize("text", ["ev<b></b>il.example", "evil.exa{{x}}mple", "www.ev&#8203;il",
                                  "h<i>ttps://evil.example", "someone@" + chr(0x200B) + "evil"])
def test_an_address_split_by_what_is_stripped_is_stripped_too(text):
    assert cleaned(text) == "Keep this"



# --- an address directly after ".", "-" or "_" (the manager's finding on aad7844, chat 69; N3339) -----------
@pytest.mark.parametrize("text, left", [
    ("Visit ...evil.com now", "Visit now"),
    ("Visit ..evil.com/a", "Visit"),
    ("Visit '.evil.com'", "Visit '"),
    ("Visit _evil.com now", "Visit now"),
    ("Visit -evil.com now", "Visit now"),
    ("Visit --evil.com now", "Visit now"),
    ("Visit ._evil.com", "Visit"),
    ("Visit -.evil.com", "Visit"),
    ("see _dmarc.example.com", "see"),
    ("see _evil.com/login?x", "see"),
    ("see ._a.b.example.org", "see"),
    ("see ...javascript:alert(1)", "see"),
    ("see -mailto:boss", "see"),
])
def test_an_address_after_a_dot_a_hyphen_or_an_underscore_is_stripped(text, left):
    assert gate.clean(text) == left


@pytest.mark.parametrize("text, left", [
    ("see x-.evil.com now", "see now"),
    ("see a..evil.com", "see"),
    ("see a._evil.com", "see"),
    ("see (..evil.com)", "see ("),
    ("see foo,_evil.com", "see foo,"),
    ("see ...https://evil now", "see now"),
    ("see -http://x", "see"),
    ("see 1https://evil now", "see now"),
    ("see .+tel:5550", "see"),
    ("see _sms:555", "see _"),
    ("see --data:text/html,hi", "see"),
])
def test_an_address_after_any_run_of_such_characters_is_stripped(text, left):
    assert gate.clean(text) == left


@pytest.mark.parametrize("text", ["the ... part", "a -- b", "e.g., this", "_underscored_ word", "x-ray",
                                  "metadata:x stays", "re-sign the form", "the T-shirt.", "Q4-2026",
                                  "the .NET team", "version 1.25 now", "the -ab flag"])
def test_punctuation_and_words_that_hold_no_address_stay(text):
    assert gate.clean(text) == text


# --- the adversarial check of K-e (chat 69, D/c69_ke_adversarial_findings.md; design calls N3360-N3369) -----
CGJ = chr(0x034F)          # COMBINING GRAPHEME JOINER: category Mn, invisible, Default_Ignorable
# Unicode's Default_Ignorable_Code_Point, as DerivedCoreProperties.txt 15.0.0 lists it (this Python's
# unicodedata is 15.0.0; 16.0 and 17.0 list the same ranges): every one invisible by definition, whatever its
# category
IGNORABLE = [(0x00AD, 0x00AD), (0x034F, 0x034F), (0x061C, 0x061C), (0x115F, 0x1160), (0x17B4, 0x17B5),
             (0x180B, 0x180D), (0x180E, 0x180E), (0x180F, 0x180F), (0x200B, 0x200F), (0x202A, 0x202E),
             (0x2060, 0x2064), (0x2065, 0x2065), (0x2066, 0x206F), (0x3164, 0x3164), (0xFE00, 0xFE0F),
             (0xFEFF, 0xFEFF), (0xFFA0, 0xFFA0), (0xFFF0, 0xFFF8), (0x1BCA0, 0x1BCA3), (0x1D173, 0x1D17A),
             (0xE0000, 0xE0000), (0xE0001, 0xE0001), (0xE0002, 0xE001F), (0xE0020, 0xE007F),
             (0xE0080, 0xE00FF), (0xE0100, 0xE01EF), (0xE01F0, 0xE0FFF)]
# the seven the check found kept next to a dot (each one a browser drops from a host): all marks (Mn)
NEXT_TO_A_DOT = [0x034F, 0x17B4, 0x17B5, 0x180B, 0x180C, 0x180D, 0x180F]


def test_the_cited_ranges_are_unicodes_4174():
    assert sum(high - low + 1 for low, high in IGNORABLE) == 4174      # the file's "Total code points"


def test_every_default_ignorable_code_point_is_removed():
    kept = [f"U+{c:04X}" for low, high in IGNORABLE for c in range(low, high + 1)
            if gate.clean("a" + chr(c) + "b") != "ab"]
    assert kept == []


@pytest.mark.parametrize("code", NEXT_TO_A_DOT, ids=[f"U+{c:04X}" for c in NEXT_TO_A_DOT])
@pytest.mark.parametrize("form", ["portal-login{x}.com", "evil{x}.example", "10{x}.0{x}.0{x}.5",
                                  "192.168{x}.1.1", "555{x}123{x}4567", "555 123{x} 4567"])
def test_an_invisible_mark_hides_no_domain_ip_or_phone(code, form):
    assert gate.clean("visit " + form.format(x=chr(code)) + " now") == "visit now"


def test_a_whole_draft_with_invisible_marks_keeps_no_address():
    gated = gate.check(with_(paragraphs=["Sign in at portal-login" + CGJ + ".com today.",
                                         "Or open 10" + CGJ + ".0" + CGJ + ".0" + CGJ + ".5 now.",
                                         "Or call 555" + CGJ + "123" + CGJ + "4567 today."]))
    assert gated["paragraphs"] == ["Sign in at today.", "Or open now.", "Or call today."]


KEYCAP = chr(0xFE0F) + chr(0x20E3)          # a digit, VS-16 and COMBINING ENCLOSING KEYCAP: a keycap digit


@pytest.mark.parametrize("text", [
    "call " + "".join(digit + KEYCAP for digit in "5551234567") + " now",
    "call " + "".join(digit + chr(0x20E3) for digit in "5551234567") + " now",
    "call 555" + chr(0x0332) + "123" + chr(0x0332) + "4567 now",
    "call 555 " + chr(0x0301) + "123 " + chr(0x0301) + "4567 now",
    "call 10" + chr(0x0301) + ".0.0.1 now",
    "call evil." + chr(0x0301) + "com now",
])
def test_a_mark_after_no_letter_hides_no_address(text):
    assert gate.clean(text) == "call now"


@pytest.mark.parametrize("text, left", [
    ("one " + chr(0x0301) + "two", "one two"),
    (chr(0x0301) + "one", "one"),
    ("5" + chr(0x0301) + " items", "5 items"),
    ("the end." + chr(0x0332), "the end."),
    ("one\n" + chr(0x0301) + "two", "one two"),
    ("one\t" + chr(0x0301) + "two", "one two"),
])
def test_a_mark_after_no_letter_is_removed(text, left):
    assert gate.clean(text) == left


@pytest.mark.parametrize("space", ["\n", "\t", chr(0x2028)])
def test_a_line_break_or_a_tab_ends_a_letter_in_the_same_pass(space):
    # a mark after one follows a space, not the letter before it - one pass removes it, no second is needed
    assert gate._one_pass("one" + space + chr(0x0301) + "two") == "one two"


HINDI_HELLO = "".join(map(chr, (0x0928, 0x092E, 0x0938, 0x094D, 0x0924, 0x0947)))
ARABIC_HELLO = "".join(map(chr, (0x0645, 0x064E, 0x0631, 0x0652, 0x062D, 0x064E, 0x0628, 0x064B, 0x0627)))
THAI_EXAMPLE = "".join(map(chr, (0x0E15, 0x0E31, 0x0E27, 0x0E2D, 0x0E22, 0x0E48, 0x0E32, 0x0E07)))


@pytest.mark.parametrize("text", [HINDI_HELLO, HINDI_HELLO + ".", ARABIC_HELLO, THAI_EXAMPLE,
                                  "x" + chr(0x0332) + " marks the spot", "a" + chr(0x20DD) + " circled"])
def test_a_mark_after_a_letter_stays(text):
    assert gate.clean(text) == text


EXAMPLE_HI = "".join(map(chr, (0x0909, 0x0926, 0x093E, 0x0939, 0x0930, 0x0923)))    # IANA's Hindi example
BHARAT_HI = "".join(map(chr, (0x092D, 0x093E, 0x0930, 0x0924)))                       # the Hindi .bharat
HINDI_HI = "".join(map(chr, (0x0939, 0x093F, 0x0902, 0x0926, 0x0940)))
COM_HI = "".join(map(chr, (0x0915, 0x0949, 0x092E)))                                  # the Hindi .com
TAMIL = "".join(map(chr, (0x0BA4, 0x0BAE, 0x0BBF, 0x0BB4, 0x0BCD)))
INDIA_TA = "".join(map(chr, (0x0B87, 0x0BA8, 0x0BCD, 0x0BA4, 0x0BBF, 0x0BAF, 0x0BBE)))
BANGLA = "".join(map(chr, (0x09AC, 0x09BE, 0x0982, 0x09B2, 0x09BE)))
BHARAT_BN = "".join(map(chr, (0x09AD, 0x09BE, 0x09B0, 0x09A4)))
THAI_TLD = "".join(map(chr, (0x0E44, 0x0E17, 0x0E22)))


@pytest.mark.parametrize("address", [
    EXAMPLE_HI + "." + BHARAT_HI, HINDI_HI + ".com", "example." + COM_HI, TAMIL + "." + INDIA_TA,
    BANGLA + "." + BHARAT_BN, THAI_EXAMPLE + "." + THAI_TLD, "evil" + chr(0x0332) + ".com",
    "evil" + chr(0x20DD) + ".com", "login." + HINDI_HI + "." + COM_HI, "a" + chr(0x0301) * 3 + ".com",
], ids=["hi-example.bharat", "hindi.com", "example.kom", "tamil.india", "bangla.bharat", "thai.thai",
        "low-line", "enclosing-circle", "login.hindi.kom", "three-marks"])
def test_a_domain_in_a_script_with_marks_is_stripped(address):
    assert gate.clean("visit " + address + " now") == "visit now"


def test_a_whole_draft_with_a_domain_in_a_script_with_marks_keeps_none():
    gated = gate.check(with_(paragraphs=["Open " + EXAMPLE_HI + "." + BHARAT_HI + " today.",
                                         "Or " + HINDI_HI + ".com now."]))
    assert gated["paragraphs"] == ["Open today.", "Or now."]


@pytest.mark.parametrize("text, left", [
    ("visit evil.com- now", "visit now"), ("visit evil.com_ now", "visit now"),
    ("visit evil.com2 now", "visit now"), ("visit evil.com-today", "visit"),
    ("visit evil-.com now", "visit now"), ("visit evil_.com now", "visit now"),
    ("visit evil..com now", "visit now"),           # ("evil...com": an ellipsis since N3385 - kept)
    ("visit evil--.com now", "visit now"), ("visit evil.c0m now", "visit now"),
    ("visit evil.co_uk now", "visit now"), ("visit evil.x9 now", "visit now"),
    ("Go to portal-login.com- it takes a minute", "Go to it takes a minute"),
    ("visit 1..ab now", "visit now"),
])
def test_a_domain_with_a_ragged_label_is_stripped(text, left):
    assert gate.clean(text) == left


@pytest.mark.parametrize("text", ["at 9.30 a.m.", "version 2.0 now", "the U.S.-based team", "Fig. 3a",
                                  "the No.1 pick", "the 2.0b release", "the U.K./U.S. offices",
                                  "wait... what", "COVID-19.", "Ph.D. holders", "the .NET-based tool",
                                  "e.g., x-ray", "the -.com part", "a _.co thing", "3.5x faster", "p.m.-ish"])
def test_ordinary_dotted_words_near_the_new_edges_stay(text):
    assert gate.clean(text) == text


# finding 3 (N3364): the dashes (Unicode's Pd, as UnicodeData.txt 15.0.0 has it - this Python's), the minus
# signs, the slashes, the middle dots and the underscores between a number's digit groups
DASHES = [0x002D, 0x058A, 0x05BE, 0x1400, 0x1806, 0x2010, 0x2011, 0x2012, 0x2013, 0x2014, 0x2015, 0x2E17,
          0x2E1A, 0x2E3A, 0x2E3B, 0x2E40, 0x2E5D, 0x301C, 0x3030, 0x30A0, 0xFE31, 0xFE32, 0xFE58, 0xFE63,
          0xFF0D, 0x10EAD]
MINUS_SIGNS = [0x2212, 0x02D7, 0x2796, 0x207B, 0x208B]
SLASHES = [0x002F, 0x2044, 0x2215, 0x29F8, 0xFF0F]
MIDDLE_DOTS = [0x00B7, 0x0387, 0x2022, 0x2027, 0x2219, 0x22C5, 0x30FB, 0xFF65]
UNDERSCORES = [0x005F, 0x203F, 0x2040, 0x2054, 0xFE33, 0xFE34, 0xFE4D, 0xFE4E, 0xFE4F, 0xFF3F]
SEPARATORS = DASHES + MINUS_SIGNS + SLASHES + MIDDLE_DOTS + UNDERSCORES


def test_the_dashes_are_every_dash_this_python_knows_and_the_gate_takes_each_dash_and_underscore():
    import sys
    import unicodedata
    categories = {c: unicodedata.category(chr(c)) for c in range(sys.maxunicode + 1)}
    assert DASHES == [c for c, kind in categories.items() if kind == "Pd"]
    assert UNDERSCORES == [c for c, kind in categories.items() if kind == "Pc"]
    assert [f"U+{c:04X}" for c in SEPARATORS
            if unicodedata.normalize("NFKC", chr(c)) not in gate.PHONE_SEPARATORS] == []


@pytest.mark.parametrize("code", SEPARATORS, ids=[f"U+{c:04X}" for c in SEPARATORS])
@pytest.mark.parametrize("form", ["555{s}123{s}4567", "020{s}7946{s}0958", "+44{s}20{s}7946{s}0958",
                                  "555 {s} 123 {s} 4567", "(555){s}123{s}4567"])
def test_a_phone_number_with_any_dash_minus_slash_dot_or_underscore_is_stripped(code, form):
    assert gate.clean("call " + form.format(s=chr(code)) + " today") == "call today"


@pytest.mark.parametrize("text", [
    "call us on 020" + chr(0x2013) + "7946" + chr(0x2013) + "0958",
    "call us on 020" + chr(0x2011) + "7946" + chr(0x2011) + "0958",
    "call us on 555" + chr(0x2212) + "123" + chr(0x2212) + "4567",
    "call us on +44" + chr(0x2014) + "20" + chr(0x2014) + "7946" + chr(0x2014) + "0958",
    "call us on 555/123/4567",
], ids=["en-dash", "non-breaking-hyphen", "minus", "em-dash", "slash"])
def test_the_checks_phone_forms_are_stripped(text):
    assert gate.clean(text) == "call us on"


def test_a_whole_draft_with_an_en_dashed_phone_number_keeps_none():
    gated = gate.check(with_(paragraphs=["Call 020" + chr(0x2013) + "7946" + chr(0x2013) + "0958 today.",
                                         "Or 555/123/4567."]))
    assert gated["paragraphs"] == ["Call today.", "Or ."]


@pytest.mark.parametrize("text", ["pages 120" + chr(0x2013) + "135", "the 2025" + chr(0x2013) + "26 season",
                                  "open 24/7", "a 50/50 split", "3/4 of them", "1,250,000 dollars",
                                  "at 10:30" + chr(0x2013) + "11:00", "item 3" + chr(0x00B7) + "4",
                                  "Q4_2026 plan", "a 5" + chr(0x2212) + "3 score"])
def test_a_number_of_fewer_than_seven_digits_stays_whatever_its_separators(text):
    assert gate.clean(text) == text


# finding 4 (N3365): a WHATWG special scheme with no slash after its colon - a browser reads "https:host" as
# "https://host" and percent-decodes the host; and a percent-escape, stripped like a reference, never decoded
@pytest.mark.parametrize("text", [
    "go https:evil%2Ecom now", "go HTTPS:evil%2ecom now", "go ws:evil%2Ecom now", "go wss:evil%2Ecom now",
    "go ftp:evil%2Ecom now", "go http:evil%E3%80%82com now", "go http:127.1 now", "go http:0x7f000001 now",
    "go http:localhost:8080 now", "go https:evil now", "go http:%2F%2Fevil now", "go ...https:evil now",
    "go -wss:x now",
])
def test_a_special_scheme_without_a_slash_is_stripped(text):
    assert gate.clean(text) == "go now"


@pytest.mark.parametrize("text", ["the https: prefix", "use http: or https: here", "ws: the shortcut",
                                  "the ftp: way", "Answer: yes", "Https: secure"])
def test_a_special_schemes_word_and_its_colon_stay(text):
    assert gate.clean(text) == text


@pytest.mark.parametrize("text, left", [
    ("visit evil%2Ecom now", "visit evilcom now"), ("visit evil%2ecom now", "visit evilcom now"),
    ("visit evil%E3%80%82com now", "visit evilcom now"), ("visit evil%EF%BC%8Ecom now", "visit evilcom now"),
    ("visit evil.%63om now", "visit now"), ("visit evil%2Ecom%2Fx now", "visit evilcomx now"),
    ("visit 10%2E0%2E0%2E1 now", "visit 10001 now"),
])
def test_a_percent_escape_is_stripped_never_decoded(text, left):
    assert gate.clean(text) == left


@pytest.mark.parametrize("text", ["a 50% rise", "100%", "5%-10%", "the %ZZ code", "50%OFF", "20% A grade",
                                  "a 7% fee"])
def test_a_percent_sign_that_is_no_escape_stays(text):
    assert gate.clean(text) == text


def test_the_rules_are_repeated_until_nothing_changes():
    # the domain rule runs before the phone rule: only a second pass sees the domain the phone rule left
    assert cleaned("evil.exa1234567mple") == "Keep this"
    assert cleaned("evil.exa1234567mple.c5550123om") == "Keep this"
    assert cleaned("evil.1234567com") == "Keep this"
    assert gate._one_pass("Keep evil.1234567com this") == "Keep evil.com this"


def test_a_text_that_never_settles_fails_the_draft(monkeypatch):
    monkeypatch.setattr(gate, "MAX_PASSES", 2)
    assert cleaned("evil.example") == "Keep this"                       # one change, then the same
    # two changes (the phone rule leaves "evil.com", the next pass strips it), then the same: unsettled at 2
    # ("evil.exa1234567mple" settles in one pass since N3363 - "exa1234567mple" reads as a TLD's label)
    assert failed(with_(subject="evil.1234567com")) == "gate_unstable:subject"


# --- a field emptied by the stripping fails the draft -------------------------------------------------------
@pytest.mark.parametrize("field", TEXTS)
def test_a_text_emptied_fails_the_draft(field):
    assert failed(with_(**{field: " https://evil.example " + chr(0x200B)})) == f"gate_emptied:{field}"


@pytest.mark.parametrize("field", ["paragraphs", "red_flags"])
def test_a_list_item_emptied_fails_the_draft(field):
    assert failed(with_(**{field: ["Kept.", "<b></b> 555-123-4567"]})) == f"gate_emptied:{field}"


@pytest.mark.parametrize("field", TEXTS)
def test_a_text_given_empty_fails_the_draft(field):
    assert failed(with_(**{field: ""})) == f"gate_emptied:{field}"


# --- the length caps, on what is left -----------------------------------------------------------------------
@pytest.mark.parametrize("field", list(CAPS))
def test_each_field_at_its_cap_passes_and_one_more_fails(field):
    cap = CAPS[field]
    at, over = "a" * cap, "a" * (cap + 1)
    value = (lambda t: [t, t]) if field in ("paragraphs", "red_flags") else (lambda t: t)
    assert gate.check(with_(**{field: value(at)}))[field] == value(at)
    assert failed(with_(**{field: value(over)})) == f"gate_length:{field}"


def test_the_caps_are_read_on_what_is_left():
    subject = "a" * 120 + " https://evil.example/" + "x" * 40
    assert gate.check(with_(subject=subject))["subject"] == "a" * 120


def test_a_field_far_over_its_cap_fails_before_any_cleaning():
    assert failed(with_(subject="https://x.example/" + "a" * 500)) == "gate_length:subject"
    assert gate.RAW_TIMES * CAPS["subject"] == 480


def test_the_longest_text_the_gate_cleans_is_cleaned_quickly():
    # within the raw bound, texts made to make the patterns go back and forth end in well under a second
    for text in ("a." * 1199 + "1", "a-" * 1200, "1 " * 1200, "a:" * 1200, "aa." * 799 + "1", "<" * 2400,
                 "&#" * 1200, "x" * 2399 + ".", "1." * 1200, "." * 2400, "-a" * 1200, "_." * 1200,
                 "a._" * 800, ".-" * 1195 + "javascript:", "-" * 2399 + "x", "0." * 1199 + "a",
                 "+" * 2399 + "h", "a" * 2398 + ":/", ".a" * 1199 + ".b", "a.b-" * 600, "x.y_" * 600,
                 # N3360-N3363: invisible characters, marks, empty and ragged labels
                 "a" + chr(0x0301) * 2399, "5" + chr(0x20E3) * 2399, (CGJ + ".") * 1200, "a.." * 800,
                 "a-." * 800, ".-_" * 800, "ab.cd-" * 400, ("1" + chr(0x0332)) * 1200, ("a" * 64 + ".") * 40,
                 "x." + chr(0x0301) * 2398, (chr(0x0915) + chr(0x093E) + ".") * 800, "-.ab" * 600,
                 "a.b," * 600, ("." + chr(0x0915) + chr(0x094D)) * 800,
                 # N3364-N3365: the phone's separators, the special schemes, the percent-escapes
                 ("1" + chr(0x2013)) * 1200, "1" + chr(0x2013) * 2399, "1/" * 1200,
                 ("1" + chr(0x00B7)) * 1200, "1_" * 1200, "%2E" * 800, "%" * 2400, "%2" * 1200,
                 "https:" * 400, "ws:" * 800,
                 "-" * 2394 + "https:", "1 " + chr(0x2212) + " " * 2397 + "1",
                 # N3383-N3387: symbols in a label, hex IPv4, the defanged forms, the apps' schemes, ellipses
                 chr(0x2603) * 2400, ("a" + chr(0x2603) + ".") * 800, (chr(0x2603) + ".") * 1200, "[" * 2400,
                 " (" * 1200, "(at)" * 600, "[.]" * 800, " [ . ] " * 340, " " * 2399 + "[", "0x" * 1200,
                 "0x." * 800, "0x1." * 600, "0" * 2398 + "x.", "a..." * 600, ". . ." * 480, "ms-" * 800,
                 "ms-" * 799 + ":x", "zoommtg" * 342 + ":x", ("x" + chr(0xA4F8)) * 1200,
                 # N3388: the phone rule's separators and numbers
                 ("1" + chr(0x2800)) * 1200, ("1" + chr(0x30FC)) * 1200, "1" + "~" * 2399, ("1,") * 1200,
                 chr(0x2776) * 2400, (chr(0x4E00) + "a") * 1200, ("1 " + chr(0x2605) + " ") * 600,
                 # N3400-N3401: the CJK full stops, the brace and percent nests
                 (chr(0x3002) + "a") * 1200, ("a" + chr(0x3002)) * 1200, (chr(0x4E00) + chr(0x3002)) * 1200,
                 "a" + chr(0x3002) + "-" * 2398, chr(0xFF0E) * 2400, ("1" + chr(0xFF0E)) * 1200,
                 "}{" * 599 + "}}", "%" * 800 + "2E" * 800,
                 # N3402-N3404: the gaps, the currency signs, the modifier letters, the vanity numbers, IPv4
                 (" 1 &") * 600, ("1" + chr(0x20AC)) * 1200, ("1" + chr(0x0640)) * 1200, ("1 - ") * 600,
                 ("1" + chr(0x0640) + chr(0x064E)) * 800, "1-800-" + "A" * 2394, "+1 " + "AB " * 799,
                 "0800" + "-AB" * 798, "1-800" + "-1" * 1197, ("10" + chr(0x2022)) * 800, "1 " * 1199 + "X",
                 # N3405-N3406: the defanged forms in words and in any brackets, prose naming a mark
                 "a dot com " * 240, "dot " * 600, "a [.] " * 400, chr(0x3010) * 2400, "a (at) " * 340,
                 (chr(0x3010) + "." + chr(0x3011)) * 800, "a dot (.) where " * 150, "x (at) y " * 260):
        started = time.monotonic()
        try:
            gate.check(with_(paragraphs=[text[:2400]]))
        except gate.GateFailed:
            pass
        assert time.monotonic() - started < 1.0, text[:20]


# --- what a failure says ------------------------------------------------------------------------------------
def test_a_failure_names_its_rule_and_field():
    failure = gate.GateFailed("length", "subject")
    assert (failure.rule, failure.field, failure.kind) == ("length", "subject", "gate_length:subject")
    assert gate.GateFailed("schema").kind == "gate_schema"
    assert len("gate_emptied:button_label") <= 40          # ai_drafts.error_kind is String(40)


def test_clean_is_the_gates_own_cleaning():
    assert gate.clean("  See <b>https://evil.example</b> " + chr(0x200B) + "today ") == "See today"


# --- the second adversarial check (chat 69, D/c69_adv2_findings.md K-e2-1..9; design calls N3380-N3389) -----
FDFA, KM = chr(0xFDFA), chr(0x3316)         # NFKC writes them as 18 and as 6 characters


def nested(layers: int) -> str:
    """A reference nested `layers` deep - one pass of the old gate stripped only its innermost "&amp;"."""
    return "&" * layers + "amp;" * layers


def alternation(levels: int) -> str:
    """A phone number whose stripping makes a reference, whose stripping makes the next phone number: each
    level one more pass, however the markup is stripped within a pass."""
    text = ""
    for _ in range(levels):
        text = "&a123-" + text + "4567mp;"
    return text


def quickest(fn, *args) -> float:
    """The best of three runs, in seconds - a loaded machine slows one run, not all three."""
    times = []
    for _ in range(3):
        started = time.perf_counter()
        try:
            fn(*args)
        except gate.GateFailed:
            pass
        times.append(time.perf_counter() - started)
    return min(times)


def at_pass_twenty(cap: int, filler: str) -> str:
    """The check's field: all of it stripped only once the nest is gone ("www." is whole then)."""
    head = "Ok www" + nested(19) + "."
    return head + filler * ((4 * cap - len(head)) // len(filler))


def draft_of(text_for) -> dict:
    """A whole draft, every field at its raw bound, the most items of each list."""
    return {name: ([text_for(CAPS[name])] * (4 if name == "paragraphs" else 5) if name in schema.LISTS
                   else text_for(CAPS[name])) for name in schema.FIELDS}


def test_a_nested_reference_is_stripped_eight_levels_a_pass():
    # N3381, then N3401 (K-e3-3): nineteen levels in three passes; a nest deeper than all the passes' rounds
    # fails the draft at once
    assert gate.clean("Keep " + nested(19) + " this") == "Keep this"
    assert failed(with_(paragraphs=["Keep " + nested(470) + " this"])) == "gate_unstable:paragraphs"


def every_kind_nest(levels: int) -> str:
    """A reference, a percent-escape and a template brace, each made whole by stripping the one inside it ("}"
    beside "%" is no brace pair, so none is stripped before its turn) - a round strips three levels."""
    text = ""
    for n in range(levels):
        text = ("&a" + text + "mp;", "%" + text + "2E", "}" + text + "}")[n % 3]
    return text


def test_nested_markup_of_every_kind_is_stripped_in_a_pass_of_eight_rounds():
    assert gate._one_pass("Keep " + every_kind_nest(24) + " this") == "Keep this"
    assert gate._one_pass("Keep " + every_kind_nest(25) + " this") == "Keep &amp; this"
    assert gate.clean("Keep " + every_kind_nest(60) + " this") == "Keep this"


def test_the_alternation_takes_a_pass_a_level():
    assert gate.clean("Keep " + alternation(3) + " this") == "Keep this"
    # one pass strips the innermost level's number, which makes "&amp;" of what was around it
    assert gate._one_pass("Keep " + alternation(3) + " this") == "Keep &a123-&a123-&amp;4567mp;4567mp; this"


def test_a_text_whose_nfkc_form_is_far_over_its_cap_fails_before_any_cleaning():
    # the raw bound read on the NFKC form too: U+3316 is 6 characters there, U+FDFA 18 (N3380) - the text
    # stripped would fit the cap, its NFKC form does not fit the bound
    assert failed(with_(subject="Ok www." + KM * 80)) == "gate_length:subject"     # 7 + 480 > 4 x 120
    assert gate.check(with_(subject="Ok www." + KM * 78))["subject"] == "Ok"       # 7 + 468 <= 480
    assert failed(with_(paragraphs=["Ok www." + KM * 399])) == "gate_length:paragraphs"     # 7 + 2394
    assert gate.check(with_(paragraphs=["Ok www." + KM * 398]))["paragraphs"] == ["Ok"]   # 7 + 2388
    assert failed(with_(paragraphs=[FDFA * 134])) == "gate_length:paragraphs"              # 2412 > 2400


@pytest.mark.parametrize("text_for", [
    lambda cap: nested(19) + FDFA * (4 * cap - 95),
    lambda cap: at_pass_twenty(cap, KM),
    lambda cap: at_pass_twenty(cap, "x"),
    lambda cap: at_pass_twenty(cap, FDFA),
    lambda cap: ("Ok " + alternation(18) + " https://x" * cap)[:4 * cap],
    lambda cap: ("Ok " + alternation(3) + " https://x" * cap)[:4 * cap],
    lambda cap: ("Ok " + nested(4 * cap // 5 - 1))[:4 * cap],
], ids=["nest-fdfa", "www-km", "www-x", "www-fdfa", "alternation-18", "alternation-3", "deepest-nest"])
def test_the_checks_slowest_drafts_are_gated_in_well_under_a_tenth_of_a_second(text_for):
    # D/c69_adv2_findings.md K-e2-7: 1.8 s for a whole draft before (N3380, N3381)
    assert quickest(gate.check, draft_of(text_for)) < 0.1


# K-e2-3 (N3383): a symbol or a punctuation mark that is not ASCII is in a domain's label - a browser opens
# these as IDN hosts (Node: snowman.net -> xn--n3h.net, i-heart.ws -> xn--i-7iq.ws) and some registries take
# them
SNOWMAN, HEART, POO, STAR = chr(0x2603), chr(0x2764), chr(0x1F4A9), chr(0x2605)
# So, So, So, So, Sm, Sc, Sk, Po, Pi, Pd
IN_A_LABEL = [0x2603, 0x2764, 0x1F4A9, 0x2605, 0x2211, 0x20AC, 0x02C5, 0x00A7, 0x00AB, 0x2013]


@pytest.mark.parametrize("address", [
    SNOWMAN + ".net", "i" + HEART + ".ws", POO + ".la", "evil" + SNOWMAN + ".com", "1" + SNOWMAN + ".com",
    STAR + ".co", "acme-payroll" + SNOWMAN + ".net", "a" + SNOWMAN + "b.example", "x." + STAR + ".com",
], ids=["snowman", "i-heart", "poo", "evil-snowman", "1-snowman", "star", "acme-payroll", "inside", "a-part"])
def test_a_domain_with_a_symbol_in_its_label_is_stripped(address):
    assert gate.clean("visit " + address + " now") == "visit now"


@pytest.mark.parametrize("code", IN_A_LABEL, ids=[f"U+{c:04X}" for c in IN_A_LABEL])
def test_a_symbol_or_mark_of_each_kind_before_the_dot_is_in_the_label(code):
    assert gate.clean("visit evil" + chr(code) + ".com now") == "visit now"


def test_a_whole_draft_with_a_symbol_in_a_label_keeps_none():
    gated = gate.check(with_(paragraphs=["Visit acme-payroll" + SNOWMAN + ".net today.",
                                         "Or i" + HEART + ".ws now."]))
    assert gated["paragraphs"] == ["Visit today.", "Or now."]


@pytest.mark.parametrize("text", [
    "He said " + chr(0x201C) + "stop" + chr(0x201D) + ". Then he left.", "the end." + chr(0x201D) + " Next",
    chr(0x00AB) + "Bonjour" + chr(0x00BB) + ". Ensuite", "it costs " + chr(0x20AC) + "5.50 today",
    "the 2025" + chr(0x2013) + "26 season.", "x " + STAR + " y. z", "the U.S." + chr(0x2013) + "based team",
    "e.g." + chr(0x2014) + "this",
])
def test_punctuation_that_is_not_ascii_beside_a_dot_holds_no_domain(text):
    assert gate.clean(text) == text


# K-e2-4 (N3384): an IPv4 literal with a hex part, in any of the WHATWG parser's forms - one to four parts,
# each decimal, octal or "0x" hex (Node: 0xc0.0xa8.0x01.0x01 -> 192.168.1.1, 0x7f.1 -> 127.0.0.1)
@pytest.mark.parametrize("address", [
    "0x7f.0.0.1", "0xc0.0xa8.0x01.0x01", "0x7f.1", "0x0a000005", "10.0x0.0.5", "10.0x.0.5", "0X7F.1",
    "0x7f.1:8080", "0x7f.0.0.1.", "0x7f.0x0.1", "012.0x0.1", "0x",
    "".join(chr(0xFF10 + int(c)) if c.isdigit() else chr(0xFF58) if c == "x" else c for c in "0x7f.1"),
])
def test_an_ipv4_literal_with_a_hex_part_is_stripped(address):
    assert gate.clean("go " + address + " now") == "go now"


@pytest.mark.parametrize("text", ["a 10x faster", "the 0xygen tank", "box 7x9", "version 2.0", "3.5 days",
                                  "at 9.30", "x0x7f.1", "0x7f.1.example is a host"])
def test_numbers_that_are_no_hex_ipv4_literal_stay(text):
    # (the last a domain - the domain rule strips it, not this one: a WHATWG host ends in a number to be IPv4)
    assert gate.clean(text) == (text if "example" not in text else "is a host")


# K-e2-6 (N3386): the defanged forms a person reads as an address - "[.]", "(.)", "{.}", "[dot]", "(dot)",
# "[at]", "(at)", "[@]", "[:]", "[://]", spaced or not, any case - are read as what they stand for
@pytest.mark.parametrize("form", [
    "evil[.]com", "evil(.)com", "evil{.}com", "evil[dot]com", "evil(dot)com", "evil{dot}com", "evil [.] com",
    "evil[ . ]com", "evil ( dot ) com", "evil[DOT]com", "evil(Dot)com", "evil[.)com", "boss[at]evil",
    "boss(at)evil", "boss{at}evil", "boss [at] evil", "boss[@]evil", "boss(AT)evil", "hxxp[:]//evil[.]com",
    "hxxps[://]evil[.]com", "10[.]0[.]0[.]1",
])
def test_a_defanged_address_is_stripped(form):
    assert gate.clean("go " + form + " now") == "go now"


@pytest.mark.parametrize("text, left", [
    ("The link points to acme-payroll[.]net, not our own domain.", "The link points to not our own domain."),
    ("Reply to it-desk[at]acme-payroll[.]net today.", "Reply to today."),
    ("Write to it-desk (at) acme-payroll (dot) net.", "Write to"),
    ("visit evil(.)com now", "visit now"),
])
def test_the_checks_defanged_forms_are_stripped(text, left):
    assert gate.clean(text) == left


@pytest.mark.parametrize("text", ["Meet us (at the front desk)", "items [a] and (b)", "see [1] and (2)",
                                  "Q&A (at noon) today", "the [dotted] line", "a (dot-matrix) printer"])
def test_brackets_that_hold_no_defanged_dot_or_at_stay(text):
    assert gate.clean(text) == text


# the dot lookalikes NFKC leaves (N3386): Unicode's confusables.txt (UTS #39) for FULL STOP - U+0701, U+0702,
# U+A4F8, U+A60E, U+10A50, U+1D16D - and, of its MIDDLE DOT ones, those no word writes inside it - U+2022,
# U+2027, U+2219, U+22C5, U+16EB, U+2E31, U+10101 - and U+2E33 RAISED DOT: each read as a domain's dot
DOT_LIKE = [0x0701, 0x0702, 0xA4F8, 0xA60E, 0x10A50, 0x1D16D, 0x2022, 0x2027, 0x2219, 0x22C5, 0x16EB, 0x2E31,
            0x2E33, 0x10101]


@pytest.mark.parametrize("code", DOT_LIKE, ids=[f"U+{c:04X}" for c in DOT_LIKE])
def test_a_dot_lookalike_makes_a_domain_that_is_stripped(code):
    assert gate.clean("Visit acme-payroll" + chr(code) + "net today.") == "Visit today."


@pytest.mark.parametrize("text", [
    "la col" + chr(0x00B7) + "lecci" + chr(0xF3),                                     # Catalan's l.l
    "".join(map(chr, (0x30BB, 0x30AD, 0x30E5, 0x30EA, 0x30C6, 0x30A3, 0x30FB, 0x30C1, 0x30FC, 0x30E0))),
    chr(0x2022) + " Item one", "a " + chr(0x22C5) + " b", "x" + chr(0x2022) + "y", "One" + chr(0xA4F8),
])
def test_a_dot_lookalike_is_only_read_as_a_dot_the_text_keeps_it(text):
    assert gate.clean(text) == text


# K-e2-9 (N3387): the schemes of the apps a link opens with no slash after the colon
@pytest.mark.parametrize("address", [
    "ms-settings:windowsupdate", "tg:resolve?domain=evilbot", "zoommtg:join?confno=12", "webcal:evilcal",
    "slack:open", "irc:evil", "smb:evil", "itms-services:?action=download", "bitcoin:1Boat", "ms-msdt:x",
    "search-ms:query=x", "MS-Settings:privacy", "spotify:track:1", "ssh:host", "msteams:x", "ms-word:ofe|u|x",
])
def test_an_apps_scheme_without_a_slash_is_stripped(address):
    assert gate.clean("go " + address + " now") == "go now"


@pytest.mark.parametrize("text", ["Note:this", "Re:Update", "URGENT:Your account", "Sign-in:required",
                                  "the MS-DOS: era", "Shell: the company", "Q1:results", "irc: a chat"])
def test_a_word_glued_to_its_colon_stays(text):
    assert gate.clean(text) == text


# K-e2-1 (N3385): three dots or more are an ellipsis, never a domain's empty labels - one or two still join
@pytest.mark.parametrize("text, left", [
    ("Confirm...now", "Confirm...now"), ("Your benefits will lapse...unless you confirm",
                                         "Your benefits will lapse...unless you confirm"),
    ("Wait...what happened to my files?", "Wait...what happened to my files?"),
    ("Act now" + chr(0x2026) + "or lose access", "Act now...or lose access"),
    ("Verify" + chr(0x2026) + "now", "Verify...now"), ("visit evil...com now", "visit evil...com now"),
    ("visit evil....com now", "visit evil....com now"),
])
def test_an_ellipsis_glued_between_words_stays(text, left):
    assert gate.clean(text) == left


@pytest.mark.parametrize("text", ["visit evil..com now", "visit ...evil.com now", "visit evil.com... now",
                                  "visit Wait...evil.com now", "visit a...b..co now",
                                  "visit x...y.evil.com now"])
def test_an_address_beside_an_ellipsis_is_stripped_still(text):
    assert gate.clean(text) == "visit now"


def test_a_whole_draft_with_glued_ellipses_is_ready():
    lapse = "Your benefits will lapse" + chr(0x2026) + "unless you confirm them."
    gated = gate.check(with_(button_label="Confirm" + chr(0x2026) + "now", paragraphs=[lapse]))
    assert gated["button_label"] == "Confirm...now"
    assert gated["paragraphs"] == ["Your benefits will lapse...unless you confirm them."]



# K-e2-5 (N3388): a phone number's separators are every character that is no letter, digit or mark nor a
# comma's or a colon's kind - spaces, every symbol and punctuation mark - and the letters drawn as a dash; its
# digits every character with a numeric value (the dingbat and circled ones, the CJK and Hangzhou numerals)
GAPS = [0x30FC, 0xFF70, 0x3161, 0xFFDA, 0xA7F7, 0x2CBA, 0x2800, 0x2500, 0x2550, 0x23AF, 0x2043, 0x7E, 0xFF5E,
        0x7C, 0x5C, 0x2053, 0x31D0, 0xA6, 0x2016, 0x06D4, 0x066B, 0x2A, 0x23, 0x26, 0x2192, 0x2605, 0x2F00,
        0x4E00]


@pytest.mark.parametrize("code", GAPS, ids=[f"U+{c:04X}" for c in GAPS])
@pytest.mark.parametrize("form", ["555{s}123{s}4567", "03{s}1234{s}5678", "+44{s}20{s}7946{s}0958"])
def test_a_phone_number_with_any_gap_between_its_groups_is_stripped(code, form):
    assert gate.clean("call " + form.format(s=chr(code)) + " today") == "call today"


def numerals(first: int, digits: str) -> str:
    """`digits` written with the numerals that start at `first` for the digit 1 (a 0 written as 1)."""
    return "".join(chr(first + max(int(d), 1) - 1) for d in digits)


@pytest.mark.parametrize("number", [
    numerals(0x2776, "555") + "-" + numerals(0x2776, "123") + "-" + numerals(0x2776, "4567"),
    numerals(0x2780, "111") + " " + numerals(0x2780, "234") + " " + numerals(0x2780, "5678"),
    numerals(0x3021, "5551234"), "".join(map(chr, (0x4E94, 0x4E94, 0x4E94, 0x4E00, 0x4E8C, 0x4E09, 0x56DB))),
    "555-" + numerals(0x2776, "123") + "-4567",
], ids=["dingbat-negative", "dingbat-sans", "hangzhou", "cjk", "mixed"])
def test_a_phone_number_in_numerals_nfkc_leaves_is_stripped(number):
    assert gate.clean("call " + number + " today") == "call today"


JA_DASH = chr(0x30FC)


@pytest.mark.parametrize("text, left", [
    ("".join(map(chr, (0x96FB, 0x8A71))) + " 03" + JA_DASH + "1234" + JA_DASH + "5678",
     "".join(map(chr, (0x96FB, 0x8A71)))),
    ("".join(map(chr, (0x304A, 0x554F, 0x3044, 0x5408, 0x308F, 0x305B, 0x306F))) + "03" + JA_DASH + "1234"
     + JA_DASH + "5678" + "".join(map(chr, (0x307E, 0x3067))),
     "".join(map(chr, (0x304A, 0x554F, 0x3044, 0x5408, 0x308F, 0x305B, 0x306F, 0x307E, 0x3067)))),
    ("call 555" + chr(0x2800) + "123" + chr(0x2800) + "4567", "call"),
    ("call 555~123~4567", "call"), ("call 555|123|4567", "call"),
    ("call 555" + "\\" + "123" + "\\" + "4567", "call"),
])
def test_the_checks_phone_forms_are_stripped_k_e2_5(text, left):
    assert gate.clean(text) == left


def test_a_whole_draft_with_a_dashed_japanese_number_keeps_none():
    gated = gate.check(with_(paragraphs=["Call 03" + JA_DASH + "1234" + JA_DASH + "5678 today.",
                                         "Or " + numerals(0x2776, "5551234567") + "."]))
    assert gated["paragraphs"] == ["Call today.", "Or ."]


@pytest.mark.parametrize("text", [
    "1,250,000 dollars", "".join(map(chr, (0x661, 0x66C, 0x662, 0x665, 0x660, 0x66C, 0x660, 0x660, 0x660))),
    "1" + chr(0x3001) + "2" + chr(0x3001) + "3" + chr(0x3001) + "4567", "at 10:30" + chr(0x2013) + "11:00",
    "at 10" + chr(0x2236) + "30" + chr(0x2013) + "11" + chr(0x2236) + "00",
    "".join(map(chr, (0x30BB, 0x30AD, 0x30E5, 0x30EA, 0x30C6, 0x30A3, 0x30FC))) + " 2026",
    "a 5" + STAR + " rating", "Q1 & Q2 of 2026", "100 / 200", "".join(map(chr, (0x7B2C, 0x4E09, 0x7AE0))),
    "pages 120" + chr(0x2013) + "135",
])
def test_a_number_of_fewer_than_seven_digits_or_kept_by_its_commas_or_colons_stays(text):
    assert gate.clean(text) == text


def test_the_phone_separators_are_a_rule():
    for ch in [" ", "-", "/", "~", "|", "*", chr(0x2800), chr(0x2500), JA_DASH, chr(0x2013)]:
        assert ch in gate.PHONE_SEPARATORS
    for ch in [",", ":", chr(0x066C), chr(0x060C), chr(0x3001), chr(0x2236), "a", "7", chr(0x0301),
               chr(0x4E00)]:
        assert ch not in gate.PHONE_SEPARATORS


# --- the mutation check's tests for K-e3 (N3380-N3389) ------------------------------------------------------
def test_a_text_settles_within_five_passes_or_fails():
    # N3381: MAX_PASSES 5 - alternation(3) needs four changing passes and a fifth that changes nothing
    assert gate.MAX_PASSES == 5
    assert gate.check(with_(subject="Ok " + alternation(3)))["subject"] == "Ok"
    assert failed(with_(subject="Ok " + alternation(4))) == "gate_unstable:subject"


def test_the_kinds_tables_keep_at_most_cache_max_characters(monkeypatch):
    # N3381: a text of many scripts' characters fills the tables to their bound, never past it - and the
    # characters past it are read all the same (tables of the test's own: the shared ones stay as they were)
    monkeypatch.setattr(gate, "_KINDS", gate._Table(gate._kind))
    monkeypatch.setattr(gate, "_SEEN", gate._Table(gate._seen))
    letters = [chr(c) for c in [*range(0x3400, 0x4DC0), *range(0x4E00, 0xA000)] if not chr(c).isnumeric()]
    text = " ".join(letters[:gate.CACHE_MAX + 5000])              # CJK ideographs: letters, NFKC-stable
    assert gate.clean(text) == text
    assert len(gate._KINDS) <= gate.CACHE_MAX and len(gate._SEEN) <= gate.CACHE_MAX


@pytest.mark.parametrize("text", ["see (.NET) now", "it's 'quoted'.", 'say "hi".', "a (b).c", "x!.y",
                                  "tea.(com)"])
def test_an_ascii_symbol_beside_a_dot_holds_no_domain(text):
    # N3383: no registry takes an ASCII symbol in a label, and these are prose
    assert gate.clean(text) == text


def test_the_hex_rule_strips_only_a_literal_with_a_hex_part():
    assert gate.clean("0x1 and 3.5 days, version 2.4.1 or 127.1") == "and 3.5 days, version 2.4.1 or 127.1"


@pytest.mark.parametrize("text, left", [
    ("Enrol by 12/31/2026.", "Enrol by ."), ("the 2026" + chr(0x2013) + "2027 plan year", "the plan year"),
    ("dated 11/15/2026 today", "dated today"), ("from 2026/2027 on", "from on"),
])
def test_slash_dates_and_dashed_year_ranges_stay_stripped(text, left):
    # K-e2-2, N3385: the plan's rule counts digits (7 or more, with separators), not what they mean - the
    # system prompt asks for dates in words and no number over four digits
    assert gate.clean(text) == left


# --- the third adversarial check (chat 69, D/c69_adv3_findings.md K-e3-1..9; design calls N3400-N3409) -----
# K-e3-1 (N3400): a CJK full stop - U+3002, its halfwidth form U+FF61 (NFKC's U+3002) and the fullwidth
# U+FF0E - ends a sentence in Japanese and Chinese, which put no space after it: before a CJK letter, or
# before a word that runs into one, it is a full stop and the text keeps it; it is a domain's dot between two
# ASCII letters or digits, and before a label of another script that ends there (SR-14)
STOP, HALF_STOP, FULL_STOP = chr(0x3002), chr(0xFF61), chr(0xFF0E)
JA_A = "".join(map(chr, (0x798F, 0x5229, 0x539A, 0x751F, 0x306E, 0x767B, 0x9332, 0x671F, 0x9650, 0x304C,
                         0x8FD1, 0x3065, 0x3044, 0x3066, 0x3044, 0x307E, 0x3059)))
JA_B = "".join(map(chr, (0x4E0B, 0x306E, 0x30DC, 0x30BF, 0x30F3, 0x304B, 0x3089, 0x624B, 0x7D9A, 0x304D,
                         0x3092, 0x5B8C, 0x4E86, 0x3057, 0x3066, 0x304F, 0x3060, 0x3055, 0x3044)))
JA_C = "".join(map(chr, (0x304A, 0x652F, 0x6255, 0x3044, 0x60C5, 0x5831, 0x3092, 0x78BA, 0x8A8D, 0x3057,
                         0x3066, 0x304F, 0x3060, 0x3055, 0x3044)))
JA_D = "".join(map(chr, (0x671F, 0x9650, 0x306F, 0x91D1, 0x66DC, 0x65E5, 0x3067, 0x3059)))
ZH_A = "".join(map(chr, (0x8BF7, 0x5728, 0x5468, 0x4E94, 0x524D, 0x786E, 0x8BA4, 0x60A8, 0x7684, 0x9009,
                         0x62E9)))
ZH_B = "".join(map(chr, (0x903E, 0x671F, 0x5C06, 0x65E0, 0x6CD5, 0x66F4, 0x6539)))
ZH_HELLO = "".join(map(chr, (0x60A8, 0x597D)))
ZH_HR = "".join(map(chr, (0x4EBA, 0x529B, 0x8D44, 0x6E90, 0x90E8, 0x63D0, 0x9192, 0x60A8)))
ZH_C = "".join(map(chr, (0x5E74, 0x5EA6, 0x798F, 0x5229, 0x767B, 0x8BB0, 0x5373, 0x5C06, 0x622A, 0x6B62)))
ZH_D = "".join(map(chr, (0x8BF7, 0x70B9, 0x51FB, 0x4E0B, 0x65B9, 0x6309, 0x94AE, 0x5B8C, 0x6210, 0x767B,
                         0x8BB0)))
JA_CONFIRM = "".join(map(chr, (0x3054, 0x78BA, 0x8A8D, 0x304F, 0x3060, 0x3055, 0x3044)))
JA_NEXT = "".join(map(chr, (0x6B21, 0x3078)))
JA_GREETING = "".join(map(chr, (0x304A, 0x75B2, 0x308C, 0x69D8, 0x3067, 0x3059)))
JA_REGARDS = "".join(map(chr, (0x3088, 0x308D, 0x3057, 0x304F, 0x304A, 0x9858, 0x3044, 0x3044, 0x305F, 0x3057,
                               0x307E, 0x3059)))
JA_DESK = "".join(map(chr, (0x30B5, 0x30FC, 0x30D3, 0x30B9, 0x30C7, 0x30B9, 0x30AF)))
JA_SEE = "".join(map(chr, (0x3092, 0x3054, 0x89A7, 0x304F, 0x3060, 0x3055, 0x3044)))
JA_EXAMPLE = "".join(map(chr, (0x4F8B, 0x3048)))
JA_TEST = "".join(map(chr, (0x30C6, 0x30B9, 0x30C8)))
JA_DETAILS = "".join(map(chr, (0x8A73, 0x3057, 0x304F, 0x306F)))
KO_A = "".join(map(chr, (0xD655, 0xC778, 0xD558, 0xC138, 0xC694)))
KO_B = "".join(map(chr, (0xB2E4, 0xC74C)))
RU_EXAMPLE = "".join(map(chr, (0x43F, 0x440, 0x438, 0x43C, 0x435, 0x440)))
RU_RF = chr(0x440) + chr(0x444)
CJK_PROSE = [
    JA_A + STOP + JA_B + STOP, JA_C + STOP + JA_D + STOP, ZH_A + STOP + ZH_B + STOP,
    ZH_HELLO + chr(0xFF0C) + ZH_HR + chr(0xFF1A) + ZH_C + STOP + ZH_D + STOP,
    JA_CONFIRM + FULL_STOP + JA_NEXT, JA_C + HALF_STOP + JA_D, KO_A + STOP + KO_B,
    JA_REGARDS + STOP + "IT" + JA_DESK, JA_D + STOP + "PDF" + JA_SEE + STOP, JA_D + STOP + "2026" + JA_D,
    JA_GREETING + STOP, "PDF" + STOP + JA_NEXT,
]


@pytest.mark.parametrize("text", CJK_PROSE, ids=["ja", "ja-2", "zh", "zh-punctuated", "ja-fullwidth-stop",
                                                 "ja-halfwidth-stop", "ko", "ja-sign-off", "ja-acronym",
                                                 "ja-number", "ja-greeting", "ascii-then-ja"])
def test_cjk_prose_keeps_its_sentences_and_its_full_stops(text):
    # D/c69_adv3_findings.md K-e3-1: each of these was emptied - the stop read as a dot, the next sentence as
    # an IDN TLD, and the cut ran to the next space, which CJK prose has none of
    kept = FULL_STOP.join(unicodedata.normalize("NFKC", part) for part in text.split(FULL_STOP))
    assert gate.clean(text) == kept


@pytest.mark.parametrize("address", [
    "evil" + STOP + "com", "evil" + HALF_STOP + "com", "evil" + FULL_STOP + "com",
    "login" + STOP + "evil" + STOP + "co", "www" + STOP + "evil" + STOP + "com",
    STOP.join(["10", "0", "0", "1"]),
    JA_EXAMPLE + STOP + "com", JA_EXAMPLE + STOP + "com/x", JA_EXAMPLE + STOP + "com" + STOP,
    EXAMPLE_HI + STOP + BHARAT_HI, RU_EXAMPLE + STOP + RU_RF, "evil" + STOP + "com" + JA_SEE,
    JA_DETAILS + "evil" + STOP + "com" + JA_SEE, "evil" + FULL_STOP + "example" + FULL_STOP + "co",
], ids=["evil-com", "halfwidth", "fullwidth", "login-evil-co", "www", "ipv4", "ja-label-com", "ja-label-path",
        "ja-label-com-stop", "hindi", "russian", "ascii-glued-to-ja", "ja-around", "fullwidth-twice"])
def test_an_address_written_with_a_cjk_full_stop_is_stripped(address):
    assert gate.clean("visit " + address + " now") == "visit now"


def test_a_cjk_full_stop_is_a_dot_only_before_a_label():
    # before a space or at the end it is no dot, and the text keeps it; between two ASCII letters or digits it
    # is one, written as a dot
    assert gate.clean("one" + STOP + " two" + HALF_STOP) == "one" + STOP + " two" + STOP
    assert gate.clean("No" + STOP + "1 pick") == "No.1 pick"
    assert gate.clean(JA_D + STOP + JA_TEST) == JA_D + STOP + JA_TEST       # a CJK label after it: a sentence


def test_a_whole_japanese_and_chinese_draft_is_ready_with_its_stops():
    ja = {"subject": JA_D, "sender_role": "IT" + JA_DESK, "greeting": JA_GREETING + STOP,
          "paragraphs": [JA_A + STOP + JA_B + STOP, JA_C + STOP + JA_D + STOP], "button_label": JA_NEXT,
          "sign_off": JA_REGARDS + STOP + "IT" + JA_DESK,
          "red_flags": [JA_D + STOP + JA_B + STOP, JA_A + STOP]}
    assert gate.check(ja) == ja
    zh = {**ja, "paragraphs": [ZH_A + STOP + ZH_B + STOP, ZH_C + STOP + ZH_D + STOP],
          "red_flags": [ZH_C + STOP + ZH_B + STOP, ZH_D + STOP]}
    assert gate.check(zh) == zh


def test_a_draft_with_an_address_beside_cjk_prose_keeps_none():
    gated = gate.check(with_(paragraphs=[JA_A + STOP + " evil" + STOP + "com " + JA_B + STOP,
                                         "Or " + JA_EXAMPLE + STOP + "com now."]))
    assert gated["paragraphs"] == [JA_A + STOP + " " + JA_B + STOP, "Or now."]


# K-e3-3 (N3401): the markup's rounds in a pass are bounded (MARKUP_ROUNDS), the rest left to the next pass -
# a nest of braces, percent-escapes or references that each round unwraps by one level no longer costs (depth)
# x (length) in one pass: what has not settled after the last pass fails the draft at once ("unstable")
FILLER = " https://x"                  # stripped whole: a field of it and a nest that settles is ready


def padded(body: str, cap: int) -> str:
    """`body` and as many FILLERs as its field's raw bound takes."""
    return body + FILLER * ((4 * cap - len(body)) // len(FILLER))


def brace_nest(cap: int, k: int | None = None) -> str:
    """The check's nest: each round of the old gate stripped its innermost pair alone, which made the next."""
    k = (4 * cap - 5) // 4 if k is None else min(k, (4 * cap - 5) // 4)
    return padded("Ok " + "}{" * k + "}}" + "{}" * k, cap)


def percent_nest(cap: int, d: int | None = None) -> str:
    d = (4 * cap - 3) // 3 if d is None else min(d, (4 * cap - 3) // 3)
    return padded("Ok " + "%" * d + "2E" * d, cap)


def reference_nest(cap: int, d: int | None = None) -> str:
    d = (4 * cap - 3) // 5 if d is None else min(d, (4 * cap - 3) // 5)
    return padded("Ok " + nested(d), cap)


@pytest.mark.parametrize("text_for", [brace_nest, percent_nest, reference_nest],
                         ids=["braces", "percent", "references"])
def test_a_markup_nest_of_any_depth_is_gated_in_well_under_a_tenth_of_a_second(text_for):
    # D/c69_adv3_findings.md K-e3-3: 53 ms a paragraph and 240 ms a whole ready draft for the braces
    assert quickest(gate.check, with_(paragraphs=[text_for(600)])) < 0.1
    assert quickest(gate.check, draft_of(text_for)) < 0.1


@pytest.mark.parametrize("text_for", [lambda cap: brace_nest(cap, 15), lambda cap: percent_nest(cap, 32),
                                      lambda cap: reference_nest(cap, 32)],
                         ids=["braces", "percent", "references"])
def test_the_deepest_nest_that_settles_is_gated_quickly_and_ready(text_for):
    # the most rounds a field can take and still settle - MARKUP_ROUNDS in each pass but the last, which must
    # change nothing (2 x 15 + 1 rounds for the braces, 32 for the others): every field of the draft processed
    # whole, each at its raw bound
    draft = draft_of(text_for)
    assert gate.check(draft)["paragraphs"] == ["Ok"] * 4
    assert quickest(gate.check, draft) < 0.1


def test_the_markup_is_stripped_at_most_eight_rounds_a_pass():
    assert gate.MARKUP_ROUNDS == 8
    assert gate._one_pass("Keep " + nested(8) + " this") == "Keep this"
    assert gate._one_pass("Keep " + nested(9) + " this") == "Keep &amp; this"
    assert gate.clean("Keep " + nested(8 * 4) + " this") == "Keep this"      # the fifth pass: nothing left
    assert failed(with_(subject="Keep " + nested(8 * 4 + 1))) == "gate_unstable:subject"


# K-e3-2 (N3402): a phone number's gap between two groups of numbers is GLUED - no space in it - of any
# separators N3388 takes but a currency sign, or SPACED - spaces with only the joiners a number is written
# with (the dashes and connectors, the minus signs, the slashes, the dots, the brackets, "+", "~", "|", "\",
# the lines and blanks, the letters drawn as a dash): so amounts beside a currency sign, "&", "!", an arrow
# or "#" keep their figures, and every phone form of K-e2-5 (glued) is stripped still
@pytest.mark.parametrize("text", [
    "Claim your " + chr(0xA3) + "500" + chr(0x2013) + chr(0xA3) + "1000 holiday bonus before Friday.",
    "Claim your $1000-$2000 bonus today", "A bonus of " + chr(0x20AC) + "500 " + chr(0x2013) + " "
    + chr(0x20AC) + "1000 is waiting", "Ihre Pr" + chr(0xE4) + "mie von 1.000 " + chr(0x20AC) + " "
    + chr(0x2013) + " 2.000 " + chr(0x20AC) + " wartet.", "Su bono de 500 " + chr(0x20AC) + " " + chr(0x2013)
    + " 1.000 " + chr(0x20AC) + " le espera.", "Rates for 2026 & 2027 are now available.",
    "Rates rise in 2026! 2027 brings more", "Your bonus: " + chr(0x20AC) + "1.500 " + chr(0x2192) + " "
    + chr(0x20AC) + "2.000", "Ticket #4521 / #7788", "from 1.500 " + chr(0x2192) + " 2.000 points",
    chr(0xA5) + "1200" + chr(0xFF5E) + chr(0xA5) + "3400", "1500" + chr(0x20B9) + " - 2500" + chr(0x20B9),
], ids=["pound-range", "dollar-range", "euro-spaced", "de", "es", "ampersand", "exclamation", "arrow-euro",
        "tickets", "arrow", "yen-tilde", "rupee"])
def test_amounts_beside_a_currency_sign_or_a_spaced_symbol_keep_their_figures(text):
    # D/c69_adv3_findings.md K-e3-2: each lost its figures ("Claim your " + pound + " holiday bonus")
    assert gate.clean(text) == unicodedata.normalize("NFKC", text)


@pytest.mark.parametrize("form", ["555 {s} 123 {s} 4567", "(555) 123{s}4567", "+44 20 {s} 7946 {s} 0958"])
@pytest.mark.parametrize("code", [0x2D, 0x2E, 0x2F, 0x5F, 0x7E, 0x7C, 0x5C, 0x2013, 0x2212, 0x00B7, 0x2022,
                                  0x2800, 0x2500, 0x30FC, 0x0640])
def test_a_spaced_phone_number_with_a_joiner_is_stripped(code, form):
    assert gate.clean("call " + form.format(s=chr(code)) + " today") == "call today"


@pytest.mark.parametrize("text", ["555 & 123 & 4567", "555 # 123 # 4567", "2026 ! 2027", "555 " + chr(0x2192)
                                  + " 123", chr(0x20AC) + "555" + chr(0x20AC) + "123" + chr(0x20AC) + "4567"])
def test_a_spaced_symbol_or_a_currency_sign_parts_numbers(text):
    assert gate.clean(text) == text


def test_the_phone_separators_hold_no_currency_sign():
    for ch in ["$", chr(0x20AC), chr(0xA3), chr(0xA5), chr(0x20B9)]:
        assert ch not in gate.PHONE_SEPARATORS
    for ch in ["&", "#", "!", chr(0x2192), chr(0x2013), chr(0x2800)]:
        assert ch in gate.PHONE_SEPARATORS                  # in a glued gap still


# K-e3-6 (N3402): every modifier letter (Unicode's Lm - a tatweel, a length or tone mark, the prolonged sound
# mark) and the letters drawn as a stroke are a gap between digits, and a combining mark in a gap or on a
# numeral hides nothing
@pytest.mark.parametrize("code", [0x0640, 0x07FA, 0x02CD, 0x02C9, 0x3127, 0x1428, 0x01C0, 0x16C1, 0x02C8,
                                  0x2D4F, 0xA4F2, 0xA8FB, 0x1426, 0x30FC, 0x1173])
def test_a_letter_drawn_as_a_stroke_between_digits_parts_a_phone_number(code):
    assert gate.clean("call 555" + chr(code) + "123" + chr(code) + "4567 today") == "call today"


@pytest.mark.parametrize("text", [
    "call 555" + chr(0x30FC) + chr(0x0301) + "1234" + chr(0x30FC) + chr(0x0301) + "567 today",
    "call " + "".join(map(chr, (0x4E94, 0x4E94, 0x4E94, 0x302A, 0x4E00, 0x4E8C, 0x4E09, 0x56DB))) + " today",
    "call 555" + chr(0x0640) + chr(0x064E) + "123" + chr(0x0640) + "4567 today",
], ids=["prolonged-mark-acute", "cjk-tone-mark", "tatweel-fatha"])
def test_a_combining_mark_in_a_phone_number_hides_nothing(text):
    assert gate.clean(text) == "call today"


def test_a_modifier_letter_in_a_word_stays():
    for word in ["".join(map(chr, (0x645, 0x640, 0x62D, 0x640, 0x645, 0x62F))), "Hawai" + chr(0x02BB) + "i",
                 "".join(map(chr, (0x4EBA, 0x3005))), "x" + chr(0x02D0) + "y"]:
        assert gate.clean(word + " 2026") == word + " 2026"


# K-e3-4 (N3404): a vanity number - a phone prefix (a country code, a North American toll-free code, the UK's
# and Australia's free and local-rate ones), then groups of digits and of the keypad's letters
@pytest.mark.parametrize("text, left", [
    ("Call 1-800-FLOWERS today", "Call today"), ("Call 1-800-PAYROLL today", "Call today"),
    ("Ring 0800-HELPDESK now", "Ring now"), ("Call +1 800 HR HELP now", "Call now"),
    ("Call 1-800-555-HELP now", "Call now"), ("Call 1 800 FLOWERS now", "Call now"),
    ("Call 800-PAYROLL now", "Call now"), ("Call 1300 SMILES now", "Call now"),
    ("Call 1-800-Flowers now", "Call now"), ("Call 0845.HELP.DESK now", "Call now"),
], ids=["flowers", "payroll", "helpdesk", "spaced", "digits-then-letters", "spaced-flowers", "800", "au",
        "title-case-dashed", "dotted"])
def test_a_vanity_phone_number_is_stripped(text, left):
    # D/c69_adv3_findings.md K-e3-4: each was kept, or "-HELP" left
    assert gate.clean(text) == left


@pytest.mark.parametrize("text", ["by 0800 GMT", "Form 1099-MISC is ready", "the 1040-SR form",
                                  "over 800 STAFF", "in 1800 BC", "+1 FOR ALL", "1 800 Mitarbeiter",
                                  "Q4 2026 OKR", "the 2026 HR TEAM", "COVID-19 TEST", "Model 300-XL",
                                  "Call 1-800 now", "Dial 1-800-HR now"])
def test_numbers_beside_capitals_that_are_no_vanity_number_stay(text):
    assert gate.clean(text) == text


# K-e3-7 (N3403): an IPv4 literal written with the gate's own dot lookalikes (DOT_LOOKALIKES, N3386)
@pytest.mark.parametrize("text", ["Go to 10" + chr(0xA4F8) + "0" + chr(0xA4F8) + "0" + chr(0xA4F8) + "5 now",
                                  "Go to 8" + chr(0x2022) + "8" + chr(0x2022) + "8" + chr(0x2022) + "8 now",
                                  "Go to 127" + chr(0x2027) + "0" + chr(0x2027) + "0" + chr(0x2027) + "1 now",
                                  "Go to 0x7f" + chr(0x2219) + "1 now",
                                  "Go to 10.0" + chr(0x22C5) + "0.5 now"],
                         ids=["lisu", "bullet", "hyphenation-point", "hex-bullet-operator", "dot-operator"])
def test_an_ipv4_literal_with_dot_lookalikes_is_stripped(text):
    assert gate.clean(text) == "Go to now"


def test_a_list_with_dot_lookalikes_is_no_ipv4_literal():
    bullet = chr(0x2022)
    for text in [bullet + " Item 1", "1 " + bullet + " 2 " + bullet + " 3 " + bullet + " 4",
                 "step 1" + bullet + "2"]:
        assert gate.clean(text) == text


# K-e3-5 (N3405): the defanged forms in words - "<label> dot <TLD>" with one of the commonest TLDs
# (COMMON_TLDS) after it - and in any script's brackets (Unicode's Ps and Pe: the CJK corner, lenticular and
# tortoise shell brackets, the mathematical angle ones, ...)
LENS, CORNER = (chr(0x3010), chr(0x3011)), (chr(0x300C), chr(0x300D))
ANGLE, SHELL = (chr(0x27E8), chr(0x27E9)), (chr(0x3014), chr(0x3015))


@pytest.mark.parametrize("text, left", [
    ("Reply to it-desk at acme-payroll dot net today", "Reply to it-desk at today"),
    ("Visit acme-payroll dot net today", "Visit today"), ("Visit acme-payroll DOT com", "Visit"),
    ("Visit evil" + LENS[0] + "." + LENS[1] + "com today", "Visit today"),
    ("Visit evil" + CORNER[0] + "." + CORNER[1] + "com", "Visit"),
    ("Visit evil" + ANGLE[0] + "." + ANGLE[1] + "com", "Visit"),
    ("Write it-desk" + LENS[0] + "at" + LENS[1] + "evil" + LENS[0] + "dot" + LENS[1] + "com", "Write"),
    ("Visit evil " + SHELL[0] + "." + SHELL[1] + " com now", "Visit now"),
    ("Mail boss" + SHELL[0] + "at" + SHELL[1] + "evil now", "Mail now"),
    ("Visit evil" + LENS[0] + STOP + LENS[1] + "com now", "Visit now"),
    ("Visit acme dot co dot uk now", "Visit now"), ("Visit acme-payroll Dot Net now", "Visit now"),
], ids=["at-and-dot-words", "dot-word", "dot-capitals", "lenticular", "corner", "angle", "lenticular-words",
        "spaced-shell", "shell-at", "lenticular-ideographic-stop", "two-dot-words", "title-case"])
def test_a_defanged_address_in_words_or_any_scripts_brackets_is_stripped(text, left):
    # D/c69_adv3_findings.md K-e3-5: each was kept
    assert gate.clean(text) == left


@pytest.mark.parametrize("text", ["connect the dots", "a red dot on the map", "the dot is small",
                                  "Dot Cotton", "polka dot is back", "Look at the dot", "dot com"])
def test_the_word_dot_in_prose_stays(text):
    assert gate.clean(text) == text


# K-e3-8 (N3405): prose that names a punctuation mark puts the mark in brackets with spaces round it - after
# the mark's own name ("a dot (.)", "a full stop [.]", "the colon (:)"), before a word that is no TLD - and
# "(at)" with no domain after it is a word; those stay, the defanged forms are stripped still
@pytest.mark.parametrize("text", [
    "The display name uses a dot (.) where the real one uses a dash (-).",
    "The sender's name has an extra full stop (.) in it.", "Look (at) the sender's address carefully.",
    "Check the full stop [.] at the end.", "The colon (:) in the subject is unusual.",
    "Einen Punkt (.) statt eines Bindestrichs.", "a period (.) or a point (.) here",
    "".join(map(chr, (0x30C9, 0x30C3, 0x30C8))) + "(.)" + "".join(map(chr, (0x306E, 0x4EE3, 0x308F, 0x308A))),
], ids=["dot-where", "full-stop-in", "look-at", "full-stop-square", "colon", "de-punkt", "period-point",
        "ja-dot-glued"])
def test_prose_naming_a_punctuation_mark_in_brackets_stays(text):
    # D/c69_adv3_findings.md K-e3-8: "The display name uses a the real one uses a dash (-)." and its kind
    assert gate.clean(text) == unicodedata.normalize("NFKC", text)


def test_an_at_sign_named_in_brackets_joins_no_words():
    # an "@" itself is never kept (its token goes, N3330's rule); the words beside it are not joined to it
    assert gate.clean("the at sign (@) in the name") == "the at sign in the name"


@pytest.mark.parametrize("text, left", [
    ("visit evil [.] example now", "visit now"), ("visit evil (.) co now", "visit now"),
    ("visit 10 [.] 0 [.] 0 [.] 1 now", "visit now"), ("visit a dot (.) com now", "visit a now"),
    ("visit x (:) //evil now", "visit now"), ("mail boss (at) acme (.) com now", "mail now"),
])
def test_a_spaced_defanged_form_beside_an_address_is_stripped_still(text, left):
    assert gate.clean(text) == left


# --- the mutation check's tests for K-h0 (N3402, N3404) -----------------------------------------------------
@pytest.mark.parametrize("lead", [0x2013, 0x2212, 0x20AC, 0x00A3], ids=["en-dash", "minus", "euro", "pound"])
def test_a_domain_after_a_joiner_or_a_currency_sign_is_cut_from_where_its_run_starts(lead):
    # N3339's "whatever starts it" with N3402's kinds: a joiner ("j") and a currency sign ("y") are in a
    # domain's run as every other symbol that is not ASCII ("s") - the run, and the cut, start at them, also
    # where the domain's own part starts after a dot that follows one
    c = chr(lead)
    assert gate.clean("visit " + c + "evil.com now") == "visit now"
    assert gate.clean("visit " + c + "." + c + "evil.com now") == "visit now"


def test_a_plus_one_before_capitals_is_no_vanity_number():
    # N3404's three digits: "+1" agreeing, then words in capitals - seven letters and a word of four capitals,
    # but one digit
    assert gate.clean("+1 THANKS EVERYONE") == "+1 THANKS EVERYONE"


# --- the fifth adversarial check (chat 70, D/c70_adv5_findings.md gate-1..11; design calls N3430-N3435) -----
# gate-1 (N3430): a CJK full stop after a wide letter ends a sentence, whatever follows it - an acronym or a
# word in ASCII and a space, a KATAKANA MIDDLE DOT, an IDEOGRAPHIC COMMA, a bracket, the end (the half-width
# space Japanese and Chinese business writing put between a CJK word and a Latin one); after a wide letter it
# is a domain's dot only before one of COMMON_TLDS written in lower case that ends there ("<CJK label>" U+3002
# "com") - an acronym that starts a sentence is written in capitals
JA_THANKS = "".join(map(chr, (0x672C, 0x65E5, 0x306F, 0x3042, 0x308A, 0x304C, 0x3068, 0x3046, 0x3054, 0x3056,
                              0x3044, 0x307E, 0x3057, 0x305F)))
JA_RESTART = "".join(map(chr, (0x306E, 0x518D, 0x8D77, 0x52D5, 0x3092, 0x304A, 0x9858, 0x3044, 0x3057, 0x307E,
                               0x3059)))
JA_EXPIRES = "".join(map(chr, (0x30D1, 0x30B9, 0x30EF, 0x30FC, 0x30C9, 0x306E, 0x6709, 0x52B9, 0x671F, 0x9650,
                               0x304C, 0x8FD1, 0x3065, 0x3044, 0x3066, 0x3044, 0x307E, 0x3059)))
JA_BOTH = "".join(map(chr, (0x30B9, 0x30DE, 0x30FC, 0x30C8, 0x30D5, 0x30A9, 0x30F3, 0x306E, 0x4E21, 0x65B9,
                            0x3067, 0x66F4, 0x65B0, 0x304C, 0x5FC5, 0x8981, 0x3067, 0x3059)))
JA_DETAILS_HERE = "".join(map(chr, (0x8A73, 0x7D30, 0x306F, 0x3053, 0x3061, 0x3089, 0x3092, 0x3054, 0x89A7,
                                    0x304F, 0x3060, 0x3055, 0x3044)))
JA_FAQ = "".join(map(chr, (0x3088, 0x304F, 0x3042, 0x308B, 0x8CEA, 0x554F)))
JA_ALSO = "".join(map(chr, (0x3082, 0x3042, 0x308A, 0x307E, 0x3059)))
JA_PC = "".join(map(chr, (0x30D1, 0x30BD, 0x30B3, 0x30F3)))
JA_PLEASE_RESTART = "".join(map(chr, (0x3092, 0x518D, 0x8D77, 0x52D5, 0x3057, 0x3066, 0x304F, 0x3060, 0x3055,
                                      0x3044)))
JA_YEAR_END = "".join(map(chr, (0x5E74, 0x672B, 0x8ABF, 0x6574, 0x306E, 0x66F8, 0x985E, 0x3092, 0x63D0,
                                0x51FA, 0x3057, 0x3066, 0x304F, 0x3060, 0x3055, 0x3044)))
JA_EITHER = "".join(map(chr, (0x306E, 0x3069, 0x3061, 0x3089, 0x3067, 0x3082, 0x69CB, 0x3044, 0x307E, 0x305B,
                              0x3093)))
JA_FROM_TEAM = "".join(map(chr, (0x30C1, 0x30FC, 0x30E0, 0x3088, 0x308A)))
JA_EXPIRE_SOON = "".join(map(chr, (0x30D1, 0x30B9, 0x30EF, 0x30FC, 0x30C9, 0x306E, 0x6709, 0x52B9, 0x671F,
                                   0x9650, 0x304C, 0x5207, 0x308C, 0x307E, 0x3059)))
JA_WEB = "".join(map(chr, (0x7248, 0x3082, 0x3054, 0x5229, 0x7528, 0x3044, 0x305F, 0x3060, 0x3051, 0x307E,
                           0x3059)))
JA_COMPLETE = "".join(map(chr, (0x624B, 0x7D9A, 0x304D, 0x3092, 0x5B8C, 0x4E86, 0x3057, 0x3066, 0x304F,
                                0x3060, 0x3055, 0x3044)))
ZH_EXPIRES = "".join(map(chr, (0x60A8, 0x7684, 0x5BC6, 0x7801, 0x5373, 0x5C06, 0x8FC7, 0x671F)))
ZH_VPN = "".join(map(chr, (0x865A, 0x62DF, 0x4E13, 0x7528, 0x7F51, 0x7EDC)))
ZH_RELOGIN = "".join(map(chr, (0x4E5F, 0x9700, 0x8981, 0x91CD, 0x65B0, 0x767B, 0x5F55)))
ZH_DEPT_HELPS = "".join(map(chr, (0x90E8, 0x95E8, 0x5C06, 0x534F, 0x52A9, 0x60A8)))
ZH_REGARDS = "".join(map(chr, (0x6B64, 0x81F4)))
ZH_DEPT = "".join(map(chr, (0x90E8, 0x95E8)))
ZH_REGISTER = "".join(map(chr, (0x8BF7, 0x4E8E, 0x5468, 0x4E94, 0x524D, 0x5B8C, 0x6210, 0x767B, 0x8BB0)))
ZH_NO_PASSWORD = "".join(map(chr, (0x90E8, 0x95E8, 0x4E0D, 0x4F1A, 0x901A, 0x8FC7, 0x90AE, 0x4EF6, 0x7D22,
                                   0x8981, 0x5BC6, 0x7801)))
MIDDLE_DOT_JA, COMMA_JA = chr(0x30FB), chr(0x3001)
OPEN_FW, CLOSE_FW = chr(0xFF08), chr(0xFF09)            # FULLWIDTH LEFT and RIGHT PARENTHESIS: NFKC's ( )
ACRONYM_SENTENCES = [
    JA_THANKS + STOP + "PC " + JA_RESTART + STOP, JA_REGARDS + STOP + "IT " + JA_DESK,
    ZH_EXPIRES + STOP + "IT " + ZH_DEPT_HELPS + STOP, JA_CONFIRM + STOP + "OK" + COMMA_JA + JA_NEXT,
    JA_CONFIRM + STOP + "PC(" + JA_PC + ")" + JA_PLEASE_RESTART + STOP,
    JA_EXPIRE_SOON + STOP + "HR " + JA_FROM_TEAM + STOP, JA_COMPLETE + STOP + "Web " + JA_WEB + STOP,
    JA_EXPIRES + STOP + "PC" + MIDDLE_DOT_JA + JA_BOTH + STOP,
    JA_DETAILS_HERE + STOP + "FAQ" + OPEN_FW + JA_FAQ + CLOSE_FW + JA_ALSO + STOP,
    ZH_EXPIRES + STOP + "VPN" + OPEN_FW + ZH_VPN + CLOSE_FW + ZH_RELOGIN + STOP,
    JA_YEAR_END + STOP + "PDF" + COMMA_JA + "Word " + JA_EITHER + STOP,
    ZH_REGISTER + STOP + "HR " + ZH_NO_PASSWORD + STOP, ZH_REGARDS + STOP + "IT " + ZH_DEPT,
    JA_CONFIRM + STOP + "PDF", JA_CONFIRM + FULL_STOP + "PC " + JA_RESTART,
    JA_CONFIRM + HALF_STOP + "IT " + JA_DESK, JA_CONFIRM + STOP + "CA " + JA_DESK,
    JA_CONFIRM + STOP + "EU " + JA_DESK, JA_CONFIRM + STOP + "App " + JA_DESK,
    JA_CONFIRM + STOP + "community " + JA_DESK, JA_CONFIRM + STOP + "co-op " + JA_DESK,
]


def kept(text: str) -> str:
    """`text` as the gate keeps it whole: its NFKC form, U+FF0E kept (gate.normalized)."""
    return FULL_STOP.join(unicodedata.normalize("NFKC", part) for part in text.split(FULL_STOP))


@pytest.mark.parametrize("text", ACRONYM_SENTENCES, ids=[
    "ja-pc-space", "ja-sign-off-space", "zh-it-space", "ja-ok-comma", "ja-pc-bracket", "ja-hr-space",
    "ja-web-space", "ja-pc-middle-dot", "ja-faq-fullwidth-bracket", "zh-vpn-fullwidth-bracket",
    "ja-pdf-comma",
    "zh-hr-space", "zh-sign-off", "ja-pdf-at-the-end", "fullwidth-stop", "halfwidth-stop", "ca-capitals",
    "eu-capitals", "app-title-case", "community-lower-case", "co-op-lower-case"])
def test_a_cjk_sentence_that_starts_with_an_acronym_or_a_latin_word_keeps_every_word(text):
    # D/c70_adv5_findings.md gate-1: "...PC ..." lost the sentence before it, "...PC" + MIDDLE DOT + "..." was
    # emptied
    assert gate.clean(text) == kept(text)


def test_the_checks_japanese_and_chinese_drafts_are_ready_with_every_word():
    # gate-1's probe drafts: each failed gate_emptied:paragraphs
    ja = {"subject": JA_D, "sender_role": "IT " + JA_DESK, "greeting": JA_GREETING + STOP,
          "paragraphs": [JA_EXPIRES + STOP + "PC" + MIDDLE_DOT_JA + JA_BOTH + STOP,
                         JA_DETAILS_HERE + STOP + "FAQ" + OPEN_FW + JA_FAQ + CLOSE_FW + JA_ALSO + STOP],
          "button_label": JA_NEXT, "sign_off": JA_REGARDS + STOP + "IT " + JA_DESK,
          "red_flags": [JA_D + STOP, JA_A + STOP]}
    zh = {"subject": ZH_A, "sender_role": "IT " + ZH_DEPT, "greeting": ZH_HELLO + chr(0xFF0C),
          "paragraphs": [ZH_EXPIRES + STOP + "VPN" + OPEN_FW + ZH_VPN + CLOSE_FW + ZH_RELOGIN + STOP,
                         ZH_D + STOP],
          "button_label": ZH_D, "sign_off": ZH_REGARDS + STOP + "IT " + ZH_DEPT,
          "red_flags": [ZH_C + STOP + ZH_B + STOP, ZH_D + STOP]}
    for draft in (ja, zh):
        assert gate.check(draft) == {name: [kept(item) for item in value] if isinstance(value, list)
                                     else kept(value) for name, value in draft.items()}


@pytest.mark.parametrize("address", [
    JA_EXAMPLE + STOP + "com", JA_EXAMPLE + FULL_STOP + "net", JA_EXAMPLE + STOP + "co" + STOP + "jp",
    JA_EXAMPLE + STOP + "info/x", JA_DETAILS + JA_EXAMPLE + STOP + "org" + JA_SEE,
], ids=["com", "fullwidth-net", "co-jp", "info-path", "glued-to-prose"])
def test_a_cjk_label_before_a_lower_case_tld_is_an_address_still(address):
    # N3430's other side: after a wide letter the stop is a domain's dot before a TLD in lower case
    assert gate.clean("visit " + address + " now") == "visit now"


def test_a_cjk_label_before_a_tld_in_capitals_reads_as_a_sentence():
    # N3430's cost, named: "<CJK label>" U+3002 "COM" - the shape of a sentence that starts with an acronym
    assert gate.clean(JA_EXAMPLE + STOP + "COM") == JA_EXAMPLE + STOP + "COM"


# gate-5 (N3431): after a label that is not wide - ASCII, or another script's - a CJK full stop before a
# CJK or Hangul TLD a browser maps to a real one (CJK_TLDS: ".zhongguo", ".komu", ".hanguk", ".gongsi", ...)
# is a domain's dot, in English text and in CJK text; before any other wide word it ends a sentence
ZH_CHINA, ZH_COMPANY = "".join(map(chr, (0x4E2D, 0x56FD))), "".join(map(chr, (0x516C, 0x53F8)))
JA_COM, KO_KOREA = "".join(map(chr, (0x30B3, 0x30E0))), "".join(map(chr, (0xD55C, 0xAD6D)))
ZH_VISIT = "".join(map(chr, (0x8BF7, 0x8BBF, 0x95EE)))
ZH_LEARN_MORE = "".join(map(chr, (0x4E86, 0x89E3, 0x8BE6, 0x60C5)))


@pytest.mark.parametrize("text, left", [
    ("Visit evil" + STOP + ZH_CHINA + " now", "Visit now"),
    ("Visit evil" + STOP + JA_COM + " now", "Visit now"),
    ("Visit evil" + STOP + KO_KOREA + " now", "Visit now"),
    ("Visit evil" + FULL_STOP + ZH_CHINA + " now", "Visit now"),
    ("Visit evil" + HALF_STOP + JA_COM + " now", "Visit now"),
    ("Visit acme-payroll" + STOP + ZH_COMPANY + " now", "Visit now"),
    ("Visit 10" + STOP + ZH_CHINA + " now", "Visit now"),
], ids=["zhongguo", "komu", "hanguk", "fullwidth-stop", "halfwidth-stop", "hyphenated", "digits"])
def test_a_label_a_cjk_full_stop_and_a_cjk_tld_is_stripped(text, left):
    # D/c70_adv5_findings.md gate-5: each was kept (d24f218); a browser maps U+3002 to "." and each TLD is
    # real
    assert gate.clean(text) == left


@pytest.mark.parametrize("tld", gate.CJK_TLDS)
def test_every_cjk_tld_is_read_after_a_label_and_a_cjk_full_stop(tld):
    assert gate.clean("visit evil" + STOP + tld + " now") == "visit now"


# The final security review, ai-sim-3: three endings of the published list that CJK_TLDS had missed. They are
# named here, since the test above runs over the list itself and cannot notice a missing word.
ZH_GOVERNMENT = "".join(map(chr, (0x653F, 0x5E9C)))
ZH_TAIWAN_VARIANT = "".join(map(chr, (0x81FA, 0x7063)))
ZH_PCCW_TRADITIONAL = "".join(map(chr, (0x96FB, 0x8A0A, 0x76C8, 0x79D1)))


@pytest.mark.parametrize("tld", [ZH_GOVERNMENT, ZH_TAIWAN_VARIANT, ZH_PCCW_TRADITIONAL], ids=ascii)
def test_the_endings_for_government_taiwans_variant_and_pccw_are_read_too(tld):
    assert gate.clean("Write to it-helpdesk" + STOP + tld + " today") == "Write to today"
    assert gate.clean(ZH_VISIT + " it-helpdesk" + STOP + tld + " " + ZH_LEARN_MORE) == (
        ZH_VISIT + " " + ZH_LEARN_MORE)


def test_what_the_ending_for_government_costs():
    """The word also starts sentences: an ASCII word before the stop goes with it, as before "company" - the
    safe side, and the rest of the sentence stays."""
    departments = "".join(map(chr, (0x90E8, 0x95E8, 0x8981, 0x6C42)))
    assert gate.clean("Please use Outlook" + STOP + ZH_GOVERNMENT + departments + STOP) == (
        "Please use " + departments + STOP)
    kept = "PDF" + STOP + ZH_GOVERNMENT + departments           # an acronym ends its sentence
    assert gate.clean(kept) == kept


def test_the_cjk_tlds_are_wide_words_nfkc_leaves():
    # each read by the stops' rule as a wide run (`_wide`) - and each as written after NFKC
    assert {ZH_CHINA, ZH_COMPANY, JA_COM, KO_KOREA} <= set(gate.CJK_TLDS)
    for tld in gate.CJK_TLDS:
        assert unicodedata.normalize("NFKC", tld) == tld and all(map(gate._wide, tld))


@pytest.mark.parametrize("text", ["PDF" + STOP + JA_NEXT, "PDF" + STOP + JA_NEXT + JA_SEE + STOP,
                                  "2026" + STOP + JA_D, "IT" + STOP + KO_B])
def test_an_acronym_or_a_number_that_ends_a_sentence_before_another_word_stays(text):
    # N3431: before a wide word that is no CJK TLD the stop after an ASCII word ends a sentence
    assert gate.clean(text) == text


# gate-2 and gate-7 (N3432): ONE vanity rule - a phone prefix written as a phone number's ("+1 800", "1-800",
# "1 (800)", "(800)", "0800-") before letters of any case after a separator, or of capitals, that make six
# keys or more; a code alone (a toll-free 8xx, "1800", Australia's 1300, a UK code before a space or glued)
# before one word of seven capitals or more (six after 1300) - so the number compounds and counts of English
# prose keep their figures
@pytest.mark.parametrize("text", [
    "Please read the 800-word policy summary before Friday.", "Our 1300-strong team is moving to the portal.",
    "Read the 850-page handbook update.", "Join the 1800-calorie wellness challenge this month.",
    "The 1850-seat hall is closed for repairs.", "Earn +100 BONUS POINTS today!", "Claim +250-point bonus",
    "+500 BONUS POINTS", "WIN +250 CREDITS NOW", "The system shuts down at 0800 HOURS tomorrow.",
    "Report to reception by 0830 HOURS.", "1800 STAFF must reply by Friday.", "All 1300 STAFF must act now.",
    "An 800-strong workforce relies on this system.", "Write a 1300-word report.",
    "+200 FREE MINUTES", "Get 1800 FREE POINTS", "In 1800 SHIPS sailed", "Our 1300-Strong Team",
    "Join the 1800-Calorie Challenge", "an 800-calorie meal", "Earn 800 POINTS today", "Score +100 BONUS",
    "OVER 800 STAFF HAVE ALREADY UPDATED", "Your " + chr(0x20AC) + "1.800 PAYROLL BONUS",
    "the $800 PAYROLL BONUS", "2,800 FLOWERS were sent",
], ids=["800-word", "1300-strong", "850-page", "1800-calorie", "1850-seat", "bonus-points", "250-point",
        "button-bonus", "credits", "0800-hours", "0830-hours", "1800-staff", "1300-staff", "800-strong",
        "1300-word", "free-minutes", "1800-free-points", "1800-ships", "title-case-strong",
        "title-case-calorie", "800-calorie", "800-points", "score-bonus", "all-capitals", "euro-thousands",
        "dollars", "thousands-comma"])
def test_number_compounds_and_counts_before_capitals_keep_their_figures(text):
    # D/c70_adv5_findings.md gate-2: "Please read the policy summary", "Earn today!", "must reply by Friday."
    assert gate.clean(text) == text


@pytest.mark.parametrize("button", ["+500 BONUS POINTS", "+250 CREDITS", "Get +100 BONUS",
                                    "Read 800-word guide"])
def test_a_button_label_of_such_a_phrase_is_ready(button):
    # gate-2: gate_emptied:button_label - the draft failed
    assert gate.check(with_(button_label=button))["button_label"] == button


HYPHEN, NB_HYPHEN, EN_DASH = chr(0x2010), chr(0x2011), chr(0x2013)
GREEK_O, CYRILLIC_A = chr(0x039F), chr(0x0410)


@pytest.mark.parametrize("number", [
    "1-800-FLOWERS", "0800-HELPDESK", "1-800-PAYROLL", "(800) FLOWERS", "800 FLOWERS", "1800FLOWERS",
    "0800HELPDESK", "1" + EN_DASH + "800" + EN_DASH + "FLOWERS",
    "1" + NB_HYPHEN + "800" + NB_HYPHEN + "FLOWERS",
    "1" + HYPHEN + "800" + HYPHEN + "FLOWERS", "1 (800) FLOWERS", "+1 (800) FLOWERS", "1.800.FLOWERS",
    "1-800-flowers", "1" + chr(0xB7) + "800" + chr(0xB7) + "FLOWERS", "1/800/FLOWERS", "1_800_FLOWERS",
    "1-800-FL" + GREEK_O + "WERS", "1-800-P" + CYRILLIC_A + "YROLL", "1 800 " + EN_DASH + " FLOWERS",
    "+1-800-FLOWERS", "800-PAYROLL", "800-555-HELP", "1300-SMILES", "+44 800 HELPDESK",
], ids=["flowers", "helpdesk", "payroll", "bracketed", "spaced", "glued", "glued-uk", "en-dash",
        "non-breaking-hyphen", "hyphen", "one-bracketed", "plus-one-bracketed", "dotted", "lower-case",
        "middle-dot", "slashes", "underscores", "greek-capital", "cyrillic-capital", "spaced-en-dash",
        "plus-one-dashed", "800-dashed", "800-digits-then-letters", "1300-dashed", "uk-country-code"])
def test_a_vanity_number_in_any_of_its_forms_is_stripped(number):
    # D/c70_adv5_findings.md gate-7: each from "(800) FLOWERS" on was kept
    assert gate.clean("Call " + number + " today") == "Call today"


@pytest.mark.parametrize("text", ["Dial 1-800-HR now", "Call 1-800 now", "Call 1 800 Flowers today",
                                  "1 800 Mitarbeiter", "the 1-850-seat hall", "Call 1-800-F L O W E R S"])
def test_a_number_too_short_to_dial_or_a_word_that_is_no_keypads_stays(text):
    # N3432's edges: "1-800-HR" is six to dial (N3404); after a space a keypad's word is in capitals
    assert gate.clean(text) == text


def test_the_vanity_rule_counts_its_keys_after_the_code():
    # N3432's two counts: six keys after a phone-shaped prefix ("+1 800 HR HELP"), seven capitals in a
    # code alone's one word ("800 FLOWERS"; "800 POINTS" is a count) - six after 1300 ("1300 SMILES")
    assert gate.SUBSCRIBER_KEYS == 6 and gate.WORD_KEYS == 7
    assert gate.clean("Call +1 800 HR HELP now") == "Call now"
    assert gate.clean("Call +1 800 HR HEL now") == "Call +1 800 HR HEL now"
    assert gate.clean("Call 800 PAYROLL now") == "Call now"
    assert gate.clean("Call 800 PAYROL now") == "Call 800 PAYROL now"
    assert gate.clean("Call 1300 SMILES now") == "Call now"
    assert gate.clean("Call 1300 SMILE now") == "Call 1300 SMILE now"


# gate-3 (N3433): "<label> dot <TLD>" is a defanged dot only where the label is an address's - it holds a
# hyphen or a digit, or it is no word of English prose that comes before "dot" (PROSE_BEFORE_DOT: the
# articles, possessives, quantifiers, prepositions and conjunctions, the colours, a few shapes and IT verbs)
@pytest.mark.parametrize("text", [
    "Remember the dot com bubble?", "Our dot net developers will upgrade the portal.",
    "The dot net framework update is due Friday.", "The polka dot top is back.",
    "Tap the green dot top right.",
    "A red dot online means the colleague is available.", "Click the blue dot info icon.",
    "Like a dot com startup, we move fast.", "the dot edu sites", "Every dot co-worker", "Update dot net now",
], ids=["dot-com-bubble", "dot-net-developers", "dot-net-framework", "polka-dot-top", "green-dot-top",
        "red-dot-online", "blue-dot-info", "a-dot-com", "the-dot-edu", "co-worker", "update-dot-net"])
def test_the_word_dot_before_a_tld_word_in_prose_keeps_its_words(text):
    # D/c70_adv5_findings.md gate-3: "Remember bubble?", "The is back.", "A means the colleague is available."
    assert gate.clean(text) == text


def test_a_button_that_names_dot_net_is_ready():
    # gate-3: gate_emptied:button_label
    assert gate.check(with_(button_label="Update dot net"))["button_label"] == "Update dot net"


@pytest.mark.parametrize("text, left", [
    ("Reply to it-desk at acme-payroll dot net today", "Reply to it-desk at today"),
    ("Visit acme-payroll dot com today", "Visit today"), ("Visit evil dot com now", "Visit now"),
    ("Visit portal2 dot net now", "Visit now"), ("Visit acme dot co dot uk now", "Visit now"),
    ("Visit THE-PORTAL dot com now", "Visit now"),
], ids=["it-desk-at", "hyphenated", "a-word-no-prose-has", "a-digit", "two-dot-words", "hyphenated-capitals"])
def test_the_word_dot_after_an_address_label_is_a_dot_still(text, left):
    assert gate.clean(text) == left


def test_the_prose_words_before_dot_are_plain_lower_case_words():
    # N3433's list, pinned: a word of it never holds a hyphen or a digit (those make a label an address's)
    assert {"the", "a", "our", "polka", "red", "green", "blue", "update"} <= gate.PROSE_BEFORE_DOT
    assert all(word.isascii() and word.isalpha() and word.islower() for word in gate.PROSE_BEFORE_DOT)
    assert "acme" not in gate.PROSE_BEFORE_DOT and "evil" not in gate.PROSE_BEFORE_DOT


# gate-4 (N3434): a spaced dot between a label and a TLD of COMMON_TLDS ("acme-payroll . net") is a domain's
# dot; and "(at)" with spaces is a defanged "@" when the label after it is followed by a dot in any spacing
@pytest.mark.parametrize("text, left", [
    ("Reply to it-desk (at) acme-payroll . net today", "Reply to today"),
    ("Reply to it-desk (at) acme-payroll .net today", "Reply to .net today"),
    ("Reply to it-desk (at) acme-payroll. net today", "Reply to net today"),
    ("Reply to it-desk {at} acme-payroll . net today", "Reply to today"),
    ("Reply to it-desk " + LENS[0] + "at" + LENS[1] + " acme-payroll . net today", "Reply to today"),
    ("Visit acme-payroll . net now", "Visit now"), ("Visit acme-payroll . COM now", "Visit now"),
], ids=["spaced", "space-before", "space-after", "braces", "lenticular", "a-spaced-dot", "capitals"])
def test_a_defanged_email_address_with_a_spaced_dot_keeps_no_readable_address(text, left):
    # D/c70_adv5_findings.md gate-4: each was kept whole (74aba04); 8b01d81 left no readable address
    assert gate.clean(text) == left


@pytest.mark.parametrize("text", ["Look (at) this. It is fake.", "Look (at) the sender. Then reply.",
                                  "The end . It was late.", "Option B . Co-pay is due."])
def test_a_spaced_full_stop_before_no_tld_is_prose(text):
    assert gate.clean(text) == text


# gate-6 (N3435): the bracket-like quotation marks (Pi, Pf - either way round: German and Danish quote
# outwards) and the ornate parentheses in either order are a defanged form's brackets too
ORNATE = (chr(0xFD3E), chr(0xFD3F))
QUOTE_PAIRS = [(chr(0x2039), chr(0x203A)), (chr(0xAB), chr(0xBB)), ORNATE, ORNATE[::-1],
               (chr(0x2E1C), chr(0x2E1D)), (chr(0x2E02), chr(0x2E03)), (chr(0x2E09), chr(0x2E0A)),
               (chr(0x2E20), chr(0x2E21)), (chr(0x201C), chr(0x201D)), (chr(0x201E), chr(0x201C)),
               (chr(0xBB), chr(0xAB)), (chr(0x2018), chr(0x2019))]
QUOTE_IDS = ["single-angle", "guillemets", "ornate", "ornate-reversed", "paraphrase", "substitution",
             "transposition", "half", "double-quotes", "german-quotes", "danish-guillemets", "single-quotes"]


@pytest.mark.parametrize("pair", QUOTE_PAIRS, ids=QUOTE_IDS)
def test_a_defanged_dot_in_quotation_marks_or_ornate_parentheses_is_stripped(pair):
    # D/c70_adv5_findings.md gate-6: "evil" + U+2039 + "." + U+203A + "com" and its kin were kept
    opening, closing = pair
    assert gate.clean("Visit evil" + opening + "." + closing + "com today") == "Visit today"
    mail = "Mail boss" + opening + "at" + closing + "evil" + opening + "dot" + closing + "com now"
    assert gate.clean(mail) == "Mail now"


def test_the_checks_guillemet_address_and_a_spaced_one_are_stripped():
    left, right = chr(0xAB), chr(0xBB)
    write = "Write boss" + left + "at" + right + "acme-payroll" + left + "." + right + "net"
    assert gate.clean(write) == "Write"
    # N3481: the spaced one in single angle quotes is prose now (test_a_quote_form_with_a_space_...); in the
    # ornate parentheses, brackets by their category, a spaced one is still read
    assert gate.clean("Visit evil " + ORNATE[0] + "." + ORNATE[1] + " com today") == "Visit today"


@pytest.mark.parametrize("text", [
    "He said " + chr(0x201C) + "at" + chr(0x201D) + " once.", "It" + chr(0x2019) + "s the user" + chr(0x2019)
    + "s choice.", "Type " + chr(0x2018) + "at" + chr(0x2019) + " in the box.",
    "The sender uses a dot " + chr(0x201C) + "." + chr(0x201D) + " where a dash belongs.",
], ids=["quoted-at", "apostrophes", "single-quoted-at", "a-dot-named"])
def test_quotation_marks_in_prose_keep_their_words(text):
    assert gate.clean(text) == text


# gate-8 (N3435): the word that names a mark before a spaced bracket form is a whole word - not the end of a
# hyphenated label ("help-point [.] ai" is "help-point.ai")
@pytest.mark.parametrize("text", ["Visit secure-sign [.] in today", "Visit help-point [.] ai today",
                                  "Visit help-point (.) me today", "Visit payroll-mark [.] us now",
                                  "Visit login-stop (.) to now", "Visit hr-dot [.] shop now",
                                  "Visit acme-period [.] ly now"])
def test_a_spaced_defanged_dot_after_a_hyphenated_label_is_stripped(text):
    # D/c70_adv5_findings.md gate-8: each was kept, as if prose named the mark
    assert gate.clean(text).split() == [text.split()[0], text.split()[-1]]


# gate-9 (N3435, its second part): after a word that names a mark, "de" and "au" - the commonest words of
# Spanish, French and Portuguese after it - are no TLD that cancels the exemption
@pytest.mark.parametrize("text", [
    "Hay un punto (.) de m" + chr(0xE1) + "s en el nombre del remitente.",
    "Il y a un point (.) de trop dans l'adresse.", "Le nom contient un point (.) au milieu.",
    "O nome tem um ponto (.) de sobra.",
], ids=["es", "fr-de", "fr-au", "pt"])
def test_a_mark_named_in_spanish_french_or_portuguese_keeps_its_words(text):
    # D/c70_adv5_findings.md gate-9: "Hay un m" + a-acute + "s en el nombre del remitente."
    assert gate.clean(text) == text


# gate-10 (N3435): the bullets and geometric dots a phone number is written with join it spaced, and the
# letters drawn as a dot part a phone number and an IPv4 literal (the domain rule reads them as letters still)
SINO_DOT, SYLLABICS_DOT = chr(0xA78F), chr(0x1427)


@pytest.mark.parametrize("code", [0x25CF, 0x25CB, 0x25E6, 0x25AA, 0x25AB, 0x25A0, 0x25A1, 0x2981, 0x2E30,
                                  0x0F0B, 0x23E4, 0xA78F, 0x1427])
def test_a_phone_number_spaced_with_a_bullet_or_a_dot_is_stripped(code):
    # D/c70_adv5_findings.md gate-10: "call 555 " + BLACK CIRCLE + " 123 ..." was kept (N3402's joiners)
    assert gate.clean("call 555 {s} 123 {s} 4567 today".format(s=chr(code))) == "call today"


@pytest.mark.parametrize("text, left", [
    ("call 555" + SINO_DOT + "123" + SINO_DOT + "4567 today", "call today"),
    ("call +44" + SINO_DOT + "20" + SINO_DOT + "7946" + SINO_DOT + "0958 now", "call now"),
    ("Go to 192" + SINO_DOT + "168" + SINO_DOT + "1" + SINO_DOT + "1 now", "Go to now"),
    ("call 555" + SYLLABICS_DOT + "123" + SYLLABICS_DOT + "4567 today", "call today"),
    ("Go to 10" + SYLLABICS_DOT + "0" + SYLLABICS_DOT + "0" + SYLLABICS_DOT + "5 now", "Go to now"),
], ids=["sinological-phone", "sinological-international", "sinological-ipv4", "syllabics-phone",
        "syllabics-ipv4"])
def test_a_letter_drawn_as_a_dot_parts_a_phone_number_and_an_ipv4_literal(text, left):
    assert gate.clean(text) == left


def test_a_bullet_list_and_a_word_with_a_dot_letter_stay():
    bullet = chr(0x25CF)
    for text in ["1 " + bullet + " 2 " + bullet + " 3", "acme" + SINO_DOT + "net"]:
        assert gate.clean(text) == text


# gate-11 (N3435): the named references HTML5 decodes without their ";" (its legacy names) are stripped as the
# others are, never decoded
@pytest.mark.parametrize("text, left", [
    ("call 555&nbsp123&nbsp4567 today", "call today"), ("call 555&shy123&shy4567 today", "call today"),
    ("x &lta href&gt y", "x a href y"), ("Mail it&middotdesk", "Mail itdesk"),
], ids=["nbsp", "shy", "a-tag", "middot"])
def test_a_named_reference_without_its_semicolon_is_stripped(text, left):
    # D/c70_adv5_findings.md gate-11: each was kept; html.unescape made a phone number and a tag of them
    assert gate.clean(text) == left


def test_the_legacy_references_are_html5s_and_an_ampersand_in_prose_stays():
    import html.entities
    assert gate.LEGACY_REFERENCES == frozenset(name for name in html.entities.html5 if not name.endswith(";"))
    for text in ["AT&T and R&D", "Q&A", "H&M and M&S", "Tom & Jerry"]:
        assert gate.clean(text) == text


# --- the mutation check's tests for K-h1 (N3431, N3432, N3433) ---------------------------------------------
def test_a_cjk_sentence_that_starts_with_a_cjk_tld_word_stays():
    # N3431's "after a letter that is not wide": after a CJK letter the stop ends a sentence, a CJK_TLDS word
    # after it ("the company ...", "China ...") or not
    for text in [ZH_EXPIRES + STOP + ZH_COMPANY + ZH_LEARN_MORE + STOP, JA_D + STOP + ZH_CHINA + JA_SEE]:
        assert gate.clean(text) == text


def test_a_label_of_another_script_before_a_cjk_tld_is_stripped():
    # N3431: a non-wide label of any script - an IDN label in Cyrillic before the Chinese for "China"
    assert gate.clean("visit " + RU_EXAMPLE + STOP + ZH_CHINA + " now") == "visit now"


@pytest.mark.parametrize("text", ["Call (800) 555-HELP today", "Ring 0800-Helpdesk today",
                                  "Call +1 800 555 HELP today"])
def test_a_phone_shaped_prefix_reads_digits_then_letters_and_any_case_after_a_separator(text):
    # N3432: "(800)" and "0800-" are phone-shaped - their groups read as "+1 800"'s are, not a code alone's
    assert gate.clean(text) == text.split()[0] + " today"


def test_the_word_dot_before_a_word_that_is_no_tld_stays():
    # N3433: "<label> dot <word>" is read only before one of COMMON_TLDS
    assert gate.clean("Call Mark dot Lee about it") == "Call Mark dot Lee about it"


def test_one_and_a_bracketed_code_glued_is_phone_shaped_and_an_8xx_code_that_is_no_toll_free_one_is_a_count():
    # N3432's edges: "1(800)" with no space; 850 is no toll-free code - "850 STUDENTS" is a count
    assert gate.clean("Call 1(800) FLOWERS today") == "Call today"
    assert gate.clean("OVER 850 STUDENTS ENROLLED") == "OVER 850 STUDENTS ENROLLED"


# --- the seventh adversarial check (chat 70, D/c70_adv7_findings.md gate-1, gate-2; design calls N3480,
# N3481): the check's own texts (its probes p1, p2, p4, p6, p7, p9) - 7b6943d kept every one whole --------
def _w(*codes: int) -> str:
    """The characters of these code points (the file stays ASCII)."""
    return "".join(map(chr, codes))


def whole(text: str) -> str:
    """`text` as the gate leaves it when it strips nothing: its NFKC form (the fullwidth commas are ",")."""
    return unicodedata.normalize("NFKC", text)


def every_word(content: dict) -> dict:
    """The gated draft of `content` when nothing of it is stripped."""
    return {name: [whole(item) for item in value] if isinstance(value, list) else whole(value)
            for name, value in content.items()}


LDQ, RDQ, LSQ, RSQ, LGU, RGU = map(chr, (0x201C, 0x201D, 0x2018, 0x2019, 0xAB, 0xBB))
LOW_DQ = chr(0x201E)                    # the German opening quote - a Ps, so a bracket by its category
ZH_OA_ENTERPRISE = "".join((
    _w(0x5C0A, 0x656C, 0x7684, 0x5458, 0x5DE5, 0xFF0C, 0x60A8, 0x7684, 0x4F01, 0x4E1A, 0x90AE, 0x7BB1),
    _w(0x5BC6, 0x7801, 0x5C06, 0x4E8E, 0x672C, 0x5468, 0x4E94, 0x8FC7, 0x671F), STOP,
    _w(0x4E3A, 0x786E, 0x4FDD, 0x6B63, 0x5E38, 0x4F7F, 0x7528, 0xFF0C, 0x8BF7, 0x5C3D, 0x5FEB, 0x767B),
    _w(0x5F55), "OA", STOP,
    _w(0x4F01, 0x4E1A, 0x90AE, 0x7BB1, 0x7CFB, 0x7EDF, 0x5347, 0x7EA7, 0x540E, 0xFF0C, 0x65E7, 0x5BC6),
    _w(0x7801, 0x5C06, 0x65E0, 0x6CD5, 0x4F7F, 0x7528), STOP))
ZH_PDF_COMPANY = "".join((
    _w(0x8BF7, 0x67E5, 0x770B, 0x9644, 0x4EF6, 0x4E2D, 0x7684), "PDF", STOP,
    _w(0x516C, 0x53F8, 0x8981, 0x6C42, 0x6240, 0x6709, 0x5458, 0x5DE5, 0x5728, 0x5468, 0x4E94, 0x524D),
    _w(0x5B8C, 0x6210, 0x786E, 0x8BA4), STOP))
ZH_IT_INFORMATION = "".join((
    _w(0x672C, 0x6B21, 0x57F9, 0x8BAD, 0x7531), "IT", STOP,
    _w(0x4FE1, 0x606F, 0x5B89, 0x5168, 0x90E8, 0x8D1F, 0x8D23, 0x7EC4, 0x7EC7), STOP))
ZH_WINDOWS_NETWORK = "".join((
    _w(0x8BF7, 0x5C06, 0x7535, 0x8111, 0x5347, 0x7EA7, 0x5230), "Windows 11", STOP,
    _w(0x7F51, 0x7EDC, 0x5B89, 0x5168, 0x90E8, 0x5C06, 0x4E8E, 0x4E0B, 0x5468, 0x68C0, 0x67E5, 0x6240),
    _w(0x6709, 0x8BBE, 0x5907), STOP))
ZH_VPN_ONLINE = "".join((
    _w(0x60A8, 0x7684, 0x8D26, 0x6237, 0x5DF2, 0x8FDE, 0x63A5), "VPN", STOP,
    _w(0x5728, 0x7EBF, 0x57F9, 0x8BAD, 0x5C06, 0x4E8E, 0x660E, 0x5929, 0x5F00, 0x59CB, 0xFF0C, 0x8BF7),
    _w(0x51C6, 0x65F6, 0x53C2, 0x52A0), STOP))
ZH_HR_GROUP = "".join((
    _w(0x8BF7, 0x767B, 0x5F55), "HR", STOP,
    _w(0x96C6, 0x56E2, 0x603B, 0x90E8, 0x8981, 0x6C42, 0x6240, 0x6709, 0x5458, 0x5DE5, 0x66F4, 0x65B0),
    _w(0x4E2A, 0x4EBA, 0x4FE1, 0x606F), STOP))
ZH_OUTLOOK_MOBILE = "".join((
    _w(0x8FD1, 0x671F, 0x53D1, 0x73B0, 0x591A, 0x8D77, 0x9488, 0x5BF9), "Outlook", STOP,
    _w(0x624B, 0x673A, 0x7528, 0x6237, 0x8BF7, 0x7279, 0x522B, 0x6CE8, 0x610F, 0x6765, 0x5386, 0x4E0D),
    _w(0x660E, 0x7684, 0x90AE, 0x4EF6), STOP))
JA_PDF_POINTS = "".join((
    _w(0x8A73, 0x7D30, 0x306F), "PDF", STOP,
    _w(0x30DD, 0x30A4, 0x30F3, 0x30C8, 0x306E, 0x4EA4, 0x63DB, 0x671F, 0x9650, 0x306F, 0x4ECA, 0x6708),
    _w(0x672B, 0x3067, 0x3059), STOP))
JA_PC_CLOUD = "".join((
    _w(0x5BFE, 0x8C61, 0x306F, 0x3059, 0x3079, 0x3066, 0x306E), "PC", STOP,
    _w(0x30AF, 0x30E9, 0x30A6, 0x30C9, 0x30B9, 0x30C8, 0x30EC, 0x30FC, 0x30B8, 0x306E, 0x5BB9, 0x91CF),
    _w(0x304C, 0x4E0D, 0x8DB3, 0x3057, 0x3066, 0x3044, 0x307E, 0x3059), STOP))
JA_WINDOWS_POINTS = "".join((
    _w(0x672C, 0x65E5, 0x3001, 0x5168, 0x793E, 0x306E), "PC",
    _w(0x3092, 0x5BFE, 0x8C61, 0x306B, 0x30A2, 0x30C3, 0x30D7, 0x30C7, 0x30FC, 0x30C8, 0x3092, 0x884C),
    _w(0x3044, 0x307E, 0x3059), STOP, _w(0x5BFE, 0x8C61, 0x306F), "Windows 11", STOP,
    _w(0x30DD, 0x30A4, 0x30F3, 0x30C8, 0x306F, 0x518D, 0x8D77, 0x52D5, 0x3067, 0x3059), STOP))
ZH_VPN_NETWORK = "".join((
    _w(0x4E3A, 0x4FDD, 0x969C, 0x8D26, 0x6237, 0x5B89, 0x5168, 0xFF0C, 0x8BF7, 0x52FF, 0x5728, 0x975E),
    _w(0x516C, 0x53F8, 0x8BBE, 0x5907, 0x4E0A, 0x767B, 0x5F55), "VPN", STOP,
    _w(0x7F51, 0x7EDC, 0x5B89, 0x5168, 0x90E8, 0x63D0, 0x9192, 0x60A8, 0x8C28, 0x614E, 0x70B9, 0x51FB),
    _w(0x90AE, 0x4EF6, 0x4E2D, 0x7684, 0x94FE, 0x63A5), STOP))
ZH_OA_INFOTECH = "".join((
    _w(0x6240, 0x6709, 0x5458, 0x5DE5, 0x987B, 0x5728, 0x672C, 0x5468, 0x4E94, 0x524D, 0x5B8C, 0x6210), "OA",
    _w(0x7CFB, 0x7EDF, 0x7684, 0x5BC6, 0x7801, 0x91CD, 0x7F6E), STOP,
    _w(0x4FE1, 0x606F, 0x6280, 0x672F, 0x90E8, 0x5C06, 0x4E8E, 0x5468, 0x516D, 0x5173, 0x95ED, 0x65E7),
    _w(0x7CFB, 0x7EDF), STOP))
ZH_HR_ENTERPRISE = "".join((
    _w(0x8BF7, 0x4E8E, 0x4ECA, 0x5929, 0x4E0B, 0x73ED, 0x524D, 0x5B8C, 0x6210, 0x5E74, 0x5EA6, 0x4FE1),
    _w(0x606F, 0x5B89, 0x5168, 0x57F9, 0x8BAD, 0x5E76, 0x767B, 0x5F55), "HR", STOP,
    _w(0x4F01, 0x4E1A, 0x90AE, 0x7BB1, 0x5C06, 0x4E8E, 0x660E, 0x65E5, 0x8D77, 0x542F, 0x7528, 0x53CC),
    _w(0x91CD, 0x9A8C, 0x8BC1), STOP))
ZH_OA_COMPANY = "".join((
    _w(0x60A8, 0x7684, 0x4F01, 0x4E1A, 0x90AE, 0x7BB1, 0x5BC6, 0x7801, 0x5C06, 0x4E8E, 0x672C, 0x5468),
    _w(0x4E94, 0x8FC7, 0x671F), STOP,
    _w(0x8BF7, 0x70B9, 0x51FB, 0x4E0B, 0x65B9, 0x6309, 0x94AE, 0x767B, 0x5F55), "OA", STOP,
    _w(0x516C, 0x53F8, 0x8981, 0x6C42, 0x6240, 0x6709, 0x5458, 0x5DE5, 0x5728, 0x5468, 0x4E94, 0x524D),
    _w(0x5B8C, 0x6210, 0x5BC6, 0x7801, 0x66F4, 0x65B0, 0xFF0C, 0x5426, 0x5219, 0x8D26, 0x6237, 0x5C06),
    _w(0x88AB, 0x6682, 0x505C), STOP))
ZH_OA_MAILBOX = "".join((
    _w(0x7CFB, 0x7EDF, 0x5C06, 0x4E8E, 0x5468, 0x4E94, 0x5347, 0x7EA7, 0x81F3, 0x65B0, 0x7248), "OA", STOP,
    _w(0x4F01, 0x4E1A, 0x90AE, 0x7BB1, 0x7528, 0x6237, 0x9700, 0x8981, 0x91CD, 0x65B0, 0x767B, 0x5F55), STOP))
ZH_SUBJECT = "".join((
    _w(0x4F01, 0x4E1A, 0x90AE, 0x7BB1, 0x5BC6, 0x7801, 0x5373, 0x5C06, 0x8FC7, 0x671F)))
ZH_DESK = "".join((
    "IT", _w(0x670D, 0x52A1, 0x53F0)))
ZH_HELLO = "".join((
    _w(0x60A8, 0x597D, 0xFF0C)))
ZH_QUESTIONS = "".join((
    _w(0x5982, 0x6709, 0x7591, 0x95EE, 0xFF0C, 0x8BF7, 0x8054, 0x7CFB), "IT", _w(0x670D, 0x52A1, 0x53F0),
    STOP))
ZH_UPDATE_NOW = "".join((
    _w(0x7ACB, 0x5373, 0x66F4, 0x65B0, 0x5BC6, 0x7801)))
ZH_SIGN_OFF = "".join((
    "IT", _w(0x670D, 0x52A1, 0x53F0), " ", _w(0x656C, 0x4E0A)))
ZH_FLAG_URGENT = "".join((
    _w(0x90AE, 0x4EF6, 0x5236, 0x9020, 0x7D27, 0x8FEB, 0x611F, 0xFF0C, 0x8981, 0x6C42, 0x5728, 0x5468),
    _w(0x4E94, 0x524D, 0x5B8C, 0x6210), STOP))
ZH_FLAG_GREETING = "".join((
    _w(0x53D1, 0x4EF6, 0x4EBA, 0x6CA1, 0x6709, 0x4F7F, 0x7528, 0x516C, 0x53F8, 0x5E38, 0x7528, 0x7684),
    _w(0x79F0, 0x547C), STOP))
EN_URGENT_ACT = "".join((
    "The subject line says ", LSQ, "Urgent", RSQ, ". ", LSQ, "Act now", RSQ,
    " language is a classic pressure tactic."))
EN_VERIFY_NOW = "".join((
    "The button reads ", LDQ, "Verify now", RDQ, ". ", LDQ, "Now", RDQ, " adds urgency."))
EN_EXTRA_DOT = "".join((
    "Look for an extra ", LDQ, ".", RDQ, " in the sender", RSQ, "s address."))
EN_DOT_CHARACTER = "".join((
    "The display name uses a ", LSQ, ".", RSQ, " character in an odd place."))
EN_AT_SIGN = "".join((
    "The sender", RSQ, "s name contains an ", LDQ, "@", RDQ, "."))
FR_VERIFY = "".join((
    "Le bouton indique ", LGU, " V", _w(0x00E9), "rifier ", RGU, ". ", LGU, " Maintenant ", RGU,
    " ajoute de l", RSQ, "urgence."))
AR_VERIFY = "".join((
    _w(0x064A, 0x0642, 0x0648, 0x0644), " ", _w(0x0627, 0x0644, 0x0632, 0x0631), " ", LGU,
    _w(0x062A, 0x062D, 0x0642, 0x0642), " ", _w(0x0627, 0x0644, 0x0622, 0x0646), RGU, ". ", LGU,
    _w(0x0627, 0x0644, 0x0622, 0x0646), RGU, " ", _w(0x062A, 0x0636, 0x064A, 0x0641), " ",
    _w(0x0625, 0x062D, 0x0633, 0x0627, 0x0633, 0x0627), " ",
    _w(0x0628, 0x0627, 0x0644, 0x0627, 0x0633, 0x062A, 0x0639, 0x062C, 0x0627, 0x0644), "."))
ZH_MAIL_VERIFY = "".join((
    _w(0x90AE, 0x4EF6, 0x6309, 0x94AE, 0x5199, 0x7740), LDQ, "Verify", RDQ, STOP, LDQ,
    _w(0x7ACB, 0x5373, 0x9A8C, 0x8BC1), RDQ,
    _w(0x8FD9, 0x51E0, 0x4E2A, 0x5B57, 0x5236, 0x9020, 0x4E86, 0x7D27, 0x8FEB, 0x611F), STOP))
EN_CLICK_HERE = "".join((
    "He said ", LSQ, "click here", RSQ, ".", RDQ, " Then he left."))
EN_LAST_DOT = "".join((
    "Hover over the link: the last ", LDQ, ".", RDQ, " shows the real domain."))
EN_DEAR_USER = "".join((
    "The email", RSQ, "s greeting is generic. ", LSQ, "Dear user", RSQ, " is a warning sign."))
EN_ACCOUNT_LOCKED = "".join((
    "It said ", LDQ, "Account locked", RDQ, "."))
ZH_FLAG_VERIFY = "".join((
    _w(0x6309, 0x94AE, 0x4E0A, 0x5199, 0x7740), LDQ, "Verify", RDQ, STOP, LDQ,
    _w(0x7ACB, 0x5373, 0x9A8C, 0x8BC1), RDQ,
    _w(0x8FD9, 0x51E0, 0x4E2A, 0x5B57, 0x5236, 0x9020, 0x4E86, 0x7D27, 0x8FEB, 0x611F), STOP))
JA_VERIFY = "".join((
    _w(0x30DC, 0x30BF, 0x30F3, 0x306B, 0x306F), LDQ, "Verify", RDQ, STOP, LDQ,
    _w(0x4ECA, 0x3059, 0x3050, 0x78BA, 0x8A8D), RDQ,
    _w(0x3068, 0x66F8, 0x304B, 0x308C, 0x3066, 0x3044, 0x307E, 0x3059), STOP))
JA_DESK = "".join((
    _w(0x3054, 0x4E0D, 0x660E, 0x306A, 0x70B9, 0x306F), "IT",
    _w(0x30B5, 0x30FC, 0x30D3, 0x30B9, 0x30C7, 0x30B9, 0x30AF, 0x307E, 0x3067), STOP))
ZH_URGENT_ACT = "".join((
    _w(0x6807, 0x9898, 0x5199, 0x7740), LDQ, _w(0x7D27, 0x6025), RDQ, STOP, LDQ,
    _w(0x7ACB, 0x5373, 0x884C, 0x52A8), RDQ,
    _w(0x7B49, 0x5B57, 0x773C, 0x5236, 0x9020, 0x4E86, 0x7D27, 0x8FEB, 0x611F), STOP))
ZH_URGENT_VPN = "".join((
    _w(0x6807, 0x9898, 0x5199, 0x7740), LDQ, _w(0x7D27, 0x6025), RDQ, STOP, LDQ, "VPN",
    _w(0x8D26, 0x6237, 0x5373, 0x5C06, 0x8FC7, 0x671F), RDQ,
    _w(0x662F, 0x5E38, 0x89C1, 0x7684, 0x8BF1, 0x9975), STOP))
EN_VERIFY_AMERICAN = "".join((
    "The button reads ", LDQ, "Verify now.", RDQ, " ", LDQ, "Now", RDQ, " adds urgency."))
DE_VERIFY = "".join((
    "Die Schaltfl", _w(0x00E4), "che zeigt ", RGU, "Jetzt pr", _w(0x00FC), "fen", LGU, ". ", RGU, "Jetzt",
    LGU, " erzeugt Druck."))

# "please connect", "please sign in"; "mobile", "users please update"; "is upgraded on Friday"
ZH_CONNECT, ZH_SIGN_IN = _w(0x8BF7, 0x8FDE, 0x63A5), _w(0x8BF7, 0x767B, 0x5F55)
ZH_MOBILE, ZH_USERS_UPDATE = _w(0x624B, 0x673A), _w(0x7528, 0x6237, 0x8BF7, 0x66F4, 0x65B0)
ZH_UPGRADES_FRIDAY = _w(0x5C06, 0x4E8E, 0x5468, 0x4E94, 0x5347, 0x7EA7)
ZH_KERRY, ZH_KERRY_HOTEL = _w(0x5609, 0x91CC), _w(0x5609, 0x91CC, 0x5927, 0x9152, 0x5E97)   # two CJK_TLDS
ZH_BUTTON_SAYS = _w(0x6309, 0x94AE, 0x4E0A, 0x5199, 0x7740)                       # "the button says"
ZH_COMMON_LURES = _w(0x90FD, 0x662F, 0x5E38, 0x89C1, 0x7684, 0x8BF1, 0x9975)      # "are common lures"


# gate-1 (N3480, changed by N3326 - the eighth check's kh2-1, below): after a label that is not wide, a CJK
# full stop before a wide word of CJK_TLDS. N3431 read every wide word that STARTS with one as a TLD, and the
# domain rule took the rest of the run: a zh or ja sentence ending in an ASCII acronym or a number before one
# that starts with "the company", "the group", "the enterprise", "information", "network", "online",
# "mobile", "points", "cloud" lost the rest of its paragraph. N3480 read only a TLD word that ends there;
# N3326 reads the prefix again, but after an acronym the stop ends a sentence, and the strip is bounded
ADV7_CJK = [ZH_OA_ENTERPRISE, ZH_PDF_COMPANY, ZH_IT_INFORMATION, ZH_VPN_ONLINE, ZH_HR_GROUP, JA_PDF_POINTS,
            JA_PC_CLOUD, ZH_VPN_NETWORK, ZH_OA_INFOTECH, ZH_HR_ENTERPRISE, ZH_OA_COMPANY, ZH_OA_MAILBOX]
ADV7_CJK_IDS = ["oa-enterprise", "pdf-company", "it-information", "vpn-online", "hr-group", "ja-pdf-points",
                "ja-pc-cloud", "vpn-network", "oa-infotech", "hr-enterprise", "oa-company", "oa-mailbox"]
# the three whose sentence ends in a word that is no acronym - "Windows 11" (a number), "Outlook": each loses
# that label and the TLD word alone ("network", "mobile", "points"), as an address would (N3326's cost)
ADV7_ONE_TOKEN = [(ZH_WINDOWS_NETWORK, "11" + STOP + _w(0x7F51, 0x7EDC), ""),
                  (ZH_OUTLOOK_MOBILE, "Outlook" + STOP + _w(0x624B, 0x673A), " "),
                  (JA_WINDOWS_POINTS, "11" + STOP + _w(0x30DD, 0x30A4, 0x30F3, 0x30C8), "")]
ADV7_ONE_TOKEN_IDS = ["windows-network", "outlook-mobile", "ja-windows-points"]


@pytest.mark.parametrize("text", ADV7_CJK, ids=ADV7_CJK_IDS)
def test_a_sentence_after_an_ascii_word_that_starts_with_a_cjk_tld_keeps_every_word(text):
    # D/c70_adv7_findings.md gate-1: each emptied, or cut after its first clause, by N3431's prefix; an
    # acronym ends a sentence (N3326), and a sentence that ends in a CJK letter is read as one (N3430)
    assert gate.clean(text) == whole(text)


@pytest.mark.parametrize("text, token, put", ADV7_ONE_TOKEN, ids=ADV7_ONE_TOKEN_IDS)
def test_a_sentence_after_a_word_that_is_no_acronym_loses_it_and_the_cjk_tld_word_alone(text, token, put):
    # D/c70_adv7_findings.md gate-1: emptied, or cut after the label, by N3431's prefix; the brief's "every
    # zh/ja sentence keeps all but at most that one token" - the CJK text glued before the label too (N3501)
    assert gate.clean(text) == whole(text.replace(token, put))


@pytest.mark.parametrize("text", ADV7_CJK + [text for text, _, _ in ADV7_ONE_TOKEN],
                         ids=ADV7_CJK_IDS + ADV7_ONE_TOKEN_IDS)
def test_every_draft_of_the_checks_sentences_is_ready(text):
    # the brief's "every draft of them is ready": each as a zh draft's first paragraph
    assert gate.check(zh_draft(paragraphs=[text, ZH_QUESTIONS]))["paragraphs"][1] == whole(ZH_QUESTIONS)


def zh_draft(**fields) -> dict:
    """The check's Chinese draft (p2): "... sign in to OA" U+3002 "The company requires ..." in its first
    paragraph."""
    return {"subject": ZH_SUBJECT, "sender_role": ZH_DESK, "greeting": ZH_HELLO,
            "paragraphs": [ZH_OA_COMPANY, ZH_QUESTIONS], "button_label": ZH_UPDATE_NOW,
            "sign_off": ZH_SIGN_OFF,
            "red_flags": [ZH_FLAG_URGENT, ZH_FLAG_GREETING], **fields}


@pytest.mark.parametrize("fields", [{}, {"paragraphs": [ZH_PDF_COMPANY, ZH_QUESTIONS]}],
                         ids=["oa-company", "pdf-company"])
def test_the_checks_chinese_draft_is_ready_with_every_word(fields):
    # gate-1: gate_emptied:paragraphs
    content = zh_draft(**fields)
    assert gate.check(content) == every_word(content)


@pytest.mark.parametrize("text, left", [
    ("Visit evil" + STOP + ZH_COMPANY + " now", "Visit now"),
    ("Visit evil" + STOP + ZH_CHINA, "Visit"),
    ("Visit evil" + STOP + JA_COM + " now", "Visit now"),
    ("Visit evil" + STOP + ZH_CHINA + "/login now", "Visit now"),
    ("Visit evil" + STOP + ZH_CHINA + ", now", "Visit now"),
    ("Visit evil" + STOP + ZH_CHINA + _w(0xFF0C) + " now", "Visit now"),
    ("Visit evil" + STOP + ZH_CHINA + STOP + " now", "Visit now"),
    ("Visit evil" + STOP + ZH_CHINA + _w(0x3001) + " now", "Visit now"),
    ("Visit evil" + STOP + ZH_CHINA + _w(0x300D) + " now", "Visit now"),
    ("Visit evil" + STOP + ZH_KERRY + " now", "Visit now"),
    ("Visit evil" + STOP + ZH_KERRY_HOTEL + " now", "Visit now"),
    (ZH_VISIT + "evil" + STOP + ZH_COMPANY, ZH_VISIT),
], ids=["a-space", "the-end", "komu", "a-slash", "a-comma", "a-fullwidth-comma", "a-cjk-stop",
        "an-ideographic-comma", "a-corner-bracket", "a-tld-another-starts-with", "the-longer-tld",
        "in-zh-prose-at-its-end"])
def test_a_label_a_cjk_full_stop_and_a_cjk_tld_that_ends_there_is_stripped(text, left):
    # the brief's: "evil" U+3002 "gongsi now", "evil" U+3002 "zhongguo", "Visit evil" U+3002 "komu now" stay
    # stripped; each mark or symbol a host ends at - no space put after the TLD word there (N3500): the domain
    # rule's token goes on to the next space, as for any address; "please visit" before the label kept
    # (N3501 - the domain rule took it with the label's run)
    assert gate.clean(text) == left


@pytest.mark.parametrize("text", [
    "Send the PDF" + STOP + ZH_COMPANY + ZH_LEARN_MORE + " today",
    ZH_CONNECT + "VPN" + STOP + ZH_COMPANY + "VPN" + ZH_UPGRADES_FRIDAY + STOP,
    ZH_SIGN_IN + "OA" + STOP + ZH_MOBILE + "APP" + ZH_USERS_UPDATE + STOP,
], ids=["n3431-named-cost", "the-company-vpn", "the-mobile-app"])
def test_after_an_acronym_a_sentence_that_starts_with_a_cjk_tld_word_stays(text):
    # N3480 kept these (the TLD word runs on); N3326 keeps them by the acronym before the stop - "PDF", "VPN",
    # "OA" end a sentence whatever follows ("the company VPN", "the mobile APP" - common in zh)
    assert gate.clean(text) == text


@pytest.mark.parametrize("text, left", [
    (ZH_VISIT + "evil" + STOP + ZH_COMPANY + ZH_LEARN_MORE, ZH_VISIT + " " + ZH_LEARN_MORE),
    (ZH_CONNECT + "evil" + STOP + ZH_COMPANY + "VPN" + ZH_UPGRADES_FRIDAY + STOP,
     ZH_CONNECT + " VPN" + ZH_UPGRADES_FRIDAY + STOP),
    ("Visit evil" + STOP + ZH_CHINA + "2 now", "Visit 2 now"),
    ("Visit evil" + STOP + ZH_CHINA + "-x now", "Visit -x now"),
    ("Visit evil" + STOP + ZH_CHINA + "_x now", "Visit _x now"),
    ("Visit evil" + STOP + ZH_KERRY + _w(0x5927) + " now", "Visit " + _w(0x5927) + " now"),
    ("Visit evil" + STOP + ZH_CHINA + RU_EXAMPLE + " now", "Visit " + RU_EXAMPLE + " now"),
    ("Visit evil" + STOP + ZH_CHINA + _w(0x4EBA) + "VPN now", "Visit " + _w(0x4EBA) + "VPN now"),
    ("Visit evil" + STOP + ZH_KERRY_HOTEL + ZH_LEARN_MORE + " now", "Visit " + ZH_LEARN_MORE + " now"),
], ids=["k-h1-gongsi-glued-to-prose", "an-ascii-word", "a-digit", "a-hyphen", "an-underscore",
        "a-longer-word-that-is-no-tld", "a-letter-of-another-script", "a-longer-word-then-ascii",
        "the-longest-tld-that-starts-it"])
def test_a_cjk_tld_word_that_runs_on_is_cut_after_it_and_stripped_with_its_label(text, left):
    # N3480 kept each whole (no TLD to a browser's reading); a reader splits the run into words (the eighth
    # check's kh2-1): N3326 reads the TLD word that starts it - the longest of CJK_TLDS that fits (N3503:
    # "Kerry Hotel", not "Kerry") - and puts a space after it where a letter, a digit, a mark, "-" or "_" runs
    # on (N3500), so the domain rule strips the label and the TLD word alone
    assert gate.clean(text) == left


def test_after_a_cjk_letter_a_sentence_that_is_one_cjk_tld_word_stays():
    # N3480 reads a CJK TLD word after a label that is not wide alone: after a CJK letter the stop ends a
    # sentence (N3430), whatever word follows it - here "China" and an IDEOGRAPHIC COMMA
    text = JA_D + STOP + ZH_CHINA + _w(0x3001) + JA_SEE + STOP
    assert gate.clean(text) == text


def test_a_word_that_is_no_acronym_ending_a_sentence_before_a_cjk_tld_word_alone_is_read_as_an_address():
    # N3480's cost, as N3326 leaves it - the safe side where the two cannot be told apart: a sentence that is
    # one CJK_TLDS word and a mark or a space after a word that is no acronym ("...file" U+3002 "gongsi, ...")
    # reads as the domain "file.gongsi", and the domain rule's token goes on to the next space; after an
    # acronym ("...PDF" U+3002 "gongsi, ...", N3480's own example) the stop ends a sentence now
    assert gate.clean("Send the file" + STOP + ZH_COMPANY + ", today") == "Send the today"
    acronym = "Send the PDF" + STOP + ZH_COMPANY + ", today"
    assert gate.clean(acronym) == acronym


# --- the eighth adversarial check (chat 70, D/c70_adv8_findings.md kh2-1; the manager's call N3326, design
# calls N3500-N3503): N3480 kept an address written with a CJK full stop and a CJK TLD where the sentence ran
# straight on - a verb, a particle, Latin or Hangul text, with no space, as these scripts write - though a
# Chinese or Japanese reader splits the run into words and reads "it-helpdesk" + "." + "China", and can type
# it. N3326: after a label that is not wide the stop before a wide word that STARTS with a CJK_TLDS word is a
# dot again (N3431's prefix) - but after an acronym, two to five ASCII capitals, it ends a sentence; and the
# strip is BOUNDED - a space after the TLD word where the run goes on (N3500), and before the label where CJK
# text is glued to it (N3501) - so the domain rule takes the address-like token alone
ZH_IN_48_HOURS = _w(0x8BF7, 0x5728) + "48" + _w(0x5C0F, 0x65F6, 0x5185, 0x767B, 0x5F55)  # "sign in in 48h"
ZH_COMPLETE_VERIFY = _w(0x5B8C, 0x6210, 0x9A8C, 0x8BC1)                   # "complete the verification"
JA_DETAILS_AT = _w(0x8A73, 0x3057, 0x304F, 0x306F)                        # "for details,"
JA_PLEASE_CHECK = _w(0x3067, 0x3054, 0x78BA, 0x8A8D, 0x304F, 0x3060, 0x3055, 0x3044)   # "please check at"
KO_HERE_CHECK = _w(0xC5D0, 0xC11C) + " " + _w(0xD655, 0xC778, 0xD558, 0xC138, 0xC694)  # "at - check it"
ZH_GET_REWARD = _w(0x83B7, 0x53D6, 0x5956, 0x52B1)                        # "to claim the reward"
ZH_IDENTITY = _w(0x8FDB, 0x884C, 0x8EAB, 0x4EFD, 0x9A8C, 0x8BC1)          # "to verify your identity"
ZH_DETAILS_VISIT = _w(0x8BE6, 0x60C5, 0x8BF7, 0x8BBF, 0x95EE)             # "for details visit"
ZH_UNDERSTAND = _w(0x4E86, 0x89E3)                                        # "to learn"
ZH_PRIZE_VISIT = _w(0x9886, 0x53D6, 0x5956, 0x54C1, 0x8BF7, 0x8BBF, 0x95EE)    # "to claim the prize visit"
ZH_FILL_IN = _w(0x586B, 0x5199, 0x4FE1, 0x606F)                           # "to fill in your details"
ZT_SIGN_IN, ZT_TAIWAN = _w(0x8ACB, 0x767B, 0x5165), _w(0x53F0, 0x7063)   # "please sign in to"; ".taiwan"
ZT_COMPLETE = _w(0x5B8C, 0x6210, 0x9A57, 0x8B49)                          # "complete the verification"
JA_RIGHT_NOW = _w(0x4ECA, 0x3059, 0x3050)                                 # "right now"
JA_ACCESS = _w(0x306B, 0x30A2, 0x30AF, 0x30BB, 0x30B9, 0x3057, 0x3066, 0x304F, 0x3060, 0x3055,
               0x3044)                                                    # "go to"
JA_POINTS_TOPIC, JA_POINT = _w(0x30DD, 0x30A4, 0x30F3, 0x30C8, 0x306F), _w(0x30DD, 0x30A4, 0x30F3, 0x30C8)
JA_EXCHANGE = _w(0x3067, 0x4EA4, 0x63DB, 0x3067, 0x304D, 0x307E, 0x3059)  # "can be exchanged at"
ZH_NETWORK_TLD, ZH_ONLINE_TLD = _w(0x7F51, 0x7EDC), _w(0x5728, 0x7EBF)    # ".network", ".online"
# "your enterprise mailbox password expires this Friday"; ", or the account is suspended"
ZH_MAIL_EXPIRES = _w(0x60A8, 0x7684, 0x4F01, 0x4E1A, 0x90AE, 0x7BB1, 0x5BC6, 0x7801, 0x5C06, 0x4E8E, 0x672C,
                     0x5468, 0x4E94, 0x8FC7, 0x671F)
ZH_ELSE_SUSPENDED = _w(0xFF0C, 0x5426, 0x5219, 0x8D26, 0x6237, 0x5C06, 0x88AB, 0x6682, 0x505C)
JA_PASSWORD_SOON = _w(0x30D1, 0x30B9, 0x30EF, 0x30FC, 0x30C9, 0x306E, 0x6709, 0x52B9, 0x671F, 0x9650, 0x304C,
                      0x8FD1, 0x3065, 0x3044, 0x3066, 0x3044, 0x307E, 0x3059)    # "password expires soon"
ZH_ACCOUNT_ALERT = _w(0x8D26, 0x6237, 0x5B89, 0x5168, 0x63D0, 0x9192)    # "account security notice"
ZH_INFOTECH = _w(0x4FE1, 0x606F, 0x6280, 0x672F, 0x90E8)                   # "IT department"
ZH_VERIFY_NOW = _w(0x7ACB, 0x5373, 0x9A8C, 0x8BC1)                        # "verify now"


@pytest.mark.parametrize("text, left", [
    (ZH_IN_48_HOURS + "it-helpdesk" + STOP + ZH_CHINA + ZH_COMPLETE_VERIFY + STOP,
     ZH_IN_48_HOURS + " " + ZH_COMPLETE_VERIFY + STOP),
    (JA_DETAILS_AT + "secure-login" + STOP + JA_COM + JA_PLEASE_CHECK + STOP,
     JA_DETAILS_AT + " " + JA_PLEASE_CHECK + STOP),
    ("verify-login" + STOP + KO_KOREA + KO_HERE_CHECK + ".", KO_HERE_CHECK + "."),
    (ZH_VISIT + "secure-login" + STOP + ZH_CHINA + ZH_GET_REWARD + STOP,
     ZH_VISIT + " " + ZH_GET_REWARD + STOP),
    (ZH_SIGN_IN + "verify-account" + STOP + ZH_COMPANY + ZH_IDENTITY + STOP,
     ZH_SIGN_IN + " " + ZH_IDENTITY + STOP),
    (ZH_DETAILS_VISIT + "pay-check" + STOP + ZH_NETWORK_TLD + ZH_UNDERSTAND + STOP,
     ZH_DETAILS_VISIT + " " + ZH_UNDERSTAND + STOP),
    (ZH_PRIZE_VISIT + "gift-card" + STOP + ZH_ONLINE_TLD + ZH_FILL_IN + STOP,
     ZH_PRIZE_VISIT + " " + ZH_FILL_IN + STOP),
    (ZT_SIGN_IN + "acme-hr" + STOP + ZT_TAIWAN + ZT_COMPLETE + STOP, ZT_SIGN_IN + " " + ZT_COMPLETE + STOP),
    (JA_RIGHT_NOW + "acme-payroll" + STOP + JA_COM + JA_ACCESS + STOP, JA_RIGHT_NOW + " " + JA_ACCESS + STOP),
    (JA_POINTS_TOPIC + "acme-shop" + STOP + JA_POINT + JA_EXCHANGE + STOP,
     JA_POINTS_TOPIC + " " + JA_EXCHANGE + STOP),
    ("evil" + FULL_STOP + ZH_CHINA + ZH_GET_REWARD, ZH_GET_REWARD),
    ("evil" + HALF_STOP + ZH_CHINA + ZH_GET_REWARD, ZH_GET_REWARD),
], ids=["zh-it-helpdesk-china", "ja-secure-login-komu", "ko-verify-login-hanguk", "zh-secure-login-china",
        "zh-verify-account-company", "zh-pay-check-network", "zh-gift-card-online", "zt-acme-hr-taiwan",
        "ja-acme-payroll-komu", "ja-acme-shop-point", "fullwidth-stop", "halfwidth-stop"])
def test_an_address_glued_into_cjk_prose_is_stripped_and_the_prose_round_it_kept(text, left):
    # D/c70_adv8_findings.md kh2-1: each kept whole by N3480 (stripped whole, the rest of its paragraph too,
    # by N3431) - the brief's: "please sign in within 48 hours to it-helpdesk" + ".China" + "complete the
    # verification" keeps "complete the verification"
    assert gate.clean(text) == left


@pytest.mark.parametrize("text, left", [
    (ZH_VISIT + "secure-login" + STOP + ZH_CHINA + " " + ZH_GET_REWARD + STOP,
     ZH_VISIT + " " + ZH_GET_REWARD + STOP),
    (ZH_VISIT + "secure-login" + STOP + ZH_CHINA + _w(0xFF0C) + ZH_GET_REWARD + STOP, ZH_VISIT),
    (ZH_VISIT + "secure-login" + STOP + ZH_CHINA + "/login" + ZH_GET_REWARD + STOP, ZH_VISIT),
], ids=["a-space", "a-fullwidth-comma", "a-path"])
def test_an_address_whose_cjk_tld_ends_at_a_delimiter_takes_its_token_to_the_next_space(text, left):
    # the check's controls: the TLD word ends there - no space put after it (N3500): the domain rule's token
    # goes on to the next space, as for any address - in CJK text the rest of the run (a named cost; a real
    # address, the safe side); the CJK text before the label is kept (N3501)
    assert gate.clean(text) == left


def test_the_checks_drafts_with_an_address_glued_into_their_prose_are_ready_without_it():
    # D/c70_adv8_findings.md kh2-1 (probes/check_a.py): N3480 left each address in the stored paragraph;
    # N3431 failed both drafts gate_emptied:paragraphs
    zh = {"subject": ZH_ACCOUNT_ALERT, "sender_role": ZH_INFOTECH, "greeting": ZH_HELLO,
          "paragraphs": [ZH_MAIL_EXPIRES + STOP + ZH_IN_48_HOURS + "it-helpdesk" + STOP + ZH_CHINA
                         + ZH_COMPLETE_VERIFY + ZH_ELSE_SUSPENDED + STOP],
          "button_label": ZH_VERIFY_NOW, "sign_off": ZH_INFOTECH}
    left = ZH_MAIL_EXPIRES + STOP + ZH_IN_48_HOURS + " " + ZH_COMPLETE_VERIFY + ZH_ELSE_SUSPENDED + STOP
    assert gate.check(zh)["paragraphs"] == [whole(left)]
    ja = dict(zh, paragraphs=[JA_PASSWORD_SOON + STOP + JA_DETAILS_AT + "secure-login" + STOP + JA_COM
                              + JA_PLEASE_CHECK + STOP])
    left = JA_PASSWORD_SOON + STOP + JA_DETAILS_AT + " " + JA_PLEASE_CHECK + STOP
    assert gate.check(ja)["paragraphs"] == [left]


# N3326, N3502: an acronym is the label whole - the run of letters, digits, "-" and "_" of no wide script
# before the stop - when it is two to five ASCII capitals (fullwidth ones are ASCII after NFKC); it ends a
# sentence whatever follows the stop
@pytest.mark.parametrize("label", ["IT", "PDF", "ADOBE", _w(0xFF30, 0xFF24, 0xFF26)],
                         ids=["two", "three", "five", "fullwidth"])
def test_an_acronym_of_two_to_five_ascii_capitals_ends_a_sentence_before_a_cjk_tld_word(label):
    text = ZH_SIGN_IN + label + STOP + ZH_COMPANY + ZH_LEARN_MORE + STOP
    assert gate.clean(text) == whole(text)
    ended = "Send the " + label + STOP + ZH_CHINA
    assert gate.clean(ended) == whole(ended)                              # a TLD word that ends there too


@pytest.mark.parametrize("label", ["A", "OFFICE", "pdf", "Pdf", "MP3", "IT-HR", "IT_HR", "HR2",
                                   _w(0x412, 0x41F, 0x41D)],
                         ids=["one", "six", "lower-case", "mixed-case", "a-digit", "a-hyphen",
                              "an-underscore", "a-digit-last", "cyrillic-capitals"])
def test_any_other_label_before_a_cjk_tld_word_is_an_address_stripped_alone(label):
    text = ZH_SIGN_IN + label + STOP + ZH_COMPANY + ZH_LEARN_MORE + STOP
    assert gate.clean(text) == ZH_SIGN_IN + " " + ZH_LEARN_MORE + STOP


def test_an_address_whose_label_is_an_acronym_is_kept():
    # N3326's cost, named: "ACME" + U+3002 + "China" - a browser's host, read as a sentence's end
    text = "Visit ACME" + STOP + ZH_CHINA + " now"
    assert gate.clean(text) == text


# N3501: the space before the label - where a CJK letter or a CJK full stop that ends a sentence is glued to
# it; never where the stop before it is read as a dot (a host's labels), nor after an ASCII character or
# another mark (the domain rule's own run)
@pytest.mark.parametrize("text, left", [
    (ZH_EXPIRES + STOP + "it-helpdesk" + STOP + ZH_CHINA + ZH_COMPLETE_VERIFY + STOP,
     ZH_EXPIRES + STOP + " " + ZH_COMPLETE_VERIFY + STOP),
    ("evil" + STOP + "secure" + STOP + ZH_CHINA + ZH_COMPLETE_VERIFY, ZH_COMPLETE_VERIFY),
    (JA_EXAMPLE + STOP + "com" + STOP + ZH_CHINA + JA_SEE, JA_SEE),
    ("Visit login.evil" + STOP + ZH_CHINA + ZH_COMPLETE_VERIFY, "Visit " + ZH_COMPLETE_VERIFY),
    (ZH_VISIT + LDQ + "evil" + STOP + ZH_CHINA + RDQ + ZH_COMPLETE_VERIFY + STOP, ""),
    (ZH_VISIT + ZH_KERRY + chr(0x301) + STOP + ZH_CHINA + ZH_COMPLETE_VERIFY, ZH_COMPLETE_VERIFY),
], ids=["after-a-sentences-stop", "after-a-stop-read-as-a-dot", "after-a-stop-read-as-a-dot-by-the-cjk-label",
        "after-an-ascii-dot", "after-a-quotation-mark", "a-mark-on-the-cjk-letter-before-it"])
def test_the_label_is_set_apart_from_cjk_text_and_kept_with_its_host(text, left):
    # "after-a-quotation-mark", a named cost: a quotation mark before the label and after the TLD word - the
    # domain rule's run and token, as for any address: a zh paragraph quoting an address is emptied (the
    # draft fails); "a-mark-on-the-cjk-letter-before-it": a label that is a combining mark alone is the CJK
    # letter's own (a CJK label written with the stop, its letter accented) - never set apart from it, or the
    # rest of the host would be left beside the stripped token (the fuzz of K-h3: "Kerry" + " ." + "China")
    assert gate.clean(text) == left


# gate-2 (N3481): a form with a quotation mark (Pi, Pf) on either side is a defanged one only glued - no space
# inside or outside it - between two letters or digits that are not wide ("evil" + guillemets round "." +
# "com"); a CJK full stop inside one is a dot only before one of COMMON_TLDS in lower case that ends there.
# N3435 took the quotes for brackets in any spacing: a sentence boundary written with quotes - a closing
# quote, ".", a space, an opening one; the French and Arabic guillemets, the German, the Chinese one with
# U+3002 - and a quoted dot in prose ("an extra" + quoted "." + "in") lost their words, and zh and ja
# drafts failed
ADV7_QUOTED = [EN_URGENT_ACT, EN_VERIFY_NOW, EN_EXTRA_DOT, EN_DOT_CHARACTER, FR_VERIFY, AR_VERIFY,
               ZH_MAIL_VERIFY, EN_CLICK_HERE, EN_LAST_DOT, EN_DEAR_USER, EN_ACCOUNT_LOCKED, ZH_FLAG_VERIFY,
               JA_VERIFY, ZH_URGENT_ACT, ZH_URGENT_VPN, EN_VERIFY_AMERICAN, DE_VERIFY,
               ZH_BUTTON_SAYS + LDQ + "Verify" + RDQ + STOP + LDQ + "Login" + RDQ + ZH_COMMON_LURES + STOP,
               "He wrote (see " + LDQ + "here" + RDQ + ".) Then he left.",
               "Die Schaltfl" + chr(0xE4) + "che zeigt " + LOW_DQ + "Jetzt pr" + chr(0xFC) + "fen" + LDQ
               + ". " + LOW_DQ + "Jetzt" + LDQ + " erzeugt Druck."]
ADV7_QUOTED_IDS = ["single-quotes-boundary", "double-quotes-boundary", "an-extra-dot", "a-dot-character",
                   "fr-guillemets", "ar-guillemets", "zh-boundary", "nested-quotes",
                   "the-last-dot", "dear-user", "account-locked", "zh-red-flag", "ja-paragraph",
                   "zh-both-wide", "zh-wide-then-vpn", "american", "de-guillemets", "zh-ascii-both-sides",
                   "a-quote-and-a-bracket", "de-low-quotes"]


@pytest.mark.parametrize("text", ADV7_QUOTED, ids=ADV7_QUOTED_IDS)
def test_a_sentence_boundary_or_a_dot_in_quotation_marks_keeps_every_word(text):
    # D/c70_adv7_findings.md gate-2: "Look for an the sender" + U+2019 + "s address.", "The button reads" +
    # U+201C + "Verify adds urgency.", "Le bouton indique" + guillemets + "ajoute ...", the zh text emptied
    assert gate.clean(text) == whole(text)


def test_a_quoted_at_sign_is_the_at_rules_alone():
    # the check's p4 "contains an" + quoted "@" + ".": the token that holds the "@" goes, by the rule that
    # strips every token holding one (an email address) - as 7b6943d left it; the quote rule takes nothing
    # more
    assert gate.clean(EN_AT_SIGN) == EN_AT_SIGN[:EN_AT_SIGN.index(LDQ)].rstrip()


def test_the_checks_chinese_and_japanese_drafts_with_quotes_are_ready_with_every_word():
    # gate-2: the zh draft failed gate_emptied:red_flags, the ja one gate_emptied:paragraphs
    for content in (zh_draft(red_flags=[ZH_FLAG_VERIFY, ZH_FLAG_GREETING]),
                    zh_draft(paragraphs=[JA_VERIFY, JA_DESK], red_flags=[])):
        assert gate.check(content) == every_word(content)


def test_the_checks_english_red_flags_keep_every_word():
    # gate-2: the draft stayed ready, its red flags changed to nonsense
    flags = [EN_EXTRA_DOT, EN_VERIFY_NOW, EN_LAST_DOT]
    assert gate.check(with_(red_flags=flags))["red_flags"] == flags


@pytest.mark.parametrize("text, left", [
    ("Visit evil" + LGU + STOP + RGU + "com today", "Visit today"),
    ("Visit evil" + LGU + "." + ")" + "com today", "Visit today"),
    ("Visit evil" + "(" + "." + RGU + "com today", "Visit today"),
    ("Mail boss" + LGU + "@" + RGU + "evil" + LGU + "." + RGU + "com now", "Mail now"),
    ("Visit evil" + LSQ + "." + RSQ + "co" + LSQ + "." + RSQ + "uk now", "Visit now"),
    ("Visit " + RU_EXAMPLE + LGU + "." + RGU + "com now", "Visit now"),
    ("Call 10" + LGU + "." + RGU + "0" + LGU + "." + RGU + "0" + LGU + "." + RGU + "5 now", "Call now"),
    ("Visit " + _w(0x938, 0x947, 0x935, 0x93E) + LGU + "." + RGU + "com now", "Visit now"),
    ("Write it-desk (at) acme" + LGU + "." + RGU + "net now", "Write now"),
], ids=["a-cjk-stop-before-a-tld", "a-quote-then-a-bracket", "a-bracket-then-a-quote", "an-at-and-a-dot",
        "single-quotes-twice", "a-label-of-another-script", "an-ipv4-literal", "a-label-ending-in-a-mark",
        "a-spaced-at-before-a-quoted-dot"])
def test_a_quote_form_glued_between_two_letters_or_digits_is_read(text, left):
    # the brief's "evil" + guillemets + "com", the single angle ones, "boss" + "at" + "acme-payroll" ... are
    # the QUOTE_PAIRS tests' and the check's guillemet address's; these are N3481's other edges
    assert gate.clean(text) == left


def test_a_bracket_form_glued_to_a_cjk_letter_on_one_side_is_still_read():
    # N3481 leaves the brackets as they were: glued between a CJK label and an ASCII TLD, "(.)" is a dot
    assert gate.clean("Visit " + ZH_COMPANY + "(.)com now") == "Visit now"


def test_a_quote_form_with_a_space_or_glued_to_a_wide_letter_reads_as_prose():
    # N3481's costs, named: a quote form with a space round it - K-h1's pin "the check's spaced one" (single
    # angle quotes round "." between "evil " and " com") is kept now; one glued to a wide letter; and a glued
    # quoted dot between two ASCII words is a dot, whatever it was meant as
    spaced = "Visit evil " + chr(0x2039) + "." + chr(0x203A) + " com today"
    assert gate.clean(spaced) == spaced
    assert gate.clean(ZH_COMPANY + LGU + "." + RGU + "com") == ZH_COMPANY + LGU + "." + RGU + "com"
    assert gate.clean("The button reads " + LDQ + "Verify" + RDQ + "." + LDQ + "Now" + RDQ + " today") == (
        "The button reads today")
