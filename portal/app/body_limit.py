# A deliberate copy of backend/app/api/body_limit.py - test_two_step_copy.py keeps the two the same.
"""How large a request may be, and whose file is taken (the final security review, critic-3, critic-4 and
po-auth-6; design calls N3766, N3767).

The framework reads a request's body before anything of the app runs - the sign-in check too. So anybody
could send a JSON body of any size to a page that needs no sign-in: it was read whole and parsed on the event
loop, which stopped every other request meanwhile; and a file sent to an upload address was written to the
temporary folder to its end before the 401.

BodyLimitMiddleware is plain ASGI, and reads nothing itself:
* a request that declares more than its limit (Content-Length) is refused at once: 413 and a sentence;
* the body is counted as the app takes it - so one that declares nothing (chunked), or less than it sends, is
  refused where it passes the limit, and the rest is never taken;
* an address with a larger limit takes a body only from a caller who is signed in (Limit.signed_in, asked in
  the threadpool). Anybody else's request reaches its route without a body, so the route's own check answers
  it - the same 401, 403 or 409, with the same words - and nothing was read or written.
What the server has already received past the refusal is thrown away by the server, not kept. An address
whose Limit is None keeps the rule of its own. The answers are not touched: a streamed one streams.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import NamedTuple

from fastapi import HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

MB = 1024 * 1024
_OF_A_BODY = (b"content-type", b"content-length", b"transfer-encoding")


class Limit(NamedTuple):
    """The most bytes a request's body may have, the 413's sentence, and who may send one: None - anybody."""
    most: int
    said: str
    signed_in: Callable[[Request], bool] | None = None


# any request but an upload: a form, a JSON body
SMALL = Limit(MB, "This request is too large - at most 1 MB.")


def _declared(scope) -> int:
    """The Content-Length of the request; 0 without one, or when it is no number (then the count decides)."""
    said = [value for name, value in scope["headers"] if name == b"content-length"]
    return max((int(value) for value in said if value.isdigit()), default=0)


def _no_body():
    """The `receive` of a request that brings no body."""
    left = [{"type": "http.request", "body": b"", "more_body": False}]

    async def receive():
        return left.pop() if left else {"type": "http.disconnect"}
    return receive


class BodyLimitMiddleware:
    """`limit_of`: the request's Limit, by its scope - None: that address keeps the rule of its own."""

    def __init__(self, app, limit_of: Callable[[dict], Limit | None]):
        self.app = app
        self.limit_of = limit_of

    async def __call__(self, scope, receive, send):
        limit = self.limit_of(scope) if scope["type"] == "http" else None
        if limit is None:
            await self.app(scope, receive, send)
            return
        if _declared(scope) > limit.most:
            await JSONResponse({"detail": limit.said}, status_code=413)(scope, receive, send)
            return
        if limit.signed_in is not None and not await run_in_threadpool(limit.signed_in, Request(scope)):
            headers = [(name, value) for name, value in scope["headers"] if name not in _OF_A_BODY]
            await self.app({**scope, "headers": headers}, _no_body(), send)
            return
        taken = 0

        async def counted():
            nonlocal taken
            message = await receive()
            if message["type"] == "http.request":
                taken += len(message.get("body", b""))
                if taken > limit.most:
                    raise HTTPException(413, limit.said)      # the framework answers with it as it is
            return message
        await self.app(scope, counted, send)
