"""The second source: an outside lookup service asked for a network's country
(Phase 7b, step 3b: N201-N204, N208, N211). The twin of the other app's
app/tests/test_country_lookup.py - the same text byte for byte.

No test calls out: the opener (the outermost I/O) is replaced by a fake with
scripted answers, delays and failures, as the password check's tests replace
Have I Been Pwned's; the module's database session is bound to a file of the
test's own holding this app's two tables; the clock and the log are recorded."""
from __future__ import annotations

import http.client
import io
import json
import ssl
import threading
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.countries import _here, fetch, lookup
from app.tests.drip import Drip, head

NOW = datetime(2026, 11, 15, 9, 0, tzinfo=timezone.utc)
KEY = "tok-5f4e3d2c1b0a9988"
ADDRESS, NETWORK, FIRST = "81.2.69.160", "81.2.69.0/24", "81.2.69.0"
V6, V6_NETWORK, V6_FIRST = "2a01:4f8:1:2::5", "2a01:4f8:1::/48", "2a01:4f8:1::"
REAL_OPENER = lookup._OPENER                     # the module's own (the fixture replaces it)


class _Response:
    def __init__(self, body: bytes, status=200, trickle=None):
        self.stream, self.status, self.trickle = io.BytesIO(body), status, trickle

    def read(self, n=-1):
        if self.trickle:
            self.trickle()
        return self.stream.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _body(first=FIRST, **fields):
    return json.dumps({"ip": first, "asn": "AS20712", "as_name": "Andrews & Arnold Ltd",
                       "country": "Germany", "continent_code": "EU", **fields}).encode()


def _echo(code):
    """The provider's answer for whatever address was asked."""
    return lambda req: _Response(_body(req.full_url.rsplit("/", 1)[1], country_code=code))


class _FakeOpener:
    """The provider: each request recorded; `answers` (a list, one per
    request, the last one kept) - a response, an exception to raise, or a
    callable of the request; `gate` held closed keeps a request waiting."""
    def __init__(self):
        self.requests, self.answers, self.gate = [], [_echo("DE")], None
        self.lock = threading.Lock()

    def open(self, req, timeout=None):
        with self.lock:
            self.requests.append((req, timeout))
            answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if self.gate is not None:
            self.gate.wait(10)
        if callable(answer) and not isinstance(answer, BaseException):
            answer = answer(req)
        if isinstance(answer, BaseException):
            raise answer
        return answer


class _Log:
    def __init__(self):
        self.lines = []

    def _say(self, level):
        def say(msg, *args, **kw):
            self.lines.append((level, msg % args if args else msg))
        return say

    def __getattr__(self, level):
        return self._say(level)


def _drain():
    """Every task given to the workers before now has ended."""
    barrier = threading.Barrier(lookup.WORKERS + 1)
    for _ in range(lookup.WORKERS):
        lookup._POOL.submit(barrier.wait, 10)
    barrier.wait(10)


@pytest.fixture
def service(tmp_path, monkeypatch):
    eng = create_engine(f"sqlite:///{(tmp_path / 'lookup.db').as_posix()}",
                        connect_args={"check_same_thread": False, "timeout": 30})
    answers, days = _here.tables()
    answers.__table__.create(eng)
    days.__table__.create(eng)
    maker = sessionmaker(bind=eng, expire_on_commit=False)

    def counted():                                     # each session the module opens, counted
        svc.opened += 1
        return maker()
    monkeypatch.setattr(lookup, "session", counted)
    fake = _FakeOpener()
    monkeypatch.setattr(lookup, "_OPENER", fake)
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP", "ipinfo")
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_KEY", KEY)
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_DAILY_MAX", 10000)
    clock = [NOW]
    monkeypatch.setattr(lookup, "_now", lambda: clock[0])
    log = _Log()
    monkeypatch.setattr(lookup, "log", log)
    lookup.clear()
    svc = SimpleNamespace(fake=fake, log=log, clock=clock, session=maker, answers=answers, days=days,
                          opened=0)
    try:
        yield svc
    finally:
        if fake.gate is not None:
            fake.gate.set()
        _drain()
        lookup.clear()
        eng.dispose()


def _lines(svc, level=None):
    return [text for lvl, text in svc.log.lines if level is None or lvl == level]


def _counts(svc, day=NOW.date()):
    with svc.session() as s:
        row = s.execute(select(svc.days.asked, svc.days.not_asked).where(svc.days.day == day)).first()
    return tuple(row) if row else (0, 0)


def _row(svc, network=NETWORK):
    with svc.session() as s:
        row = s.execute(select(svc.answers.country, svc.answers.answered_at)
                        .where(svc.answers.network == network)).first()
    return (row.country, lookup._utc(row.answered_at)) if row else None


def _put(svc, network, country, at):
    with svc.session() as s:
        s.add(svc.answers(network=network, country=country, answered_at=at))
        s.commit()


# --- what leaves the server ----------------------------------------------------------------------------
@pytest.mark.parametrize("address, network, first", [
    (ADDRESS, NETWORK, FIRST), (V6, V6_NETWORK, V6_FIRST), (NETWORK, NETWORK, FIRST),
    ("::ffff:81.2.69.7", NETWORK, FIRST)])
def test_only_the_networks_first_address_leaves_with_the_token_in_a_header(service, address, network, first):
    service.fake.answers = [_Response(_body(first, country_code="DE"))]
    assert lookup.wait(address, 2) == "DE"
    (req, timeout), = service.fake.requests
    assert req.full_url == "https://api.ipinfo.io/lite/" + first
    assert req.get_method() == "GET" and timeout == lookup.TIMEOUT_S
    assert req.get_header("Authorization") == "Bearer " + KEY
    assert KEY not in req.full_url and req.data is None
    assert _row(service, network) == ("DE", NOW)


def test_the_opener_checks_the_certificate_and_refuses_redirects():
    handlers = lookup._OPENER.handlers
    https, = [h for h in handlers if isinstance(h, urllib.request.HTTPSHandler)]
    assert https._context.verify_mode == ssl.CERT_REQUIRED and https._context.check_hostname
    assert any(isinstance(h, fetch.NoRedirect) for h in handlers)
    assert not any(type(h) is urllib.request.HTTPRedirectHandler for h in handlers)
    with pytest.raises(urllib.error.HTTPError):
        fetch.NoRedirect().redirect_request(urllib.request.Request(lookup.API + FIRST), None, 302, "Found",
                                            {}, "https://elsewhere.test/")


@pytest.mark.parametrize("address", ["10.1.2.3", "127.0.0.1", "192.168.1.1", "100.64.1.1", "172.16.0.9",
                                     "169.254.1.1", "::1", "fe80::1", "fc00::1", "192.0.2.10", "224.0.0.1",
                                     "0.0.0.0", "2001:db8::1", "not an address", "81.2.0.0/16", "", None])
def test_nothing_is_sent_for_a_special_address_or_not_a_network(service, address):
    assert lookup.wait(address, 2) is None
    got = []
    lookup.ask(address, got.append)
    _drain()
    assert got == [None] and service.fake.requests == [] and _lines(service) == []
    assert _counts(service) == (0, 0)


def test_a_loopback_given_a_country_for_development_is_still_never_sent(service, monkeypatch):
    monkeypatch.setattr(settings, "DEV_LOOPBACK_COUNTRY", "FR")
    assert lookup.wait("127.0.0.1", 2) is None and service.fake.requests == []


def test_every_network_country_of_calls_private_is_never_sent(service):
    from app import countries
    for inside in countries.INSIDE:
        first = str(inside.network_address)
        assert countries.country_of(lookup.network_of(first)) == countries.PRIVATE, first
        assert lookup.wait(first, 2) is None
    assert service.fake.requests == []


# --- is there a service --------------------------------------------------------------------------------
@pytest.mark.parametrize("name, key, there", [
    ("ipinfo", KEY, True), (" IPinfo ", KEY, True), ("ipinfo", "", False), ("ipinfo", "  ", False),
    ("", KEY, False), ("ipapi", KEY, False)])
def test_a_service_is_set_up_with_the_known_provider_and_its_token(service, monkeypatch, name, key, there):
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP", name)
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_KEY", key)
    assert lookup.available() is there


def test_an_unknown_provider_is_no_service_said_once(service, monkeypatch):
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP", "ipapi")
    assert lookup.available() is False and lookup.available() is False
    line, = _lines(service, "error")
    assert "does not know" in line and "there is no lookup service" in line and KEY not in line


def test_without_a_service_nothing_is_sent_and_it_is_said_once(service, monkeypatch):
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_KEY", "")
    assert lookup.wait(ADDRESS, 2) is None and lookup.wait(V6, 2) is None
    got = []
    lookup.ask(ADDRESS, got.append)
    _drain()
    assert got == [None] and service.fake.requests == []
    line, = _lines(service, "warning")
    assert "no lookup service is set up" in line


# --- remembered for a day ------------------------------------------------------------------------------
def test_a_fresh_answer_means_no_question(service):
    assert lookup.wait(ADDRESS, 2) == "DE"
    service.clock[0] = NOW + timedelta(hours=23, minutes=59)
    assert lookup.wait("81.2.69.1", 2) == "DE" and lookup.remembered("81.2.69.200") == "DE"
    assert len(service.fake.requests) == 1


def test_a_fresh_answer_in_the_table_means_no_question(service):
    _put(service, NETWORK, "FR", NOW - timedelta(hours=23))
    assert lookup.remembered(ADDRESS) == "FR"
    lookup.clear()                                   # another process: nothing in its copy
    assert lookup.wait(ADDRESS, 2) == "FR" and service.fake.requests == []


def test_a_stale_answer_is_asked_again(service):
    _put(service, NETWORK, "FR", NOW - timedelta(hours=24))
    assert lookup.remembered(ADDRESS) is None
    assert lookup.wait(ADDRESS, 2) == "DE" and len(service.fake.requests) == 1
    assert _row(service) == ("DE", NOW)
    service.clock[0] = NOW + timedelta(hours=24)       # the copy's answer is stale too
    assert lookup.remembered(ADDRESS) is None
    assert lookup.wait(ADDRESS, 2) == "DE" and len(service.fake.requests) == 2
    assert _row(service) == ("DE", NOW + timedelta(hours=24))


def test_the_copy_answers_without_the_database(service):
    assert lookup.wait(ADDRESS, 2) == "DE"
    _drain()
    before, got = service.opened, []
    assert lookup.wait(ADDRESS, 2) == "DE" and lookup.remembered("81.2.69.1") == "DE"
    lookup.ask(ADDRESS, got.append)
    _drain()
    assert got == ["DE"] and service.opened == before and len(service.fake.requests) == 1


def test_remembered_answers_only_what_is_fresh(service):
    assert lookup.remembered(ADDRESS) is None and lookup.remembered("not an address") is None
    _put(service, NETWORK, None, NOW - timedelta(hours=1))
    assert lookup.remembered(ADDRESS) == lookup.NO_COUNTRY
    assert service.fake.requests == []


def test_the_copy_in_front_of_the_table_is_bounded(service, monkeypatch):
    monkeypatch.setattr(lookup, "MEMORY", 2)
    for third in ("1", "2", "3"):
        assert lookup.wait(f"81.2.{third}.9", 2) == "DE"
        assert len(lookup._memory) <= 2
    service.clock[0] = NOW + timedelta(days=2)       # a stale one goes first, the fresh one stays
    for third in ("4", "5"):
        assert lookup.wait(f"81.2.{third}.9", 2) == "DE"
    assert sorted(lookup._memory) == ["81.2.4.0/24", "81.2.5.0/24"]


# --- in the background ---------------------------------------------------------------------------------
def test_two_asks_of_one_network_make_one_question_and_each_callback_comes_once(service):
    service.fake.gate = threading.Event()
    got, threads = [], []

    def then(answer):
        got.append(answer)
        threads.append(threading.current_thread().name)
    lookup.ask(ADDRESS, then)
    lookup.ask("81.2.69.9", then)
    assert lookup.wait(NETWORK, 0.05) is None
    service.fake.gate.set()
    _drain()
    assert got == ["DE", "DE"] and len(service.fake.requests) == 1
    assert all(name.startswith("country-lookup") for name in threads)
    assert _counts(service) == (1, 0)


def test_a_remembered_answer_still_comes_in_a_workers_thread(service):
    lookup.wait(ADDRESS, 2)
    got = []
    lookup.ask(ADDRESS, lambda answer: got.append((answer, threading.current_thread().name)))
    _drain()
    (answer, name), = got
    assert answer == "DE" and name.startswith("country-lookup") and len(service.fake.requests) == 1


def test_a_callback_that_fails_is_said_and_the_others_still_come(service):
    got = []
    service.fake.gate = threading.Event()
    lookup.ask(ADDRESS, lambda answer: 1 / 0)
    lookup.ask(ADDRESS, got.append)
    service.fake.gate.set()
    _drain()
    assert got == ["DE"] and any("callback failed" in line for line in _lines(service, "exception"))


def test_the_wait_has_its_limit_and_the_question_goes_on(service):
    service.fake.gate = threading.Event()
    started = time.monotonic()
    assert lookup.wait(ADDRESS, 0.3) is None
    assert 0.25 <= time.monotonic() - started < 2
    service.fake.gate.set()
    _drain()
    assert lookup.remembered(ADDRESS) == "DE"


def test_nobody_waits_behind_every_worker(service):
    service.fake.gate = threading.Event()
    for third in range(lookup.WORKERS):
        lookup.ask(f"81.2.{third}.9")
    started = time.monotonic()
    assert lookup.wait(ADDRESS, 3) is None
    assert time.monotonic() - started < 0.5
    service.fake.gate.set()
    _drain()
    assert len(service.fake.requests) == lookup.WORKERS + 1      # the queued question still went


def test_too_many_questions_waiting_are_not_asked(service, monkeypatch):
    monkeypatch.setattr(lookup, "MAX_WAITING", 1)
    service.fake.gate = threading.Event()
    lookup.ask(ADDRESS)
    got = []
    lookup.ask(V6, got.append)
    service.fake.gate.set()
    _drain()
    assert got == [None] and len(service.fake.requests) == 1
    assert any("too many questions are waiting" in line for line in _lines(service, "warning"))
    assert _counts(service) == (1, 1)


def test_one_account_may_cause_only_so_many_questions_a_day(service, monkeypatch):
    """The early review's S4 (b): networks are many (residential proxies,
    one IPv6 /32 holds 65,536 /48s) - so one account's questions are counted
    too, in this process, apart from the install's cap."""
    monkeypatch.setattr(lookup, "ACCOUNT_DAILY_MAX", 2)
    for third in ("1", "2", "3"):
        lookup.wait(f"81.2.{third}.9", 2, account="amy")
    assert len(service.fake.requests) == 2                         # the third: the files decide
    assert lookup.wait("81.2.3.9", 2, account="amy") is None
    line, = [x for x in _lines(service, "warning") if "one account" in x]
    assert "one account's questions today (ACCOUNT_DAILY_MAX) are all used" in line and "amy" not in line
    _drain()
    assert _counts(service) == (2, 2)                              # counted as not asked (N208)
    got = []
    lookup.ask("81.2.4.9", got.append, account="amy")
    _drain()
    assert got == [None] and len(service.fake.requests) == 2
    assert lookup.wait("81.2.1.9", 2, account="amy") == "DE"       # a remembered answer costs nothing
    assert lookup.wait("81.2.5.9", 2, account="bob") == "DE"       # another account asks
    assert lookup.wait("81.2.6.9", 2) == "DE"                      # ... and a question of no account
    service.clock[0] = NOW + timedelta(days=1)                     # the next day: again
    assert lookup.wait("81.2.7.9", 2, account="amy") == "DE" and len(service.fake.requests) == 5


def test_a_question_in_flight_is_joined_without_counting(service, monkeypatch):
    monkeypatch.setattr(lookup, "ACCOUNT_DAILY_MAX", 1)
    service.fake.gate = threading.Event()
    lookup.ask(ADDRESS, account="bob")
    lookup.ask(ADDRESS, account="amy")                             # joins bob's
    service.fake.gate.set()
    _drain()
    assert lookup.wait("81.2.70.9", 2, account="amy") == "DE" and len(service.fake.requests) == 2


def test_the_accounts_counted_are_bounded(service, monkeypatch):
    monkeypatch.setattr(lookup, "ACCOUNTS", 2)
    for i, who in enumerate(("amy", "bob", "cy")):
        lookup.wait(f"81.2.{i + 1}.9", 2, account=who)
        assert len(lookup._by_account) <= 2
    service.clock[0] = NOW + timedelta(days=1)
    for i, who in enumerate(("dee", "eve")):
        lookup.wait(f"81.2.{i + 10}.9", 2, account=who)
    assert sorted(lookup._by_account) == ["dee", "eve"]           # the old day's went first


def test_past_the_bound_only_the_count_used_longest_ago_goes(service, monkeypatch):
    """FX10 (the late security review's SQ3, N431): past ACCOUNTS, the count used longest ago goes - a
    question or a refusal moves an account to the end - never every account's at once: no account's cap
    restarts mid-day while new accounts come (S4)."""
    monkeypatch.setattr(lookup, "ACCOUNTS", 3)
    monkeypatch.setattr(lookup, "ACCOUNT_DAILY_MAX", 1)
    for i, who in enumerate(("amy", "bob", "cy")):
        lookup.wait(f"81.2.{i + 1}.9", 2, account=who)
    assert lookup.wait("81.2.20.9", 2, account="amy") is None        # her cap: refused, and now last
    lookup.wait("81.2.21.9", 2, account="dee")                      # a new account: bob's count goes
    assert list(lookup._by_account) == ["cy", "amy", "dee"]
    for i, who in enumerate(("amy", "cy", "dee")):
        assert lookup.wait(f"81.2.{i + 30}.9", 2, account=who) is None     # each at its cap: refused
    assert len(service.fake.requests) == 4


# --- no answer -----------------------------------------------------------------------------------------
def _http(code, msg="nope"):
    return urllib.error.HTTPError(lookup.API + FIRST, code, msg, {}, io.BytesIO(b""))


FAILURES = [
    ("token-401", _http(401), "the service refused the token (HTTP 401)"),
    ("token-403", _http(403), "the service refused the token (HTTP 403)"),
    ("limit", _http(429), "the service's limit is reached (HTTP 429)"),
    ("http", _http(500), "the service answered with an error (HTTP 500)"),
    ("status", _Response(b"", status=204), "the service answered with an error (_Status: HTTP 204)"),
    ("timeout", urllib.error.URLError(TimeoutError("timed out")), "the service did not answer in time"),
    ("socket-timeout", TimeoutError("timed out"), "the service did not answer in time"),
    ("refused", urllib.error.URLError(ConnectionRefusedError(10061, "refused")),
     "the service could not be reached"),
    ("tls", ssl.SSLError("certificate verify failed"), "the service could not be reached"),
    ("protocol", http.client.RemoteDisconnected("closed"), "the service could not be reached"),
    ("not-json", _Response(b"<html>captive portal</html>"),
     "the service's answer could not be read (_Unreadable: not JSON)"),
]


@pytest.mark.parametrize("answer, said", [f[1:] for f in FAILURES], ids=[f[0] for f in FAILURES])
def test_each_kind_of_no_answer_is_said_once_then_daily(service, monkeypatch, answer, said):
    monkeypatch.setattr(lookup, "BREAKER_AFTER", 10)
    service.fake.answers = [answer]
    assert lookup.wait(ADDRESS, 2) is None
    line, = _lines(service, "warning")
    assert said in line and "the registries' files decide alone" in line
    assert lookup.wait(V6, 2) is None and len(_lines(service)) == 1      # the same kind: not again that day
    service.clock[0] = NOW + timedelta(days=1)
    lookup._memory.clear()
    assert lookup.wait(ADDRESS, 2) is None
    assert said in _lines(service)[-1] and "1 more such failures" in _lines(service)[-1]
    assert _counts(service) == (2, 2) and _counts(service, NOW.date() + timedelta(days=1)) == (1, 1)
    assert _row(service) is None and lookup.remembered(ADDRESS) is None


def test_a_good_answer_clears_the_failures_said(service):
    service.fake.answers = [_http(500), _Response(_body(country_code="DE")), _http(500)]
    assert lookup.wait(ADDRESS, 2) is None
    assert lookup.wait(ADDRESS, 2) == "DE"
    assert lookup.wait(V6, 2) is None
    assert len(_lines(service, "warning")) == 2


def test_the_answer_has_a_deadline(service, monkeypatch):
    ticks = iter(range(0, 1000, 3))
    monkeypatch.setattr(lookup, "_clock", lambda: next(ticks))
    monkeypatch.setattr(lookup, "CHUNK", 8)
    service.fake.answers = [_Response(_body(country_code="DE"))]
    assert lookup.wait(ADDRESS, 2) is None
    assert "did not answer in time" in _lines(service, "warning")[0]


@pytest.mark.parametrize("phase", ["the head", "the body"])
def test_a_drip_ends_at_the_deadline_and_is_said_as_a_timeout(service, monkeypatch, phase):
    """The early review's S3: a peer that sent the answer a byte at a time,
    each inside the timeout of one read, held a worker for hours. A server of
    the test's own on loopback (no outside call); the module's own opener."""
    body = _body(country_code="DE")
    at_once, dripped = (b"", head(len(body)) + body) if phase == "the head" else (head(len(body)), body)
    monkeypatch.setattr(lookup, "_OPENER", REAL_OPENER)
    monkeypatch.setattr(lookup, "TIMEOUT_S", 0.5)
    monkeypatch.setattr(lookup, "DEADLINE_S", 1)
    came, got = threading.Event(), []

    def then(answer):
        got.append((answer, time.monotonic() - started))
        came.set()
    with Drip(at_once, dripped) as server:
        monkeypatch.setattr(lookup, "API", server.url + "lite/")
        started = time.monotonic()
        lookup.ask(ADDRESS, then)
        assert came.wait(3), "the worker was still held"
    (answer, took), = got
    assert answer is None and took < 2
    line, = _lines(service, "warning")
    assert "the service did not answer in time (TimeoutError" in line
    assert _counts(service) == (1, 1) and server.request.startswith(b"GET /lite/81.2.69.0 HTTP/1.1")


def test_a_bug_while_asking_is_said_and_no_answer(service):
    service.fake.answers = [AttributeError(f"a bug of ours near {KEY} and {FIRST}")]
    got = []
    lookup.ask(ADDRESS, got.append)
    _drain()
    assert got == [None]
    line, = _lines(service, "error")
    assert "a question failed unexpectedly (AttributeError" in line
    assert KEY not in line and FIRST not in line and NETWORK not in line


def test_bugs_while_asking_count_as_not_asked_and_feed_the_breaker(service):
    """FX20 (the silent-failure review's F7, N437): a question that fails unexpectedly is one that could
    not be asked, and one for the breaker, as every other failure; its line is said once a day."""
    service.fake.answers = [AttributeError("a bug of ours")]
    got = []
    for third in range(4):
        lookup.ask(f"81.2.{third + 1}.9", got.append)
        _drain()
    assert got == [None] * 4
    assert len(service.fake.requests) == lookup.BREAKER_AFTER         # the fourth: the breaker's refusal
    assert _counts(service) == (3, 4)                                 # three sent, none answered
    assert len(_lines(service, "error")) == 1
    assert any("none is sent for a few minutes" in line for line in _lines(service))


def test_the_token_and_the_network_are_in_no_line(service, monkeypatch):
    monkeypatch.setattr(lookup, "BREAKER_AFTER", 100)
    leaky = [urllib.error.URLError(f"proxy refused {lookup.API}{FIRST} with {KEY}"),
             urllib.error.HTTPError(f"{lookup.API}{FIRST}?token={KEY}", 500, f"{KEY} {FIRST}", {}, None),
             ValueError(f"{KEY} {NETWORK}"), OSError(f"{KEY} {FIRST}"), RuntimeError(f"{KEY} {FIRST}")]
    for answer in leaky:
        lookup.clear()
        service.fake.answers = [answer]
        assert lookup.wait(ADDRESS, 2) is None
    assert len(_lines(service)) == len(leaky)
    for line in _lines(service):
        assert KEY not in line and FIRST not in line and NETWORK not in line


# --- the strict parse ----------------------------------------------------------------------------------
@pytest.mark.parametrize("body", [
    b"not json", b"[]", b'"DE"', b"\xff\xfe", _body(country_code="de"), _body(country_code="DEU"),
    _body(country_code="D"), _body(country_code="DE\n"), _body(country_code=12), _body(country_code=""),
    _body(), _body("81.2.70.0", country_code="DE"), _body("not an ip", country_code="DE"),
    json.dumps({"country_code": "DE"}).encode(), _body(country_code="DE", pad="x" * 5000),
    _body(bogon="yes"), _body(country_code=None),
], ids=["text", "a-list", "a-string", "not-utf8", "lower-case", "three-letters", "one-letter", "a-newline",
        "a-number", "empty", "no-code", "another-address", "no-address", "without-ip", "past-the-cap",
        "bogon-not-true", "a-null-code"])
def test_anything_but_a_country_or_the_providers_no_country_is_no_answer(service, body):
    service.fake.answers = [_Response(body)]
    assert lookup.wait(ADDRESS, 2) is None
    assert "the service's answer could not be read" in _lines(service, "warning")[0]
    assert _row(service) is None


@pytest.mark.parametrize("body", [b"[]", b'"DE"', b"12", b"null"])
def test_json_that_is_not_an_object_is_said_so(service, body):
    service.fake.answers = [_Response(body)]
    assert lookup.wait(ADDRESS, 2) is None
    assert "(_Unreadable: not an object)" in _lines(service, "warning")[0]


@pytest.mark.parametrize("fields, answer, stored", [
    ({"bogon": True}, lookup.NO_COUNTRY, None), ({"anycast": True}, lookup.NO_COUNTRY, None),
    ({"anycast": True, "country_code": "US"}, "US", "US"), ({"country_code": "JO"}, "JO", "JO")])
def test_a_country_or_the_providers_no_country_is_remembered(service, fields, answer, stored):
    service.fake.answers = [_Response(json.dumps({"ip": FIRST, **fields}).encode())]
    assert lookup.wait(ADDRESS, 2) == answer
    assert _row(service) == (stored, NOW)
    lookup.clear()
    assert lookup.remembered(ADDRESS) == answer and len(service.fake.requests) == 1


# --- the breaker ---------------------------------------------------------------------------------------
def test_three_failures_in_a_row_stop_the_questions_for_five_minutes(service):
    service.fake.answers = [_http(500)]
    for address in ("81.2.1.9", "81.2.2.9"):
        assert lookup.wait(address, 2) is None
    assert len(service.fake.requests) == 2                  # two: still asked
    assert lookup.wait("81.2.3.9", 2) is None and len(service.fake.requests) == 3
    assert any("none is sent for a few minutes" in line for line in _lines(service))
    started = time.monotonic()
    assert lookup.wait(ADDRESS, 3) is None                  # open: released at once, nothing sent
    assert time.monotonic() - started < 0.5 and len(service.fake.requests) == 3
    got = []
    lookup.ask(V6, got.append)
    _drain()
    assert got == [None] and len(service.fake.requests) == 3
    assert _counts(service) == (3, 5)
    service.clock[0] = NOW + timedelta(minutes=4, seconds=59)
    assert lookup.wait(ADDRESS, 2) is None and len(service.fake.requests) == 3
    service.clock[0] = NOW + timedelta(minutes=5)
    service.fake.answers = [_Response(_body(country_code="DE"))]
    assert lookup.wait(ADDRESS, 2) == "DE" and len(service.fake.requests) == 4


def test_after_the_pause_one_more_failure_stops_them_again(service):
    service.fake.answers = [_http(500)]
    for third in range(3):
        lookup.wait(f"81.2.{third}.9", 2)
    service.clock[0] = NOW + timedelta(minutes=5)
    assert lookup.wait("81.2.7.9", 2) is None and len(service.fake.requests) == 4
    assert lookup.wait("81.2.8.9", 2) is None and len(service.fake.requests) == 4


def test_a_good_answer_between_failures_keeps_the_questions_going(service):
    service.fake.answers = [_http(500), _http(500), _Response(_body("81.2.3.0", country_code="DE")),
                            _http(500), _http(500), _Response(_body(country_code="DE"))]
    for address in ("81.2.1.9", "81.2.2.9", "81.2.3.9", "81.2.4.9", "81.2.5.9", ADDRESS):
        lookup.wait(address, 2)
    assert len(service.fake.requests) == 6 and lookup.remembered(ADDRESS) == "DE"


# --- the daily cap and the days' counts ----------------------------------------------------------------
def test_the_daily_cap_stops_the_questions_until_the_next_day(service, monkeypatch):
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_DAILY_MAX", 2)
    for third in ("1", "2"):
        service.fake.answers = [_Response(_body(f"81.2.{third}.0", country_code="DE"))]
        assert lookup.wait(f"81.2.{third}.9", 2) == "DE"
    assert lookup.wait(ADDRESS, 2) is None and len(service.fake.requests) == 2
    said = "today's questions (COUNTRY_LOOKUP_DAILY_MAX) are all used"
    assert any(said in line for line in _lines(service))
    _drain()
    started, before = time.monotonic(), service.opened
    assert lookup.wait(V6, 3) is None and time.monotonic() - started < 0.5      # released at once
    _drain()
    assert service.opened == before + 1                 # the refusal's count only: the day is known
    assert _counts(service) == (2, 2)
    service.clock[0] = NOW + timedelta(days=1)
    service.fake.answers = [_Response(_body(country_code="DE"))]
    assert lookup.wait(ADDRESS, 2) == "DE" and len(service.fake.requests) == 3


def test_the_cap_is_counted_across_processes(service, monkeypatch):
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_DAILY_MAX", 5)
    with service.session() as s:
        s.add(service.days(day=NOW.date(), asked=5, not_asked=0))       # another process asked 5 today
        s.commit()
    assert lookup.wait(ADDRESS, 2) is None and service.fake.requests == []
    assert _counts(service) == (5, 1)


def test_the_days_counts_add_up_from_many_sessions_at_once(service):
    day, n = date(2026, 11, 16), 12
    start = threading.Barrier(n)

    def both():
        start.wait(10)
        assert lookup._reserve(day)
        lookup._not_asked(day)
    workers = [threading.Thread(target=both) for _ in range(n)]
    for w in workers:
        w.start()
    for w in workers:
        w.join(30)
    assert _counts(service, day) == (n, n)
    assert _lines(service) == []


def test_the_cap_holds_with_many_sessions_at_once(service, monkeypatch):
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_DAILY_MAX", 5)
    day, n = date(2026, 11, 16), 12
    start, taken = threading.Barrier(n), []

    def one():
        start.wait(10)
        taken.append(lookup._reserve(day))
    workers = [threading.Thread(target=one) for _ in range(n)]
    for w in workers:
        w.start()
    for w in workers:
        w.join(30)
    assert taken.count(True) == 5 and _counts(service, day) == (5, 0)


def test_a_cap_of_none_asks_nothing(service, monkeypatch):
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_DAILY_MAX", 0)
    assert lookup.wait(ADDRESS, 2) is None and service.fake.requests == []


def test_a_database_that_cannot_count_asks_nothing(service, monkeypatch):
    def broken():
        raise lookup.SQLAlchemyError("no database")
    monkeypatch.setattr(lookup, "session", broken)
    assert lookup.wait(ADDRESS, 2) is None and service.fake.requests == []
    assert any("could not be read or written (SQLAlchemyError)" in line for line in _lines(service, "error"))


def test_a_table_that_cannot_be_read_is_said_and_no_question_goes(service, monkeypatch):
    real, calls = lookup.session, []

    def first_fails():
        calls.append(1)
        if len(calls) == 1:
            raise lookup.SQLAlchemyError("no database")
        return real()
    monkeypatch.setattr(lookup, "session", first_fails)
    assert lookup.wait(ADDRESS, 2) is None and service.fake.requests == []
    line, = _lines(service, "error")
    assert "could not be read or written (SQLAlchemyError)" in line
    assert _counts(service) == (0, 1)


# --- the state -----------------------------------------------------------------------------------------
def test_the_state_says_the_provider_the_credit_the_last_answer_and_the_counts(service):
    empty = lookup.state()
    assert (empty.provider, empty.last_answer, empty.asked_today, empty.not_asked_today,
            empty.not_asked_yesterday) == ("IPinfo Lite", None, 0, 0, 0)
    assert empty.credit == "IP address data is powered by IPinfo" and empty.credit_url == "https://ipinfo.io"
    with service.session() as s:
        s.add(service.days(day=NOW.date() - timedelta(days=1), asked=9, not_asked=4))
        s.add(service.days(day=NOW.date() - timedelta(days=2), asked=9, not_asked=7))
        s.commit()
    _put(service, "81.2.1.0/24", "FR", NOW - timedelta(days=3))
    service.clock[0] = NOW + timedelta(minutes=1)
    assert lookup.wait(ADDRESS, 2) == "DE"
    service.fake.answers = [_http(500)]
    assert lookup.wait(V6, 2) is None
    now = lookup.state()
    assert (now.last_answer, now.asked_today, now.not_asked_today, now.not_asked_yesterday) == (
        NOW + timedelta(minutes=1), 2, 1, 4)


def test_the_state_without_a_service_names_no_provider(service, monkeypatch):
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_KEY", "")
    assert lookup.state().provider is None


def test_ask_says_whether_a_question_went_out(service, monkeypatch):
    """FX16 (the silent-failure review's F3, N433): True when a question is in flight or its answer known
    now; false when none went out - refused unsent, or no service: the caller may ask again later (a
    NotAsked whose text says why - FX76)."""
    got = []
    assert lookup.ask("81.2.1.9", got.append) is True                 # sent
    _drain()
    assert lookup.ask("81.2.1.77", got.append) is True                # its answer, known now
    monkeypatch.setattr(lookup, "_open_until", NOW + lookup.BREAKER_FOR)
    said = lookup.ask("81.2.2.9", got.append)                          # the breaker: nothing sent ...
    assert not said and said == "breaker"                              # ... and why (FX76)
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_KEY", "")
    said = lookup.ask("81.2.3.9")                                      # no service
    assert not said and said == "no_service"
    _drain()
    assert len(service.fake.requests) == 1 and got == ["DE", "DE", None]
