"""
Which of the operator's server-wide integration settings a tenant may use
(audit C4, finding N3).

Server-wide env connections (GoPhish, Entra, LDAP) belong to the operator.
They are only for the one tenant of a single-tenant install - with several,
every tenant without its own would share the operator's account, and with
it the campaigns or directory behind it. A tenant's own settings are all or
nothing: none is ever completed from the server's, which sent the
operator's password or key to wherever the tenant pointed its own URL.
"""
from __future__ import annotations

from typing import NamedTuple

from sqlalchemy import select, update
from sqlalchemy.orm import object_session

from app.config import settings
from app.crypto import CryptoError
from app.db import models as m


def shared_refused(what: str) -> str:
    return (f"This installation hosts more than one organisation, so the server-wide "
            f"{what} connection is switched off. Enter your own under Integration -> {what}.")


def is_only_tenant(tenant) -> bool:
    """True when this tenant is the one and only tenant row of the install."""
    tid = getattr(tenant, "id", None)
    db = object_session(tenant) if isinstance(tenant, m.Tenant) else None
    if db is not None:
        return [r.id for r in db.query(m.Tenant.id).limit(2)] == [tid]
    from app.db.base import SessionLocal
    with SessionLocal() as s:
        return [r.id for r in s.query(m.Tenant.id).limit(2)] == [tid]


def shared_credential_allowed(tenant) -> bool:
    """May this tenant be authenticated by the server-wide GoPhish webhook
    secret / beacon token? Those authenticate every tenant without its own,
    so in production only on a single-tenant install - with several, one
    organisation's GoPhish or landing page could post into another's
    (audit M14)."""
    return not settings.is_production() or is_only_tenant(tenant)


def unreadable_secret(what: str) -> str:
    """What a connection says whose saved secret (`what`) this server cannot
    decrypt - an ENCRYPTION_KEY it no longer has -, as the AI provider's key
    does (ai/errors.KEY_UNREADABLE): a sentence, never a CryptoError's 500
    (N3751)."""
    return f"The saved {what} cannot be read with this server's key - enter it again."


class Connection(NamedTuple):
    values: dict
    source: str | None              # "tenant", "server" or None (no usable connection)
    problem: str | None
    unreadable: bool = False        # its own, with a secret this server cannot read: not "none set"


def own_or_server(tenant, fields, what: str) -> Connection:
    """The connection made of `fields` - one (name, tenant attribute, settings
    attribute, label) per value. A secret of its own that this server cannot
    read is one it has: the server's settings are never used in its place."""
    own, unreadable = {}, None
    for n, attr, _, label in fields:
        try:
            own[n] = getattr(tenant, attr, None) or ""
        except CryptoError:
            own[n], unreadable = "", unreadable_secret(f"{what} {label}")
    if unreadable is not None:
        return Connection(own, None, unreadable, unreadable=True)
    if any(own.values()):
        missing = [label for n, _, _, label in fields if not own[n]]
        if missing:
            return Connection(own, None, f"{what} connection incomplete: set the {', '.join(missing)}")
        return Connection(own, "tenant", None)
    blank = {n: "" for n in own}
    # checked first, so a tenant of a shared install learns nothing about
    # what the operator configured
    if not is_only_tenant(tenant):
        return Connection(blank, None, shared_refused(what))
    server = {n: getattr(settings, env, "") or "" for n, _, env, _ in fields}
    if not all(server.values()):
        return Connection(blank, None, f"{what} connection is not set")
    return Connection(server, "server", None)


def lock_roster(db, tenant_id: str) -> None:
    """Take the tenant's lock before writing its roster and hold it until the
    transaction ends: every roster writer - manual add, rename or delete,
    CSV import, directory sync, GoPhish sync, the portal - takes it first,
    so one that read the roster isn't raced by another inserting the same
    address (database review), and the lock order is always tenant, then
    people (recompute locks the same row). Postgres: the tenant row FOR NO
    KEY UPDATE, which FK checks from child inserts don't wait for. SQLite
    has no row locks and a plain read takes none: a no-op write takes its
    database write lock now, so the next writer waits here.
    By the tenant's id alone, never its row (Phase 9c, F-a, N3539; N2985's
    and N3460's pattern): loading the row decrypts its six secret columns,
    and one this server cannot read (another ENCRYPTION_KEY) failed every
    writer - a person could not even be added by hand (500). No such
    tenant: nothing is locked, no error."""
    t = m.Tenant
    if db.get_bind().dialect.name == "sqlite":
        db.execute(update(t).where(t.id == tenant_id).values(name=t.name)
                   .execution_options(synchronize_session=False))
    db.execute(select(t.id).where(t.id == tenant_id).with_for_update(key_share=True))
