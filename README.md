# AI-Powered Phishing Awareness & Risk-Scoring Platform

Capstone 2 - a full-stack platform for running an organisation's phishing-awareness programme end to end.

The platform builds the employee roster from your **directory**, runs authorised
simulations from one console via **GoPhish campaign control**, turns the resulting
interaction events into a per-employee **risk score**, and closes the loop with a
separate **Awareness & Remediation Portal** (training + escalation). It is hardened
by a dedicated secure-coding review and covered by **119 automated tests**.

## Quick start - Windows (one click)

**First time - install everything:** double-click **`setup.bat`**. It installs
Python 3.12, Node.js, and GoPhish (only if missing) via `winget`, then creates the
Python virtual environment and installs all backend, portal, and frontend
dependencies. You get one administrator (UAC) prompt - installing Python/Node
requires it; the app itself runs without admin.

**Every run after that:** double-click **`Start-PhishAwareness.bat`** to launch
everything at once:

- Backend API - http://localhost:8000  (interactive docs at `/docs`)
- Operator console - http://localhost:5173
- Awareness & Remediation Portal - http://localhost:8100
- GoPhish admin (optional) - https://127.0.0.1:3333

The app runs on **SQLite by default - no database to install.** There is no
ready-made account. The first time:

1. In its first start, the API window prints a one-time **setup code**. In the
   console, enter it under **Set up PhishAwareness** with your email address: you
   become the super administrator.
2. Open the link that is sent to you and choose a password. Without a mail server
   the email is saved as a file in `backend\mail_outbox` instead of being sent.
3. Sign in, and follow **Set up two-step sign-in** with an authenticator app on
   your phone.
4. On the **Organisations** page, click **Load sample data**: it makes an
   organisation of 60 made-up employees and 8 campaigns, computes its scores, and
   makes no accounts.

That is the whole loop with no external parts.

**To show a local run (Phase 9c):** double-click **`Start-Demo.bat`**. It starts
the API and the console alone, on a demo database of their own.
`docs/Administration.md`, "Simulations: local runs", has the steps of a run.

## Scope & the safety boundary (read this first)

The platform **measures human risk and trains people**. The simulated phishing
emails it measures come in two ways, each with its own limits.

**Real mailboxes: only through GoPhish.** The console can orchestrate authorised
simulations (build target groups, launch, schedule, complete, delete campaigns)
with **GoPhish** (MIT-licensed) as the delivery tool. Their email templates and
landing pages are written **inside GoPhish**: the console selects and uses them,
and never writes, copies or sends one.

**The prototype: local runs on one computer (Phase 9c).** For a *local run* the
platform does write a phishing email. Claude, or a simulated writer that calls
nobody, drafts it, and the platform keeps the draft and each person's copy. The
server holds a run to these limits:

- It is only for an organisation the super administrator has allowed, and for
  at most 10 active people, each with an address on a reserved domain
  (`.example`, `.test`, `.invalid`, `.localhost`): made-up people, no real
  mailbox.
- Nothing is sent before a person has approved the draft and ticked that the run
  is authorised.
- No email leaves the computer. The messages go to a demo inbox in the console,
  and their link opens one fixed page of ours that answers on this computer
  only. No page is cloned.
- What does leave is the request for a draft, to Anthropic. The platform puts no
  person's name, address or score in it (`SECURITY.md`, section 5), and
  `AI_DRAFTS=off` stops it.

Three safety properties are enforced in code, not just policy:

- **What a target types is not sent by our pages, nor kept.** Our landing page
  and the beacon script tell that something happened: its kind, its time and,
  for a stay on the page, the seconds. No field of the page has a name, so the
  form is sent empty. The beacon, GoPhish's webhook and sync, and a local run
  keep that, and where it came from. A sent form is recorded as sent, with at
  most one more yes or no, `breached`: whether the password is known from a
  leak. A script that sends events can say so; no page in this repository makes
  that check. A CSV file with a column of exactly a credential's name
  (`password`, `token`, ...) is refused; a column it does not know,
  `user_password` too, is dropped.
  **One part is yours, not the code's:** a script that sends events through the
  API may attach data to one (`event_metadata`). A field in it is refused when
  its name is or holds a credential's word (`password`, `otp`, `token`, `card`,
  ...), however deep it stands: `user_password`, `smsOTP`, and harmless names
  such as `token_count` and `card_id` too. Data more than 6 levels deep, with
  more than 200 names and list entries, or with a name longer than 100
  characters, is refused as well. Fields under other names are kept as sent. A
  field beside the event's own that the API does not know, `password` too, is
  dropped without a word: the answer is a 200. Such a script must never send
  anything a person typed.
- **Tenant isolation + RBAC.** Every organisation's data carries its `tenant_id`;
  every endpoint that reads it is authenticated, role-scoped, and
  tenant-filtered. The two ingestion endpoints and a local run's landing page
  take events without a sign-in, and answer nothing about anyone.
- **Directory sync reads metadata only.** Entra ID and LDAP pull name, email,
  department, title, and office - never anyone's password.

## What's built

| Area | Contents | Status |
|---|---|---|
| Scoring engine | HRS + Susceptibility Index + Org-Risk overlay; depth-, difficulty- and time-aware, fully explainable | Done |
| Ingestion | signed GoPhish webhook, metadata-only landing beacon, read-only sync | Done |
| Directory sync | Microsoft Entra ID (Graph) **and** on-prem Active Directory (LDAP) - metadata only | Done |
| GoPhish control | build groups from the roster, launch / schedule / complete / delete campaigns - authorization gate + audit | Done |
| Operator console | React/Vite - dashboards, people, trends, management, integration | Done |
| Local runs (Phase 9c) | a prototype on one computer: the super administrator's **AI provider** page (the Claude key, the model, the caps), an email drafted by Claude or by the labelled simulated writer, its approval, send and halt, a demo inbox, our own landing page and a live trace; `Start-Demo.bat` starts it on a demo database of its own | Prototype |
| Remediation portal | separate FastAPI service - non-skippable training, exams, policies, an escalation engine, and outbound ticketing | Done |
| Security | dedicated hardening pass - headers/CSP, cross-tenant guard, CSV-formula escaping, upload caps, HTML sanitiser, SSRF checks, fail-closed, rate limiting, encryption at rest for every integration secret, server-side httpOnly-cookie sessions in the console and the portal (revocable; 30-minute idle, 8-hour limit) with session-bound CSRF, least-privilege per-tenant service tokens | Done |
| Platform | Alembic migrations, configurable HRS, Docker/Postgres option, CI, LICENSE | Done |

**Tested:** **119 automated tests pass** (93 backend + 26 portal) plus a ten-scenario
score-sanity gate; `pip-audit` and `npm audit` report no known vulnerabilities.
Both frontends build clean.

## Services & ports

| Service | Port | Launch script |
|---|---|---|
| Backend API | 8000 | `run_api.bat` |
| Operator console (React) | 5173 | `run_web.bat` |
| Awareness & Remediation Portal | 8100 | `run_portal.bat` |
| GoPhish (separate delivery tool) | 3333 | `run_gophish.bat` (optional) |

`Start-PhishAwareness.bat` starts all of them together.

## Manual setup (macOS / Linux, or without the one-click script)

Backend - SQLite, nothing to install:

```bash
cd backend
python3.12 -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements-dev.txt
uvicorn app.main:app --reload            # API on :8000
```

Remediation portal - reuses the same dependencies:

```bash
cd portal
python -m pip install -r requirements.txt
export PA_BASE_URL=http://127.0.0.1:8000
uvicorn app.main:app --port 8100         # portal on :8100
```

Frontend:

```bash
cd frontend
npm install
npm run dev                              # console on :5173
```

Prefer Postgres over SQLite? Copy `.env.example` to `.env`, fill in the required secrets, then `docker compose up --build`.

**Packaging a submission.** Zipping the project folder sweeps up `.venv`,
`node_modules`, `.git` and the local databases (~111 MB). Export the tracked
tree instead (a list in the script names the few files it leaves out):

```powershell
.\make-submission.ps1
```

## API (v1)

Auth: a sign-in has **two steps**. `POST /api/v1/auth/login` (OAuth2 password
form; `username` = email) signs nobody in - it answers what comes next: the
code from the person's authenticator app (`POST /auth/login/code`; a recovery
code works too) or, for an account without an authenticator, setting two-step
sign-in up (`POST /auth/totp/start`, then `/auth/totp/confirm`, which also
shows the ten recovery codes once). The unfinished sign-in travels in two
cookies of its own and lasts minutes. The second step starts a
**server-side session**: its random token lives only in an httpOnly cookie
(`__Host-` prefixed in production) and the server keeps only a keyed hash of it.
It ends after 30 minutes without a request, 8 hours after sign-in, on
`POST /auth/logout`, when the same person signs in again elsewhere, or when the
account's password or access changes - a 401 then says why
(`{"detail", "code"}`). Cookie-authenticated mutations require the
`X-CSRF-Token` value bound to that session. Scripts use **service tokens**
(per organisation, scoped, shown once, 1-year default - see
`docs/GoPhish_Integration.md` section 4). The portal's admin sign-in uses
`POST /auth/verify` - password and code in one call (a portal admin session,
never a console one) - and, before a portal administrator resets an
employee's two-step sign-in, `POST /auth/portal-session/step-up` (the
administrator's own code, checked on their account). A signed-in person changes their own two-step sign-in
under `/auth/two-step`, and an administrator resets a lost one with
`POST /tenants/{t}/manage/users/{id}/reset-two-step`; both want a fresh code
of the acting person's own authenticator - changing the app of a lost phone also takes one of the
person's own recovery codes (see `docs/Administration.md`). All
`/tenants/{id}/...` routes are session + RBAC + tenant-scoped; the two public
ingestion endpoints are secret-gated.

| Group | Representative endpoints |
|---|---|
| Auth | `POST /auth/login` - `/auth/login/{state-code-cancel}` - `/auth/totp/{start-confirm}` - `POST /auth/logout` - `GET /auth/session` - `POST /auth/session/keepalive` - `/auth/two-step` (+ `/recovery-codes`, `/replace/{start-confirm}`) - `POST /auth/verify` and `POST /auth/portal-session/step-up` (portal) |
| Dashboards | `GET /tenants/{t}/dashboard/{summary-departments-campaigns-employees-employees/{id}-trend}` - `POST /tenants/{t}/dashboard/campaigns/seen` (Campaign alerts: what this account was shown) |
| Management | `/tenants/{t}/manage/{campaigns-employees-users}` - CSV import/export - `/settings` |
| Directory sync | `/tenants/{t}/manage/integration/directory/{entra-ldap}` - test - preview - import |
| GoPhish control | `/tenants/{t}/manage/gophish/{config-status-campaigns-sync-group-launch-complete-delete}` |
| Portal signals | `/tenants/{t}/portal/employees` - read scores - risk-floor - in-person mark |
| Ingestion (public) | `POST /integrations/gophish/webhook` - `POST /integrations/beacon/events` |

The authoritative, always-current list is the interactive OpenAPI at `/docs`. Roles:
`super_admin`, `org_admin`, `operator`, `dept_viewer` (restricted to their department).

## The scoring model

Three layers plus two secondary metrics and an org overlay. Every constant lives in
`backend/app/scoring/constants.py` for easy re-calibration.

1. **Compromise Depth (CD)** - cumulative points for how far a target went in one
   campaign (opened 2, clicked 15, dwell 5, field-focus 5, typed 10, submitted 30,
   download 15, chatbot up to 30, disclosure 15), capped at 100. Reporting is
   protective: before a click it zeroes the campaign and applies a small negative
   credit; after a click it damps depth to 40%.
2. **Tier coefficient** - `r = CD x T`. The headline **HRS** uses a *severity*
   weighting (Tier-3 hardest lure = 1.6, most dangerous to fall for). The secondary
   **Susceptibility Index** re-weights the same events *inverted* (Tier-1 easiest
   lure = 1.4) - "how easily fooled" - surfacing a different population.
3. **Decayed aggregate** - a 180-day half-life, normalised to 0-100 and banded
   (Low / Moderate / High / Critical). A per-employee `risk_floor` set by the portal
   can raise - never lower - the score for freshly-onboarded staff.

Secondary: **Penetration ratio** = depth reached / deepest reachable for that vector.
Overlay: **Org-risk** = `HRS x role_sensitivity` (Exec 2.0 ... Staff 1.0), kept
*separate* from the individual HRS so titles prioritise attention without penalising
people.

## Documentation

| Doc | What it covers |
|---|---|
| `docs/00_START_HERE.html` | clickable index of everything below |
| `docs/PhishAwareness_Report.docx` / `.pdf` | full technical report (26 pp) |
| `docs/PhishAwareness_Deck.pptx` | defence slide deck (25 slides) |
| `docs/PhishAwareness_Executive_Summary.docx` | plain-language summary |
| `docs/PORTAL_GUIDE.md` | the Awareness & Remediation Portal |
| `docs/ACCESSIBILITY.md` | accessibility of the console and the portal - how they were tested, the known limits |
| `docs/INTEGRATIONS_GUIDE.md` | directory sync (Entra/LDAP) + GoPhish control |
| `SECURITY.md` | the secure-coding review and hardening |
| `docs/Administration.md` | admin, migrations, calibration |
| `docs/Evaluation.md` | evaluation plan & results |
| `docs/Capstone2_Spec.md` | the locked design spec |

## Repository layout

```
setup.bat / setup.ps1        one-click Windows install (Python, Node, GoPhish, deps)
Start-PhishAwareness.bat     launch API + console + portal (+ GoPhish)
backend/app/
  scoring/       constants.py engine.py service.py persist.py   the model
  synthetic/     generator.py                                    synthetic events
  db/            base.py models.py                               schema
  api/           routes*.py security*.py schemas.py uploads.py ratelimit.py
  integrations/  gophish_webhook.py gophish_sync.py gophish_admin.py
                 entra.py ldap_dir.py beacon.py                  webhook / sync / directory
  tests/         93 backend tests
backend/eval/    scenarios.py tracking_accuracy.py email_realism.py
backend/migrations/   Alembic migrations
frontend/src/    App.jsx api.js components/*.jsx                 React console
portal/app/      main.py routes_admin.py routes_employee.py      remediation portal
                 remediation.py ticket.py pa_client.py static/   (26 portal tests)
instrumentation/ beacon.js example_landing.html
docs/            report, deck, summary, guides, diagrams
.github/workflows/ci.yml     docker-compose.yml     SECURITY.md
```
