"""A console account's email address, as the account routes take it (Phase
5b-1 review DB-M4, FA-M1).

* account_address(): one plain address (the mailer's strict check),
  lower-cased, at most MAX_LENGTH characters - the users.email column's size
  (the mailer allows 254; a longer address used to reach the database and
  fail there - a 500 on Postgres);
* add_account(): adds a new account and flushes it. The routes first ask
  "is this address taken?", but another request can take it in between; the
  database then refuses it (one account per address, whatever its case:
  index uq_users_email_lower) and the caller gets the same 409 as the check's.
"""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import models as m
from app.mail import mailer

MAX_LENGTH = 200
TAKEN = "That address already has an account."


def account_address(raw) -> str:
    """Raises mailer.InvalidMail for anything that cannot be an account's address."""
    email = mailer.check_address(raw).lower()
    if len(email) > MAX_LENGTH:
        raise mailer.InvalidMail(f"an address may have at most {MAX_LENGTH} characters")
    return email


def add_account(db: Session, user: m.User) -> None:
    """db.add + flush; an address taken meanwhile is a 409 (everything the
    caller had not committed goes: the failed flush has undone it, and the
    request's session closes. No rollback() here: it would give the
    connection back while two_step.short_wait has its own wait set on it)."""
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        raise HTTPException(409, TAKEN) from None
