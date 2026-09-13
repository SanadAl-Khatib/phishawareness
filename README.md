# AI-Powered Phishing Awareness & Risk-Scoring Platform

Capstone 2 — measurement & analytics layer, full stack.

This repository is the **risk-scoring and analytics half** of the platform:
the schema, the multi-layer scoring engine, a synthetic event generator,
an ingestion + dashboard API with role-based access, a React operator
console, and an evaluation harness. It consumes phishing-simulation
*interaction events* and turns them into per-employee risk analytics.

## Scope (read this first)

This codebase is deliberately the **measurement layer only**. It does
**not** generate phishing lures, clone login pages, capture credentials,
or send email. Those belong to the simulation engine, which for this
project is an existing, purpose-built, authorised-simulation tool
(**GoPhish**, MIT-licensed) plus the team's own consented sending setup.
This layer receives the *events* a simulation produces (opened, clicked,
submitted, reported, …) and scores them.

Two safety properties are enforced in code, not just policy:

- **No credential ever enters the system.** There is no password/secret
  column anywhere in the schema. On a form submission we record only two
  booleans: `submitted` and `breached` (the latter from an in-browser
  HIBP k-anonymity check). The ingestion API actively **rejects** any
  event or CSV column that looks like a credential (`password`, `otp`,
  `token`, …) — see `backend/app/api/schemas.py` and the CSV handler.
- **Tenant isolation + RBAC.** Every domain table carries a `tenant_id`;
  every read/write endpoint is authenticated and role-scoped, and a
  departmental viewer only ever sees their own department's data.

## What's built

| Stage | Contents | Status |
|------:|----------|--------|
| 1 | Repo scaffold, Docker/Postgres, 11-table schema | ✅ |
| 2 | Scoring engine (all four metrics + explainability) + synthetic generator | ✅ |
| 3 | Ingestion API (JSON + CSV, credential-rejecting) | ✅ |
| 4 | Auth (JWT, 4 roles) + role-scoped dashboard API (5 views) | ✅ |
| 5 | React operator console (Vite) | ✅ |
| 6 | Evaluation harness (score-sanity, tracking-accuracy, realism) | ✅ |
| 7 | Management layer — campaigns, roster + CSV import, users, CSV export | ✅ |
| + | GoPhish adapter, configurable HRS, Alembic migrations, CI, LICENSE | ✅ |

**Tested:** 39 backend tests pass (scoring, API/auth/RBAC, eval, GoPhish
adapter, and management) and all 9 score-sanity scenarios pass. The frontend
builds clean via Vite.

Admin/roster/user management, CSV export, score calibration, and migrations
are documented in **`docs/Administration.md`**. To connect a real simulation
engine, see **`docs/GoPhish_Integration.md`**. For the evaluation methodology
and results, see **`docs/Evaluation.md`**.

## Quick start

### 1. Backend + Postgres (Docker)

```bash
cp .env.example .env          # set SECRET_KEY
docker compose up --build     # API on http://localhost:8000  (docs at /docs)
```

Or locally against SQLite, no database to install:

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
export DATABASE_URL="sqlite:///./dev.db"
uvicorn app.main:app --reload
```

### 2. Frontend (React console)

```bash
cd frontend
npm install
npm run dev                   # http://localhost:5173 (proxies /api to :8000)
```

Open the app, click **Create demo organization** (seeds 60 synthetic
employees + 8 campaigns and computes scores), then sign in as any of the
three demo roles it shows you. That's the whole loop with no external
parts.

### See the pipeline with no server at all

```bash
cd backend
python scripts/run_synthetic.py 60 8    # generate org, score, print distribution
python scripts/run_eval.py              # score-sanity + tracking + realism evals
python -m pytest app/tests -q           # 28 tests
```

## API (v1)

Auth: `POST /api/v1/auth/login` (OAuth2 password flow; `username` = email)
returns a bearer JWT. All tenant endpoints require it.

| Method & path | Role | Purpose |
|---|---|---|
| `GET  /health` | — | liveness |
| `POST /api/v1/seed/synthetic` | dev-only | seed a demo tenant + demo users |
| `POST /api/v1/tenants/{tid}/events` | operator/admin | ingest JSON event batch |
| `POST /api/v1/tenants/{tid}/events/csv` | operator/admin | ingest events from CSV |
| `POST /api/v1/tenants/{tid}/recompute` | operator/admin | recompute & cache scores |
| `GET  /api/v1/tenants/{tid}/dashboard/summary` | any | org KPIs + band distribution |
| `GET  /api/v1/tenants/{tid}/dashboard/departments` | any | department heatmap |
| `GET  /api/v1/tenants/{tid}/dashboard/campaigns` | any | per-campaign funnel |
| `GET  /api/v1/tenants/{tid}/dashboard/employees` | any | ranked employee list |
| `GET  /api/v1/tenants/{tid}/dashboard/employees/{eid}` | any | drill-down + breakdown |
| `POST /api/v1/tenants/{tid}/campaigns/{cid}/link` | operator/admin | link a GoPhish campaign id |
| `GET/POST/PATCH/DELETE .../manage/campaigns` | operator/admin | campaign management |
| `GET/POST/PATCH/DELETE .../manage/employees` (+ `/import`) | operator/admin | roster management + CSV import |
| `GET/POST/PATCH/DELETE .../manage/users` (+ `/reset-password`) | org_admin | console user management |
| `GET  .../manage/export/employees.csv` | any (dept-scoped) | export risk scores as CSV |
| `POST /api/v1/integrations/gophish/webhook` | signed | receive GoPhish events (see integration guide) |

Roles: `super_admin`, `org_admin`, `operator`, `dept_viewer` (restricted
to their department). CSV columns:
`campaign_id,employee_id,event_type,value,breached,occurred_at` (last three
optional). Sample: `backend/data/sample_events.csv`.

## The scoring model

Three layers plus two secondary metrics and an org overlay. Every constant
lives in `backend/app/scoring/constants.py` for easy re-calibration.

1. **Compromise Depth (CD)** — cumulative points for how far a target went
   in one campaign (opened 2, clicked 15, dwell 5, field-focus 5, typed 10,
   submitted 30, download 15, chatbot up to 30, disclosure 15), capped at
   100. Reporting is protective: before a click it zeroes the campaign and
   applies a small negative credit; after a click it damps depth to 40%.
2. **Tier coefficient** — `r = CD × T`. The headline **HRS** uses a
   *severity* weighting (Tier-3 hardest lure = 1.6, most dangerous to fall
   for). The secondary **Susceptibility Index** re-weights the same events
   *inverted* (Tier-1 easiest lure = 1.4) — "how easily fooled" — surfacing
   a different population and different training needs.
3. **Decayed aggregate** — `HRS = Σ(r·w)/Σ(w)` with a 90-day half-life,
   normalised to 0–100 and banded (Low / Moderate / High / Critical).

Secondary: **Penetration ratio** = depth reached ÷ deepest reachable for
that vector (cross-vector fairness). Overlay: **Org-risk** =
`HRS × role_sensitivity` (Exec 2.0 … Staff 1.0), kept *separate* from the
individual HRS so titles prioritise attention without penalising people.

## Repository layout

```
docs/Capstone2_Spec.md                          ← the locked design spec
docs/Administration.md                           ← admin, migrations, calibration
docs/GoPhish_Integration.md                      ← connect the simulation engine
docs/Evaluation.md                               ← evaluation plan & results
backend/app/
  scoring/     constants.py engine.py service.py persist.py   ← the model
  synthetic/   generator.py                                   ← fake events
  db/          base.py models.py                              ← schema (11 tables)
  api/         schemas.py routes.py security.py               ← ingestion + auth
               routes_auth.py routes_dashboard.py             ← login + 5 views
               routes_manage.py                               ← campaigns/roster/users/export
  integrations/ gophish_webhook.py + beacon.py                 ← GoPhish adapter + landing beacon
instrumentation/ beacon.js + example_landing.html               ← metadata-only landing instrumentation
  tests/       test_scoring/api/eval/integrations/manage.py   ← 45 tests
backend/eval/  scenarios.py tracking_accuracy.py email_realism.py
backend/migrations/  env.py versions/                         ← Alembic
backend/scripts/  run_synthetic.py  run_eval.py
frontend/src/  App.jsx api.js styles.css components/*.jsx     ← React console
.github/workflows/ci.yml   docker-compose.yml   LICENSE
```

## Evaluation

`python backend/scripts/run_eval.py` runs three evaluations:

- **Score-sanity** (automated gate): 9 scripted scenarios with expected
  orderings — depth monotonicity, tier severity, susceptibility inversion,
  submitted-T1 > clicked-T3, reporting protective, recency decay,
  penetration fairness, org-overlay separation, band boundaries. Fails the
  process on any regression, so it's safe to re-run after tuning constants.
- **Tracking accuracy** (scaffold): precision/recall/F1 of captured vs
  ground-truth events. Drop in logs from scripted QA runs to validate your
  simulator's tracker.
- **Email realism** (scaffold): aggregates a blind rater panel
  (`backend/eval/templates/realism_ratings_template.csv`) into mean realism,
  detection rate, and false-alarm rate.

## Two calibration notes to review together

Both stem from HRS being a *decay-weighted average* per the locked spec —
they're faithful to the formula, not bugs, but worth a decision before the
model is presented:

1. **Distribution skews Low.** One severe failure is diluted by campaigns a
   person ignored, so most people sit in Low. If you'd rather a single
   credential submission stand out, the headline could lean toward
   peak/recent risk instead of a pure average.
2. **A lone campaign doesn't decay.** The `Σ(r·w)/Σ(w)` ratio cancels the
   weight when there's only one campaign, so an employee's single old
   failure stays at full value until newer evidence arrives. Reasonable
   ("no newer evidence, so the old evidence stands"), but if you want scores
   to fade toward a neutral baseline over time regardless, that's a change
   to make deliberately.

Every knob is in `constants.py`; nothing downstream hard-codes them.

## The phishing engine (out of scope here, by design)

Use **GoPhish** (MIT) for authorised simulation sending and tracking, or the
team's own consented setup. The included adapter
(`/api/v1/integrations/gophish/webhook`) receives GoPhish's event webhooks
and feeds them into the scoring pipeline, **discarding any captured
credential payload** — it records only that a submission occurred. Full
setup, event mapping, and hardening steps are in
**`docs/GoPhish_Integration.md`**. This platform scores real events exactly
the way it scores the synthetic ones.
