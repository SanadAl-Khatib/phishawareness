# A deliberate copy of backend/app/tests/test_qr.py - test_two_step_copy.py keeps the two the same.
"""The set-up QR code as rows of modules (Phase 6b; app/accounts/qr.py). The
page draws it - the server sends no image. What can be pinned without a
scanner: a QR code's fixed anatomy (ISO/IEC 18004), and that the rows are the
code of exactly the text given.
"""
import segno

from app.accounts import qr, totp

URI = totp.uri("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", "ada.lovelace@northwind.example")
FINDER = ["1111111", "1000001", "1011101", "1011101", "1011101", "1000001", "1111111"]


def test_the_rows_are_a_square_of_dark_and_light_modules():
    rows = qr.rows(URI)
    size = len(rows)
    assert size >= 21 and (size - 17) % 4 == 0            # 17 + 4 x version
    assert all(len(row) == size and set(row) <= {"0", "1"} for row in rows)


def test_the_three_corner_marks_are_there_and_the_fourth_corner_has_none():
    rows = qr.rows(URI)
    assert [row[:7] for row in rows[:7]] == FINDER        # top left
    assert [row[-7:] for row in rows[:7]] == FINDER       # top right
    assert [row[:7] for row in rows[-7:]] == FINDER       # bottom left
    assert [row[-7:] for row in rows[-7:]] != FINDER
    # no light border is sent (the page adds it): a mark touches the edge
    assert rows[0][0] == "1" and rows[-1][0] == "1"
    # the timing pattern between the marks alternates, starting dark
    assert rows[6][8:-8] == ("10" * len(rows))[:len(rows) - 16]


def test_even_a_short_text_is_a_full_qr_code_never_a_micro_one():
    """Authenticator apps read QR codes, not the small Micro QR kind (one
    corner mark, 11 to 17 modules wide)."""
    rows = qr.rows("x")
    assert len(rows) >= 21
    assert [row[-7:] for row in rows[:7]] == FINDER and [row[:7] for row in rows[-7:]] == FINDER


def test_the_rows_are_the_code_of_the_text_and_nothing_else():
    assert qr.rows(URI) == qr.rows(URI)
    assert qr.rows(URI) != qr.rows(URI.replace("northwind", "southwind"))
    # error correction M or better, never the small "micro" kind
    made = segno.make(URI, error="m", micro=False)
    assert made.error in ("M", "Q", "H") and not made.is_micro
    assert qr.rows(URI) == ["".join(str(int(bool(v))) for v in row) for row in made.matrix]
    # a short text too: level L would be a different (smaller or weaker) code
    for text in (URI, "otpauth://totp/x?secret=GEZDGNBVGY3TQOJQ"):
        low = segno.make(text, error="l", micro=False, boost_error=False)
        assert qr.rows(text) != ["".join(str(int(bool(v))) for v in row) for row in low.matrix]
        assert segno.make(text, error="m", micro=False).error != "L"
