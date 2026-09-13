"""Application configuration (env-driven, sensible local defaults)."""

from __future__ import annotations

import os
from pathlib import Path

# Load backend/.env if present (bare local runs). Docker/CI set real env
# vars, which always take precedence over the file.
try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
except ImportError:  # pragma: no cover - dotenv is in requirements
    pass


class Settings:
    # SQLite by default so `uvicorn app.main:app` just works locally.
    # docker-compose.yml overrides this with the Postgres URL.
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        "sqlite:///./phishawareness.db",
    )
    # Used by later stages (dashboard auth). Never a hardcoded secret in prod.
    SECRET_KEY: str = os.getenv("SECRET_KEY", "dev-only-change-me")
    # Shared secret configured on the GoPhish webhook. If empty, inbound
    # webhook signatures are NOT verified (development only).
    GOPHISH_WEBHOOK_SECRET: str = os.getenv("GOPHISH_WEBHOOK_SECRET", "")
    # Shared token embedded in simulation landing pages by the security team.
    # A spam-guard for the PUBLIC beacon endpoint (landing pages can't carry
    # admin auth), NOT strong auth. Empty = accept unsigned (dev only).
    BEACON_INGEST_TOKEN: str = os.getenv("BEACON_INGEST_TOKEN", "")
    # GoPhish REST API, used by the sync service to pull campaigns/results into
    # our console so the org runs from one front-facing UI. These are server
    # defaults; a tenant can override base_url/api_key from Manage -> Integration.
    # NOTE: sync is READ-ONLY (list campaigns/results) - we never create, launch,
    # or send from here; that stays an explicit action in GoPhish by design.
    GOPHISH_API_URL: str = os.getenv("GOPHISH_API_URL", "https://127.0.0.1:3333")
    GOPHISH_API_KEY: str = os.getenv("GOPHISH_API_KEY", "")
    # GoPhish ships a self-signed admin cert; default to not verifying TLS for
    # the local admin API. Set true if you put a real cert on GoPhish.
    GOPHISH_VERIFY_TLS: bool = os.getenv("GOPHISH_VERIFY_TLS", "").lower() in ("1", "true", "yes")
    # Microsoft Entra ID (Azure AD) directory sync. Server defaults; a tenant
    # can override tenant_id/client_id/client_secret from Manage -> Integration.
    # Client-credentials app registration with Directory/User.Read.All (app
    # permission). Reads directory METADATA only — never user credentials.
    ENTRA_TENANT_ID: str = os.getenv("ENTRA_TENANT_ID", "")
    ENTRA_CLIENT_ID: str = os.getenv("ENTRA_CLIENT_ID", "")
    ENTRA_CLIENT_SECRET: str = os.getenv("ENTRA_CLIENT_SECRET", "")
    # On-prem Active Directory over LDAP (alternative to Entra). Server
    # defaults; a tenant can override in Manage -> Integration -> Directory.
    # Binds with a read-only service account and searches for users. Reads
    # directory metadata only — never anyone's password.
    LDAP_URI: str = os.getenv("LDAP_URI", "")            # ldap://dc:389 or ldaps://dc:636
    LDAP_BIND_DN: str = os.getenv("LDAP_BIND_DN", "")    # service account DN or UPN
    LDAP_BIND_PASSWORD: str = os.getenv("LDAP_BIND_PASSWORD", "")
    LDAP_BASE_DN: str = os.getenv("LDAP_BASE_DN", "")    # search base, e.g. DC=corp,DC=local
    LDAP_USER_FILTER: str = os.getenv(
        "LDAP_USER_FILTER", "(&(objectClass=user)(objectCategory=person))")
    APP_NAME: str = "AI Phishing Awareness — Risk Scoring Platform"
    ENV: str = os.getenv("ENV", "development")
    # Public origin of THIS backend, used to render copy-paste webhook and
    # beacon URLs in the Integration tab. External tools (the GoPhish server,
    # the landing page) call these, so it must be the backend's reachable URL
    # — not the frontend origin. Override in prod, e.g. https://scoring.acme.io
    PUBLIC_BASE_URL: str = os.getenv("PUBLIC_BASE_URL", "http://localhost:8000")

    # How the headline HRS combines a person's campaigns:
    #   "average" (default) | "peak" | "blend"   (see scoring.engine.score_employee)
    HRS_AGGREGATION: str = os.getenv("HRS_AGGREGATION", "blend")
    HRS_BLEND_ALPHA: float = float(os.getenv("HRS_BLEND_ALPHA", "0.5"))
    # Skip create_all on startup when using Alembic-managed migrations.
    USE_ALEMBIC: bool = os.getenv("USE_ALEMBIC", "").lower() in ("1", "true", "yes")

    # --- production hardening --------------------------------------------
    # Allowed browser origins for CORS. Defaults to local dev; set to the
    # deployed frontend origin(s) in production (comma-separated). Never "*"
    # in production — the console carries a bearer token.
    CORS_ORIGINS: str = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    # Per-IP request cap per minute on sensitive endpoints (auth + ingestion).
    # 0 disables it (default, so dev/test are unaffected); set e.g. 60 in prod.
    RATE_LIMIT_PER_MINUTE: int = int(os.getenv("RATE_LIMIT_PER_MINUTE", "0"))
    # Max accepted size for a single upload (CSV import / event CSV), in MB.
    # Guards the parsing path against memory exhaustion; a reverse proxy should
    # also cap request body size in production.
    MAX_UPLOAD_MB: int = int(os.getenv("MAX_UPLOAD_MB", "10"))

    _DEV_SECRET = "dev-only-change-me"

    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    def secret_is_default(self) -> bool:
        return self.SECRET_KEY == self._DEV_SECRET

    def is_production(self) -> bool:
        return self.ENV.lower() in ("production", "prod")


settings = Settings()
