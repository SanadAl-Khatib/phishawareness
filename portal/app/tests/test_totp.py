# A deliberate copy of backend/app/tests/test_totp.py - test_two_step_copy.py keeps the two the same.
"""Time-based one-time codes (Phase 6b step 1; decision "2FA"; Phase 6 Gate 1
Q2: RFC 6238 with the standard library, no dependency).

app/accounts/totp.py is pure - no database, one clock seam. These tests pin
its arithmetic against the RFCs' own vectors, the window of steps a code
counts for, what a typed code may look like, and what an authenticator app is
handed. "Each code once" and the failure counters are app/accounts/mfa.py's.
"""
import base64
import re

import pytest

from app.accounts import totp

# RFC 4226 Appendix D and RFC 6238 Appendix B (SHA-1) use the ASCII secret
# "12345678901234567890"
RFC_SECRET = base64.b32encode(b"12345678901234567890").decode("ascii")
HOTP = ["755224", "287082", "359152", "969429", "338314", "254676", "287922", "162583",
        "399871", "520489"]                     # RFC 4226 Appendix D, counters 0..9


@pytest.mark.parametrize("counter, code", list(enumerate(HOTP)))
def test_rfc_4226_appendix_d(counter, code):
    assert totp.code_at(RFC_SECRET, counter) == code


@pytest.mark.parametrize("at, code", [
    (59, "94287082"), (1111111109, "07081804"), (1111111111, "14050471"),
    (1234567890, "89005924"), (2000000000, "69279037"), (20000000000, "65353130")])
def test_rfc_6238_appendix_b_sha1(at, code):
    assert totp.code_at(RFC_SECRET, totp.step_at(at), digits=8) == code
    assert totp.code_at(RFC_SECRET, totp.step_at(at)) == code[2:]    # what an app shows


def test_what_every_authenticator_app_assumes():
    assert (totp.STEP, totp.DIGITS, totp.WINDOW) == (30, 6, 1)


def test_a_step_is_thirty_seconds():
    assert [totp.step_at(t) for t in (0, 29.999, 30, 59, 60)] == [0, 0, 1, 1, 2]


def test_now_is_read_through_the_one_clock_seam(monkeypatch):
    monkeypatch.setattr(totp, "_time", lambda: 59.0)
    assert totp.step_at() == 1
    assert totp.matching_step(RFC_SECRET, HOTP[1]) == 1
    assert totp.matching_step(RFC_SECRET, HOTP[3]) is None


def test_a_code_counts_for_its_own_step_and_one_either_side():
    """At second 59 the step is 1: the codes of steps 0, 1 and 2 count (a
    clock a little off, a slow typist) - step 3's does not."""
    assert [totp.matching_step(RFC_SECRET, code, now=59) for code in HOTP[:4]] == [0, 1, 2, None]
    # two steps back is out as well: at second 119 the step is 3
    assert [totp.matching_step(RFC_SECRET, code, now=119) for code in HOTP[:6]] == [
        None, None, 2, 3, 4, None]


def test_the_very_first_step_has_no_step_before_it():
    assert [totp.matching_step(RFC_SECRET, code, now=0) for code in HOTP[:3]] == [0, 1, None]


def test_another_secrets_code_does_not_count():
    other = base64.b32encode(b"another-secret-of-20").decode("ascii")
    assert totp.code_at(other, 1) != HOTP[1]
    assert totp.matching_step(RFC_SECRET, totp.code_at(other, 1), now=59) is None


@pytest.mark.parametrize("typed", ["287082", " 287 082 ", "287\t082\n",
                                   "٢٨٧٠٨٢",       # Arabic-Indic digits
                                   "２８７０８２"])      # full-width digits
def test_a_typed_code_may_have_spaces_and_any_scripts_digits(typed):
    assert totp.normalise(typed) == "287082"
    assert totp.matching_step(RFC_SECRET, typed, now=59) == 1


@pytest.mark.parametrize("typed", ["", "28708", "2870821", "28708a", "28708²", "28708①",
                                   "+87082", "-87082", "287.82", "2870 8", "287082" + " " * 60,
                                   None, 287082, b"287082", ["287082"]])
def test_what_is_not_a_code(typed):
    assert totp.normalise(typed) is None
    assert totp.matching_step(RFC_SECRET, typed, now=59) is None


def test_a_new_secret_is_160_random_bits_in_base32():
    made = {totp.new_secret() for _ in range(50)}
    assert len(made) == 50
    for secret in made:
        assert re.fullmatch(r"[A-Z2-7]{32}", secret)       # 32 characters, no padding
        assert len(base64.b32decode(secret)) == 20
        assert totp.matching_step(secret, totp.code_at(secret, 7), now=7 * 30) == 7


def test_the_address_an_authenticator_app_reads():
    """otpauth://totp/<issuer>:<account>?... - the account's own characters
    (+, @, a space) are percent-encoded, so they can add no parameter."""
    assert totp.uri(RFC_SECRET, "Ada+Ops@Example.test") == (
        "otpauth://totp/Awareness%20Portal:Ada%2BOps%40Example.test"
        f"?secret={RFC_SECRET}&issuer=Awareness%20Portal&algorithm=SHA1&digits=6&period=30")
    assert "&issuer=evil" not in totp.uri(RFC_SECRET, "a@b.test&issuer=evil")
    assert totp.uri(RFC_SECRET, "a b?c#d/e@x.test").startswith(
        "otpauth://totp/Awareness%20Portal:a%20b%3Fc%23d%2Fe%40x.test?secret=")


def test_the_key_to_type_is_shown_in_groups_of_four():
    assert totp.grouped(RFC_SECRET) == "GEZD GNBV GY3T QOJQ GEZD GNBV GY3T QOJQ"
