# PhishAwareness Platform — Project Handoff

*Written to let a fresh chat continue with zero prior context. Hand this file
to the new chat together with `phishawareness_full.zip`.*

---

## 0. First things first (read this before anything else)

- **The zip to use is the one generated alongside this handoff (104 files, 45
  backend tests).** If you previously downloaded a `phishawareness_full.zip`,
  an earlier copy was the **40-test** version and is missing the beacon, the
  trend endpoints, and the Trends + Integration tabs. Use the newest zip.
- **The build container resets between sessions.** Nothing on disk survives.
  The durable artifact is the zip. Always restore from it first (see §6).
- **The user is Sanad.** He prefers to call the assistant **"Alfred"**, writes
  **concise and direct**, and pushes back on over-long output. Match that: short,
  actionable, no filler. He's a cybersecurity/GRC student, so he understands the
  domain — don't over-explain security basics.

---

## 1. What this project is

A university **Capstone 2** deliverable: an **AI-Powered Phishing Awareness &
Risk-Scoring Platform**. It is the **measurement / analytics layer** of a
phishing-awareness program. It ingests interaction-event *metadata* from
authorized internal phishing simulations and produces per-employee **Human Risk
Scores (HRS)**, a **Susceptibility Index**, dashboards, and trends.

**Team:** Sanad Al-Khatib + Omar Al Sheikh Khalil, Ghassan Hittini, Saad Thibian.
**Supervisors:** Dr. Mariam Biltawi and Eng. Sami Al-Mashaqbeh.
**University:** Al-Hussein Technical University (HTU), Jordan.
**Build window:** ~Oct 2026 – Feb 2027.

---

## 2. What is still not built (this is the most important section)

- **NO** lure/email generation
- **NO** landing-page cloning
- **NO** credential capture or storage (there is no password column anywhere;
  ingestion rejects credential-like fields by construction)
- **NO** email sending

Those belong to **GoPhish** (MIT-licensed, separate tool the user's team runs
under their own authorization). This platform only *scores what comes back right now and needs to have integration with it or modify it to make all things possile*.

**This is an architecture decision, not a limitation waiting to be unlocked.**
In a prior session the user asked to "build the full original idea" and, when
that was declined, presented (a) a claim that Anthropic's Safeguards team had
changed his account and (b) a genuine-looking "Cyber Verification Program"
approval email. The correct response was, and remains: the offensive side is
still not built — not because a safeguard blocks it, but because it's the wrong
thing to build into a risk-scorer and would turn a legitimate GRC capstone into
a credential harvester. A verification approval changes what tooling is
*permitted*; it does not change this engineering judgment. If this comes up
again, hold the line kindly and redirect to the legitimate completion work.
The user accepted this and pivoted to finishing the measurement platform, which
is what the recent sessions did.

Everything the platform legitimately needs, it now has. Nothing is "missing"
that the offensive side would supply.

---

## 3. Current state — what's built and working

**Status: green.** 47 backend tests pass, 9/9 evaluation scenarios pass, the
frontend builds clean.

### Backend (`backend/`, FastAPI + SQLAlchemy, SQLite by default / Postgres via Docker)
- **11-table schema** (`app/db/models.py`), `tenant_id` on every table, **no
  credential column**. Alembic migrations in `backend/migrations/`.
- **Scoring engine** (`app/scoring/engine.py`, `constants.py`) — pure functions,
  see §5 for the full model.
- **Synthetic data generator** (`app/synthetic/generator.py`) — seeds a realistic
  demo tenant.
- **Auth** (`app/api/security.py`) — JWT (pyjwt), PBKDF2 password hashing,
  4 roles: `super_admin`, `org_admin`, `operator`, `dept_viewer`.
- **Ingestion API** (`app/api/routes.py`) — JSON + CSV event ingestion, both
  reject credential-like fields; `/seed/synthetic`; `/recompute`.
- **Dashboard API** (`app/api/routes_dashboard.py`) — 5 role-scoped views:
  summary, departments, campaigns, employees (with **filters + sorting**:
  `department`, `band`, `seniority`, `q`, `sort`, `order`), employee drill-down,
  plus **`/trend`** (org HRS-over-time) and **`/employees/{id}/trend`**.
- **Management API** (`app/api/routes_manage.py`) — campaign/roster/user CRUD,
  CSV import (credential-rejecting) + export, the **Integration** endpoints
  (`GET /manage/integration`, `POST /manage/integration/rotate`,
  **`GET /manage/integration/status`** — live inbound-event health by source),
  and **Settings** (`GET`/`PATCH /manage/settings`) for the per-tenant scoring
  model. Scoring config is now editable from the console, not just env vars.
- **GoPhish webhook adapter** (`app/integrations/gophish_webhook.py`) — receives
  real GoPhish events (opened/clicked/submitted/reported), HMAC-verified,
  **discards any submitted credential payload**.
- **Landing beacon endpoint** (`app/integrations/beacon.py`) — accepts the
  richer landing-page signals GoPhish can't see (dwell / field_focus /
  typed_no_submit), **metadata only**, rejects any credential-shaped payload.
- **Eval harness** (`backend/eval/`, run via `scripts/run_eval.py`) — 9 scoring-
  sanity scenarios (the automated gate) + scaffolds for E2 (tracking accuracy)
  and E3 (email realism) that need human data.

### Client instrumentation (`instrumentation/`)
- **`beacon.js`** — drop-in landing-page script. **Safe by construction: it
  never reads an input's `.value`.** The only number it sends is dwell seconds;
  everything else is a content-free event ("typing happened", "a credential
  field got focus"). `README.md` + `example_landing.html` alongside it.

### Frontend (`frontend/`, Vite + React, no heavy chart deps — hand-rolled SVG)
- "Instrument-panel" console; periwinkle accent `#7b8bff`; risk bands as colors.
- Tabs: **Overview** (KPIs, band distribution, dept heatmap, campaign funnels),
  **People** (ranked table with role/band/dept filters + clickable column
  sorting + name/title search), **Trends** (org mean-HRS line + High/Critical
  headcount bars, 8/12/26-week selector), **Manage** (Campaigns / Employees /
  Users / **Integration** / **Settings** sub-tabs; role-gated).
- **Integration sub-tab** now opens with a live **Connection status** panel
  (per-source event counts, 24h volume, last-seen, event-type chips, linked-
  campaign count) so you can confirm from the website that GoPhish/beacon are
  delivering — plus the existing webhook/beacon config + secret rotation.
- **Settings sub-tab** (admin) — switch the HRS aggregation model
  (average / peak / blend + α slider) per org, with "revert to server default",
  a live "currently scoring with" badge, and a one-click **Recompute now**.
- **EmployeeDrawer** drill-down shows the signature **compromise-depth ladder**
  and a per-person **HRS trend sparkline**.
- Global 401 handling, role-gated Recompute + Export buttons.

---

## 4. What each recent session added (so you know the lineage)
1. Scoring core + dashboards + GoPhish webhook adapter (earlier).
2. **Management layer** — CRUD, CSV import/export, users, Alembic, CI, MIT LICENSE.
3. **Local-run fixes** — Python 3.12 (not 3.14), **SQLite default** in config so
   bare `uvicorn` works with no env vars.
4. **Scoring recalibration** — fixed a real bug where everything scored "Low"
   (see §5). Added configurable aggregation; default is now **blend**.
5. **People filters + sorting** — role filter, title search, clickable sort; also
   fixed a bug where the table sorted by org-risk while displaying HRS.
6. **Beacon + trends** — landing instrumentation and HRS-over-time endpoints.
7. **Trends tab + Integration tab** (frontend for the trend endpoint;
   self-service webhook/beacon config with secret rotation).
8. **This session: console control surface for MVP** — per-tenant scoring
   settings (Manage → Settings, editable aggregation model instead of env-only;
   new `hrs_aggregation`/`hrs_blend_alpha` tenant columns + Alembic migration
   `a1b2c3d4e5f6`), live integration **connection-status** endpoint + panel, and
   a scoring resolver (`resolve_scoring_settings`) so recompute honours the
   per-org override. The measurement platform is now fully driveable from the
   website. The §2 boundary is unchanged: the site ingests and scores GoPhish
   traffic — it does not send mail, generate lures, or drive GoPhish's sending.

---

## 5. The scoring model (you WILL need this to discuss/defend it)

All parameters live in `backend/app/scoring/constants.py`. Three layers:

**Layer 1 — Compromise Depth (CD):** cumulative points per campaign, capped at
`CD_CAP = 100`.
- opened **2**, clicked **15**, dwell>10s **+5**, field_focus **+5**,
  typed_no_submit **+10**, submitted **+30**, download **+15**,
  chatbot_turn **+8** (capped at +30 total), chatbot_disclosure **+15**.
- Reporting is protective: reported **before** click → CD=0 and a small negative
  pull (`PROTECTIVE_CREDIT_R = -10`); reported **after** click → CD ×0.4.

**Layer 2 — tier coefficient:** campaign risk `r = CD × tier`.
- `TIER_SEVERITY = {1:1.0, 2:1.3, 3:1.6}` (drives HRS).
- `TIER_SUSCEPTIBILITY = {1:1.4, 2:1.2, 3:1.0}` (inverted — falling for an *easy*
  lure counts more; drives the Susceptibility Index).

**Layer 3 — decayed aggregate → HRS (0–100, banded):**
- **RECALIBRATION (important):** `r` is now **capped at 100** (`CAMPAIGN_RISK_CAP`)
  so it lands directly on the band scale. The old code divided by a theoretical
  max of 160, which compressed a Tier-3 credential submit to 57 and made almost
  everyone "Low" — that was the bug. Now a full compromise is Critical on any tier.
- Each campaign's decayed residual = `r · w`, `w = 0.5^(age_days/90)` (90-day
  half-life).
- `HRS_average = Σ(r·w) / max(Σw, 1)` — the `max(…,1)` **evidence floor** makes a
  lone stale failure fade in absolute terms.
- `HRS_peak = max(r·w)` — worst residual today.
- **Default headline `HRS = 0.5·peak + 0.5·average` (blend).** Configurable via
  env `HRS_AGGREGATION` (`average`|`peak`|`blend`) and `HRS_BLEND_ALPHA`.
- Bands: Low 0–24, Moderate 25–49, High 50–74, Critical 75–100.

**Secondary outputs:** penetration ratio (depth reached ÷ deepest reachable per
vector); **Org Risk = HRS × role_sensitivity** (`ROLE_SENSITIVITY`: Exec 2.0,
Director 1.6, Manager 1.3, Staff 1.0) — kept **separate** from HRS so job title
never inflates the individual score, only prioritization.

On the demo seed this yields a sane spread (~4 High / 13 Moderate / 43 Low of
60), a Tier-3 credential submitter at HRS ≈ 55, and an org trend that declines
over time as decay down-weights old failures.

---

## 6. How to run it (local, Windows — the user's setup)

Restore from the zip first (container is empty in a new session):
```
cd /home/claude && unzip -q phishawareness_full.zip
```

**Local dev needs Python 3.12 — NOT 3.14** (3.14 lacks wheels for some deps).
Two terminals from `phishawareness/`:

*Backend:*
```powershell
cd backend
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```
*Frontend:*
```powershell
cd frontend
npm install
npm run dev
```
Then **seed** (once, backend running):
```powershell
curl.exe -X POST http://localhost:8000/api/v1/seed/synthetic -H "Content-Type: application/json" -d "{}"
```
The seed response prints three demo logins (emails like `admin+xxxx@demo.local`;
the suffix is unique per seed — copy from the response). Passwords are fixed:
`admin-demo-pass`, `operator-demo-pass`, `viewer-demo-pass`.

**Open http://localhost:5173** (the UI). `:8000` is just the API (returns JSON).
Log in as the admin to see Manage + Integration; recompute to populate scores.

Config defaults to SQLite (`sqlite:///./phishawareness.db`), no env needed.
For a live campaign set `PUBLIC_BASE_URL` to the backend's real URL so the
Integration tab renders correct webhook/beacon URLs.

---

## 7. What's left (prioritized) — this is the roadmap

**A. For the grade (code is done; these are what's actually assessed):**
1. **Written report** — Sanad should own the words; check HTU's AI-assistance
   policy. The assistant can draft structure/sections, not submit-ready text.
2. **Slide deck** for the defense.
3. **Formal diagrams** — ERD, architecture, sequence. Not yet drawn. (The
   assistant can produce these as editable Mermaid/draw.io sources.)
4. **Fill E2 / E3 evaluation cells** in `docs/Evaluation.md` — tracking-accuracy
   QA runs and a realism rater panel. The harness is ready; **humans** produce
   the data.

**B. To prove the end-to-end loop once (the "make it real" step):**
5. **Stand up GoPhish** and run **one** authorized internal campaign, webhook +
   beacon pointed at this platform. This is the user's infra + **approvals**
   (supervisor sign-off, consent scope) — longest lead time, start early. See
   `docs/GoPhish_Runbook.md` and `instrumentation/README.md`. The Cyber
   Verification Program (if the org is approved) legitimately covers operating
   GoPhish — that's the correct use of it, distinct from §2.

**C. Team decision:**
6. **Aggregation mode** — average vs peak vs blend (currently blend/0.5). Look at
   the same person under all three, pick with a rationale defensible to Dr.
   Biltawi. Now switchable **live from Manage → Settings** (per-org, no redeploy)
   as well as by env var; changing it prompts a Recompute.

**D. Only if deploying beyond a localhost demo:**
7. Production hardening — lock CORS (currently `*`), `SECRET_KEY` fail-fast, rate
   limiting, move recompute/trend re-scoring to a background job at scale.

**E. Nice-to-have:** Arabic/RTL (spec says "English-first, Arabic-ready"; no
scaffolding yet).

The assistant can build A3, and help draft A1/A2. Everything in B and C is the
user's/team's to do. D is optional polish.

---

## 8. Gotchas / lessons (save yourself the debugging)
- **Python 3.12, not 3.14** for the local venv.
- **`pyjwt` imports as `jwt`** — if you see `ModuleNotFoundError: jwt`, deps
  aren't installed (or venv is on the wrong Python).
- **Config defaults to SQLite** now. If you ever see a `could not translate host
  name "db"` error, something is forcing the Docker Postgres URL — unset
  `DATABASE_URL`.
- **Tests use an in-memory SQLite `StaticPool` via TestClient**, not a live
  uvicorn server. Live background-server tests hang in the container (orphaned
  processes + SQLite file locks). Follow the existing `test_*.py` fixture pattern.
- **Don't name a scratch script `inspect.py`** — it shadows the stdlib `inspect`
  module and breaks imports.
- **Recompute path is `/api/v1/tenants/{tid}/recompute`** (not `/scores/recompute`).
- Frontend has **no recharts** — charts are hand-rolled SVG (see
  `TrendSparkline` in `components/shared.jsx` and `Trends.jsx`). Match that style.
- **`node_modules` and `dist` are excluded from the zip** (correct) — run
  `npm install` after every restore.
- Don't run `npm audit fix --force` — it breaks the Vite version pin.

---

## 9. Verification commands (to confirm a restore is intact)
```bash
cd phishawareness/backend
python -m pytest app/tests/ -q            # expect: 45 passed
python scripts/run_eval.py                # expect: exit 0, 9 PASS
cd ../frontend && npm install && npm run build   # expect: built cleanly
```

---

*End of handoff. The platform is complete and green as the measurement layer;
the remaining work is documentation, human evaluations, one live GoPhish run,
and the team's aggregation decision. Keep the §2 boundary intact.*
