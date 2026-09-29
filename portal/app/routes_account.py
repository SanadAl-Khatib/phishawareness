"""Employee account routes (Phase 5c): roster-only sign-up (audit H3).

The activation, confirmation and forgot-password routes join this module in
the next tasks.
"""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.accounts import signup

router = APIRouter(prefix="/api/portal", tags=["account"])

# The one answer to every sign-up, whoever the address belongs to (H3).
SIGNUP_ANSWER = ("If this address belongs to someone on your organisation's staff list, an "
                 "email with a link to set up your account is on its way - check your inbox. "
                 "The link works for 72 hours.")


class SignUpIn(BaseModel):
    # generous (a real address is <= 200) but bounded; anything else is
    # decided in the background, never in the answer
    email: str = Field(max_length=320)


@router.post("/auth/register", status_code=202)
def register(body: SignUpIn):
    """Roster-only sign-up: queue the address and answer at once - the same
    answer, known address or not (app/accounts/signup.py does the rest)."""
    signup.request(body.email)
    return {"message": SIGNUP_ANSWER}
