"""The client factory - the one place a Claude client is built (Phase 9c, K5 - PLAN_PHASE9C_BUILD.md 5.4; the
gate's 4.2 and 4.10 (b); SR-09, SR-16, BD-20, CP-13).

A call's client is BUILT PER CALL from the key read for that call, and closed after it (`built`, a `with`
block) - never kept across calls, so a key removed or replaced is never used again (SR-09) - and only for the
one send claude.call claimed under the caps' reservation (`permit`; N3483, K-h2: a client built anywhere else
is refused, claude.Unreserved, nothing built):

    anthropic.Anthropic(api_key=<the stored key>, base_url="https://api.anthropic.com",
                        timeout=anthropic.Timeout(60.0, connect=5.0), max_retries=1,
                        http_client=anthropic.DefaultHttpxClient(follow_redirects=False),
                        open_telemetry=False)

- The address and the key are always passed: this PC's agent sessions set ANTHROPIC_BASE_URL, which the
  SDK reads whenever no address is given; an explicit key stops it reading ANTHROPIC_API_KEY,
  ANTHROPIC_AUTH_TOKEN, a profile or the workload-identity variables. 2.x sends the key as
  `Authorization: Bearer`, one credential.
- No redirect is followed: the SDK's own HTTP client follows them by default, and a 307 or 308 would carry
  the prompt to another host (SECURITY.md). The SDK's own class keeps its timeouts and connection limits. An
  HTTP client given (the tests' mock, K2) goes through the same code: its redirects are turned off too.
- `open_telemetry=False`, the SDK's own switch, set in code - it beats the ANTHROPIC_OPEN_TELEMETRY*
  variables: no span and no trace header, whatever a later lock installs (SR-16).
- ANTHROPIC_CUSTOM_HEADERS is read by the SDK at every construction, whatever is passed, and its headers go
  above the credential (an `x-api-key`, another `Authorization`): while it is set, no call is made at all -
  the kind `environment`, before the key is read (N3303).

`key_for_call(db)`: the stored key, read by its column alone - `select(AIProvider.api_key)`, the
`_portal_token_read` pattern; the column is deferred with raiseload (SR-12) - decrypted here and nowhere else:
inside models.ai_key_read(), the one read its type, models.AIKeySecret, decrypts in (N3327, K-h3).
A CryptoError (the key saved under another ENCRYPTION_KEY, or one this server's cannot open) becomes the kind
`key_unreadable` - "cannot be read with this server's key - enter it again"; no key, `no_key`. It is read
BEFORE the caps' reservation (K6), so a call that cannot be made reserves and sends nothing (CP-13); the
caller gives its connection back before the call (K-e's no-transaction rule). Each refusal is noted (errors).

`log_configuration()`: the start line - says once per process which ANTHROPIC_* variables are set and
ignored (by name, never a value), and that ANTHROPIC_CUSTOM_HEADERS refuses every call. Said at the first key
read (N3309); main.py's lifespan, S's file, may call it at start.
"""
from __future__ import annotations

import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import errors
from app.ai.sdk import anthropic, httpx2
from app.crypto import CryptoError
from app.db import models as m
from app.logging_config import get_logger

log = get_logger(__name__)

BASE_URL = "https://api.anthropic.com"
TIMEOUT_S = 60.0               # each socket operation of an attempt
CONNECT_S = 5.0                # the connect
MAX_RETRIES = 1                # the SDK's one retry (decision 13 (1))
PREFIX = "ANTHROPIC_"
CUSTOM_HEADERS = "ANTHROPIC_CUSTOM_HEADERS"

_configuration_lock = threading.Lock()
_configuration_said = False


def log_configuration() -> None:
    """Say, once per process, which ANTHROPIC_* variables this server's environment sets - by name."""
    global _configuration_said
    with _configuration_lock:
        if _configuration_said:
            return
        _configuration_said = True
    names = sorted(name for name in os.environ if name.upper().startswith(PREFIX))
    ignored = [name for name in names if name.upper() != CUSTOM_HEADERS]
    if ignored:
        log.warning("Claude: %s %s set in this server's environment and ignored - every call goes to %s with "
                    "the key saved on the AI provider screen", ", ".join(ignored),
                    "is" if len(ignored) == 1 else "are", BASE_URL)
    if len(ignored) < len(names):
        log.warning("Claude: %s is set in this server's environment - every call to Claude is refused until "
                    "it is unset (it would add headers to each request)", CUSTOM_HEADERS)


def _environment_refuses() -> None:
    if any(name.upper() == CUSTOM_HEADERS for name in os.environ):
        raise errors.AIError(errors.ENVIRONMENT)


def key_for_call(db: Session) -> str:
    """The install's Claude key for one call, decrypted - or an AIError: the environment, no key, a key this
    server cannot read."""
    log_configuration()
    try:
        _environment_refuses()
        try:
            with m.ai_key_read():                      # the column's one decrypt (N3327)
                key = db.execute(select(m.AIProvider.api_key)
                                 .where(m.AIProvider.id == m.AI_PROVIDER_ROW)).scalar()
        except CryptoError:
            raise errors.AIError(errors.KEY_UNREADABLE) from None
        if not key:
            raise errors.AIError(errors.NO_KEY)
    except errors.AIError as refused:
        errors.note(refused)
        raise
    return key


def new_http_client() -> httpx2.Client:
    """The SDK's own HTTP client (its timeouts and connection limits), following no redirect."""
    return anthropic.DefaultHttpxClient(follow_redirects=False)


@contextmanager
def built(key: str, http_client: httpx2.Client | None = None, *,
          permit=None) -> Iterator[anthropic.Anthropic]:
    """A client for one call, closed when the block ends - only for the send claude.call claimed: `permit`,
    its claude.Permit, one client each (N3483: none, one no send claimed, one whose client is built already -
    claude.Unreserved, nothing built). `http_client`: the tests' mock (K2) - none in the product, which gets
    new_http_client()."""
    from app.ai import claude as calls  # it imports this module: read when a client is built
    calls.one_client(permit)
    _environment_refuses()
    if not key:
        raise errors.AIError(errors.NO_KEY)
    http = http_client if http_client is not None else new_http_client()
    http.follow_redirects = False
    try:
        claude = anthropic.Anthropic(api_key=key, base_url=BASE_URL,
                                     timeout=anthropic.Timeout(TIMEOUT_S, connect=CONNECT_S),
                                     max_retries=MAX_RETRIES, http_client=http, open_telemetry=False)
    except BaseException:
        http.close()
        raise
    with claude:
        yield claude
