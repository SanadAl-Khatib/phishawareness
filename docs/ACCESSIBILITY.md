# Accessibility - the console and the portal

*PhishAwareness: the operator console (`frontend/`) and the page of the
Awareness & Remediation Portal (`portal/app/static/`). Written in Phase 8, on
5 December 2026, from the project's own record of its tests, its reviews and
its looks in a browser.*

## 1. The aim

Both apps aim at WCAG 2.2, level AA: every screen usable with a keyboard alone
and with a screen reader, readable in the dark palette, the light one and a
contrast theme, and nothing cut off or scrolling sideways at 320 px wide. This
page does not claim that the aim is met in full. It says what was tested, what
was not, and what is known to fall short.

## 2. How it was tested

### 2.1 In the test suites

Both apps' screens are drawn in jsdom - a browser's document, without the
drawing - by Vitest. The continuous integration runs these tests on every pull
request and every push to the main branch (`.github/workflows/ci.yml`).

- **axe-core on every screen**, in both palettes, as each is drawn: every view
  and dialog of the console - the sign-in card, the Overview, People, Trends,
  Manage's five tabs, To review, Account, Organisations, a department viewer's
  views, Campaign alerts, Search, the dialogs, a person's details, the phone's
  open drawer and the folded rail (`frontend/src/AxeEveryScreen.test.jsx`;
  filled with data, and the signed-out screens: `frontend/src/AxeFilled.test.jsx`);
  every screen of the portal's page - the start page, the sign-in cards and
  their steps, an account link's page, the employee's pages and a lesson, the
  administrator's pages, the end screens, the dialogs and the phone's open
  drawer (`portal/spa-tests/accessible-screens.test.js`). Every violation axe
  reports there fails the test; what it cannot decide without the drawing it
  leaves undecided, and the tests count only violations (below).
- **The keyboard.** The console's paths walked with the keyboard alone, end to
  end: a sign-in from the page's first focus, every view reached from the side
  menu and landing on its name, Manage's tabs, the phone's drawer, Search,
  Campaign alerts, a dialog in and out (`frontend/src/KeyboardPaths.test.jsx`).
  In both apps each part's own keyboard rules have tests of their own: the
  phone's drawer - the focus into it, Tab going round inside it, its ways out
  (`frontend/src/Drawer.test.jsx`, `portal/spa-tests/drawer.test.js`); the focus
  on each new screen's heading (`frontend/src/Shell.test.jsx`,
  `portal/spa-tests/focus-after.test.js`); one `h1` per screen and headings
  without a gap (`portal/spa-tests/headings.test.js`); the notes that stay until
  dismissed, and the way to their buttons - F8 in both apps
  (`frontend/src/components/ToastsF8.test.jsx`,
  `portal/spa-tests/toasts-f8.test.js`, `portal/spa-tests/toasts-stay.test.js`);
  a table - or the landing-page
  snippet - wider than a phone scrolls inside its own named box, which the
  keyboard reaches (`frontend/src/components/TableBoxes.test.jsx`,
  `frontend/src/components/IntegrationSnippetReached.test.jsx`,
  `portal/spa-tests/tables.test.js`).
- **Colour contrast**, in both palettes, computed from each app's style sheet:
  text at least 4.5 : 1 against what it sits on, the focus ring and a field's
  edge at least 3 : 1 (`frontend/src/contrast.test.js`,
  `portal/spa-tests/palettes.test.js`).
- **A contrast theme** (Windows' forced colours): each state that a colour alone
  would tell is told again in the system's own colours
  (`frontend/src/forcedColors.test.js`, `portal/spa-tests/forced-colours.test.js`);
  and **reduced motion** stops the portal's drawer from sliding
  (`portal/spa-tests/reduced-motion.test.js`).
- **What jsdom cannot judge.** It draws nothing, so in these tests axe does
  not judge colour contrast as drawn, the size of a target, whether a box that
  scrolls can be reached, or whether a control's name holds the words it shows
  (Label in Name, WCAG 2.5.3). The contrast tests check the colours
  themselves, and the rest was looked at in a real browser (2.2) - where axe
  found two violations the suites had passed: the landing-page snippet's box
  on Manage > Integration at 320 px, which the keyboard could not reach, and
  the two choice cards of the portal's start page, whose names held only their
  titles, not the line under each (Label in Name - the audit's Lighthouse had
  listed it too). Both are fixed since.

### 2.2 In a real browser

An audit measured both apps before Phase 8 changed anything (28 November 2026),
and seven looks followed its rounds (28 November, twice on 29 November, twice
on 5 December, and twice on 6 December). The audit and the first six looks used
Google Chrome on Windows (version 158 in the audit, the fourth look and the
fifth) through its developer tools, every person in a browser context of their
own; the seventh used the desktop app's own browser pane (below):

- the screens at 320, 360, 768, 1024 and 1440 px wide, and at the widths where
  the side menu folds and where it becomes a drawer, in both palettes - each
  measured for sideways scrolling and for anything cut off;
- axe-core 4.14.0 in the real pages, in both palettes - in the audit in the
  console's only (the portal's security policy refuses an outside script),
  from the second look on in the portal's too, put in by the developer tools
  with its policy left as it is; and Lighthouse 13.6.0 in the audit, the first
  two looks, the fifth and the sixth;
- the keyboard, with real keys: the skip link, the focus after a sign-in and
  after a page change, the side menu and its fold, the phone's drawer, the
  dialogs, the tables' scroll boxes, the notes that stay - their Dismiss, and
  the console's Undo and F8;
- what a screen reader would get - names, roles, live regions - read from the
  browser's accessibility tree;
- emulated by Chrome: a contrast theme (forced colours), a touch phone (360 x 740
  px with a coarse pointer, for the console), a slow and a missing network,
  motion not reduced (the computer itself reduces it), and short windows -
  740 x 360 px, a phone held sideways, and 320 x 228 px, a page zoomed to
  400 %.

The fifth look (5 December) walked the round's fixes again - the fourth look's
ten defects were fixed - and found five new ones, all fixed since. It
measured the notes that stay in those short windows, found that Chrome offers
to install both apps (its install event fired; neither was installed), and
applied the console's print rules on screen to a page with notes shown. On the
29 desktop screens the audit had measured, it ran Lighthouse and axe again:
Lighthouse's accessibility score was 100 on each (86 to 100 in the audit), and
axe found one rule broken - on that start page.

The sixth look (6 December) walked the last round's fixes: the fifth look's
five defects were fixed, and it found one new small defect, fixed since - in the
console, an account link pasted into the address bar while the search was open
took over, and when its page was cancelled the search came back open, emptied
of what was typed. It walked the console's Back and Forward under its dialogs,
the notes in short windows in both apps, F8 to a note's Dismiss at 320 x 228
px, the portal's text fields' focus ring on one form in both palettes and a
contrast theme, and the refusal both apps give a text that holds a NUL
character, said where a refusal is said. With the servers stopped, Back to the
portal from another site showed its page as it was, from the browser's
back-forward cache - the administrator's page with its data (the console is
kept in that cache too: seen with its server running) -, Back and Forward
between the console's own pages still drew them, every read failing, and a
reload showed Chrome's own error page in both apps. It made the eight
phone-sized Lighthouse runs of the audit's ten that the fifth look had left,
and ran eight desktop screens again. In its table (BEFORE is the audit's, AFTER
the look's; B5 is the fifth look, and the last column names the report in the
project's record) Lighthouse's accessibility score is 100 on every row - no
score fell - and axe, run again on the portal's start page and on Manage >
Integration at 320 px, found no violation. It did not walk: the keyboard alone
through every screen, the second palette at every width, the signed-out
screens, the dialogs and drawers, the console's administrator, operator and
department viewer, the portal's link pages, and ten of the round's points its
time did not reach (its record lists them).

| App | Screen | Mode | Preset | BEFORE (28 Nov) | AFTER (6 Dec, `ff0c526`) | Source of AFTER |
|---|---|---|---|---|---|---|
| console | Sign-in card | navigation | mobile | 100 / 77 | 100 / 81 | `console-signin-mobile/` |
| console | Overview | snapshot | mobile | 100 / 100 | 100 / 100 | `console-overview-mobile412/` |
| console | Trends | snapshot | mobile | 100 / 100 | 100 / 100 | `console-trends-mobile412/` |
| console | Manage - Campaigns | snapshot | mobile | 100 / 100 | 100 / 100 | `console-manage-campaigns-mobile412/` |
| console | Account (two-step + Security) | snapshot | mobile | 100 / 100 | 100 / 100 | `console-account-mobile412/` |
| portal | Start page | navigation | mobile | 98 / 77 | 100 / 81 | `portal-start-mobile/` |
| portal | Admin - Overview | snapshot | mobile | 98 / 100 | 100 / 100 | `portal-admin-overview-mobile412/` |
| portal | Admin - Employees | snapshot | mobile | 98 / 100 | 100 / 100 | `portal-admin-employees-mobile412b/` |
| console | People | snapshot | mobile | 94 / 100 | 100 / 100 | B5, 5 Dec (`browser_p8_after5.md` Part C) |
| portal | Employee - My training | snapshot | mobile | 98 / 100 | 100 / 100 | B5, 5 Dec |
| console | People | snapshot | desktop | 94 / 100 | 100 / 100 | `console-people-desktop/` (B5: 100 / 100) |
| console | Manage - Integration | snapshot | desktop | 89 / 100 | 100 / 100 | `console-integration-desktop/` (B5: 100 / 100) |
| console | Organisations (super admin) | snapshot | desktop | 100 / 100 | 100 / 100 | `console-organisations-desktop/` |
| portal | Start page | navigation | desktop | 98 / 77 | 100 / 81 | `portal-start-desktop/` (B5: 100 / 81) |
| portal | Admin - Modules | snapshot | desktop | 86 / 100 | 100 / 100 | `portal-admin-modules-desktop/` |
| portal | Admin - Settings | snapshot | desktop | 92 / 100 | 100 / 100 | `portal-admin-settings-desktop/` |
| portal | Admin - Activity | snapshot | desktop | 98 / 100 | 100 / 100 | `portal-admin-activity-desktop/` |
| portal | Employee - Security | snapshot | desktop | 98 / 100 | 100 / 100 | `portal-employee-security-desktop/` |

The seventh look (6 December) walked what the sixth had left. By keyboard
alone - every control in the order a Tab takes it, proven by real Tab,
Shift+Tab, Enter, Escape and F8 presses - it walked the console's twelve
screens as the super administrator at 1440 and 360 px, and its views as an
organisation administrator at 1440 px in the dark palette; the portal
administrator's seven pages at 360 and 1440 px, and the employee's five pages
and a lesson at 360 px; both rails, folded and unfolded, and both phone
drawers. It looked at the signed-out screens of both apps at 1440, 768, 360
and 320 px in both palettes, the console's five dialogs at 360 px, the light
palette at 1024, 768 and 360 px, and a text field's focus ring at 320, 768 and
1440 px in both palettes. Chrome's developer tools could not start, so it used
the desktop app's own browser pane (Chromium): one browser profile for every
person (each signed out, and the page's storage cleared, between people), no
network throttling (slowed or failed reads were staged in the page), no forced
colours and no touch, and the pane told the page of no change of width or
palette after it loaded. It found one new small defect, fixed since: at phone
widths, in the console's Manage > Campaigns, Tab could leave a focused status
control mostly outside its table's scroll box - never wholly hidden; now a
control the keyboard focuses in a table's box is brought wholly into its
sight, the box alone scrolling. It did not check: a screen reader, Firefox or
Safari; the console's
operator and department viewer; the employee's pages at 1440 px and the
knowledge check; the dialogs at 1440 px and the portal's dialogs; the two syncs
(nothing was connected); a mouse's press of a note when nothing had the focus;
and the points its time did not reach (its record lists them).

Since the seventh look (the user's Gate 2 choice G1), a page of either app that
the browser gives back from its back-forward cache is covered until the server
confirms the sign-in: a screen of its own with the app's name, the heading
"Checking your sign-in" and one sentence, heard; the code question, when the
server asks for it, shows above the cover. While the server does not answer -
or has not answered within ten seconds - the cover says so and offers "Try
again"; while the code question shows, it says nothing new - that question is
the server's answer. A value shown only once - an authenticator key, recovery
codes, a token - is not shown again after such a return, and a sign-in not
finished or a link's page is not shown at all: "This page was left", "Start
again" - its sentence says the way on (for a link's page: the link in the
e-mail again; for a set-up the server finished after the page was left: that
its recovery codes were never shown, and where to make new ones - and, while
signing it out again does not work, that this browser is still signed in to
it), and no code question shows above
it. In the console the cover's heading takes the focus as the page is left -
the code question's field instead, when it shows and holds it - and keeps it
while the page is covered, each of the cover's sentences heard once; when the
cover goes, the focus goes to the line that now says a value shown once is
gone, whenever one was (in Integration: the row's button, which that line
describes), and else back where it was; nothing hidden under the cover - a
dialog left open, the phone's menu - can be reached meanwhile by keyboard,
pointer or a screen reader. The console's cover is a dialog named by its
heading, and its sentence has a line of its own: at a return a screen reader is
told that sentence once (the line is written again a moment after the page is
back), and the heading as the dialog's name as it moves on in the cover - never
anything of the page hidden under it.

### 2.3 By reading the code

Accessibility reviews read the code of both apps against WCAG 2.2 after each
round of Phase 8, from 29 November to 6 December 2026; each review's findings
went into the next round of fixes. The re-review of 5 December found one point
of medium weight - in both apps, the notes that stay until dismissed could
cover most of a very short window, such as a phone held sideways or a page
zoomed to 400 % - and nine small ones. The medium point is fixed: in a window
480 px tall or less both apps put the notes in the page's flow, after its
content (section 4 says what that costs). The nine small ones are fixed too -
the portal's last two among them: F8 to reach a note's Dismiss, and three
failures said under the control pressed as well as at the top. The review of
those fixes (also 5 December) found ten small points: seven, all in the
console, are fixed, and three were sentences of this page, corrected here.
The last review (6 December) found one point of medium weight - in the
console, a dialog opened by a click in Safari (on a Mac or an iPhone) or in
Firefox on macOS gave the focus back to the view's name when it closed, not to
the button clicked - and six small ones; among them, each Copy button of the
console's Integration tab turned its word to "Copied" beside a line saying
so. Each is now named for what it copies -
"Copy webhook address", "Copy beacon address", "Copy Landing-page snippet",
"Copy New service token", and "Copy" with its secret's name for a value shown
once -, its word stays "Copy", and a line under it says what it did
("Copied."). All seven points are fixed in the code; none was seen in Safari,
Firefox or a screen reader (section 3).
The confirming review of those fixes (also 6 December) found that the medium
point's fix had worked only where the browser left the focus on the page body:
Safari and Firefox on macOS put it on the clicked button's nearest focusable
ancestor - the page's main region, a table's box, a dialog's box. Now the
clicked button is taken wherever the focus sits on something that holds it, in
both apps. It found three small points, fixed too: the portal's Dismiss now
follows both of the console's rules - a screen reader's virtual pointer counts
as the keyboard, and the focus never falls to the page body -, and in the
console each wait for a view's name has its own five seconds, and a line
already said is not said again. None was seen in Safari, Firefox or with a
screen reader.

## 3. What was not tested

- **A screen reader in a person's hands.** No look used a screen reader - NVDA,
  JAWS, VoiceOver or TalkBack - on either app; what a screen reader gets was
  judged from the accessibility tree and the code.
- **Speech input, voice control, switch access, a screen magnifier.** No look
  used them - such as Dragon, Windows Voice Access or Apple's Voice Control.
- **Other browsers.** Only Chrome was used: not Firefox (not installed on the
  computer the looks ran on), Safari or Microsoft Edge.
- **Real phones and tablets.** No real device was used; touch was emulated in
  Chrome, in the walks through the console.
- **Zoom at 200 % and 400 %, and text spacing.** Not checked as such; the
  320 px width and windows 360 px and 228 px tall stand in for 400 % zoom only
  in part.
- **A real contrast theme.** Windows' contrast themes were emulated by Chrome's
  forced colours, never switched on in Windows itself.
- **Printing.** Nothing was printed or seen in a print preview; the fifth and
  the sixth look only applied the console's print rules on screen.
- **Other keyboard layouts** and other languages than the computer's.
- **An installed app.** Chrome offers to install both apps; neither was
  installed, so no installed app was used.
- **A production build of the console.** The looks used its development server.
- **What an organisation adds, and what lies outside the pages:** a lesson's
  text and its video (whose captions and audio description are its
  provider's), a policy's file, the outside sites the seeded lessons link to,
  and the emails both apps send.

## 4. Known limits

- **Notes at a change of page.** The console takes its notes away when another
  page, organisation or account is shown; the portal keeps its notes from page
  to page until each is dismissed (a sign-out takes them all). The two apps
  differ.
- **Notes in a very short window.** In a window 480 px tall or less - a phone
  held sideways, a page zoomed to 400 % - both apps put their notes in the
  page's flow, after its content, where they cover nothing; a new note can
  then be out of sight until the person scrolls to the page's end (in both
  apps F8 also takes the focus there).
- **A note under a dialog** (the portal). A note that comes while one of the
  portal's dialogs is open is drawn behind it, and a screen reader is not told
  of it: everything outside an open dialog is out of its reach until the
  dialog closes.
- **The console's top bar in a short window.** In a window wider than 680 px
  the console's top bar stays at the top while the page scrolls, also when the
  window is short: on a phone held sideways its rows take a large part of the
  screen. The portal's bar scrolls away with the page in a window less than
  480 px tall.
- **A move refused under a dialog** (the console). Back, Forward or an address
  typed in while a dialog is open is put back without a word: the dialog keeps
  the focus, and a screen reader hears nothing of it.
- **Campaign alerts** (the console). When marking them as seen fails after the
  alerts were closed, nothing says so; they stay new, and their next opening
  marks them again - and says so if that fails while they are open.
- **After a missed knowledge check** (the portal) with attempts left, the
  result is drawn under the Submit button - on a narrow screen mostly below
  the window's foot - and nothing scrolls it into view; the focus stays on
  Submit, and a screen reader hears the result at once.

## 5. Telling the project of a problem

This is an academic project (Capstone 2): its repository names no address for
reports, as `SECURITY.md` (section 8) says of security. An organisation that
runs the apps should name a contact for accessibility beside its security
contact. A useful report says which app and which screen, the browser and its
version, the device, and what was used - a keyboard, a screen reader (which
one), zoom, a contrast theme.

## 6. Supported browsers

**Looked at:** Google Chrome on Windows - version 158 in the audit, the fourth
look and the fifth - in the audit and the first six looks of section 2.2: at
real widths, and in its emulation of a touch phone, a contrast theme, motion, a
slow or missing network and short windows; and the desktop app's own browser
pane (Chromium) in the seventh, at real widths.

**Not looked at:** Firefox, Safari, Microsoft Edge, and any browser on a real
phone or tablet. Nothing here says that they work or that they fail: no look
used them.

**What the code relies on.** These features set the floor - a browser without
one of them is not supported. They are named here without a version: check
them in the browser at hand.

- *Both apps:* the `inert` attribute (an open phone drawer or dialog keeps the
  rest of the page out of reach); `matchMedia`, followed while the page is open
  (`prefers-color-scheme` for the theme, and the widths of the fold and the
  phone's drawer); regular expressions with Unicode property escapes
  (`\p{Nd}`: a two-step code's six digits, in any script); and in the style
  sheets `:focus-visible` (the focus ring), the media features
  `prefers-reduced-motion` and `forced-colors`, `position: sticky`, `min()`,
  `inset` and `scroll-margin`.
- *The console:* `localStorage` - the account signed in is kept there (its
  address, role, organisation, department and when its sign-in ends; removed
  at a sign-out or when the server ends the sign-in), so without it the
  console cannot be signed in to; `Intl.ListFormat` (Search's field says what
  it searches), `Intl.DateTimeFormat` with `timeStyle` and `hourCycle`
  (24-hour times), `AbortController`, and JavaScript modules (its page loads
  its code as one).
- *The portal's page:* the `<dialog>` element with `showModal()` (its dialogs),
  `crypto.getRandomValues` (the page's token for its own actions),
  `TextEncoder`, and the DOM's `replaceChildren` and `toggleAttribute`.

**Used where the browser allows it:** `localStorage` for choices - the theme
and the fold in both apps, and in the console the organisation a super
administrator last opened and People's saved views (without it, a choice holds
for that page only); the portal's `sessionStorage` (a sign-in a tab left,
tried again at the next load); `navigator.clipboard` (a copy button that cannot
copy says so, and the key, the codes, an address, the landing-page snippet or a
secret's new value stay on screen to copy by hand); and, in
the console, `ResizeObserver` (the room kept for the notes is measured again
when they change size; without it, when the window does).

**Not needed:** `crypto.subtle` (the portal works out the SHA-256 it needs
itself, in `portal/app/static/js/core.js`), a service worker (neither app has
one) and `:has()` (neither style sheet uses it).
