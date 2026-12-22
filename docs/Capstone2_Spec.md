# AI-Powered Phishing Awareness & Risk Scoring Platform
## Capstone 2 - Locked Build Specification

**Status:** Planning complete. All design decisions resolved. Ready to build on the start message.
**Team:** Sanad Al-Khatib - Omar Al Sheikh Khalil - Ghassan Hittini - Saad Thibian
**Supervisors:** Dr. Mariam Biltawi - Eng. Sami Al-Mashaqbeh
**Institution:** Al-Hussein Technical University - B.Sc. Cyber Security & Computer Science
**Build window:** Oct 2026 - Feb 2027

This document is the single source of truth. It supersedes anything scattered across planning chats. Every number below (scoring weights, coefficients, caps, thresholds) is intentionally tunable during build, but the *design* is fixed.

**The prototype as built (December 2026).** Sections 4, 6, 10 and 12 and the adapters line of section 15 say what is built. The other sections are the design, corrected where a later phase changed it; section 4 ends with a list of where the prototype differs from sections 1, 3, 5, 7, 8 and 9.

---

## 1. What we are building

A proof-of-concept platform that runs realistic, LLM-personalized phishing simulations against an organization's own people, tracks what each person does **beyond the click**, and turns that behaviour into a per-employee human risk score on an admin dashboard. The differentiators versus KnowBe4 / Proofpoint are: (1) hyper-personalized LLM-generated lures instead of static templates, (2) deep multi-stage behavioral tracking, and (3) dynamic, explainable risk scoring with two orthogonal lenses.

**Four core services (from the Capstone 1 design):**
1. **Contextual Profile Database** - org + employee data that seeds the lures.
2. **Generative AI Engine** - turns context into tiered spear-phishing emails and chatbot dialogue.
3. **Simulation Web Application** - hosts cloned landing pages / fake portals / the IT-support chatbot and logs post-click behaviour.
4. **Analytics & Risk Scoring Engine** - converts behaviour into scores and dashboards.

---

## 2. Scope for the graded defense

**In scope (build fully):** one solid, complete customer tenant - end to end - with every table carrying `tenant_id` from day one so multi-tenancy is a later flip, not a rewrite.

**Architected-in but not fully built (deferred):**
- The full two-sided SaaS (an owner/vendor control-plane managing many customer tenants). We ship a *minimal* owner console (add/list/provision a tenant, basic oversight) and design the schema for the rest.
- Outlook "Phish Alert" add-in - documented as a productization feature; the POC uses a monitored report mailbox instead.
- Arabic UI/lures - architected for, demonstrated only if time allows (see §16).

---

## 3. Data schema (Contextual Profile Database)

Three bands with graceful degradation - sparse data simply drops the target to a lower achievable tier rather than failing.

**Employee fields**

| Band | Fields |
|---|---|
| **Hard-required** | `full_name`, `email`, `department`, `job_title` |
| **Strongly recommended** (unlocks Tier 3) | `manager_email` (self-referential), `seniority_level` (Staff / Manager / Director / Exec) |
| **Optional enrichment** | `office_location`, `start_date` (tenure), `primary_tools` (e.g. "M365, Slack, SAP"), `current_projects` (free text), `phone` |

Rule: an employee with no `manager_email` **cannot** receive a manager-impersonation (Tier 3) - the system auto-falls-back to a lower tier for that person.

**Company profile**

| Band | Fields |
|---|---|
| **Required** | `org_name`, `industry`, `sending_domain`, `locale`/`language` |
| **Optional (high value)** | brand assets (`logo_url`, brand color, footer style - feeds landing-page replication), `key_contacts` (CEO/CFO/IT lead/HR lead - prime impersonation targets), `company_events` |

**Company events** (contextual hooks for lures): `title`, `description`, `date`, `tags` (e.g. "O365 migration", "open enrollment", "town hall Thu").

Data is uploaded/seeded per tenant (CSV/DB import). For the POC the "employees" are **persona mailboxes we own** (see §7).

---

## 4. Generative AI Engine (as built, December 2026)

The design named Google Gemini as the POC model. At the instructor's request the prototype uses Claude, made by Anthropic, in its place.

- **What it generates: only the email** - the subject, the sender's role, a greeting without a name, one to four paragraphs, the button's text and a sign-off, with two to five warning signs for the organisers when Claude gives them. The platform adds the person's first name, the sender line and the one link. The landing page is a fixed page of ours, and no chatbot is built (section 10).
- **POC model:** Claude Sonnet 5.5 on a new install. The super administrator can choose Claude Sonnet 5.6, Claude Opus 5.5 or Claude Opus 5.6 instead, on the console's **AI provider** page, where the install's Claude API key is saved.
- **Provider adapter:** every call goes through one package, `backend/app/ai/`. It has two providers: Anthropic's Claude, and a simulated one that calls nobody. Another hosted model, or a customer's own endpoint, would be added there; neither is built. One key serves the whole install. A key for each organisation, the "org brings its own model" story, is future work.
- **What Claude is given:** the organisation's name, industry and language, up to ten of its events, the tier, the attack vector and the run's department. They are sent as data, beside a fixed instruction to ignore any instruction inside them. The platform sends no person's name, address or score (`SECURITY.md`, section 5).
- **Refusal handling:** a hosted model may decline to write a phishing email. (a) The system prompt says what the request is: an authorised, sandboxed awareness exercise on the organisation's fictional people. (b) The API's server-side fallback is on, so another Claude model may write a draft that the first one declined; the run shows which model wrote it. (c) The code reads why an answer stopped before it reads the text: a refusal is stored as refused, with its category, and an answer cut short as failed, and neither can be approved. These take the place of Gemini's safety thresholds. A request that fails on the way (no connection, a busy service) is sent once more; a refusal is not.
- **Output check:** before a draft is kept, the rules in `backend/app/ai/gate.py` take web and email addresses, phone numbers, HTML, template braces and invisible characters out of it. A draft that is then incomplete or too long is stored as failed.
- **Offline fallback:** the simulated provider holds one fixed English email for each tier and vector and needs no internet. It is labelled "Simulated - not written by Claude" wherever it is shown. It is offered when Claude declines, fails or is turned off, and never used by itself. A local open model (Ollama) is future work.
- **Limits on use:** at most 10 people in a run; 50 drafts and 5 US dollars a day on a new install, which the super administrator can change; only the organisations the super administrator has allowed. `AI_DRAFTS=off` stops every call.

### Where the prototype differs from the other sections

A *local run* is a small exercise made on the console's **Simulations** page.

| Section | The design | The prototype |
|---|---|---|
| 1. What we are building | Lures written for each person; cloned pages, fake portals and a chatbot | One draft for a run. Its people get the same text, each with their own first name and link; in a Tier 3 run the sender is each person's own manager, and people with no manager on file get a second, Tier 2 draft. No cloned page, fake portal or chatbot |
| 3. Data schema | The company profile, the events and the optional fields, uploaded for each tenant | The demo seed (`backend/scripts/demo_seed.py`) writes the profile and the events; no screen or import edits them yet. Brand assets, key contacts and a person's optional fields are not used for a draft |
| 5. Campaign model | Five vectors, audience filters, batches, jitter and a scheduler | A local run takes `credential_harvest` or `link_only`, never `attachment_download`, `chatbot` or `mixed`. It goes to one department or to picked people, at most 10, all at once when a person sends it. No batches, jitter or scheduler |
| 7. Sending architecture | Real SMTP to a catch-all mailbox on a domain we own | A local run sends no email. Its messages go to the demo inbox, a part of the console, and its people are made up: every address is on a reserved domain (`.example`, `.test`, `.invalid`, `.localhost`). Only GoPhish reaches real mailboxes |
| 8. Landing-page auto-cloning | Any page copied by a headless browser, with templates as a fallback | One fixed sign-in page of ours, served only to a browser on the computer that runs the backend. No cloner and no template library |
| 9. Behavioral tracking | The username kept; a breach check in the browser; attachment and chatbot signals | The page keeps nothing that is typed: its fields have no name, so a sent form is empty. A local run records the click, the time on the page, a focused field, typing, that the form was sent, and the inbox's open and report. No username, no breach check, no attachment or chatbot signal |

---

## 5. Campaign model

**Difficulty tiers**
- **Tier 1 - Generic urgency:** broad templates (password reset, policy update).
- **Tier 2 - Role-based:** tailored to a department (invoices -> finance, CVs -> HR).
- **Tier 3 - Deep contextual impersonation:** mimics the user's actual manager / recent internal events (requires `manager_email`).

**Attack vectors** - a per-campaign `attack_vector` so employees can't pattern-match "our sims always look like X." Options:
- `link_only` - click is the only signal.
- `credential_harvest` - cloned login page captures submission.
- `attachment_download` - a **benign tracked file** (e.g. `Invoice_Q4.pdf`) served from our endpoint; the GET registers a download event; the file is harmless and can carry the "this was a simulation" reveal.
- `chatbot` - fake IT-support chat (§10).
- `mixed` - randomized per recipient across a single campaign.

The vector determines which landing experience loads and therefore which behavioral signals are even reachable (this interacts with scoring - see §11 penetration ratio).

**Audience & scheduling**
- Audience built by filter: random N%, full list, custom by name / department / seniority level, or select-all.
- Audience split into **batches**, each with its own send datetime.
- **Send-window jitter** - each batch is spread over minutes, not fired all at once (realism + deliverability).
- A background scheduler executes batches at their scheduled times. Admin has full control over dates/periods per batch.

---

## 6. Human review gate (as built for local runs)

- **Emails:** a run has one draft, or two in a Tier 3 run with people who have no manager on file, so each draft is read whole. An organisation administrator, an operator or the super administrator sees it as one person of the run will receive it, and approves that one draft. A draft written again needs an approval of its own. The person who made the run may approve it.
- **The send** is refused until every person's draft is approved and the sender ticks that the run is authorised. A run is sent once.
- **Landing page:** one fixed page, the same for every run, kept in the repository (`backend/app/static/sim_landing.html`). It is not approved run by run.
- **Kill switch:** **Halt** ends a running run for good, and from then on its links record nothing. **Complete** does the same at a run's normal end.

The design for larger campaigns is not built: samples for each tier and segment, approval of the pattern rather than of every email, a spot check of a random N before launch, and a full review of each cloned page. A GoPhish campaign's email and page are written and checked in GoPhish; its launch from the console asks for the same tick.

---

## 7. Sending architecture - own both ends

- Register one cheap demo domain.
- **Send from** an authenticated sender on that domain (SPF/DKIM/DMARC we control).
- Personas **receive** on a domain we control via **catch-all**, so every `persona@ourdomain` lands in one mailbox we monitor.

Because we operate the receiving mail server, delivery is guaranteed - no consumer spam filter to fight, no email provider suspending us for "phishing simulation" (most ban it by AUP). It is real SMTP end to end, and fully consented because we own every recipient.

**Productization (unchanged):** a paying customer sends from *their own* authenticated domain to *their own* employees, and allowlists the simulation sender in their mail gateway - exactly how commercial platforms operate. Sending to any domain requires **DNS TXT domain verification** first (see §12).

*Note:* email-open tracking is weak over real inboxes; we do not lean on it. All meaningful tracking (click, dwell, field interaction, download, chatbot, report) happens on **our** pages/endpoints where it is reliable.

---

## 8. Landing-page auto-cloning

Admin pastes a URL; the service replicates it. As many as they want; fully automated.

**Mechanism:** a headless browser (Playwright) loads the page, waits for render, serializes the DOM, inlines CSS/images, strips phone-home scripts, **rewrites the form to submit to our capture endpoint**, and injects our telemetry.

**Accepted caveats:**
1. Heavily JS-driven targets (Microsoft, Google) resist cloning and may look slightly off -> we keep a small **library of pre-built templates** as fallback.
2. Cloud providers may flag accounts hosting cloned login pages -> self-host the demo.
3. Every clone passes the **mandatory admin-review gate** before going live.

---

## 9. Behavioral tracking & credential handling

**Signals captured** (JS event listeners -> telemetry API):
- Click, dwell time, credential-field focus, typing-without-submit, form submission, attachment/secondary-link open, chatbot turns and disclosures.
- "Typed without submit" is logged as its own lower-weight signal (some pages capture on input, not just submit).

**Credential handling - passwords are NEVER stored (hashed or otherwise).**
- The **Pwned Passwords (HIBP) k-anonymity** check runs **in the browser**: SHA-1 the entered password client-side, send only the first 5 hash characters to HIBP, compare full suffixes locally.
- We persist **only two booleans**: `submitted = true` and `breached = true (seen N times)`.
- **Username** is stored in plaintext (not a secret).
- Delivers the "compromised-password intel" feature with zero credential-harvesting risk - a clean, defensible privacy story.

---

## 10. The IT-support chatbot vector (deferred - not built)

**Deferred.** The team decided in December 2026 that "only the email generation is done by Claude api", so the prototype has no chatbot. The scoring engine already counts a chatbot's two signals (`chatbot_turn` and `chatbot_disclosure`), so one built later would feed the scores. The design is kept below.

A fake helpdesk chat widget, LLM-driven, role-playing "IT Support" / "M365 security team." It performs live social engineering - talking the user into revealing a secret (password, MFA/OTP, security answer) through *conversation* rather than a form. Tests a deeper susceptibility than a click.

**Design:** live LLM agent (real back-and-forth), **~6-8 turn cap** (bounds runtime + API cost), goal = elicit a credential/OTP, **each meaningful turn scored** (+8, capped +30), **+15 on disclosure** of a secret.

This is a capability commercial platforms largely lack - a headline novelty of the project.

---

## 11. Scoring system

Two orthogonal outputs from the **same** event data: **HRS** (how dangerous a person is when they fall) and the **Susceptibility Index** (how easily they're fooled). Different people score high on each; they drive different training.

### Layer 1 - per-campaign Compromise Depth (CD), cumulative, capped at 100

| Signal | Points |
|---|---|
| Opened email | 2 (low - unreliable over real inboxes) |
| Clicked the link | 15 |
| Landed + dwell > ~10s | +5 |
| Focused a credential field | +5 |
| Typed into a field, no submit | +10 |
| Submitted the fake form | +30 |
| Opened/"downloaded" a lure attachment or secondary link | +15 |
| Chatbot engagement | +8 per meaningful turn (cap +30) |
| Chatbot secret/OTP disclosure | +15 |
| **Reported (protective)** | Reported before any click -> CD = 0 + protective credit. Reported after clicking -> CD x 0.4 |

### Layer 2 - tier difficulty coefficient (T), Severity view (chosen)
`T1 = 1.0`, `T2 = 1.3`, `T3 = 1.6`. Falling for the hardest, most realistic attack = highest real-world danger.
**Campaign risk:** `r = CD x T`.

### Layer 3 - decaying aggregate -> 0-100 -> band
Campaign risk `r = CD x T` is **capped at 100** - it lands directly on the band scale, and the coefficient accelerates mid-range failures toward the cap. Everything done on a sign-in page is depth 57, so `r` is 57.0 on Tier 1 and 74.1 on Tier 2, both High, and 91.2 on Tier 3, Critical. Each campaign's decayed residual is `r x w`, `w = 0.5^(age_days / 180)` (180-day half-life; 90 days until Phase 9b tuned it on the team's study of the weights, which `docs/Evaluation.md` records). A campaign's age counts from its date; a local run's from its send. Recency-weighted so improvement lowers the score:
`HRS_average = sum(r x w) / max(sumw, 1)` (the evidence floor makes a lone stale failure fade in absolute terms) and `HRS_peak = max(r x w)` (worst residual today). Default headline: `HRS = 0.5 x peak + 0.5 x average` (**blend**; `HRS_AGGREGATION` = `average` | `peak` | `blend`, `HRS_BLEND_ALPHA` tunable) - one credential submit neither hides behind a person's other campaigns nor permanently defines the person. An email a person ignored is not part of the HRS.

| Band | Range |
|---|---|
| Low | 0-24 |
| Moderate | 25-49 |
| High | 50-74 |
| Critical | 75-100 |

### Secondary metric A - Penetration Ratio
Corrects cross-campaign fairness given variable vectors (a `link_only` campaign can't reach the depth a `credential_harvest` one can):
`penetration = depth_reached / deepest_reachable_for_that_vector` - "how far did they go relative to how far they *could*."

### Secondary metric B - Susceptibility Index
Answers "who is easiest to fool," which HRS does not. Computed over the same events with **inverted** tier weighting (falling for an *easy* lure counts *more*): suggested `T1 = 1.4`, `T2 = 1.2`, `T3 = 1.0`. A person fooled by a crude Tier-1 lure scores high here even if their HRS is low - they need basic training, whereas a high-HRS/low-susceptibility person needs advanced-threat training. A campaign the person was sent and ignored (no open, no click, no report) counts as a zero here, once 7 days have passed since it was sent (Phase 9c). A local run that was completed or halted before those 7 days had passed is not counted: its people did not have the full time to react.

### Dashboard overlay - Org Risk (kept separate from individual HRS)
`Org Risk = HRS x role_sensitivity` - an exec/finance/IT-admin who fails is a bigger org problem than an intern who fails. This helps admins *prioritize* without punishing individuals for their job title (the individual HRS measures the person only).

### Explainability
Store the full per-campaign event trail. Every score decomposes into plain reasons (e.g. "High because: clicked Tier-1, typed then submitted creds, password was breached"). This is what makes admins trust the numbers and is directly what the "score sanity" evaluation checks.

---

## 12. Guardrails layer (first-class, not an afterthought)

1. **Domain verification** (not built) - the design: a tenant proves control of a domain by a DNS TXT record before any simulated phishing is sent to it. The prototype has no such check. A local run sends no email and takes only people on reserved domains, which no real mailbox can have; a real campaign goes through GoPhish, and the operator answers for its authorisation.
2. **Consented-inbox allowlist** (not built) - for the same reason. The console's GoPhish launch asks the operator to confirm that the recipients are authorised; it holds no list of inboxes that agreed.
3. **Human-in-the-loop** (built) - a person approves each draft, and a send needs the "authorised" tick (section 6).
4. **No real credential storage** (built) - the landing page's fields have no name, the server refuses a form that carries anything, and the page's script never reads what is typed.
5. **Audit log** (built) - who made a run, who asked for each draft and which model wrote it, who approved it, who sent the run and to whom, who halted or completed it, and the changes administrators make. No screen edits an entry. The database does not enforce it: whoever administers the database could change a row.
6. **Data minimization + retention + tenant isolation** (partly built) - Claude is given named fields only (section 4). A run's drafts and messages are deleted with the run, a person's messages with the person, and the daily counts of drafts and spend after 90 days. A run, its drafts and its messages belong to one tenant, and a request for another tenant's is answered as not found. The integration secrets and the Claude key are encrypted at rest; people's names, addresses and scores are not encrypted by the application, only by the disk or the database where those are.
7. **Kill switch** (built) - Halt, for a local run (section 6); a GoPhish campaign is ended with Complete in the console.

---

## 13. Roles & access

- **Super Admin** (us) - cross-tenant, control-plane.
- **Org Admin / Manager** - full control within a tenant.
- **Campaign Operator / Analyst** - create/launch campaigns, view results; no user or billing management.
- **Departmental Viewer** - read-only, scoped to their own department's scores (pairs with the dashboard's filter-by-department).

---

## 14. Evaluation plan

- **Email realism** - blind Likert ratings from peers/panel, plus a "spot the sim" test where raters try to distinguish AI lures from genuine corporate mail.
- **Score sanity** - scripted scenarios with an expected ordering; verify the algorithm produces monotonic, explainable outputs consistent with the severity choice.
- **Tracking accuracy** - scripted interaction runs performing known actions; verify every event is captured and correctly attributed to the right recipient/campaign; measure false negatives/positives.

Instrument for all three from day one.

---

## 15. Technology stack

- **Backend:** FastAPI (API-first - everything callable as an API).
- **Database:** Postgres, `tenant_id` on every table.
- **Frontend:** React.
- **Scheduler:** background job runner for batched, jittered campaign sends.
- **Adapters:** the LLM provider adapter is built (`backend/app/ai/`: Anthropic's Claude and the labelled simulated provider). The email/SMTP adapter for simulations and the landing-page cloner (Playwright) are not: the prototype uses the console's demo inbox and one fixed page.
- **Packaging:** Docker - `docker compose up` starts PostgreSQL and the backend API only (`docker-compose.yml`), and the same containers run on our domain or a cloud VM. The console (`npm run dev` in `frontend/`, or `run_web.bat`) and the Awareness & Remediation Portal (`uvicorn app.main:app --port 8100` in `portal/`, or `run_portal.bat`) run outside Docker; on Windows, `Start-PhishAwareness.bat` starts the backend, the console and the portal without Docker, on SQLite by default.
- **Prior art to study:** GoPhish (open-source phishing framework) - reuse its patterns for the boring plumbing (campaigns, tracking, landing pages); spend real effort on the novel parts (LLM personalization, deep tracking, scoring).

---

## 16. Localization

English-first. Architect prompts, templates, and cloning for Arabic from the start. Demonstrate Arabic in the defense only if time allows. (Arabic is a genuine MENA-market differentiator for the product.)

---

## 17. Suggested build ownership

Starting point from the Capstone 1 task table - re-divide as needed once we scope tickets:

| Area | Lead(s) |
|---|---|
| Contextual Profile DB + internal data APIs | Saad |
| Generative AI Engine (integration, prompt tuning, adapter) | Omar + Ghassan |
| Simulation Web App (portals, cloner, chatbot, tracking) | Sanad + Omar |
| Analytics & Risk Scoring Engine | Ghassan + Saad + Sanad |
| Architecture, guardrails, testing, final report | All |

---

## 18. Deferred / future work

- Full two-sided SaaS control-plane (multi-tenant management) - schema-ready, minimal console for the demo.
- Outlook Phish Alert add-in (Office.js manifest, M365-admin-deployed) - report mailbox used for the POC.
- Live multi-tenant flip.
- Arabic demonstration (if not reached in the build window).
- The chatbot vector (section 10).
- A Claude key for each organisation, or a customer's own model endpoint; a local open model (Ollama) for offline use.
- The landing-page cloner, real SMTP sending of simulations by the platform itself, and batches with a scheduler.
- Domain verification by DNS TXT and the consented-inbox allowlist (section 12).

---

*End of specification. No open design questions remain. On the start message, implementation begins against this document.*
