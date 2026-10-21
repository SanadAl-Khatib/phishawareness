# Administration, Migrations & Calibration

This covers the operator/admin control surface added on top of the scoring
core, how to manage the database schema, and how to tune the headline score.

## Management (the "Manage" tab / API)

Once signed in as an **operator** or **org admin**, the console gains a
**Manage** tab with three sections:

- **Campaigns** - create, list, update (status, GoPhish link), and delete
  campaigns. A campaign here is a metadata record; link it to a real
  GoPhish campaign by setting its GoPhish campaign id (see
  `GoPhish_Integration.md`), and inbound events are attributed to it.
- **Employees** - add employees individually or **import a CSV roster**;
  update and remove people. Sample: `backend/data/sample_roster.csv`.
- **Users** (org admin only) - provision console accounts, change roles,
  reset passwords, and remove users. New accounts and resets return a
  **one-time password**, shown once for you to share.

Everything is tenant-scoped, role-gated, and written to the audit log.

CSV roster columns: `full_name,email,department,job_title` plus optional
`manager_email,seniority_level` (seniority one of Staff/Manager/Director/
Exec). Existing people are matched by email and updated; new emails are
created. Credential-like columns are rejected.

### Roles at a glance
| Capability | super_admin | org_admin | operator | dept_viewer |
|---|:---:|:---:|:---:|:---:|
| View dashboards | Yes | Yes | Yes | Yes (own dept) |
| Recompute / ingest | Yes | Yes | Yes | - |
| Manage campaigns & roster | Yes | Yes | Yes | - |
| Manage users | Yes | Yes | - | - |
| Export CSV | Yes | Yes | Yes | Yes (own dept) |

## Two-step sign-in

Every console account signs in with its password **and** a 6-digit code from
an authenticator app (any app that does time-based codes - Google
Authenticator, Microsoft Authenticator, Aegis, a password manager). There is
no account without it, and no setting to turn it off.

**First sign-in.** After the password, an account that has no authenticator
yet is taken through setting one up: scan the QR code (or type the key shown
under it), then type the code the app shows. The console then lists **ten
recovery codes** - once. Copy or download them and keep them away from the
phone; each one signs you in a single time when the app is not at hand ("Use
a recovery code" at the code step). You have 30 minutes for this; the
password's own step leaves 5 minutes for the code.

**Every sign-in after that:** password, then the app's current code. Each
code works once - if you are asked again within the same half minute, wait
for the next code. Five wrong codes end that sign-in (start again with the
password); ten wrong codes within 15 minutes - or thirty within a day - pause
code checks for the account: 15 minutes the first time, and longer each time
it happens again within a day (1 hour, 4 hours, then 24 hours). The console
says until when; the portal's admin sign-in gives one answer for everything,
so there a paused account reads "incorrect email, password or code" until the
pause ends. Sign-ins that are already running are not affected, and the
pause always ends by itself; an administrator's reset of the person's
two-step sign-in (below) ends it at once. Sign-ins that used up their tries,
pauses and refused codes in the dialogs below are written to the audit log.

**Your own account** (header -> **Account**):

| You want to | Do this | You need |
|---|---|---|
| See how many recovery codes are left | Open **Account** | - |
| Get ten new recovery codes (the old ones stop working) | **Make new recovery codes** | The app's current code |
| Move to a new phone / another app | **Change authenticator app**, scan the new QR code, type the NEW app's code | The old app's code - or a recovery code if the old phone is gone |

Changing the app ends the account's other sign-ins and replaces the recovery
codes. The new app's QR code works for half an hour and for five wrong codes;
after that - or after **Cancel** - delete the half-added entry in the app and
start the change again. Every such change - and every sign-in made with a recovery code - is
written to the audit log and emailed to the account.

**Someone lost the phone AND the recovery codes.** An administrator resets
their two-step sign-in: **Manage -> Users**, the row's **Reset two-step
sign-in**. The "Two-step sign-in" column shows who has it set up.

| Who is locked out | Who resets |
|---|---|
| Operator, department viewer | An organisation administrator (or the super administrator) |
| Organisation administrator | The super administrator |
| Super administrator | On the server: `python -m app.admin_recovery --reset-two-step` (add `--email ADDRESS` when there are several) |

The dialog asks for a code from **your own** authenticator app - proof that
it is you, now, and not a console left open. A wrong code there is counted on
your account like any other; it never signs you out. Nobody resets their own.
The reset removes the person's authenticator and recovery codes, signs them
out everywhere, is written to the audit log and emailed to them; at their
next sign-in they set two-step sign-in up again. A **password reset does not
touch two-step sign-in** - whoever controls the mailbox still needs the
phone.

The portal's **Administrator** sign-in asks for the same code next to the
password (set two-step sign-in up in the console first). Portal employees
have two-step sign-in of their own in the portal - see
`docs/PORTAL_GUIDE.md`, "Two-step sign-in for employees".

## CSV export

The **⬇ Export** button (and `GET /api/v1/tenants/{tid}/manage/export/employees.csv`)
downloads current risk scores. A departmental viewer's export is scoped to
their department.

## Score calibration (HRS aggregation)

The headline HRS can combine a person's campaigns three ways, set via env
(`HRS_AGGREGATION`), addressing the "distribution skews Low" question:

- **`average`** (default) - decay-weighted mean, `sum(r-w)/sum(w)`. Faithful to
  the original spec; a single severe failure is diluted by ignored campaigns.
- **`peak`** - the single worst campaign, so one bad failure always stands
  out and never hides behind good behaviour.
- **`blend`** - `HRS_BLEND_ALPHA-peak + (1-alpha)-average` (alpha default
  0.5); a tunable middle ground.

The susceptibility index always uses the weighted mean. Change the mode in
`.env` (or the environment) and run **Recompute**. Nothing else hard-codes
the choice - all point values remain in `app/scoring/constants.py`.

## Database migrations (Alembic)

For fresh installs the app creates tables on startup, which is convenient
but can't *alter* an existing database. Once real data lives in the DB, use
Alembic instead:

```bash
cd backend
export USE_ALEMBIC=1            # stops the app from create-all on startup
export DATABASE_URL=...         # your real database
alembic upgrade head           # apply migrations
```

When you change the models later:

```bash
alembic revision --autogenerate -m "describe the change"
alembic upgrade head
```

The initial migration under `backend/migrations/versions/` matches the
current schema. `render_as_batch` is enabled so ALTERs work on SQLite too.

## Continuous integration

`.github/workflows/ci.yml` runs on push/PR: it installs the backend, runs
the full test suite and the scoring-evaluation gate, and builds the
frontend. Green CI means the scoring properties still hold and the UI still
compiles.



### Scoring recalibration (v0.6)

Two changes fixed the "everything shows Low" problem:

1. **Risk cap replaces ceiling division.** Campaign risk `r = CD x tier`
   now lands directly on the 0-100 band scale, capped at 100. Previously
   `r` was divided by the theoretical maximum (160), which compressed a
   Tier-3 credential submit to 57 ("High", barely) and a Tier-1 submit
   to 36 ("Moderate") - the band labels did not mean what they said.
   Now: T1 submit ~ 57 (High), T3 submit ~ 91 (Critical), click-only
   T3 ~ 27 (Moderate), reporter = 0 (Low).
2. **Blend is the default aggregation** (`HRS_AGGREGATION=blend`,
   alpha 0.5). Half the headline is the worst *decayed residual*
   campaign, half the decayed average - one credential submit no longer
   hides behind seven ignored emails. `average` and `peak` remain
   selectable. An **evidence floor** (sumw floored at 1) makes a lone,
   stale failure fade in absolute terms instead of scoring as if it
   happened yesterday.
