"""Application configuration (env-driven, with local defaults)."""

from __future__ import annotations

import base64
import binascii
import os
from pathlib import Path

from cryptography.fernet import Fernet
from dotenv import load_dotenv


def _optional_bool(name: str) -> bool | None:
    v = os.getenv(name, "").strip().lower()
    if v in ("1", "true", "yes"):
        return True
    if v in ("0", "false", "no"):
        return False
    return None


# A switch's words (Phase 9b, N3004 - the country data's, countries/refresh._OFF and _ON): off is 0, false,
# no or off; on is 1, true, yes or on - any case, spaces round them; empty (set with nothing after "=") is
# as unset.
SWITCH_OFF = ("0", "false", "no", "off")
SWITCH_ON = ("", "1", "true", "yes", "on")


def _switch(name: str) -> bool:
    """A switch that is on unless set to an off word (SWITCH_OFF). A value that is neither an on nor an
    off word is on too - and said when the upkeep job starts (_not_known)."""
    return os.getenv(name, "1").strip().lower() not in SWITCH_OFF


def _not_known(*names: str) -> dict[str, str]:
    """Each of the switches `names` set to a value that is neither an on nor an off word: its value, as
    set."""
    return {name: os.environ[name] for name in names
            if os.environ.get(name, "1").strip().lower() not in SWITCH_ON + SWITCH_OFF}


def fernet_key_bytes(value: str) -> bytes | None:
    """The 32 bytes a Fernet key decodes to, as Fernet decodes it: another
    spelling of a key (standard base64, a stray character, extra padding) is
    the same key (review SEC-F3)."""
    try:
        raw = base64.urlsafe_b64decode(value.strip())
    except (ValueError, binascii.Error):
        return None
    return raw if len(raw) == 32 else None


def is_fernet_key(value: str) -> bool:
    """Would Fernet take it? Asked of Fernet itself, as the first secret read
    or saved would be (crypto._fernet)."""
    try:
        Fernet(value.encode())
    except ValueError:
        return False
    return True


# Load backend/.env if present (scripts/make_local_secrets.py writes this
# install's keys there); a variable already set (Docker, CI, the shell) wins.
# USE_DOTENV=0 skips the file - the test suites set it, so a developer's .env
# never reaches a test.
if os.getenv("USE_DOTENV", "").strip().lower() not in ("0", "false", "no", "off"):
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")


class Settings:
    # SQLite by default; docker-compose.yml overrides with the Postgres URL.
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        "sqlite:///./phishawareness.db",
    )
    # Postgres connection pool and a per-statement time limit, so one slow
    # query cannot hold a connection (and its locks) indefinitely. 0 = no limit.
    DB_POOL_SIZE: int = int(os.getenv("DB_POOL_SIZE", "5"))
    DB_MAX_OVERFLOW: int = int(os.getenv("DB_MAX_OVERFLOW", "10"))
    DB_STATEMENT_TIMEOUT_MS: int = int(os.getenv("DB_STATEMENT_TIMEOUT_MS", "30000"))
    # Signs the sign-in sessions (only an HMAC of each token is stored) and their
    # CSRF values - a new key ends every session. Never a hardcoded secret in prod.
    SECRET_KEY: str = os.getenv("SECRET_KEY", "dev-only-change-me")
    # Encrypts secret columns at rest (webhook_secret, ingest_token,
    # gophish_api_key, entra_client_secret, ldap_bind_password) - a Fernet
    # key, i.e. 32 url-safe base64 bytes. Generate one with:
    #   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    # Never a published value outside development (PUBLISHED_ENCRYPTION_KEYS).
    ENCRYPTION_KEY: str = os.getenv(
        "ENCRYPTION_KEY", "FXPBSe4qk56uo9FnmzrI6wqXj4YjnEdOKHeJiipZqiM=")
    # Previous encryption keys, comma-separated: still accepted for reading
    # so ENCRYPTION_KEY can be rotated; scripts/rotate_encryption_key.py
    # re-encrypts everything, after which they can be removed.
    ENCRYPTION_OLD_KEYS: str = os.getenv("ENCRYPTION_OLD_KEYS", "")
    # HMAC secret for the GoPhish webhook. Empty = signatures not verified (dev).
    GOPHISH_WEBHOOK_SECRET: str = os.getenv("GOPHISH_WEBHOOK_SECRET", "")
    # Spam-guard token for the public beacon endpoint. Empty = accept unsigned (dev).
    BEACON_INGEST_TOKEN: str = os.getenv("BEACON_INGEST_TOKEN", "")
    # --- local runs (Phase 9c, area R: app/api/sim_runs.py, sim_landing.py) ---
    # SIM_LANDING_BASE: where a local run's traced link points - our own landing page on this PC,
    # <base>/sim/l?rid=<rid>. Taken only as http://127.0.0.1:<port> or http://[::1]:<port> (N3110): never
    # localhost, the console's cookies' host, and never PUBLIC_BASE_URL. Unset or empty: the API's own
    # http://127.0.0.1:8000. Any other value is not used - the default is, and that is said once
    # (app/api/sim_runs.landing_base).
    SIM_LANDING_BASE: str = os.getenv("SIM_LANDING_BASE", "").strip()
    # GoPhish REST API for the read-only results sync (per-tenant overridable in Manage).
    GOPHISH_API_URL: str = os.getenv("GOPHISH_API_URL", "https://127.0.0.1:3333")
    GOPHISH_API_KEY: str = os.getenv("GOPHISH_API_KEY", "")
    # Unset: verify GoPhish's certificate on every host but loopback (where
    # its self-signed admin cert is the norm). 1/0 forces it on/off for all.
    GOPHISH_VERIFY_TLS: bool | None = _optional_bool("GOPHISH_VERIFY_TLS")
    # Extra hosts integrations may call (GoPhish, LDAP), comma-separated;
    # ".example.com" includes subdomains, "*" allows any PUBLIC host. The hosts
    # of GOPHISH_API_URL / LDAP_URI need no entry, nor does loopback while the
    # install has one organisation (audit H8; integrations/outbound.py).
    INTEGRATION_HOST_ALLOWLIST: str = os.getenv("INTEGRATION_HOST_ALLOWLIST", "")
    # Entra ID (Azure AD) sync, client-credentials app. Reads metadata only; per-tenant overridable.
    ENTRA_TENANT_ID: str = os.getenv("ENTRA_TENANT_ID", "")
    ENTRA_CLIENT_ID: str = os.getenv("ENTRA_CLIENT_ID", "")
    ENTRA_CLIENT_SECRET: str = os.getenv("ENTRA_CLIENT_SECRET", "")
    # On-prem AD over LDAP (alternative to Entra). Read-only bind; metadata only.
    LDAP_URI: str = os.getenv("LDAP_URI", "")            # ldap://dc:389 or ldaps://dc:636
    LDAP_BIND_DN: str = os.getenv("LDAP_BIND_DN", "")    # service account DN or UPN
    LDAP_BIND_PASSWORD: str = os.getenv("LDAP_BIND_PASSWORD", "")
    LDAP_BASE_DN: str = os.getenv("LDAP_BASE_DN", "")    # search base, e.g. DC=corp,DC=local
    # LDAPS certificate checks: unset = on for every host but loopback; an
    # on-prem AD usually needs its company CA (PEM file) in LDAP_CA_FILE.
    LDAP_VERIFY_TLS: bool | None = _optional_bool("LDAP_VERIFY_TLS")
    LDAP_CA_FILE: str = os.getenv("LDAP_CA_FILE", "")
    LDAP_USER_FILTER: str = os.getenv(
        "LDAP_USER_FILTER", "(&(objectClass=user)(objectCategory=person))")
    APP_NAME: str = "AI Phishing Awareness - Risk Scoring Platform"
    ENV: str = os.getenv("ENV", "development")
    # Public URL of THIS backend, for the webhook/beacon links shown in the UI. Override in prod.
    PUBLIC_BASE_URL: str = os.getenv("PUBLIC_BASE_URL", "http://localhost:8000")
    # Public URL of the operator console. Account links in emails (setup,
    # invite, reset) always point here - never at an address taken from a
    # request - and must be https in production.
    CONSOLE_URL: str = os.getenv("CONSOLE_URL", "http://localhost:5173").strip()

    # HRS aggregation: "average" | "peak" | "blend"  (see scoring.engine.score_employee)
    HRS_AGGREGATION: str = os.getenv("HRS_AGGREGATION", "blend")
    HRS_BLEND_ALPHA: float = float(os.getenv("HRS_BLEND_ALPHA", "0.5"))
    # Unset: startup brings the database to the newest migration itself
    # (app.db.migrate). 1: an operator runs `alembic upgrade head` instead.
    USE_ALEMBIC: bool = os.getenv("USE_ALEMBIC", "").lower() in ("1", "true", "yes")

    # --- production hardening ---
    # Browser origins allowed to call the API with its cookies (CORS): Vite's dev
    # server, or another port of the API's own host name - the session cookies are
    # SameSite=Lax and the CSRF cookie is host-only, so a console on another host
    # cannot work (serve the built console on the API's host). Never "*".
    CORS_ORIGINS: str = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    # Per-IP/minute cap on login and the public beacon. Unset: 60, off in
    # development alone (audit M14; N3768); 0 always disables.
    RATE_LIMIT_PER_MINUTE: int | None = (
        int(os.environ["RATE_LIMIT_PER_MINUTE"]) if os.getenv("RATE_LIMIT_PER_MINUTE") else None)
    # Max upload size (MB) for CSV import; guards against memory exhaustion.
    MAX_UPLOAD_MB: int = int(os.getenv("MAX_UPLOAD_MB", "10"))

    # --- account passwords (app/accounts/passwords.py) ---
    # hibp: also ask Have I Been Pwned (only the first 5 characters of the
    # password's SHA-1 leave the server; if it cannot be reached, the
    # bundled list alone decides) | local: the bundled list only, never call
    # out (offline installs). Anything else means hibp, with a warning.
    PASSWORD_BREACH_CHECK: str = os.getenv("PASSWORD_BREACH_CHECK", "hibp").strip().lower()

    # --- account email (app/mail) ---
    # Setup/invite/reset links and security notices to PhishAwareness's own
    # users - never simulations (GoPhish sends those). Without SMTP_HOST,
    # development saves each message as an .eml file in MAIL_OUTBOX_DIR
    # (viewer: /dev/outbox on this machine) and production sends nothing.
    SMTP_HOST: str = os.getenv("SMTP_HOST", "").strip()
    # starttls (port 587) | ssl (implicit TLS, 465) | none (25; only for a
    # relay on this machine - account links must not cross a network in clear)
    SMTP_TLS: str = os.getenv("SMTP_TLS", "starttls").strip().lower()
    SMTP_PORT: int | None = int(os.environ["SMTP_PORT"]) if os.getenv("SMTP_PORT") else None
    # The server's certificate is always verified; an internal relay signed
    # by a company CA needs that CA (PEM file) here.
    SMTP_CA_FILE: str = os.getenv("SMTP_CA_FILE", "")
    SMTP_USER: str = os.getenv("SMTP_USER", "")
    SMTP_PASSWORD: str = os.getenv("SMTP_PASSWORD", "")
    # One sender address, optionally with a name: "PhishAwareness <no-reply@corp.com>"
    SMTP_FROM: str = os.getenv("SMTP_FROM", "").strip()
    MAIL_OUTBOX_DIR: str = os.getenv(
        "MAIL_OUTBOX_DIR", str(Path(__file__).resolve().parents[1] / "mail_outbox"))
    # The outbox viewer (/dev/outbox) is off unless switched on here, and
    # even then answers only in development, to a browser on this machine.
    DEV_OUTBOX_VIEWER: bool = os.getenv("DEV_OUTBOX_VIEWER", "").lower() in ("1", "true", "yes")
    # The upkeep job (app/accounts/upkeep.py), in the app's own background
    # thread: the sign-in records' emails and their 90-day cleanup, the
    # administrators' summary and, once a night, every organisation's scores
    # recomputed. Off only where something else must not run it - the tests.
    UPKEEP: bool = _switch("UPKEEP")
    # Its nightly recompute (Phase 9b, N2922-N2924): every organisation's
    # scores, as Recompute stores them, once a night at NIGHTLY_RECOMPUTE_AT -
    # HH:MM, 24-hour, the server's local time (a bad value is said, and 02:00
    # used) - or, when the server was off then, at the job's first run a
    # minute or more after its start (N3003). On unless 0 / false / no / off;
    # off with UPKEEP too.
    NIGHTLY_RECOMPUTE: bool = _switch("NIGHTLY_RECOMPUTE")
    NIGHTLY_RECOMPUTE_AT: str = os.getenv("NIGHTLY_RECOMPUTE_AT", "02:00")
    # ... either switch set to a value that is neither an on nor an off word -
    # taken as on: the upkeep job says it when it starts (N3004)
    SWITCHES_NOT_KNOWN: dict[str, str] = _not_known("UPKEEP", "NIGHTLY_RECOMPUTE")

    # --- trusted countries (Phase 7b, app/countries) ---
    # The regional registries' daily file of address blocks by country: the
    # upkeep job fetches it once a day over HTTPS unless COUNTRY_DOWNLOAD is
    # 0 / false / no / off (no internet: `python -m app.countries import
    # <file or folder>` instead). Kept in COUNTRY_DATA_DIR (both apps may share one).
    COUNTRY_DOWNLOAD: str = os.getenv("COUNTRY_DOWNLOAD", "1")
    COUNTRY_DATA_DIR: str = (os.getenv("COUNTRY_DATA_DIR", "").strip()
                             or str(Path(__file__).resolve().parents[1] / "country_data"))
    # off: every organisation behaves as if its trusted countries were Off (N196)
    SIGN_IN_COUNTRIES: str = os.getenv("SIGN_IN_COUNTRIES", "on")
    # Development only: the country a loopback address has (e.g. FR), so the
    # trusted-countries check can be tried on one machine; refused in production.
    DEV_LOOPBACK_COUNTRY: str = os.getenv("DEV_LOOPBACK_COUNTRY", "")
    # The second source (N201-N203): an outside lookup service, asked only for
    # organisations that tick it (app/countries/lookup.py). COUNTRY_LOOKUP = the
    # provider's name ("ipinfo"), empty = off (the default); COUNTRY_LOOKUP_KEY =
    # its key - a secret, never logged or shown; COUNTRY_LOOKUP_DAILY_MAX = at
    # most this many questions a day.
    COUNTRY_LOOKUP: str = os.getenv("COUNTRY_LOOKUP", "").strip().lower()
    COUNTRY_LOOKUP_KEY: str = os.getenv("COUNTRY_LOOKUP_KEY", "").strip()
    COUNTRY_LOOKUP_DAILY_MAX: int = int(os.getenv("COUNTRY_LOOKUP_DAILY_MAX", "") or "10000")

    # --- Claude (Phase 9c, area K: app/ai) ---
    # AI_DRAFTS: every call to Claude - a run's drafts, the AI provider's Test call and its sample drafts.
    # On only when unset or an on word (SWITCH_ON); an off word - and ANY other value - is off: for a switch
    # that stops spending and data leaving this PC, off is the safe side (N3127 - unlike UPKEEP,
    # NIGHTLY_RECOMPUTE and SIGN_IN_COUNTRIES, where a value not known is on). Off: no call at all, and
    # the AI provider screen says so. AI_DRAFTS_NOT_KNOWN: the value as set when it is neither an on nor an
    # off word - taken as off, and said once (app/ai/provider.drafts_on).
    AI_DRAFTS: bool = os.getenv("AI_DRAFTS", "").strip().lower() in SWITCH_ON
    AI_DRAFTS_NOT_KNOWN: str | None = _not_known("AI_DRAFTS").get("AI_DRAFTS")

    _DEV_SECRET = "dev-only-change-me"
    _DEV_ENCRYPTION_KEY = "FXPBSe4qk56uo9FnmzrI6wqXj4YjnEdOKHeJiipZqiM="
    # Every key value published with PhishAwareness - both apps' defaults and
    # every .env.example placeholder, past ones too (an older root .env.example
    # set SECRET_KEY=change-me-to-a-long-random-string; it is still on GitHub).
    # None is ever an install's own (audit N8 / review SEC-F3); the other app
    # and scripts/make_local_secrets.py keep the same lists (tests compare them).
    PUBLISHED_SECRETS = frozenset({"dev-only-change-me", "replace-with-64-random-hex-chars",
                                   "dev-portal-secret-change-me", "change-me-to-a-long-random-string"})
    PUBLISHED_ENCRYPTION_KEYS = frozenset({"FXPBSe4qk56uo9FnmzrI6wqXj4YjnEdOKHeJiipZqiM=",
                                           "JtPEm73SDlQUbkhEOtyiUrb5csd-3OTetBCSIGjvGPM=",
                                           "replace-with-a-generated-fernet-key"})
    MIN_SECRET_LENGTH = 32          # characters (RFC 7518: 32 bytes for an HS256 key)

    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    def _published_fernet(self, value: str) -> bool:
        value = (value or "").strip()
        raw = fernet_key_bytes(value)
        return value in self.PUBLISHED_ENCRYPTION_KEYS or (raw is not None and raw in {
            fernet_key_bytes(k) for k in self.PUBLISHED_ENCRYPTION_KEYS})

    def published_keys(self) -> list[str]:
        """The key settings that hold a value published with PhishAwareness."""
        named = []
        if self.SECRET_KEY.strip() in self.PUBLISHED_SECRETS:
            named.append("SECRET_KEY")
        if self._published_fernet(self.ENCRYPTION_KEY):
            named.append("ENCRYPTION_KEY")
        if any(self._published_fernet(k) for k in (self.ENCRYPTION_OLD_KEYS or "").split(",")
               if k.strip()):
            named.append("ENCRYPTION_OLD_KEYS")
        return named

    def malformed_keys(self) -> list[str]:
        """What is wrong with an encryption setting that holds no Fernet key
        (N3754): with one, no secret at all can be read or saved. An old key is
        named by its place in the list, counted between the commas; blank
        entries are allowed. A published placeholder is named as that alone
        (published_keys)."""
        problems = []
        if not is_fernet_key(self.ENCRYPTION_KEY) and not self._published_fernet(self.ENCRYPTION_KEY):
            problems.append("ENCRYPTION_KEY is not a Fernet key (32 url-safe base64 bytes) - secrets "
                            "stored already open only with the key they were saved under")
        places = [str(place) for place, key in enumerate((self.ENCRYPTION_OLD_KEYS or "").split(","), 1)
                  if key.strip() and not is_fernet_key(key.strip()) and not self._published_fernet(key)]
        if len(places) == 1:
            problems.append(f"ENCRYPTION_OLD_KEYS: entry {places[0]} is not a Fernet key - correct it "
                            "or take it out")
        elif places:
            problems.append(f"ENCRYPTION_OLD_KEYS: entries {', '.join(places[:-1])} and {places[-1]} "
                            "are not Fernet keys - correct them or take them out")
        return problems

    def key_problems(self) -> list[str]:
        """Why these keys may not be used outside development (none = fine).
        Names the settings, never their values."""
        named = self.published_keys()
        problems = [f"{', '.join(named)} {'holds' if len(named) == 1 else 'hold'} a value "
                    "published with PhishAwareness"] if named else []
        if "SECRET_KEY" not in named and len(self.SECRET_KEY.strip()) < self.MIN_SECRET_LENGTH:
            problems.append(f"SECRET_KEY is shorter than {self.MIN_SECRET_LENGTH} characters")
        return problems + self.malformed_keys()

    def is_production(self) -> bool:
        return self.ENV.strip().lower() in ("production", "prod")

    def is_development(self) -> bool:
        """An explicitly named development environment. Development-only
        conveniences that expose data (the mail outbox and its viewer) use
        this allow-list, so "staging" or a typo never switches them on."""
        return self.ENV.strip().lower() in ("development", "dev", "local", "test")

    def rate_limit(self) -> int:
        if self.RATE_LIMIT_PER_MINUTE is not None:
            return self.RATE_LIMIT_PER_MINUTE
        return 0 if self.is_development() else 60


settings = Settings()
