"""
The portal's password policy (Phase 5c: its own copy of the backend's - this
file is the backend's test_passwords.py adapted; backend Phase 5b-1, audit M13, decision D
and the user's extra rules (j)): 12-128 characters, not on the bundled list of
leaked passwords, not in Have I Been Pwned, no names / email / organisation /
product words, no repeats, sequences or repeated chunks, enough variety.
Have I Been Pwned is faked at the network call only; the bundled list is the
real one.
"""

import gzip
import hashlib
import re
import socket
import threading
import time
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.accounts import breach
from app.accounts import passwords as pw
from app.config import settings
from app.countries import fetch
from app.tests.drip import Drip, head

REAL_OPENER = breach._OPENER                      # the module's own (the hibp fixture replaces it)

BACKEND_LIST = (Path(__file__).resolve().parents[3] / "backend" / "app" / "data"
                / "common_passwords.txt.gz")

EMAIL = "sanad.al-khatib@acme-corp.test"
ORG = "Northwind Traders"
GOOD = "violet-harbor-ceramic-47"          # checked: not on the bundled list


def check(password, email=EMAIL, org=ORG, **kw):
    return pw.problems(password, email=email, org_name=org, **kw)


# --- what passes ---------------------------------------------------------
@pytest.mark.parametrize("password", [GOOD, "Tr0ub4dour&3-kiwi-river",
                                      "correct horse battery staple", "Maple syrup on Tuesdays",
                                      "liberty-bell-ringer-92", "firstuser-quiet-moon"])
def test_long_uncommon_passwords_pass(password):
    assert check(password) == []


# --- length --------------------------------------------------------------
def test_twelve_to_128_characters():
    assert check("violet-harb") == [pw.TOO_SHORT]                        # 11
    assert check("violet-harbo") == []                                   # 12
    spread = "".join(chr(97 + (i * 7) % 26) for i in range(129))        # no rule but length
    assert check(spread[:128]) == []
    assert check(spread) == [pw.TOO_LONG]


def test_length_is_counted_after_normalisation():
    # "e" + a combining accent is one character once normalised (NFKC)
    assert check("violet-hare" + chr(0x301)) == [pw.TOO_SHORT]


def test_a_character_that_cannot_be_encoded_is_refused_not_a_crash():
    # JSON can carry a lone surrogate; it cannot be hashed (UTF-8)
    assert check("violet-harbor-" + chr(0xD800) + "-47") == [pw.UNUSABLE]


def test_a_huge_input_is_refused_before_any_work_on_it(monkeypatch):
    def no_work(*a, **kw):
        raise AssertionError("worked on a huge input")
    # only the policy's own reference - pytest itself uses unicodedata too
    monkeypatch.setattr(pw, "unicodedata", SimpleNamespace(normalize=no_work))
    assert check("x" * 1_000_000) == [pw.TOO_LONG]


def test_a_too_long_password_is_refused_before_the_other_rules(monkeypatch):
    def no_work(*a, **kw):
        raise AssertionError("another rule ran")
    for name in ("is_common", "_context", "_has_sequence", "_is_one_chunk_repeated"):
        monkeypatch.setattr(pw, name, no_work)
    assert check("violet-harbor-" * 20) == [pw.TOO_LONG]


# --- the bundled list ----------------------------------------------------
def test_leaked_passwords_are_refused_in_any_case_or_width():
    fullwidth = "".join(chr(ord(c) + 0xFEE0) for c in "correcthorsebatterystaple")
    for password in ("correcthorsebatterystaple", "CorrectHorseBatteryStaple", fullwidth):
        assert check(password) == [pw.COMMON], password


def _bundled_entries():
    text = gzip.decompress(pw.LIST_FILE.read_bytes()).decode("utf-8")
    assert text.endswith("\n")
    return text[:-1].split("\n")


def test_the_whole_bundled_list_is_loaded_splitting_on_newlines_only():
    # six leaked passwords contain characters str.splitlines() also breaks on
    entries = _bundled_entries()
    assert pw.list_size() == len(entries) == 702_091
    odd = [e for e in entries if len(e.splitlines()) != 1]
    assert len(odd) == 6 and all(pw.is_common(e) for e in odd)


def test_the_bundled_file_is_the_one_its_readme_describes():
    readme = (pw.LIST_FILE.parent / "README.md").read_text(encoding="utf-8")
    size, digest = re.search(r"This file \| ([\d,]+) bytes, SHA-256 `([0-9a-f]{64})`",
                             readme).groups()
    data = pw.LIST_FILE.read_bytes()
    assert len(data) == int(size.replace(",", ""))
    assert hashlib.sha256(data).hexdigest() == digest == pw.LIST_SHA256    # the pin
    assert "702,091 entries" in readme
    assert (pw.LIST_FILE.parent / "SECLISTS_LICENSE").read_text(encoding="utf-8").startswith(
        "MIT License")


def test_the_list_is_the_backends_byte_for_byte():
    """Gate 1 Q4: the portal keeps its own copy - never a different one."""
    assert pw.LIST_FILE.read_bytes() == BACKEND_LIST.read_bytes()
    assert (pw.LIST_FILE.parent / "SECLISTS_LICENSE").read_bytes() == (
        BACKEND_LIST.parent / "SECLISTS_LICENSE").read_bytes()


# --- names, email, organisation, product --------------------------------
@pytest.mark.parametrize("password", ["sanad-violet-harbor-9", "S4n4d-violet-harbor-9",
                                      "violet-KHATIB-harbor-9", "violet-kh4t1b-harbor-9",
                                      "s.a.n.a.d-violet-harbor", "violet-acme-harbor-9",
                                      "violet-corp-harbor-47"])
def test_the_accounts_own_name_and_address_are_refused(password):
    assert check(password) == [pw.NAME], password


def test_one_message_however_many_names_match():
    assert check("sanad-khatib-violet") == [pw.NAME]


def test_a_three_letter_name_counts_only_as_a_word_of_its_own():
    email = "tom.li@example.test"
    assert check("tomato-soup-lover-81", email=email) == []
    for password in ("tom-violet-harbor-81", "violet-harbor-81-TOM", "t0m-violet-harbor-81"):
        assert check(password, email=email) == [pw.NAME], password


def test_a_1_standing_for_an_l_is_seen_too():
    assert check("1ei1a-violet-harbor", email="leila.hassan@example.test") == [pw.NAME]


def test_extra_names_are_refused_too():
    # the portal passes the roster's first and last name (Phase 5c)
    assert check("fatima-violet-harbor", extra_words=("Fatima", "Zahra")) == [pw.NAME]


@pytest.mark.parametrize("password", ["violet-northwind-47", "violet-TRADERS-harbor",
                                      "n0rthw1nd-violet-47"])
def test_the_organisation_name_is_refused(password):
    assert check(password) == [pw.ORG], password


def test_an_organisation_name_of_short_words_is_refused_run_together():
    # "Big Red Co": no word has 4 letters, the name run together has
    assert check("violet-bigredco-47", org="Big Red Co") == [pw.ORG]
    assert check("violet-big-red-47", org="Big Red Co") == []


@pytest.mark.parametrize("password", ["violet-phish-harbor-4", "PhishAwareness-violet"])
def test_the_product_name_is_refused(password):
    assert check(password) == [pw.PRODUCT], password


# --- repeats, sequences, chunks, variety ----------------------------------
@pytest.mark.parametrize(("password", "expected"), [
    ("violet-harbooooor", [pw.REPEAT]), ("violet-harbor-1111", [pw.REPEAT]),
    ("violet-AaAa-harbor", [pw.REPEAT]), ("violet-harbooor-47", []),
])
def test_four_identical_characters_in_a_row(password, expected):
    assert check(password) == expected


@pytest.mark.parametrize(("password", "expected"), [
    ("violet-harbor-1234", [pw.SEQUENCE]), ("violet-harbor-9876", [pw.SEQUENCE]),
    ("violet-harbor-7890", [pw.SEQUENCE]), ("violet-harbor-123", []),
    ("violet-harbor-0123", [pw.SEQUENCE]),     # not along the keyboard row: the run rule
    ("violet-abcde-harbor", [pw.SEQUENCE]), ("violet-EDCBA-harbor", [pw.SEQUENCE]),
    ("qwert-violet-harbor", [pw.SEQUENCE]), ("violet-trewq-harbor", [pw.SEQUENCE]),
    ("violet-abcd-harbor", []), ("violet-zxcvb-47", [pw.SEQUENCE]),
])
def test_sequences(password, expected):
    assert check(password) == expected


@pytest.mark.parametrize("password", ["harbor47harbor47", "violetsvioletsviolets",
                                      "correcthorsecorrecthorse"])
def test_one_chunk_repeated(password):
    assert check(password) == [pw.PATTERN]


def test_enough_different_characters():
    assert check("abababab2121") == [pw.VARIETY]


def test_every_problem_is_reported_at_once_in_a_fixed_order():
    assert check("sanad1234") == [pw.TOO_SHORT, pw.NAME, pw.SEQUENCE]
    assert len({pw.TOO_SHORT, pw.TOO_LONG, pw.UNUSABLE, pw.COMMON, pw.BREACHED, pw.NAME,
                pw.ORG, pw.PRODUCT, pw.REPEAT, pw.SEQUENCE, pw.PATTERN, pw.VARIETY}) == 12


# --- Have I Been Pwned (faked at the network call only) ------------------
def _sha1(password):
    return hashlib.sha1(password.encode("utf-8")).hexdigest().upper()


class _Response:
    def __init__(self, body: bytes, status=200):
        self.body, self.status = body, status

    def read(self, n=-1):
        return self.body if n < 0 else self.body[:n]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _FakeOpener:
    def __init__(self):
        self.requests, self.answer = [], _Response(b"")

    def open(self, req, timeout=None):
        self.requests.append((req, timeout))
        if isinstance(self.answer, BaseException):
            raise self.answer
        return self.answer


@pytest.fixture
def hibp(monkeypatch):
    fake = _FakeOpener()
    monkeypatch.setattr(settings, "PASSWORD_BREACH_CHECK", "hibp")
    monkeypatch.setattr(breach, "_OPENER", fake)
    warnings = []
    monkeypatch.setattr(breach.log, "warning", lambda *a, **kw: warnings.append(a[0] % a[1:]))
    fake.warnings = warnings
    return fake


def test_only_five_characters_of_the_sha1_leave_the_server(hibp):
    assert check(GOOD) == []
    (req, timeout), = hibp.requests
    digest = _sha1(GOOD)
    assert req.full_url == "https://api.pwnedpasswords.com/range/" + digest[:5]
    assert req.get_method() == "GET" and timeout == breach.TIMEOUT_S
    assert req.get_header("Add-padding") == "true" and req.get_header("User-agent")
    sent = req.full_url + " ".join(f"{k}:{v}" for k, v in req.header_items())
    assert GOOD not in sent and digest[5:] not in sent


def test_a_password_seen_in_a_breach_is_refused(hibp):
    hibp.answer = _Response(f"0000000000000000000000000000000000A:3\r\n{_sha1(GOOD)[5:]}:42\r\n"
                            .encode())
    assert check(GOOD) == [pw.BREACHED]


def test_a_lower_case_answer_counts_the_same(hibp):
    hibp.answer = _Response(f"{_sha1(GOOD)[5:].lower()}:7".encode())
    assert check(GOOD) == [pw.BREACHED]


def test_padding_rows_with_count_zero_do_not_count(hibp):
    hibp.answer = _Response(f"{_sha1(GOOD)[5:]}:0\r\n".encode())
    assert check(GOOD) == []


def test_the_service_is_asked_only_when_every_other_rule_passes(hibp):
    assert check("sanad-violet-harbor-9") == [pw.NAME]
    assert check("correcthorsebatterystaple") == [pw.COMMON]
    assert hibp.requests == []


def test_local_mode_never_calls_out(hibp, monkeypatch):
    monkeypatch.setattr(settings, "PASSWORD_BREACH_CHECK", "local")
    assert check(GOOD) == [] and hibp.requests == []


@pytest.mark.parametrize("failure", [
    urllib.error.URLError("no route"), socket.timeout("timed out"), ConnectionResetError(),
    urllib.error.HTTPError("u", 503, "unavailable", {}, None),
    _Response(b"<html>captive portal</html>"), _Response(b"status:1"), _Response(b"\xff\xfe not ascii"),
    # a real-looking answer that says "breached" - but not with status 200
    _Response(f"{_sha1(GOOD)[5:]}:42".encode(), status=206),
    # a real-looking answer, but larger than any real one
    _Response((f"{'0' * 35}:0\r\n" * 30_000 + f"{_sha1(GOOD)[5:]}:42").encode()),
])
def test_an_unreachable_service_leaves_the_bundled_list_with_a_warning(hibp, failure):
    hibp.answer = failure
    assert check(GOOD) == []                          # fail-open, user-approved
    assert len(hibp.warnings) == 1
    assert GOOD not in hibp.warnings[0] and _sha1(GOOD)[:5] not in hibp.warnings[0]


def test_the_warning_says_why_without_the_address_or_the_hash(hibp):
    """Review SF-L1: the log said only "HTTPError" - a 429, a TLS-inspecting
    proxy and an outage looked the same."""
    hibp.answer = urllib.error.HTTPError(breach.API + _sha1(GOOD)[:5], 429, "Too Many Requests",
                                         {}, None)
    assert check(GOOD) == []
    warning, = hibp.warnings
    assert "429" in warning and "Too Many Requests" in warning
    assert "pwnedpasswords.com/range" not in warning and _sha1(GOOD)[:5] not in warning


def test_a_bug_while_asking_is_not_taken_for_an_unreachable_service(hibp):
    hibp.answer = AttributeError("a bug in our own code")
    with pytest.raises(AttributeError):
        check(GOOD)


def test_the_service_gets_at_most_the_deadline(hibp, monkeypatch):
    """The 3 s timeout is per socket operation - a name lookup has none, and a
    trickling answer could hold the request much longer."""
    import threading
    import time
    monkeypatch.setattr(breach, "DEADLINE_S", 0.3)
    release = threading.Event()

    class Hanging:
        handlers = []

        def open(self, req, timeout=None):
            release.wait(10)
            raise urllib.error.URLError("gave up")
    monkeypatch.setattr(breach, "_OPENER", Hanging())
    started = time.monotonic()
    try:
        assert check(GOOD) == []                      # the bundled list decides
        assert time.monotonic() - started < 3
        assert "took longer than" in hibp.warnings[0]
    finally:
        release.set()


def test_the_service_is_asked_about_the_password_as_it_is_stored(hibp):
    """Review CR-L7 / SEC-L3: the password is stored (and checked at sign-in)
    in NFKC form - full-width letters from an input method become ASCII."""
    wide = "".join(chr(ord(c) + 0xFEE0) if "!" <= c <= "~" else c for c in GOOD)
    assert wide != GOOD and pw.normalise(wide) == GOOD
    check(wide)
    (req, _timeout), = hibp.requests
    assert req.full_url.endswith("/" + _sha1(GOOD)[:5])


@pytest.mark.parametrize("phase", ["the head", "the body"])
def test_a_drip_ends_at_the_deadline_in_the_worker_too(hibp, monkeypatch, phase):
    """Phase 7b (N334's twin, step 7 item 0): the caller stopped waiting at
    DEADLINE_S, but a peer that sent its answer a byte at a time, each inside
    the timeout of one read, held one of the four workers as long as it liked.
    A server of the test's own on loopback (no outside call); the module's own
    opener; the pool is watched, not replaced in what it runs."""
    body = (f"{'0' * 35}:0\r\n" * 40).encode()
    at_once, dripped = (b"", head(len(body)) + body) if phase == "the head" else (head(len(body)), body)
    monkeypatch.setattr(breach, "_OPENER", REAL_OPENER)
    monkeypatch.setattr(breach, "TIMEOUT_S", 0.5)
    monkeypatch.setattr(breach, "DEADLINE_S", 1)
    ended, got = threading.Event(), []

    class Watched(ThreadPoolExecutor):
        def submit(self, fn, /, *args, **kwargs):
            asked = time.monotonic()                     # the worker's own time (the list may load first)
            future = super().submit(fn, *args, **kwargs)
            future.add_done_callback(lambda f: (got.append((f.exception(), time.monotonic() - asked)),
                                                ended.set()))
            return future
    pool = Watched(max_workers=1)
    monkeypatch.setattr(breach, "_POOL", pool)
    try:
        with Drip(at_once, dripped) as server:
            monkeypatch.setattr(breach, "API", server.url + "range/")
            assert check(GOOD) == []                                     # the bundled list decides
            assert ended.wait(2), "the worker was still held"
    finally:
        pool.shutdown(wait=False)
    (exc, took), = got
    assert isinstance(exc, TimeoutError) and took < 2
    assert server.request.startswith(f"GET /range/{_sha1(GOOD)[:5]} HTTP/1.1".encode())
    warning, = hibp.warnings
    # the caller's wait or the worker's deadline, whichever ended first: either way a timeout
    # ("took longer than 1 s"; or the worker's TimeoutError - its own words, or the socket's
    # "timed out" when the last read had less time left than the drip's gap)
    assert "took longer than 1 s" in warning or "could not be asked (TimeoutError: " in warning
    assert _sha1(GOOD)[:5] not in warning


def test_redirects_are_never_followed():
    assert any(isinstance(h, fetch.NoRedirect) for h in breach._OPENER.handlers)


def test_an_unknown_mode_means_the_stronger_check(monkeypatch):
    for value, mode in (("hibp", "hibp"), ("local", "local"), ("locall", "hibp"), ("", "hibp")):
        monkeypatch.setattr(settings, "PASSWORD_BREACH_CHECK", value)
        assert breach.mode() == mode


# --- startup ---------------------------------------------------------------
def test_a_list_that_cannot_be_loaded_is_reported_and_passwords_fail(monkeypatch, tmp_path):
    errors = []
    monkeypatch.setattr(pw, "LIST_FILE", tmp_path / "missing.txt.gz")
    monkeypatch.setattr(pw, "_hashes", None)
    monkeypatch.setattr(pw, "_failure", None)
    monkeypatch.setattr(pw.log, "error", lambda *a, **kw: errors.append(a[0] % a[1:]))
    pw.preload()
    assert len(errors) == 1 and "missing.txt.gz" in errors[0]
    with pytest.raises(pw.ListUnavailable):         # never a silently skipped check
        check(GOOD)


def test_startup_says_which_breach_check_runs(monkeypatch):
    said = []
    monkeypatch.setattr(pw.log, "info", lambda *a, **kw: said.append(("info", a[0] % a[1:])))
    monkeypatch.setattr(pw.log, "warning", lambda *a, **kw: said.append(("warn", a[0] % a[1:])))
    for value in ("hibp", "local", "hibq"):
        monkeypatch.setattr(settings, "PASSWORD_BREACH_CHECK", value)
        pw.log_configuration()
    assert [level for level, _ in said] == ["info", "info", "warn", "info"]
    assert "Have I Been Pwned" in said[0][1] and "bundled list only" in said[1][1]
    assert "'hibq'" in said[2][1]


# --- a list that cannot be used (review SF-M1, FA-L4) --------------------------
def _use_list(monkeypatch, target):
    monkeypatch.setattr(pw, "LIST_FILE", target)
    monkeypatch.setattr(pw, "_hashes", None)
    monkeypatch.setattr(pw, "_failure", None, raising=False)


@pytest.mark.parametrize("data", [
    b"",                                           # an empty file
    gzip.compress(b""),                            # a gzip holding nothing
    gzip.compress(b"password12345" + bytes([10])), # a list, but not the bundled one
], ids=["empty-file", "empty-gzip", "other-list"])
def test_a_list_that_is_not_the_bundled_one_is_refused_not_used(monkeypatch, tmp_path, data):
    """An empty list used to load as one entry ("") - every leaked password
    then passed, silently, whenever Have I Been Pwned was not asked."""
    target = tmp_path / "common_passwords.txt.gz"
    target.write_bytes(data)
    _use_list(monkeypatch, target)
    with pytest.raises(pw.ListUnavailable):
        pw.problems("correct-horse-battery-staple-9", email="ann@acme.test")
    assert pw.status() == "unavailable"


def test_a_list_that_failed_to_load_is_not_read_again_for_every_request(monkeypatch):
    class Missing:
        reads = 0

        def read_bytes(self):
            Missing.reads += 1
            raise FileNotFoundError("common_passwords.txt.gz is missing")

        def __str__(self):
            return "app/data/common_passwords.txt.gz"
    _use_list(monkeypatch, Missing())
    logged = []
    monkeypatch.setattr(pw.log, "error", lambda *a, **k: logged.append(a))
    pw.preload()                                   # startup: logged, not raised
    assert logged and "restart" in str(logged[0])
    for _ in range(3):
        with pytest.raises(pw.ListUnavailable, match="restore it"):
            pw.is_common("correct-horse-battery-staple-9")
    assert Missing.reads == 1


def test_the_list_status_is_ok_once_loaded():
    pw.list_size()
    assert pw.status() == "ok"


# --- the portal app (Phase 5c) ---------------------------------------------------
def test_health_reports_the_password_check(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    pw.list_size()
    body = TestClient(app).get("/health").json()
    assert body["status"] == "ok" and body["password_check"] == "ok"
    monkeypatch.setattr(pw, "status", lambda: "unavailable")
    body = TestClient(app).get("/health").json()
    assert body["status"] == "degraded" and body["password_check"] == "unavailable"


def test_startup_logs_the_breach_check_and_preloads_the_list_off_the_event_loop(monkeypatch):
    import threading

    from fastapi.testclient import TestClient

    import app.main as main_module
    said, loaded = [], []
    monkeypatch.setattr(main_module, "log_password_configuration", lambda: said.append(1))
    monkeypatch.setattr(main_module, "preload_password_list",
                        lambda: loaded.append(threading.current_thread().name))
    with TestClient(main_module.app):
        pass
    assert said == [1]
    assert loaded == ["password-list"]
