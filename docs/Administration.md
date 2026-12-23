# Administration guide

This guide is for the super administrator, who runs the whole install, and for
the administrators of each organisation. It covers the console, accounts and
sign-ins, Claude and the local runs, the scores, and the care of the server and
its database.

The server's settings stand in `backend/.env`, and `backend/.env.example` lists
them with their defaults. A changed setting counts from the server's next start.
With Docker the settings stand in the `.env` beside `docker-compose.yml`, made
from the `.env.example` there, and only a setting that `docker-compose.yml`
names reaches the server. `MAX_UPLOAD_MB`, `UPKEEP`, `SIM_LANDING_BASE` and the
`LDAP_...` and `ENTRA_...` settings are not among them. There a changed setting
counts after `docker compose up -d`; `docker compose restart` does not read it.

| You want to | Read |
|---|---|
| Find your way in the console | [The console's layout](#the-consoles-layout) |
| Add an organisation | [Organisations](#organisations) |
| Invite somebody, import a staff list, connect GoPhish | [Management: the Manage page](#management-the-manage-page) |
| Know who may do what | [Roles at a glance](#roles-at-a-glance) |
| Help somebody who lost their phone | [Two-step sign-in](#two-step-sign-in) |
| Look into a sign-in alert | [Sign-in alerts, the Security page and "To review"](#sign-in-alerts-the-security-page-and-to-review) |
| Accept sign-ins from some countries only | [Trusted countries](#trusted-countries) |
| Connect Claude | [AI provider: Claude for the local runs](#ai-provider-claude-for-the-local-runs) |
| Play a phishing exercise on one computer | [Simulations: local runs](#simulations-local-runs) |
| Understand a score, or choose how it is worked out | [How this score is calculated](#how-this-score-is-calculated), [Score calibration](#score-calibration-hrs-aggregation) |
| Put the console on a web host | [Serving the console](#serving-the-console-the-web-host) |
| Upgrade, or go back to an earlier version | [Database migrations](#database-migrations-alembic) |
| Get over a lost `backend/.env` | [The keys, the backup and a lost `backend/.env`](#the-keys-the-backup-and-a-lost-backendenv) |

## The console's layout

### The side menu

A rail at the left holds the console's mark and name, **Collapse sidebar** and
the pages your account may open:

| Page | Who sees it |
|---|---|
| **Overview**, **People**, **Trends**, **How this score is calculated** | everyone, with an organisation open |
| **Simulations**, **Manage** | everyone but a department viewer, with an organisation open |
| **Organisations**, **AI provider** | the super administrator |
| **To review** | organisation administrators and the super administrator |

At its foot, "Your account" shows the address and the role (a department
viewer's department too), with **Account** (your two-step sign-in and Security),
the **Dark mode** switch and **Sign out**. Each page is a link to an address of
its own (["The console's addresses"](#the-consoles-addresses)).

**Collapse sidebar** folds the rail to its icons (76 px); the button then reads
**Expand sidebar**. Folded, each icon shows its name as a tooltip, and a screen
reader still hears every name. With no choice made, a window 1080 px wide or
narrower starts folded and follows the window's width. A choice is kept in that
browser (`phish_nav_collapsed`).

### The top bar

The top bar says the page's name, with a line under it. At every width it also
holds:

- **Search**;
- the bell of the campaign alerts, with an organisation open;
- the organisation picker with **Open**, for the super administrator;
- **Export**, with an organisation open;
- **Recompute**, with an organisation open, but not for a department viewer;
- "Signed in until" with its time, and in the last 15 minutes the minutes left.

A sign-in lasts at most 8 hours and ends after 30 minutes without use. Two
minutes before that the console asks "Still there?", and **Stay signed in** goes
on. A newer sign-in of the same account to the console ends the earlier one.

### On a phone

In a window 760 px wide or narrower the side menu is a drawer behind **Menu**,
at the top bar's left. **Close menu** (first in the drawer), Escape, a tap
outside it or a page chosen in it closes it. The focus goes back to Menu, or to
the name of the page chosen. While the drawer is open nothing behind it can be
reached, Tab goes round inside it, and a screen reader still hears the console's
error lines.

### The keyboard

When you move to a page, the focus goes to its name, which is the heading in the
top bar, and the browser tab's title names the page ("People - Phishing Risk
Console"). A sign-in does the same for the page it opens. **Skip to content**,
first in the page, moves the focus to the page's name and leaves the address as
it is.

### The theme

The console is dark or light as the system's setting says, also when that
changes while the console is open, until you choose with the **Dark mode**
switch. The choice is kept in that browser (`phish_console_theme`), and its
other tabs follow it.

### Search

**Search** in the top bar, or Ctrl+K (Cmd+K on a Mac) anywhere in the console,
opens one field over the page. It finds the pages your account may open (Account
too), the organisations (for the super administrator), and the people and the
campaigns of the organisation open; a department viewer is offered pages and
people only. The field says what it searches, for example "Search pages, people
and campaigns". The arrow keys move through the results and Enter opens one.
Escape, **Close**, Ctrl+K again or a tap outside it closes it. Nothing typed is
kept.

### Printing

To print a page of the console, use the browser's own command (Ctrl+P, Cmd+P on a
Mac). It is printed in the light colours, also when the screen is dark, and
without the side menu, the top bar, the notes and the list of campaign alerts. A
line at the top names the product, the page and the date and, for the super
administrator, the organisation. Dialogs and a person's details are not printed.
We have not tried it on paper.

### Notes at the foot of the window

The console puts a note at the foot of the window for three things only:
"Exported 3 selected people." after an export of chosen rows, and "Filters
cleared." or "Selection cleared.", both with **Undo**.

No note goes by itself. Each stays until you press its **×** (to a screen
reader, "Dismiss:" and its words), use its Undo, or move to another page,
organisation or account. At most three are shown. A plain note never pushes an
Undo out, and a newer Undo takes an older one's place.

F8 takes the focus to the Undo shown, else to the newest note's Dismiss; after
either, the focus goes back where it was, or to the page's name. Pressed with
the mouse or a finger, a note's × or Undo does the same without moving the page.
A screen reader hears each note's words once, and how F8 reaches it: "Press F8
to reach Undo." after every note with Undo, and "Press F8 to reach Dismiss."
after the first note it hears on a page while no Undo is shown.

While notes are shown the page keeps their height free at its foot, so they
never cover what has the focus. In a window 480 px tall or less (a phone held
sideways, a page zoomed to 400 %) they stand after the page's content, where
they cover nothing. A new one can then be out of sight until the page is
scrolled to its end or F8 is pressed.

Everything else the console says stands in its own lines and banners. The error
line under the top bar has its own **Dismiss**. An error inside a page has none
and goes when you try again.

### Accessibility

`docs/ACCESSIBILITY.md` says how both apps were tested, what was not, and the
known limits.

## Organisations

This part is for the super administrator. One PhishAwareness can serve several
organisations, each with its own people, campaigns, accounts and settings. The
**Organisations** page lists them, with the accounts in use, the invitations
that wait and the active people of each.

To add one:

1. Press **+ New organisation**.
2. Type its name and its first administrator's email address, and under **Code
   from your own authenticator app** the code your app shows now.
3. Press **Create and invite**. The administrator gets an email with a link to
   choose a password, which works for 72 hours. If the mail server does not take
   that email, nothing is created, and the next try needs the app's next code.

To work in an organisation, press **Open** in its row, or choose it in the top
bar and press **Open** there. The console has no way to rename or delete one.

**Load sample data** makes a made-up organisation to look around in. Only a
development server does it; elsewhere the page says so.

Each organisation's training portal is a server of its own. Before a portal's
first start, write its organisation's id into `portal/.env` as `PA_TENANT_ID`,
and the portal service token (Manage, Integration) as `PA_SERVICE_TOKEN`.
Without the id, the first administrator or operator who signs in to the portal
decides which organisation it serves, and that can be somebody of another one.
The id stands in the console's address while the super administrator has the
organisation open: `#/overview?org=<id>`. `docs/PORTAL_GUIDE.md`, section 11,
has the other steps.

## Management: the Manage page

Operators and organisation administrators have **Manage** in the side menu, and
so has the super administrator with an organisation open. It has five tabs:
**Campaigns**, **Employees**, **Users**, **Integration** and **Settings**. An
operator does not see Users. Everything there belongs to the one organisation,
and every change is written to the audit log.

### Campaigns

**+ New campaign** makes a campaign's record: its name, its tier, its attack
vector and, if there is one, the number of its GoPhish campaign. The record
sends nothing. Once it has a GoPhish number, that campaign's events count for it
(`docs/GoPhish_Integration.md`, section 4).

After that the page changes a campaign's status, **Edit** changes its tier and
its attack vector, and **Delete** removes it with its events. Its name and its
GoPhish number stay as they are: the console has no control to change them. A
service token cannot change a campaign either, except that one with the scope
`campaigns:link` can give it another GoPhish number
(`docs/GoPhish_Integration.md`, section 4).

A campaign that **Sync now** brings in gets Tier 2 and `credential_harvest`. If
that is wrong, correct it with **Edit**; the next sync keeps what you chose. A
new tier can change the scores of the campaign's people at the next Recompute,
or at the nightly one. A new vector changes no score. The audit log keeps the old
and the new value of both. A local run is listed here too, but its status moves
only on the Simulations page, and it has no **Edit**: its email was written for
its tier and vector.

**Sent** is how many people were sent the campaign, a figure apart from its
events. "-" means that no send was ever recorded for it: it was imported, it is
sample data, or GoPhish sent it before December 2026, when sends began to be
recorded, and no sync has read it since.

### Employees

**+ Add employee** adds one person, and **Import CSV** adds and updates many. In
a person's row:

- **Mark departed** keeps their history but takes them out of the scores, the
  dashboards and the targets. **Reactivate** brings them back; press Recompute
  to score them again.
- **Remove** deletes them with all their events. A GoPhish sync does not bring
  them back. (Somebody who was removed under a version from before 23 December
  2026 can come back once; remove them again.) If it was a mistake, add them again, with the address the campaigns
  were sent to; the next sync then brings what GoPhish has of that address. For
  the same reason a new colleague who gets a removed person's address gets that
  person's GoPhish results at the next sync. Delete the old campaigns in GoPhish
  before you add the colleague. The same happens when a colleague already has an
  address that the removed person had earlier. Then use **Mark departed** instead
  of Remove, or delete the old campaigns in GoPhish first.

The page has no form for changing a person's details, and a service token cannot
change them either. Import them again with the new ones, or let the directory
sync bring them. Never import a changed email address: the import knows a person
by the address alone, so a new one makes a second person with no history. The
directory sync changes the address of somebody it has brought in before and
keeps their history.

### The roster file

The file is a CSV. Its first row holds the column names:

| Column | Needed | What it holds |
|---|---|---|
| `full_name` | yes | |
| `email` | yes | The person is found by it: a known address is updated, a new one makes a new person |
| `department` | yes | |
| `job_title` | yes | |
| `manager_email` | no | The address of the person's manager. A Tier 3 campaign needs one |
| `seniority_level` | no | Staff, Manager, Director or Exec |

`backend/data/sample_roster.csv` is an example. For somebody already on the
list, an empty seniority keeps the one on record, but an empty manager's address
clears it, and so does a file without that column.

A column the import does not know is left out. One named exactly like a
credential refuses the whole file: `password`, `passwd`, `pwd`, `pass`, `pin`,
`otp`, `mfa_code`, `secret`, `token`, `credential`, `credentials`, `card` or
`cvv`. `user_password` is not such a name: it is only left out.

A file may be 10 MB (`MAX_UPLOAD_MB`) and hold at most 50,000 rows. Rows that
cannot be imported are left out: the message names the first three and how many
more there are, and the line under it opens to the first 50. When there are more
than 1,000 of them, the whole file is refused.

Two more things refuse the whole file, and the refusal names the row:

- A NUL character (0x00). It cannot be seen on screen; a file saved as UTF-16
  has one after every letter. When row 1, the column names, holds one, the
  refusal asks for the file to be saved as CSV UTF-8.
- A row that cannot be read as CSV: a cell of more than 131,072 characters,
  often a quotation mark that is never closed, or a line that ends in a carriage
  return without a line feed. The events' import (`/events/csv`) refuses such a
  file too.

Nothing is imported from a file that is refused whole. Rows whose cells are all
empty, which a spreadsheet often saves below its list, are passed over and
counted nowhere.

### Users

This tab, for administrators, holds the accounts of the console. An organisation
administrator invites, changes and removes operators and department viewers.
Organisation administrators are the super administrator's to manage.

| You want to | Do this |
|---|---|
| Give somebody an account | **+ Invite user**, then the address, the role and, for a department viewer, the department; the code your app shows under **Code from your own authenticator app**; **Send invitation** |
| Send the invitation again | **Resend invitation** |
| Change a role or a department | **Edit**. A higher role needs the code your app shows under **Code from your own authenticator app**; a lower one or a department needs none. A new role ends the person's sign-ins |
| Help with a forgotten password | **Send reset link** |
| Help with a lost phone | **Reset two-step sign-in** ([below](#somebody-lost-the-phone-and-the-recovery-codes)) |
| Take the account away | **Remove** |

Nobody is given a password: a new account gets an invitation by e-mail, and a
reset a link by e-mail, with which the person chooses their own. An invitation
works for 72 hours and a reset link for 1 hour. Until the reset link is used,
the current password keeps working (an account set aside by "This wasn't me" has
none).

Whoever forgot the password can also press **Forgot password?** on the sign-in
page. The answer there is the same for every address. A link goes only to an
account that is in use and whose address was once confirmed, at most three times
an hour. Somebody who has not used the invitation yet needs **Resend
invitation**.

A new invitation and a higher role ask for your own code, so that nobody can
give themselves an account, or raise one they have, from a console you left
open. From the lowest up, the roles are department viewer, operator and
organisation administrator. A wrong code counts on your account, and nothing is
sent or changed. Sending an invitation again and sending a reset link ask for no
code: both go to the address the account already has.

A new password has 12 to 128 characters. It is refused when it holds the
person's name or address, the organisation's or the product's name, a simple
pattern (`aaaa`, `1234`, `qwert`, the same chunk over and over) or fewer than
five different characters. It is also refused when it is on the list of leaked
passwords that comes with the product, or when the service Have I Been Pwned
knows it. That service (`api.pwnedpasswords.com`) is sent the first five
characters of the password's SHA-1, never the password.
`PASSWORD_BREACH_CHECK=local` asks only the list; the portal has a setting of
its own, `PORTAL_PASSWORD_BREACH_CHECK`.

### Integration

This tab connects the organisation to its directory (Entra ID or on-prem Active
Directory), to GoPhish (its sync, its campaign control and its webhook), to the
landing-page beacon and to the training portal, whose service token is made
here. Administrators also make service tokens for scripts here. In the console
only administrators change a connection, make a new secret, import from the
directory or press **Sync now**. `docs/INTEGRATIONS_GUIDE.md` has the steps.

- A service token for scripts, and a new webhook secret, beacon token or portal
  service token (**Generate**, later **Rotate**), take the code your
  authenticator app shows now. The form for a token has a field for it, and a new
  secret opens a dialog with one: **Code from your own authenticator app**. When
  the code is wrong, nothing is made and the old secret goes on working.
- A saved GoPhish API key belongs to the address it was saved for, and so does
  the directory's bind password. When you save another scheme, host or port and
  type no new secret, the saved one is dropped and the page asks for it again.
  The old secret is never sent to the new address.
- When GoPhish does not confirm a launch, the page says that the campaign may
  have gone out. Do not launch it again before an administrator's Sync now shows
  whether it did, or everybody could get the email twice.
- A linked campaign's age counts from the day GoPhish launched it, and every
  Sync now corrects older records to that day. A campaign with results from more
  than a day before that launch keeps its own date (`docs/GoPhish_Integration.md`,
  section 4).

### Settings

This tab has the scoring model ([Score
calibration](#score-calibration-hrs-aggregation)), which an operator can read
and an administrator can change, and for administrators the organisation's
sign-in countries ([Trusted countries](#trusted-countries)).

### If a page cannot be shown

When the console hits an error while drawing a page, it shows "This page could
not be shown" with a **Reload** button instead of a blank page. Reloading goes
on from there; anything typed and not yet saved has to be typed again. The error
itself goes to the browser's console (its developer tools): what failed and
where, never what the page held.

### Roles at a glance

| Capability | super_admin | org_admin | operator | dept_viewer |
|---|:---:|:---:|:---:|:---:|
| View dashboards | Yes | Yes | Yes | Yes (own dept) |
| Export CSV | Yes | Yes | Yes | Yes (own dept) |
| Recompute, send events to the API | Yes | Yes | Yes | - |
| Manage campaigns and the roster, delete them too | Yes | Yes | Yes | - |
| Local runs (Simulations), in an organisation the super administrator allowed | Yes | Yes | Yes | - |
| Launch a GoPhish campaign | Yes | Yes | Yes | - |
| Change connections, secrets, the scoring model and the sign-in countries | Yes | Yes | - | - |
| Manage operators and department viewers | Yes | Yes | - | - |
| "To review" | Yes | Yes | - | - |
| Manage organisation administrators and organisations | Yes | - | - | - |
| AI provider (the Claude key, the model, the caps) | Yes | - | - | - |

The super administrator belongs to no organisation and opens one to work in it.
There is one for the whole install.

### What a department viewer sees

A department viewer's dashboards are their department's: its people, their
scores, and only the campaigns that reached them. The Overview's line reads
"Risk across the department at a glance". A campaign reached them when one of
the department's people was targeted in it or has an event recorded. An event
can come without a target, when it was sent through the events API or imported
from a CSV (`POST /api/v1/tenants/{tid}/events`, `/events/csv`).

The Overview's count of campaigns is the same; when no campaign has reached the
department yet, its campaigns panel says so. A local run reaches them when it is
sent; until then it is in none of their lists.

### Campaign alerts

The bell in the top bar lists the newest campaigns where somebody submitted
credentials (up to six) and counts the submissions that are new to you.

What you were shown is kept on the server for your account, not in the browser.
So opening the alerts in one browser marks them seen in every other browser
after its next read: the Overview opened again, a reload or, where you may, a
Recompute. Another account at the same browser has its own count. When marking
them fails, they stay new, and their next opening marks them again; the alerts
say so while they are open. A failure answered after they were closed is not
said.

When an account's role changes to or from department viewer, or a department
viewer's department changes, every submission counts as new again.

### The console's addresses

Each page of the console has an address of its own (`#/overview`, `#/people`,
`#/trends`, `#/manage` and the rest) to bookmark, to share, or to open in a new
tab with Ctrl, Cmd or the middle button. The address keeps what the page shows:
People's department, band and role filters and its sort, the Trends range, the
Manage tab, the id of the person whose score is worked out on "How this score is
calculated" and, for a super administrator, the id of the organisation open. It
never holds a name, an email or People's search text.

People keeps its filters and its sort for each organisation, in that browser, and
opens with them the next time; "Saved view" then stands beside them. An address
that names a filter or a sort comes first. The search text is never kept. **Clear
filters** empties the filters and the search and leaves the sort. A sign-out
deletes every saved view in that browser.

An address opens after the sign-in. But where the server ended a sign-in, after
inactivity for example, and another account signs in at that tab, that account
starts on the Overview, with nothing of the address. What the account may not
see is not opened: a page the role may not open becomes the Overview, the
console says that an organisation is not on your list, and a filter these people
do not have is left out.

Back and Forward go through the pages opened. A changed filter, range or tab
replaces the entry; it adds none. A page opened while another account was signed
in at that tab is never opened again: Back or Forward onto it leaves the page on
show and puts its address back.

While a dialog is open (a person's details, the search, a question the console
asks), Back, Forward and an address typed in change nothing: the address is put
back, and the dialog stays as it is. Close it first.

### The Overview's dates

The Overview's tiles, risk bands and department heatmap come from the scores
saved at the last recompute: a press on **Recompute**, the portal's write of a
new hire's floor, or the nightly one below. Each says when the events behind
those scores were read. "Scores as of ..." is the moment that recompute began to
read them.

The trend is worked out from the events whenever the page is read ("Trend as of
today"), so the two can differ until the next recompute. Each of its points is the
score of that day: it counts only the events up to then, by today's scoring model,
and only the people who are active today. When the saved scores
are more than three days old, a note at the top suggests a Recompute or, to a
department viewer, asking an administrator.

### The nightly recompute

Once a night the backend recomputes every organisation's scores by itself, as
Recompute does, at 02:00 by the server's own clock (`NIGHTLY_RECOMPUTE_AT` in
`backend/.env`, HH:MM on a 24-hour clock). A Docker container's clock is UTC
unless it is given another zone. When the server was off at that time, the
recompute comes with the upkeep job's second run, about 5 minutes after the
start, not at the start itself. So, while the server runs, the saved scores are
a day old at most, unless a recompute fails.

Each organisation is recomputed on its own and leaves a `nightly_recompute` line
in its audit log: how many people and campaign scores there were, and how long
the scoring took. When a Recompute or the portal's floor write had read the
events after it and saved its scores first, the line says that it left those as
they were. An organisation whose recompute fails is tried again an hour later.
The others are not held up, and the server log says why it failed.

On SQLite an organisation's new scores are written under the database's write
lock: about 15 s for 12,000 people when it was measured (on Postgres the time is
not measured). Reading goes on meanwhile. Some writes wait at most 5 s for the
lock and are then refused with "The server is busy - try again in a moment." (a
503 with Retry-After 5 s). These are a sign-in to the console, a portal
administrator's sign-in through PhishAwareness, a sign-out, a change of two-step
sign-in, the Security page's actions, those of the "To review" list, a save of
the sign-in countries setting and a few more. Nothing is changed then, and a try
after the write goes through. Other writes wait up to 30 s. So choose a quiet
hour.

`NIGHTLY_RECOMPUTE=0` turns it off, for example where a scheduled task already
calls Recompute.

### When two recomputes overlap

A Recompute can overlap with the nightly one, or with the portal while it writes
a new hire's floor. The scores of the one that read the events later are kept,
whichever of the two finishes first. The other leaves them as they are and saves
nothing of its own.

Saved scores stamped later than the server's present, because its clock was
moved forward and back, count as older: they are replaced as usual, and the
server log says so.

## Two-step sign-in

Every console account signs in with its password and a 6-digit code from an
authenticator app. Any app that does time-based codes will do: Google
Authenticator, Microsoft Authenticator, Aegis, a password manager. There is no
account without it, and no setting to turn it off.

### The first sign-in

After the password, an account that has no authenticator yet is taken through
setting one up. You have 30 minutes for it.

1. Scan the QR code with the app, or type the key shown under it.
2. Type the code the app shows and press **Finish setting up**.
3. Save the ten recovery codes that the console then lists, with **Copy** or
   **Download as a text file**. They are shown once. Keep them away from the
   phone.

Each recovery code signs you in a single time when the app is not at hand.

### Every sign-in after that

After the password you have 5 minutes for the app's current code. **Use a
recovery code** at that step takes one of the saved codes instead. Each code
works once: if you are asked again within the same half minute, wait for the
next one.

Five wrong codes end that sign-in; start again with the password. Ten wrong
codes within 15 minutes, or thirty within a day, pause code checks for the
account: 15 minutes the first time, and longer each time it happens again within
a day (1 hour, 4 hours, then 24 hours). The console says until when. The
portal's administrator sign-in gives the same answer whether the address, the
password or the code is wrong, and a paused account gets it too: it reads
"incorrect email, password or code" until the pause ends.

A pause does not touch sign-ins that are already running, and it always ends by
itself. An administrator's reset of the person's two-step sign-in ends it at
once. Sign-ins that used up their tries, pauses, and codes refused where a
change asks for your own code are written to the audit log.

### Your own two-step sign-in

It is on the page **Account**, in the side menu.

| You want to | Do this | You need |
|---|---|---|
| See how many recovery codes are left | Open **Account** | Nothing more |
| Get ten new recovery codes (the old ones stop working) | **Make new recovery codes** | The app's current code |
| Move to a new phone or another app | **Change authenticator app**, scan the new QR code, type the new app's code | The old app's code, or a recovery code if the old phone is gone |

Changing the app ends the account's other sign-ins and replaces the recovery
codes. The new app's QR code works for half an hour and for five wrong codes.
After that, or after **Cancel**, delete the half-added entry in the app and
start the change again. Every such change, and every sign-in made with a
recovery code, is written to the audit log and emailed to the account.

### Somebody lost the phone and the recovery codes

| Who is locked out | Who resets |
|---|---|
| Operator, department viewer | An organisation administrator (or the super administrator) |
| Organisation administrator | The super administrator |
| Super administrator | Whoever runs the server, there: `python -m app.admin_recovery --reset-two-step`, from `backend/` with its own Python (add `--email ADDRESS` when there are several) |

An administrator does it in the console:

1. Open **Manage**, then **Users**. The "Two-step sign-in" column shows who has
   it set up.
2. Press **Reset two-step sign-in** in the person's row.
3. Type a code from your own authenticator app and confirm. It proves that it is
   you, now, and not a console left open. A wrong code is counted on your
   account like any other; it never signs you out.

The reset removes the person's authenticator and recovery codes and signs them
out everywhere. It is written to the audit log and emailed to them, and at their
next sign-in they set two-step sign-in up again. Nobody resets their own. A
password reset does not touch two-step sign-in, so whoever controls the mailbox
still needs the phone.

A super administrator who has lost the mailbox instead is replaced from the
server. `python -m app.admin_recovery`, run from `backend/` with its own Python,
prints a recovery code that works for 1 hour. Enter it on the console's setup
screen, with the new administrator's address, and open the emailed link within
that same hour: the link ends with the code, also when its email came late in the
hour. When that account is set up, the earlier super administrator is disabled.
`--cancel` ends a recovery that was started.

### The portal

The portal's administrator sign-in asks for the same code beside the password;
set two-step sign-in up in the console first. Portal employees have two-step
sign-in of their own in the portal (`docs/PORTAL_GUIDE.md`, "Two-step sign-in
for employees").

## Sign-in alerts, the Security page and "To review"

PhishAwareness watches every sign-in and every signed-in request, and tells the
account's owner what it noticed, by email and on their Security page. Every
email, notice and sign-out screen that sends someone there says where it is: "In
the console, open Account in the side menu (on a phone: Menu, then Account).
Security is on that page."

A network, here, is the first part of an address: its /24, or its /48 for IPv6.

### What the owner is emailed about

At once:

- a sign-in from a new device, at most once a day for each browser;
- a sign-in from a new network, one that none of the account's sign-ins used in
  90 days, at most once a day;
- a device cookie that was copied to another browser;
- a sign-in that got the password right and then used up its tries, at most once
  an hour;
- every pause of the account's code checks;
- a session used from another browser, which ends it;
- 5 wrong codes from a new network, which end the session.

Later: a sign-in that stopped after the right password, because no code came or
the set-up was not finished. The email goes 15 minutes after that sign-in's time
ran out (5 minutes for a code, 30 for a set-up), unless a completed sign-in
followed. A wrong code at the portal's administrator sign-in, an account turned
away there after its right password, and a code asked for on a new network that
nobody typed are told after 15 minutes. There is one such email an hour at most.
It lists up to 10 and then says how many more.

If a sign-in was yours, there is nothing to do.

Three kinds of email hold a link: the first set-up, an invitation and a password
reset (in the portal an activation, the confirmation of an address and a reset).
Each holds one, to the address in `CONSOLE_URL` or `PORTAL_URL`. An alert, a
summary or any other notice holds none. If you get one with a link, it did not
come from PhishAwareness: open the console by its own address.

### The code to go on

A signed-in console is paused when it is used from a network that this sign-in
has not used and that none of the account's sign-ins used in 90 days. It asks
for the code of the authenticator app ("Type your code to go on") and then goes
on where it was. The exception is a change that asked for your code itself, such
as new recovery codes, another app or a reset of somebody's two-step sign-in.
The code for the network has used that code's time, so the change is not sent
and waits for the next code.

The console sends only a whole code: six digits, with or without spaces between
them. Anything else is not sent, so it costs no try, and the field says "Type
the 6 digits your authenticator app shows now." One code serves every tab of the
console in that browser: a tab still asking goes on by itself once you come back
to it. Moving to a new network (another office, mobile data, a VPN) asks again
each time. Five wrong codes from one network end the sign-in.

Without the phone, sign out and sign in again with a recovery code. Ending a
sign-in, forgetting a device and "This wasn't me" wait for the code there too.
With neither the phone nor a recovery code, ask an administrator to reset your
two-step sign-in, which signs you out everywhere.

The portal's administrator pages ask the same way, and PhishAwareness checks the
code.

### The Security page

Every role has it: **Account**, in the side menu. It shows the last 90 days:

- "Signed in now": where the account is signed in, with **End** for another
  sign-in;
- "Waiting for a code": sign-ins where somebody typed the password and no code
  yet, each with **End**;
- "Devices", each with **Forget**. It asks first and names the device. The
  device's next sign-in counts as new; a sign-in running on it is not ended;
- "Sign-ins", and why each ended;
- "What was noticed". A sign-in that can still get its code reads "the sign-in
  is waiting for its code", and once it cannot, "then the sign-in stopped";
- "Wrong passwords", counted per minute.

### "This wasn't me"

**This wasn't me**, on the Security page, takes every way into the account away
at once:

- every sign-in of the account ends, this one too;
- the password stops working, and a link to choose a new one goes to the
  account's address. It works for 1 hour;
- the unused recovery codes are cancelled and every device is forgotten;
- the networks of the sign-ins before it count as new again, so a sign-in used
  from one asks for the code. That holds in the portal's administrator pages
  too: PhishAwareness tells the portal when it was said.

The organisation's other administrators are told by email. If the link cannot be
sent, the signed-out screen says so and offers "Forgot password?", which sends
another, and the account goes on the administrators' "To review" list.

The authenticator app keeps working. Replace it on the Account page if somebody
may know its key. Without the app, an administrator resets two-step sign-in.

What the account did before is not taken back: accounts it invited, service
tokens and, for a super administrator, organisations, then roles it changed and
new secrets. The emails to the owner and to the administrators list in this
order what its sign-ins of the last 7 days made and that is still there, ten at
most and then how many more. Look at each of them, under Manage in Users and
Integration, and remove what the owner did not make.

### The portal's administrator sign-ins

A portal administrator's sign-ins to the portal are listed on the same Security
page. When one of them ends there (End, This wasn't me, the account removed or
its role changed), it can change nothing on the portal from that moment, because
the portal asks PhishAwareness before every change. Its administrator pages
still show what they read for up to a minute, until the portal's next check.

There are two exceptions. While PhishAwareness does not answer, the portal
cannot ask: a change still goes on for up to 5 minutes after PhishAwareness last
answered, and after that it is refused until PhishAwareness answers again. And
for 15 seconds after a check that got no answer, a change does not ask again,
even if PhishAwareness is answering by then.

### The "To review" list

**To review**, in the side menu of organisation administrators and the super
administrator, lists what the sign-in watch noticed about the accounts you look
after:

- the high-risk events, marked **High risk**: a copied device cookie, a pause of
  the code checks, another browser, wrong codes from a new network and "This
  wasn't me". With trusted countries (next section) also a sign-in or a
  signed-in account from outside them;
- sign-ins that stopped after the right password or used up their tries;
- heavy guessing, which is 20 wrong passwords within an hour;
- a "This wasn't me" whose link could not be sent.

Look into each entry and ask the person whether it was them. Then press **Mark
reviewed**, with a note if you like. The other administrators see the note, and
the review is on the record. The **Reviewed** list keeps who reviewed what,
when, and the note.

An organisation administrator sees their organisation's accounts but not their
own. The super administrator sees the organisation administrators' own, and
every account of an organisation with no other active administrator. Once a day,
when something new waits, the administrators get one summary email. It has no
links: open the console.

### The upkeep job

This job runs in the backend's own thread every 5 minutes. In this order it

1. writes the wrong-password counts;
2. sends the delayed emails;
3. once a day, deletes what is old (the table below);
4. reads the country data's saved table again when another writer changed it
   and, once a day, refreshes it: with the download on, the registries' file is
   fetched when it changed, in a thread of its own so that the other steps do
   not wait;
5. once a day, sends the administrators' summary;
6. once a night, recomputes every organisation's scores (["The nightly
   recompute"](#the-nightly-recompute));
7. on SQLite, empties the `-wal` file into the database.

| What is deleted, 500 rows at a time | After |
|---|---|
| Sign-in events, devices, ended sessions with their networks, and used, revoked or expired account links | 90 days |
| Allowances ("Allow until") that ran out or were removed | 90 days |
| The lookup service's remembered answers | 7 days |
| The day counts of the lookup service and of Claude | 90 days |

It never deletes the audit log, the two-step tables or an account, and an entry
stays while an allowance is active on it.

The seventh step (`PRAGMA wal_checkpoint(TRUNCATE)`) waits at most 100 ms for
the database and then holds the write lock while it copies the `-wal` into the
file: 15-16 ms at about 4 MB and 156-188 ms at about 34 MB when it was measured.
A database viewer holding an old snapshot only moves it to the next run. A
`-wal` that no run could empty for a day is a warning once a day.

`UPKEEP` turns the job off (`0`, `false`, `no`, `off`; another value is taken as
on, and the log says so when the job starts). That is only for the tests:
without it nothing above happens. Several processes may run it, since each email
is claimed once.

A step that fails does not stop the others. When the database is busy (SQLite's
SQLITE_BUSY or SQLITE_LOCKED, Postgres's SQLSTATE class 40 or 55P03), the step
waits for the next run, with a warning each time. Another database error (a
read-only database, a full disk, a broken constraint) is logged as an error
about once a day, by the database's own name for it, such as `SQLITE_READONLY`,
`DiskFull 53100` or `ReadOnlySqlTransaction 25006`, and without the SQL. Any
other failure, also a driver error the database did not name, is logged with its
traceback about once a day.

### The device cookie, the client's address and the mail

- The device cookie `pa_device` (`__Host-pa_device` in production) lives a year
  and stays at sign-out. Clearing it makes the next sign-in a new device, with
  one email.
- The client's address decides what a new network is. Behind a reverse proxy set
  `FORWARDED_ALLOW_IPS` to the proxy's address, or every request comes from the
  proxy's network. `run_api.bat` takes it from `backend/.env`; a start command
  of your own needs `--env-file .env` as well (`SECURITY.md`, section 6). A
  request with no usable address goes on as from a known network, since there is
  nothing to compare, and the log says so once. In development, `127.0.0.1` and
  `::1` are different networks, and the browser's device emulation is a
  different browser.
- Mail must work: the alerts, the link of "This wasn't me" and the summary are
  emails (in development they go to the dev outbox). A delayed email that the
  mail server refuses is tried again as long after as it has waited, 5 minutes
  at first and at most an hour. Once its sign-in is a day old it is given up
  with a line in the log; it stays on "To review" where its kind is listed. The
  entries of a refused summary go into the next day's, unless another
  administrator got them. The log names the sign-in events that wait.

## Trusted countries

An organisation can say from which countries its people sign in: to the console,
to the portal's administrator pages and to the portal.

### The setting

It is under **Manage**, **Settings**, "Sign-in countries", for the
organisation's administrators and the super administrator. Operators and
department viewers do not see it.

| Choice | What a sign-in from outside the trusted countries does |
|---|---|
| **Off** (the default) | Nothing: sign-ins are not checked by country |
| **Alert** | It goes on. The person and the administrators are emailed, each at most once a day per person and country, and it is listed on "To review" |
| **Block** | It is stopped, and so is a request of a running sign-in from outside. The person and the administrators are emailed, each at most once an hour per person and country. An administrator can allow it on "To review" |

With Alert or Block you also choose:

- the trusted countries, 1 to 30, by name or code;
- your organisation's time zone, an IANA name such as Europe/Paris, from the
  page's list. The organisation's days end at midnight there, for a device
  trusted for the day and for "Allow until";
- **Also check with IPinfo Lite**, a second source (below), when this server has
  a lookup service set up.

Saving needs your own code from your authenticator app, so a session left open
cannot change it. The change is on the audit log, the other administrators are
emailed, and the portal follows it within 5 minutes. A save that changes
nothing, because another administrator saved the same meanwhile for example,
tells nobody, and the page says "Nothing was changed".

The page refuses, in words, what would check nothing or lock you out:

- Alert or Block when the server has no country data, or when it sees no address
  for you;
- the tick for IPinfo Lite when this server has no lookup service;
- Alert or Block when your own network is outside the countries you are saving,
  by the registry files or, with the tick, by IPinfo Lite. That second refusal
  names the country IPinfo places you in. This check is not made for the super
  administrator, who belongs to no organisation and is never checked at a
  sign-in either.

The page also shows

- "Your address now", the country this server places you in. Check it before you
  choose Block;
- the country data's date, in red when there is no data;
- the lookup service's last answer and how often it could not be asked
  yesterday. While this server's switch is off it says only that the service is
  set up, with its last answer, because no sign-in asks it then;
- when the portal last read the setting, or that it has not read it since the
  last change, if the organisation has a portal token. The portal reads it every
  5 minutes; when it does not, its own log says why.

### What Block does

The sign-in is stopped after the right password and code, so the code is used.
The person is told "This sign-in is from outside the countries your organisation
trusts. An administrator must approve it. ...", never which countries are
trusted. When the code they typed was a recovery code, the page adds "The
recovery code you typed is used up and will not work again.", and an email tells
them too.

A running console or portal stays signed in. It says that it is outside until a
request from a trusted network goes through. It goes by the order its requests
were sent, so a late answer to an earlier one changes nothing.

### Where an address is

The network of the address is looked up in the internet registries' daily file,
which holds the country a block was registered to. That is not always where it
is used: clouds, VPNs and roaming phones differ. A private network counts as
inside; an address the file does not place counts as outside. With no country
data the check is skipped and locks nobody out. A saved Alert or Block then
checks nothing until data comes, and the setting page and the daily summary say
so.

### A device trusted for the day

With Alert or Block, a device that completes a sign-in (or types the code to go
on) on a network inside the trusted countries is not asked for the code again on
other networks inside them until the organisation's midnight. A new network
outside them still asks for it, and with Off every new network does. The
portal's administrators get no such day, because their devices are
PhishAwareness's.

### "Allow until"

Another administrator, never the person, can let somebody through Block for some
days.

1. On **To review**, press **Allow until** on the entry, in any of its lists.
   The entry reads "Stopped: a sign-in from outside the trusted countries", "A
   signed-in account was refused on a network outside the trusted countries" for
   a running session, or "Let in by the registry files, then refused - ..." when
   the lookup service's answer came after the files had let it through.
2. Choose where from. **These countries only** are the ones that were outside at
   that sign-in, and they are preselected. **Chosen countries** are 1 to 30, by
   name or code. **All countries** switches Block off for that person until
   then, so it needs your own code.
3. Choose the last day: a week on unless you change it, at most 30 days, by the
   organisation's days.
4. Add a note if you like and press **Allow**. The entry is marked reviewed and
   the person is emailed.

An allowance wider than the entry is emailed to the other administrators and the
super administrator. When the account is not on the super administrator's own
lists, that email says who can remove the allowance: the organisation's
administrators. All of it is on the record.

The entry shows its active allowances, each with **Remove**. It asks first, and
the person is told. The **Allowed** list holds every entry an allowance is
active on. The portal's Activity page does the same for its employees
(`docs/PORTAL_GUIDE.md`, section 9c).

With the lookup service ticked, listed countries hold only for what both sources
say. When the service places the network outside the trusted countries, in a
country the allowance does not list, Block refuses the person there: at the
sign-in or, in the console, from their next request when its answer comes after
the sign-in. The portal's administrator pages do not follow such a later answer.
It judges that person's next sign-in from that network within a day
(`SECURITY.md`, section 5, "Trusted countries", point 12).

### The second source: IPinfo Lite

The registries' file alone is a complete check. An operator of the server may
add IPinfo Lite as a second opinion. It needs a free IPinfo account,
`COUNTRY_LOOKUP=ipinfo` and the account's token in `COUNTRY_LOOKUP_KEY`. At most
`COUNTRY_LOOKUP_DAILY_MAX` questions go out a day (10,000 unless set), and one
account causes at most 50 new ones a day, counted in each process. The portal
has settings of its own: `PORTAL_COUNTRY_LOOKUP`, `PORTAL_COUNTRY_LOOKUP_KEY`
and `PORTAL_COUNTRY_LOOKUP_DAILY_MAX`. Then an organisation may tick **Also
check with IPinfo Lite**.

What is sent is the first address of a new network (its /24 or /48), never the
person's own address, a name or an account. It goes to IPinfo
(`https://api.ipinfo.io/lite/`), a US company, at most once a day per network
and only for an organisation that ticked it:

- when a sign-in or a request comes from a network the file places inside, and
  under Block also at a right password from outside;
- when you save the setting with the tick, about your own network.

An answer is used for a day and deleted after 7 days. IPinfo also sees this
server's address. Its terms are at `https://ipinfo.io/terms-of-service`, its
data-processing agreement at `https://ipinfo.io/data-processing-agreement` and
its privacy policy at `https://ipinfo.io/privacy-policy`.

A sign-in is outside when either the file or IPinfo says so: IPinfo can add a
stop, never remove one. At a sign-in Block waits for its answer 2 seconds at
most; when it does not answer, the file decides.

IPinfo's data is under CC BY-SA 4.0 and must be credited wherever an answer is
shown: "IP address data is powered by IPinfo", linked to `https://ipinfo.io`.
The setting page and the portal's Settings card, both review lists and both
Security pages show it. An email that names one of its answers carries it as
plain text ("Credit: ..." after the "From"), because these emails carry no
links.

Before you turn it on, check your own data-protection duties: these addresses
are personal data, processed in the United States. To stop it, untick it for one
organisation, or unset `COUNTRY_LOOKUP` or its key for the whole server (a
portal with its own service: `PORTAL_COUNTRY_LOOKUP` or its key).

### Running it

The country data. Once a day the upkeep job fetches the registries' combined
file (`https://ftp.ripe.net/pub/stats/ripencc/nro-stats/latest/`, about 55 MB)
over HTTPS when its SHA-256 says it changed, and checks it. It keeps the table
in `COUNTRY_DATA_DIR` (`backend/country_data` unless set; the portal's
`PORTAL_COUNTRY_DATA_DIR` may be the same folder), which belongs on persistent
storage. The last good copy stays in use when a download fails or a file looks
wrong; when it is older than 7 days, the setting page says so. Without internet,
set `COUNTRY_DOWNLOAD=0` (the portal: `PORTAL_COUNTRY_DOWNLOAD=0`) and import
the combined file or the five registries' files yourself, from `backend/` with
its own Python: `.venv\Scripts\python.exe -m app.countries import <file or
folder>`. A portal with a data folder of its own needs the same from `portal/`
(`docs/PORTAL_GUIDE.md`, section 9c). Both apps need outbound HTTPS to
`ftp.ripe.net` and, with a lookup service, to `api.ipinfo.io`.

The switches. `SIGN_IN_COUNTRIES=off` (backend) and
`PORTAL_SIGN_IN_COUNTRIES=off` (portal) make every organisation behave as Off on
that install. They are the emergency switch when a setting locks people out.
Each belongs to its own app: to stop the checks at the portal too, set both. A
switch takes on or off (or 1, true, yes, 0, false, no); any other value is taken
as on, and the start's log and the setting page say so. `DEV_LOOPBACK_COUNTRY`
(the portal: `PORTAL_DEV_LOOPBACK_COUNTRY`) gives a loopback address a country,
to try the check on one machine. It belongs to development: any `ENV` but a development one
refuses it.

The client's address. It decides the country, so set `FORWARDED_ALLOW_IPS` to
the proxy's address behind a reverse proxy, and never to `*`. With `*` any
client can choose its own address with an X-Forwarded-For header (a private one
counts as inside), and Block checks nothing. `SECURITY.md`, section 6, says
where to set it.

The daily summary. While a check is on, it says when there is no country data,
when the lookup service is ticked but this server has none set up
(`COUNTRY_LOOKUP` or its key unset), and how often the lookup service could not
be asked yesterday. That counts once for each sign-in it could not be asked
about, and once a day for each signed-in session's network, however many of that
network's questions went unanswered; a save of the setting never counts. For an
organisation with a portal token it also says when the portal has not read the
setting for an hour. It does so whatever this server's switch says, because the
portal follows the setting as saved. The hour counts from this server's own
start too, since a portal cannot read while PhishAwareness is down, so the first
summary after a start (about 5 minutes after it) never says it.

## AI provider: Claude for the local runs

Claude, Anthropic's model, can draft the emails of the local runs (next
section). The super administrator sets it up on the **AI provider** page.
Nothing is sent to Anthropic until a key is saved there and somebody presses
Test, Sample draft or, in a run, Draft with Claude.

Before you save a key, read `SECURITY.md`, section 5 ("Claude and the local
runs"): it says what Anthropic receives and how long it keeps it. Check your own
data-protection duties and read Anthropic's usage policy
(`https://www.anthropic.com/legal/aup`).

### Setting it up

1. In the Claude Console, create an API key. Setting a monthly spend limit there
   as well is a good idea.
2. Paste it into **Claude API key**. It starts with `sk-ant-api` and two digits,
   or with `sk-ant-usr-`; any other kind of key is refused. The field shows
   dots, but it is a text field: Edge and Brave did not offer to save the key
   when we tried them on 22 December 2026. A screen reader reads aloud what you
   type there, and it can be copied until it is saved.
3. Tick the organisations that may use Claude. None is ticked at first.
4. Type the code your authenticator app shows and press **Save**. A new key and
   a change of the ticked organisations need that code; the model and the caps
   do not.
5. Press **Test**. It sends one tiny request with the saved key and model, and
   says how long the answer took or why it failed. **Sample draft** writes one
   email for a made-up organisation, as a run's draft is written, and shows its
   cost.

### The key

It is stored encrypted and is never shown again: the page says only that it is
set, when and by whom. To replace it, paste a new one and save. **Remove the
key** asks for your code and for a confirmation. There is one key for the whole
install; a key for each organisation is future work.

Every copy of the database holds the Claude key as it was when the copy was
made, encrypted with this install's `ENCRYPTION_KEY`: a backup, the copy a
migration keeps, the demo's kept copy. Keep them as safe as `backend/.env`.
Removing the key does not reach those copies. To make it useless, revoke it in
the Claude Console.

### The model

It is Claude Sonnet 5.5 on a new install. Claude Sonnet 5.6, Claude Opus 5.5 and
Claude Opus 5.6 can be chosen instead. When the chosen model declines a draft,
Anthropic may have another Claude model write it; the draft says which one did.

An Anthropic account with zero data retention may be refused Claude Opus 5.6.
Anthropic keeps this model's data for 30 days, with exceptions it names (its
privacy centre, article 15425996, read on 22 December 2026). An ordinary account
is not affected.

### The caps

They bound the use and the spend. Each Test and each sample draft counts as a
draft. The day is the UTC day: the counts start again at midnight UTC.

| Cap | You may set |
|---|---|
| **People in a run** | 1 to 10 (10 on a new install); never more than 10 |
| **Drafts a day** | 1 to 200 (50) |
| **Dollars a day** | $2.00 to $20.00 ($5.00) |

The dollars are an estimate made from the answer's token counts; the Claude
Console shows what is really billed. Before each call the server sets aside the
most it could cost (about one dollar for a draft, and more when the events'
texts are long), so a draft can be refused while the day's spend is still below
the cap.

### What stops the calls

- Three failures in a row stop every call for five minutes.
- `AI_DRAFTS=off` (or `0`, `false`, `no`) in `backend/.env`, or for Docker in
  the `.env` beside `docker-compose.yml`, stops every call from the next start
  until it is taken out. Any other value is taken as off too, unless it is `on`,
  `1`, `true` or `yes`.
- `ANTHROPIC_CUSTOM_HEADERS` in the server's environment stops every call,
  because it would add headers to each request. Unset it and start the server
  again.

The page says when one of the first two is so; the third is named by the
refusal. While Claude is stopped, declines or fails, a run can use the simulated
draft (next section).

## Simulations: local runs

A local run is a small phishing exercise played on one computer: an email for a
few made-up people, a demo inbox, one landing page, and the signals that come
back. It sends no email and needs no GoPhish. Campaigns to real mailboxes stay
with GoPhish (`docs/INTEGRATIONS_GUIDE.md`).

It needs two things: the super administrator has ticked the organisation on the
AI provider page, and the organisation has a company profile. Today only the
demo's seed writes a profile and the company's events; no page edits them.

### The steps

They are on the **Simulations** page.

1. Make the run. Press **+ New run** and give it a name, a tier (1 to 3), an
   attack vector, and either a whole department or people you pick. **Credential
   harvest** opens a page with a sign-in form; **Link only** shows the "This was
   a phishing simulation" page at once. A run takes at most 10 people, or fewer
   if the super administrator saved a lower number. Each must be active and have
   an address on a reserved domain: `.example`, `.test`, `.invalid` or
   `.localhost`.
2. Draft the email. Choose the company's events it may use, at most ten, and
   press **Draft with Claude**. It can take up to about two minutes. In a Tier 3
   run each email comes from the person's own manager; people with no manager on
   file get a second, Tier 2 draft. When Claude's draft is not ready, the page
   says why and offers the simulated draft, or one approved for an earlier run.
   The simulated draft is a fixed text, labelled "Simulated - not written by
   Claude" wherever it is shown, and is never used unless you choose it.
3. Approve it. The page shows the draft as one of the run's people will receive
   it. Read all of it, then press **Approve this draft**. A draft written again
   needs an approval of its own.
4. Send it. Tick that the run is authorised, and send. Each person's email goes
   to the demo inbox. A run is sent once.
5. Play it. The page brings the demo inbox and the live trace to the top of the
   window. Choose a person in the demo inbox and press **Open**: you stand in
   for them, and their email opens. Press the email's button, and the landing
   page opens in a new tab. **Report phishing** reports the email in their
   place.
6. Bring the scores along. Press **Recompute** in the top bar, and People and
   the Overview count the run.
7. End the run. Press **Complete** when it is done, or **Halt** to stop it at
   once. Either way its links record nothing from then on, and the run never
   starts again. A run ended before 7 days have passed since its send counts for
   nobody who did nothing with their email: it does not lower their
   Susceptibility Index. To have it count, leave the run running for the 7 days.

### What the page shows while it runs

Open and Report phishing are recorded as theirs, once each, and the audit log
names you. Two people of one name are numbered, (1) and (2).

The live trace beside the inbox shows each person's signals as they come and how
deep they went, in points. "57 of at most 57 points" is an email opened, its
link clicked, a stay that scores, a field focused and the form sent. The most is
17 in a Link only run, whose page has no form. "The calculation" under them
shows what each signal added, the tier's weight, and the person's HRS before the
run and now.

### What is recorded

The server records that the email was sent, opened and reported, that the link
was clicked, how long the page was shown (a stay scores above 10 seconds), that
a credential field was given the focus, that something was typed but not sent,
and that the form was sent. What was typed is never read or sent.

A credential field is any field whose name, id or autocomplete holds one of
these words (pass, pwd, otp, secret, user, email, login or account), so it need
not be a password field. Both fields of the landing page count.

### If a browser stops the page's script

The click and the sent form are recorded by the server itself, whatever the
browser does. How long the page was shown, the field and the typing come from
the page's script. A browser or an add-on that stops it leaves these three out,
and nothing on the screen says so: someone who did all of it and sent the form
gets a depth of 47 instead of 57. A tracker blocker finds no file of ours to
stop, because the page holds its script itself. On 22 December 2026 everything
arrived from Brave, at its standard and at its strictest blocking of trackers,
and from Microsoft Edge.

### Where it works

A run works only on the computer that runs the backend, with the console opened
on `http://localhost:5173`, never on `http://127.0.0.1:5173`. From that second
address a browser would send the console's cookies to the landing page, which
answers with the "This was a phishing simulation" page and records nothing.

A run cannot be followed anywhere else, so not in the Docker setup and not
behind a reverse proxy: there the landing page answers 404. If the backend does
not use port 8000, set `SIM_LANDING_BASE` in `backend/.env` to
`http://127.0.0.1:<port>`, and `VITE_API_BASE` in `frontend/.env` to
`http://localhost:<port>`, or the console does not find it.

### In the rest of the console

A run is a campaign: it counts in the scores, the Overview, the trends and
Campaign alerts, and a department viewer sees it there once it was sent to
someone of their department, but never its drafts or its inbox. A run's age
counts from its send, however long before that it was made.

Manage, Campaigns lists it as a local run. Its status, tier, attack vector and
GoPhish link cannot be changed there. Deleting it there deletes its drafts, its
emails and its events. Removing a person from the roster removes their emails.

### The demo

`Start-Demo.bat` starts the backend and the console on a database of their own,
`demo/phishawareness-demo.db`, with a made-up organisation, its profile, its
events and a history. The install's own database is not touched. The demo uses
this install's keys and mail server from `backend/.env`, but not its GoPhish,
webhook, beacon and directory settings, so a sync cannot bring real people into
it. It has no nightly recompute, and the sign-in countries check is off. It
refuses to start while something else uses port 8000 or 5173.

`Keep-Demo.bat` keeps a copy of that database, and `Reset-Demo.bat` puts it
back; close the demo's windows first. The `demo` folder holds what was set up in
it, the password hash, the two-step secret and the Claude key among them: never
share it.

If you change `ENCRYPTION_KEY`, the key change's script re-encrypts the
install's own database, not the demo's: it only names the demo's files. Do the
demo's own steps before you remove the previous key. They are in
`backend/.env.example`: `Reset-Demo.bat` first, if the demo is to stay as its
kept copy has it, then the script once more, for the demo's database, then
`Keep-Demo.bat`, then the older copies in `demo` deleted. Without them the
demo's sign-in fails, its Claude key cannot be read, and the copies stay open to
whoever holds the previous key.

## CSV export

**Export** in the top bar (and
`GET /api/v1/tenants/{tid}/manage/export/employees.csv`) downloads the current
risk scores of the organisation's active people. A department viewer's export
holds their department only. On People, tick some rows and press **Export
selected** for those alone. An export whose answer comes after you opened
another organisation or signed out is not saved.

## How this score is calculated

The page **How this score is calculated** is in the side menu for everyone who
sees People, a department viewer too. It shows how the scores come about, and
nothing on it changes a score. It has six parts:

1. "The formula": the points of each step, the two rules for a report, the
   tier's weight, the decay, and how the campaigns are combined; then the
   Susceptibility Index and the organisation risk. The weights are read from the
   server as they are now, with this organisation's own scoring model.
2. "The half-life": a campaign's weight halves every 180 days (90 until December
   2026).
3. "A worked example": one person, one campaign, from the steps to the score,
   half a year later.
4. "The bands", and where each begins.
5. "Today's weights beside the team's study": what Saad Thibian's models learned
   and the formula his search chose, for comparison; the formula uses none of
   them. The study's units and caveats stand with the table.
   `docs/Evaluation.md`, section 2, records the study and what was kept.
6. "What the steps alone do not say": typing and sending the form are
   alternatives; a local run cannot reach the download and the chatbot steps;
   and a change of the scoring model moves people between bands.

### One person's score

Open the person in People. At the foot of their details, "How this score adds
up" lists each campaign that scored: its steps with their points, the tier's
weight, the decay, and what is left of it today. Then comes each campaign they
were only sent, which is no part of the HRS; then the average, the peak, the
blend, and the band they lead to. It is worked out at that moment ("Live now").
The scores above it are those of the last recompute, so the two can differ, by
events that came in since and by the days that passed.

### The score ahead

The link at the end of that list opens the page for that person, and the page
then begins with their score today and in 30, 90, 180 and 365 days if nothing
more happens: no click, no report, no new campaign. Under it stands what makes
the score fall by time alone and what does not. Nothing of it is stored. Opened
from the menu, the page says at its end how to get there.

## Score calibration (HRS aggregation)

The HRS can combine a person's campaigns in three ways. The server's setting
`HRS_AGGREGATION` names the one in use:

- `average`: the decay-weighted mean, `sum(r x w)/max(sum(w), 1)`. The evidence
  floor makes a lone, stale failure fade in absolute terms, where it would
  otherwise score as if it happened yesterday. This is the original
  specification's way. A single severe failure is diluted by the person's other
  scored campaigns, one whose email they only opened among them. A campaign they
  were only sent is not scored, so it dilutes nothing.
- `peak`: the single worst campaign, so one bad failure always stands out and
  never hides behind good behaviour.
- `blend` (the default): `HRS_BLEND_ALPHA x peak + (1-alpha) x average`, with
  alpha 0.5 unless set. It lies between the two.

The Susceptibility Index always uses the weighted mean. A campaign the person
was sent and ignored counts as a zero in it from 7 days after the send. A local
run that was completed or halted before those 7 days had passed is not counted
(["Sent emails in the Susceptibility
Index"](#sent-emails-in-the-susceptibility-index)).

To change the way for the whole server, set `HRS_AGGREGATION` in `backend/.env`,
start the server again and press **Recompute**. An organisation can choose its
own under **Manage**, **Settings**. The points of each step stand in
`backend/app/scoring/constants.py`.

A change of the model moves people's bands with nothing new done by them, and
the portal can answer a higher band with remedial training. Do not change it
before or during a demonstration.

### Events this version does not know

After going back from a newer version, the database can hold events of a kind
this version does not know. They are left out of every score, count and list, as
if they were not there: a campaign in which a person has only such events is not
scored for them, and nothing fails. When an organisation's scores are
recomputed, by Recompute, the nightly recompute or the portal's floor write, the
server log says so in a WARNING, at most once a day per organisation by each
server process:
`scoring: organisation ... holds N event(s) of kinds this version does not know (...)`,
each kind with its count, never a person or a secret. That is what the version
before the local runs does with the `sent` events.

### Why the bands mean what they say

Two changes ended an earlier state in which nearly every score came out as Low:

1. A cap took the place of a division. Campaign risk `r = CD x tier` lands
   directly on the 0-100 band scale, capped at 100. Before, `r` was divided by
   the theoretical maximum (160), which pressed a sent form on Tier 3 down to 57
   (just High) and one on Tier 1 to 36 (Moderate). Now a sent form on Tier 1
   gives about 57 (High), one on Tier 3 about 91 (Critical), a click alone on
   Tier 3 about 27 (Moderate), and a report without a click 0 (Low).
2. The blend is the default (`HRS_AGGREGATION=blend`, alpha 0.5). Half of the
   score is the worst campaign as the decay leaves it today, half is the decayed
   average, so one sent form no longer hides behind seven emails the person only
   opened. `average` and `peak` can still be chosen. An evidence floor (sumw
   floored at 1) makes a lone, stale failure fade in absolute terms.

### Sent emails in the Susceptibility Index

Since December 2026 the platform records who was sent a campaign, from GoPhish's
"Email Sent" and from a local run's own send. A campaign that a person was sent
and did nothing with counts as a zero in their Susceptibility Index, from 7 days
after the send. A local run that was completed or halted before those 7 days had
passed is not counted. An ignored email makes a person look safer in the index,
so it counts only when they had the full 7 days to react. The HRS, its band and
its counts do not change by a send.

At the upgrade the index can go down, once. The first **Sync now** records the
sends of every past campaign GoPhish still lists. At the next recompute the
index of people who ignored one of them can go down, with nothing new done by
them. It stays as it is for somebody whose index is 0, or whose campaigns are
few and old. Say so to whoever reads the figures. An organisation that uses only
the webhook sees no such move: its campaigns count from the first one sent after
the upgrade (`docs/GoPhish_Integration.md`, section 5).

The same sync can lower the HRS as well. It gives each linked campaign the day
GoPhish launched it, where the record had the day it was first synced or linked,
and an old failure weighs less from the next recompute on
(`docs/GoPhish_Integration.md`, section 4).

## Serving the console (the web host)

`npm run build` in `frontend/` builds the console into `frontend/dist/`. A
production install serves those files from a web host that is not part of this
repository, and that host must send the headers below;
`frontend/src/hosting.test.js` holds this list.

The server that `run_web.bat` and `Start-Demo.bat` start is Vite's development
server. It sends only `X-Frame-Options: DENY` and
`Content-Security-Policy: frame-ancestors 'none'`, and lets no page of another
address read the console. It is meant for one computer.

### The content security policy

On every page and file of the console:

`Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'`

It was checked against what the built console loads. Its scripts are files of
its own site (the bundle under `/assets/` and `/theme-boot.js`; `index.html` has
no inline script, no inline handler and no inline style sheet). It has one style
sheet, its fonts from `/fonts/`, its favicon `/favicon.svg` and inline SVG
drawings, its app manifest `/manifest.webmanifest` and the icons under `/icons/`
(`manifest-src` falls back to `default-src 'self'`). React's `style` props are
set through the CSS object model, which `style-src 'self'` allows. `form-action`
does not fall back to `default-src`, so it is named: every form of the console
is sent by its script and names no address. Three notes:

- `connect-src 'self'` holds while the API is served from the console's own
  origin (the default: `VITE_API_BASE` empty). Serve the console on the API's own
  host name. Another origin for the API can only be the same host name with
  another port: a console on another host cannot read the API's CSRF cookie, so
  every change is refused, the code step included, and nobody can sign in. With
  another port, add exactly that origin to `connect-src` and nothing wider. Every
  request a signed-in tab sends is then preflighted (the browser sends an `OPTIONS`
  request first), because it carries the header `X-Console-As`, the address of
  the account the tab shows. The backend allows every header for the origins in
  `CORS_ORIGINS`; a proxy or gateway in front of it must let `OPTIONS` through
  and allow `X-Console-As` too.
- `img-src 'self' data:`: the console loads no `data:` image today;
  `img-src 'self'` would also do.
- `frame-ancestors` works only as a header, never in a `<meta>` tag.

### Caching and types

`Cache-Control: no-cache` for `/`, `/index.html` and `/theme-boot.js`: they name
the current build, and a browser must ask again after an upgrade. The files
under `/assets/` carry a hash in their names and may be kept long
(`Cache-Control: max-age=31536000, immutable`). `/fonts/`, `/favicon.svg`,
`/manifest.webmanifest` and `/icons/` keep their names when their content
changes, so give them a short cache only, for example a day.

`X-Content-Type-Options: nosniff`, with each file's correct type: `text/html`,
`text/javascript`, `text/css`, `font/woff2`, `image/svg+xml`, `image/png`, and
`application/manifest+json` for the manifest.

### The backend's own headers

Send these on the console's files too (`backend/app/api/security_headers.py`):
`X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`,
`Permissions-Policy: geolocation=(), microphone=(), camera=(), interest-cohort=()`,
`Cross-Origin-Opener-Policy: same-origin`,
`Cross-Origin-Resource-Policy: same-origin`, and in production
`Strict-Transport-Security: max-age=63072000; includeSubDomains`.

### The installable app

The console can be installed as an app of its own where the browser offers that,
from its manifest. There is no offline mode: the console has no service worker.
How long a browser may keep the console's files is the host's to say (above),
and the backend tells it never to keep its answers (`no-store`). A console
already open says that a request failed ("The server cannot be reached - check
the connection and try again.").

A console page the browser kept in its back-forward cache, left for another site
and then come back to with Back, is covered until the server confirms that its
account is still signed in ("Checking your sign-in"): nothing of the account
shows on the browser's word alone. With the server stopped, or with no answer
from it within ten seconds, the cover stays and says so, with "Try again". Back
or Forward between the console's own pages still draws them, their reads
failing; a reload shows the browser's own error page.

The icons are drawn from the console's mark by `frontend/scripts/icons.js`. Run
`node scripts/icons.js` from `frontend/` after the mark changes.

## Database migrations (Alembic)

The backend brings its database to the newest migration at every start
(`backend/app/db/migrate.py`, SQLite and Postgres). An empty database is built,
one Alembic already manages is upgraded, and one made by the old create-all
startup (tables, no migration history) is converted once.

On SQLite, when something will change, a copy of the file is taken first:
`<file>.pre-<revision>.bak`, kept as `<file>.pre-<revision>-<time>.bak` after a
good start. After a failed one the log says how to put it back. Run one backend
process per SQLite file. On Postgres a lock keeps two instances that start
together from migrating at once.

To run the migrations yourself instead, put `USE_ALEMBIC=1` (or true, or yes)
into `backend/.env`. The app then leaves the schema to you at startup. With the
server stopped, in a cmd window in the project's folder:

```bat
cd backend
.venv\Scripts\python.exe -m alembic upgrade head
```

It works on the database that `DATABASE_URL` names, in `backend/.env` or in that
window (`set DATABASE_URL=...`). When you change the models later:

```bat
.venv\Scripts\python.exe -m alembic revision --autogenerate -m "describe the change"
.venv\Scripts\python.exe -m alembic upgrade head
```

The migrations under `backend/migrations/versions/` build the current schema
(`alembic check` finds no difference from the models). `render_as_batch` is
enabled so ALTERs work on SQLite too.

Capital and small letters make no difference in an address. A database from
before October 2026 may hold one address twice. The upgrade merges two people of
one organisation into the older record, with the events of both, and writes it to
the audit log (`merge_duplicate_employee`); only the copy from before the upgrade
undoes that. Two accounts with one address stop the start, and the error names
them: keep one of each in the table `users` and start again.

### Going back to an earlier version

An earlier version does not start on a database that a newer one has migrated:
it stops with "Can't locate revision identified by ...". These steps go back
from this version, which brought the local runs in December 2026, to the one
before it.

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

Lost are the Claude key, the AI provider's settings and day counts, the
organisations ticked, every draft and every email of the demo inbox. The people,
the campaigns and all their events stay, the local runs' among them. The earlier
version leaves out the "sent" events it does not know. The links of the local
runs record nothing any more, also after a later upgrade.

The other way, on SQLite, is the copy the upgrade made,
`phishawareness.db.pre-<revision>-<time>.bak`. Stop the app, delete the `-wal`
and `-shm` files, and put the copy in the database's place. Everything done
since the upgrade is lost.

Three cautions:

- If the earlier version was started on the newer database before step 3, it
  changed nothing but left a copy named
  `phishawareness.db.pre-d8e9f0a1b2c3.bak`. That is a copy of the newer
  database: delete it, or a later start of the earlier version may take it for
  its own.
- Do not run an earlier version's key rotation on a newer database: it does not
  know the Claude key and leaves it under the old `ENCRYPTION_KEY`.
- Every copy of the database made while the newer version ran holds the Claude
  key, so keep it as safe as `backend/.env`, or revoke the key in the Claude
  Console.

The packages the newer version added do no harm to the earlier one. To have
exactly its own, run
`python -m pip install --require-hashes -r requirements-dev.txt` in its
`backend/`.

### Deleted data (SQLite)

In both apps a delete overwrites the row where it lies (its table cell, its
index entries, the pages it frees) with zeros: `PRAGMA secure_delete = ON` on
every connection, whatever SQLite's build. In the portal those zeros are in its
file once the delete is committed. In the backend they reach the file, and its
`-wal` is emptied, at the upkeep job's next run (every 5 minutes).

What can still stand is in `SECURITY.md`, section 5 ("Deleted data in the SQLite
files"):

- an earlier copy of a row that SQLite's own page rebuilds left in an unused
  part of a page, a few of the deleted rows of a busy table, until SQLite writes
  over that space or a VACUUM rewrites the file (the key rotation script makes
  one, run with the app stopped; the steps are there);
- the `-wal`, while a database viewer holds an old snapshot or the upkeep job is
  off;
- what was deleted before the version that does this;
- copies of the files. Keep them as safe as the database itself.

## The keys, the backup and a lost `backend/.env`

`ENCRYPTION_KEY` in `backend/.env` encrypts every secret the database holds:
each account's authenticator key, the GoPhish webhook secret, the beacon token,
the GoPhish API key, the portal service token, the Entra client secret, the LDAP
bind password and the Claude key. Without it nobody's authenticator code can be
checked. So keep a copy of `backend/.env`, apart from the database's backup, and
back both up.

`setup.bat` and `Start-PhishAwareness.bat` make both `.env` files. On Windows only
the account that ran them, the system and the administrators can read the files;
on other systems only their owner. When that cannot be set, the script prints a
warning.

When the key is lost or the database is moved to another computer, the server
starts with a new key, but cannot read these values with it. The best cure is
the old key, listed in `ENCRYPTION_OLD_KEYS`. Without it,
`Start-PhishAwareness.bat` makes a new key when `backend/.env` has none, and
then starts nothing while the database holds a value that no key opens. Until
all of them are replaced, start `run_api.bat`, `run_web.bat` and
`run_portal.bat` instead. Then:

1. Passwords still work. At the code step everybody reads "Your two-step sign-in
   cannot be read on this server - ask an administrator to reset it. One of your
   recovery codes still signs you in." No try is counted for it.
2. Somebody with two recovery codes left helps themselves: one signs them in,
   the other starts **Change authenticator app** on the Account page.
3. A super administrator with fewer than two uses
   `python -m app.admin_recovery --reset-two-step` on the server, from
   `backend/` with its own Python, and sets two-step sign-in up again.
4. Then an administrator resets the others (Manage, Users). It takes a code of
   the administrator's own app, so theirs has to work first.
5. In Manage, Integration, type the GoPhish API key, the Entra client secret and
   the LDAP bind password again, and make a new webhook secret, beacon token and
   portal service token, each with a code of your own app; GoPhish, the landing
   pages and the portal need the new values. On the AI provider page paste the
   Claude key again.

To change the key on purpose, use `backend/scripts/rotate_encryption_key.py`.
The first lines of that file have the four steps, and `backend/.env.example`
adds the demo's. The script ends with 0 when all is done, with 75 when the secrets
were moved but the file could not be made compact (run it again), and with 1 when
nothing was changed; the message says why. Older copies of the database are not
touched: whoever has the earlier key can still read the secrets in them. The
script names the copies it finds beside the database. Delete those you no longer
need. An install from before October 2026 began with a key that is printed in the
source code, so its copies from that time are open to anybody who gets one. If one
was ever passed on, make new secrets for GoPhish, the directory, the portal and
the ticketing system.

## Continuous integration

`.github/workflows/ci.yml` runs on every push to `main` (or `master`), on every
pull request and when started by hand. Its six jobs, by the names GitHub lists
them under:

| Job | What it checks |
|---|---|
| Lint (ruff) | `ruff check` over the backend and the portal, and that the packages the two apps' locks share have the same versions (`backend/scripts/check_lock_versions.py`) |
| Backend tests, eval, audit | The backend's test suite (on SQLite), the scoring-evaluation gate (`backend/scripts/run_eval.py`) and `pip-audit` of the backend's two locks |
| Postgres (migrations + Postgres-only tests) | On a Postgres 16 database: the backend's migrations up, checked against the models (`alembic check`), down to nothing and up again; then the tests that need Postgres, the backend's (`backend/app/tests/test_postgres.py`) and, with the portal's lock installed too, the portal's (`portal/app/tests/test_nul_refused_on_postgres.py`, its tables in a schema of their own) |
| Portal tests, audit | The portal's test suite and `pip-audit` of its two locks |
| Console lint, tests, build, audit | ESLint, the console's tests and the portal page's tests (Vitest), the console's build, and `npm audit` (high and above) |
| Audit (Windows-only packages) | `pip-audit` of all four locks on Windows, where the packages only Windows installs are checked too |

Green CI means that every one of these passed.
