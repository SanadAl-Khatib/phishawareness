"""The Claude guard: no real Claude client and no real request in a test, an evaluation run or CI.

Phase 9c, K2 - the gate's 4.2 (`GATE1_PHASE9C.md:680-682`) and 4.10 (b), the build plan's 5.2 (CP-04). A test,
an evaluation run or a CI job could build a real `anthropic` client and spend the credit, or send a key and a
prompt to the address ANTHROPIC_BASE_URL names (this PC's agent sessions set it, and the SDK reads it whenever
no address is passed). So the tests' conftest and the evaluation package (`eval/__init__.py`) call `install()`
before any of their code runs:

- every ANTHROPIC_* variable leaves the process's environment - the SDK reads them for a key, an address, a
  profile and its log (ANTHROPIC_LOG=debug logs each request's body, and is read at the SDK's import) - and
  AI_DRAFTS is "off";
- **building a client** is refused unless it is given the tests' mock HTTP client, `mock_http_client()`: an
  httpx2 client every transport of which is an httpx2.MockTransport. Every client class the SDK exports -
  anthropic.Anthropic, anthropic.AsyncAnthropic and the Bedrock, Vertex, Foundry, AWS and Google Cloud ones -
  is refused at its own constructor, before it looks for anything; a client class it does not export, at the
  two base classes every client is built on. `Anthropic` and `AsyncAnthropic`, the two that look for a
  credential in a profile on disk (the `ant auth login` one of whoever runs the tests), must also be given
  their key in code - `api_key=` or `auth_token=` - so that they look for none;
- **sending**: any request through httpx2's real transports (HTTPTransport, AsyncHTTPTransport) is refused,
  whatever made the client - the SDK's own, its token exchange, one swapped in after the build.

It patches httpx2, not httpx: the SDK (1.x and 2.x) sends through httpx2 only, and a patch or a mock of httpx
does not see its traffic. A refusal raises `Refused`, a BaseException - so that no `except Exception`, the
SDK's own retry loop's included, takes it for a network error - and is noted in `refusals`: the conftest fails
any test during which one was noted, also when the code under test caught it. The guard reads the names of the
ANTHROPIC_* variables, never a value, and tells a refused request by its method, scheme, host and port only.
"""
from __future__ import annotations

import contextlib
import functools
import os
from typing import NoReturn

PREFIX = "ANTHROPIC_"
KEYS_IN_CODE = ("api_key", "auth_token")
refusals: list[str] = []            # what the guard refused in this process, in order (the conftest reads it)


class Refused(BaseException):
    """The guard refused a real Claude client or a real request. A BaseException, not an Exception: the SDK's
    request loop retries after any Exception and then reports it as a connection error."""


def clear_environment() -> None:
    """No ANTHROPIC_* variable left in this process, nor in what it starts; the AI drafts off."""
    for name in [name for name in os.environ if name.upper().startswith(PREFIX)]:
        del os.environ[name]
    os.environ["AI_DRAFTS"] = "off"


def install() -> None:
    """The guard in this process: the environment cleared, then httpx2's real transports and the SDK's client
    classes wrapped. Idempotent: what is wrapped already stays as it is. Without httpx2 there is no SDK either
    (it runs on httpx2), so nothing to wrap; an SDK or an httpx2 that lacks what is wrapped fails here,
    loudly."""
    clear_environment()
    try:
        import httpx2
    except ModuleNotFoundError:
        return
    _wrap(httpx2.HTTPTransport, "handle_request", _refused_send)
    _wrap(httpx2.AsyncHTTPTransport, "handle_async_request", _refused_async_send)
    try:
        import anthropic
        from anthropic._base_client import AsyncAPIClient, BaseClient, SyncAPIClient
    except ModuleNotFoundError:
        return
    its_key = (anthropic.Anthropic, anthropic.AsyncAnthropic)
    exported = {obj for obj in vars(anthropic).values()
                if isinstance(obj, type) and issubclass(obj, BaseClient)}
    for cls in exported:
        if "__init__" in vars(cls):     # one without a constructor of its own is built by a wrapped one
            _wrap(cls, "__init__", functools.partial(_checked_build, its_key=its_key))
    for cls in (SyncAPIClient, AsyncAPIClient):
        _wrap(cls, "__init__", functools.partial(_checked_build, its_key=()))


def mock_http_client(handler, **options):
    """The tests' HTTP client for a Claude client, the one the guard lets through: the SDK's own client class
    with its own defaults (so a test sees what the code under test sets on it), on an httpx2.MockTransport
    whose `handler` answers each request - an httpx2.Request in, an httpx2.Response out. Nothing leaves the
    process."""
    import anthropic
    import httpx2

    return anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler), **options)


def mock_async_http_client(handler, **options):
    """`mock_http_client` for an async Claude client (the handler may be sync or async)."""
    import anthropic
    import httpx2

    return anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handler), **options)


@contextlib.contextmanager
def refused():
    """For the guard's own tests: the block must be refused. Its Refused is caught and its refusals are taken
    off `refusals`, so that the conftest does not fail the test for them; a block not refused fails it."""
    start = len(refusals)
    try:
        yield
    except Refused:
        del refusals[start:]
        return
    raise AssertionError("the Claude guard let it through")


def _wrap(cls, name, make) -> None:
    original = vars(cls)[name]
    if getattr(original, "_claude_guard", False):
        return
    guarded = make(original)
    guarded._claude_guard = True
    setattr(cls, name, guarded)


def _checked_build(original, its_key):
    """A client class's constructor, guarded: the HTTP client checked first, then - for a client of one of
    `its_key`'s classes exactly - its key in code; only then the SDK's own constructor."""
    @functools.wraps(original)
    def __init__(self, *args, **kwargs):
        built = type(self).__name__
        if not _sends_only_to_a_mock(kwargs.get("http_client")):
            _refuse(f"{built} built without the tests' mock HTTP client")
        if type(self) in its_key and not any(isinstance(kwargs.get(key), str) for key in KEYS_IN_CODE):
            _refuse(f"{built} built without its key in code")
        original(self, *args, **kwargs)
    return __init__


def _sends_only_to_a_mock(http_client) -> bool:
    """Every transport the HTTP client can send through is an httpx2.MockTransport: its default one and each
    mounted one, a proxy's included (a mount of None sends through the default one). An httpx2 that kept them
    elsewhere would have every client refused, never one let through."""
    import httpx2

    if not isinstance(http_client, (httpx2.Client, httpx2.AsyncClient)):
        return False
    mounts = getattr(http_client, "_mounts", None)
    if not isinstance(mounts, dict):
        return False
    transports = [getattr(http_client, "_transport", None), *(t for t in mounts.values() if t is not None)]
    return all(isinstance(transport, httpx2.MockTransport) for transport in transports)


def _refused_send(original):
    @functools.wraps(original)
    def handle_request(self, request):
        _refuse(f"{_told(request)} through httpx2's real transport")
    return handle_request


def _refused_async_send(original):
    @functools.wraps(original)
    async def handle_async_request(self, request):
        _refuse(f"{_told(request)} through httpx2's real transport")
    return handle_async_request


def _told(request) -> str:
    """A request as the guard tells it: never its path or its query, which may hold a value."""
    url = request.url
    port = "" if url.port is None else f":{url.port}"
    return f"{request.method} {url.scheme}://{url.host}{port}"


def _refuse(what: str) -> NoReturn:
    refusals.append(what)
    raise Refused(f"the Claude guard refused {what}: no real Claude client and no real request in a test, "
                  "an evaluation run or CI (Phase 9c, K2) - build the client with "
                  "http_client=claude_guard.mock_http_client(handler) and its key in code")
