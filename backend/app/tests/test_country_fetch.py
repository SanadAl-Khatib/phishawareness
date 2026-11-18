"""The opener of the country package's downloads, and its deadline (Phase 7b,
the early review's S3: N321). The twin of the other app's
app/tests/test_country_fetch.py - the same text byte for byte.

No test calls out: every answer comes from app/tests/drip.py's server on
loopback, which sends it a byte at a time, each byte well inside the timeout
of one read - the drip the review found holding a worker for hours. The
deadline must stop each phase of it, over plain HTTP and over TLS: the status
line and the headers, the body, a chunk's size, a proxy's answer to CONNECT."""
from __future__ import annotations

import ssl
import time
import urllib.error
import urllib.request

import pytest

from app.countries import fetch
from app.tests.drip import Drip, head, tls_pair

PER_READ, WHOLE = 0.5, 1.0
BODY = b'{"pad": "' + b"x" * 190 + b'"}'              # 200 bytes: 10 s at drip.EVERY


@pytest.fixture(scope="module")
def tls(tmp_path_factory):
    return tls_pair(tmp_path_factory.mktemp("tls"))


def _get(opener, url, *, per_read=PER_READ, request=None):
    """GET `url` under a deadline of WHOLE seconds: (the body or what was
    raised, the seconds it took)."""
    deadline = fetch.Deadline(WHOLE, per_read, time.monotonic, "a second")
    req = request or fetch.Request(url, deadline, {"User-Agent": "the tests"})
    started = time.monotonic()
    try:
        with opener.open(req, timeout=per_read) as resp:
            got = resp.read()
    except Exception as exc:          # deliberate: whatever the opener raises is the test's answer
        got = exc
    return got, time.monotonic() - started


def _timed_out(got) -> bool:
    return isinstance(got, TimeoutError) or isinstance(getattr(got, "reason", None), TimeoutError)


DRIPS = {
    "the status line and the headers": (b"", head(len(BODY), pad=150) + BODY),
    "the body": (head(len(BODY)), BODY),
    "a chunk's size": (head(chunked=True), b"0" * 150 + b"5\r\nhello\r\n0\r\n\r\n"),
}


@pytest.mark.parametrize("phase", DRIPS)
def test_a_drip_is_stopped_at_the_deadline(phase):
    at_once, dripped = DRIPS[phase]
    with Drip(at_once, dripped) as server:
        got, took = _get(fetch.opener(), server.url)
    assert _timed_out(got), repr(got)
    assert WHOLE - 0.1 < took < WHOLE + 0.6
    assert server.request.startswith(b"GET / HTTP/1.1\r\n")


def test_a_drip_over_tls_is_stopped_at_the_deadline(tls):
    server_side, client_side = tls
    with Drip(head(len(BODY)), BODY, tls=server_side) as server:
        got, took = _get(fetch.opener(context=client_side), server.url)
    assert _timed_out(got), repr(got)
    assert WHOLE - 0.1 < took < WHOLE + 0.6


def test_a_proxys_drip_before_the_tunnel_is_stopped_at_the_deadline():
    connected = b"HTTP/1.1 200 Connection established\r\nX-Pad: " + b"x" * 150 + b"\r\n\r\n"
    with Drip(b"", connected) as proxy:
        got, took = _get(fetch.opener(proxies={"https": proxy.url}), "https://country-data.test/x")
    assert _timed_out(got), repr(got)
    assert WHOLE - 0.1 < took < WHOLE + 0.6
    assert proxy.request.startswith(b"CONNECT country-data.test:443 HTTP/1.1\r\n")


def test_a_read_waits_no_longer_than_the_time_left():
    # one byte at 0.8 s, the next at 1.6 s: a read may wait 0.9 s, but only 0.2 s are left after the first
    with Drip(head(2), b"ab", every=0.8) as server:
        got, took = _get(fetch.opener(), server.url, per_read=0.9)
    assert _timed_out(got), repr(got)
    assert took < WHOLE + 0.3


@pytest.mark.parametrize("over", ["http", "tls"])
def test_an_answer_inside_the_deadline_is_read_whole(tls, over):
    server_side, client_side = tls
    with Drip(head(len(BODY)) + BODY, tls=server_side if over == "tls" else None) as server:
        got, took = _get(fetch.opener(context=client_side), server.url)
    assert got == BODY and took < WHOLE


def test_a_slow_answer_that_ends_in_time_is_read_whole():
    with Drip(head(10), b"0123456789") as server:                 # 0.5 s in all
        got, took = _get(fetch.opener(), server.url)
    assert got == b"0123456789" and took < WHOLE


def test_a_request_without_a_deadline_is_as_the_standard_librarys():
    with Drip(head(len(BODY)) + BODY) as server:
        got, _ = _get(fetch.opener(), server.url, request=urllib.request.Request(server.url))
    assert got == BODY


def test_closing_the_answer_lets_go_of_the_socket_at_once():
    with Drip(head(len(BODY)) + BODY) as server:
        deadline = fetch.Deadline(WHOLE, PER_READ, time.monotonic, "a second")
        resp = fetch.opener().open(fetch.Request(server.url, deadline, {}), timeout=PER_READ)
        reader = resp.fp.raw                                     # held here: no garbage collector closes it
        assert resp.read() == BODY
        resp.close()
    assert reader.closed and reader._raw.closed


def test_a_certificate_the_system_does_not_trust_is_refused(tls):
    server_side, _ = tls
    with Drip(head(len(BODY)) + BODY, tls=server_side) as server:
        got, _ = _get(fetch.opener(), server.url)
    assert isinstance(got, urllib.error.URLError)
    assert isinstance(got.reason, ssl.SSLCertVerificationError), repr(got)


def test_a_redirect_is_refused():
    moved = head(0, status="302 Found", more=("Location: http://127.0.0.1:9/elsewhere",))
    with Drip(moved) as server:
        got, _ = _get(fetch.opener(), server.url)
    assert isinstance(got, urllib.error.HTTPError) and got.code == 302 and got.reason == "redirect refused"


def test_the_opener_checks_the_certificate_and_refuses_redirects():
    handlers = fetch.opener().handlers
    https, = [h for h in handlers if isinstance(h, urllib.request.HTTPSHandler)]
    assert https._context.verify_mode == ssl.CERT_REQUIRED and https._context.check_hostname
    assert any(isinstance(h, fetch.NoRedirect) for h in handlers)
    assert not any(type(h) is urllib.request.HTTPRedirectHandler for h in handlers)


def test_the_deadline_says_what_passed():
    ticks = iter([0, 0.4, 1.0])
    deadline = fetch.Deadline(1, 0.5, lambda: next(ticks), "a second")
    assert deadline.left() == pytest.approx(0.5)                  # at most one read's timeout
    with pytest.raises(TimeoutError, match="it took longer than a second"):
        deadline.check()
