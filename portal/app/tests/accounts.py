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
    """The login answer ({access_token, token_type, user}) - asserts success."""
    r = client.post("/api/portal/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def employee(client, fake_pa, email: str = "alice@acme.test", **profile) -> dict:
    """make_employee() + sign_in(): what the old /auth/register answered."""
    make_employee(fake_pa, email, **profile)
    return sign_in(client, email)
