# Awareness & Remediation Portal

The portal is the training side of PhishAwareness: a separate service in which
employees do training and read policies, and which acts on a high risk score
automatically. It talks to PhishAwareness only over its REST API; the two share
no database. How it works in detail: `docs/PORTAL_GUIDE.md`.

```
 Employee browser ─┐
                   ├─► Portal (FastAPI :8100, own SQLite)  ──REST──►  PhishAwareness API (:8000)
 Admin browser  ───┘             │                               (scores, marks, alerts, sign-in countries)
                                 └──webhook──►  Your ticketing system (e.g. Jira)
```

## What it does

* A new employee signs up with a link sent to their work address and goes
  through the mandatory awareness training: a lesson whose time is counted on
  the server, and an exam to pass. The portal then pushes a Moderate risk floor
  for that person to PhishAwareness.
* When PhishAwareness shows that somebody at High or Critical has failed a new
  simulation, or an administrator publishes a policy with remediation, the
  portal gives remediation training. A repeated failure gives the next module of
  a ladder (standard, then extended). Nobody has to press anything for this.
* When somebody stays at High or Critical longer than the days you set, the
  portal marks them in PhishAwareness as needing in-person awareness and sends a
  ticket as JSON to a webhook you configure (ready for Jira). It only sends the
  information; your team decides what the ticket does.

## Run it

The portal runs in the backend's Python 3.12 virtual environment.
`Start-PhishAwareness.bat` in the project root starts everything (API, web,
portal, GoPhish) with one double-click. The portal alone:

```bat
:: from the project root, after the backend venv exists:
run_portal.bat
```

or by hand:

```bat
cd portal
..\backend\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements.txt
..\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8100 --env-file .env
```

Leave `--env-file .env` out when there is no `portal/.env`. The portal reads
that file either way; uvicorn needs it for `FORWARDED_ALLOW_IPS`.

Then open http://localhost:8100:

* Administrators choose **I'm an administrator** and sign in with their
  PhishAwareness operator or administrator account and the code their
  authenticator app shows. Two-step sign-in is set up in the PhishAwareness
  console, at the first sign-in there, so do that first. A new portal without
  `PA_TENANT_ID` belongs to the organisation of the first administrator or
  operator who signs in.
* Employees choose **I'm an employee**, then **Create account**. If the address
  is on the organisation's staff list, a link to choose a password comes by
  email. The first sign-in sets up two-step sign-in with an authenticator app
  and shows ten recovery codes once: save them. From then on every sign-in asks
  for the app's code (`docs/PORTAL_GUIDE.md`, section 9a).

Before employees sign up, the portal needs a service token from the console;
`docs/PORTAL_GUIDE.md`, section 11, has the steps. Without the token no sign-up
link is sent, although the page says that one is on its way, no password can be
set, and the background work does nothing.

## Configuration

Settings are environment variables or lines in `portal/.env`; a variable wins
over the file. All are optional in development. The PhishAwareness connection,
the floor and the days can also be set on the portal's Settings page, which wins
over both.

`setup.bat` and `Start-PhishAwareness.bat` make `portal/.env` and write this
install's own keys into it. Add your lines to that file; `.env.example` shows
what can be set. Never copy `.env.example` over a `portal/.env` that is there:
the encryption key in it is the only one, and without it no employee's
authenticator code can be checked, the stored service token cannot be read, and
`Start-PhishAwareness.bat` starts nothing.

| Variable | Default | Meaning |
|---|---|---|
| `PORTAL_ENV` | `ENV`, else `development` | `production` on a real server. Anything but `development`, `dev`, `local` or `test` refuses published or weak keys, keeps no emails as files and limits sign-ins |
| `PORTAL_URL` | `http://localhost:8100` | The portal's public address, which emailed links point to; https outside development |
| `PORTAL_DATABASE_URL` | `sqlite:///./portal.db` | The portal's own database. Keep it on SQLite: a new version adds its columns only there |
| `PORTAL_SECRET_KEY` | a published value | Signs the sessions, 32 characters or more. `backend/scripts/make_local_secrets.py` (run by the setup and the launcher) writes this install's own into `portal/.env` |
| `PORTAL_ENCRYPTION_KEY` | a published value | Encrypts the stored secrets, the employees' authenticator keys included; written by the same script. Back up `portal/.env` as well as `portal.db`, and keep the two copies apart |
| `PORTAL_ENCRYPTION_OLD_KEYS` | empty | Earlier encryption keys, separated by commas, while a key is changed (`scripts/rotate_encryption_key.py`) |
| `PA_BASE_URL` | `http://127.0.0.1:8000` | The PhishAwareness API |
| `PA_TENANT_ID` | empty | The organisation this portal belongs to. Set it before the first start when PhishAwareness serves several |
| `PA_SERVICE_TOKEN` | empty | The service token, if not pasted on the Settings page |
| `PA_VERIFY_TLS` | 1 | 0 stops checking PhishAwareness's certificate |
| `PORTAL_ONBOARDING_FLOOR` | 35 | The HRS floor pushed after onboarding (0 to 100) |
| `PORTAL_INPERSON_AFTER_DAYS` | 30 | Days at High or Critical before the in-person mark and the ticket (0 to 3650) |
| `PORTAL_AUTO_SYNC_SECONDS` | 300 | How often the portal asks PhishAwareness about everybody (30 s at the least). At 0 it asks only when an administrator presses Sync, and people who left keep the portal until then |
| `PORTAL_UPKEEP` | on | The job that runs every 5 minutes: delayed emails, alerts, clean-up. `0`, `false`, `no` or `off` only for the tests |
| `PORTAL_SMTP_HOST` | empty | The mail server. Without it development keeps each email as a file, and any other environment sends none |
| `PORTAL_SMTP_TLS`, `PORTAL_SMTP_PORT` | `starttls`, 587 | `ssl` means port 465; `none` (port 25) only for a mail relay on the same machine |
| `PORTAL_SMTP_USER`, `PORTAL_SMTP_PASSWORD`, `PORTAL_SMTP_FROM`, `PORTAL_SMTP_CA_FILE` | empty | The mail account; the sender's address, without which no email goes out once `PORTAL_SMTP_HOST` is set; and a company CA (PEM file) for the server's certificate |
| `PORTAL_MAIL_OUTBOX_DIR`, `PORTAL_DEV_OUTBOX_VIEWER` | `portal/mail_outbox`, off | Where development keeps the emails; `1` shows them at `/dev/outbox`, in development and on this machine only |
| `PORTAL_PASSWORD_BREACH_CHECK` | `hibp` | Asks Have I Been Pwned about a new password (only the first 5 characters of its SHA-1 leave the server); `local` uses the bundled list alone |
| `PORTAL_RATE_LIMIT_PER_MINUTE` | 60; off in development | Requests a minute for signing in, from one address; 0 switches it off |
| `PORTAL_TICKET_HOST_ALLOWLIST` | empty | Internal hosts the ticketing webhook may reach, separated by commas; `.corp.example` includes subdomains |
| `PORTAL_VIDEO_EMBED_HOSTS` | empty | Hosts besides YouTube and Vimeo that a lesson may show video from (https) |
| `PORTAL_CORS_ORIGINS` | empty | Other origins that may call the API |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | The address of a reverse proxy; never `*` |
| `PORTAL_COUNTRY_DOWNLOAD`, `PORTAL_COUNTRY_DATA_DIR` | 1, `portal/country_data` | The registries' file for trusted countries: fetched once a day, and where it is kept |
| `PORTAL_SIGN_IN_COUNTRIES` | on | `off` stops every country check on this portal |
| `PORTAL_COUNTRY_LOOKUP`, `PORTAL_COUNTRY_LOOKUP_KEY`, `PORTAL_COUNTRY_LOOKUP_DAILY_MAX` | empty, empty, 10000 | The second source for countries: `ipinfo`, its token, questions a day |
| `PORTAL_DEV_LOOPBACK_COUNTRY` | empty | Development only: a country for this machine's own address |
| `PORTAL_LOG_LEVEL` | `INFO` | How much the server log says |
| `PORTAL_USE_DOTENV` | on | `0` leaves `portal/.env` unread; the tests set it |

## Tests

`setup.bat` installs what the tests need. `Start-PhishAwareness.bat` and
`run_portal.bat` do not install pytest; after them, run the first of these two
commands once:

```bat
cd portal
..\backend\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements-dev.txt
..\backend\.venv\Scripts\python.exe -m pytest app/tests -q
```

The suite runs against a fake PhishAwareness, so the whole escalation flow
(onboarding floor, remediation after a failure and for a policy, in-person mark
and ticket) is tested without a live backend. The tests of the page's scripts
are in `spa-tests` and run on the console's tools, in jsdom (`npm ci` in
`frontend` first, if its `node_modules` is not there):

```bat
cd frontend
npm run test:portal
```

## Boundary

Like PhishAwareness, the portal is for defence only. It stores no phishing
content and no credentials from simulations. Its service token opens seven
endpoints of PhishAwareness: it reads the staff list with the scores and the
trusted countries, writes the risk floor and the in-person mark, and reports
sign-in alerts and the numbers of a daily summary. `docs/PORTAL_GUIDE.md`,
section 7, lists them.
