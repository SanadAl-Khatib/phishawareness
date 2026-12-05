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
  dismissed, and the way to their buttons
  (`frontend/src/components/ToastsF8.test.jsx`,
  `portal/spa-tests/toasts-stay.test.js`); a table - or the landing-page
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
  on Manage > Integration at 320 px, which the keyboard could not reach (fixed
  since), and the two choice cards of the portal's start page, whose names
  hold only their titles, not the line under each (Label in Name - the
  audit's Lighthouse had listed it too; being fixed as this is written).

### 2.2 In a real browser

An audit measured both apps before Phase 8 changed anything (28 November 2026),
and five looks followed its rounds (28 November, twice on 29 November, and
twice on 5 December). Each used Google Chrome on Windows (version 158 in the
audit, the fourth look and the fifth) through its developer tools, every person
in a browser context of their own:

- the screens at 320, 360, 768, 1024 and 1440 px wide, and at the widths where
  the side menu folds and where it becomes a drawer, in both palettes - each
  measured for sideways scrolling and for anything cut off;
- axe-core 4.14.0 in the real pages, in both palettes - in the audit in the
  console's only (the portal's security policy refuses an outside script),
  from the second look on in the portal's too, put in by the developer tools
  with its policy left as it is; and Lighthouse 13.6.0 in the audit, the first
  two looks and the fifth;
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
ten defects were fixed - and found five new ones: four are fixed since, and
one, on the portal's start page (2.1), is being fixed as this is written. It
measured the notes that stay in those short windows, found that Chrome offers
to install both apps (its install event fired; neither was installed), and
applied the console's print rules on screen to a page with notes shown. On the
29 desktop screens the audit had measured, it ran Lighthouse and axe again:
Lighthouse's accessibility score was 100 on each (86 to 100 in the audit), and
axe found one rule broken - on that start page.

### 2.3 By reading the code

Accessibility reviews read the code of both apps against WCAG 2.2 after each
round of Phase 8, from 29 November to 5 December 2026; each review's findings
went into the next round of fixes. The re-review of 5 December found one point
of medium weight - in both apps, the notes that stay until dismissed could
cover most of a very short window, such as a phone held sideways or a page
zoomed to 400 % - and nine small ones. The medium point is fixed: in a window
480 px tall or less both apps put the notes in the page's flow, after its
content (section 4 says what that costs). Seven of the small ones are fixed;
two, both the portal's, are being built as this is written: F8 to reach a
note's Dismiss, and three failures said under the control pressed as well as at
the top. The review of those fixes (also 5 December) found ten small points:
three of the console's are fixed, three were sentences of this page (corrected
here), and four - the console's - are being worked on as this is written.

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
- **Printing.** Nothing was printed or seen in a print preview; the fifth look
  only applied the console's print rules on screen.
- **Other keyboard layouts** and other languages than the computer's.
- **An installed app.** Chrome offers to install both apps; neither was
  installed, so no installed app was used.
- **A production build of the console.** The looks used its development server.
- **Lighthouse on phone-sized screens, lately.** After the second look only the
  fifth measured any - two of the audit's ten (People in the console, My
  training in the portal).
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
  then be out of sight until the person scrolls to the page's end (in the
  console, F8 also takes the focus there).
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
look and the fifth - in every look of section 2.2: at real widths, and in its
emulation of a touch phone, a contrast theme, motion, a slow or missing network
and short windows.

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
copy says so, and the key or the codes stay on screen to copy by hand); and, in
the console, `ResizeObserver` (the room kept for the notes is measured again
when they change size; without it, when the window does).

**Not needed:** `crypto.subtle` (the portal works out the SHA-256 it needs
itself, in `portal/app/static/js/core.js`), a service worker (neither app has
one) and `:has()` (neither style sheet uses it).
