"""Which sign-in did it (Phase 6a-1; decision "Sessions": session id + IP +
browser on audit rows).

Every audit row written while a request is handled gets that request's
session id, IP address and User-Agent - filled in by one mapper event, so
none of the places that write audit rows had to change, and none can forget
it. A row that already says it itself is left as it is. A row written
outside any request (a script, a migration, a background thread) gets
nothing.

How: AuditContextMiddleware puts a MUTABLE holder into a context variable
for each request; get_current_user writes the session id INTO it
(note_session). FastAPI runs sync dependencies and endpoints in worker
threads, each with a COPY of the request's context - a value set there with
ContextVar.set() would never reach the endpoint, but the holder object is
shared by every copy, so what the dependency writes into it is seen.
"""
from __future__ import annotations

from contextvars import ContextVar

from sqlalchemy import event

from app.db import models as m

IP_MAX, UA_MAX = 45, 300                 # the audit_log columns' sizes

_current: ContextVar[dict | None] = ContextVar("audit_context", default=None)


def _fit(value, limit: int) -> str | None:
    return value[:limit] if isinstance(value, str) and value else None


class AuditContextMiddleware:
    """Pure ASGI (no BaseHTTPMiddleware task): a fresh holder per request."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        client = scope.get("client")
        agent = next((value.decode("latin-1") for name, value in scope.get("headers", [])
                      if name == b"user-agent"), None)
        token = _current.set({"session_id": None,
                              "ip": _fit(client[0] if client else None, IP_MAX),
                              "user_agent": _fit(agent, UA_MAX)})
        try:
            await self.app(scope, receive, send)
        finally:
            _current.reset(token)


def note_session(session_id: str) -> None:
    """The request is signed in with this session (app/api/security.py)."""
    holder = _current.get()
    if holder is not None:
        holder["session_id"] = session_id


@event.listens_for(m.AuditLog, "before_insert")
def _fill(_mapper, _connection, row: m.AuditLog) -> None:
    holder = _current.get()
    if not holder:
        return
    for name in ("session_id", "ip", "user_agent"):
        if getattr(row, name) is None:
            setattr(row, name, holder[name])
