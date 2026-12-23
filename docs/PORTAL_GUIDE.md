# Awareness & Remediation Portal: technical guide

The portal is the training side of PhishAwareness, the AI-powered phishing
awareness and risk-scoring platform. This guide says how it is built, when it
gives training and escalates by itself, which parts of the PhishAwareness API it
uses, and how to run it.

| You want to | Read |
|---|---|
| Start the portal, connect it and try it | Section 11; every setting: `portal/README.md` |
| Know when training is given and when a ticket goes out | Sections 3 and 4 |
| Make a training module or publish a policy | Sections 5 and 6 |
| Connect a ticketing system | Section 8 |
| Help somebody who lost their phone | Section 9a |
| Look into a sign-in alert, or a sign-in that was stopped | Sections 9b and 9c |
| Upgrade | "Upgrading" in sections 4 and 9a |
| Get over a lost `portal/.env` | Section 9 |

## 1. Purpose and placement

PhishAwareness measures human phishing risk. It turns the metadata of simulation
events into a Human Risk Score (HRS) for each employee, with four bands: Low,
Moderate, High and Critical. The portal acts on that score:

* It trains employees, with lessons that cannot be skipped and an exam after
  each.
* Administrators publish policies in it, which employees must read and agree to.
* Somebody whose risk is high after a failed simulation gets remediation
  training automatically. Somebody who stays at High or Critical too long gets a
  mark for in-person security awareness, and a ticket goes to the organisation's
  ticketing system.

It is a separate service with a database of its own. The two services talk only
over the REST API of section 7. The portal is a training tool: it never writes,
delivers or clones a phishing email and never captures a credential, so it stays
inside the safety boundary that `README.md` describes.

```
 Employee browser ─┐
                   ├─►  Portal  (FastAPI :8100, SQLite)  ──REST──►  PhishAwareness API (:8000)
 Admin browser  ───┘         │                                       (section 7)
                             └────── webhook (JSON) ──────►  Org ticketing (e.g. Jira)
```

## 2. Architecture

| Layer | Choice | Notes |
|---|---|---|
| Runtime | FastAPI + Uvicorn, port 8100 | A process of its own, beside PhishAwareness |
| Storage | SQLAlchemy 2.0 + SQLite (`portal.db`) | The portal's own database, no shared tables. Keep it on SQLite: only there does the start add the columns of a new version |
| Employee sign-in | The portal's own accounts: a password (PBKDF2, 200k rounds), then a code from an authenticator app or a recovery code (section 9a) | Sign-up is only for people on the staff list, with an emailed link. Sessions are kept on the server: an httpOnly cookie and a session-bound CSRF value, 30 min without use, 8 h at most |
| Administrator sign-in | PhishAwareness checks the password and the authenticator's code in one call to `/auth/verify` | The same account and two-step sign-in as in the console, where two-step sign-in is set up |
| PhishAwareness client | `httpx`, with the organisation's service token in a header | Section 7 |
| Page | A single-page app in plain JavaScript, served by the portal: `static/js/core.js`, `employee.js`, `admin.js`, `start.js` in that order; `js/theme.js` in `<head>`; the style sheet `css/portal.css`; its own fonts (`static/fonts/`) | Employees and administrators in one page, no build step (section 2a). `static/app.js` is there for browsers that kept the page of an earlier version, which asks for that file: it reloads the page once |
| Automatic sync | Every 300 s (`PORTAL_AUTO_SYNC_SECONDS`; 0 = off) | Runs the policy of section 4. It is also how the portal hears that somebody left |
| Upkeep job | A thread that runs every 5 minutes (`PORTAL_UPKEEP`) | Delayed emails, alerts, the 90-day clean-up, the country data (sections 9b and 9c) |

An administrator's sign-in here starts a portal session at PhishAwareness, never
a console one, so it signs nobody out of the console. The portal keeps that
session's token encrypted and asks PhishAwareness whether the session still
stands: before every change, and at most once a minute for reading. A sign-in
that was ended there therefore changes nothing here any more, and it stops
reading within a minute. While PhishAwareness does not answer, an administrator
can go on for up to 5 minutes after its last good answer; then the portal
refuses until it answers again. After a check without an answer, the portal
waits 15 s before it asks about that session again.

The portal runs in the backend's Python 3.12 virtual environment.
`run_portal.bat` installs its packages there, and `Start-PhishAwareness.bat`
starts it together with everything else.

## 2a. The page in a browser

Employees and administrators use the same page. Its start page asks "How would
you like to continue?", with the choices **I'm an employee** and **I'm an
administrator**.

### The layout

A rail at the side holds the portal's mark and name (with "Employee" or
"Administrator" under it), the pages of the account signed in and, at its foot,
"Your account": the address signed in, when the sign-in ends ("Sign-in ends by
17:05 at the latest"), the **Dark mode** switch and **Sign out**.

An employee's pages are My training, Policies (with how many policies wait to be
acknowledged), History, Two-step sign-in and Security. An administrator's are
Overview, Employees, Policies and Modules. An organisation administrator and the
super administrator also have Ticketing, Settings and Activity. Beside the rail
the page is a column at most 1080 px wide.

**Collapse sidebar**, at the rail's top, folds it to a column of icons 76 px
wide; the button then reads **Expand sidebar**. In the folded rail each icon
shows its name as a tooltip, a screen reader still hears every name, and the
time the sign-in ends stays in sight. With no choice made, a window 1080 px wide
or narrower starts folded and follows the window's width. A choice is kept in
that browser (`portal_nav_collapsed`).

### On a phone

In a window 760 px wide or narrower the rail is a drawer. A bar at the top holds
**Menu**, the portal's mark and name (cut with "..." where it does not fit; the
open drawer shows it whole) and, on a line of its own, when the sign-in ends. In
a window at least 480 px tall the bar stays at the top while the page scrolls;
in a lower one it scrolls away with the page.

**Menu** opens the drawer over the page, with the focus on the page shown.
**Close menu** (first in the drawer), Escape, a tap on the shade beside it, or a
page chosen in it closes it. While it is open, nothing behind it can be reached,
Tab goes round inside it, and the page's messages are still read out.

### The keyboard

When a screen is drawn, and when a page is chosen in the rail, the focus goes to
its heading, so a screen reader says where the person is. The browser tab's
title names the screen too ("Security - Awareness & Remediation Portal"). **Skip
to content** is first in the page's Tab order: it moves the focus past the rail
to the page and leaves the address as it is. Shift+Tab from a screen's heading
goes back through the rail to it.

Every button, link, scroll box and text field the keyboard reaches shows the
same ring in the accent colour, and a text field's border turns that colour too.
A table wider than the window scrolls inside its own box, which the keyboard
reaches and scrolls with the arrow keys.

### The theme

The page is dark or light as the system's setting says, also when that changes
while the page is open, until the person chooses with the **Dark mode** switch.
The choice is kept in that browser (`portal_theme`; nothing of an account is
kept there). A browser that keeps nothing holds it for that page only.

### Messages

What a person must act on, a refusal or a failure, is said in a line at the top
of the page and stays there until the next message or page. When a button's
action is refused, the reason stands under that button too and the focus stays
where it is. That line is brought into sight if the button is in the window as
the refusal comes; a person who has scrolled away is not pulled back.

Short news comes as a note at the foot of the window, the newest on top, three
at most. "Syncing with PhishAwareness..." is one. The others say what a change
did ("Settings saved.", "Policy acknowledged."), on its own page or wherever the
person is when the answer comes. If the page cannot be read again after the
change, its failure card says it instead.

A note stays until its **×** button ("Dismiss:" and the note's words, to a
screen reader) is pressed, or until a fourth pushes the oldest out. "Syncing
with PhishAwareness..." goes when the sync answers. When the account leaves the
tab, by a sign-out or because its sign-in ended, all notes go. If a sign-in ends
while a change's answer is still on its way, what the change did comes as a note
on the "You are signed out" screen. It goes when **Sign in again** or **Forgot
password?** is pressed and is shown nowhere else: not after **Sign out**, not on
another account's screen or a link page.

A screen reader hears each note's words once. F8 takes the focus to the newest
note's Dismiss, but not while the phone's menu or a dialog is open. After the
first note of each sign-in that comes while F8 can reach it, a screen reader
also hears "Press F8 to reach Dismiss." A Dismiss pressed from the keyboard, or
by a screen reader, puts the focus back where it was before, or on the screen's
heading; pressed with the mouse or a finger, it does the same without moving the
page.

In a window 480 px tall or less (a phone held sideways, a page zoomed to 400 %)
the notes stand after the page's content, where they cover nothing. A new one
can then be out of sight until the page is scrolled to its end or F8 is pressed.

### Installing it

The portal can be installed as an app of its own where the browser offers that,
from its manifest (`static/manifest.webmanifest`: the name "Awareness &
Remediation Portal", and "Awareness" under its icon; the icons under
`static/icons/` are the console's, the same mark).

There is no offline mode: the portal has no service worker. Its server tells the
browser to check the page, its scripts, its style sheet and its manifest with it
before each use (`Cache-Control: no-cache`) and never to keep its answers
(`no-store`). The fonts and icons carry no such header and are kept as the
browser chooses. A page that is already open says that a request failed ("The
portal did not answer - try again.").

### A page that was left and comes back

A browser can keep a page that was left for another site and show it again with
Back. An account's page then comes back covered: "Checking your sign-in" hides
it, all but the code to go on when the server asks for it, until the server
confirms that the person is still signed in. Only then, and only while the page
is in sight, is it shown as it was. A sign-in that ended meanwhile shows "You
are signed out".

A value shown only once (an authenticator app's key, recovery codes) is not
shown again. A line in its place says how to get a new one and takes the focus
when the page is shown again; the sentence that asked to scan the new app's QR
code goes with the key.

The set-up of a sign-in and a link's page are not shown again at all: the page
says "This page was left", with **Start again**, and a link's page says to open
the link in the e-mail again. An answer that was on its way when they were left
shows nothing. If it finished a set-up, that sign-in is signed out again at
once, and the cover says that its recovery codes were never shown and how to
make new ones. While that sign-out is refused or the portal cannot be reached
(it is tried again), the cover also says that this browser is still signed in to
that account. When the server takes the request and never answers it, the page
goes on waiting, and the cover says nothing of the recovery codes or of the
sign-in. A sign-in that is not finished can still be taken up again in that
browser (section 9a).

With the server stopped, or no answer within 10 seconds, the page stays hidden,
says that the sign-in could not be checked and offers **Try again**. It does not
say so while the code to go on is asked for, because that question is the
server's answer. A reload shows the browser's own error page.

### Accessibility

`docs/ACCESSIBILITY.md` says how both apps were tested, what was not, and the
known limits.

## 3. Employee lifecycle

### Signing up

An employee chooses **I'm an employee**, then **Create account**, and types
their work address. The answer is the same whether the address is known or not.
When PhishAwareness has an active person with that address on the staff list, an
activation link goes to the address. It works for 72 hours, and the account is
made when the person opens it and chooses a password. A reset link from **Forgot
password?** works for 1 hour. One address gets at most 3 links an hour.

Sign-up looks the person up and adds nobody to the staff list. While
PhishAwareness does not answer, no activation link goes out: the server log says
so, and the person can ask again.

A password has 12 to 128 characters. The rules are the console's: it is refused
when it holds the person's name or address, the organisation's or the product's
name or a simple pattern, and when it is on the bundled list of common and
leaked ones. The portal also asks Have I Been Pwned (`api.pwnedpasswords.com`),
which gets only the first 5 characters of the password's SHA-1. Without an
answer the bundled list decides alone; `PORTAL_PASSWORD_BREACH_CHECK=local`
switches the question off.

### The five states

An account moves through five states ("PA" is PhishAwareness):

```
  sign up (the emailed link is used)
     │  (linked to the staff record in PA, mandatory onboarding given)
     ▼
 ONBOARDING ──(all onboarding modules passed)──► ACTIVE
     │  (all passed, a remediation module open)    │  push Moderate floor to PA
     ├─────────────────────────────────────────────┤
     ▼                                              ▼
 REMEDIATION  ◄──(phishing failure, or new policy)── (sync, or a policy published)
     │  (remediation modules cleared)
     ▼
 ACTIVE  ──(stuck High/Critical past tolerance)──► FLAGGED
                                                     │  set in-person mark in PA
                                                     └► raise ticket to ticketing system

 any state ──(left the organisation)──► DEPARTED
```

| State | What it means |
|---|---|
| ONBOARDING | The account exists, but the mandatory onboarding is not finished. Somebody who signs up while no onboarding module is active waits, and the first sync after you make one gives it to them |
| ACTIVE | Onboarding is done. PhishAwareness holds the HRS at a Moderate floor until real behaviour gives a higher one |
| REMEDIATION | Remediation training is open: after a phishing failure, for a new policy, or because an administrator gave a module by hand. It can come straight after onboarding (the floor is pushed either way), when onboarding ends with a remediation module open: one given while onboarding, or the next on the ladder when the floor write's answer shows a phishing failure (section 4) |
| FLAGGED | High or Critical for too long: in-person awareness is needed, and a ticket was raised if ticketing is on. It clears by itself when the person falls below High |
| DEPARTED | Has left the organisation. The account is closed at the next sync: every sign-in ends and none is possible, and the training history stays |

### People who leave, change address or come back

The sync closes an account when PhishAwareness says the person is departed, and
when the person was removed from the staff list there.

A person whose address was changed in PhishAwareness is on the staff list under
the new one and keeps the old account. The Activity page lists it once (section
9a).

When more than half of the accounts are missing from the staff list, the sync
closes none of them, because that is what the wrong tenant ID looks like. A
portal with one account therefore never closes it when that person is removed
from the list. If the missing people did leave, add them to the staff list again
and mark them as departed.

When a closed account opens again, its old password and authenticator no longer
work, because the address may belong to a new colleague by then. The mailbox
gets a notice that says what to do: choose **Forgot password?** on the sign-in
page, then set two-step sign-in up again. Finished training stays. If the
address has a new staff record in PhishAwareness under another name, the account
counts as a new person's: the onboarding and the policy acknowledgements start
again as well, and the modules the person before had open go. A new record under
the same name, which everybody gets when a roster is deleted and imported
afresh, is only linked: nobody has to do anything, and a mark for in-person
awareness is set on the new record again.

## 4. The remediation / escalation policy

The engine (`portal/app/remediation.py`) can run again and again without doing
anything twice. The automatic sync calls it, and so does **Run sync & escalation
now** on the Overview page.

After **Run sync & escalation now** the portal says what the sync did: how many
changes it made, how many accounts it closed, how many wait for a new password
(section 3) and how many it linked to a new staff record. When all was done,
that is a note. When something is left to do, it is the line at the top of the
page, which stays. That line also counts the people who are not on the staff
list and still open (and says why), who have another address in PhishAwareness,
who wait for an onboarding module, whom PhishAwareness could not be asked about,
and who could not be synced. A person for whom a text holds a NUL character
(0x00), which the portal cannot store, is passed over and everyone else is
synced. The line then says why, in the server's own words ("A text for them
holds a NUL character (0x00), which cannot be stored or used - the server log
says where.").

| Trigger | Condition | What the portal does |
|---|---|---|
| Sign-up | The activation link is used | Links the account to the person's staff record in PhishAwareness; gives the onboarding modules; status ONBOARDING |
| Onboarding complete | All onboarding assignments passed | Pushes the Moderate floor (default HRS 35) to PhishAwareness; status ACTIVE. When the floor write's answer shows a phishing failure (the next row's rule), it gives the next remediation module and the status is REMEDIATION. The status is REMEDIATION too while a module given during onboarding (after a phishing failure, for a new policy, or as an escalation) is still open |
| Phishing failure | On sync, and in the answer of a floor write, the band is High or Critical AND either a new campaign was engaged with (a click or deeper: PhishAwareness's `campaigns_engaged`, counted at its last recompute with the scores, rose) OR the band worsened. Reporting a simulation, or only opening it, is no failure | Gives the next remediation module on the ladder; status REMEDIATION |
| New policy, or a new version | An administrator publishes it with remediation ticked | Gives everyone a training module and asks for the acknowledgement; ACTIVE accounts become REMEDIATION |
| Stuck elevated | The band stays High or Critical for `inperson_after_days` days or more (default 30) | Sets the in-person mark in PhishAwareness; raises a ticket (section 8); status FLAGGED |
| Recovery | The band drops to Low or Moderate | Clears the in-person mark. The status is ACTIVE again, or ONBOARDING or REMEDIATION while such training is open |

An organisation administrator sets the floor (0 to 100) and the days (0 to 3650)
on the Settings page.

### When a click shows

PhishAwareness counts the campaigns engaged with when it recomputes the scores:
at **Recompute**, at the portal's floor write, or in its own step once a night.
The count comes with the HRS, the band and the campaigns scored, so a click
shows at the first sync after that recompute, as the band does.

### The remediation ladder

Each remediation module has a `level`. A first failure gives level 1 (*Spotting
Phishing Emails*); a repeat failure, once level 1 is completed, gives level 2
(*Advanced & Targeted Phishing (Extended)*). Somebody who fails again after
every level gets the deepest module once more. You extend the ladder by making
modules with higher levels.

### Why a floor and not a score

The portal never writes a score. It writes a floor, a value that PhishAwareness
holds the HRS at or above. A new employee with no simulation behind them would
otherwise read Low (0). The Moderate floor means "not proven yet, treat as
Moderate" until real behaviour gives a higher score; from then on the real score
counts. A floor can raise an HRS and never lowers one.

### The floor write's answer is judged too

When the portal writes a floor (at the end of onboarding, or at a sync that
pushes a floor that did not arrive), PhishAwareness recomputes the whole
organisation and answers with the person's new scores, which can hold a click no
sync has seen yet. The portal judges that answer by the same rule before it
keeps it. The band the floor itself sets (a score held at the floor) is no
failure: the default floor, 35, is Moderate; an administrator's floor of 50 or
more is High.

A sync judges by the floor PhishAwareness says it holds, the same way.
PhishAwareness stores a floor before it recomputes. When a write's answer is
lost, because a large organisation's recompute can outlast the portal's wait,
the floor may be there all the same, and the server log says that it "may have
been stored". The next sync, the first to see it, takes the band it sets for no
failure either.

### Back from leave

PhishAwareness keeps no score for somebody who has left, and stores one again at
its next recompute. Until then the portal keeps what it last knew of a person
who is back: the band, the in-person mark and the FLAGGED status. In that time
it takes nothing for a phishing failure and clears no mark. A policy that was
published with remediation while the person was away gives its module when the
account opens again.

### Upgrading from a version before December 2026

This part is only for an install whose portal or PhishAwareness is older than
the count of campaigns engaged with, which came in December 2026.

Upgrade the portal first, and let it see one recompute of the old PhishAwareness
before PhishAwareness is upgraded:

1. Upgrade the portal.
2. Press **Recompute** on the old PhishAwareness and let the portal sync once.
3. Upgrade PhishAwareness.

The portal's first look at the new version's scores then holds only what the
longer half-life changes and what was done in the minutes of the upgrade. A
portal still on its old version when PhishAwareness first recomputes after its
upgrade (its nightly step catches up soon after it starts) takes every band the
new half-life raised for a fresh failure, and gives each such person a module
"after a phishing failure". Upgrading both together, the old portal stopped
before the new PhishAwareness starts, avoids that wave but not the loss below.

While the count is not known, the sync takes a new campaign *scored* (one with
any event, a report or an open too) as a failure, as the portal did before. That
is so at an account's first sync after the portal's upgrade, for a person whose
scores PhishAwareness stored before its own upgrade (it sends no count for them
until its next recompute), and with a PhishAwareness from before it, which does
not send the count. Once PhishAwareness sends the count, the portal keeps it and
goes by it from the next sync.

At the one sync, or floor write's answer, where an account's count first becomes
known, a band that climbed is no failure. That look always comes after
PhishAwareness's first recompute under the version that stores the count. The
same recompute applies the 180-day half-life, which alone lifts some people a
band with nothing new done (a lone Tier-3 click and submission 60 days old:
45.4, Moderate, at 90 days; 57.1, High, at 180). It is the same at the look
where a count kept stops arriving: PhishAwareness restored to the copy its
upgrade kept, or on its old version again, puts the 90-day scores back, which
lift others a band. Keep the new portal then; one rolled back with
PhishAwareness takes those bands for fresh failures. A new campaign scored is
still a failure at either look, the in-person clock starts as for anyone High or
Critical, and from the next look on a band that climbs is a failure again.

What the first look passes over is lost, not put off. A deeper step on a
campaign already scored (a click on a simulation only opened or reported, a
password given after a click), made between the last recompute under the old
version and the first under the new one, raises the band but adds no campaign
scored. The count kept from that look on already holds it, so no later look
gives it a module either. The in-person clock still runs.

## 5. Training content

A module is a lesson on the page, with an optional embedded video and an
optional link to an outside resource, followed by an exam.

The time on a lesson is counted on the server. While the lesson is open in a
visible tab the page sends regular signals; the server adds up `watched_seconds`
by its own clock (at most 30 seconds a signal, nothing for a gap longer than 45
seconds) and refuses the exam until `watched_seconds >= min_seconds`. Nothing
done in the browser alone gets round that.

Exams are multiple-choice with a pass threshold for each module (default 70%). A
module is completed when the time is reached and the exam is passed, and every
attempt is recorded. After three failed attempts the lesson has to be studied
again from the start. Each employee sees the choices in an order of their own.
After a pass the right answers and any wrong pick are marked in words (not by
colour alone), with their explanations, and the result stays on the screen until
the employee moves on. A miss marks no answer and says why: "The right answers
are shown once you pass."

The library starts with four lessons written for the portal. Each links to a
free resource:

| Module | Kind | Free resource referenced |
|---|---|---|
| Security Awareness Essentials | onboarding | CISA Cybersecurity Awareness & Training |
| Spotting Phishing Emails | remediation L1 | NCSC phishing guidance |
| Advanced & Targeted Phishing (Extended) | remediation L2 | SANS OUCH! newsletter |
| Acceptable Use & Data Handling Refresher | policy | Open-source SCORM catalogue (RansomLeak) |

An organisation administrator adds a module under "Create a module" on the
Modules page: a key, a title, the kind and level, the lesson as HTML (at most
100,000 characters, markup included), the time and the pass threshold, the
questions as a JSON list, and if wanted a resource link and a video. A video has
to be an https embed address on YouTube or Vimeo, or on a host listed in
`PORTAL_VIDEO_EMBED_HOSTS`. **Retire** stops a module being given. Operators too
can give a module to one employee by hand: Employees, **View**, then **Assign**.

## 6. Policies and acknowledgements

An organisation administrator publishes a policy on the Policies page, in one of
two ways. "Publish a policy (text)" takes the text as HTML, at most 100,000
characters, its markup included. "Upload a policy document" takes a file of at
most 15 MB: PDF, Word (`.doc`, `.docx`), `.odt`, `.rtf`, `.txt`, `.md` or HTML.

A policy that requires acknowledgement, as every policy published from this page
does, waits on each employee's Policies page until they press **I have read and
agree**. With **Assign remediation to everyone on publish** ticked (it is ticked
at first; for a document it is called **Assign remediation on upload**),
everyone is also given a training module: the one chosen in the form, or the
policy refresher when none is chosen.

An uploaded document is downloaded from the policy's card, before and after the
employee agrees to it. When its file is not on the server any more, the card
says so and nobody can agree to it (the server refuses that too), and the
administrators' list marks it "file missing": retire it and upload the
document again. The files lie in `data/policies/` under the folder the portal is
started from (`portal/`). Copy that folder together with `portal.db`.

## 7. PhishAwareness integration contract

The portal's own work, the sync and the upkeep job, authenticates to
PhishAwareness with a service token for its organisation (header
`X-Portal-Token`). An organisation administrator makes the token in the
PhishAwareness console, under Manage -> Integration, "Awareness & Remediation
Portal": **Generate** beside "Portal service token" (`portal_service_token`),
later **Rotate**, which stops the old one at once. Either asks for the code the
administrator's own authenticator app shows. The token is shown once; paste it
into the portal's Settings page.

The token opens the seven endpoints of `backend/app/api/routes_portal.py`, all
under `/api/v1/tenants/{tenant_id}`:

| Method + path | Used for |
|---|---|
| `GET /portal/employees` | Everybody active on the staff list, with scores and marks: to close the accounts of people who were removed, and for **Test connection** |
| `GET /portal/employees/by-email?email=` | One person by address, which is what joins the two services: at each sync, at sign-up and when a link is used |
| `POST /portal/employees/{id}/risk-floor` | Set or clear the baseline floor (`{value}`) |
| `POST /portal/employees/{id}/inperson-flag` | Raise or clear the in-person mark (`{on, reason}`) |
| `POST /portal/security-alerts` | Tell PhishAwareness of a high-risk event on an employee's sign-in, which it emails to the administrators (section 9b) |
| `POST /portal/review-summary` | Give the numbers for the administrators' daily summary email (section 9b) |
| `GET /portal/sign-in-countries` | Read the organisation's trusted countries (section 9c) |

Whoever holds the token can read every active employee's name, address,
department, job title, seniority and scores, the same record of a departed
person whose address they know, and the trusted countries. They can write floors
and in-person marks. They can make PhishAwareness email the administrators,
within limits: one alert an hour for each employee and kind (for the two country
kinds, for each country as well), 50 a day for the organisation plus 100 for the
two country kinds, and one summary a day. The token is also what PhishAwareness
believes when the portal says which address and browser an administrator signs in
from. It opens nothing else: no campaign, no change to the staff list or to
users. Rotate it if it may have leaked.

An administrator's sign-in does not use the token as a key. It goes to
`POST /api/v1/auth/verify`, and what follows uses the token of the portal
session that starts there: `GET /api/v1/auth/portal-session` (does it still
stand?) and, below that address, `/step-up` (checks the administrator's own
code), `/outside` and `/allowed` (section 9c), and `/logout`.

On the PhishAwareness side the floor and the mark are columns of `Employee`
(`risk_floor`, `needs_inperson_awareness`, `inperson_reason`, `inperson_since`;
migration `c3d4e5f6a7b8`). `score_tenant_from_db` applies the floor when it
recomputes, and the console shows the `needs_inperson_awareness` badge.

The portal's client is `portal/app/pa_client.py`. While PhishAwareness is
unreachable, employees who have an account can sign in, train and agree to
policies, and what the portal could not read or write is tried again at the next
sync. Three things wait for PhishAwareness: a new account, a new password (the
staff list is asked when its link is used), and an administrator's sign-in.

## 8. Ticketing integration (outbound)

When someone is flagged for in-person awareness, the portal POSTs a neutral JSON
envelope to a webhook that the organisation configures. The portal only sends
information: the organisation's own automation makes a Jira issue, or anything
else, out of it. Every attempt is in the ticket log, with the payload, the
status and the beginning of the response.

```json
{
  "event": "inperson_awareness_required",
  "escalation_id": "0b8f3c1e-...",
  "source": "PhishAwareness Awareness & Remediation Portal",
  "generated_at": "2026-08-23T21:12:04+00:00",
  "severity": "high",
  "summary": "In-person security awareness required: New Hire",
  "employee": {"name":"New Hire","email":"newhire@demo.co","department":"Finance","job_title":"Analyst"},
  "risk": {"hrs":85.0,"band":"Critical","elevated_since":"2026-07-20T...","days_elevated":34},
  "reason": "Stuck Critical for 34 days despite automated remediation (HRS 85.0).",
  "recommended_action": "Schedule a mandatory in-person security awareness session; ...",
  "phishawareness_employee_id": "..."
}
```

An organisation administrator connects it on the Ticketing page:

1. Type the **Webhook URL**. A public host is allowed. An internal one, also one
   on this computer, is refused unless the portal's operator lists it in
   `PORTAL_TICKET_HOST_ALLOWLIST`. Redirects are not followed.
2. If the webhook asks for a header, fill in **Auth header name** and **Auth
   header value** (for example `Authorization` and `Bearer ...`).
3. Tick **Enabled** and press **Save**.
4. Press **Send test ticket**. It posts a sample payload, so you can check the
   endpoint before a real escalation comes.

The stored header value goes to the server it was saved for and no other: when
you change the address to another host, port or scheme, type the value again, or
it is deleted.

A ticket that the system refused, or that never reached it, is tried again every
hour. If the ticket had gone out and the call was then cut, or the system said
nothing for 10 seconds, or the whole call took longer than 15 seconds, it may
have arrived, so the portal does not send it again.
The ticket log says so, and somebody has to look in the ticketing system. Every
try of one escalation carries the same `escalation_id`, so your automation can
drop a repeat. Somebody who is flagged while ticketing is off gets the mark but
no ticket, and none is sent when you switch ticketing on later.

## 9. Security and the measurement boundary

The portal is for training and remediation. It stores no phishing content and no
credentials from simulations, and it cannot generate, send or clone anything.
What passes between it and PhishAwareness is the list in section 7: scores,
marks, alerts and the trusted countries.

### Two kinds of account

Employees have accounts of the portal's own, their passwords hashed with PBKDF2.
Administrators are checked by PhishAwareness at each sign-in: their password and
the code of their authenticator app (or a recovery code) go in one call, and the
answer is the same whichever of them is wrong. Neither the password nor the code
is kept. The token of the session that PhishAwareness starts is kept, encrypted
and on the server only, so that the portal can check that session and end it.

Too many wrong codes pause an account's code checks for a while (15 minutes at
first, longer when it happens again within a day). At the portal that reads like
any refused sign-in, "incorrect email, password or code", until the pause ends;
the sign-in page says so.

PhishAwareness turns some accounts away right after a correct password: one that
is not an administrator or operator, one of another organisation, and one that
has not set two-step sign-in up yet, which is told to do that in the console
first. That answer shows that the password was right. So the owner gets an email
about it 15 minutes later, and the sign-in goes on the console's "To review"
list, unless the owner completes a sign-in in the meantime.

Upgrade a portal from before two-step sign-in together with PhishAwareness. It
sends no code, so its administrators are refused until it is upgraded. A sign-in
without a code is refused without being counted, so it locks nobody out.

### Limits on requests

Outside development the portal takes 60 requests a minute from one address for
signing in, signing up and opening emailed links
(`PORTAL_RATE_LIMIT_PER_MINUTE`; 0 switches the limit off). An employee's codes
are counted for the person, and so are their lesson signals and exam answers,
with the same limit for each. An IPv6 address counts together with its /64
network, and a whole /48 has ten times the limit. In development there is no
limit.

A request may be 1 MB long. The upload of a policy document may be 15 MB, and it
is taken only from an administrator who is signed in.

### The keys, the backup and a lost `portal/.env`

`PORTAL_ENCRYPTION_KEY` encrypts the service token, the ticketing header, every
employee's authenticator key and the tokens of the administrators' sessions. It
stands in `portal/.env`, so back up three things: `portal.db`, `data/policies/`
and `portal/.env`. Keep the copy of `portal/.env` apart from the other two.

When the key is lost or was changed by hand, the best cure is the old key, put
back or listed in `PORTAL_ENCRYPTION_OLD_KEYS`. Without it the portal needs a
new key; outside development it does not start until it has one.
`Start-PhishAwareness.bat` makes one when `portal/.env` has none, and then
starts nothing while the database holds a value that no key opens. Until all of
them are replaced, start `run_api.bat`, `run_web.bat` and `run_portal.bat`
instead. Administrators can sign in to the portal. Then:

1. An organisation administrator presses **Rotate** beside "Portal service
   token" in the console (Manage, Integration), types the code their
   authenticator app shows, pastes the new token into Settings and types the
   header value again in Ticketing. Until then the sync can ask about nobody and
   no ticket goes out.
2. Every employee has to set two-step sign-in up again, because their app's
   codes cannot be checked. Somebody with two recovery codes left can do it
   alone: one signs them in, the other starts **Change authenticator app**. For
   everybody else an administrator resets the two-step sign-in (section 9a).

To change the key on purpose, use `portal/scripts/rotate_encryption_key.py`. The
first lines of that file have the four steps.

## 9a. Two-step sign-in for employees

Every employee signs in with their password and a 6-digit code from an
authenticator app. There is no account without it and no switch to turn it off.
The rules are the console's; `SECURITY.md`, section 3, has the details.

Any app that makes time-based codes will do: Google Authenticator, Microsoft
Authenticator, Aegis, a password manager that does codes. Staff without a work
phone can use a desktop authenticator app on their computer, for example a
password manager's code feature, because the portal only needs the code. The IT
team can say which app the organisation prefers.

### The first sign-in

1. After the password the portal shows a QR code. In the app, add an account and
   scan it, or type the key shown under it (**Copy key** copies it without
   spaces). The app's entry is called "Awareness Portal".
2. Type the code the app shows and press **Finish setting up**.
3. The portal shows ten recovery codes, once. Copy them or download them as a
   text file and keep them away from the phone. Each signs you in a single time
   when the app is not at hand.
4. Press **I have saved them**. My training opens only then.

Setting up must be finished within 30 minutes (the page says by when); otherwise
sign in again with the password. If the app still has an "Awareness Portal"
entry from an earlier try that was not finished, delete it, because its codes do
not work. Until the 30 minutes end, a sign-in not finished can be taken up again
in that browser, by anyone at it, with **Start again** on a page left or by
loading the portal, and its set-up shows the same key.

### Every sign-in after that

After the password you have 5 minutes for the app's current code; the page says
by when. **Use a recovery code** takes one of the saved codes instead, and the
page then says how many are left. Each code works once: asked again within the
same half minute, wait for the next code. **Use another account** gives the
sign-in up. Reloading the page in the middle of a sign-in takes it up where it
was.

Five wrong codes end that sign-in. Ten wrong codes in 15 minutes, or thirty in a
day, pause the code checks for the account: 15 minutes, longer each time it
happens again within a day. The page says until when.

A sign-in ends after 30 minutes without use and lasts 8 hours at most. A newer
sign-in to the same account ends the older one.

### Your own two-step sign-in

On the Two-step sign-in page, in the rail:

| You want to | Do this | You need |
|---|---|---|
| See how many recovery codes are left | Open the page | Nothing more |
| Get ten new recovery codes (the old ones stop working) | **Make new recovery codes** | The app's current code |
| Move to a new phone or another app | **Change authenticator app**, scan the new QR code, type the new app's code | The old app's code, or a recovery code if the old phone is gone |

The new app's QR code works for half an hour and five wrong codes; after that,
or after **Cancel**, delete the half-added entry in the app and start again.
Changing the app ends your other sign-ins and gives you new recovery codes. New
codes are shown once, and the other pages wait until you press **I have saved
them**. Each change, and each sign-in with a recovery code, is emailed to you.

### Lost the phone and the recovery codes

An organisation administrator of the portal resets the employee's two-step
sign-in:

1. Open Employees and press **View** beside the employee.
2. Press **Reset two-step sign-in**.
3. Type a code from your own authenticator app and confirm. PhishAwareness
   checks it on your account: it proves that it is you, now, and not a portal
   left open.

The reset removes the employee's authenticator and recovery codes and signs them
out everywhere. They are told by email, and at their next sign-in they set it up
again. Operators see who has two-step sign-in set up but cannot reset it, and
nobody resets an account with their own address.

A password reset does not touch two-step sign-in, except on an account that has
gone to a new staff record (section 3).

### The Activity page

Organisation administrators have an Activity page. Under "What happened" it
lists the newest 200 things that happened to employees' accounts: two-step
sign-in set up, changed or reset (and by whom), recovery codes used, sign-ins
that ran out of tries, code checks paused. What the sync did is there as well:
an account closed, opened again, given to a new person or linked to a new staff
record, and somebody who has another address in PhishAwareness, with that
address. So is each change of Ticketing and Settings, with the fields that
changed and, for Settings and the webhook's server, what they were before. Above
all this is the "To review" list of section 9b.

Each line says when it was, whose account it is and who did it: a person, or
"the portal's sync". A secret is named there and never shown. The few details
the page leaves out, such as how many devices were forgotten, are in the answer
of `GET /api/portal/admin/activity`.

### Upgrading from a version before two-step sign-in

The first start of a portal with two-step sign-in signs every employee out once,
so that everyone sets it up at their next sign-in and not up to 8 hours later.

An account from before the end of September 2026 has to confirm its address
once. At the next sign-in with the right password the page says so. If the person
is on the staff list, a link goes to the address. It works for 24 hours and sets
a new password; until then the account cannot be used.

The first start of any new version changes `portal.db` in place and keeps no copy
of it. Stop the portal and copy the file before every upgrade.

### The API the page uses

JSON; a refused code answers `{detail, code}` plus `tries_left` or `until`.

| Who | Endpoints |
|---|---|
| Employee, signing in | `POST /api/portal/auth/login` -> `{next: code \| set_up, expires_at, email}`; then, under `/api/portal`: `GET /auth/login/state`, `POST /auth/login/code`, `POST /auth/totp/start`, `POST /auth/totp/confirm` (-> the ten recovery codes), `POST /auth/login/cancel` |
| Employee, signed in | `GET /api/portal/two-step`, `POST /two-step/recovery-codes`, `POST /two-step/replace/{start,confirm,cancel}` |
| Organisation administrator | `POST /api/portal/admin/employees/{id}/reset-two-step` (the admin's own code), `GET /api/portal/admin/activity`; `two_step` on every employee row |

## 9b. Sign-in alerts and the Security page for employees

The portal watches its employees' sign-ins the way PhishAwareness watches its
own (`portal/app/accounts/{devices,sign_in_watch,networks,wrong_passwords}.py`).

### What an employee is emailed about

At once, by the portal's own mail:

- a sign-in from a new device (at most once a day for each browser);
- a sign-in from a new network, one that none of the employee's sign-ins used in
  90 days (at most once a day);
- a device cookie that was copied to another browser;
- a sign-in that used up its tries (at most once an hour);
- every pause of the code checks;
- a session used from another browser, which ends it;
- 5 wrong codes from a new network, which end the session.

Later, by the upkeep job: a sign-in that stopped after the password (15 minutes
after its time ran out) and a network pause that nobody answered (after 15
minutes). There is one such email an hour at most. It lists up to 10 and then
says how many more. A session notes at most 10 networks it was paused on.

### The code to go on

A session is paused when it is used from a network that it has not confirmed and
that none of the employee's sign-ins used in 90 days. The server answers 401
`confirm_again`, and the page asks for the code of the authenticator app once
for every request that waits (`POST /api/portal/auth/session/confirm`). Then it
sends them again. The exception is a change that carries a code of its own: the
employee's two-step changes, an administrator's reset of an employee's two-step
sign-in, "Allow until" for all countries, and a save of Settings with the
administrator's code. The code for the
network has used that code's time, so the page asks for the next one.

A request that was sent before the right code and paused after it goes again
without a new question. A tab that still asks reads once more when it is shown
again, so a code typed in another tab ends its question too.

The page sends only a complete code: six digits (of any script), white space
aside, as the server reads it. Anything else is not sent and no try is counted;
the field says "Type the 6 digits your authenticator app shows now.", or, when
it is empty, "Enter the code from your authenticator app." The page goes by the
browser's own list of decimal digits. A browser whose list is newer than the
server's can send digits of a script the server does not know yet, which are
refused as a wrong code; one whose list is older holds them back.

**End**, **Forget** and **This wasn't me** wait for the code too; only **Sign
out** does not. An employee without the phone signs out and in again with a
recovery code, or asks an administrator to reset their two-step sign-in, which
signs them out everywhere.

Administrators are asked the same way. Their code goes through
`POST /api/portal/admin/auth/session/confirm` to PhishAwareness, because the
portal keeps no copy of an administrator's key. An administrator says "This
wasn't me" in the PhishAwareness console. Its answers to the portal's admin
sign-in and session checks (`/api/v1/auth/verify`,
`/api/v1/auth/portal-session`) say when that was (`reported_at`, with its clock
`now`; the portal reads the time by its own clock), and the networks of the
administrator's portal sign-ins before it count as new again.

### The employee's Security page

Security, in the rail (API `/api/portal/security`), shows the last 90 days:

- this sign-in, which ends with **Sign out**, and the sign-ins that wait for a
  code, each with **End**;
- the devices, each with **Forget**. It asks first and names the device. The
  device's next sign-in counts as new; a sign-in running on it is not ended;
- the sign-ins and why each ended;
- what was noticed. A sign-in that can still get its code reads "the sign-in is
  waiting for its code", and once it cannot, "then the sign-in stopped" (the
  server says which: `waiting` on the event);
- the wrong passwords, by the minute.

**This wasn't me** ends every sign-in, stops the password and emails a one-hour
link to choose a new one. It cancels the unused recovery codes, forgets every
device and tells the administrators. The networks of the sign-ins before it
count as new again, so a session used from one asks for the code. The
authenticator app stays. If the link cannot be sent, the account goes on the
administrators' "To review" list (`wasnt_me_mail_failed`), and the signed-out
screen says so and points to **Forgot password?**, which sends another.

### What the administrators hear

High-risk events are a copied cookie, a pause of the code checks, a session used
from another browser, wrong codes from a new network and "This wasn't me", with
the two kinds of section 9c. The portal does not know who an organisation's
administrators are; PhishAwareness does. So the portal keeps an outbox row for
each event, and its upkeep job gives it to PhishAwareness
(`POST /api/v1/tenants/{tid}/portal/security-alerts`, the service token), which
emails the administrators, or the super administrator when the organisation has
none. While PhishAwareness is away the portal tries again. An alert that
PhishAwareness refuses is tried again for a day and then given up; one about an
employee who is not on its staff list is given up at once.

Those events wait on the Activity page's "To review" list until an organisation
administrator presses **Mark reviewed**, with a note if wanted
(`GET /api/portal/admin/activity/review`, `POST .../review/{id}/reviewed`). So
do sign-ins that stopped after the password or used up their tries, heavy
guessing (20 wrong passwords within an hour) and a "This wasn't me" whose link
was not sent.

Once a day the upkeep job tells PhishAwareness how many entries are new on that
list, how many of them are high risk and about how many employees they are:
numbers only. PhishAwareness then emails each of the organisation's
administrators one summary with no link
(`POST /api/v1/tenants/{tid}/portal/review-summary`, the service token; once a
day per organisation). While the organisation's sign-in countries check is on,
the summary also says when the portal has no country data, when the lookup
service is ticked but the portal has none set up, and how often its lookup
service could not be asked the day before. When PhishAwareness is not told (it
is away or older than the summary, or none of the administrators could be
emailed), the entries are in the next day's summary. The log says so at once,
then about once a day.

A portal administrator's own sign-ins (devices, networks) are under Security in
the PhishAwareness console (Account, in the side menu). The Overview page says
so, and so does the sign-out screen when such a sign-in ends because it was used
from another browser or after wrong codes. An employee's emails and sign-out
screens name "the portal's Security page".

### Running the upkeep job

The upkeep thread runs every 5 minutes and starts once the database is ready.

- It sends the delayed emails. One that the mail server refuses is due again as
  long after as it has waited, 5 minutes to an hour, and is given up once its
  sign-in is a day old. An unfinished sign-in stays on the Activity page's list
  even then, and the log names its events.
- It delivers the outbox and writes the wrong-password counts.
- It reads the sign-in countries setting and refreshes the country data (section
  9c).
- Once a day it deletes, in batches of 500, what is older than 90 days: sign-in
  events, devices, ended sessions of both kinds with their networks, and used,
  revoked or expired links. It never deletes the audit log, the two-step tables
  or accounts.

`PORTAL_UPKEEP` turns it off (`0`, `false`, `no`, `off`), which is only for the
tests.

A failure that repeats is logged about once a day, each kind on its own and a
new one at once: PhishAwareness away or refusing an alert, no service token or
one it cannot read (another `PORTAL_ENCRYPTION_KEY`), a step that fails. A step
that fails does not stop the others. When the database is busy, the step waits
for the next run, with a warning each time; only the alerts to the
administrators keep that warning to about once a day. A database error other
than SQLite's busy or locked (a read-only database, a full disk, a broken
constraint) is logged by SQLite's name for it, without the SQL or a traceback. A
driver error SQLite did not name keeps its traceback, the bound values hidden.

The device cookie `portal_device` (`__Host-` in production) serves both kinds of
sign-in and stays at sign-out.

Behind a reverse proxy, set `FORWARDED_ALLOW_IPS` to the proxy's address, or
every employee comes from the proxy's network. Never set it to `*`: any client
could then choose its own address, and the network and country checks would
check nothing. `run_portal.bat` takes the value from `portal/.env`; a start
command of your own needs `--env-file .env` as well (`SECURITY.md`, section 6).
A request with no usable address goes on as from a known network, since there is
nothing to compare, and the log says so once.

## 9c. Trusted countries

An organisation's administrators set its trusted countries in the PhishAwareness
console, under Manage -> Settings, "Sign-in countries"
(`docs/Administration.md`, "Trusted countries"): Off, Alert or Block, 1 to 30
countries, the organisation's time zone, and whether IPinfo Lite is asked too.

The portal keeps a copy of the setting, so an employee's sign-in never waits for
PhishAwareness. Its upkeep job reads it
(`portal/app/accounts/trusted_countries.py`, from
`GET /api/v1/tenants/{tid}/portal/sign-in-countries`), so a change reaches the
portal within 5 minutes. PhishAwareness notes when the portal last read it. Its
setting page shows that time, and its daily summary says when the portal has not
read it for an hour.

The portal also has its own country data (`portal/app/countries/`,
`PORTAL_COUNTRY_DATA_DIR`) and its own lookup service (`PORTAL_COUNTRY_LOOKUP`,
`PORTAL_COUNTRY_LOOKUP_KEY`, `PORTAL_COUNTRY_LOOKUP_DAILY_MAX`). The tick for
IPinfo Lite counts only where the portal has one.

When PhishAwareness answers, in its own words, that it has no such setting (HTTP
404, from one older than the portal or for no such organisation), the copy stays
for a day and then the portal is Off; the Settings card says since when. Any
other failure, another 404 (a proxy's page) too, keeps the copy.

### What an employee sees

With Alert, a sign-in from outside the trusted countries goes on. The employee
and the administrators are emailed (each at most once a day per employee and
country), and it goes on the "To review" list.

With Block, it is stopped once the password and the code were right. The page
goes back to the password form and says "This sign-in is from outside the
countries your organisation trusts. An administrator must approve it. Your
administrators have been told - sign in again once they have approved it." It
never names the trusted countries. The employee and the administrators are
emailed (each at most once an hour per employee and country). The employee asks
an administrator, or signs in from a trusted network.

The code typed there is used. A set-up of two-step sign-in made there is undone.
A recovery code used there is spent, and the employee is told by email and on
the page, which adds "The recovery code you typed is used up and will not work
again."

A running session used from outside under Block is not signed out. Each request
is refused (401 `outside_country`), and the page says why in one alert line
until a request from a trusted network goes through. The page goes by the order
its requests were sent, so a late answer to an earlier one changes nothing. A
page opened there says the sign-in could not be checked.

A device that signed in (or typed the code to go on) inside the trusted
countries is not asked for the code again on another network inside them until
the organisation's midnight.

### The portal's administrators

Organisation administrators and operators are checked the same way: their
sign-in by PhishAwareness, their running session by the portal. The super
administrator, who belongs to no organisation, is never checked. The page says
PhishAwareness's refusal as it came, adds the sentence about a recovery code
when one was used up, and empties the password and the used code. Their
allowances are PhishAwareness's. They get no day of trust, because their devices
are PhishAwareness's.

### "Allow until" on the Activity page

An organisation administrator lets an employee through Block for some days. The
entry says "Stopped: a sign-in from outside the trusted countries", "A signed-in
account was refused on a network outside the trusted countries" for a running
session, or "Let in by the registry files, then refused - ..." when the lookup
service's answer came after the files had let it through.

1. Press **Allow until** on the entry, in any of the three lists. Nobody can
   allow their own sign-in.
2. Choose **These countries only** (preselected), **Chosen countries** (1 to 30,
   by name or code) or **All countries**. All countries needs your own code,
   which PhishAwareness checks.
3. Choose the last day. It is a week on unless you change it, from today to 30
   days on by the organisation's days: the review list's answer carries its time
   zone, so the date field offers only those days.
4. Add a note if you want and press **Allow**. The entry is marked reviewed and
   the employee is emailed
   (`POST /api/portal/admin/activity/review/{id}/allow`).

With this portal's lookup service ticked, listed countries hold only for what
both sources say. When the service places the network outside the trusted
countries, in a country the allowance does not list, Block refuses the employee
there: at the sign-in, or from their next request when its answer comes after
the sign-in.

An allowance wider than the entry is told to the organisation's other
administrators first, through PhishAwareness. When it cannot be told, nothing is
allowed, and the page says why: PhishAwareness did not answer, could not email
them, or refused (then check the PhishAwareness connection under Settings and
sign in again). PhishAwareness tells at most 20 wider allowances of an
organisation in 24 hours. Past that, nothing wider is allowed, and **These
countries only** still is. The same one again within the hour is allowed and not
told twice, unless it was removed meanwhile: then it is told again, also when
the organisation's time zone changed in between.

An entry shows its active allowances ("Allowed from ... until the end of <the
organisation's day> - by <who>."), each with **Remove**. It asks first, and the
employee is told (`POST .../review/allowances/{id}/remove`). The **Allowed**
list (`?state=allowed`) holds every entry an allowance is active on.

### How a country entry reads

A country entry says how it came, in words of its own: from a sign-in's own
check, from a running session used from outside, or from the lookup service's
answer that came after the registry files let it through. It also shows where
its network was ("Where: ...", with the lookup service's answer when it
differs). IPinfo's credit line "IP address data is powered by IPinfo" then
stands with it, linked to https://ipinfo.io; an email that names the service's
answer has it as plain text after the "From".

The employee's Security page says the same in the employee's words, "Signed in
from outside the countries your organisation trusts" and "Stopped: a sign-in
from outside the countries your organisation trusts", with where the network was
and the countries that were outside.

The two kinds (`outside_country`, `blocked_country`) reach the administrators at
once through PhishAwareness. The daily summary of section 9b counts a question
that the lookup service could not be asked once for each sign-in, and once a day
for each signed-in session's network, however many of that network's questions
went unanswered.

### The Settings card "Sign-in countries"

It is for organisation administrators and the super administrator, and it is
read-only: the setting is changed in the console
(`GET /api/portal/admin/sign-in-countries`). It shows

- the copy this portal holds: the mode, the trusted countries, the time zone and
  when it was read (never read: the portal checks no sign-in by country);
- since when PhishAwareness has had no such setting, and until when the copy
  stays;
- your address as this portal sees it, with the lookup service's answer when the
  setting uses one here, and with the `FORWARDED_ALLOW_IPS` hint for a private
  network;
- this portal's own switch, when it is off or has a value it does not know;
- whether this portal has a lookup service of its own, with IPinfo's credit
  line;
- an alert, when Alert or Block is saved and this portal has no country data:
  the setting checks nothing here until data arrives.

### Running it

The portal fetches the registries' file itself, over HTTPS from `ftp.ripe.net`
(`PORTAL_COUNTRY_DOWNLOAD`). Without internet, import it from the `portal/`
folder with the backend's Python:
`..\backend\.venv\Scripts\python.exe -m app.countries import <file or folder>`.
The backend's data folder may be shared.

`PORTAL_SIGN_IN_COUNTRIES=off` makes every organisation Off on this portal. It
is the emergency switch, and PhishAwareness's own switch does not reach the
portal. The switch takes on or off (or 1, true, yes, 0, false, no). Any other
value is taken as on; the log says so at the start, and so does the Settings
card. `PORTAL_DEV_LOOPBACK_COUNTRY` is for development
only.

The client's address decides the country, so set `FORWARDED_ALLOW_IPS` behind a
reverse proxy (section 9b).

## 10. Data model (portal database)

| Table | Purpose |
|---|---|
| `portal_users` | Employee accounts and the last look at PhishAwareness (`pa_employee_id`, `last_hrs`, `last_band`, `last_campaigns_scored` and `last_campaigns_engaged`, the counts the sync compares, `elevated_since`, `inperson_escalated`, `status`) |
| `portal_account_links` | The emailed links (activation, confirmation, password reset): SHA-256 of the token only, when each expires, was used or was revoked; deleted after 90 days |
| `modules` / `questions` | Training modules (lesson, time, thresholds) and their exam questions |
| `assignments` | A module given to a user, with server-tracked `watched_seconds`, attempts, best score |
| `exam_attempts` | Every exam submission (score, pass/fail, answers) |
| `policies` / `policy_acks` | Published policies and per-user acknowledgements |
| `ticket_config` / `ticket_log` | Outbound webhook config (one row) and a log of every ticket attempt |
| `settings` | One row: the PhishAwareness connection and the escalation parameters (they win over the `.env` defaults); the copy of the organisation's sign-in countries setting, when it was read, and since when PhishAwareness has had none |
| `portal_sessions` | Server-side sign-ins (employee or admin): keyed hash of the token, idle / absolute times, where from, why ended; an admin's PhishAwareness session token (encrypted) and which PhishAwareness it is at (`pa_base_url`: the token goes nowhere else); an employee's unfinished sign-in (its stage and wrong-code count) |
| `portal_session_networks` | The networks a session was paused on or confirmed for; deleted with the session |
| `portal_devices` | An employee's known browsers; deleted 90 days after the last sign-in |
| `portal_sign_in_events` | What the sign-in watch noticed: the Security page, the "To review" list, the delayed emails and the outbox; deleted after 90 days, but not while an allowance is active on it |
| `portal_user_totp` | An employee's authenticator key (encrypted), the last code step used, a key waiting to replace it, wrong-code counts and pauses |
| `portal_recovery_codes` | An employee's recovery codes: SHA-256 hashes only, each used once |
| `portal_audit_log` | What happened to employees' accounts (two-step sign-in set up, changed, reset; recovery codes used; guessing traces; accounts the sync closed) and each change of Ticketing and Settings. No foreign keys, so it outlives the account; the Activity page |
| `portal_sign_in_allowances` | "Allow until" on the Activity page: whose, from which countries (none: all), until when, given and removed by whom, on which entry; deleted 90 days after it ended |
| `portal_network_countries` | The lookup service's answers: a network (a /24 or /48) and the country it gave; used for a day, deleted after 7 days |
| `portal_country_lookup_days` | The lookup service's questions per UTC day: how many were asked and how many could not be; deleted after 90 days |

The database runs in SQLite's rollback-journal mode, and every connection sets
`PRAGMA secure_delete = ON`. A delete overwrites the row where it lies (its
table cell, its index entries, the pages it frees) with zeros, and once it is
committed those zeros are in `portal.db`; the journal is deleted at the commit.
Some places can still hold a deleted row: an earlier copy that SQLite's own page
rebuilds left in an unused part of a page (measured: 23 of 1,500 rows deleted
from a busy table), what was deleted before this version, a copy of the file.
`SECURITY.md`, section 5 ("Deleted data in the SQLite files"), says how to make
a VACUUM.

## 11. Running it, and a walk through a demo

Before anybody can reach a new portal, look at two things.

- When the PhishAwareness it talks to serves more than one organisation, set
  `PA_TENANT_ID` in `portal/.env` before the portal's first start, and
  `PA_SERVICE_TOKEN` with it. A portal without a tenant ID belongs to the
  organisation of whoever signs in first, an operator of another organisation
  too, and then refuses your administrators until the super administrator
  changes the tenant ID in Settings. With your organisation's token
  PhishAwareness itself refuses the others.
- Employees sign up by email. In development the emails are saved as files in
  `portal/mail_outbox`. Everywhere else set the portal's own mail server
  (`PORTAL_SMTP_HOST` and the settings beside it in `portal/README.md`) and its
  public https address (`PORTAL_URL`), which the links point to. Without either,
  no link goes out.

A walk through all of it, on one computer:

1. `Start-PhishAwareness.bat` (root) starts the API, the web console, the portal
   and GoPhish, and opens the console and the portal.
2. In the console (`:5173`), set PhishAwareness up, two-step sign-in included,
   and load the sample data (the quick start in `README.md`).
3. In the portal (`:8100`), choose **I'm an administrator** and sign in with the
   same email, password and authenticator code. An administrator or operator of
   one organisation binds a new portal to that organisation. The super
   administrator belongs to none and types the **Tenant ID** in the next step;
   with the organisation open, the console's address shows it (`org=...`).
4. In the console, open Manage -> Integration, press **Generate** beside "Portal
   service token" and type the code your authenticator app shows. Paste the
   token into **Service token** on the portal's Settings page, type the app's
   next code in **Your code** (each code works once) and press **Save
   connection**. **Test connection** says how many employees it found. The sync
   and the upkeep job sign in with this token, not with your account. A change
   of the URL, the tenant ID or the service token always needs your own code,
   which PhishAwareness checks, and an organisation administrator can set only
   their own organisation's tenant ID.
5. In the portal, choose **I'm an employee**, then **Create account**, and type
   the address of one of the sample employees (the console lists them under
   Manage -> Employees). Open the link in the email: it is in the newest file of
   `portal/mail_outbox`, or at `http://localhost:8100/dev/outbox` with
   `PORTAL_DEV_OUTBOX_VIEWER=1`. Choose a password, sign in and set up two-step
   sign-in (section 9a). The account is now in onboarding. Finish the lesson,
   which opens the exam, and pass it: the portal pushes the Moderate floor to
   PhishAwareness, and the console shows it.
6. For a ticket, start the test sink, `python portal/tools/webhook_sink.py`,
   with `PORTAL_TICKET_HOST_ALLOWLIST=127.0.0.1` in `portal/.env` (restart the
   portal after that change). As administrator, type
   `http://127.0.0.1:8199/hook` as the **Webhook URL** on the Ticketing page,
   tick **Enabled**, press **Save** and then **Send test ticket**.
7. Press **Run sync & escalation now** on the Overview page. As people's scores
   rise in PhishAwareness, remediation is given. When somebody stays High or
   Critical past the days in Settings, the in-person mark appears in
   PhishAwareness and a ticket goes out.

When the PhishAwareness you signed in through no longer answers (it moved),
Settings cannot change the connection. The server operator then sets the new
address in the portal database's `settings` row, or clears it there and sets
`PA_BASE_URL`.

## 12. Testing and verification

The portal's own suite, `portal/app/tests`, runs against a fake PhishAwareness.
It covers the flows of this guide: onboarding and floor, failure and
remediation, policies and acknowledgements, in-person mark and ticket, the
lesson time and the exam, sign-in and two-step sign-in, the service token and
the stored secrets. The page's scripts have tests of their own in
`portal/spa-tests`, which run in jsdom, not in a browser. The numbers of the
last full run are in `docs/Evaluation.md`, section 5.

PhishAwareness's side of the contract is tested in the backend's suite
(`backend/app/tests/test_portal*.py`): among other things that a floor raises an
HRS and never lowers one, that the band follows, that the in-person mark shows
in the console, and that only the organisation's own token opens these
endpoints.

The commands are in `portal/README.md`; `.github/workflows/ci.yml` runs all
three suites.

An early version (before 13 September 2026) was also run against a live
PhishAwareness over real HTTP. An administrator's sign-in took the tenant ID
from PhishAwareness. A finished onboarding pushed the floor (35, Moderate). A
risk raised to Critical gave remediation at the next sync and set the in-person
mark in PhishAwareness, and the ticket reached the webhook with HTTP 200 and a
well-formed payload. In that version the sign-up also created the employee in
PhishAwareness; since the end of September 2026 it only looks the person up.

## 13. Limitations and future work

* One organisation for each portal. The portal connects to one PhishAwareness
  tenant. To serve several from one portal, the single rows of `settings` and
  `ticket_config` would have to be kept per organisation.
* The lesson time is time, not attention: a lesson left open in a visible tab
  counts. There is no SCORM or xAPI player, so completion in an outside course
  is not recorded.
* The portal logs the send and the response of a ticket, and does not follow
  what becomes of it.
* `PORTAL_ENCRYPTION_KEY` is a setting on the server. A hardened deployment
  would keep it in a secret manager.
