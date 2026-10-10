"""Signed-in employees for tests, without the sign-up flow (Phase 5c).

H3 changes how a portal account comes to exist (roster-only sign-up and an
activation link). Tests of training, remediation and the admin screens need a
signed-in employee, not that flow, so these helpers put the person on the fake
PhishAwareness roster, create their portal account directly (confirmed and
linked, the state activation leaves it in), start their onboarding the way
the lifecycle does, and sign in through the real login route.
"""
from __future__ import annotations

from datetime import datetime, timezone

import app.db as dbm
from app import models as m
from app import remediation as rem
from app.security import hash_password

# Passes the portal's password rules (12+ characters, not a leaked password,
# no name, organisation or product word, no repeats or runs).
PASSWORD = "Kettle-Harbor-Violet-93"


def on_roster(fake_pa, email: str, *, full_name: str = "Alice A",
              department: str = "Finance", job_title: str = "Analyst") -> dict:
    """Put `email` on the fake PhishAwareness roster (active)."""
    record = fake_pa._new(email, full_name, department, job_title)
    fake_pa.emps[email] = record
    return record


def make_employee(fake_pa, email: str = "alice@acme.test", *, password: str = PASSWORD,
                  **profile) -> str:
    """A roster person with a ready portal account and their onboarding
    assigned. Returns the portal user id."""
    person = on_roster(fake_pa, email, **profile)
    db = dbm.SessionLocal()
    try:
        user = m.PortalUser(
            email=email, full_name=person["full_name"], department=person["department"],
            job_title=person["job_title"], password_hash=hash_password(password),
            status=m.STATUS_ONBOARDING, confirmed_at=datetime.now(timezone.utc))
        db.add(user)
        db.flush()
        rem.on_activated(db, user, person)
        db.commit()
        return user.id
    finally:
        db.close()


def sign_in(client, email: str, password: str = PASSWORD) -> dict:
    """The login answer ({user, signed_in_until}) plus "session": the token
    only the httpOnly session cookie carries (a test client can read it; use
    it as a Bearer token). The response also sets the session cookies on
    `client`. Asserts success."""
    from app.security import EMPLOYEE_SESSION_COOKIE, cookie_name
    r = client.post("/api/portal/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {**r.json(), "session": r.cookies[cookie_name(EMPLOYEE_SESSION_COOKIE)]}


def admin_sign_in(client, email: str = "ops@acme.test") -> dict:
    """An administrator's sign-in through the (fake) PhishAwareness - needs
    the fake_pa fixture. The answer ({admin, signed_in_until}) plus
    "session": the portal admin session's token, from its httpOnly cookie;
    the cookies are set on `client`."""
    from app.security import ADMIN_SESSION_COOKIE, cookie_name
    r = client.post("/api/portal/admin/auth/login", json={"email": email, "password": "x", "code": "123456"})
    assert r.status_code == 200, r.text
    return {**r.json(), "session": r.cookies[cookie_name(ADMIN_SESSION_COOKIE)]}


def old_portal_token(claims: dict) -> str:
    """An HS256 JWT as the portal signed them before Phase 6a-2 (12 hours,
    never revocable), signed with the portal's own key - built with the
    standard library: the portal no longer depends on PyJWT."""
    import base64
    import hashlib
    import hmac
    import json

    from app.config import settings

    def b64(raw: bytes) -> str:
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
    head = b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    body = b64(json.dumps(claims).encode())
    sig = hmac.new(settings.SECRET_KEY.encode(), f"{head}.{body}".encode(), hashlib.sha256)
    return f"{head}.{body}.{b64(sig.digest())}"


def employee(client, fake_pa, email: str = "alice@acme.test", **profile) -> dict:
    """make_employee() + sign_in(): what the old /auth/register answered."""
    make_employee(fake_pa, email, **profile)
    return sign_in(client, email)
