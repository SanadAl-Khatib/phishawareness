"""
Awareness & Remediation Portal - FastAPI entrypoint.

    uvicorn app.main:app --port 8100

A separate service from PhishAwareness with its own database. It serves the
employee + admin single-page app and talks to PhishAwareness only over REST.
"""
from __future__ import annotations

import asyncio
import logging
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

from app.accounts import passwords, signup
from app.accounts.passwords import log_configuration as log_password_configuration
from app.accounts.passwords import preload as preload_password_list
from app.accounts.signup import wait_until_done as wait_for_sign_ups
from app.config import settings
from app.crypto import ensure_secrets_encrypted
from app.db import SessionLocal, init_db
from app.logging_config import configure_logging
from app.mail import mailer
from app.mail.mailer import log_configuration as log_mail_configuration
from app.mail.mailer import wait_until_sent as wait_for_queued_mail
from app.middleware import RateLimitMiddleware, SecurityHeadersMiddleware
from app.routes_account import router as account_router
from app.routes_admin import router as admin_router
from app.routes_dev import router as dev_router
from app.routes_employee import router as employee_router
from app.seed import ensure_seed

_STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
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
    # not ok when PhishAwareness could not be asked about someone, or when most
    # accounts are on no roster record (the wrong organisation - review SF-3);
    # the sync itself logs how many and why (review SF-2)
    ok = not out.get("unreachable") and not rem.looks_misbound(
        {"not_on_roster": out.get("not_on_roster", 0), "synced": out.get("synced", 0)})
    _last_sync.update(ok=ok, synced=out.get("synced", 0))


async def _auto_sync_loop() -> None:
    """Background escalation loop (enabled only when AUTO_SYNC_SECONDS > 0)."""
    while True:
        await asyncio.sleep(max(30, settings.AUTO_SYNC_SECONDS))
        await run_auto_sync()


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    log_mail_configuration()      # where account email goes; warns if production can't send
    log_password_configuration()  # which breach checks run; warns about a typo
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
    yield
    if task:
        task.cancel()
    # the sign-up worker and the mail sender are daemon threads: a restart
    # must not drop sign-ups or activation / reset emails still queued
    # - and a wait that runs out says what it left behind (review SF-6)
    if not await asyncio.to_thread(wait_for_sign_ups, 25):
        log.error("shutdown: sign-up requests not handled after 25 s - %d dropped "
                  "(the people can ask again)", signup.pending())
    if not await asyncio.to_thread(wait_for_queued_mail, 25):
        log.error("shutdown: account emails not handled after 25 s - %d dropped "
                  "(their links stay valid; the people can ask again)", mailer.pending())


# Fail fast: never run in production on the built-in dev secret.
if settings.is_production() and settings.secret_is_default():
    raise RuntimeError(
        "PORTAL_SECRET_KEY is still the development default. Set a strong "
        "PORTAL_SECRET_KEY before running with PORTAL_ENV=production.")
if settings.is_production() and settings.encryption_key_is_default():
    raise RuntimeError(
        "PORTAL_ENCRYPTION_KEY is still the development default. Generate a "
        "real Fernet key before running with PORTAL_ENV=production.")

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


app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(
    CORSMiddleware, allow_origins=settings.cors_list(),
    allow_methods=["*"], allow_headers=["*"],
)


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
