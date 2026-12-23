"""Phase 9c, stage 5 - the final review's AI-1 (D/c72_stage5_findings.md; PLAN_PHASE9C_BUILD.md 5.4's bound,
5.5's settle; SR-08, SR-09, N3107, N3128, N3370; design calls N3685, N3686): NOTHING OF A CALL LEAVES THIS
PC AFTER ITS CALLER HAS GIVEN UP, whatever Anthropic's Retry-After says.

The SDK's one retry sleeps as long as Retry-After asks - minutes, hours - in the call's worker. A wait
longer than what was left of the call's 150 s was slept past the deadline: the person was told "did not
answer in time" of an answer that had come at once, the retry then left with the old key - removed
meanwhile, the organisation unticked - and the worker and the run's slot were held until then.

* The wait before the retry is bounded: a retry is run only when the wait Anthropic asks for AND a whole
  attempt (its connect and its answer, client.RETRY_ROOM_S) fit in what is left of the call; else no retry,
  and the person is told at once what Anthropic answered - the rate limit, the spend limit, overloaded -,
  its wait kept with the failure (`retry_after`) and said in the log. Every form of the header the SDK
  reads: retry-after-ms, seconds, a date. `x-should-retry: true` does not lengthen it; a wait that fits is
  waited, and the call sent again once.
* No attempt of a call whose caller is gone - past its deadline, or gone some other way - is sent: not when
  it begins, and not when its connection was still being made at the deadline. The worker then ends by
  itself.
* The settle keeps what the attempts really made may have cost: an error Anthropic answered (a 5xx, a 529)
  one attempt's worst case for each attempt made; a call with no answer the whole, as before (N3107).

The waits here are real and short (the deadline and the room for an attempt are the test's own), or - where
a long one or the real 150 s are asked - told to a stand-in for the SDK's sleep, which returns at once
(`slept`). Every client is built on the tests' mock HTTP client (K2's guard); every key is a made-up value
of the right form built in the test.
"""
from __future__ import annotations

import math
import threading
import time
import types
from email.utils import formatdate

import anthropic
import httpcore2
import httpx2
import pytest

from app.ai import breaker, caps, claude, client, errors
from app.tests import test_ai_caps as k6
from app.tests.ai_provider_cases import made_up_key
from app.tests.test_ai_caps import (
    BOUND,
    MEASURED,
    Mock,
    _test_call_worst,
    a_test_call,
    all_free,
    built,
    by_hand,
    day_row,
    eventually,
    failure,
    message,
    set_provider,
    write,
)

claude_on, clock, heard, own_key, run = k6.claude_on, k6.clock, k6.heard, k6.own_key, k6.run   # fixtures

ASK = {"model": "claude-opus-5-5", "max_tokens": 16, "messages": [{"role": "user", "content": "Say OK."}]}
SPEND = "enforced_spend_limit_reached"


def limited(headers: dict, *, status: int = 429, type_: str = "rate_limit_error",
            code: str | None = None) -> httpx2.Response:
    error = {"type": type_, "message": "x"}
    if code:
        error["details"] = {"error_code": code}
    return httpx2.Response(status, json={"type": "error", "error": error}, headers=headers)


def a_call(mock: Mock, **options) -> claude.Called:
    """One call as caps.guarded permits it (the client's own part, with no database)."""
    with claude.permitted(max_tokens=16, fallback=False, size=claude.request_bytes(ASK)):
        return claude.call(made_up_key(), ASK, http_client=mock.http, **options)


@pytest.fixture
def slept(monkeypatch):
    """The SDK's sleep before its retry, told and not slept: the seconds of each, in order."""
    waits: list[float] = []
    monkeypatch.setattr(anthropic._base_client, "time",
                        types.SimpleNamespace(sleep=waits.append, time=time.time, monotonic=time.monotonic))
    return waits


def in_seconds(seconds: float) -> dict:
    return {"retry-after": str(seconds)}


def in_ms(seconds: float) -> dict:
    return {"retry-after-ms": str(seconds * 1000)}


def as_a_date(seconds: float) -> dict:
    return {"retry-after": formatdate(time.time() + seconds, usegmt=True)}


FORMS = pytest.mark.parametrize("form", [in_seconds, in_ms, as_a_date], ids=["seconds", "ms", "date"])


# --- the wait before the retry ------------------------------------------------------------------------------
def test_the_room_a_retry_needs_is_a_whole_attempts_time():
    assert client.RETRY_ROOM_S == client.CONNECT_S + client.TIMEOUT_S == 65.0


@FORMS
@pytest.mark.parametrize(("answer", "kind"), [
    (dict(code=SPEND), errors.SPEND_LIMIT),
    ({}, errors.RATE_LIMITED),
    (dict(status=529, type_="overloaded_error"), errors.OVERLOADED),
    (dict(status=503, type_="api_error"), errors.SERVER),
], ids=["spend limit", "rate limit", "overloaded", "5xx"])
def test_a_wait_the_call_cannot_hold_is_not_waited_and_the_answer_is_told(
    slept, form, answer, kind, monkeypatch
):
    if form is as_a_date:
        monkeypatch.setattr(time, "time", lambda: 1_800_000_000)
    ended = threading.Event()
    mock = Mock(limited(form(3600), **answer), message())
    with pytest.raises(errors.AIError) as failed:
        a_call(mock, on_end=ended.set)                               # the real 150 s: answered at once
    assert (failed.value.kind, failed.value.retries_taken) == (kind, 0)
    assert failed.value.retry_after == 3600
    assert (len(mock.requests), slept) == (1, [])
    assert ended.wait(BOUND)                                         # the worker ended with it


@pytest.mark.parametrize("seconds", [30, 84])
def test_a_wait_that_leaves_a_whole_attempts_time_is_waited_and_the_call_sent_once_more(slept, seconds):
    mock = Mock(limited(in_seconds(seconds)), message())
    assert a_call(mock).retries_taken == 1
    assert (len(mock.requests), slept) == (2, [seconds])


@pytest.mark.parametrize("seconds", [85.5, 100, 149, 170])           # 150 s less the 65 s of an attempt: 85 s
def test_a_wait_that_would_leave_the_retry_cut_off_by_the_deadline_is_not_waited(slept, seconds):
    mock = Mock(limited(in_seconds(seconds)), message())
    with pytest.raises(errors.AIError) as failed:
        a_call(mock)
    assert (failed.value.kind, len(mock.requests), slept) == (errors.RATE_LIMITED, 1, [])
    assert failed.value.retry_after == math.ceil(seconds)


def test_what_is_left_counts_from_the_calls_start_not_from_the_answer(slept, monkeypatch):
    """An answer that took 0.4 s of a 1 s call leaves 0.6: a wait of 0.5 with an attempt's 0.3 does not fit,
    though it would have at the start."""
    monkeypatch.setattr(client, "RETRY_ROOM_S", 0.3)
    mock = Mock(limited(in_seconds(0.5)), message(), during=lambda: time.sleep(0.4))
    with pytest.raises(errors.AIError) as failed:
        a_call(mock, deadline_s=1.0)
    assert (failed.value.kind, len(mock.requests), slept) == (errors.RATE_LIMITED, 1, [])


@pytest.mark.parametrize("value", ["inf", "1e400", "Fri, 31 Dec 9999 23:59:59 GMT",
                                   "Fri, 31 Dec 99999 23:59:59 GMT"])
def test_a_wait_with_no_end_is_not_waited(slept, value):
    mock = Mock(limited({"retry-after": value}), message())
    with pytest.raises(errors.AIError) as failed:
        a_call(mock)
    assert (failed.value.kind, len(mock.requests), slept) == (errors.RATE_LIMITED, 1, [])


@pytest.mark.parametrize("headers", [{}, {"retry-after": "soon"}, {"retry-after": "0"},
                                     {"retry-after": "-5"}, {"retry-after": "nan"},
                                     {"retry-after": "Mon, 01 Jan 2024 00:00:00 GMT"}],
                         ids=["none", "no time", "nought", "negative", "nan", "a date gone by"])
def test_no_wait_asked_for_leaves_the_sdks_own_short_one(slept, headers):
    mock = Mock(limited(headers), message())
    assert a_call(mock).retries_taken == 1
    assert len(mock.requests) == 2 and len(slept) == 1 and 0.3 < slept[0] <= 0.5
    with pytest.raises(errors.AIError) as failed:
        a_call(Mock(limited(headers)))
    assert failed.value.retry_after is None


def test_x_should_retry_true_never_lengthens_the_call(slept):
    mock = Mock(limited({"retry-after": "3600", "x-should-retry": "true"}), message())
    with pytest.raises(errors.AIError) as failed:
        a_call(mock)
    assert (failed.value.kind, len(mock.requests), slept) == (errors.RATE_LIMITED, 1, [])


@pytest.mark.parametrize(("said", "status", "sent"), [("true", 400, 2), ("false", 529, 1)])
def test_x_should_retry_is_obeyed_where_the_wait_fits(slept, said, status, sent):
    mock = Mock(limited({"retry-after": "2", "x-should-retry": said}, status=status))
    with pytest.raises(errors.AIError):
        a_call(mock)
    assert len(mock.requests) == sent and len(slept) == sent - 1


@FORMS
def test_the_wait_is_read_as_the_sdk_reads_it(form):
    """`asked_wait` says what the pinned SDK will sleep - its own reading, for every form of the header."""
    with claude.permitted(max_tokens=16, fallback=False, size=claude.request_bytes(ASK)):
        permit = claude._claim(ASK)
    with client.built(made_up_key(), Mock().http, permit=permit) as sdk:
        for headers in (form(40), form(0.25), {**in_ms(3), **in_seconds(9)},
                        {"retry-after-ms": "x", **form(7)}):
            headers = httpx2.Headers(headers)
            read = sdk._parse_retry_after_header(headers)
            asked = errors.asked_wait(headers)
            assert asked == pytest.approx(read, abs=0.2) if read > 0 else asked is None


def test_a_wait_that_fits_is_really_waited(monkeypatch):
    monkeypatch.setattr(client, "RETRY_ROOM_S", 1.0)
    at: list[float] = []
    mock = Mock(limited(in_ms(0.4)), message(), during=lambda: at.append(time.monotonic()))
    assert a_call(mock, deadline_s=BOUND).retries_taken == 1
    assert len(at) == 2 and 0.35 <= at[1] - at[0] < BOUND


def test_the_wait_asked_for_is_said_in_the_log(slept, heard):
    with pytest.raises(errors.AIError):
        a_call(Mock(limited(in_seconds(3600), code=SPEND)))
    (line,) = [r.getMessage() for r in heard.records if r.name == errors.log.name]
    assert "asks to wait 3600 s" in line and "spend limit" in line


# --- no attempt after the caller gave up --------------------------------------------------------------------
def test_a_retry_whose_wait_ends_after_the_deadline_is_never_sent(monkeypatch):
    """Whatever let the wait begin (no room asked for here): at its end the caller is gone."""
    monkeypatch.setattr(client, "RETRY_ROOM_S", -BOUND)
    ended = threading.Event()
    mock = Mock(limited(in_seconds(0.9)), message())
    with pytest.raises(errors.AIError) as failed:
        a_call(mock, deadline_s=0.3, on_end=ended.set)
    assert failed.value.kind == errors.TIMEOUT and not ended.is_set()
    assert ended.wait(BOUND)                                         # the worker ends by itself ...
    assert len(mock.requests) == 1                                   # ... with nothing more sent


def test_an_attempt_that_fails_after_the_deadline_is_not_tried_again():
    """The SDK's retry of a dropped connection: no answer, so no wait asked for - half a second of its own."""
    release, ended = threading.Event(), threading.Event()

    def dropped(request):
        release.wait(BOUND)
        raise httpx2.ReadError("dropped", request=request)
    mock = Mock(dropped, message())
    with pytest.raises(errors.AIError) as failed:
        a_call(mock, deadline_s=0.3, on_end=ended.set)
    assert failed.value.kind == errors.TIMEOUT
    release.set()
    assert ended.wait(BOUND) and len(mock.requests) == 1


def test_a_caller_gone_before_its_deadline_is_sent_nothing_more_either(monkeypatch):
    """Gone some other way (the server stopping): the worker finds it gone at its next attempt."""
    works = []

    def interrupted(work, *, deadline_s, on_end=None):
        works.append(work)
        raise KeyboardInterrupt
    monkeypatch.setattr(claude, "within_deadline", interrupted)
    mock = Mock()
    with pytest.raises(KeyboardInterrupt):
        a_call(mock)
    with pytest.raises(errors.AIError) as refused:                   # the worker's side of it, after
        works[0]()
    assert refused.value.kind == errors.TIMEOUT and mock.requests == []


class Wire(httpcore2.NetworkBackend):
    """The network under httpcore2's own connection, held while it connects: what is written to it is kept."""

    def __init__(self, connecting: threading.Event):
        self.connecting = connecting
        self.written: list[bytes] = []

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        self.connecting.wait(BOUND)
        answer = b'{"type": "error"}'
        stream = httpcore2.MockStream([b"HTTP/1.1 401 Unauthorized\r\ncontent-type: application/json\r\n"
                                       b"content-length: %d\r\n\r\n" % len(answer), answer])
        stream.write = lambda data, timeout=None: self.written.append(data)
        return stream


@pytest.mark.parametrize("late", [True, False], ids=["connected after the deadline", "in time"])
def test_a_request_whose_connection_is_made_after_the_deadline_never_leaves(late):
    """An attempt begun in time, its connection (or its name lookup, which no timeout bounds) still being made
    at the deadline: httpcore2 - the transport the SDK's client sends through - writes nothing of it."""
    connecting, ended = threading.Event(), threading.Event()
    wire = Wire(connecting)

    def through_httpcore2(request):
        with httpcore2.ConnectionPool(network_backend=wire) as pool:
            answer = pool.request(request.method, str(request.url), headers=request.headers.raw,
                                  content=request.content, extensions=request.extensions)
            return httpx2.Response(answer.status, headers=answer.headers, content=answer.content)
    mock = Mock(through_httpcore2)
    if not late:
        connecting.set()
    with pytest.raises(errors.AIError) as failed:
        a_call(mock, deadline_s=0.3 if late else BOUND, on_end=ended.set)
    connecting.set()
    assert ended.wait(BOUND) and len(mock.requests) == 1
    if late:
        assert (failed.value.kind, wire.written) == (errors.TIMEOUT, [])
    else:                                                            # the same wire carries a call in time
        assert failed.value.kind == errors.AUTHENTICATION
        assert b"Bearer sk-ant-" in b"".join(wire.written) and b"Say OK." in b"".join(wire.written)


# --- through the caps: what is told, kept and free ----------------------------------------------------------
def test_a_long_wait_is_told_as_the_spend_limit_nothing_kept_and_the_run_free_at_once(run):
    """The finding's own case, with the deadline at 1 s and a wait of 3: told at once, never "in time"."""
    mock = Mock(limited(in_seconds(3), code=SPEND), message())
    started = time.monotonic()
    outcome = write(run, mock, deadline_s=1.0).outcome
    assert (outcome.error_kind, outcome.retries_taken) == (errors.SPEND_LIMIT, 0)
    assert outcome.error.retry_after == 3
    assert time.monotonic() - started < 1.0
    assert day_row() == (1, 0, 0) and all_free(run)                  # a 429 not retried keeps nothing
    replaced = made_up_key()
    set_provider(api_key=replaced)                                   # the key replaced: the next call's
    assert len(mock.requests) == 1
    second = Mock()
    assert write(run, second).outcome.status == "ready"              # the run is drafted again at once
    assert second.requests[0].headers["authorization"] == f"Bearer {replaced}"
    time.sleep(0.5)
    assert len(mock.requests) == 1


@pytest.mark.parametrize(("answer", "attempts"), [
    (limited(in_seconds(3600), status=529, type_="overloaded_error"), 1),
    (limited(in_seconds(3600), status=500, type_="api_error"), 1),
    (failure(529, "overloaded_error", retry=False), 1),              # the API's own "do not try again"
    (failure(529, "overloaded_error"), 2),                           # the SDK's retry ran
], ids=["529, a long wait", "500, a long wait", "529, no retry asked", "529 twice"])
def test_an_error_anthropic_answered_keeps_a_worst_case_for_each_attempt_made(run, slept, answer, attempts):
    mock = Mock(answer)
    stored = write(run, mock)
    assert len(mock.requests) == attempts and stored.outcome.error.keeps_reservation
    assert day_row() == (1, attempts * by_hand(built(run).size)[0], 0)
    assert eventually(lambda: all_free(run))


def test_a_test_call_told_to_wait_long_keeps_its_one_attempts_worst_case(run, slept):
    with pytest.raises(errors.AIError) as failed:
        a_test_call(Mock(limited(in_seconds(3600), status=529, type_="overloaded_error")))
    assert failed.value.kind == errors.OVERLOADED and day_row() == (1, _test_call_worst()[0], 0)


def test_a_wait_that_fits_is_settled_as_a_retry_is(run, monkeypatch):
    monkeypatch.setattr(client, "RETRY_ROOM_S", 1.0)
    stored = write(run, Mock(limited(in_ms(0.2)), message()), deadline_s=BOUND)
    assert (stored.outcome.status, stored.outcome.retries_taken) == ("ready", 1)
    assert day_row() == (1, MEASURED + by_hand(built(run).size)[0], 0)


def test_past_its_deadline_a_waiting_call_frees_its_slots_and_sends_nothing_more(run, monkeypatch):
    monkeypatch.setattr(client, "RETRY_ROOM_S", -BOUND)              # the wait let begin, as the SDK did
    mock = Mock(limited(in_seconds(0.9)), message())
    stored = write(run, mock, deadline_s=0.3)
    assert stored.outcome.error_kind == errors.TIMEOUT
    assert day_row() == (1, by_hand(built(run).size)[1], 0)          # no answer in time: the whole (N3107)
    set_provider(api_key=None)                                       # the super administrator removes the key
    assert eventually(lambda: all_free(run))
    assert len(mock.requests) == 1                                   # the removed key was not used again


def test_long_waits_count_in_the_breaker_as_the_failures_they_are(run, slept):
    for _ in range(3):
        write(run, Mock(limited(in_seconds(3600))))
    with pytest.raises(caps.Refused) as refused:
        write(run, Mock())
    assert refused.value.kind == caps.BREAKER and breaker.seconds_left() == 300
