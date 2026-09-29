"""The password policy for portal accounts - the portal's own copy of the
backend's (Phase 5c, Gate 1 Q4; keep the two in step. Backend: Phase 5b-1,
audit M13; decision D
and the user's extra rules of 2026-09-27; NIST SP 800-63B: length, a blocklist
of breached and common passwords, context-specific words, repetitive or
sequential characters - and NO composition rules).

problems() returns every rule a password breaks, as the messages to show
(empty = acceptable), in a fixed order. Comparisons use one form, fold():
NFKC-normalised, then case-folded - so "PASSWORD", full-width letters and
other look-the-same spellings all count as the same password.

The bundled list (app/data/common_passwords.txt.gz, 702,091 leaked passwords
of 12+ characters, see its README) is always checked; Have I Been Pwned
(app/accounts/breach.py) is asked last, only when every other rule passes.
"""
from __future__ import annotations

import gzip
import hashlib
import logging
import re
import threading
import unicodedata
from array import array
from bisect import bisect_left
from collections.abc import Iterable
from pathlib import Path

from app.accounts import breach

log = logging.getLogger(__name__)

MIN_LENGTH, MAX_LENGTH = 12, 128
MIN_DISTINCT = 5

TOO_SHORT = "Use at least 12 characters."
TOO_LONG = "Use at most 128 characters."
UNUSABLE = "The password contains characters that cannot be used - type it again."
COMMON = "This password is on a list of common or leaked passwords - choose another."
BREACHED = "This password has appeared in a known data breach - choose another."
NAME = "Don't use your name or email address in the password."
ORG = "Don't use your organisation's name in the password."
PRODUCT = "Don't use this product's name in the password."
REPEAT = "Don't repeat a character 4 or more times in a row (like aaaa or 1111)."
SEQUENCE = "Don't use runs like 1234, abcde or qwert."
PATTERN = "Don't repeat the same chunk over and over (like abcabcabcabc)."
VARIETY = "Use at least 5 different characters."

PRODUCT_WORDS = ("phishawareness", "phish")
LIST_FILE = Path(__file__).resolve().parents[1] / "data" / "common_passwords.txt.gz"
# the file app/data/README.md describes (scripts/build_password_list.py prints it):
# any other file - empty, cut short, replaced - is refused, never used
LIST_SHA256 = "42dfa9b9a3cb49c630cecb3d9069add70eb689b87df94519f0755782ea701b6d"

# look-alike swaps, undone before looking for names ("1" can stand for i or l)
_SWAPS_I = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t",
                          "@": "a", "$": "s"})
_SWAPS_L = str.maketrans({"0": "o", "1": "l", "3": "e", "4": "a", "5": "s", "7": "t",
                          "@": "a", "$": "s"})
_LETTERS = re.compile(r"[^\W\d_]+")            # runs of letters, any alphabet
_SEPARATORS = re.compile(r"[\W_]+")
_ROWS = ("qwertyuiop", "asdfghjkl", "zxcvbnm")  # keyboard letter rows
_DIGIT_ROW = "1234567890"


def normalise(password: str) -> str:
    """The form a password is stored and checked in (NFKC, NIST 800-63B): the
    same password typed with full-width letters or composed accents works."""
    return unicodedata.normalize("NFKC", password)


def fold(password: str) -> str:
    """The one comparison form (scripts/build_password_list.py uses the same)."""
    return unicodedata.normalize("NFKC", password).casefold()


# --- the bundled list: loaded once, kept as sorted 64-bit hashes (~6 MB) ------
_lock = threading.Lock()
_hashes: array | None = None
_failure: str | None = None          # why the list cannot be used (remembered)


class ListUnavailable(RuntimeError):
    """The bundled list cannot be used: setting a password fails (review SF-M1:
    an empty list used to load as one entry and pass every leaked password)."""


def _key(entry: str) -> int:
    return int.from_bytes(hashlib.blake2b(entry.encode("utf-8"), digest_size=8).digest(), "big")


def _load() -> array:
    global _hashes, _failure
    with _lock:
        if _hashes is None:
            if _failure is not None:     # not read again for every request
                raise ListUnavailable(_failure)
            try:
                data = LIST_FILE.read_bytes()
                if hashlib.sha256(data).hexdigest() != LIST_SHA256:
                    raise ValueError("it is not the bundled file - its SHA-256 differs from "
                                     "app/data/README.md")
                text = gzip.decompress(data).decode("utf-8")
            except Exception as exc:
                _failure = (f"the bundled password list {LIST_FILE} cannot be used ({exc}) - "
                            "restore it from the repository and restart the server")
                raise ListUnavailable(_failure) from exc
            # "\n" only: a few leaked passwords contain characters that
            # str.splitlines() would also break on
            entries = text[:-1].split("\n") if text.endswith("\n") else text.split("\n")
            _hashes = array("Q", sorted({_key(e) for e in entries}))
            log.info("password list loaded: %d entries", len(_hashes))
    return _hashes


def preload() -> None:
    """Load the list now (startup, in a background thread), so the first
    password check does not wait. A list that cannot be loaded is logged here;
    setting a password then fails (never a check silently skipped)."""
    try:
        _load()
    except Exception as exc:
        log.error("%s; until then no password can be set", exc)


def status() -> str:
    """For /health: "ok", "loading" (the startup preload is still running) or
    "unavailable" (no password can be set)."""
    if _hashes is not None:
        return "ok"
    return "unavailable" if _failure is not None else "loading"


def list_size() -> int:
    return len(_load())


def is_common(password: str) -> bool:
    hashes, key = _load(), _key(fold(password))
    i = bisect_left(hashes, key)
    return i < len(hashes) and hashes[i] == key


# --- context words ----------------------------------------------------------
def _words(text: str, min_len: int) -> set[str]:
    return {w for w in _LETTERS.findall(fold(text)) if len(w) >= min_len}


def _context(email: str, org_name: str | None, extra_words: Iterable[str]) -> list:
    """(word, message) pairs. Names: the email's local part and extra words (a
    portal employee's first and last name), 3+ letters; the email domain's
    labels except the last, 4+; the organisation's words and its name run
    together, 4+; the product's names."""
    local, _, domain = (email or "").rpartition("@")
    names = _words(local, 3)
    for word in extra_words:
        names |= _words(word, 3)
    for label in domain.split(".")[:-1]:
        names |= _words(label, 4)
    org = _words(org_name or "", 4)
    squashed = "".join(_LETTERS.findall(fold(org_name or "")))
    if len(squashed) >= 4:
        org.add(squashed)
    return ([(w, NAME) for w in sorted(names)] + [(w, ORG) for w in sorted(org)]
            + [(w, PRODUCT) for w in PRODUCT_WORDS])


def _contains(word: str, folded: str) -> bool:
    spellings = {folded, folded.translate(_SWAPS_I), folded.translate(_SWAPS_L)}
    if len(word) >= 4:     # anywhere, also with separators taken out ("s.a.n.a.d")
        spellings |= {_SEPARATORS.sub("", s) for s in spellings}
        return any(word in s for s in spellings)
    # a 3-letter name only as a word of its own: "tom-2026", not "tomato"
    pattern = re.compile(rf"(?<![^\W\d_]){re.escape(word)}(?![^\W\d_])")
    return any(pattern.search(s) for s in spellings)


# --- repeats, runs, chunks --------------------------------------------------
def _run(s: str, ok, step: int, length: int) -> bool:
    count = 1
    for a, b in zip(s, s[1:], strict=False):     # each pair of neighbours
        count = count + 1 if ok(a) and ok(b) and ord(b) - ord(a) == step else 1
        if count >= length:
            return True
    return False


def _has_sequence(s: str) -> bool:
    def digit(c):
        return "0" <= c <= "9"

    def letter(c):
        return "a" <= c <= "z"
    if any(_run(s, digit, step, 4) or _run(s, letter, step, 5) for step in (1, -1)):
        return True
    rows = [(row, 5) for row in _ROWS] + [(_DIGIT_ROW, 4)]
    return any(row[i:i + n] in s or row[::-1][i:i + n] in s
               for row, n in rows for i in range(len(row) - n + 1))


def _is_one_chunk_repeated(s: str) -> bool:
    return any(len(s) % size == 0 and s == s[:size] * (len(s) // size)
               for size in range(1, len(s) // 2 + 1))


# --- the policy -------------------------------------------------------------
def problems(password: str, *, email: str, org_name: str | None = None,
             extra_words: Iterable[str] = ()) -> list[str]:
    """Every rule `password` breaks, as messages for the person choosing it."""
    if len(password) > 4 * MAX_LENGTH:          # no heavy work on a huge input
        return [TOO_LONG]
    try:
        password.encode("utf-8")
    except UnicodeEncodeError:                   # a lone surrogate from JSON
        return [UNUSABLE]
    found: list[str] = []
    length = len(unicodedata.normalize("NFKC", password))
    if length < MIN_LENGTH:
        found.append(TOO_SHORT)
    elif length > MAX_LENGTH:
        return [TOO_LONG]
    folded = fold(password)
    if length >= MIN_LENGTH and is_common(password):
        found.append(COMMON)
    for word, message in _context(email, org_name, extra_words):
        if message not in found and _contains(word, folded):
            found.append(message)
    if re.search(r"(.)\1{3}", folded, re.DOTALL):
        found.append(REPEAT)
    if _has_sequence(folded):
        found.append(SEQUENCE)
    if _is_one_chunk_repeated(folded):
        found.append(PATTERN)
    if len(set(folded)) < MIN_DISTINCT:
        found.append(VARIETY)
    # the form that is stored and checked at sign-in (review CR-L7)
    if not found and breach.mode() == "hibp" and breach.pwned_count(normalise(password)):
        found.append(BREACHED)
    return found


def log_configuration() -> None:
    """At startup: say which breach checks run (and warn about a typo)."""
    from app.config import settings
    if breach.mode() == "local":
        log.info("password breach check: the bundled list only "
                 "(PORTAL_PASSWORD_BREACH_CHECK=local)")
        return
    if settings.PASSWORD_BREACH_CHECK != "hibp":
        log.warning("PORTAL_PASSWORD_BREACH_CHECK=%r is neither hibp nor local - using hibp",
                    settings.PASSWORD_BREACH_CHECK)
    log.info("password breach check: Have I Been Pwned (api.pwnedpasswords.com), the "
             "bundled list when it cannot be reached")
