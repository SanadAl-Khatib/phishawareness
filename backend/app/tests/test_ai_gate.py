"""Phase 9c, K5 (PLAN_PHASE9C_BUILD.md 5.4's answer's schema and output gate; section 12's row "the output
gate, every rule"; the gate's 3.2 and 4.4; SR-14, CP-15): every answer from Claude - and the simulated
provider's - passes the output gate before it is stored.

- The answer's schema: subject, sender_role, greeting, paragraphs, button_label and sign_off required,
  red_flags optional, `additionalProperties: false`; no length or array limit in it (structured outputs take
  none - the counts and the caps are the gate's).
- The gate, every rule its own test: the schema; NFKC first, then U+3002 and U+FF61 to "."; NUL fails the
  draft; control, bidi and zero-width characters removed; HTML tags and character references stripped;
  template braces stripped; every address stripped - a scheme with `//` or one of the named ones, `www.`, a
  domain with a TLD (ASCII, `xn--` or a script's own letters), an email address, an IPv4 or IPv6 literal, a
  phone-like number - the rules repeated until nothing changes; then the counts and the length caps on what is
  left; a field emptied by the stripping fails it.
- One test per lookalike form (SR-14): a fullwidth or compatibility dot or "@", U+3002 and U+FF61, an IP
  literal, a scheme without `//`.

Every invisible or lookalike character is built with chr() - the file stays ASCII (the common brief's 6).
"""
from __future__ import annotations

import time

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


# --- NFKC first, then U+3002 and U+FF61 to "." (SR-14) ------------------------------------------------------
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


def test_the_two_ideographic_stops_become_dots():
    assert gate.clean("one" + chr(0x3002) + " two" + chr(0xFF61)) == "one. two."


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


def test_the_rules_are_repeated_until_nothing_changes():
    # the domain rule runs before the phone rule: only a second pass sees the domain the phone rule left
    assert cleaned("evil.exa1234567mple") == "Keep this"
    assert cleaned("evil.exa1234567mple.c5550123om") == "Keep this"


def test_a_text_that_never_settles_fails_the_draft(monkeypatch):
    monkeypatch.setattr(gate, "MAX_PASSES", 2)
    assert cleaned("evil.example") == "Keep this"                       # one change, then the same
    assert failed(with_(subject="evil.exa1234567mple")) == "gate_unstable:subject"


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
                 "+" * 2399 + "h", "a" * 2398 + ":/", ".a" * 1199 + ".b", "a.b-" * 600, "x.y_" * 600):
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
