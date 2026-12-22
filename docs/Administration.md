# Administration, Migrations & Calibration

This covers the operator/admin control surface added on top of the scoring
core, how to manage the database schema, and how to tune the headline score.

## The console's layout (Phase 8)

- **The side menu.** A rail at the left holds the console's mark and name,
  **Collapse sidebar**, the pages this account may open - **Overview**,
  **People**, **Trends**, **How this score is calculated** and, but for a
  department viewer, **Simulations** and **Manage** (these six with an
  organisation open), **Organisations** and **AI provider** (the super
  administrator) and **To review** (organisation administrators and the super
  administrator) - and at its foot "Your account": the address and the role (a
  department viewer's department too), **Account** (your two-step sign-in and
  Security), the **Dark mode** switch and **Sign out**. Each page is a link to
  its address (below).
- **The top bar** says the page's name, with a line under it, and holds
  **Search**, **Campaign alerts** (with an organisation open), the organisation
  picker (the super administrator), **Export** (with an organisation open),
  **Recompute** (not for a department viewer) and "Signed in until" with its
  time - at every width.
- **The fold.** **Collapse sidebar** folds the rail to its icons (76 px); the
  button then reads **Expand sidebar**. Folded, each icon shows its name as a
  tooltip, and a screen reader still hears every name. With no choice made, a
  window 1080 px wide or narrower starts folded and follows the window's width;
  a choice is kept in that browser (`phish_nav_collapsed`).
- **On a phone** - a window 760 px wide or narrower - the side menu is a drawer
  behind **Menu**, at the top bar's left. **Close menu** (first in the drawer),
  Escape, a tap outside it, or a page chosen in it closes it; the focus goes
  back to Menu, or to the page chosen. While it is open nothing behind it can
  be reached - Tab goes round inside it - and the console's error lines are
  still said.
- **The keyboard.** A move to a page puts the focus on its name - the heading
  in the top bar - and the browser tab's title names it ("People - Phishing
  Risk Console"); a sign-in does the same for the page it opens. **Skip to
  content**, first in the page, moves the focus to the page's name and leaves
  the address as it is.
- **The theme.** Dark or light as the system's setting says - also when that
  changes while the console is open - until the person chooses with the
  **Dark mode** switch; the choice is kept in that browser
  (`phish_console_theme`), and its other tabs follow it.
- **Search** (the command palette). **Search** in the top bar, or Ctrl+K (Cmd+K
  on a Mac) anywhere in the console, opens one field over the page that finds
  the pages this account may open (Account too), the organisations (the super
  administrator), the people of the organisation open and its campaigns - a
  department viewer is offered pages and people only. The field says what it
  searches ("Search pages, people and campaigns"). The arrow keys move through
  the results and Enter opens one; Escape, **Close**, Ctrl+K again or a tap
  outside it closes it. Nothing typed is kept.
- **Notes that stay** (toasts). The console puts a note at the foot of the
  window for three things only: "Exported 3 selected people." after an export
  of chosen rows, and "Filters cleared." or "Selection cleared." with **Undo**.
  None goes by itself: each stays until its **×** (to a screen reader,
  "Dismiss:" and its words) is pressed, its Undo is used, or the person moves to
  another page, organisation or account. At most three are shown - plain notes
  never push an Undo out, and a newer Undo takes an older one's place. F8 takes
  the focus to the Undo shown, else to the newest note's Dismiss; after either,
  the focus goes back where it was, or to the page's name. Pressed with the
  mouse or a finger, a note's × or Undo does the same without moving the page.
  A screen reader hears each note's words once, and how F8 reaches it: "Press F8 to reach
  Undo." after every note with Undo, and "Press F8 to reach Dismiss." after
  the first note it hears on a page while no Undo is shown. While notes are
  shown the page keeps their height free at its foot, so they never cover what
  has the focus. In a window 480 px tall or less (a phone held sideways, a page
  zoomed to 400 %) they are in the page's flow instead, after its content, and
  no room is kept: they cover nothing there, and a new one can be out of sight
  until the page is scrolled to its end or F8 is pressed. Everything else stays
  in the console's own lines and banners; an error line has its own
  **Dismiss**.
- **A department viewer** works in their department only: the Overview (its
  line reads "Risk across the department at a glance"), People, Trends,
  Campaign alerts and Export show its people - and only the campaigns that
  reached them (below); Manage, Recompute and To review are not shown.
- **Accessibility.** How both apps were tested, what was not, and the known
  limits: `docs/ACCESSIBILITY.md`.

## Management (the "Manage" page / API)

Once signed in as an **operator** or **org admin** (or as the super
administrator, with an organisation open), the side menu has **Manage**, with
the tabs **Campaigns**, **Employees**, **Users** (administrators only - an
operator has the other four), **Integration** and **Settings**:

- **Campaigns** - create, list, update (status, GoPhish link), and delete
  campaigns. A campaign here is a metadata record; link it to a real
  GoPhish campaign by setting its GoPhish campaign id (see
  `GoPhish_Integration.md`), and inbound events are attributed to it.
  **Sent** is how many people were sent the campaign, a figure apart from its
  events; "-" means that no send was ever recorded for it (an imported or a
  sample campaign, or a GoPhish campaign from before Phase 9c that no sync has
  read since).
- **Employees** - add employees individually or **import a CSV roster**;
  update and remove people. Sample: `backend/data/sample_roster.csv`.
- **Users** (organisation administrators and the super administrator) -
  provision console accounts, change roles, reset passwords, and remove
  users. Nobody is given a password: a new account gets an invitation by
  e-mail, and a reset a link by e-mail, with which the person chooses their
  own - until that link is used, the current password keeps working (an
  account set aside by "This wasn't me" has none).
- **Integration** - directory sync, GoPhish (its sync, campaign control and
  webhook), the landing-page beacon, the portal's service token and - for
  administrators - service tokens for scripts (`docs/INTEGRATIONS_GUIDE.md`).
- **Settings** - the scoring model (below) and, for administrators, the
  organisation's sign-in countries (below).

Everything is tenant-scoped, role-gated, and written to the audit log.

**If a page cannot be shown.** Should the console hit an error while drawing a
page, it shows "This page could not be shown" with a **Reload** button instead
of a blank page. Reloading goes on from there; anything typed and not yet
saved has to be typed again. The error itself goes to the browser's console
(its developer tools): what failed and where, never what the page held.

CSV roster columns: `full_name,email,department,job_title` plus optional
`manager_email,seniority_level` (seniority one of Staff/Manager/Director/
Exec). Existing people are matched by email and updated; new emails are
created. Credential-like columns are rejected. A file that holds a NUL
character (0x00) - invisible on screen; a file saved as UTF-16 has one after
every letter - is refused whole, before anything is imported, and the refusal
names its row: for row 1, the column names, it asks for the file to be saved as
CSV UTF-8. A file that cannot be read as CSV - a cell of more than 131,072
characters, often a quotation mark that is never closed, or a line that ends in
a carriage return without a line feed - is refused whole too, its row named, by
this import and by the events' (`/events/csv`). A roster file may hold at most
50,000 rows. Rows that cannot be imported are left out and the first 50 are named;
when there are more than 1,000 of them, the whole file is refused.

### Roles at a glance
| Capability | super_admin | org_admin | operator | dept_viewer |
|---|:---:|:---:|:---:|:---:|
| View dashboards | Yes | Yes | Yes | Yes (own dept) |
| Recompute / ingest | Yes | Yes | Yes | - |
| Manage campaigns & roster | Yes | Yes | Yes | - |
| Manage users | Yes | Yes | - | - |
| Local runs (Simulations), in an organisation the super administrator allowed | Yes | Yes | Yes | - |
| AI provider (the Claude key, the model, the caps) | Yes | - | - | - |
| Export CSV | Yes | Yes | Yes | Yes (own dept) |

A department viewer's dashboards are their department's: its people, their scores, and only the campaigns that
reached them - those in which one of its people was targeted or has an event recorded (events can come without a
target: sent through the events API or imported from a CSV - `POST /api/v1/tenants/{tid}/events`, `/events/csv`). The
Overview's count of campaigns is the same; when no campaign has reached the department yet, its campaigns panel says
so. A local run reaches them when it is sent; until then it is in none of their lists.

**Campaign alerts** - the bell in the top bar, with an organisation open - lists the newest campaigns where someone
submitted credentials (up to six) and counts the submissions that are new to you. What you were shown is kept on the
server for your account, not in the browser: opening the alerts in one browser marks them seen in every other browser
after its next read (the Overview opened again, a reload, or - where you may - a Recompute), and another account at the
same browser has its own count. When marking them fails, they stay new, and their next opening marks them again; the
alerts say so while they are open - a failure answered after they were closed is not said. An account whose department
(a department viewer's) or whose role, to or from department viewer, changes starts again with every submission new.

### The console's addresses
Each page of the console has an address of its own - `#/overview`, `#/people`, `#/trends`, `#/manage` and the rest -
to bookmark, to share, or to open in a new tab (a section with Ctrl, Cmd or the middle button). It keeps what the page
shows: People's department, band and role filters and its sort, the Trends range, the Manage tab - and, for a super
administrator, the organisation open (its id). It never holds a name, an email or People's search text. An address
opens after the sign-in - but where the server ended a sign-in (after inactivity, say) and another account signs in at
that tab, that account starts on the Overview, with nothing of the address. A page the role may not open is the
Overview; an organisation not on your list is not opened (the console says so); a filter these people do not have is
left out. Back and Forward go through the pages opened -
a filter, a range or a tab changed replaces the entry, it adds none. A page opened while another account was signed
in at that tab is never opened again: Back or Forward onto it leaves the page on show, and puts its address back.
While a dialog is open - a person's details, the
search (Ctrl+K), a question the console asks - Back, Forward and an address typed in change nothing: the address is
put back, and the dialog stays as it is. Close it first.

### The Overview's dates
The Overview's tiles, risk bands and department heatmap are drawn from the scores saved at the last recompute
(**Recompute**, the portal's floor write or the nightly one below), and each says when the events those scores count
were read ("Scores as of ...": the moment that recompute began to read them; the scores are worked out from what it
read). Its trend is worked out from the events whenever it is read ("Trend as of today"), so the two can differ until
the next Recompute. When the saved scores are more than three days old, a note at the top suggests a Recompute - or,
to a department viewer, asking an administrator.

The backend also recomputes every organisation's scores by itself, once a night, as Recompute does: at 02:00 by the
server's own clock (`NIGHTLY_RECOMPUTE_AT` in `backend/.env`, HH:MM on a 24-hour clock; a Docker container's clock is
UTC unless it is given another zone), or, when the server was off then, at its first run a minute or more after it
starts - the job's second run, about 5 minutes after the start (it runs every 5 minutes) - not at the start itself.
So, while the server runs, the saved scores are a day old at most - unless a recompute fails. Each organisation is
recomputed on its own and leaves a `nightly_recompute` line in its audit log (how many people and campaign scores, and
how long the scoring took - or, when a **Recompute** or the portal's floor write read the events after it and saved
its scores first, that it left those as they were); one whose recompute fails is tried again an hour later, the others
are not held up, and the server log says why. On SQLite an organisation's new scores are written under the database's
write lock (measured: about 15 s for 12,000 people; on Postgres the time is not measured). Reading goes on meanwhile,
but a sign-in - the console's, or a portal administrator's through PhishAwareness -, a sign-out, a change of two-step
sign-in and the other writes that may not hang behind a long one (among them the Security page's actions, the "To
review" list's and a save of the sign-in countries setting) wait at most 5 s for it and are then refused with "The
server is busy - try again in a moment." (a 503 with Retry-After 5 s; nothing is changed, and a try after the write
goes through); other writes wait up to 30 s. So choose a quiet hour. `NIGHTLY_RECOMPUTE=0` turns it off - for example
where a scheduled task already calls Recompute.

Two recomputes can overlap - a **Recompute** while the portal writes a new hire's floor, or while the nightly one
runs. The scores of the one that read the events later are kept, whichever of the two finishes first: the other,
read earlier, leaves them as they are and saves nothing of its own. Saved scores stamped later than the server's
present - its clock was moved forward and back - count as older: they are replaced as usual, and the server log
says so.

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

**Your own account** (**Account**, in the side menu):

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
"In the console, open Account in the side menu (on a phone: Menu, then Account). Security is on that page."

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
is not sent and waits for the next code. Only a whole code is sent: six
digits (spaces between them are fine) - anything else typed there is not
sent, so it costs no try, and the field says "Type the 6 digits your
authenticator app shows now." A blank field (empty, or white space only)
sends nothing and says nothing, as before. One code serves every tab of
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

**The Security page** (Account, in the side menu - every role): where the account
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
(see above). Accounts the reported account invited, roles it changed, service
tokens and new secrets are not taken back. The emails to the owner and to the
administrators list the ones made in the last 7 days that are still there:
look at each of them. A portal administrator's sign-ins to the portal are listed here
too. A portal sign-in ended here (End, **This wasn't me**, an account
disabled or its role changed) can change nothing on the portal from that
moment - every change there asks PhishAwareness first; its admin pages
still show what they read for up to a minute, until the portal's next check.
Two exceptions. While PhishAwareness does not answer, the portal cannot ask:
a change still goes on for up to 5 minutes after PhishAwareness last
answered; after that it is refused until PhishAwareness answers again. And
for 15 seconds after a check that got no answer, a change does not ask again
(even if PhishAwareness is answering again by then).

**"To review"** (a page of the side menu, for organisation administrators and
the super administrator). What the sign-in watch put on your list about the accounts
you look after: sign-ins that stopped after the password, the high-risk
events (marked **High risk**: a copied device cookie, a pause of the code
checks, another browser, wrong codes from a new network, "This wasn't me";
with trusted countries - below - a sign-in or a signed-in account from
outside them) and heavy guessing (20 wrong passwords within an hour). Look
into each entry - ask the person whether it was them - then **Mark
reviewed**, with a note if you like (the other administrators see it; it is
on the record). The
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
  log, the two-step tables or accounts); the country data (its own note
  below): its saved table read again when another writer changed it, and
  once a day its refresh - with the download on, the registries' file
  fetched when it changed, in a thread of its own so that the other steps do
  not wait; the nightly recompute (at the end of "The Overview's dates"
  above): every organisation's scores, once a night; last, on SQLite, the
  `-wal` emptied
  (`PRAGMA wal_checkpoint(TRUNCATE)`: it waits at most 100 ms for the
  database, then holds the write lock while it copies the `-wal` into the
  file - measured 15-16 ms at about 4 MB, 156-188 ms at about 34 MB; a
  database viewer holding an old snapshot only moves it to the next run, and
  a `-wal` no run could empty for a day is a warning once a day). `UPKEEP` turns it
  off (`0`, `false`, `no`, `off`; another value is taken as on, and the log
  says so when the job starts) - only for the tests: without it nothing above
  happens. Several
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
  `FORWARDED_ALLOW_IPS` to the proxy's address (where: `SECURITY.md`, section
  6), or every request comes from the proxy's network. A request with no usable
  address goes on as from a known network (nothing to compare) - the log says so
  once. In development, `127.0.0.1` and `::1` are different
  networks, and the browser's device emulation is a different browser.
- *Mail* must work: the alerts, the "This wasn't me" link and the summary are
  emails (development: the dev outbox). An email the mail server refuses is
  tried again - a delayed email as long after as it has waited (5 minutes at
  first, at most an hour; given up, with an error line, once its sign-in is a
  day old - it stays on "To review" where its kind is listed), the summary's
  entries in the next day's summary (unless another administrator got them) -
  and the log names the sign-in events that wait.

## Trusted countries (Phase 7b)

An organisation can say from which countries its people sign in - to the
console, to the portal's administrator pages and to the portal.

**The setting** (Manage -> Settings, "Sign-in countries" - the organisation's
administrators and the super administrator; operators and viewers do not see
it):
- **Off** (the default): sign-ins are not checked by country.
- **Alert:** a sign-in from outside the trusted countries goes on. The person
  and the administrators are emailed (each at most once a day per person and
  country), and it is listed on "To review".
- **Block:** a sign-in from outside the trusted countries is stopped - after
  the right password and code, so the code is used - and so is a request of a
  running sign-in from outside them. The person and the administrators are
  emailed (each at most once an hour per person and country); an
  administrator can allow it on "To review" (below). The person is told
  "This sign-in is from outside the countries your organisation trusts. An
  administrator must approve it. ..." - never which countries are trusted -
  and, when the code they typed was a recovery code, "The recovery code you
  typed is used up and will not work again." (an email tells them too). A
  running console or
  portal stays signed in: it says so until a request from a trusted network
  goes through (both go by the order their requests were sent: a late answer
  to an earlier one changes nothing).
- **The trusted countries:** 1 to 30, picked by name or code.
- **Your organisation's time zone** (an IANA name, such as Europe/Paris -
  picked from the page's list, whatever its case): the organisation's days end
  at midnight there - for a device trusted for the day, and for "Allow until".
- **Also check with IPinfo Lite** (the second source, below): only when this
  server has a lookup service set up.

Saving needs **your own code** from your authenticator app (a session left
open cannot change it); the change is on the audit log, the other
administrators are emailed, and the portal follows it within 5 minutes. A save
that changes nothing - another administrator may have saved the same
meanwhile - tells nobody, and the page says "Nothing was changed". The
page refuses, in words, what would lock you out or check nothing: Alert or
Block when the server has no country data, when it sees no address for you,
or when your own network is outside the countries you are saving - by the
registry files, or, with the lookup ticked, by IPinfo Lite (that refusal says
which country IPinfo places you in, and the page names that country) - and
the lookup ticked when this server has no lookup service. It shows
"Your address now" (the country this server places you in - check it before
choosing Block), the country data's date (red when there is none), the
lookup service's last answer and yesterday's misses (while this server's
switch is off: only that the service is set up, and its last answer - no
sign-in asks it then), and - when the
organisation has a portal token - when the portal last read the setting, or
that it has not read it since the last change (the portal reads it every 5
minutes; if it does not, its own log says why). The super administrator is
never checked (no organisation).

**Where an address is.** The network of the address (its /24, or /48 for
IPv6) is looked up in the internet registries' daily file: the country the
block was **registered** to - not where it is used (clouds, VPNs, roaming
phones). A private network counts as inside; an address the file does not
place counts as outside. With no country data the check is skipped - never a
lock-out - and the setting page (a saved Alert or Block checks nothing until
data comes) and the daily summary say so.

**A device trusted for the day** (Alert and Block). A device that completes a
sign-in - or types the code to go on - on a network inside the trusted
countries is not asked for the code again on other networks inside them until
the organisation's midnight (Phase 7a's code to go on still asks for a new
network outside them, and everywhere with Off). The portal's administrators
get no day trust: their devices are PhishAwareness's.

**"Allow until"** (on "To review", on an entry Block stopped - in any list:
"Stopped: a sign-in from outside the trusted countries", "A signed-in account
was refused on a network outside the trusted countries" for a running session,
or "Let in by the registry files, then refused - ..." when the lookup service's
answer came after the files had let it through). Another administrator - never
the person - allows that person to sign in from outside the trusted countries
until the end of a day (a week on unless you change it; at most 30 days, by
the organisation's days):
- **These countries only** - the countries that were outside at that sign-in
  (preselected);
- **Chosen countries** - 1 to 30, picked by name or code;
- **All countries** - Block switched off for that person until then: it needs
  your own code.

With the lookup service ticked, listed countries hold only for what both
sources say: when the service places that network outside the trusted
countries, in a country the allowance does not list, Block refuses the person
there - at the sign-in, or, in the console, from their next request when its
answer comes after the sign-in. The portal's administrator pages do not follow
such a later answer: it judges that person's next sign-in from that network
within a day (SECURITY.md, residual (12)).
A note goes with the entry, which is marked reviewed. The person is emailed;
an allowance wider than the entry is emailed to the other administrators (and
the super administrator - when the account is not on their own lists, the
email says who can remove it: the organisation's administrators); all of it is
on the record. The entry shows its
active allowances with **Remove** (it asks first; the person is told), and
the **Allowed** list holds every entry an allowance is active on. The
portal's Activity page does the same for its employees (the portal's guide,
section 9c).

**The second source: a lookup service (optional).** The registries' file
alone is a complete check. An operator may add IPinfo Lite as a second
opinion: a free IPinfo account, its token in `COUNTRY_LOOKUP_KEY` and
`COUNTRY_LOOKUP=ipinfo`, and at most `COUNTRY_LOOKUP_DAILY_MAX` questions a
day (default 10,000; one account at most 50 new questions a day, counted in
each process) - the portal: its own `PORTAL_COUNTRY_LOOKUP`,
`PORTAL_COUNTRY_LOOKUP_KEY` and `PORTAL_COUNTRY_LOOKUP_DAILY_MAX`. Then an
organisation may tick "Also check with IPinfo Lite".
- *What is sent, to whom, when:* the first address of a new network (its /24
  or /48 - never the person's own address, a name or an account) goes to
  IPinfo (`https://api.ipinfo.io/lite/`, a US company; its terms:
  `https://ipinfo.io/terms-of-service`, its data-processing agreement
  `https://ipinfo.io/data-processing-agreement`, its privacy policy
  `https://ipinfo.io/privacy-policy`) - at most once a day per network, for an
  organisation that ticked it, when a sign-in or a request comes from a
  network the file places inside (under Block also at a right password from
  outside), and when you save the setting with the tick (about your own
  network). An answer is used for a day and deleted after 7 days. IPinfo also
  sees this server's address.
- *What it does:* a sign-in is outside when either the file or IPinfo says so -
  IPinfo can add a stop, never remove one. Block waits for its answer 2
  seconds at most at a sign-in; when it does not answer, the file decides.
- *Its credit line:* IPinfo's data is under CC BY-SA 4.0 and must be credited
  wherever an answer is shown - "IP address data is powered by IPinfo", linked
  to `https://ipinfo.io`. The setting page and the portal's Settings card,
  both review lists and both Security pages show it; an email that names one
  of its answers carries it as plain text ("Credit: ..." after the "From") -
  emails carry no links.
- *Before turning it on,* check your own data-protection duties: these
  addresses are personal data, processed in the United States. *To stop it:*
  untick it (one organisation), or unset `COUNTRY_LOOKUP` / its key (the whole
  server; a portal with its own service: `PORTAL_COUNTRY_LOOKUP` / its key).

**Running it (ops notes).**
- *The country data:* the upkeep job fetches the registries' combined file
  (`https://ftp.ripe.net/pub/stats/ripencc/nro-stats/latest/`, about 55 MB)
  once a day over HTTPS when its SHA-256 says it changed, checks it and keeps
  it in `COUNTRY_DATA_DIR` (default `backend/country_data`; the portal's
  `PORTAL_COUNTRY_DATA_DIR` may be the same folder) - on persistent storage.
  The last good copy stays in use when a download fails or a file looks wrong;
  older than 7 days, the setting page says so. Without internet, set
  `COUNTRY_DOWNLOAD=0` (the portal: `PORTAL_COUNTRY_DOWNLOAD=0`) and drop the
  file in yourself: `python -m app.countries import <file or folder>` (the
  combined file or the five registries' files).
- *Outbound HTTPS* from both apps: `ftp.ripe.net`; with a lookup service also
  `api.ipinfo.io`.
- *The switches:* `SIGN_IN_COUNTRIES=off` (backend) and
  `PORTAL_SIGN_IN_COUNTRIES=off` (portal) make every organisation behave as
  Off on that install - the emergency switch if a setting locks people out.
  Each switch is its own app's: to stop the checks at the portal too, set
  both. A switch takes on or off (or 1 / true / yes, 0 / false / no); any
  other value is taken as on - the start's log and the setting page say so.
  `DEV_LOOPBACK_COUNTRY` (the portal: `PORTAL_DEV_LOOPBACK_COUNTRY`;
  any `ENV` but a development one refuses it) gives a loopback address a
  country, to try it on one machine.
- *The client's address* decides the country: behind a reverse proxy, set
  `FORWARDED_ALLOW_IPS` to the proxy's address - **never `*`**: then any
  client can choose its own address with an X-Forwarded-For header (a private
  one counts as inside), and Block checks nothing. `SECURITY.md`, section 6,
  says where to set it.
- *The daily summary* says when there is no country data while a check is on,
  when the lookup service is ticked but this server has none set up
  (`COUNTRY_LOOKUP` or its key unset), and how often the lookup service could
  not be asked yesterday - once for each sign-in it could not be asked about,
  and once a day for each signed-in session's network, however many of that
  network's questions went unanswered (a save of the setting never counts).
  For an
  organisation with a portal token it also says when the portal has not read
  the setting for an hour - whatever this server's switch says, as the portal
  follows the setting as saved. The hour counts from this server's own start
  too: a portal cannot read while PhishAwareness is down, so the first summary
  after a start (a minute after it) never says it.

## AI provider: Claude for the local runs (Phase 9c)

Claude, Anthropic's model, can draft the emails of the local runs (next
section). The super administrator sets it up on the **AI provider** page.
Nothing is sent to Anthropic until a key is saved there and somebody presses
Test, Sample draft or, in a run, Draft.

**Before you save a key,** read `SECURITY.md`, section 5 ("Claude and the
local runs"): it says what Anthropic receives and how long it keeps it. Check
your own data-protection duties and read Anthropic's usage policy
(`https://www.anthropic.com/legal/aup`).

**Setting it up.**

1. In the Claude Console, create an API key. Setting a monthly spend limit
   there as well is a good idea.
2. Paste it into **Claude API key**. It starts with `sk-ant-api` and two
   digits, or with `sk-ant-usr-`; any other kind of key is refused. If the
   browser offers to save the Claude key, decline: the page asks it not to
   offer, but cannot be sure that it will not.
3. Tick the organisations that may use Claude. None is ticked at first.
4. Type the code your authenticator app shows and press **Save**. A new key
   and a change of the ticked organisations need that code; the model and the
   caps do not.
5. Press **Test**. It sends one tiny request with the saved key and model, and
   says how long the answer took or why it failed. **Sample draft** writes one
   email for a made-up organisation, as a run's draft is written, and shows
   its cost.

**The key** is stored encrypted and is never shown again: the page says only
that it is set, when and by whom. To replace it, paste a new one and save.
**Remove the key** asks for your code and for a confirmation. There is one key
for the whole install; a key for each organisation is future work. Every copy
of the database holds the Claude key as it was when the copy was made,
encrypted with this install's `ENCRYPTION_KEY`: a backup, the copy a migration
keeps, the demo's kept copy. Keep them as safe as `backend/.env`. Removing the
key does not reach those copies. To make it useless, revoke it in the Claude
Console.

**The model** is Claude Sonnet 5.5 on a new install. Claude Sonnet 5.6, Claude
Opus 5.5 and Claude Opus 5.6 can be chosen instead. When the chosen model
declines a draft, Anthropic may have another Claude model write it; the draft
says which one did. An Anthropic account with zero data retention may be
refused Claude Opus 5.6: Anthropic keeps this model's data for 30 days, with
exceptions it names (its privacy centre, article 15425996, read on 22 December
2026). An ordinary account is not affected.

**The caps** bound the use and the spend. Each Test and each sample draft
counts as a draft. The day is the UTC day: the counts start again at midnight
UTC.

| Cap | You may set |
|---|---|
| **People in a run** | 1 to 10 (10 on a new install); never more than 10 |
| **Drafts a day** | 1 to 200 (50) |
| **Dollars a day** | $2.00 to $20.00 ($5.00) |

The dollars are an estimate made from the answer's token counts; the Claude
Console shows what is really billed. Before each call the server sets aside
the most it could cost (about one dollar for a draft, and more when the
events' texts are long), so a draft can be refused while the day's spend is
still below the cap.

**What stops the calls.** Three failures in a row stop every call for five
minutes. `AI_DRAFTS=off` (or `0`, `false`, `no`) in `backend/.env`, or for
Docker in the `.env` beside `docker-compose.yml`, stops every call from the
next start until it is taken out; any other value is taken as off too, unless
it is `on`, `1`, `true` or `yes`. The page says when either is so. While
Claude is stopped, declines or fails, a run can use the simulated draft (next
section).

## Simulations: local runs (Phase 9c)

A local run is a small phishing exercise played on one computer: an email for
a few made-up people, a demo inbox, one landing page, and the signals that
come back. It sends no email and needs no GoPhish. Campaigns to real mailboxes
stay with GoPhish (`docs/INTEGRATIONS_GUIDE.md`).

**What it needs.** The super administrator has ticked the organisation on the
AI provider page, and the organisation has a company profile. Today only the
demo's seed writes a profile and the company's events; no page edits them.

**The steps,** on the **Simulations** page:

1. **Make the run:** a name, a tier (1 to 3), an attack vector, and either a
   whole department or people you pick. **Credential harvest** opens a page
   with a sign-in form; **Link only** shows the "This was a phishing
   simulation" page at once. A run takes at most 10 people, or fewer if the
   super administrator saved a lower number. Each must be active and have an
   address on a reserved domain: `.example`, `.test`, `.invalid` or
   `.localhost`.
2. **Draft the email:** choose the company's events it may use, at most ten,
   and press **Draft with Claude**. It can take up to about two minutes. In a
   Tier 3 run each email comes from the person's own manager; people with no
   manager on file get a second, Tier 2 draft. When Claude's draft is not
   ready, the page says why and offers the simulated draft, or one approved
   for an earlier run. The simulated draft is a fixed text, labelled
   "Simulated - not written by Claude" wherever it is shown, and is never used
   unless you choose it.
3. **Approve it:** the page shows the draft as one of the run's people will
   receive it. Read all of it, then press **Approve this draft**. A draft
   written again needs an approval of its own.
4. **Send it:** tick that the run is authorised, and send. Each person's email
   goes to the demo inbox. A run is sent once.
5. **Play it:** the page brings the demo inbox and the live trace to the top of
   the window. Choose a person in the demo inbox and press Open: you stand in
   for them, and their email opens. Press the email's button, and the landing
   page opens in a new tab. Report phishing reports the email in their place.
   Open and Report phishing are recorded as theirs, once each, and the audit
   log names you. Two people of one name are numbered, (1) and (2). The live
   trace beside the inbox shows each person's signals as they come and how deep
   they went, in points: "57 of at most 57 points" is an email opened, its link
   clicked, a stay that scores, a field focused and the form sent. The most is
   17 in a Link only run, whose page has no form. **The calculation** under them
   shows what each signal added, the tier's weight, and the person's HRS
   before the run and now.
6. **Bring the scores along:** press **Recompute** in the top bar, and People
   and the Overview count the run.
7. **End it:** press **Complete** when it is done, or **Halt** to stop it at
   once. Either way its links record nothing from then on, and the run never
   starts again. A run ended before 7 days have passed since its send counts for
   nobody who did nothing with their email: it does not lower their
   Susceptibility Index. To have it count, leave the run running for the 7 days.

**What is recorded:** that the email was sent, opened and reported, that the
link was clicked, how long the page was shown (a stay scores above 10
seconds), that a credential field was given the focus, that something was
typed but not sent, and that the form was sent. What was typed is never read
or sent. A credential field is not only a password field: it is also any field
whose name, id or autocomplete holds one of these words (pass, pwd, otp,
secret, user, email, login or account). Both fields of the landing page count.

**If a browser stops the page's script:** the click and the sent form are
recorded by the server itself, whatever the browser does. How long the page was
shown, the field and the typing come from the page's script. A browser or an
add-on that stops it leaves these three out, and nothing on the screen says so:
someone who did all of it and sent the form gets a depth of 47 instead of 57.
A tracker blocker finds no file of ours to stop, because the page holds its
script itself: on 22 December 2026 everything arrived from Brave, at its
standard and at its strictest blocking of trackers, and from Microsoft Edge.

**Where it works.** Only on the computer that runs the backend, with the
console opened on `http://localhost:5173`, never on `http://127.0.0.1:5173`: a
browser would then send the console's cookies to the landing page, which
answers with the "This was a phishing simulation" page and records nothing. A
run cannot be followed anywhere else, so not in the Docker setup and not
behind a reverse proxy: there the landing page answers 404. If the backend
does not use port 8000, set `SIM_LANDING_BASE` in `backend/.env` to
`http://127.0.0.1:<port>`.

**In the rest of the console** a run is a campaign: it counts in the scores,
the Overview, the trends and Campaign alerts, and a department viewer sees it
there once it was sent to someone of their department, but never its drafts or
its inbox. A run's age counts from its send, however long before that it was
made.
**Manage > Campaigns** lists it as a local run. Its status, tier, attack
vector and GoPhish link cannot be changed there. Deleting it there deletes its
drafts, its emails and its events. Removing a person from the roster removes
their emails.

**The demo.** `Start-Demo.bat` starts the backend and the console on a
database of their own, `demo/phishawareness-demo.db`, with a made-up
organisation, its profile, its events and a history; the install's own
database is not touched. It refuses to start while something else uses port
8000 or 5173. `Keep-Demo.bat` keeps a copy of that database, and
`Reset-Demo.bat` puts it back. The `demo` folder holds what was set up in it,
the password hash, the two-step secret and the Claude key among them: never
share it.

**If you change `ENCRYPTION_KEY`,** the key change's script re-encrypts the
install's own database, not the demo's: it only names the demo's files. Do the
demo's own steps before you remove the previous key. They are in
`backend/.env.example`: the script once more, for the demo's database, then
`Keep-Demo.bat`, then the older copies in `demo` deleted. Without them the
demo's sign-in fails, its Claude key cannot be read, and the copies stay open to
whoever holds the previous key.

## CSV export

The **Export** button in the top bar (and `GET /api/v1/tenants/{tid}/manage/export/employees.csv`)
downloads current risk scores. A departmental viewer's export is scoped to
their department.

## How this score is calculated (Phase 9c)

The page **How this score is calculated**, in the side menu for everyone who
sees People, a department viewer too, shows how the scores come about. It only
shows: nothing on it changes a score. It has six parts:

- **The formula:** the points of each step, the two rules for a report, the
  tier's weight, the decay, and how the campaigns are combined; then the
  Susceptibility Index and the organisation risk. The weights are read from
  the server as they are now, with this organisation's own scoring model.
- **The half-life:** a campaign's weight halves every 180 days (90 until Phase
  9b).
- **A worked example:** one person, one campaign, from the steps to the score,
  half a year later.
- **The bands** and where each begins.
- **Today's weights beside the team's study:** what Saad Thibian's models
  learned and the formula his search chose, for comparison; the formula uses
  none of them. The study's units and caveats stand with the table.
  `docs/Evaluation.md`, section 2, records the study and what was kept.
- **What the steps alone do not say:** typing and sending the form are
  alternatives; a local run cannot reach the download and the chatbot steps;
  and a change of the scoring model moves people between bands.

**For one person,** open them in People. At the foot of their details, "How
this score adds up" lists each campaign that scored: its steps with their
points, the tier's weight, the decay, and what is left of it today; then each
campaign they were only sent, which is no part of the HRS; then the average,
the peak, the blend, and the band they lead to. It is worked out at that
moment ("Live now"). The scores above it are those of the last Recompute, so
the two can differ, by events that came in since and by the days that passed.

**The score ahead.** The link at the end of that list opens the page for that
person, and the page then begins with their score today and in 30, 90, 180 and
365 days if nothing more happens: no click, no report, no new campaign. Under
it stands what makes the score fall by time alone and what does not. Nothing
of it is stored. Opened from the menu, the page says at its end how to get
there.

## Score calibration (HRS aggregation)

The headline HRS can combine a person's campaigns three ways, set via env
(`HRS_AGGREGATION`), addressing the "distribution skews Low" question:

- **`average`** - decay-weighted mean, `sum(r x w)/max(sum(w), 1)`: the
  evidence floor makes a lone, stale failure fade in absolute terms
  instead of scoring as if it happened yesterday. Faithful to the original
  spec; a single severe failure is diluted by the person's other scored
  campaigns, one whose email they only opened among them. A campaign they
  were only sent is not scored, so it dilutes nothing.
- **`peak`** - the single worst campaign, so one bad failure always stands
  out and never hides behind good behaviour.
- **`blend`** (default) - `HRS_BLEND_ALPHA x peak + (1-alpha) x average`
  (alpha default 0.5); a tunable middle ground.

The Susceptibility Index always uses the weighted mean. A campaign the person
was sent and ignored counts as a zero in it from 7 days after the send. A local
run that was completed or halted before those 7 days had passed is not counted
("Sent emails in the Susceptibility Index", at the end of this guide).

Change the mode in `.env` (or the environment) and run **Recompute**. Nothing
else hard-codes the choice - all point values remain in
`app/scoring/constants.py`.

**A change of the model moves people's bands** with nothing new done by them,
and the portal can answer a higher band with remedial training. The same holds
for an organisation's own choice in **Manage > Settings**. Do not change it
before or during a demonstration.

Events of a kind this version does not know - a newer version's, read
after going back to this one - are left out of every score, count and
list, as if they were not there: a campaign in which a person has only
such events is not scored for them, and nothing fails. When an
organisation's scores are recomputed (**Recompute**, the nightly
recompute, the portal's floor write), the server log says so in a
WARNING - at most once a day per organisation, by each server process:
`scoring: organisation ... holds N event(s) of kinds this version does
not know (...)`, each kind with its count; never a person or a secret.
That is what the version before Phase 9c does with the `sent` events, after
going back to it.

## Serving the console (the web host)

The console (`frontend/`, built by `npm run build` into `frontend/dist/`) is served by a web host that is not part of
this repository. Whatever serves it MUST send these headers (Phase 8, the security review's RS6; pinned by
`frontend/src/hosting.test.js`):

- **The content security policy**, on every page and file of the console:

  `Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'`

  Checked against what the built console loads: its scripts are files of its own site (the bundle under `/assets/`
  and `/theme-boot.js`; `index.html` has no inline script, no inline handler and no inline style sheet); its one style
  sheet; its fonts from `/fonts/`; its favicon `/favicon.svg` and inline SVG drawings; its app manifest
  `/manifest.webmanifest` and the icons under `/icons/` (`manifest-src` falls back to `default-src 'self'`). React's
  `style` props are set
  through the CSS object model, which `style-src 'self'` allows. `form-action` does not fall back to `default-src`,
  so it is named: every form of the console is sent by its script and names no address. Three notes:
  - `connect-src 'self'` holds while the API is served from the console's own origin (the default:
    `VITE_API_BASE` empty). If the API is on another origin, add exactly that origin to `connect-src` - nothing
    wider. Every request a signed-in tab sends is then preflighted (the browser sends an `OPTIONS` request first):
    it carries the header `X-Console-As`, the address of the account the tab shows (Phase 8, N1005). The backend
    allows every header for the origins in `CORS_ORIGINS`; a proxy or gateway in front of it must let `OPTIONS`
    through and allow `X-Console-As` too.
  - `img-src 'self' data:`: the console loads no `data:` image today; `img-src 'self'` would also do.
  - `frame-ancestors` works only as a header (never in a `<meta>` tag).
- **Caching:** `Cache-Control: no-cache` for `/`, `/index.html` and `/theme-boot.js` - they name the current build,
  and a browser must ask again after an upgrade. The files under `/assets/` carry a hash in their names and may be
  kept long (`Cache-Control: max-age=31536000, immutable`). `/fonts/`, `/favicon.svg`, `/manifest.webmanifest` and
  `/icons/` keep their names when their content changes: a short cache only (for example a day).
- **Types:** `X-Content-Type-Options: nosniff`, with each file's correct type - `text/html`, `text/javascript`,
  `text/css`, `font/woff2`, `image/svg+xml`, `image/png`, and `application/manifest+json` for the manifest.
- **The installable app** (Phase 8, O2a): the console can be installed as an app of its own where the browser offers
  that, from its manifest. **There is no offline mode:** the console has no service worker. How long a browser may
  keep the console's files is the host's (Caching, above), and the backend tells it never to keep its answers
  (`no-store`); a console already open says that a request failed ("The server cannot be reached - check the
  connection and try again."). A console page the browser kept in its back-forward cache - left for another site,
  then come back to with Back - is covered until the server confirms that its account is still signed in ("Checking
  your sign-in"): nothing of the account shows on the browser's word alone. With the server stopped - or with no
  answer from it within ten seconds - the cover stays and says so, with "Try again"; Back or Forward between the
  console's own pages still draws them, their reads failing; a reload shows the browser's own error page. Its
  icons are drawn from the console's mark by `frontend/scripts/icons.js`
  (`node scripts/icons.js` from `frontend/` after the mark changes).
- **The backend's own headers** (`backend/app/api/security_headers.py`), on the console's files too:
  `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`,
  `Permissions-Policy: geolocation=(), microphone=(), camera=(), interest-cohort=()`,
  `Cross-Origin-Opener-Policy: same-origin`, `Cross-Origin-Resource-Policy: same-origin`, and in production
  `Strict-Transport-Security: max-age=63072000; includeSubDomains`.

## Database migrations (Alembic)

The backend brings its database to the newest migration at every start
(`app/db/migrate.py`, SQLite and Postgres): an empty database is built, one
Alembic already manages is upgraded, and one made by the old create-all
startup (tables, no migration history) is converted once. On SQLite, when
something will change, a copy of the file is taken first
(`<file>.pre-<revision>.bak`, kept as `<file>.pre-<revision>-<time>.bak` after
a good start; after a failed one the log says how to put it back); run one
backend process per SQLite file. On Postgres a lock keeps two instances that
start together from migrating at once. To run the migrations yourself
instead:

```bash
cd backend
export USE_ALEMBIC=1            # the app then leaves the schema to you at startup
export DATABASE_URL=...         # your real database
alembic upgrade head           # apply migrations
```

When you change the models later:

```bash
alembic revision --autogenerate -m "describe the change"
alembic upgrade head
```

The migrations under `backend/migrations/versions/` build the current
schema (`alembic check` finds no difference from the models).
`render_as_batch` is enabled so ALTERs work on SQLite too.

**Deleted data (SQLite).** In both apps a delete overwrites the row where it
lies - its table cell, its index entries, the pages it frees - with zeros
(`PRAGMA secure_delete = ON` on every connection), whatever SQLite's build.
In the portal those zeros are in its file once the delete is committed; in
the backend they reach the file, and its `-wal` is emptied, at the upkeep
job's next run (every 5 minutes). What can still stand is in SECURITY.md,
section 5 ("Deleted data in the SQLite files"): an earlier copy of a row
that SQLite's own page rebuilds left in an unused part of a page - a few of
the deleted rows of a busy table - until SQLite writes over that space or a
VACUUM rewrites the file (the key rotation script makes one, run with the
app stopped - the steps are there); the `-wal` while a database viewer holds an old
snapshot or the upkeep job is off; what was deleted before this version;
copies of the files. Keep copies of the database files as safe as the
database itself.

### Going back to an earlier version

An earlier version does not start on a database that a newer one has migrated:
it stops with "Can't locate revision identified by ...". To go back from Phase
9c to the version before it:

1. Stop the app: every window of it, on every computer that uses the database.
2. Copy the database. On SQLite, copy `phishawareness.db` together with
   `phishawareness.db-wal` and `phishawareness.db-shm` if they are there: the
   newest changes can still be in them. On Postgres, make a dump.
3. With the newer version's code still in place, undo its migrations from
   `backend/`:

   ```bash
   export USE_ALEMBIC=1                 # Windows cmd: set USE_ALEMBIC=1
   python -m alembic downgrade d8e9f0a1b2c3
   ```

   Use the backend's own Python (`backend/.venv`) and its own `DATABASE_URL`.
   While `USE_ALEMBIC=1` is set, a start of the newer version by mistake does
   not migrate the database again.
4. Put the earlier version's code in place, unset `USE_ALEMBIC`, and start it.

**What is lost:** the Claude key, the AI provider's settings and day counts,
the organisations ticked, every draft and every email of the demo inbox.
**What stays:** the people, the campaigns and all their events, the local
runs' among them. The earlier version leaves out the "sent" events it does not
know. The links of the local runs record nothing any more, also after a later
upgrade.

**The other way,** on SQLite, is the copy the upgrade made:
`phishawareness.db.pre-<revision>-<time>.bak`. Stop the app, delete the `-wal`
and `-shm` files, and put the copy in the database's place. Everything done
since the upgrade is lost.

**Three cautions.** If the earlier version was started on the newer database
before step 3, it changed nothing but left a copy named
`phishawareness.db.pre-d8e9f0a1b2c3.bak`. That is a copy of the newer
database: delete it, or a later start of the earlier version may take it for
its own. Do not run an earlier version's key rotation on a newer database: it
does not know the Claude key and leaves it under the old `ENCRYPTION_KEY`. And
every copy of the database made while Phase 9c ran holds the Claude key, so
keep it as safe as `backend/.env`, or revoke the key in the Claude Console.

The packages Phase 9c added do no harm to the earlier version. To have exactly
its own, run `python -m pip install --require-hashes -r requirements-dev.txt`
in its `backend/`.

## Continuous integration

`.github/workflows/ci.yml` runs on every push to `main` (or `master`), on
every pull request and when started by hand. Its six jobs, by the names
GitHub lists them under:

- **Lint (ruff)** - `ruff check` over the backend and the portal, and a check
  that the packages the two apps' locks share have the same versions
  (`backend/scripts/check_lock_versions.py`).
- **Backend tests, eval, audit** - the backend's test suite (on SQLite), the
  scoring-evaluation gate (`backend/scripts/run_eval.py`) and `pip-audit` of
  the backend's two locks.
- **Postgres (migrations + Postgres-only tests)** - a Postgres 16 database:
  the backend's migrations up, checked against the models (`alembic check`),
  down to nothing and up again; then the tests that need Postgres - the
  backend's (`backend/app/tests/test_postgres.py`) and, with the portal's lock
  installed too, the portal's (`portal/app/tests/test_nul_refused_on_postgres.py`,
  its tables in a schema of their own).
- **Portal tests, audit** - the portal's test suite and `pip-audit` of its two
  locks.
- **Console lint, tests, build, audit** - ESLint, the console's tests and the
  portal page's tests (Vitest), the console's build, and `npm audit` (high and
  above).
- **Audit (Windows-only packages)** - `pip-audit` of all four locks on
  Windows, where the packages only Windows installs are checked too.

Green CI means every one of these passed.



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
   hides behind seven emails the person only opened. `average` and `peak` remain
   selectable. An **evidence floor** (sumw floored at 1) makes a lone,
   stale failure fade in absolute terms instead of scoring as if it
   happened yesterday.

### Sent emails in the Susceptibility Index (Phase 9c)

Since Phase 9c the platform records who was sent a campaign: from GoPhish's
"Email Sent" and from a local run's own send. A campaign that a person was
sent and did nothing with counts as a zero in their Susceptibility Index, from
7 days after the send. A local run that was completed or halted before those 7
days had passed is not counted. An ignored email makes a person look safer in
the index, so it counts only when they had the full 7 days to react. The HRS,
its band and its counts do not change by a send.

**At the upgrade the index can go down, once.** The first **Sync now** records the
sends of every past campaign GoPhish still lists. At the next Recompute, or
the nightly one, the index of people who ignored one of them can go down, with
nothing new done by them. It stays as it is for somebody whose index is 0, or
whose campaigns are few and old. Say so to whoever reads the figures. An
organisation that uses only the webhook sees no such move: its campaigns count
from the first one sent after the upgrade (`docs/GoPhish_Integration.md`,
section 5).

The same sync can lower the HRS as well. It gives each linked campaign the day
GoPhish launched it, where the record had the day it was first synced or linked,
and an old failure weighs less from the next Recompute on
(`docs/GoPhish_Integration.md`, section 4).
