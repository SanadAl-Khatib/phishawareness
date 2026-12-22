# Awareness & Remediation Portal - Technical Guide

*PhishAwareness - AI-Powered Phishing Awareness & Risk-Scoring Platform*
*Companion service to the measurement platform. This document describes the
portal's architecture, its automatic remediation/escalation policy, and the
REST contract it uses to talk to PhishAwareness.*

---

## 1. Purpose and placement

The PhishAwareness platform **measures** human phishing risk: it scores
simulation event-metadata into a per-employee Human Risk Score (HRS) with four
bands (Low, Moderate, High, Critical). Measuring risk is only half of an
awareness programme - the other half is **doing something about it**. The
Awareness & Remediation Portal is that other half:

* it **trains** employees (non-skippable lessons + exams, interactive learning);
* it lets admins **publish policies** employees must read and agree to;
* it turns a risk score into **consequences** automatically - remediation for
  High risk, and, for people who stay elevated too long, a mark for **in-person**
  security awareness plus an outbound **ticket** to the org's ticketing system.

It is a **separate service** with its **own database**. The only coupling to
PhishAwareness is a small, well-defined REST contract (Section 7). This keeps the
measurement platform's §2 boundary intact - the portal is a defensive training
tool and never touches lure generation, delivery, or credential capture.

```
 Employee browser ─┐
                   ├─►  Portal  (FastAPI :8100, SQLite)  ──REST──►  PhishAwareness API (:8000)
 Admin browser  ───┘         │                                       risk scores + 3 signals
                             └────── webhook (JSON) ──────►  Org ticketing (e.g. Jira)
```

---

## 2. Architecture

| Layer | Choice | Notes |
|---|---|---|
| Runtime | FastAPI + Uvicorn, port **8100** | Separate process from PhishAwareness |
| Storage | SQLAlchemy 2.0 + SQLite (`portal.db`) | Its **own** DB; no shared tables |
| Employee auth | Native accounts, PBKDF2 (200k rounds) + two-step sign-in (an authenticator app's code or a recovery code; section 9a); server-side sessions (httpOnly cookie + session-bound CSRF, 30 min idle / 8 h) | Roster-only sign-up with an emailed link |
| Admin auth | **Delegated** to PhishAwareness `/auth/verify` (password + authenticator code, one call) | Admins reuse their PA login and two-step sign-in (set up in the console); it starts a portal admin session there (never a console one), whose token the portal keeps encrypted and re-checks before every change and at most once a minute for reading (a sign-in ended there changes nothing here while PhishAwareness answers; reading follows within a minute. While PhishAwareness does not answer, a change goes on for up to 5 minutes after its last good answer, then is refused; for 15 s after a check it did not answer, a change does not ask again) |
| PA client | `httpx`, per-tenant service token (header) | Section 7 |
| Front end | Single-page app (vanilla JS), served by the portal: `static/js/core.js`, `employee.js`, `admin.js`, `start.js` in that order; `js/theme.js` in `<head>`; the style sheet `css/portal.css`; its own fonts (`static/fonts/`). `static/app.js` only reloads a page a browser kept from before Phase 8 (it asks for that file), once | Employee + admin in one app, no build step. The layout, the keyboard, the theme, the messages and installing: section 2a |
| Automation | Background sync loop (`PORTAL_AUTO_SYNC_SECONDS`, every 300 s; 0 = off) | Runs the policy of section 4. It is also how the portal hears that somebody left |

The portal deliberately reuses the backend's Python 3.12 virtual environment, so
there is nothing extra to install and the whole stack still starts from one
`Start-PhishAwareness.bat`.

## 2a. The page in a browser (Phase 8)

Employees and administrators use the same page. Its start page asks "How would
you like to continue?" - **I'm an employee** or **I'm an administrator**.

- **The layout.** A rail at the side holds the portal's mark and name (with
  "Employee" or "Administrator" under it), the pages of the account signed in,
  and at its foot "Your account": the address signed in, when the sign-in ends
  ("Sign-in ends by 17:05 at the latest"), the **Dark mode** switch and **Sign
  out**. An
  employee's pages are My training, Policies (with how many policies wait to be
  acknowledged), History, Two-step sign-in and Security; an administrator's are
  Overview, Employees, Policies and Modules - and, for an organisation
  administrator or the super administrator, Ticketing, Settings and Activity.
  Beside the rail the page is a column at most 1080 px wide.
- **The fold.** **Collapse sidebar**, at the rail's top, folds it to a column of
  icons 76 px wide; the button then reads **Expand sidebar**. Folded, each icon
  shows its name as a tooltip, a screen reader still hears every name, and the
  time the sign-in ends stays in sight. With no choice made, a window 1080 px
  wide or narrower starts folded and follows the window's width; a choice is
  kept in that browser (`portal_nav_collapsed`).
- **On a phone** - a window 760 px wide or narrower - the rail is a drawer, and a
  bar at the top holds **Menu**, the portal's mark and name (cut with "..."
  where it does not fit; the open drawer shows it whole) and, on a line of its
  own, when the sign-in ends. In a window at least 480 px tall the bar stays at
  the top while the page scrolls; in a lower one it scrolls away with the page.
  **Menu** opens the drawer over the page, the focus on the page shown; **Close
  menu** (first in the drawer), Escape, a tap on the shade beside it, or a page
  chosen in it closes it. While it is open nothing behind it can be reached -
  Tab goes round inside it - and the page's messages are still said.
- **The keyboard.** When a screen is drawn, and when a page is chosen in the
  rail, the focus goes to its heading - the screen's name - so a screen reader
  says where the person is; the browser tab's title names it too ("Security -
  Awareness & Remediation Portal"). **Skip to content** is first in the page's
  Tab order (Shift+Tab from a screen's heading goes back through the rail to
  it): it moves the focus past the rail to the page and leaves the address as it
  is. Every button, link, scroll box and text field the keyboard reaches shows
  the same ring in the accent colour, and a text field's border turns that
  colour too. A table
  wider than the window scrolls inside its own box, which the keyboard reaches
  and scrolls with the arrow keys.
- **The theme.** Dark or light as the system's setting says - also when that
  changes while the page is open - until the person chooses with the **Dark
  mode** switch. The choice is kept in that browser (`portal_theme`; nothing of
  an account is kept there); a browser that keeps nothing holds it for that
  page only.
- **Messages.** What a person must act on - a refusal, a failure - is said in a
  line at the top of the page and stays there until the next message or page;
  what a button started and was refused is said under that button too, with
  the focus left where it is - brought into sight when the button is in the
  window as the refusal comes; a person who has scrolled away is not pulled
  back. Short news comes as a note at the
  foot of the window, the newest on top, three at most: "Syncing with
  PhishAwareness...", and what many changes did - on their page ("Settings
  saved.", "Policy acknowledged."; where the page cannot be read again after
  the change, its failure card says it instead) or when it was left before the
  answer came. Each stays until its **×** button ("Dismiss:" and the note's
  words, to a screen reader) is pressed, or until a fourth pushes the oldest
  out; "Syncing with PhishAwareness..." goes when the sync answers, and the
  account leaving the tab - a sign-out, or its sign-in ending - takes them all.
  When a sign-in ends while a change's answer is still on its way, what the
  change did comes as a note on the "You are signed out" screen and goes when
  **Sign in again** or **Forgot password?** is pressed; it is shown nowhere
  else - not after **Sign out**, not on another account's screen or a link
  page. A screen reader hears each note's words once. F8 takes the focus to the
  newest note's Dismiss - not while the phone's menu or a dialog is open - and
  a screen reader hears "Press F8 to reach Dismiss." after the first note of
  each sign-in said where F8 can reach it - not one said while a dialog or the
  phone's menu is open. A Dismiss pressed from the keyboard, or by a screen
  reader, puts the focus back where it was before, or on the screen's heading;
  pressed with the mouse or a finger, it does the same without moving the page. In a window 480 px tall or less (a
  phone held sideways, a page zoomed to 400 %) the notes are in the page's
  flow, after its content, where they cover nothing; a new one can then be out
  of sight until the page is scrolled to its end or F8 is pressed.
- **Installing.** The portal can be installed as an app of its own where the
  browser offers that, from its manifest (`static/manifest.webmanifest`: the name
  "Awareness & Remediation Portal", and "Awareness" under its icon; the icons
  under `static/icons/` are the console's, the same mark). **There is no offline
  mode:** the portal has no service worker. Its server tells the browser to
  check the page, its scripts, its style sheet and its manifest with it before
  each use (`Cache-Control: no-cache`) - its fonts and icons carry no such
  header and are kept as the browser chooses - and never to keep its answers
  (`no-store`); a page already open says that a request failed ("The portal
  did not answer - try again."). A page of an account that the browser keeps
  in its back-forward cache - left for another site, then come back to with
  Back - comes back covered: "Checking your sign-in" hides it, all but the
  code to go on when the server asks for it, until the server confirms that
  the person is still signed in; only then - and only while the page is in
  sight - is it shown as it was, and a sign-in that ended meanwhile shows
  "You are signed out". A value shown only once - an authenticator app's key,
  recovery codes - is not shown again: a line in its place says how to get a
  new one, and takes the focus when the page is shown again (the sentence that
  asked to scan the new app's QR code goes with it); the set-up of a sign-in
  and a link's page
  are not shown again at all ("This page was left", with "Start again"; a
  link's page says to open the link in the e-mail again), and an answer that
  was on its way when they were left shows nothing - a set-up it finished is
  signed out again at once, and the cover then says that its recovery codes
  were never shown and how to make new ones; while that sign-out does not
  work (it is tried again), the cover also says that this browser is still
  signed in to that account. A sign-in not finished can still
  be taken up again in that browser until its time ends (30 minutes while
  two-step sign-in is being set up) - by "Start again" or by loading the
  portal, by anyone at that browser - and its set-up shows the same key.
  With the server stopped, or no answer within 10 seconds, it
  stays hidden, says that the sign-in could not be checked and offers "Try
  again" (not said while the code to go on is asked for: that question is the
  server's answer); a reload shows the browser's own error page.
- **Accessibility.** How both apps were tested, what was not, and the known
  limits: `docs/ACCESSIBILITY.md`.

---

## 3. Employee lifecycle (state machine)

A `PortalUser` moves through four states:

```
  register
     │  (map to PhishAwareness, assign mandatory onboarding)
     ▼
 ONBOARDING ──(all onboarding modules passed)──► ACTIVE
     │  (all passed, a remediation module open)    │  push Moderate floor to PA
     ├─────────────────────────────────────────────┤
     ▼                                              ▼
 REMEDIATION  ◄──(High/Critical, or new policy)── (sync)
     │  (remediation modules cleared)
     ▼
 ACTIVE  ──(stuck High/Critical past tolerance)──► FLAGGED
                                                     │  set in-person mark in PA
                                                     └► raise ticket to ticketing system
```

* **ONBOARDING** - the account exists but access is provisional; the person must
  finish the mandatory awareness module(s) first. Somebody who signs up while no
  onboarding module is active waits, and the first sync after you make one gives it
  to them.
* **ACTIVE** - onboarding done; a Moderate baseline floor is held in
  PhishAwareness until real behaviour supersedes it.
* **REMEDIATION** - has outstanding remediation (from a failure or a new policy).
  It can come straight after onboarding (the floor is pushed either way): when
  onboarding ends with a remediation module open - one given while onboarding,
  or the next on the ladder when the floor write's answer shows a phishing
  failure (section 4).
* **FLAGGED** - has been elevated too long; in-person awareness is required and a
  ticket has been raised. Clears automatically if the person recovers below High.
* **DEPARTED** - has left the organisation. The account is closed at the next sync:
  every sign-in ends and none is possible, and the training history stays. It is
  closed when PhishAwareness says the person is departed, and when they were removed
  from the staff list there.

A person whose address was changed in PhishAwareness is on the staff list under the
new one and keeps the old account; the Activity page names the new address once.
When more than half of the accounts are missing from the staff list, the sync closes
none of them, because that is what the wrong tenant ID looks like. The same rule means
that a portal with one account never closes it by itself. If those people did leave,
add them to the staff list again and mark them as departed.

When a closed account opens again, its old password and authenticator no longer work,
because the address may belong to a new colleague by then. The mailbox gets a notice
that says what to do: choose **Forgot password?** on the sign-in page, then set two-step
sign-in up again. Finished training stays. If the address has a new staff record in
PhishAwareness under another name, the account counts as a new person's, and the
onboarding and the policy acknowledgements start again as well. A new record under the
same name, which everybody gets when a roster is deleted and imported afresh, is only
linked: nobody has to do anything.


---

## 4. The remediation / escalation policy

The engine (`portal/app/remediation.py`) is idempotent and safe to run
repeatedly; the background loop and the admin "Run sync" button both call it.
After **Run sync & escalation now** the portal says what the sync did - as a
note when all was done; when something is left to do, in the line at the top
of the page, which stays: how many are not on the staff list, how many
PhishAwareness could not be asked about, and how many could not be synced. A
person for whom a text holds a NUL character (0x00), which the portal cannot
store, is passed over and everyone else is synced; the line then says why, in
the server's own words ("A text for them holds a NUL character (0x00), which
cannot be stored or used - the server log says where.").

| Trigger | Condition | Automatic action |
|---|---|---|
| **Sign-up** | New account created | Ensure a PhishAwareness employee exists; assign onboarding module(s); status -> ONBOARDING |
| **Onboarding complete** | All onboarding assignments passed | Push **Moderate floor** (default HRS 35) to PhishAwareness; status -> ACTIVE - or, when the floor write's answer shows a phishing failure (the next row's rule), the next remediation module and status -> REMEDIATION; REMEDIATION too while a module given during onboarding (after a phishing failure, for a new policy, or as an escalation) is still open |
| **Phishing failure** | On sync, and in the answer of a floor write, band is High/Critical AND (a new campaign was engaged with - a click or deeper: PhishAwareness's `campaigns_engaged`, counted at its last recompute with the scores, rose - OR the band worsened). Reporting a simulation, or only opening it, is no failure | Assign the next remediation module on the ladder; status -> REMEDIATION |
| **New/updated policy** | Admin publishes a policy with *trigger remediation* on | Assign a remediation module to everyone; require acknowledgement; status -> REMEDIATION |
| **Stuck elevated** | Band stays High/Critical >= `inperson_after_days` | Set **needs-in-person-awareness** in PhishAwareness; raise a **ticket**; status -> FLAGGED |
| **Recovery** | Band drops to Low/Moderate | Clear the in-person mark; status -> ACTIVE |

**The count comes with the scores.** PhishAwareness counts the campaigns
engaged with when it recomputes the scores - Recompute, the portal's floor
write, or its own step once a night - together with the HRS, the band and the
campaigns scored: a click shows at the first sync after that recompute, as the
band does.

**Back from leave.** PhishAwareness keeps no score for somebody who has left, and
stores one again at its next recompute. Until then the portal keeps what it last
knew of a person who is back: the band, the in-person mark and the FLAGGED status. It
gives no module and clears no mark in that time.

**The floor write's answer is judged too.** When the portal writes a floor -
at the end of onboarding, or at a sync that pushes a floor that did not
arrive - PhishAwareness recomputes the whole organisation and answers with the
person's new scores, which can hold a click no sync has seen yet. The portal
judges that answer by the same rule before it keeps it; the band the floor
itself sets (a score held at the floor) is no failure - the default floor, 35,
is Moderate; an administrator's floor of 50 or more is High.
A sync judges by the floor PhishAwareness says it holds, the same way.
PhishAwareness stores a floor before it recomputes, so when a write's answer is
lost - a large organisation's recompute can outlast the portal's wait - the
floor may be there all the same (the server log says the floor "may have been
stored - the next sync looks"), and the next sync, the first to see it, takes
the band it sets for no failure either.

**When the count of campaigns engaged with is not known** - at an account's
first sync after the portal's Phase 9b upgrade, for a person whose scores
PhishAwareness stored before its own upgrade (it sends no count for them until
its next recompute), or with a PhishAwareness from before it, which does not
send the count - the sync takes a new campaign *scored* (one with any event, a
report or an open too) as a failure, as the portal did before. Once
PhishAwareness sends the count, the portal keeps it and goes by it from the next
sync.

**The look where the count first arrives - or stops.** At the one sync - or
floor write's answer - where an account's count of campaigns engaged with
first becomes known (none kept, a count sent), a band that climbed is no
failure. That look always comes after PhishAwareness's first recompute under
the version that stores the count, and that recompute also applies the 180-day
half-life, which alone lifts some people a band with nothing new done (a lone
Tier-3 click and submission 60 days old: 45.4, Moderate, at 90 days; 57.1,
High, at 180). The same holds the other way, at the look where a count kept
stops arriving (none sent): PhishAwareness restored to the copy its upgrade
kept, or on its old version again, puts the 90-day scores back, which lift
others a band - keep the new portal then; one rolled back with PhishAwareness
takes those bands for fresh failures. A new campaign scored is still a failure
at either look, as above; the in-person clock starts as for anyone High or
Critical; from the next look on, a band that climbs is a failure again. What
the first look passes over is lost, not put off: a deeper step on a campaign
already scored - a click on a simulation only opened or reported, a password
given after a click - made between the last recompute under the old version and
the first under this one raises the band but adds no campaign scored, and the
count kept from that look on already holds it, so no later look gives it a
module either (the in-person clock still runs).

**Upgrade the portal first** - and let it see one recompute of the old
PhishAwareness before PhishAwareness is upgraded: upgrade the portal; press
**Recompute** on the old PhishAwareness and let the portal sync once; then
upgrade PhishAwareness. The portal's first look at the new version's scores
then holds only the half-life's change and what was done in the minutes of the
upgrade. A portal still on its old version when PhishAwareness first recomputes
after its upgrade - its nightly step catches up soon after it starts - takes
every band the new half-life raised for a fresh failure, and gives each such
person a module "after a phishing failure". Upgrading both together, the old
portal stopped before the new PhishAwareness starts, avoids that wave but not
the loss above.

**The remediation ladder.** Remediation modules carry a `level`. A first failure
assigns level 1 (e.g. *Spotting Phishing Emails*); a repeat failure, once level 1
is completed, assigns level 2 (*Advanced & Targeted Phishing - Extended*). If a
persistent re-offender exhausts the ladder, the deepest module is re-assigned.
This is the "same videos -> new videos -> extended videos -> ..." progression.

**Why a floor, not a score.** The portal never *writes a score*; it writes a
**floor** - a value the HRS is held at-or-above. A new hire with no simulation
history would otherwise read Low (0). The Moderate floor says "unproven, treat as
Moderate" until real behaviour produces a higher score, at which point the real
score wins. The floor only ever raises, never lowers, an HRS.

---

## 5. Training content (non-skippable lessons + exams)

A **Module** is an on-page lesson (authored HTML) with an optional embedded video
and an optional link to an external open-source resource, followed by an exam.

* **Non-skippable** is enforced on the **server**: the client sends periodic
  "watch" heartbeats; the server accumulates `watched_seconds` (capped per beat)
  and refuses to accept an exam until `watched_seconds >= min_seconds`. This can't
  be bypassed from the UI alone.
* **Exams** are multiple-choice with a configurable pass threshold (default 70%).
  A module is only **completed** when the dwell is satisfied *and* the exam is
  passed; every attempt is recorded. After a pass the right answers and any wrong pick are marked in words (not
  by colour alone), with their explanations; the result stays on the screen until the employee moves on. A miss
  marks no answer and says why: "The right answers are shown once you pass."

**Seeded open-source content.** The library ships with authored lessons that link
to real, free resources, so an org can start immediately and swap in its own:

| Module | Kind | Free resource referenced |
|---|---|---|
| Security Awareness Essentials | onboarding | CISA Cybersecurity Awareness & Training |
| Spotting Phishing Emails | remediation L1 | NCSC phishing guidance |
| Advanced & Targeted Phishing (Extended) | remediation L2 | SANS **OUCH!** newsletter |
| Acceptable Use & Data Handling Refresher | policy | Open-source SCORM catalogue (RansomLeak) |

Admins can create modules (including a YouTube-style embed URL and their own
exam questions) from the **Modules** screen, so SCORM/xAPI or hosted-video
content can be plugged in without code changes.

---

## 6. Policies and acknowledgements

Admins publish a policy as text (at most 100,000 characters, its markup
included - as a module's lesson) or by **uploading a document** (PDF/DOCX/...).
Each active policy that requires acknowledgement becomes an outstanding
obligation for every employee until they explicitly agree. Publishing a policy
can also **trigger remediation** (assign a chosen module to everyone), which is
the "org uploads a new document -> everyone re-trains" flow.

An uploaded document is downloaded from the policy's card, before and after the
employee agrees to it. When its file is not on the server any more, the card
says so and nobody can agree to it (the server refuses that too), and the
administrators' list marks it **file missing**: retire it and upload the
document again. The files lie in `data/policies/` under the folder the portal
is started from (`portal/`) - copy that folder together with `portal.db`.


---

## 7. PhishAwareness integration contract

The portal authenticates to PhishAwareness with a **per-tenant service
token** (header `X-Portal-Token`) and calls a dedicated, additive API
surface added to PhishAwareness for this purpose
(`backend/app/api/routes_portal.py`), all under
`/api/v1/tenants/{tenant_id}/portal`. Generate/rotate the token from
PhishAwareness's Manage -> Integration screen (`portal_service_token`);
the token is scoped to exactly this router - unlike an operator/admin session,
a leaked token can't reach campaign launch, roster, or user management.

| Method + path | Used for |
|---|---|
| `GET  /portal/employees` | Pull every employee's current HRS/band + portal marks |
| `GET  /portal/employees/by-email?email=` | Resolve one employee (the join key) |
| `POST /portal/employees/ensure` | Find-or-create an employee by email on first sign-up |
| `POST /portal/employees/{id}/risk-floor` | Set/clear the **baseline floor** (`{value}`) |
| `POST /portal/employees/{id}/inperson-flag` | Raise/clear the **in-person mark** (`{on, reason}`) |

On the PhishAwareness side these three writes are additive `Employee` columns
(`risk_floor`, `needs_inperson_awareness`, `inperson_reason`, `inperson_since`),
a scoring hook that applies the floor during `score_tenant_from_db`, and the
`needs_inperson_awareness` badge surfaced on the dashboard. A migration
(`c3d4e5f6a7b8`) adds the columns; nothing else in the platform changed.

The portal client (`portal/app/pa_client.py`) sends the configured service
token on every call - no login step, no cached/refreshed session token for
this automation path. If PhishAwareness is unreachable, portal features still
work (sign-up, training) and mapping/pushes are retried on the next sync - the
services are loosely coupled by design.

---

## 8. Ticketing integration (outbound)

When someone is flagged for in-person awareness, the portal POSTs a neutral JSON
envelope to a webhook the org configures (Ticketing screen). The portal **only
sends information**; the org maps it into a Jira issue (or anything else) via
their own automation. Every attempt is logged (payload, status, response).

```json
{
  "event": "inperson_awareness_required",
  "escalation_id": "0b8f3c1e-...",
  "source": "PhishAwareness Awareness & Remediation Portal",
  "generated_at": "2026-08-23T21:12:04Z",
  "severity": "high",
  "summary": "In-person security awareness required: New Hire",
  "employee": {"name":"New Hire","email":"newhire@demo.co","department":"Finance","job_title":"Analyst"},
  "risk": {"hrs":85.0,"band":"Critical","elevated_since":"2026-07-20T...","days_elevated":34},
  "reason": "Stuck Critical for 34 days despite automated remediation (HRS 85.0).",
  "recommended_action": "Schedule a mandatory in-person security awareness session; ...",
  "phishawareness_employee_id": "..."
}
```

Config supports an optional auth header (e.g. `Authorization: Bearer ...`) so it
works with authenticated inbound webhooks. The stored value goes to the server it
was saved for and no other: when you change the address to another host, port or
scheme, type the value again, or it is deleted. A **Send test ticket** button
posts a sample payload so integrators can wire and verify the endpoint before any
real escalation fires.

A ticket that the system refused, or that never reached it, is tried again
every hour. If the call was cut, or no answer came within 15 seconds, the ticket
may have arrived, so the portal does not send it again. The ticket log says so,
and somebody has to look in the ticketing system. Every try of one escalation
carries the same `escalation_id`, so your automation can drop a repeat.

---

## 9. Security and the measurement boundary

* **Defensive only.** The portal is training + remediation. It stores no lure
  content and no simulation credentials, and it cannot generate, send, or clone
  anything. It upholds the same §2 boundary as the measurement platform.
* **Least-signal coupling.** The portal<->PhishAwareness link carries exactly three
  writes (floor, in-person mark, ensure) and reads only scores - all metadata.
* **Auth separation.** Employees are the portal's own accounts (hashed with
  PBKDF2, never reversible); admins are verified against PhishAwareness on
  login - their password and the code of their authenticator app (or a
  recovery code) in one call, with one answer whichever of them is wrong; an
  account that has not set two-step sign-in up yet is told to do that in the
  console first. **Upgrade the portal together with PhishAwareness:** a
  portal from before two-step sign-in sends no code, so its administrators
  are refused ("incorrect email, password or code") until it is upgraded -
  a sign-in without a code is refused without being counted, so it locks
  nobody out. Too many wrong codes pause an account's code checks for a
  while (15 minutes at first, longer when it happens again within a day);
  at the portal that reads like any refused sign-in - "incorrect email,
  password or code" - until the pause ends (the sign-in page says so). Neither the password nor the code is ever persisted; the portal admin session's token
  that PhishAwareness hands back stays on this server (encrypted, never in the
  browser) so the portal can re-check and end it. Background automation
  authenticates separately with a narrowly-scoped, encrypted-at-rest service
  token (generated on the PhishAwareness side and pasted into Settings) -
  the portal never becomes a second place where an admin's real password
  lives, even transiently.
* **Server-side enforcement.** Dwell and exam gating are enforced server-side, so
  completion can't be forged by clicking around the UI.


---

## 9a. Two-step sign-in for employees (Phase 6c)

Every employee signs in with their password **and** a 6-digit code from an
authenticator app - there is no account without it and no switch to turn it
off (the same rules as the console's; `SECURITY.md` section 3 has the
details).

**Which app.** Any app that makes time-based codes: Google Authenticator,
Microsoft Authenticator, Aegis, a password manager that does codes. **Staff
without a work phone** can use a desktop authenticator app on their computer
(for example a password manager's code feature) - the portal only needs the
code; ask the IT team which app the organisation prefers.

**First sign-in (setting it up).** After the password the portal shows a QR
code: in the app, add an account and scan it (or type the key shown under it -
"Copy key" copies it without spaces), then type the code the app shows. The
app's entry is called **Awareness Portal**. Then the portal shows **ten
recovery codes**, once: copy them or download them as a text file and keep
them away from the phone - each signs you in a single time when the app is not
at hand. **My training** opens only after "I have saved them". Setting
up must be finished within 30 minutes (the page says by when); otherwise sign
in again with the password. If the app still has an "Awareness Portal" entry
from an earlier try that was not finished, delete it - its codes do not work.
Until the 30 minutes end, a sign-in not finished can be taken up again in that
browser, by anyone at it - by "Start again" on a page left, or by loading the
portal - and its set-up shows the same key.

**Every sign-in after that.** The password, then the app's current code (5
minutes; the page says by when). "Use a recovery code" takes one of the saved
codes instead - the page then says how many are left. Each code works once:
asked again within the same half minute, wait for the next code. Five wrong
codes end that sign-in; ten wrong codes in 15 minutes - or thirty in a day -
pause code checks for the account (15 minutes, longer each time it happens
again within a day); the page says until when. "Use another account" gives
the sign-in up. Reloading the page in the middle of a sign-in takes it up
where it was.

**Your own two-step sign-in** (the **Two-step sign-in** page, in the rail):

| You want to | Do this | You need |
|---|---|---|
| See how many recovery codes are left | Open the page | - |
| Ten new recovery codes (the old ones stop working) | **Make new recovery codes** | The app's current code |
| Move to a new phone / another app | **Change authenticator app**, scan the new QR code, type the NEW app's code | The old app's code - or a recovery code if the old phone is gone |

The new app's QR code works for half an hour and five wrong codes; after
that, or after **Cancel**, delete the half-added entry in the app and start
again. Changing the app ends your other sign-ins and gives you new recovery
codes. New codes are shown once - the other pages wait until "I have saved
them". Each change, and each sign-in with a recovery code, is emailed to you.

**Lost the phone AND the recovery codes.** An **organisation administrator**
of the portal resets the employee's two-step sign-in: **Employees** -> the
employee -> **Reset two-step sign-in**, and types a code from the
**administrator's own** authenticator app (PhishAwareness checks it on the
administrator's account - the proof that it is the administrator, now, and
not a portal left open). Operators see who has two-step sign-in set up (the
Employees list and page) but cannot reset it; nobody resets an account with
their own address. The reset removes the employee's authenticator and
recovery codes and signs them out everywhere; they are told by email, and at
their next sign-in they set it up again. A **password reset does not touch
two-step sign-in**, except on an account that has gone to a new staff record
(section 3).

**Activity.** Organisation administrators have an **Activity** page: the
newest 200 things that happened to employees' accounts - two-step sign-in set
up, changed or reset (and by whom), recovery codes used, sign-ins that ran out
of tries, code checks paused, accounts the sync closed. Changes of Ticketing and
Settings are listed there too, with the administrator who made them; a secret is
named and never shown.

**The upgrade.** The first start of a portal with this version signs every
employee out once, so that everyone sets two-step sign-in up at their next
sign-in instead of up to 8 hours later.

**The API the page uses** (JSON; a refused code answers `{detail, code}` plus
`tries_left` or `until`):

| Who | Endpoints |
|---|---|
| Employee, signing in | `POST /api/portal/auth/login` -> `{next: code \| set_up, expires_at, email}` - `GET /auth/login/state` - `POST /auth/login/code` - `POST /auth/totp/start` - `POST /auth/totp/confirm` (-> the ten recovery codes) - `POST /auth/login/cancel` |
| Employee, signed in | `GET /api/portal/two-step` - `POST /two-step/recovery-codes` - `POST /two-step/replace/{start,confirm,cancel}` |
| Organisation administrator | `POST /api/portal/admin/employees/{id}/reset-two-step` (the admin's own code) - `GET /api/portal/admin/activity`; `two_step` on every employee row |

---

## 9b. Sign-in alerts and the Security page for employees (Phase 7a)

The portal watches its employees' sign-ins the way PhishAwareness watches
its own (`portal/app/accounts/{devices,sign_in_watch,networks,wrong_passwords}.py`):

- **Emails to the employee** (the portal's own mail): a new device, a new
  network (none of the employee's sign-ins used it in 90 days), a device
  cookie copied to another browser, a sign-in that used up its tries, every
  pause of the code checks, a session used from another browser (it ends), 5
  wrong codes from a new network (the session ends), and - 15 minutes later -
  a sign-in that stopped after the password or a network pause never
  answered (one such email an hour; it lists at most 10, then how many more -
  and a session notes at most 10 networks it was paused on).
- **The code to go on:** a session used from a network it has not confirmed
  (and none of the employee's sign-ins used in 90 days) is paused (401
  `confirm_again`); the page asks for the code of the authenticator app once
  for every request that waits (`POST /api/portal/auth/session/confirm`) and
  then sends them again - except a change that carries a code (the employee's
  two-step changes, an administrator's reset of an employee's two-step
  sign-in, a Settings save with the administrator's code): the code for the
  network has used that code's time, so the page asks for the next one
  (N125). A request sent before the right code and paused after it goes again
  without a new question, and a tab still asking reads once more when it is
  shown again - the code typed in another tab ends its question too (FX16).
  The page sends only a complete code - six digits (of any script), white
  space aside, as the server reads it; anything else is not sent and no try
  is counted: the field says "Type the 6 digits your authenticator app shows
  now." - an empty field, or one of spaces only, asks for the code as before
  ("Enter the code from your authenticator app."). The check uses the
  browser's own list of decimal digits: a browser whose list is newer than
  the server's can send six digits of a script the server does not know yet,
  and they are refused as a wrong code - as before this check. A browser whose
  list is older than the server's holds back six digits of a script it does
  not know: nothing is sent and no try is counted.
  End, Forget and "This wasn't me" wait for the code too (only the sign-out
  does not): an employee without the phone signs out and in again with a
  recovery code, or asks an administrator - resetting their two-step sign-in
  (**Employees** -> the employee) signs them out everywhere. Administrators
  are asked the same way; their code
  goes through `POST /api/portal/admin/auth/session/confirm` to PhishAwareness
  (the portal keeps no copy of an administrator's key). An administrator says
  "This wasn't me" in the PhishAwareness console: its answers to the portal's
  admin sign-in and session checks (`/api/v1/auth/verify`,
  `/api/v1/auth/portal-session`) carry when (`reported_at`, with its clock
  `now`), and the networks of the administrator's portal sign-ins before it
  count as new again (the portal reads the time by its own clock).
- **The employee's Security page** (**Security**, in the rail; API
  `/api/portal/security`): this sign-in, the sign-ins waiting for a code
  (End), the devices of 90 days (Forget - it asks first, naming the device:
  its next sign-in counts as new, a sign-in running on it is not ended), the
  sign-ins and why each ended,
  what was noticed (a sign-in that can still get its code reads "waiting for
  its code"; once it cannot, "then the sign-in stopped" - the server says
  which, `waiting` on the event) and the wrong passwords per minute. **This wasn't me**
  ends every sign-in, stops the password (a one-hour link to choose a new one
  is emailed at once; one not sent puts the account on the administrators'
  Activity list as `wasnt_me_mail_failed`, and the signed-out screen says
  so, with "Forgot password?", which sends another), cancels the unused recovery codes, forgets every device and
  tells the administrators; the networks of the sign-ins before it count as
  new again (a session used from one asks for the code); the authenticator
  app stays.
- **The administrators** hear of the high-risk events (a copied cookie, a
  pause of the code checks, another browser, wrong codes from a new network,
  "This wasn't me") from PhishAwareness: the portal keeps an outbox row per
  event and its upkeep job delivers it to
  `POST /api/v1/tenants/{tid}/portal/security-alerts` (the service token),
  retrying while PhishAwareness is away or refuses it for anything but its
  roster (an employee no longer on it is the one alert given up). These events, sign-ins that stopped
  after the password and heavy guessing (20 wrong passwords within an hour)
  wait on the **Activity** page's "To review" list until an organisation
  administrator marks them reviewed (an optional note; `GET
  /api/portal/admin/activity/review`, `POST .../review/{id}/reviewed`). Once
  a day the portal's upkeep job gives PhishAwareness how many entries are new
  on that list - how many are high risk, about how many employees: numbers
  only - and PhishAwareness emails each of the organisation's administrators
  one summary with no link (`POST /api/v1/tenants/{tid}/portal/review-summary`,
  the service token; once a day per organisation). While the organisation's
  sign-in countries check is on, the summary also says when the portal has no
  country data, when the lookup service is ticked but the portal has none set
  up, or when its lookup service could not be asked the day before.
  When PhishAwareness is not told (away, older than the summary, or none of
  the administrators could be emailed), the entries are in the next day's
  summary - the log says so at once, then about once a day.
- A portal administrator's own sign-ins (devices, networks) are under
  Security in the PhishAwareness console (Account, in the side menu) - the
  Overview says so, and so does the sign-out screen when such a sign-in ends
  for a copied cookie or wrong codes. An employee's emails and sign-out
  screens name "the portal's Security page".

**Running it (ops notes).** The portal's upkeep thread (every 5 minutes,
started once the database is ready) sends the delayed emails (one the mail
server refuses is due again as long after as it has waited, 5 minutes to an hour, and
given up once its sign-in is a day old - an unfinished sign-in stays on the Activity
list; the log names its events), delivers the
outbox, writes the wrong-password counts and, once a day, deletes in batches
of 500 what is older than 90 days (sign-in events, devices, ended sessions
of both kinds with their networks, used / revoked / expired links - never
the audit log, the two-step tables or accounts). `PORTAL_UPKEEP` turns it
off (`0`, `false`, `no`, `off`) - only for the tests. Its repeating failures
(PhishAwareness away or refusing an alert, no service token or one it cannot
read - another `PORTAL_ENCRYPTION_KEY` -, a busy database, a step that fails)
are logged about once a day, each kind on its own (a new one at once); a
database error other than SQLite's busy or locked - a read-only database, a
full disk, a broken constraint - is logged by SQLite's name for it, without
the SQL or a traceback (a driver error SQLite did not name keeps its
traceback, the bound values hidden); a step that fails does not stop the others. The device cookie `portal_device` (`__Host-` in production)
serves both kinds of sign-in and stays at sign-out. Behind a reverse proxy,
set `FORWARDED_ALLOW_IPS` to the proxy's address (where: `SECURITY.md`,
section 6), or every employee comes from the proxy's network. A request with no
usable address goes on as from a known network (nothing to compare) - the log
says so once.

## 9c. Trusted countries (Phase 7b)

An organisation's administrators set its trusted countries in the
PhishAwareness console (Manage -> Settings, "Sign-in countries" - see
`docs/Administration.md`): Off, Alert or Block, 1 to 30 countries, the
organisation's time zone, and whether IPinfo Lite is asked too. The portal
keeps its own copy (`portal/app/accounts/trusted_countries.py`, read from
`GET /api/v1/tenants/{tid}/portal/sign-in-countries` by its upkeep job - a
change reaches it within 5 minutes; PhishAwareness notes when the portal last
read it, its setting page shows that time, and its daily summary says when the
portal has not read it for an hour), its own country data
(`portal/app/countries/`, `PORTAL_COUNTRY_DATA_DIR`) and its own lookup
service (`PORTAL_COUNTRY_LOOKUP`, `PORTAL_COUNTRY_LOOKUP_KEY`,
`PORTAL_COUNTRY_LOOKUP_DAILY_MAX` - the tick counts only where the portal has
one): an employee's sign-in never waits for
PhishAwareness. When PhishAwareness answers, in its own words, that it has
no such setting (HTTP 404 - one older than the portal, or no such
organisation), the copy stays for a day, then the portal is Off; the Settings
card says since when. Any other 404 (a proxy's page) keeps the copy, as any
other failure does.

- **What an employee sees.** With **Alert**, a sign-in from outside the
  trusted countries goes on; the employee and the administrators are emailed
  (each at most once a day per employee and country) and it goes on the
  Activity page's "To review" list. With **Block**, it is
  stopped once the password and the code were right: the page goes back to
  the password form and says "This sign-in is from outside the countries your
  organisation trusts. An administrator must approve it. Your administrators
  have been told - sign in again once they have approved it." - it never names
  the trusted countries. The code is used (a set-up of two-step sign-in made
  there is undone; a recovery code used there is spent, and the employee is
  told - by email, and on the page, which adds "The recovery code you typed
  is used up and will not work again."). The employee and the administrators
  are emailed (each at most once
  an hour per employee and country). *What to do:* ask an administrator - or
  sign in from a trusted network. A running session used from outside under
  Block is not signed out: each request is refused (401 `outside_country`)
  and the page says why in one alert line until a request from a trusted
  network goes through (the page goes by the order its requests were sent: a
  late answer to an earlier one changes nothing); a page opened there says the
  sign-in could not be checked. A device that signed in (or typed the code to
  go on) inside the trusted countries is not asked for the code again on
  another network inside them until the organisation's midnight.
- **The portal's administrators** are checked the same way - their sign-in
  by PhishAwareness (the page says its refusal as it came - and, when a
  recovery code was used up there, "The recovery code you typed is used up
  and will not work again." - and empties the password and the used code),
  their running session by the portal (their
  allowances are PhishAwareness's). They get no day trust: their devices are
  PhishAwareness's.
- **"Allow until" on the Activity page** (organisation administrators): an
  entry Block stopped - in any list: "Stopped: a sign-in from outside the
  trusted countries", "A signed-in account was refused on a network outside the
  trusted countries" for a running session, or "Let in by the registry files,
  then refused - ..." when the lookup service's answer came after the files had
  let it through - has **Allow until**: these countries only (preselected), chosen countries
  (1 to 30, by name or code) or all countries (your own code - checked by
  PhishAwareness, `at` "allow_any"), until the end of a day (a week on unless
  changed; from today to 30 days on by the organisation's days - the review
  list's answer carries its time zone, so the date field offers only those
  days), with a note; the entry
  is marked reviewed and the employee is emailed (`POST
  /api/portal/admin/activity/review/{id}/allow`). Nobody allows their own
  sign-in. With this portal's lookup service ticked, listed countries hold
  only for what both sources say: when the service places the network outside
  the trusted countries, in a country the allowance does not list, Block
  refuses the employee there - at the sign-in, or from their next request when
  its answer comes after the sign-in. An allowance wider than the entry is
  told to the organisation's
  other administrators through PhishAwareness FIRST - when it cannot be told,
  nothing is allowed, and the page says why: PhishAwareness did not answer,
  could not email them, or refused (then check the PhishAwareness connection
  under Settings and sign in again).
  PhishAwareness tells at most 20 wider allowances of an
  organisation in 24 hours (past that, nothing is allowed - "These countries
  only" still is); the same one again within the hour is not told twice and
  is allowed - unless it was removed meanwhile: then it is told again (FX80,
  FX111 - also when the organisation's time zone changed in between).
  A country entry says how it came - a sign-in's own check, a
  running session used from outside, or the lookup service's answer that came
  after the registry files let it through - in words of its own (as the
  employee's Security page). Each entry shows where its network was ("Where: ...", the
  lookup service's answer when it differs, with IPinfo's credit line "IP
  address data is powered by IPinfo" linked to https://ipinfo.io - in an
  email that names the service's answer, as plain text after the "From") and its
  active allowances ("Allowed from ... until the end of <the organisation's
  day> - by <who>."), each with **Remove** (it asks first; `POST
  .../review/allowances/{id}/remove`; the employee is told); the **Allowed**
  list (`?state=allowed`) holds every entry an allowance is active on.
- **The daily summary** (9b) also says, while the check is on, when the portal
  has no country data, when the lookup service is ticked but the portal has
  none set up, and how often its lookup service could not be asked the day
  before - once for each sign-in it could not be asked about, and once a day
  for each signed-in session's network, however many of that network's
  questions went unanswered. The Settings card says the first too, as an
  alert: with Alert or
  Block saved and no country data on this portal, the saved setting checks
  nothing here until data arrives. The two new kinds (`outside_country`, `blocked_country`) reach
  the administrators at once through PhishAwareness (N12).
- **On the employee's Security page** the two new kinds read in words of their
  own - "Signed in from outside the countries your organisation trusts" and
  "Stopped: a sign-in from outside the countries your organisation trusts", or
  how it came (the signed-in account used or refused on a network outside
  them, or the lookup service's answer that came after the registry files let
  it through) - with where the network was ("Where: ...", the lookup service's
  answer when it differs, with IPinfo's credit line) and the countries that
  were outside.
- **The Settings card "Sign-in countries"** (organisation administrators and
  the super administrator; read-only - the setting is changed in the
  console; `GET /api/portal/admin/sign-in-countries`) shows the copy this
  portal holds: the mode, the trusted countries, the time zone, when it was
  read (never read: the portal checks no sign-in by country), since when
  PhishAwareness has had no such setting and until when the copy stays; the
  viewer's address as THIS portal sees it (the lookup service's answer too
  when the setting uses one here; a private network with the
  `FORWARDED_ALLOW_IPS` hint); this portal's own switch when it is off or
  has a value it does not know; and whether this portal has a lookup service
  of its own, with IPinfo's credit line.
- **Ops notes:** the portal fetches the registries' file itself (HTTPS to
  `ftp.ripe.net`, `PORTAL_COUNTRY_DOWNLOAD`; without internet `python -m
  app.countries import <file or folder>` - the backend's folder may be shared);
  `PORTAL_SIGN_IN_COUNTRIES=off` makes every organisation Off on this portal
  (the emergency switch - PhishAwareness's own switch does not reach the
  portal; any value but on or off is taken as on, said in the log at the
  start and on the Settings card); `PORTAL_DEV_LOOPBACK_COUNTRY` is for development
  only. Behind a reverse proxy set `FORWARDED_ALLOW_IPS` to the proxy's
  address - **never `*`** (any client could then choose its own address).
  `SECURITY.md`, section 6, says where to set it.

## 10. Data model (portal database)

| Table | Purpose |
|---|---|
| `portal_users` | Employee accounts + cached PA snapshot (`pa_employee_id`, `last_hrs`, `last_band`, `last_campaigns_scored`, `last_campaigns_engaged` - the counts the sync compares -, `elevated_since`, `inperson_escalated`, `status`) |
| `modules` / `questions` | Training modules (lesson, dwell, thresholds) and their exam questions |
| `assignments` | A module assigned to a user, with server-tracked `watched_seconds`, attempts, best score |
| `exam_attempts` | Every exam submission (score, pass/fail, answers) |
| `policies` / `policy_acks` | Published policies and per-user acknowledgements |
| `ticket_config` / `ticket_log` | Outbound webhook config (singleton) and a log of every ticket attempt |
| `settings` | Singleton: PA connection + escalation parameters (overrides `.env` defaults); the copy of the organisation's sign-in countries setting, when it was read, and since when PhishAwareness has had none (Phase 7b) |
| `portal_sessions` | Server-side sign-ins (employee or admin): keyed hash of the token, idle / absolute times, where from, why ended; an admin's PhishAwareness session token (encrypted) and which PhishAwareness it is at (`pa_base_url` - the token goes nowhere else); an employee's unfinished sign-in (its stage and wrong-code count) |
| `portal_user_totp` | An employee's authenticator key (encrypted), the last code step used, a key waiting to replace it, wrong-code counts and pauses |
| `portal_recovery_codes` | An employee's recovery codes - SHA-256 hashes only, each used once |
| `portal_audit_log` | What happened to employees' accounts (two-step sign-in set up, changed, reset; recovery codes used; guessing traces) and each change of Ticketing and Settings - no foreign keys, so it outlives the account; the Activity page |
| `portal_sign_in_allowances` | "Allow until" on the Activity page (Phase 7b): whose, from which countries (none: all), until when, given and removed by whom, on which entry - deleted 90 days after it ended |
| `portal_network_countries` | The lookup service's answers (Phase 7b): a network (a /24 or /48) and the country it gave - used for a day, deleted after 7 days |
| `portal_country_lookup_days` | The lookup service's questions per UTC day (Phase 7b): how many were asked and how many could not be - deleted after 90 days |

The database runs in SQLite's rollback-journal mode, and every connection
sets `PRAGMA secure_delete = ON`: a delete overwrites the row where it lies -
its table cell, its index entries, the pages it frees - with zeros, and once
it is committed those zeros are in `portal.db` (the journal is deleted at
the commit). What can still hold a deleted row - an earlier copy that
SQLite's own page rebuilds left in an unused part of a page (measured: 23 of
1,500 rows deleted from a busy table), what was deleted before this version,
a copy of the file - is in SECURITY.md, section 5 ("Deleted data in the
SQLite files"), with how to make a VACUUM.

---

## 11. Running and a demo walkthrough

1. `Start-PhishAwareness.bat` (root) starts the API, web console, portal, and
   GoPhish, and opens the console and the portal.
2. In the **console** (`:5173`): create the demo org and sign in.
3. In the **portal** (`:8100`) -> **I'm an administrator**: sign in with the same
   operator email/password and the code your authenticator app shows (the
   console asked you to set that up at your first sign-in). This wires which PhishAwareness backend/tenant
   the portal points at. In PhishAwareness -> Manage -> Integration,
   generate a **Portal service token** and paste it into the portal's
   Settings screen, with the code your authenticator app shows in **Your
   code** (a change of the URL, the tenant ID or the service token needs
   your own code - PhishAwareness checks it; an organisation administrator
   can set only their own organisation's tenant ID) - this is what background
   automation actually authenticates with (not the login above). When the
   PhishAwareness you signed in through no longer answers (it moved), Settings
   cannot change the connection: the server operator sets the new one in the
   portal database's `settings` row (or clears it and sets `PA_BASE_URL`).
4. Portal -> **I'm an employee** -> *Create account* (the link to set the password
   arrives by email - in development, in the dev outbox), then sign in and set
   up two-step sign-in (section 9a): you are placed in onboarding.
   Complete the lesson (the exam unlocks after the dwell) and pass it - the
   portal pushes a Moderate baseline to PhishAwareness (visible on the console).
5. Back as admin, configure the **Ticketing** webhook (a test sink is provided:
   `portal/tools/webhook_sink.py`) and click **Run sync**. As people's scores
   rise in PhishAwareness, remediation is assigned; if someone is stuck elevated
   past tolerance, an in-person mark appears in PhishAwareness and a ticket fires.

---

## 12. Testing and verification

**Automated tests.**

* PhishAwareness backend: **93/93** pass, including dedicated tests for the
  portal hooks (floor raises but never lowers HRS, band recompute, in-person
  mark surfaced on the dashboard, RBAC).
* Portal: **26/26** pass against a fake PhishAwareness, proving onboarding->floor,
  failure->remediation, policy->remediation+ack, and stuck->in-person+ticket, plus
  the non-skippable dwell gate, admin auth, secret encryption, and the
  service-token client.

**Live end-to-end** (both services running, real HTTP):

| Step | Result |
|---|---|
| Admin delegated login | Tenant id correctly derived from PhishAwareness |
| Employee sign-up | Employee created in PhishAwareness via `ensure` |
| Onboarding completed | Floor **35 / Moderate** pushed to PhishAwareness |
| Risk raised to Critical -> sync | Remediation assigned; **in-person mark set in PhishAwareness** |
| Stuck-elevated escalation | Ticket POSTed to the webhook - **HTTP 200**, well-formed payload |

---

## 13. Limitations and future work

* **Single org per portal instance.** The portal connects to one PhishAwareness
  tenant. Multi-tenant portal hosting is a straightforward extension (scope the
  singletons per tenant).
* **Dwell is time-based**, not attention-based. For stricter proof-of-viewing,
  plug in a real SCORM/xAPI player (the module already carries an embed URL) and
  record completion from the Learning Record Store.
* **Ticketing is fire-and-forget.** The portal logs the send and the response but
  does not track the downstream ticket's lifecycle - by design ("we only send
  info; the org integrates it as they wish").
* **Service credential storage.** ~~The automation credential is stored like
  any integration secret~~ - resolved: automation now authenticates with a
  narrowly-scoped, rotatable service token instead of a stored operator
  password, encrypted at rest. A hardened deployment would still move the
  key material (`PORTAL_ENCRYPTION_KEY`) to a secret manager rather than an
  env var.
