"""
Awareness & Remediation Portal - FastAPI entrypoint.

    uvicorn app.main:app --port 8100

A separate service from PhishAwareness with its own database. It serves the
employee + admin single-page app and talks to PhishAwareness only over REST.
"""
from __future__ import annotations

import asyncio
import json
import logging
import mimetypes
import os
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import two_step, upkeep
from app.accounts import mfa, passwords, signup
from app.accounts.passwords import log_configuration as log_password_configuration
from app.accounts.passwords import preload as preload_password_list
from app.accounts.signup import wait_until_done as wait_for_sign_ups
from app.body_limit import MB, SMALL, BodyLimitMiddleware, Limit
from app.config import settings
from app.countries import refresh as country_data
from app.crypto import ensure_secrets_encrypted
from app.db import NUL, NUL_ELSEWHERE, NUL_REFUSED, NulInText, SessionLocal, _holds_nul, init_db
from app.logging_config import configure_logging
from app.mail import mailer
from app.mail.mailer import log_configuration as log_mail_configuration
from app.mail.mailer import wait_until_sent as wait_for_queued_mail
from app.middleware import RateLimitMiddleware, SecurityHeadersMiddleware, crashed
from app.routes_account import router as account_router
from app.routes_admin import _MAX_POLICY_BYTES
from app.routes_admin import router as admin_router
from app.routes_dev import router as dev_router
from app.routes_employee import router as employee_router
from app.routes_security import router as security_router
from app.security import (
    OtherAccount,
    SessionEnded,
    StepRefused,
    clear_pending_cookies,
    may_send_a_file,
)
from app.seed import ensure_seed

_STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
# The page's fonts are served as fonts on every platform: Python's own table (and the Windows registry it also
# reads) need not know .woff2 - Python 3.12's does not (Phase 8, item 3).
mimetypes.add_type("font/woff2", ".woff2")
log = logging.getLogger(__name__)


# The last automatic sync, for /health (details go to the log, not there).
_last_sync: dict = {"last_run": None, "ok": None, "synced": 0}


def _sync_once() -> dict:
    from app import remediation as rem
    db = SessionLocal()
    try:
        return rem.sync_all(db)
    finally:
        db.close()


async def run_auto_sync() -> None:
    """One automatic sync. The sync makes blocking HTTP calls to
    PhishAwareness, so it runs in a worker thread instead of stalling every
    portal request; a failure is logged and reported, never swallowed
    (audit H12)."""
    _last_sync["last_run"] = datetime.now(timezone.utc).isoformat()
    from app import remediation as rem
    try:
        out = await asyncio.to_thread(_sync_once)
    except rem.SyncBusy:
        log.info("automatic sync skipped: a sync is already running")
        return
    except Exception:
        log.exception("automatic sync failed")
        _last_sync.update(ok=False, synced=0)
        return
    # not ok when PhishAwareness could not be asked about someone, when someone
    # could not be synced (a text for them holds a NUL - N1816), or when most
    # accounts are on no roster record (the wrong organisation - review SF-3);
    # the sync itself logs how many and why (review SF-2)
    ok = not out.get("unreachable") and not out.get("not_synced") and not rem.looks_misbound(
        {"not_on_roster": out.get("not_on_roster", 0), "synced": out.get("synced", 0)})
    _last_sync.update(ok=ok, synced=out.get("synced", 0))


async def _auto_sync_loop() -> None:
    """Background escalation loop (enabled only when AUTO_SYNC_SECONDS > 0)."""
    while True:
        await asyncio.sleep(max(30, settings.AUTO_SYNC_SECONDS))
        await run_auto_sync()


def log_key_configuration() -> None:
    """In development the published keys are allowed, and one that is no key
    at all is not refused - both said loudly at every start, naming the
    settings (never their values)."""
    problems = settings.key_problems()
    if problems:
        malformed = settings.malformed_keys()
        named = " ".join(problem for problem in problems if problem not in malformed)
        risks = [risk for risk, by in (
            ("anyone who can reach the portal can forge an admin sign-in", "PORTAL_SECRET_KEY"),
            ("the secrets in a copied database can be read", "PORTAL_ENCRYPTION_")) if by in named]
        risks += ["no secret can be read or saved"] if malformed else []
        log.warning("%s: %s. Allowed only because PORTAL_ENV is development - any other value "
                    "refuses to start. Give this install its own keys: run "
                    "backend/scripts/make_local_secrets.py (Start-PhishAwareness.bat runs it).",
                    "; ".join(problems), " and ".join(risks))


def log_sync_configuration() -> None:
    """One line, at every start, when the background sync is off: nothing else tells the portal that
    somebody left (N3855). It says it and changes nothing - a 0 copied from an old example file and one that
    is meant look the same."""
    seconds = settings.AUTO_SYNC_SECONDS
    if not seconds or seconds < 0:
        log.warning("The background sync is OFF (PORTAL_AUTO_SYNC_SECONDS=%s, in portal/.env or the "
                    "environment): people who left keep their portal account, and nobody gets training, an "
                    "in-person mark or a ticket after a new failure, until an administrator presses "
                    "\"Run sync & escalation now\". 300 is the usual value.", seconds)


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    log_key_configuration()   # published or malformed keys: refused outside development (below), loud here
    log_mail_configuration()      # where account email goes; warns if production can't send
    log_password_configuration()  # which breach checks run; warns about a typo
    log_sync_configuration()
    # the leaked-password list (~1 s to load) off the event loop, so the
    # first employee who sets a password does not wait for it
    threading.Thread(target=preload_password_list, name="password-list", daemon=True).start()
    init_db()
    db = SessionLocal()
    try:
        ensure_seed(db)
        ensure_secrets_encrypted(db)
    finally:
        db.close()
    task = None
    if settings.AUTO_SYNC_SECONDS and settings.AUTO_SYNC_SECONDS > 0:
        task = asyncio.create_task(_auto_sync_loop())
    # the saved country table into use before requests are served (N236);
    # a missing or broken one never stops the start
    country_data.at_start()
    # the upkeep job (Phase 7a: delayed sign-in emails, the administrators'
    # alerts, the 90-day cleanup) - once the database is ready, in its own thread
    upkeep.start()
    yield
    if task:
        task.cancel()
    # before the mail wait below: what its last run queued is waited for too
    await asyncio.to_thread(upkeep.stop)
    # the sign-up worker and the mail sender are daemon threads: a restart
    # must not drop sign-ups or activation / reset emails still queued
    # - and a wait that runs out says what it left behind (review SF-6)
    if not await asyncio.to_thread(wait_for_sign_ups, 25):
        log.error("shutdown: sign-up requests not handled after 25 s - %d dropped "
                  "(the people can ask again)", signup.pending())
    if not await asyncio.to_thread(wait_for_queued_mail, 25):
        log.error("shutdown: account emails not handled after 25 s - %d dropped "
                  "(their links stay valid; the people can ask again)", mailer.pending())


# Fail fast: outside development (any PORTAL_ENV - or ENV - not on its
# allow-list, staging and typos too, not only production) never start on a
# key published with PhishAwareness, a short PORTAL_SECRET_KEY (audit N8) or an
# encryption key that is none (N3754). The values are never shown.
if not settings.is_development() and settings.key_problems():
    raise RuntimeError(
        f"{'PORTAL_ENV' if os.getenv('PORTAL_ENV') is not None else 'ENV'}="
        f"{(settings.ENV or '').strip()!r} is not development, and "
        + "; ".join(settings.key_problems())
        + ". Give this install its own keys: run backend/scripts/make_local_secrets.py, or set "
        "PORTAL_SECRET_KEY and PORTAL_ENCRYPTION_KEY in portal/.env or the environment "
        "(see .env.example).")

_docs = None if settings.is_production() else "/docs"
_redoc = None if settings.is_production() else "/redoc"
_openapi = None if settings.is_production() else "/openapi.json"
app = FastAPI(title=settings.APP_NAME, version=settings.VERSION, lifespan=lifespan,
              docs_url=_docs, redoc_url=_redoc, openapi_url=_openapi)

@app.exception_handler(RequestValidationError)
async def _validation_error(request, exc):
    """FastAPI's 422 echoes the refused value (`input`, `ctx`) - a password,
    an address. Drop them, as the backend does (its review a5eeb0e)."""
    errors = [{k: v for k, v in e.items() if k not in ("input", "ctx")} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": jsonable_encoder(errors)})


def brought_nul(request) -> bool:
    """Did the request itself bring the NUL its text met at the database
    (Phase 8, N1816, review C56b-3)? Yes when its path or its query holds one,
    or a JSON body the application read - its values and keys, parsed again;
    yes too when it brought a body the application read another way - a form,
    a file -, which cannot be looked at here and so counts as the request's.
    Only a request seen whole, with no NUL in it, met a text it did not bring.
    Its cookies are not read: every cookie a query uses is checked against its
    pattern first (sessions.find, devices.well_formed), so none reaches the
    database. As the backend's."""
    if NUL in request.scope["path"] or _holds_nul(request.query_params.multi_items()):
        return True
    body = getattr(request, "_body", None)      # what request.body() read: FastAPI's way for JSON
    if body is not None:
        try:
            return _holds_nul(json.loads(body))
        except ValueError:
            return NUL.encode() in body
    return (request.headers.get("content-length", "0") != "0"
            or "chunked" in request.headers.get("transfer-encoding", "").lower())


@app.exception_handler(NulInText)
async def _nul_in_text(request, exc: NulInText):
    """A text bound for the database held a NUL character (app/db.py). The
    request brought it: it is refused as a malformed value is - 422, one
    sentence, never the value - on every engine (Phase 8, review S56-2, N1806).
    It did not - a text kept from before this guard, or one PhishAwareness sent
    while the request ran: 500 with a sentence of its own, never "remove it",
    and the log names the request and where the NUL was met - never a value
    (N1816, review C56b-3). As the backend does."""
    if brought_nul(request):
        return JSONResponse(status_code=422, content={"detail": NUL_REFUSED})
    log.error("%s %s met a NUL character (0x00) in a text the request did not bring: %s",
              request.method, request.url.path, exc.where)
    return JSONResponse(status_code=500, content={"detail": NUL_ELSEWHERE})


@app.exception_handler(SessionEnded)
async def _session_ended(request, exc: SessionEnded):
    """Why a session ended, in the body: {"detail", "code"[, "where"]}."""
    body = {"detail": exc.detail, "code": exc.code}
    if exc.where:
        body["where"] = exc.where
    return JSONResponse(status_code=exc.status_code, content=body, headers=exc.headers)


@app.exception_handler(StepRefused)
async def _step_refused(request, exc: StepRefused):
    """A second step's refusal (6c): {"detail", "code"} and what the page
    needs (tries_left, until); a sign-in that is over takes its cookies with
    it - those the request presented."""
    response = JSONResponse(status_code=exc.status_code,
                            content={"detail": exc.detail, "code": exc.code, **exc.more},
                            headers=exc.headers)
    if exc.forget:
        clear_pending_cookies(request, response)
    return response


@app.exception_handler(mfa.Unreadable)
async def _two_step_unreadable(request, exc: mfa.Unreadable):
    """A code was typed, and the account's authenticator key cannot be read
    here (N3760): wherever a code is asked for, the step's refusal with the
    way back - never a 500. Nothing was checked, counted or ended."""
    return await _step_refused(request, two_step.unreadable(exc))


@app.exception_handler(OtherAccount)
async def _other_account(request, exc: OtherAccount):
    return JSONResponse(status_code=exc.status_code,
                        content={"detail": exc.detail, "code": "other_account"})


# How large a request may be (app/body_limit.py): 1 MB, but for a policy's file - the route's own limit and
# 1 MB for the lines round it, and only from an administrator who is signed in. The route says the same words.
_POLICY_UPLOAD = "/api/portal/admin/policies/upload"


def _body_limit(scope) -> Limit:
    if scope["method"] == "POST" and scope["path"] == _POLICY_UPLOAD:
        return Limit(_MAX_POLICY_BYTES + MB, f"file too large (max {_MAX_POLICY_BYTES // MB} MB)",
                     may_send_a_file)
    return SMALL


# Middleware order: Starlette makes the LAST one added the OUTERMOST. So a request passes the security
# headers -> CORS -> the rate limit -> the body limit -> the app, and every answer - the limiter's 429
# and the answers CORS makes itself included - gets the security headers on its way out (Phase 8, RS4: the
# limiter and CORS were outside them; the backend's order since its review FA-L6). Preflights never reach
# the limiter.
app.add_middleware(BodyLimitMiddleware, limit_of=_body_limit)      # innermost: a refused body is still a try
app.add_middleware(RateLimitMiddleware)
app.add_middleware(
    CORSMiddleware, allow_origins=settings.cors_list(),
    allow_methods=["*"], allow_headers=["*"],
)
app.add_middleware(SecurityHeadersMiddleware)
# ... and on a crash's 500, which Starlette makes outside every middleware: the same list, with no-store;
# the exception still goes on to the server's log (Phase 8, N1006).
app.add_exception_handler(Exception, crashed)


@app.get("/health")
def health():
    # password_check: "unavailable" = the bundled list cannot be used (no password
    # can be set - the log says why); "loading" only just after a start
    # mail: "unconfigured" = no activation or reset email can be sent (review SF-4)
    check, mail = passwords.status(), mailer.status()
    out = {"status": "degraded" if check == "unavailable" or mail == "unconfigured" else "ok",
           "service": settings.APP_NAME, "version": settings.VERSION, "password_check": check,
           "mail": mail}
    if settings.AUTO_SYNC_SECONDS > 0 or _last_sync["last_run"]:
        # time and outcome only - no counts on a public endpoint
        out["auto_sync"] = {"last_run": _last_sync["last_run"], "ok": _last_sync["ok"]}
    return out


app.include_router(account_router)
app.include_router(employee_router)
app.include_router(security_router)
app.include_router(admin_router)
app.include_router(dev_router)  # dev outbox viewer: 404 outside development / off this machine

# Serve the single-page app last so the API routes above take precedence.
if os.path.isdir(_STATIC_DIR):
    @app.get("/")
    def _index():
        idx = os.path.join(_STATIC_DIR, "index.html")
        if os.path.isfile(idx):
            return FileResponse(idx)
        return JSONResponse({"detail": "SPA not built"}, status_code=404)

    app.mount("/", StaticFiles(directory=_STATIC_DIR, html=True), name="spa")
