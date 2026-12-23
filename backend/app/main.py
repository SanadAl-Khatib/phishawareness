"""
FastAPI application entrypoint.

    uvicorn app.main:app --reload

This API ingests interaction-event metadata and serves risk analytics. It
also runs the prototype's local runs (Phase 9c): a small exercise whose email
is drafted by Claude or by a labelled simulated writer (app/ai), approved by
a manager and shown in the console's demo inbox (api/sim_runs.py), its link
opening one fixed page of ours on this computer only (api/sim_landing.py).
It sends no simulation by email - GoPhish does that - only account and
security email to its own users (app/mail). It clones no page, and it never
takes what someone types on a landing page.
"""

from __future__ import annotations

import json
import re
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

from app.accounts import mfa, passwords, upkeep
from app.accounts.passwords import log_configuration as log_password_configuration
from app.accounts.passwords import preload as preload_password_list
from app.api import two_step
from app.api.audit_context import AuditContextMiddleware
from app.api.body_limit import MB, SMALL, BodyLimitMiddleware, Limit
from app.api.manage import router as manage_router
from app.api.ratelimit import RateLimitMiddleware
from app.api.routes import router as api_router
from app.api.routes_account import router as account_router
from app.api.routes_ai_provider import router as ai_provider_router
from app.api.routes_auth import router as auth_router
from app.api.routes_dashboard import router as dashboard_router
from app.api.routes_dev import router as dev_router
from app.api.routes_explain import router as explain_router
from app.api.routes_organisations import router as organisations_router
from app.api.routes_portal import router as portal_router
from app.api.routes_review import router as review_router
from app.api.routes_security import router as security_router
from app.api.routes_setup import router as setup_router
from app.api.security import (
    OtherAccount,
    SessionEnded,
    StepRefused,
    clear_pending_cookies,
    may_send_a_file,
)
from app.api.security_headers import SecurityHeadersMiddleware, crashed
from app.api.sim_landing import router as sim_landing_router
from app.api.sim_runs import router as sim_runs_router
from app.config import settings
from app.countries import refresh as country_data
from app.db.base import NUL, NUL_ELSEWHERE, NUL_REFUSED, NulInText, _holds_nul
from app.integrations.beacon import router as beacon_router
from app.integrations.gophish_webhook import router as gophish_router
from app.logging_config import configure_logging, get_logger
from app.mail.mailer import log_configuration as log_mail_configuration
from app.mail.mailer import wait_until_sent as wait_for_queued_mail

log = get_logger(__name__)


def log_key_configuration() -> None:
    """In development the published keys are allowed, and one that is no key
    at all is not refused - both said loudly at every start, naming the
    settings (never their values)."""
    problems = settings.key_problems()
    if problems:
        malformed = settings.malformed_keys()
        named = " ".join(problem for problem in problems if problem not in malformed)
        risks = [risk for risk, by in (("anyone can forge a sign-in", "SECRET_KEY"),
                                       ("the secrets in a copied database can be read", "ENCRYPTION_"))
                 if by in named] + (["no secret can be read or saved"] if malformed else [])
        log.warning("%s: %s. Allowed only because ENV is development - any other ENV refuses to "
                    "start. Give this install its own keys: run backend/scripts/make_local_secrets.py "
                    "(Start-PhishAwareness.bat runs it).", "; ".join(problems), " and ".join(risks))


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    log_key_configuration()   # published or malformed keys: refused outside development (below), loud here
    log_mail_configuration()  # where account email goes; warns if production can't send
    log_password_configuration()  # which breach checks run; warns about a typo
    # the leaked-password list (~1 s to load) off the event loop, so the
    # first account that sets a password does not wait for it
    threading.Thread(target=preload_password_list, name="password-list", daemon=True).start()
    # Bring the schema to the newest migration (SQLite and Postgres), so
    # `docker compose up` needs no manual step; a database from the old
    # create_all startup is converted once (app/db/migrate.py). Set
    # USE_ALEMBIC=1 when an operator runs `alembic upgrade head` instead.
    if not settings.USE_ALEMBIC:
        from app.db.migrate import migrate_to_head
        migrate_to_head()
    # no super administrator yet: print the one-time setup code on this
    # console (app/accounts/setup.py); otherwise retire any leftover code
    from app.accounts.setup import on_startup as setup_on_startup
    setup_on_startup()
    # the saved country table into use before requests are served (N236);
    # a missing or broken one never stops the start
    country_data.at_start()
    # the upkeep job (the 90-day cleanup of sign-in records) - after the
    # migration, in its own thread
    upkeep.start()
    yield
    await run_in_threadpool(upkeep.stop)
    # queued account email (forgot-password notes) would die with the
    # process: give the background sender a moment to finish
    await run_in_threadpool(wait_for_queued_mail, 25)


# Fail fast: outside development (any ENV not on its allow-list - staging and
# typos too, not only production) never start on a key published with
# PhishAwareness, a short SECRET_KEY (audit N8) or an encryption key that is
# none (N3754). The values are never shown.
if not settings.is_development() and settings.key_problems():
    raise RuntimeError(
        f"ENV={settings.ENV.strip()!r} is not development, and "
        + "; ".join(settings.key_problems())
        + ". Give this install its own keys: run backend/scripts/make_local_secrets.py, or set "
        "SECRET_KEY and ENCRYPTION_KEY in backend/.env or the environment (see .env.example).")

# Interactive API docs are handy in dev but expose the full schema; disable
# them in production.
_docs = None if settings.is_production() else "/docs"
_redoc = None if settings.is_production() else "/redoc"
_openapi = None if settings.is_production() else "/openapi.json"
app = FastAPI(title=settings.APP_NAME, version="0.7.0", lifespan=lifespan,
              docs_url=_docs, redoc_url=_redoc, openapi_url=_openapi)

# How large a request may be (app/api/body_limit.py): 1 MB, but for the two CSV
# files and a script's batch of events - MAX_UPLOAD_MB and 1 MB for the lines
# round a file, and only from somebody signed in. The routes' own limit of the
# file says the same words. The GoPhish webhook has a limit of its own.
_UPLOADS = re.compile(r"/api/v1/tenants/[^/]+/(events|events/csv|manage/employees/import)")
_WEBHOOK = "/api/v1/integrations/gophish/webhook"


def _body_limit(scope) -> Limit | None:
    upload = _UPLOADS.fullmatch(scope["path"]) if scope["method"] == "POST" else None
    if upload:
        mb = max(1, settings.MAX_UPLOAD_MB)
        said = (f"This request is too large - at most {mb} MB." if upload[1] == "events"
                else f"file too large (max {mb} MB)")
        return Limit((mb + 1) * MB, said, may_send_a_file)
    return None if scope["path"] == _WEBHOOK else SMALL


# Middleware order: Starlette makes the LAST one added the OUTERMOST. So a
# request passes security headers -> CORS -> rate limit -> body limit -> the
# app, and every answer - a 429 and a CORS preflight included - gets the CORS
# and security headers on its way out (review FA-L6: the limiter was
# outermost, its 429 had neither, and preflights used up the login budget).

# Innermost: each request's audit context (session id, IP, browser) for the
# audit rows it writes (app/api/audit_context.py, Phase 6a-1).
app.add_middleware(AuditContextMiddleware)

# How much of a request is taken: nothing outside it reads a body, and a
# refused one still counts as a try (the limiter is outside it).
app.add_middleware(BodyLimitMiddleware, limit_of=_body_limit)

# Per-IP rate limiting on auth + ingestion (no-op unless RATE_LIMIT_PER_MINUTE > 0).
app.add_middleware(RateLimitMiddleware)

# CORS locked to configured origins (never '*' in production - the console
# now relies on a cookie, and allow_credentials forbids a wildcard origin
# anyway). Defaults to Vite's dev server; override with CORS_ORIGINS (another
# port of the API's own host - see config.py). It answers preflights itself -
# they never reach the limiter. Retry-After is exposed so a console on such an
# origin can wait out a busy 503 (5b-2).
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list(),
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=True,
    expose_headers=["Retry-After"],
)

# Security response headers (nosniff, frame-deny, strict CSP on the API, HSTS
# in production) - outermost, on every answer.
app.add_middleware(SecurityHeadersMiddleware)
# ... and on a crash's 500, which Starlette makes outside every middleware: the
# same list, with no-store; the exception still goes on to the server's log
# (Phase 8, N1006).
app.add_exception_handler(Exception, crashed)

# CSRF protection (a value bound to the session) is NOT a blanket middleware here -
# see app/api/csrf.py's module docstring for why it's checked instead from
# inside the auth dependency, only when a request is actually about to be
# authenticated via the session cookie.


@app.exception_handler(RequestValidationError)
async def _validation_error(request: Request, exc: RequestValidationError):
    """FastAPI's 422, without echoing what was sent ("input") or the rule's
    internals ("ctx"): a rejected password must not come back in a response
    body, where proxies and clients may log it (review FA-L5)."""
    from fastapi.responses import JSONResponse
    errors = [{k: v for k, v in e.items() if k not in ("input", "ctx")} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": jsonable_encoder(errors)})


def brought_nul(request: Request) -> bool:
    """Did the request itself bring the NUL its text met at the database
    (Phase 8, N1816, review C56b-3)? Yes when its path or its query holds one,
    or a JSON body the application read - its values and keys, parsed again;
    yes too when it brought a body the application read another way - a form,
    a file, a stream (the GoPhish webhook) -, which cannot be looked at here
    and so counts as the request's. Only a request seen whole, with no NUL in
    it, met a text it did not bring. Its cookies are not read: every cookie a
    query uses is checked against its pattern first (sessions.find,
    devices.well_formed), so none reaches the database."""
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
async def _nul_in_text(request: Request, exc: NulInText):
    """A text bound for the database held a NUL character (app/db/base.py).
    The request brought it: it is refused as a malformed value is - 422, one
    sentence, never the value - on every engine; Postgres's driver made it a
    500 (Phase 8, review S56-2, N1806). It did not - a text kept from before
    this guard, or one another system sent while the request ran: 500 with a
    sentence of its own, never "remove it", and the log names the request and
    where the NUL was met - never a value (N1816, review C56b-3)."""
    from fastapi.responses import JSONResponse
    if brought_nul(request):
        return JSONResponse(status_code=422, content={"detail": NUL_REFUSED})
    log.error("%s %s met a NUL character (0x00) in a text the request did not bring: %s",
              request.method, request.url.path, exc.where)
    return JSONResponse(status_code=500, content={"detail": NUL_ELSEWHERE})


@app.exception_handler(SessionEnded)
async def _session_ended(request: Request, exc: SessionEnded):
    """401 saying WHY the session ended (idle, expired, signed in elsewhere -
    and then from where, ...) as {"detail", "code"[, "where"]} - in the body,
    since CORS exposes only Retry-After to a console on another origin."""
    from fastapi.responses import JSONResponse
    content = {"detail": exc.detail, "code": exc.code}
    if exc.where is not None:
        content["where"] = exc.where
    return JSONResponse(status_code=exc.status_code, content=content, headers=exc.headers)


@app.exception_handler(StepRefused)
async def _step_refused(request: Request, exc: StepRefused):
    """A refusal of a sign-in's second step, as {"detail", "code"} plus what
    the page needs (tries left, a lock's end); the cookies of a sign-in that
    is over go with it."""
    from fastapi.responses import JSONResponse
    response = JSONResponse(status_code=exc.status_code, headers=exc.headers,
                            content={"detail": exc.detail, "code": exc.code, **exc.more})
    if exc.forget:
        clear_pending_cookies(request, response)
    return response


@app.exception_handler(mfa.Unreadable)
async def _two_step_unreadable(request: Request, exc: mfa.Unreadable):
    """A code was typed, and the account's authenticator key cannot be read
    here (N3760): wherever a code is asked for, the step's refusal with the
    way back - never a 500. Nothing was checked, counted or ended."""
    return await _step_refused(request, two_step.unreadable(exc))


@app.exception_handler(OtherAccount)
async def _other_account(request: Request, exc: OtherAccount):
    """409: the tab names another account than the one whose session the
    browser holds now (X-Console-As, Phase 8 N1005) - nothing was done."""
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=exc.status_code,
                        content={"detail": exc.detail, "code": "other_account"})


@app.get("/health")
def health():
    # password_check: "unavailable" = the bundled list cannot be used (no password
    # can be set - the log says why); "loading" only just after a start
    check = passwords.status()
    return {"status": "degraded" if check == "unavailable" else "ok",
            "service": settings.APP_NAME, "version": app.version, "password_check": check}


app.include_router(auth_router)
app.include_router(setup_router)
app.include_router(account_router)
app.include_router(security_router)
app.include_router(review_router)
app.include_router(organisations_router)
app.include_router(ai_provider_router)     # Phase 9c: the install's AI provider, beside Organisations (TR-21)
app.include_router(api_router)
app.include_router(dashboard_router)
app.include_router(explain_router)         # Phase 9c: how a score is calculated (C2)
app.include_router(manage_router)
app.include_router(sim_runs_router)        # Phase 9c: an organisation's local runs (R1-R3, R7-R9)
app.include_router(portal_router)
app.include_router(gophish_router)
app.include_router(beacon_router)
app.include_router(sim_landing_router)     # Phase 9c: the local runs' landing route, this PC only (R4)
app.include_router(dev_router)  # dev outbox viewer: 404 in production / off this machine
