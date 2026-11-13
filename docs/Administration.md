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

## Sign-in alerts, the Security page and "To review" (Phase 7a)

PhishAwareness watches every sign-in and every signed-in request, and tells
the account's owner what it noticed - by email, and on their **Security**
page. Every email, notice and sign-out screen that sends someone there says where it is:
"In the console, open Account (top right): Security is on that page."

**Emails to the owner.** A sign-in from a new device or a new network
(a network none of the account's sign-ins used in 90 days - at most one
such email a day); a device cookie copied to another browser; a sign-in
that got the password right and then used up its tries, or stopped (no
code, the set-up not finished - told 15 minutes later unless a sign-in
followed; one such email lists at most 10, then how many more); every pause of the account's code checks; a session used from
another browser (it ends at once); wrong codes from a new network (5 end
the session). If a sign-in was the owner, there is nothing to do.

**The code to go on.** A signed-in console used from a network the sign-in
has not used - and none of the account's sign-ins used in 90 days - is
paused: the console asks for the code of the authenticator app ("Type your
code to go on") and then goes on where it was - except a change that asked
for your code (new recovery codes, another app, a reset of someone's two-step
sign-in): the code for the network has used that code's time, so the change
is not sent and waits for the next code. One code serves every tab of
the console in that browser: a tab still asking goes on by itself once
you come back to it. Moving to a new network
(another office, mobile data, a VPN) asks again each time. Without the
phone: sign out and sign in again with a recovery code. Ending a sign-in,
forgetting a device and "This wasn't me" on the Security panel wait for
the code there too; without the phone or a recovery code, ask an
administrator: resetting your two-step sign-in (Manage -> Users) signs you
out everywhere. Five wrong codes
from one network end the sign-in. The portal's administrator pages ask the
same way (PhishAwareness checks the code).

**The Security page** (Account, top right - every role): where the account
is signed in now (**End** another sign-in), the sign-ins waiting for a code
(someone typed the password - **End** it), the devices of the last 90 days
(**Forget** one: it asks first, naming the device - its next sign-in counts
as new again, a sign-in running on it is not ended), the sign-ins and why
each ended, what was noticed (a sign-in that can still get its code reads
"waiting for its code"; once it cannot, "then the sign-in stopped"), and
the wrong passwords per minute. **This
wasn't me** ends every sign-in of the account (this one too), stops the
password - a link to choose a new one goes to the account's address (1
hour; one that cannot be sent puts the account on the "To review" list as
`wasnt_me_mail_failed` - its owner can ask for a new link with "Forgot
password?", which the signed-out screen then offers) - cancels the unused recovery codes and forgets every device; the
networks of the sign-ins before it count as new again (a sign-in used from
one asks for the code) - in the portal's admin pages too: PhishAwareness tells
the portal when it was said. The authenticator app keeps working; replace it in the Account view if its key
may be known. Without the app, an administrator resets two-step sign-in
(see above). A portal administrator's sign-ins to the portal are listed here
too. A portal sign-in ended here (End, **This wasn't me**, an account
disabled or its role changed) can change nothing on the portal from that
moment - every change there asks PhishAwareness first; its admin pages
still show what they read for up to a minute, until the portal's next check.
Two exceptions. While PhishAwareness does not answer, the portal cannot ask:
a change still goes on for up to 5 minutes after PhishAwareness last
answered; after that it is refused until PhishAwareness answers again. And
for 15 seconds after a check that got no answer, a change does not ask again
(even if PhishAwareness is answering again by then).

**"To review"** (the tab for organisation administrators and the super
administrator). What the sign-in watch put on your list about the accounts
you look after: sign-ins that stopped after the password, the high-risk
events (marked **High risk**: a copied device cookie, a pause of the code
checks, another browser, wrong codes from a new network, "This wasn't me")
and heavy guessing (20 wrong passwords within an hour). Look into each entry
- ask the person whether it was them - then **Mark reviewed**, with a note
if you like (the other administrators see it; it is on the record). The
**Reviewed** list keeps who reviewed what, when, and the note. An
organisation administrator sees their organisation's accounts but their
own; the super administrator sees the organisation administrators' own and
every account of an organisation with no other active administrator. Once a
day, when something new waits, the administrators get one summary email (no
links - open the console).

**Running it (ops notes).**
- *The upkeep job* runs in the backend's own thread every 5 minutes: the
  delayed emails, the wrong-password counts, the daily summary, and once a
  day the 90-day cleanup (sign-in events, devices, sessions that ended,
  used / revoked / expired account links - in batches of 500; never the audit
  log, the two-step tables or accounts). `UPKEEP` turns it off (`0`, `false`,
  `no`) - only for the tests: without it nothing above happens. Several
  processes may run it - each email is claimed once. A step that fails does
  not stop the others: a busy database (SQLite's SQLITE_BUSY / SQLITE_LOCKED,
  Postgres's SQLSTATE class 40 or 55P03) waits for the next run, a warning each
  time; another database error (a read-only database, a full disk, a broken
  constraint - named as the database names it, e.g. `SQLITE_READONLY`,
  `DiskFull 53100`, `ReadOnlySqlTransaction 25006`) is an error
  about once a day, without the SQL; any other failure - a driver error the
  database did not name included - is logged with its traceback about once a
  day.
- *The device cookie* `pa_device` (`__Host-pa_device` in production) lives a
  year and stays at sign-out; clearing it makes the next sign-in a new
  device (one email).
- *The client's address* decides "a new network": behind a reverse proxy set
  `FORWARDED_ALLOW_IPS` to the proxy's address, or every request comes from
  the proxy's network. A request with no usable address goes on as from a
  known network (nothing to compare) - the log says so once. In development, `127.0.0.1` and `::1` are different
  networks, and the browser's device emulation is a different browser.
- *Mail* must work: the alerts, the "This wasn't me" link and the summary are
  emails (development: the dev outbox). An email the mail server refuses is
  tried again - a delayed email as long after as it has waited (5 minutes at
  first, at most an hour; given up, with an error line, once its sign-in is a
  day old - it stays on "To review" where its kind is listed), the summary's
  entries in the next day's summary (unless another administrator got them) -
  and the log names the sign-in events that wait.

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
