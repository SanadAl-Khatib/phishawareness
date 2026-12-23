"""Signed-in employees for tests, without the sign-up flow (Phase 5c).

H3 changes how a portal account comes to exist (roster-only sign-up and an
activation link). Tests of training, remediation and the admin screens need a
signed-in employee, not that flow, so these helpers put the person on the fake
PhishAwareness roster, create their portal account directly (confirmed and
linked, the state activation leaves it in), start their onboarding the way
the lifecycle does, and sign in through the real login route.
"""
from __future__ import annotations

import secrets
import time
from datetime import datetime, timezone

from sqlalchemy import func

import app.db as dbm
from app import models as m
from app import remediation as rem
from app.accounts import mfa, totp
from app.security import hash_password

LOGIN = "/api/portal/auth/login"

# Passes the portal's password rules (12+ characters, not a leaked password,
# no name, organisation or product word, no repeats or runs).
PASSWORD = "Kettle-Harbor-Violet-93"


def on_roster(fake_pa, email: str, *, full_name: str = "Alice A",
              department: str = "Finance", job_title: str = "Analyst") -> dict:
    """Put `email` on the fake PhishAwareness roster (active)."""
    record = fake_pa._new(email, full_name, department, job_title)
    fake_pa.emps[email] = record
    return record


class _AuthenticatorClock:
    """What app.accounts.totp reads as the time in tests (conftest.py puts it
    in): the real time, plus one more 30-second step for every code a helper
    has made. A code works once - and tests sign the same employee in many
    times within one step. Only the authenticator's clock moves; sessions and
    the wrong-code lock keep their own. (As the backend's tests.)"""
    ahead = 0

    def __call__(self) -> float:
        return time.time() + self.ahead * totp.STEP


CLOCK = _AuthenticatorClock()


def code_for(secret: str) -> str:
    """What the authenticator app shows for `secret` - a code no earlier call
    returned (the authenticator's clock moves on one step)."""
    CLOCK.ahead += 1
    return totp.code_at(secret, totp.step_at())


def make_employee(fake_pa, email: str = "alice@acme.test", *, password: str = PASSWORD,
                  two_step: bool = True, **profile) -> str:
    """A roster person with a ready portal account and their onboarding
    assigned - with two-step sign-in set up unless `two_step` is False (then
    their first sign-in sets it up, as after an activation). Returns the
    portal user id."""
    person = on_roster(fake_pa, email, **profile)
    db = dbm.SessionLocal()
    try:
        now = datetime.now(timezone.utc)
        user = m.PortalUser(
            email=email, full_name=person["full_name"], department=person["department"],
            job_title=person["job_title"], password_hash=hash_password(password),
            status=m.STATUS_ONBOARDING, confirmed_at=now)
        db.add(user)
        db.flush()
        if two_step:
            db.add(m.PortalUserTotp(user_id=user.id, secret=totp.new_secret(), confirmed_at=now))
        rem.on_activated(db, user, person)
        db.commit()
        return user.id
    finally:
        db.close()


def secret_of(email: str) -> str | None:
    """The authenticator secret of the employee `email`, if they have one -
    read from the database, as only a test can."""
    with dbm.SessionLocal() as db:
        row = (db.query(m.PortalUserTotp).join(m.PortalUser, m.PortalUser.id == m.PortalUserTotp.user_id)
               .filter(func.lower(m.PortalUser.email) == email.strip().lower()).one_or_none())
        return row.secret if row is not None else None


def recovery_codes_for(user_id: str, n: int = 10) -> list[str]:
    """`n` new recovery codes for the employee (in place of any they had), as shown."""
    codes = ["".join(secrets.choice(mfa.ALPHABET) for _ in range(mfa.LENGTH)) for _ in range(n)]
    with dbm.SessionLocal() as db:
        db.query(m.PortalRecoveryCode).filter_by(user_id=user_id).delete()
        db.add_all(m.PortalRecoveryCode(user_id=user_id, code_hash=mfa._hash(c)) for c in codes)
        db.commit()
    return [mfa._shown(c) for c in codes]


def password_step(client, email: str, password: str = PASSWORD, **headers):
    """The sign-in's first step, through the real POST /auth/login."""
    return client.post(LOGIN, json={"email": email, "password": password}, headers=headers)


def step_headers(response) -> dict:
    """What an unfinished sign-in's next request carries: the CSRF value of
    the cookie pair the password step set (the client keeps the cookies)."""
    from app.security import PENDING_CSRF_COOKIE, cookie_name
    return {"X-CSRF-Token": response.cookies[cookie_name(PENDING_CSRF_COOKIE)]}


def sign_in(client, email: str, password: str = PASSWORD) -> dict:
    """Sign in through the real routes, both steps (6c): the password, then
    the authenticator's code - or, for an employee without one yet, setting
    two-step sign-in up. The last answer ({user, signed_in_until, ...}) plus
    "session": the token only the httpOnly session cookie carries (a test
    client can read it; use it as a Bearer token). The response also sets
    the session cookies on `client`. Asserts success."""
    from app.security import EMPLOYEE_SESSION_COOKIE, cookie_name
    r = password_step(client, email, password)
    assert r.status_code == 200, r.text
    step = step_headers(r)
    if r.json()["next"] == "set_up":
        begun = client.post("/api/portal/auth/totp/start", headers=step)
        assert begun.status_code == 200, begun.text
        r = client.post("/api/portal/auth/totp/confirm", headers=step,
                        json={"code": code_for(begun.json()["secret"].replace(" ", ""))})
    else:
        r = client.post("/api/portal/auth/login/code", headers=step,
                        json={"code": code_for(secret_of(email))})
    assert r.status_code == 200, r.text
    return {**r.json(), "session": r.cookies[cookie_name(EMPLOYEE_SESSION_COOKIE)]}


def choose_password(client, email: str, password: str = PASSWORD) -> None:
    """What the link of "Forgot password?" does: a new password, by whoever
    reads the mailbox - the way in for an account that opened again (the final
    review's po-app-2)."""
    from app.accounts import links
    with dbm.SessionLocal() as db:
        user = db.query(m.PortalUser).filter(func.lower(m.PortalUser.email) == email).one()
        token, _ = links.issue(db, email, m.LINK_RESET, user_id=user.id)
        db.commit()
    r = client.post("/api/portal/account/link/complete", json={"token": token, "password": password})
    assert r.status_code == 200, r.text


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
