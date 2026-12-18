"""Phase 9b, chat 65 (the two reviews' M4 = P3, its documents; the manager's call N3003 (a)): what an
organisation's nightly write does to the rest of the server, said as the code does it. docs/Administration.md
and backend/.env.example said "other writes wait" while the scores are written (on SQLite the write holds the
database's write lock - measured about 15 s for 12,000 people); the manager's own note of 15 December said
"nothing fails". Not so for a sign-in: it waits at most two_step.SIGN_IN_WAIT_MS (5 s) for the database and is
then refused, 503 "The server is busy - try again in a moment." with Retry-After 5 - nothing written (review
FX3) - as are a sign-out, a change of two-step sign-in and the other writes that may not hang behind a long
one (two_step.short_wait: the portal administrators' sign-in through /auth/verify, the Security page's
actions, the "To review" list's, a save of the sign-in countries setting, the alerts' seen mark); every other
write waits up to the engine's 30 s (db/base.py). Reading goes on (WAL). On Postgres the write's time is not
measured.

The documents' sentences are held here to those values - each read from the code - and the examples the
guide names to the routes that wait so."""
from __future__ import annotations

import inspect
import re
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import update

import app.db.base as base
from app.api import routes_auth, routes_review, routes_security, two_step
from app.api.manage import sign_in_countries
from app.db import models as m

BACKEND = Path(__file__).resolve().parents[2]
GUIDE = BACKEND.parent / "docs" / "Administration.md"
WAIT_S = two_step.SIGN_IN_WAIT_MS // 1000
OTHERS_S = base.engine_options("sqlite:///any.db")["connect_args"]["timeout"]


def _text(path: Path) -> str:
    """A document, its lines joined - its wrapping is not what is held."""
    return " ".join(path.read_text(encoding="utf-8").split())


def _comments(path: Path) -> str:
    """An .env.example, each line's leading "#" taken off and the lines joined."""
    lines = [re.sub(r"^#", "", line) for line in path.read_text(encoding="utf-8").splitlines()]
    return " ".join(" ".join(lines).split())


# --- the values, as the code has them ---------------------------------------------------------------------
def test_the_values_the_documents_give():
    assert (two_step.SIGN_IN_WAIT_MS, OTHERS_S) == (5000, 30)
    assert two_step.BUSY == "The server is busy - try again in a moment."


def test_a_write_that_may_not_hang_is_refused_as_busy_with_retry_after_5(fresh_db, monkeypatch):
    """two_step.short_wait, while another connection holds SQLite's write lock (as the nightly write does):
    its wait - made short here - runs out, and the answer is the 503 the documents give."""
    monkeypatch.setattr(two_step, "SIGN_IN_WAIT_MS", 200)
    with fresh_db.connect() as holder:
        holder.exec_driver_sql("BEGIN IMMEDIATE")
        with base.SessionLocal() as db, pytest.raises(HTTPException) as refused:
            with two_step.short_wait(db):
                db.execute(update(m.Tenant).values(name=m.Tenant.name))
        holder.exec_driver_sql("ROLLBACK")
    assert (refused.value.status_code, refused.value.detail, refused.value.headers) == \
        (503, two_step.BUSY, {"Retry-After": "5"})


def test_the_writes_the_guide_names_wait_so():
    """The guide's examples: each route waits through two_step.short_wait (routes_auth's own name for it)."""
    for route in (routes_auth.login, routes_auth.login_code, routes_auth.logout, routes_auth.totp_confirm,
                  routes_auth.verify):
        assert "with _short_wait(db):" in inspect.getsource(route), route.__name__
    assert routes_auth._short_wait is two_step.short_wait
    for route in (routes_security.end_sign_in, routes_security.forget_device, routes_security.wasnt_me,
                  routes_review.mark_reviewed, sign_in_countries.set_sign_in_countries):
        assert "with two_step.short_wait(db):" in inspect.getsource(route), route.__name__


# --- the documents ----------------------------------------------------------------------------------------
def test_the_guide_says_what_waits_and_what_is_refused():
    guide = _text(GUIDE)
    dates = guide[guide.index("### The Overview's dates"):guide.index("## Two-step sign-in")]
    assert ("On SQLite an organisation's new scores are written under the database's write lock "
            "(measured: about 15 s for 12,000 people; on Postgres the time is not measured). Reading goes on "
            "meanwhile, but a sign-in - the console's, or a portal administrator's through PhishAwareness -, "
            "a sign-out, a change of two-step sign-in and the other writes that may not hang behind a long "
            "one (among them the Security page's actions, the \"To review\" list's and a save of the sign-in "
            f"countries setting) wait at most {WAIT_S} s for it and are then refused with "
            f"\"{two_step.BUSY}\" (a 503 with Retry-After 5 s; nothing is changed, and a try after the write "
            f"goes through); other writes wait up to {OTHERS_S} s. So choose a quiet hour.") in dates
    assert "other writes wait while" not in dates


def test_the_backend_env_example_says_it():
    example = _comments(BACKEND / ".env.example")
    assert ("On SQLite an organisation's scores are written under the write lock (about 15 s for 12,000 "
            "people; Postgres not measured): meanwhile reading goes on, but a sign-in, a sign-out or a "
            f"two-step change waits at most {WAIT_S} s and is then refused as busy (a 503 with Retry-After "
            f"5 s - try again), and other writes wait up to {OTHERS_S} s - pick a quiet hour.") in example
    assert "other writes wait while" not in example
