"""The opener of this package's downloads - the lookup's question (lookup.py)
and the registries' file with its checksum (refresh.py) - with a deadline
that holds (Phase 7b, the early review's S3: N321; twin of the other app's
app/countries/fetch.py - the same text byte for byte).

As breach.py asks: the system's certificate authorities with the host name
checked, no redirects, proxies from the environment as usual, a timeout for
each socket operation. And the deadline of the whole request: before every
read from the socket - a proxy's answer to CONNECT, the status line, the
headers, a chunk's size, the body - the socket may wait only the time left
(and at most the timeout of one read), so a peer that sends one byte at a
time, each just inside that timeout, cannot hold a worker past the deadline:
TimeoutError then, as for any timeout. The connection and the TLS handshake
are each one operation, held to the timeout of one read.

What callers have:
- opener(): the opener (`context` and `proxies` only for the tests);
- Deadline(seconds, per_read, clock, said): the end of one request;
- Request(url, deadline, headers): a GET that carries its deadline - a plain
  urllib Request is read as the standard library reads it."""
from __future__ import annotations

import http.client
import io
import ssl
import urllib.error
import urllib.request
from functools import partial


class Deadline:
    """The end of one request: `seconds` from now by `clock` (the caller's -
    its tests may move it). A read may wait the time left, never more than
    `per_read`. `said`: how long, in the TimeoutError's words."""

    def __init__(self, seconds: float, per_read: float, clock, said: str):
        self._clock, self._per_read, self._said = clock, per_read, said
        self._at = clock() + seconds

    def left(self) -> float:
        """How long the next read may wait; TimeoutError once the deadline has
        passed."""
        left = self._at - self._clock()
        if left <= 0:
            raise TimeoutError(f"it took longer than {self._said}")
        return min(self._per_read, left)

    def check(self) -> None:
        """TimeoutError once the deadline has passed."""
        self.left()


class Request(urllib.request.Request):
    """A GET that carries its deadline to the connection."""

    def __init__(self, url: str, deadline: Deadline, headers: dict[str, str]):
        super().__init__(url, headers=headers, method="GET")
        self.deadline = deadline


class _Reader(io.RawIOBase):
    """The socket's reader under a deadline: before each read, the socket's
    timeout is set to the time left."""

    def __init__(self, raw, sock, deadline: Deadline):
        super().__init__()
        self._raw, self._sock, self._deadline = raw, sock, deadline

    def readable(self) -> bool:
        return True

    def readinto(self, buffer) -> int | None:
        self._sock.settimeout(self._deadline.left())
        return self._raw.readinto(buffer)

    def close(self) -> None:
        self._raw.close()
        super().close()


class _Response(http.client.HTTPResponse):
    """An answer read under its request's deadline."""

    def __init__(self, sock, *args, deadline: Deadline, **kwargs):
        super().__init__(sock, *args, **kwargs)
        self.fp = io.BufferedReader(_Reader(self.fp.detach(), sock, deadline))


class _Held:
    """A connection whose every answer - a proxy's to CONNECT too - is read
    under the request's deadline (no deadline: as the standard library's)."""

    def __init__(self, *args, deadline: Deadline | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        if deadline is not None:
            self.response_class = partial(_Response, deadline=deadline)


class _HTTPConnection(_Held, http.client.HTTPConnection):
    pass


class _HTTPSConnection(_Held, http.client.HTTPSConnection):
    pass


class _HTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(partial(_HTTPConnection, deadline=getattr(req, "deadline", None)), req)


class _HTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(partial(_HTTPSConnection, deadline=getattr(req, "deadline", None)), req,
                            context=self._context)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, "redirect refused", headers, fp)


def opener(*, context: ssl.SSLContext | None = None, proxies: dict[str, str] | None = None
           ) -> urllib.request.OpenerDirector:
    """The system's certificate authorities with the host name checked (or
    `context`); no redirects; proxies from the environment (or `proxies`);
    every answer read under its request's deadline."""
    return urllib.request.build_opener(
        urllib.request.ProxyHandler(proxies), NoRedirect(),
        _HTTPSHandler(context=context or ssl.create_default_context()), _HTTPHandler())
