"""
Portal configuration. Everything is env-overridable so the launcher can
wire the portal to the running PhishAwareness instance without code edits.
The PhishAwareness connection can ALSO be set at runtime from the admin
Settings screen (stored in the DB) - these are the boot defaults / fallback.
"""
from __future__ import annotations

import base64
import binascii
import os
from pathlib import Path

from cryptography.fernet import Fernet
from dotenv import load_dotenv


def _b(v: str) -> bool:
    return str(v).strip().lower() in ("1", "true", "yes", "on")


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


# Load portal/.env if present (scripts/make_local_secrets.py writes this
# install's keys there); a variable already set (the launcher, the shell)
# wins. PORTAL_USE_DOTENV=0 skips the file - the test suite sets it, so a
# developer's .env never reaches a test.
if os.getenv("PORTAL_USE_DOTENV", "").strip().lower() not in ("0", "false", "no", "off"):
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")


class Settings:
    APP_NAME = "PhishAwareness Awareness & Remediation Portal"
    VERSION = "1.0.0"
    PORT = int(os.getenv("PORTAL_PORT", "8100"))

    # Portal's OWN database (separate service, separate DB).
    DATABASE_URL = os.getenv("PORTAL_DATABASE_URL", "sqlite:///./portal.db")

    # Portal's own auth: signs the session tokens' stored hashes and the CSRF
    # values (app/sessions.py, app/security.py) - a new key ends every session.
    # Sessions last 30 minutes idle / 8 hours at most (fixed, as in PhishAwareness).
    SECRET_KEY = os.getenv("PORTAL_SECRET_KEY", "dev-portal-secret-change-me")
    # Encrypts every EncryptedSecret column at rest (models.py: the service
    # token, the ticketing header's value, the authenticator keys, the tokens
    # of the administrators' sessions) - a Fernet key, i.e. 32 url-safe
    # base64 bytes. Generate one with:
    #   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    ENCRYPTION_KEY = os.getenv(
        "PORTAL_ENCRYPTION_KEY", "JtPEm73SDlQUbkhEOtyiUrb5csd-3OTetBCSIGjvGPM=")
    # Previous keys, comma-separated: still readable so the key can be
    # rotated; scripts/rotate_encryption_key.py re-encrypts (audit H16).
    ENCRYPTION_OLD_KEYS = os.getenv("PORTAL_ENCRYPTION_OLD_KEYS", "")

    # PhishAwareness REST connection (boot defaults; overridable in Settings).
    PA_BASE_URL = os.getenv("PA_BASE_URL", "http://127.0.0.1:8000")
    PA_TENANT_ID = os.getenv("PA_TENANT_ID", "")
    # Service token for the /portal automation surface (generated on the
    # PhishAwareness side: Manage -> Integration -> rotate
    # "portal_service_token"). Replaces a stored operator email+password.
    PA_SERVICE_TOKEN = os.getenv("PA_SERVICE_TOKEN", "")
    PA_VERIFY_TLS = _b(os.getenv("PA_VERIFY_TLS", "1"))

    # Escalation policy (boot defaults; overridable in Settings).
    # onboarding_floor: baseline HRS pushed to PhishAwareness once a new hire
    #   finishes mandatory onboarding (Moderate band = 25..49).
    # inperson_after_days: how long a user may stay High/Critical before the
    #   portal marks them for in-person awareness and raises a ticket.
    ONBOARDING_FLOOR = float(os.getenv("PORTAL_ONBOARDING_FLOOR", "35"))
    INPERSON_AFTER_DAYS = int(os.getenv("PORTAL_INPERSON_AFTER_DAYS", "30"))

    # The automatic sync, every so many seconds (0 = off): how the portal hears
    # that somebody left the organisation. Off, they keep their account until an
    # administrator presses Sync (the final review's po-auth-5).
    AUTO_SYNC_SECONDS = int(os.getenv("PORTAL_AUTO_SYNC_SECONDS", "300"))
    # The upkeep job (app/upkeep.py, Phase 7a): the employees' delayed sign-in
    # emails, the administrators' alerts through PhishAwareness and the 90-day
    # cleanup of sign-in records, in the app's own background thread. On unless
    # it says "0", "false", "no" or "off" - only where something else must not
    # run it (the tests).
    UPKEEP = os.getenv("PORTAL_UPKEEP", "1").strip().lower() not in ("0", "false", "no", "off")

    # --- trusted countries (Phase 7b, app/countries) - the portal keeps its own
    # copy: an employee's sign-in never waits for PhishAwareness. The regional
    # registries' daily file of address blocks by country: the upkeep job
    # fetches it once a day over HTTPS unless PORTAL_COUNTRY_DOWNLOAD is 0 /
    # false / no / off (no internet: `python -m app.countries import <file or
    # folder>` instead). Kept in PORTAL_COUNTRY_DATA_DIR (it may be the
    # backend's COUNTRY_DATA_DIR on the same machine).
    COUNTRY_DOWNLOAD = os.getenv("PORTAL_COUNTRY_DOWNLOAD", "1")
    COUNTRY_DATA_DIR = (os.getenv("PORTAL_COUNTRY_DATA_DIR", "").strip()
                        or str(Path(__file__).resolve().parents[1] / "country_data"))
    # off: every organisation behaves as if its trusted countries were Off (N196)
    SIGN_IN_COUNTRIES = os.getenv("PORTAL_SIGN_IN_COUNTRIES", "on")
    # Development only: the country a loopback address has (e.g. FR), so the
    # trusted-countries check can be tried on one machine; refused in production.
    DEV_LOOPBACK_COUNTRY = os.getenv("PORTAL_DEV_LOOPBACK_COUNTRY", "")
    # The second source (N201-N203, app/countries/lookup.py): an outside lookup
    # service, asked only for organisations that tick it. PORTAL_COUNTRY_LOOKUP =
    # the provider's name ("ipinfo"), empty = off (the default);
    # PORTAL_COUNTRY_LOOKUP_KEY = its key - a secret, never logged or shown;
    # PORTAL_COUNTRY_LOOKUP_DAILY_MAX = at most this many questions a day.
    COUNTRY_LOOKUP = os.getenv("PORTAL_COUNTRY_LOOKUP", "").strip().lower()
    COUNTRY_LOOKUP_KEY = os.getenv("PORTAL_COUNTRY_LOOKUP_KEY", "").strip()
    COUNTRY_LOOKUP_DAILY_MAX = int(os.getenv("PORTAL_COUNTRY_LOOKUP_DAILY_MAX", "") or "10000")

    ENV = os.getenv("PORTAL_ENV", os.getenv("ENV", "development"))
    # Public URL of THIS portal (its single-page app). Account links in
    # emails (activation, password reset) always point here - never at an
    # address taken from a request - and must be https outside development.
    PORTAL_URL = os.getenv("PORTAL_URL", "http://localhost:8100").strip()

    # --- passwords (app/accounts/passwords.py) ---
    # hibp: also ask Have I Been Pwned (only the first 5 characters of the
    # password's SHA-1 leave the server; if it cannot be reached, the bundled
    # list alone decides) | local: the bundled list only, never call out.
    # Anything else means hibp, with a warning.
    PASSWORD_BREACH_CHECK = os.getenv("PORTAL_PASSWORD_BREACH_CHECK", "hibp").strip().lower()

    # --- account email (app/mail) - the portal's OWN settings (decision E),
    # never the backend's SMTP_*. Activation/reset links and security notices
    # to employees. Without PORTAL_SMTP_HOST, development saves each message
    # as an .eml file in MAIL_OUTBOX_DIR (viewer: /dev/outbox on this machine)
    # and production sends nothing.
    SMTP_HOST = os.getenv("PORTAL_SMTP_HOST", "").strip()
    # starttls (port 587) | ssl (implicit TLS, 465) | none (25; only for a
    # relay on this machine - account links must not cross a network in clear)
    SMTP_TLS = os.getenv("PORTAL_SMTP_TLS", "starttls").strip().lower()
    SMTP_PORT = int(os.environ["PORTAL_SMTP_PORT"]) if os.getenv("PORTAL_SMTP_PORT") else None
    # The server's certificate is always verified; an internal relay signed
    # by a company CA needs that CA (PEM file) here.
    SMTP_CA_FILE = os.getenv("PORTAL_SMTP_CA_FILE", "")
    SMTP_USER = os.getenv("PORTAL_SMTP_USER", "")
    SMTP_PASSWORD = os.getenv("PORTAL_SMTP_PASSWORD", "")
    # One sender address, optionally with a name: "Awareness Portal <no-reply@corp.com>"
    SMTP_FROM = os.getenv("PORTAL_SMTP_FROM", "").strip()
    MAIL_OUTBOX_DIR = os.getenv(
        "PORTAL_MAIL_OUTBOX_DIR", str(Path(__file__).resolve().parents[1] / "mail_outbox"))
    # The outbox viewer (/dev/outbox) is off unless switched on here, and even
    # then answers only in development, to a browser on this machine.
    DEV_OUTBOX_VIEWER = _b(os.getenv("PORTAL_DEV_OUTBOX_VIEWER", ""))

    # The SPA is served same-origin, so cross-origin access is OFF by default
    # ("" -> no cross-origin allowed). Set an explicit origin list, or "*", to
    # open it up. "*" is refused outside development (N3768).
    CORS_ORIGINS = os.getenv("PORTAL_CORS_ORIGINS", "")
    # Per-IP request cap per minute on the auth endpoints (0 = disabled;
    # set e.g. 30 in production to blunt credential brute-forcing).
    # Requests/minute: sign-in per address; lesson heartbeats + exam answers
    # per person. Unset = 60, off in development alone (N3768); 0 disables (M14).
    RATE_LIMIT_PER_MINUTE = (int(os.environ["PORTAL_RATE_LIMIT_PER_MINUTE"])
                             if os.getenv("PORTAL_RATE_LIMIT_PER_MINUTE") else None)
    # Internal hosts the ticketing webhook may reach (public ones always
    # may): comma-separated names, ".zone" includes subdomains (audit H8).
    TICKET_HOST_ALLOWLIST = os.getenv("PORTAL_TICKET_HOST_ALLOWLIST", "")
    # Hosts training videos may be embedded from, besides YouTube and Vimeo
    # (comma-separated, https only) - audit L2.
    VIDEO_EMBED_HOSTS = os.getenv("PORTAL_VIDEO_EMBED_HOSTS", "")

    _DEV_SECRET = "dev-portal-secret-change-me"
    _DEV_ENCRYPTION_KEY = "JtPEm73SDlQUbkhEOtyiUrb5csd-3OTetBCSIGjvGPM="
    # Every key value published with PhishAwareness - both apps' defaults and
    # every .env.example placeholder, past ones too (an older root .env.example
    # set SECRET_KEY=change-me-to-a-long-random-string; it is still on GitHub).
    # None is ever an install's own (audit N8 / review SEC-F3); the other app
    # and backend/scripts/make_local_secrets.py keep the same lists (tests compare them).
    PUBLISHED_SECRETS = frozenset({"dev-only-change-me", "replace-with-64-random-hex-chars",
                                   "dev-portal-secret-change-me", "change-me-to-a-long-random-string"})
    PUBLISHED_ENCRYPTION_KEYS = frozenset({"FXPBSe4qk56uo9FnmzrI6wqXj4YjnEdOKHeJiipZqiM=",
                                           "JtPEm73SDlQUbkhEOtyiUrb5csd-3OTetBCSIGjvGPM=",
                                           "replace-with-a-generated-fernet-key"})
    MIN_SECRET_LENGTH = 32          # characters (RFC 7518: 32 bytes for an HS256 key)

    def is_production(self) -> bool:
        return (self.ENV or "").strip().lower() in ("production", "prod")

    def is_development(self) -> bool:
        """An explicitly named development environment. Development-only
        conveniences that expose data (the mail outbox and its viewer) use
        this allow-list, so "staging" or a typo never switches them on."""
        return (self.ENV or "").strip().lower() in ("development", "dev", "local", "test")

    def rate_limit(self) -> int:
        if self.RATE_LIMIT_PER_MINUTE is not None:
            return self.RATE_LIMIT_PER_MINUTE
        return 0 if self.is_development() else 60

    def _published_fernet(self, value: str) -> bool:
        value = (value or "").strip()
        raw = fernet_key_bytes(value)
        return value in self.PUBLISHED_ENCRYPTION_KEYS or (raw is not None and raw in {
            fernet_key_bytes(k) for k in self.PUBLISHED_ENCRYPTION_KEYS})

    def published_keys(self) -> list[str]:
        """The key settings that hold a value published with PhishAwareness."""
        named = []
        if (self.SECRET_KEY or "").strip() in self.PUBLISHED_SECRETS:
            named.append("PORTAL_SECRET_KEY")
        if self._published_fernet(self.ENCRYPTION_KEY):
            named.append("PORTAL_ENCRYPTION_KEY")
        if any(self._published_fernet(k) for k in (self.ENCRYPTION_OLD_KEYS or "").split(",")
               if k.strip()):
            named.append("PORTAL_ENCRYPTION_OLD_KEYS")
        return named

    def malformed_keys(self) -> list[str]:
        """What is wrong with an encryption setting that holds no Fernet key
        (N3754): with one, no secret at all can be read or saved. An old key is
        named by its place in the list, counted between the commas; blank
        entries are allowed. A published placeholder is named as that alone
        (published_keys)."""
        problems = []
        if not is_fernet_key(self.ENCRYPTION_KEY) and not self._published_fernet(self.ENCRYPTION_KEY):
            problems.append("PORTAL_ENCRYPTION_KEY is not a Fernet key (32 url-safe base64 bytes) - secrets "
                            "stored already open only with the key they were saved under")
        places = [str(place) for place, key in enumerate((self.ENCRYPTION_OLD_KEYS or "").split(","), 1)
                  if key.strip() and not is_fernet_key(key.strip()) and not self._published_fernet(key)]
        if len(places) == 1:
            problems.append(f"PORTAL_ENCRYPTION_OLD_KEYS: entry {places[0]} is not a Fernet key - correct it "
                            "or take it out")
        elif places:
            problems.append(f"PORTAL_ENCRYPTION_OLD_KEYS: entries {', '.join(places[:-1])} and {places[-1]} "
                            "are not Fernet keys - correct them or take them out")
        return problems

    def key_problems(self) -> list[str]:
        """Why these keys may not be used outside development (none = fine).
        Names the settings, never their values."""
        named = self.published_keys()
        problems = [f"{', '.join(named)} {'holds' if len(named) == 1 else 'hold'} a value "
                    "published with PhishAwareness"] if named else []
        if ("PORTAL_SECRET_KEY" not in named
                and len((self.SECRET_KEY or "").strip()) < self.MIN_SECRET_LENGTH):
            problems.append(f"PORTAL_SECRET_KEY is shorter than {self.MIN_SECRET_LENGTH} characters")
        return problems + self.malformed_keys()

    def cors_list(self) -> list[str]:
        v = (self.CORS_ORIGINS or "").strip()
        if v == "*":
            return ["*"] if self.is_development() else []
        return [o.strip() for o in v.split(",") if o.strip()]


settings = Settings()
