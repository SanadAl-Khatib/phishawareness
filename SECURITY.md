# Security Review & Secure-Coding Notes

*PhishAwareness - AI-Powered Phishing Awareness & Risk-Scoring Platform*
*Covers the measurement backend, the Awareness & Remediation Portal, and the
web console. This document records the trust model, the controls in place, the
hardening applied in the secure-coding pass, the residual/accepted risks, and a
production deployment checklist.*

---

## 1. Scope & method

Reviewed for: authentication & session handling, authorization + multi-tenant
isolation, injection (SQL / LDAP / CSV), SSRF, secret handling, input
validation, file uploads, rate limiting, transport/response-header hardening,
error/information disclosure, cross-site scripting, and dependency risk.

The review covered `backend/` (FastAPI measurement API), `portal/` (the
separate FastAPI training/remediation service), and `frontend/` (the React
console) plus the vanilla-JS portal SPA. Findings were fixed in code and locked
in with regression tests (`backend/app/tests/test_security.py`,
`portal/app/tests/test_security.py`).

## 2. Trust boundaries

| Actor | How they authenticate | Can reach |
|---|---|---|
| Console user (org_admin / operator / dept_viewer) | PhishAwareness login -> JWT | Their **own tenant** only (super_admin excepted) |
| Portal employee | Native portal account (PBKDF2 + JWT) | Their own training only |
| Portal admin | **Delegated** to a PhishAwareness login | The single connected org |
| GoPhish server | HMAC-signed webhook | Post event *metadata* for one tenant |
| Landing page beacon | Shared ingest token | Post event *metadata* for one tenant |
| The two services to each other | Operator service credential over REST | The `/portal` signal surface |

Everything an authenticated user reaches is scoped to their tenant by
`enforce_tenant`, and a departmental viewer is further scoped to their own
department. The measurement core **never stores credentials** - by construction
there is no password/secret column on the event path, and the ingestion
endpoints actively reject credential-shaped fields.

## 3. Controls already in place (verified)

- **Passwords:** PBKDF2-HMAC-SHA256, 200k rounds, per-user 16-byte salt,
  compared with `hmac.compare_digest` (constant-time). Both services.
- **Sessions:** stateless JWT (HS256) with a pinned algorithm on decode and a
  short TTL. Secrets never leave the server.
- **AuthZ:** role dependencies (`require_roles`) + per-tenant enforcement +
  department scoping. Destructive actions (delete campaign, delete user) are
  admin-only.
- **SQL injection:** all data access is through SQLAlchemy ORM / parameterized
  queries; no string-built SQL.
- **Inbound ingestion:** the GoPhish webhook is HMAC-verified (timing-safe); the
  landing beacon is token-gated. Both store **metadata only**, discard any
  submitted form payload, and reject credential-shaped fields. Both are behind
  the per-IP rate limiter.
- **Secrets:** integration secrets (webhook/beacon/GoPhish/Entra/LDAP/PA) are
  stored write-only - status is exposed as a boolean, values are shown once at
  most (on rotate), and never logged (audit records booleans). Every one of
  these is also **encrypted at rest** with Fernet - the five backend Tenant
  columns (`webhook_secret`, `ingest_token`, `gophish_api_key`,
  `entra_client_secret`, `ldap_bind_password`; `backend/app/crypto.py`) and
  the portal's own `Setting.pa_service_password` and `TicketConfig.
  auth_header_value` (`portal/app/crypto.py`) - so a database dump or backup
  never exposes these in the clear, not just the API responses. The portal
  has no Alembic; an idempotent startup step (`ensure_secrets_encrypted`,
  called from the lifespan alongside the existing seed step) backfills any
  legacy plaintext value on boot.
- **Validation:** Pydantic models enforce types, enums, and length caps
  throughout; a forbidden-key guard blocks credential-like fields.


## 4. Hardening applied in this pass

**Transport / headers**
- Added a **security-headers** middleware to both services: `X-Content-Type-
  Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`,
  `Permissions-Policy`, and a **Content-Security-Policy** (`default-src 'none'`
  on the JSON API; a locked, self+inline policy on the portal SPA with
  `frame-ancestors 'none'`, `object-src 'none'`, `base-uri`). `Strict-Transport-
  Security` is emitted in production. API responses are `Cache-Control: no-store`.
- **Interactive API docs (`/docs`, `/redoc`, `/openapi.json`) are disabled in
  production** on both services.

**Auth / sessions**
- JWT decode now **requires an `exp` claim** (and still pins the algorithm), so a
  token with no/stale expiry - or one forged under a different alg/key - is
  rejected. Both services.
- The portal now has a **production secret fail-fast** (mirrors the backend):
  it refuses to start under `PORTAL_ENV=production` on the dev secret.
- Added a **per-IP rate limiter on the portal auth endpoints** (register / login
  / admin-login) to blunt credential brute-forcing.

**Injection / integrity**
- **CSV export** now neutralises spreadsheet **formula injection** (cells that
  begin with `= + - @` or a control char are quoted).
- **Event ingestion** (JSON + CSV) now rejects events that reference a campaign
  or employee **outside the caller's tenant**, closing a cross-tenant integrity
  gap, and the CSV parser is per-row fault-tolerant (a malformed row is counted,
  never a 500).
- **LDAP** search uses an admin-set filter with **no user-supplied
  interpolation**, so there is no LDAP-filter injection surface.

**File uploads**
- All uploads are **size-capped** (event/roster CSV via `MAX_UPLOAD_MB`, default
  10 MB; portal policy docs 15 MB) so a large file can't exhaust memory.
- Portal policy uploads are **extension-allowlisted** and the stored filename is
  **sanitised** (basename + safe charset), preventing path traversal.

**XSS**
- Admin-authored **lesson / policy HTML is sanitised server-side** through an
  allowlist parser (`portal/app/sanitize.py`): formatting tags are kept;
  `<script>`, `<iframe>`, event-handler attributes, inline styles and
  `javascript:` links are stripped. Module **resource/embed URLs are restricted
  to http(s)**.

**SSRF surface**
- Operator-configured outbound URLs are **scheme-validated**: the portal ticket
  webhook and PA connection must be `http(s)`, the GoPhish base URL `http(s)`,
  and the LDAP URI `ldap(s)`. These endpoints remain admin/operator-gated and
  audit-logged (see §5).

**Fail-closed in production**
- The GoPhish webhook and the landing beacon **reject unsigned/untokened
  requests in production** (they stay permissive only in development, where no
  secret is configured).


## 5. Residual & accepted risks

- **SSRF by design.** The whole point of the integrations is that an operator
  points the platform at *their* GoPhish server, *their* directory, and *their*
  ticketing webhook - some of which are internal hosts. We scheme-validate and
  gate these to admin/operator + audit them, but we do not (and cannot) block
  internal targets without breaking the feature. In a locked-down deployment,
  put the services behind an **egress allowlist / proxy** so they can reach only
  the intended integration hosts.
- **Admin-authored HTML.** Portal admins can write lesson/policy HTML that other
  employees view. It is sanitised (§4), and admins are trusted operators
  (verified against PhishAwareness), so this is a low-severity, defence-in-depth
  item rather than an open XSS.
- **Portal service credential.** To run background escalation unattended, the
  portal stores an operator service credential for PhishAwareness (write-only in
  the UI, like any integration secret, and encrypted at rest). It is still a
  full human operator/admin credential rather than a narrowly-scoped service
  token, so a compromised database backup can't read it in the clear, but a
  compromise of the running portal process still carries the full operator
  blast radius. Replacing it with a dedicated, minimally-scoped token is
  planned; until then, scope that operator account as tightly as the console
  allows.
- **GoPhish TLS.** GoPhish ships a self-signed admin cert, so `GOPHISH_VERIFY_TLS`
  defaults off for the local admin API. Set it **on** with a real certificate in
  production. This is now a **per-tenant** setting (Manage -> Integration ->
  GoPhish sync), not just a server-wide env var - each tenant verifies (or
  skips) TLS against its own GoPhish server independently, so one tenant's
  self-signed cert can't force every other tenant sharing this deployment to
  also disable verification.
- **Stateless JWTs** cannot be revoked before expiry; the TTL is short. Add a
  denylist/rotation if instant revocation becomes a requirement.

## 6. Production deployment checklist

- [ ] `ENV=production` (backend) and `PORTAL_ENV=production` (portal).
- [ ] Strong random `SECRET_KEY` and `PORTAL_SECRET_KEY` (both fail-fast on the
      dev default in production).
- [ ] Strong random `ENCRYPTION_KEY` (backend) and `PORTAL_ENCRYPTION_KEY`
      (portal) - both fail-fast on the dev default in production - the
      Fernet keys protecting every secret column at rest.
- [ ] `CORS_ORIGINS` set to the real console origin(s); portal CORS left closed
      unless a separate origin is needed.
- [ ] `RATE_LIMIT_PER_MINUTE` (backend) and `PORTAL_RATE_LIMIT_PER_MINUTE` set
      (e.g. 60 / 30).
- [ ] Per-tenant **webhook secret** and **beacon ingest token** configured (the
      endpoints fail closed in production otherwise).
- [ ] `GOPHISH_VERIFY_TLS=1` (server default) with a valid certificate; override
      per tenant under Manage -> Integration if a specific tenant's GoPhish
      server needs a different setting.
- [ ] Terminate **TLS** at a reverse proxy and cap request **body size** there
      too (belt-and-braces with `MAX_UPLOAD_MB`).
- [ ] Run behind an **egress allowlist** for the integration hosts (see §5).
- [ ] Use a managed database (Postgres) and back it up; keep the audit log.

## 7. Testing & dependency audit

- **86 automated tests pass** (73 backend + 13 portal), including a dedicated
  security regression suite: response headers, JWT expiry/alg/key enforcement,
  CSV formula-injection escaping, the HTML sanitizer, cross-tenant event
  rejection, and outbound-URL scheme validation.
- **`pip-audit`: no known vulnerabilities** in the backend dependency set at the
  time of review. Re-run it in CI on every dependency change.

## 8. Reporting

This is an academic Capstone project. For a real deployment, add a
`SECURITY.md` contact and a coordinated-disclosure policy, and wire `pip-audit`
(and `npm audit` for the console) into CI.
