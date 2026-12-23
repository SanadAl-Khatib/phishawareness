# PhishAwareness

An AI-powered platform for phishing awareness and risk scoring. Capstone 2
project, Al Hussein Technical University.

PhishAwareness shows an organisation which of its people are at risk from
phishing, and trains them:

1. The staff list comes from the organisation's directory (Microsoft Entra ID or
   Active Directory), from a CSV file, or is typed in.
2. A practice phishing email goes out. Real mailboxes are reached through
   GoPhish, a separate program. The platform's own prototype plays the exercise
   on one computer, with an email drafted by Claude and a few made-up people.
3. The platform records what each person did, from opening the email to sending
   the form of the fake page, and works out a risk score from 0 to 100. The
   console shows every step of the calculation.
4. A separate portal gives training with an exam to people at high risk.
   Somebody who stays there too long is marked for training in person, and the
   portal can send a ticket to the organisation's ticketing system.

To try it on Windows, run `setup.bat` once and then `Start-PhishAwareness.bat`.
`Start-Demo.bat` starts the demonstration. The steps are under [Quick start on
Windows](#quick-start-on-windows).

## Scope & the safety boundary

The platform measures how people react to phishing and trains them. It has
limits that hold everywhere:

- It sends no phishing email to a real mailbox. Only GoPhish does, and the
  emails of the platform's own prototype stay on the computer.
- It copies no website, and GoPhish's landing pages are written in GoPhish.
- It never receives a person's password from a directory, and its own landing
  page never sends what somebody types there.
- It shows the users of one organisation nothing of another's data.

The rest of this section says exactly how far each limit goes.

### Real mailboxes: only through GoPhish

GoPhish is a separate program with an MIT licence. The console builds its target
groups from the staff list and launches, schedules, completes and deletes its
campaigns. It launches nothing before somebody has ticked that the simulation is
authorised for its recipients. The email templates and landing pages are written
inside GoPhish: the console selects and uses them, and never writes, copies or
sends one.

### Local runs: the prototype, on one computer

For a local run the platform does write a phishing email. Claude, or a simulated
writer that calls nobody, drafts it, and the platform keeps the draft and each
person's copy. (The super administrator can also ask for a sample draft, which
is shown once and not kept.) The server holds a run to these limits:

- It is only for an organisation the super administrator has allowed, and for at
  most 10 active people, each with an address on a reserved domain (`.example`,
  `.test`, `.invalid`, `.localhost`): made-up people, no real mailbox.
- Nothing is sent before a person has approved the draft and ticked that the run
  is authorised.
- No email leaves the computer. The messages go to a demo inbox in the console,
  and their link opens one fixed page of ours that answers on this computer
  only.
- What does leave is the request for a draft, to Anthropic. It says which
  organisation it is for, its industry and language, the company events chosen
  for the run, and the tier, vector and department. The platform puts no
  person's name, address or score in it (`SECURITY.md`, section 5), and
  `AI_DRAFTS=off` stops it.

### What a person types on a page

What a target types is not sent by our pages, nor kept. Our landing page and the
beacon script tell that something happened: its kind, its time and, for a stay
on the page, the seconds. No field of the page has a name, so the form is sent
empty. The beacon, GoPhish's webhook and sync, and a local run keep that, and
where it came from. A sent form is recorded as sent, with at most one more yes
or no, `breached`: whether the password is known from a leak. A script that
sends events can say so; no page in this repository makes that check.

GoPhish has a database of its own. If one of its landing pages is set to capture
passwords, GoPhish keeps what people type there. Leave that setting off: the
console warns before the launch of a campaign with such a page, and the platform
drops the form's content that GoPhish sends it.

A CSV file with a column of exactly a credential's name (`password`, `token`,
...) is refused; a column it does not know, `user_password` too, is dropped.

One part is yours, not the code's. A script that sends events through the API
may attach data to one (`event_metadata`). A field in it is refused when its
name is or holds a credential's word (`password`, `otp`, `token`, `card`, ...),
however deep it stands: `user_password`, `smsOTP`, and harmless names such as
`token_count` and `card_id` too. Data more than 6 levels deep, with more than
200 names and list entries, or with a name longer than 100 characters, is
refused as well. Fields under other names are kept as sent. A field beside the
event's own that the API does not know, `password` too, is dropped without a
word: the answer is a 200. Such a script must never send anything a person
typed.

### Who can see what

Every organisation's data carries its `tenant_id`. Every endpoint that reads it
checks who is asking (a sign-in or a service token), what they may do, and that
the data is their organisation's. Three ways in take events without a sign-in:
GoPhish's webhook, the beacon and a local run's landing page. They ask for a
signature, a token and the run's own random link instead, and nobody can read a
person's data through them. Only a development install with no secret set takes
the first two unsigned.

The directory sync (Entra ID and LDAP) reads name, address, department, job
title, office, the directory's own id and whether the account is active, and in
Active Directory the login name, which it does not keep. It never reads anyone's
password.

### What else leaves the server

The backend and the portal ask two outside services. The first five characters
of a new password's SHA-1 hash go to Have I Been Pwned, which tells whether the
password is known from a leak (`PASSWORD_BREACH_CHECK=local` and
`PORTAL_PASSWORD_BREACH_CHECK=local` stop it). Once a day both fetch the list of
countries and network addresses that the internet registries publish
(`COUNTRY_DOWNLOAD=0` and `PORTAL_COUNTRY_DOWNLOAD=0` stop it). Everything else
that goes out belongs to a connection somebody sets up: Claude, GoPhish, a
directory, a mail server, a ticketing system, a lookup service for addresses.

## Quick start on Windows

Setup needs an internet connection and an administrator's yes, because it
installs Python and Node.js. The platform itself runs without administrator
rights, on SQLite, so there is no database to install. There is no ready-made
account.

1. Double-click `setup.bat`. It installs Python 3.12 and Node.js with `winget`
   if they are missing. It downloads GoPhish from its project on GitHub and
   unpacks it only if the file has the SHA-256 that GoPhish published. Then it
   installs the packages of the backend, the portal and the console. GoPhish is
   optional: only campaigns to real mailboxes need it.
2. Double-click `Start-PhishAwareness.bat`. It opens four windows, for the API,
   the console, the portal and GoPhish, and then the console and the portal in
   your browser. Closing the windows stops everything.
3. In its first start, the API window prints a one-time setup code. In the
   console, enter it under **Set up PhishAwareness** with your email address:
   you become the super administrator. If you close this window before the
   account is set up, the next start prints a new code, and the old one no longer
   works.
4. Without a mail server the platform saves its account emails on this computer.
   Open the newest file in the folder `backend\mail_outbox` with Notepad, copy
   the link and paste it into the browser's address bar. There you choose your
   password. The browser can show these emails too: add the line
   `DEV_OUTBOX_VIEWER=1` to `backend\.env`, start again and type
   `http://localhost:8000/dev/outbox` into the address bar. Type it, because the
   server refuses a click from another page.
5. Sign in, and follow **Set up two-step sign-in** with an authenticator app on
   your phone. Keep the ten recovery codes, which are shown once.
6. On the **Organisations** page, click **Load sample data**: it makes an
   organisation of 60 made-up employees and 8 campaigns, computes its scores,
   and makes no accounts. Press **Open** in its row to look round.

After that, `Start-PhishAwareness.bat` is all you need.

| Service | Address | Its own launch script |
|---|---|---|
| Console | http://localhost:5173 | `run_web.bat` |
| Backend API, described at `/docs` | http://localhost:8000 | `run_api.bat` |
| Awareness & Remediation Portal | http://localhost:8100 | `run_portal.bat` |
| GoPhish's own console (optional) | https://127.0.0.1:3333 | `run_gophish.bat` |

### The demonstration

`Start-Demo.bat` shows a local run. It starts the API and the console alone, on
a demo database of their own, with a made-up organisation, its people, its past
campaigns and its company profile. Run `setup.bat` once before it, and close the
other windows first, because both use the ports 8000 and 5173.

A new demo database wants its own super administrator: do steps 3 to 5 again.
Its emails are saved in `demo\mail_outbox`, and the browser's page of them is
already switched on. Then allow the organisation on the **AI provider** page and
open **Simulations**. Without a saved Claude key the page says so and offers the
simulated draft, which is labelled as not written by Claude.
`docs/Administration.md`, "Simulations: local runs", has the steps of a run.

**Simulations** is in the side menu only while an organisation is open. If it is
not there, press **Open** in the organisation's row on the **Organisations**
page.

Today a run can be played only in the demonstration. It needs a company profile,
and only the demo's data has one.

## Documentation

| Document | What it covers |
|---|---|
| [`docs/00_START_HERE.html`](docs/00_START_HERE.html) | this list as a page to click |
| [`docs/Administration.md`](docs/Administration.md) | running the platform: accounts, sign-in checks, Claude and the local runs, the scores, upgrades |
| [`docs/PORTAL_GUIDE.md`](docs/PORTAL_GUIDE.md) | the Awareness & Remediation Portal |
| [`docs/INTEGRATIONS_GUIDE.md`](docs/INTEGRATIONS_GUIDE.md) | connecting a directory and GoPhish in the console |
| [`docs/GoPhish_Runbook.md`](docs/GoPhish_Runbook.md) | a first campaign with GoPhish, step by step |
| [`docs/GoPhish_Integration.md`](docs/GoPhish_Integration.md) | what GoPhish and the platform exchange, event by event |
| [`instrumentation/README.md`](instrumentation/README.md) | the script for a GoPhish landing page, and what it can never send |
| [`SECURITY.md`](SECURITY.md) | the trust boundaries, the controls, the accepted risks and the checklist for production |
| [`docs/Evaluation.md`](docs/Evaluation.md) | how the scores and the tracking are tested, with the results |
| [`docs/ACCESSIBILITY.md`](docs/ACCESSIBILITY.md) | how the accessibility of the console and the portal was tested, and its known limits |
| [`docs/lure_tier_definitions.md`](docs/lure_tier_definitions.md) | the three difficulty tiers of an email |
| [`docs/Capstone2_Spec.md`](docs/Capstone2_Spec.md) | the project's specification |

Six more files in `docs` are the project's own documents, of December 2026:

| Document | For whom |
|---|---|
| [`PhishAwareness_Executive_Summary.pdf`](docs/PhishAwareness_Executive_Summary.pdf) | readers with five minutes |
| [`PhishAwareness_Walkthrough.pdf`](docs/PhishAwareness_Walkthrough.pdf) | everybody who wants to see each screen |
| [`PhishAwareness_Report.pdf`](docs/PhishAwareness_Report.pdf) | supervisors and judges: the final report of Capstone 2 |
| [`PhishAwareness_Deck.pptx`](docs/PhishAwareness_Deck.pptx) | the slides of the presentation, with the speaker's notes |
| [`PhishAwareness_Overview.pdf`](docs/PhishAwareness_Overview.pdf) | the team: what each member must know to answer for the whole |
| [`PhishAwareness_Handbook.pdf`](docs/PhishAwareness_Handbook.pdf) | whoever changes the code: how it works inside, and how to change it safely |

Where one of them differs from the guides above, the guides are right. The files of
15 September 2026 that stood here before are in the history of the repository.

## What's built

| Area | Contents | Status |
|---|---|---|
| Scoring engine | Human Risk Score, Susceptibility Index and organisation risk, from the depth reached, the tier of the email and the age of the campaign; each score can be opened into its steps | Done |
| Events | signed GoPhish webhook, sync that reads GoPhish's results, a landing-page script that sends no typed text, an events API and CSV | Done |
| Directory sync | Microsoft Entra ID (Graph) and on-premises Active Directory (LDAP) | Done, not tried with a live directory |
| GoPhish control | target groups from the staff list; launch, schedule, complete and delete campaigns, with the authorised tick and an audit log | Done |
| Console | React: dashboards, people, trends, management, connections | Done |
| Local runs | a prototype on one computer: the super administrator's AI provider page (the Claude key, the model, the caps), an email drafted by Claude or by the labelled simulated writer, its approval, send and halt, a demo inbox, our own landing page and a live trace; `Start-Demo.bat` starts it on a demo database of its own | Prototype |
| Portal | a service of its own: lessons that cannot be skipped, exams, policies, escalation and tickets | Done |
| Security | two-step sign-in for everybody, sign-in alerts and trusted countries, server-side sessions that can be ended (30 minutes idle, 8 hours at most), CSRF values bound to the session, separation of organisations, security headers, encrypted secrets, limits on uploads and on sign-in tries, a list of hosts the integrations may call, service tokens with narrow rights | Done |
| Operation | database migrations, SQLite or PostgreSQL for the backend, a compose file, continuous integration | Done |

The backend, the portal, the console and the portal's page each have automated
tests, plus a ten-scenario score-sanity gate. `docs/Evaluation.md`, section 5,
has the last full run with its date and its numbers. On 23 December 2026
`pip-audit` and `npm audit` found no known vulnerability in any package, and the
continuous integration asks again on every pull request.

Not done yet: a campaign with real staff, a sync with a live Entra ID or Active
Directory, and a rating of how convincing the drafted emails are.

## Setup without the scripts

On macOS or Linux, or without the one-click scripts, each part runs in a
terminal of its own. Python 3.12 and Node.js have to be there.

The backend, on SQLite:

```bash
cd backend
python3.12 -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python scripts/make_local_secrets.py     # this install's own keys, for both apps
uvicorn app.main:app --reload            # API on :8000
```

The portal, in the same Python environment:

```bash
cd portal
source ../backend/.venv/bin/activate
python -m pip install -r requirements.txt
uvicorn app.main:app --port 8100         # portal on :8100
```

It asks the backend at `http://127.0.0.1:8000`. For another address set
`PA_BASE_URL`.

The console:

```bash
cd frontend
npm install
npm run dev                              # console on :5173
```

For PostgreSQL in place of SQLite, copy `.env.example` to `.env`, fill in the
required secrets, and run `docker compose up --build`. That starts PostgreSQL
and the backend API. The console and the portal run beside it as above, and a
local run cannot be played there.

In Docker the setup code is in the output of `docker compose logs backend`.
Without a mail server the emails stay inside the container. Copy them out with
`docker compose cp backend:/app/mail_outbox ./mail_outbox` and open the newest
file there, as in step 4 of the quick start. The page `/dev/outbox` does not work
in Docker.

To change a package, edit `requirements.in` (or `requirements-dev.in`) of the app
and make its lock again with the command in the first lines of
`requirements.txt`. It needs the program `uv`. The portal runs in the backend's
environment, so both apps need the same versions: do the backend's two locks
first, then the portal's, and run `python backend/scripts/check_lock_versions.py`.
The style checks are `ruff check backend portal` in the project's folder and
`npm run lint` in `frontend/`.

### Packaging a submission

Zipping the project folder sweeps up `.venv`, `node_modules`, `.git`, the local
databases and the `.env` files with this install's keys. Export the tracked tree
instead (a list in the script names the few files it leaves out):

```powershell
powershell -ExecutionPolicy Bypass -File .\make-submission.ps1
```

By its default setting Windows runs no `.ps1` file. This command allows it for
this one script, and leaves the setting as it is.

## The API

The complete list, always current, is the description at `/docs`. It is there in
every environment but production. Everything below starts with `/api/v1`.

| Group | Endpoints |
|---|---|
| First start | `GET /setup/status`, `POST /setup` |
| Signing in | `POST /auth/login`, `GET /auth/login/state`, `POST /auth/login/{code,cancel}`, `POST /auth/totp/{start,confirm}`, `POST /auth/logout`, `GET /auth/session`, `POST /auth/session/{keepalive,confirm}` |
| Two-step sign-in | `GET /auth/two-step`, `POST /auth/two-step/recovery-codes`, `POST /auth/two-step/replace/{start,confirm,cancel}` |
| Account links | `POST /account/link/{inspect,complete}`, `POST /account/forgot` |
| Security page, To review | `/security/...`, `/review/...` |
| Organisations, Claude | `/organisations`, `/ai-provider/...` |
| Dashboards | `GET /tenants/{t}/dashboard/{summary,departments,campaigns,employees,trend}`, `GET /tenants/{t}/dashboard/employees/{id}`, `GET /tenants/{t}/dashboard/employees/{id}/{trend,explanation}`, `POST /tenants/{t}/dashboard/campaigns/seen` (which campaign alerts this account was shown) |
| Management | `/tenants/{t}/manage/{campaigns,employees,users,settings,service-tokens,sign-in-countries}`, `POST /tenants/{t}/manage/employees/import`, `GET /tenants/{t}/manage/export/employees.csv` |
| Connections | `GET /tenants/{t}/manage/integration`, `POST /tenants/{t}/manage/integration/rotate`, `GET /tenants/{t}/manage/integration/status` |
| Directory sync | `/tenants/{t}/manage/integration/{entra,ldap}/{config,status,preview,sync}` |
| GoPhish control | `/tenants/{t}/manage/integration/gophish/{config,status,campaigns,sync,templates,pages,smtp,groups}`, `POST /tenants/{t}/manage/integration/gophish/groups/from-roster`, `POST /tenants/{t}/manage/integration/gophish/campaigns/launch`, `POST /tenants/{t}/manage/integration/gophish/campaigns/{id}/complete`, `DELETE /tenants/{t}/manage/integration/gophish/campaigns/{id}` |
| Local runs | `/tenants/{t}/sim/runs/...`, `GET /tenants/{t}/sim/context` |
| Events and scores | `POST /tenants/{t}/events`, `POST /tenants/{t}/events/csv`, `POST /tenants/{t}/campaigns/{id}/link`, `POST /tenants/{t}/recompute`, `GET /tenants/{t}/scoring/model` |
| For the portal | `/tenants/{t}/portal/...` (the staff list with its scores, the risk floor, the in-person mark, alerts), `POST /auth/verify`, `/auth/portal-session/...` |
| Without a sign-in | `POST /integrations/gophish/webhook`, `POST /integrations/beacon/events` |

The roles are `super_admin`, `org_admin`, `operator` and `dept_viewer`, who sees
only their own department. A path under `/tenants/{t}/` checks the session, the
role and the organisation.

A sign-in has two steps. `POST /auth/login` (an OAuth2 password form; `username`
is the email) signs nobody in. It says what comes next: the code of the person's
authenticator app at `POST /auth/login/code`, where a recovery code works too,
or, for an account without an authenticator, setting one up with
`POST /auth/totp/start` and `/auth/totp/confirm`. The second one also shows the
ten recovery codes, once. A sign-in that is not finished lives in two cookies of
its own, for 5 minutes, or for 30 while an authenticator is being set up.

The second step starts a session on the server. Its random token is only in an
httpOnly cookie (with the prefix `__Host-` in production), and the server keeps
a keyed hash of it. The session ends after 30 minutes without a request, 8 hours
after the sign-in, on `POST /auth/logout`, when the same person signs in again
elsewhere, or when the account's password or access changes. A 401 then says why
(`{"detail", "code"}`). Requests that change something and use the cookie need
the session's `X-CSRF-Token`.

Scripts use service tokens. A token belongs to one organisation, opens only the
endpoints of its scopes, is shown once and lasts a year unless you choose fewer
days (`docs/GoPhish_Integration.md`, section 4).

The portal's administrators sign in with `POST /auth/verify`, password and code
in one call. It starts a session for the portal and never one for the console.
Before one of them resets an employee's two-step sign-in,
`POST /auth/portal-session/step-up` checks that administrator's own code.

A signed-in person changes their own two-step sign-in under `/auth/two-step`. An
administrator resets a lost one with
`POST /tenants/{t}/manage/users/{id}/reset-two-step`. Both ask for a fresh code
of the acting person's own authenticator. Whoever lost the phone can change to a
new app with one of their recovery codes instead (`docs/Administration.md`).

Five more requests take that code, in the field `code`, because what they make
outlives the session: `POST /tenants/{t}/manage/users` (an invitation),
`POST /organisations`, `POST /tenants/{t}/manage/service-tokens`,
`POST /tenants/{t}/manage/integration/rotate` (a new webhook secret, beacon
token or portal service token) and `PATCH /tenants/{t}/manage/users/{id}`, the
last one only when it gives an account a higher role. From the lowest up, the
roles are `dept_viewer`, `operator` and `org_admin`. A higher role without a code
is a 422; a lower one or a new department needs none. A wrong code is a 403 with
`wrong_code`, and nothing is made. It is looked at last, so a request refused
for another reason leaves the code good. The one exception is a mail server that
does not take the invitation: by then the code is used. Some other changes ask
for a code as well: a save of the trusted countries, an "Allow until" for all
countries, the Claude key, its removal, and the organisations that may use Claude
(`SECURITY.md`, section 3).

## The scoring model

Three layers make the score, and three more figures stand beside it. The
constants are in `backend/app/scoring/constants.py`. The console's page "How
this score is calculated" shows them with worked examples.

1. Compromise depth. Points for how far a person went in one campaign: opened 2,
   clicked 15, a stay above 10 seconds 5, a credential field focused 5, typed
   without sending 10 or sent the form 30, download 15, chatbot up to 30, a
   secret told to the chatbot 15; at most 100. A person who reports the email
   and did no more than open it gets depth 0 and a small credit that lowers
   their score. A report after any further step leaves 40% of the depth.
2. Tier. The depth is multiplied by the email's difficulty, `r = CD x T`: 1.0
   for Tier 1, 1.3 for Tier 2 and 1.6 for Tier 3, the hardest to spot and the
   most dangerous to fall for.
3. Decayed aggregate. A campaign's weight halves every 180 days (a 180-day
   half-life). By default the Human Risk Score (HRS) is half the worst campaign
   and half the weighted average, from 0 to 100, in four bands: Low is below 25,
   Moderate from 25, High from 50 and Critical from 75. The portal can set a floor for a new employee, which
   raises a score and never lowers one.

The Susceptibility Index weighs the same events the other way round (1.4 for
Tier 1, 1.0 for Tier 3), because being fooled by an easy email says more about
the person. The penetration ratio is the depth a person reached, divided by the
deepest that kind of email can reach. The organisation risk is the HRS
multiplied by a factor for seniority, from 1.0 for staff to 2.0 for executives.
It is kept apart from the HRS, so a job title helps to decide whom to train
first and never changes a person's own score.

## Repository layout

```
setup.bat / setup.ps1        one-click install on Windows (Python, Node.js, GoPhish, packages)
Start-PhishAwareness.bat     starts the API, the console, the portal (and GoPhish)
Start-Demo.bat               starts the demonstration; Keep-Demo.bat and Reset-Demo.bat keep a copy and put it back
backend/app/
  scoring/       constants.py engine.py service.py persist.py explanation.py    the model
  api/           routes*.py manage/ sim_runs.py sim_landing.py schemas.py       the API
  accounts/      sign-in, two-step sign-in, sessions, alerts, the upkeep job
  ai/            the prompt, the Claude client, the caps and the checks on a draft
  integrations/  gophish_webhook.py gophish_sync.py gophish_admin.py beacon.py entra.py ldap_dir.py
  countries/     the country of a sign-in's address
  mail/          account emails
  db/            base.py models.py                                              the schema
  synthetic/     generator.py                                                   sample data
  tests/         the backend's tests
backend/eval/    scenarios.py tracking_accuracy.py email_realism.py
backend/migrations/   Alembic migrations
frontend/src/    App.jsx api.js components/*.jsx                 React console, its tests beside it
portal/app/      main.py routes_admin.py routes_employee.py      the portal
                 remediation.py ticket.py pa_client.py static/   and its tests in portal/app/tests, portal/spa-tests
instrumentation/ beacon.js example_landing.html                  for GoPhish landing pages
docs/            guides, diagrams, the report, the slides and the other documents
.github/workflows/ci.yml     docker-compose.yml     SECURITY.md
```
