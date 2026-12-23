# Accessibility of the console and the portal

*PhishAwareness: the operator console (`frontend/`) and the page of the
Awareness & Remediation Portal (`portal/app/static/`). Written on 5 December
2026, and last brought up to date on 23 December 2026, from the project's own
record of its tests, its reviews and its looks in a browser.*

## 1. The aim

Both apps aim at WCAG 2.2, level AA. Every screen should work with the keyboard
alone and with a screen reader. It should be readable in the dark palette, the
light one and a contrast theme, and at 320 px wide nothing should be cut off or
scroll sideways. This page does not claim that the aim is met in full. It says
what was tested, what was not, and what is known to fall short.

## 2. How it was tested

### 2.1 In the test suites

The tests draw both apps' screens with Vitest in jsdom, which has a browser's
document but draws nothing on a screen. The continuous integration runs them on
every pull request and every push to the main branch
(`.github/workflows/ci.yml`).

Checked with axe-core; every violation that it reports fails the test:

- In the console, every view and dialog in both palettes, except the screens
  that section 3 names: the sign-in card, the Overview, People, Trends, Manage's
  five tabs, To review, Account, Organisations, a department viewer's views,
  Campaign alerts, Search, the dialogs, a person's details, the phone's open
  drawer and the folded side menu (`frontend/src/AxeEveryScreen.test.jsx`). Two
  dialogs that ask for your own code, for a new secret and for a higher role, are
  checked in one palette only, in tests of their own
  (`frontend/src/components/SecretOwnCode.test.jsx`, `RaiseRole.test.jsx`).
- In the console, the other signed-out screens, in the dark palette only: the
  code step, setting up two-step sign-in, Forgot password, the first set-up, an
  account link's page, a sign-in the server ended, a server that could not be
  asked, and an account with no department yet
  (`frontend/src/AxeFilled.test.jsx`, which also checks the Overview, Manage and
  a person's details once more, filled with data).
- In the portal, every screen of its page in both palettes, except the cover
  that section 3 names: the start page, the sign-in cards and their steps, an
  account link's page, the employee's pages and a lesson, the administrator's
  pages, the end screens, the dialogs and the phone's open drawer
  (`portal/spa-tests/accessible-screens.test.js`).

Checked with tests of their own:

- The console's paths with the keyboard alone, from end to end: a sign-in from
  the page's first focus, every view reached from the side menu and landing on
  its name, Manage's tabs, the phone's drawer, Search, Campaign alerts, a dialog
  in and out (`frontend/src/KeyboardPaths.test.jsx`).
- In both apps, the phone's drawer: the focus moves into it, Tab goes round
  inside it, and it can be left (`frontend/src/Drawer.test.jsx`,
  `portal/spa-tests/drawer.test.js`, `portal/spa-tests/drawer-open.test.js`).
- In both apps, the focus on each new screen's heading
  (`frontend/src/Shell.test.jsx`, `portal/spa-tests/focus-after.test.js`); in
  the portal also one `h1` for each screen and headings without a gap
  (`portal/spa-tests/headings.test.js`).
- In both apps, the notes (short messages at the window's foot) that stay until
  they are dismissed, and F8 as the way to their buttons
  (`frontend/src/components/ToastsF8.test.jsx`,
  `portal/spa-tests/toasts-f8.test.js`, `portal/spa-tests/toasts-stay.test.js`).
- In both apps, a table wider than a phone, and in the console the landing-page
  snippet: each scrolls inside a named box of its own, which the keyboard
  reaches (`frontend/src/components/TableBoxes.test.jsx`,
  `frontend/src/components/IntegrationSnippetReached.test.jsx`,
  `portal/spa-tests/tables.test.js`).
- Colour contrast in both palettes, worked out from each app's style sheet: text
  at least 4.5 : 1 against what it stands on, the focus ring and a field's edge
  at least 3 : 1 (`frontend/src/contrast.test.js`,
  `portal/spa-tests/palettes.test.js`).
- A contrast theme (Windows' forced colours): each state that only a colour
  would tell is told again in the system's own colours
  (`frontend/src/forcedColors.test.js`,
  `portal/spa-tests/forced-colours.test.js`).
- Reduced motion stops the portal's drawer from sliding
  (`portal/spa-tests/reduced-motion.test.js`).

jsdom has a limit. Because it draws nothing, axe cannot judge in these tests the
colour contrast on the screen, the size of a target, whether a box that scrolls
can be reached, or whether a control's name holds the words it shows (Label in
Name, WCAG 2.5.3). It leaves such points undecided, and the tests count only
violations. The contrast tests check the colours themselves. The rest was looked
at in a real browser, where axe found two violations that the suites had passed.
The keyboard could not reach the landing-page snippet's box on Manage >
Integration at 320 px, and the two choice cards of the portal's start page had
names that held only their titles, not the line under each (Label in Name again;
the audit's Lighthouse had listed it too). Both are fixed.

### 2.2 In a real browser

An audit measured both apps before their redesign changed anything (28 November
2026), and eight looks followed the rounds of work (28 November, twice on 29
November, twice on 5 December, twice on 6 December, and 11-12 December). In the
audit and the looks our AI coding tool drove the browser; no user of assistive
technology took part.

The audit and the first six looks used Google Chrome on Windows (version 158 in
the audit, the fourth look and the fifth) through its developer tools, with a
browser context of its own for every person signed in. The seventh used the
browser pane of the coding tool's desktop app (Chromium). The eighth used Chrome
158 through its developer tools, Mozilla Firefox 162 on Windows, and the NVDA
screen reader 2026.3 with Chrome.

The audit and the first seven looks checked:

- the screens at 320, 360, 768, 1024 and 1440 px wide, and at the widths where
  the side menu folds and where it becomes a drawer, in both palettes, each
  measured for sideways scrolling and for anything cut off;
- axe-core 4.14.0 in the real pages, in both palettes. In the audit it ran in
  the console only, because the portal's security policy refuses an outside
  script; from the second look on the developer tools put it into the portal
  too, with the policy left as it is;
- Lighthouse 13.6.0, in the audit, the first two looks, the fifth and the sixth;
- the keyboard, with real keys: the skip link, the focus after a sign-in and
  after a change of page, the side menu and its fold, the phone's drawer, the
  dialogs, the tables' scroll boxes, the notes that stay with their Dismiss, and
  the console's Undo and F8;
- what a screen reader would get (names, roles, live regions), read from the
  browser's accessibility tree;
- emulated by Chrome: a contrast theme (forced colours), a touch phone (360 x
  740 px with a coarse pointer, for the console), a slow and a missing network,
  motion not reduced (the computer itself reduces it), and short windows: 740 x
  360 px, a phone held sideways, and 320 x 228 px, a page zoomed to 400 %.

#### The fifth look (5 December)

It walked the fixes of the round before: the fourth look's ten defects were
fixed. It found five new ones, all fixed since. On the 29 desktop screens that
the audit had measured, Lighthouse and axe ran again. Lighthouse's accessibility
score was 100 on each (86 to 100 in the audit), and axe found one rule broken,
by the two cards of the portal's start page.

It also measured the notes that stay in the short windows, saw that Chrome
offers to install both apps (its install event fired; neither was installed),
and applied the console's print rules on screen to a page with notes shown.

#### The sixth look (6 December)

It walked the next round's fixes: the fifth look's five defects were fixed. It
found one new small defect, fixed since. In the console, an account link pasted
into the address bar while the search was open took over, and when its page was
cancelled the search came back open but empty.

It also tried the console's Back and Forward under its dialogs, the notes in
short windows in both apps, F8 to a note's Dismiss at 320 x 228 px, the focus
ring of the portal's text fields on one form in both palettes and a contrast
theme, and the refusal that both apps give a text with a NUL character, which
stands where refusals stand.

With the servers stopped, Back from another site showed the portal's page as it
had been, from the browser's back-forward cache, the administrator's page with
its data too. (The console is kept in that cache as well, seen with its server
running.) Back and Forward between the console's own pages still drew them, with
every read failing. A reload showed Chrome's own error page in both apps.

It made the eight phone-sized Lighthouse runs, of the audit's ten, that the
fifth look had left, and ran eight desktop screens again. The table compares the
audit with these runs (at commit `ff0c526`; two rows are from the fifth look).
In each pair the first number is Lighthouse's accessibility score and the second
its best-practices score. Accessibility is 100 on every row, and no score fell.
A snapshot always gives 100 for best practices; the 81 of the navigation runs
comes from requests that the computer's antivirus put into the page. axe, run
again on the portal's start page and on Manage > Integration at 320 px, found no
violation.

| App | Screen | Mode | Preset | Audit (28 November) | After the work | Measured on |
|---|---|---|---|---|---|---|
| console | Sign-in card | navigation | mobile | 100 / 77 | 100 / 81 | 6 December |
| console | Overview | snapshot | mobile | 100 / 100 | 100 / 100 | 6 December |
| console | Trends | snapshot | mobile | 100 / 100 | 100 / 100 | 6 December |
| console | Manage: Campaigns | snapshot | mobile | 100 / 100 | 100 / 100 | 6 December |
| console | Account (two-step and Security) | snapshot | mobile | 100 / 100 | 100 / 100 | 6 December |
| portal | Start page | navigation | mobile | 98 / 77 | 100 / 81 | 6 December |
| portal | Administrator: Overview | snapshot | mobile | 98 / 100 | 100 / 100 | 6 December |
| portal | Administrator: Employees | snapshot | mobile | 98 / 100 | 100 / 100 | 6 December |
| console | People | snapshot | mobile | 94 / 100 | 100 / 100 | 5 December |
| portal | Employee: My training | snapshot | mobile | 98 / 100 | 100 / 100 | 5 December |
| console | People | snapshot | desktop | 94 / 100 | 100 / 100 | 6 December |
| console | Manage: Integration | snapshot | desktop | 89 / 100 | 100 / 100 | 6 December |
| console | Organisations (super administrator) | snapshot | desktop | 100 / 100 | 100 / 100 | 6 December |
| portal | Start page | navigation | desktop | 98 / 77 | 100 / 81 | 6 December |
| portal | Administrator: Modules | snapshot | desktop | 86 / 100 | 100 / 100 | 6 December |
| portal | Administrator: Settings | snapshot | desktop | 92 / 100 | 100 / 100 | 6 December |
| portal | Administrator: Activity | snapshot | desktop | 98 / 100 | 100 / 100 | 6 December |
| portal | Employee: Security | snapshot | desktop | 98 / 100 | 100 / 100 | 6 December |

It did not walk: the keyboard alone through every screen, the second palette at
every width, the signed-out screens, the dialogs and drawers, the console's
administrator, operator and department viewer, the portal's link pages, and ten
points of the round that its time did not reach.

#### The seventh look (6 December)

It walked what the sixth had left. With the keyboard alone it went through every
control in the order that Tab takes, and confirmed that order with real presses
of Tab, Shift+Tab, Enter, Escape and F8. This covered:

- the console's twelve screens as the super administrator at 1440 and 360 px,
  and its views as an organisation administrator at 1440 px in the dark palette;
- the portal administrator's seven pages at 360 and 1440 px, and the employee's
  five pages and a lesson at 360 px;
- the side menu of both apps, folded and unfolded, and the phone's drawer of
  both.

It also looked at the signed-out screens of both apps at 1440, 768, 360 and
320 px in both palettes, the console's five dialogs at 360 px, the light palette
at 1024, 768 and 360 px, and a text field's focus ring at 320, 768 and 1440 px
in both palettes.

Chrome's developer tools could not start, so this look used the browser pane.
That meant one browser profile for every person (each signed out, and the page's
storage cleared, between people), no slowed network (slow and failed reads were
staged in the page), no forced colours and no touch. The pane told the page of
no change of width or palette after it had loaded.

It found one new small defect, fixed since. At phone widths, in the console's
Manage > Campaigns, Tab could leave a focused status control mostly outside its
table's scroll box, though never wholly hidden. Now a control that the keyboard
focuses in a table's box is brought wholly into sight, and only the box scrolls.

It did not check: a screen reader, Firefox or Safari; the console's operator and
department viewer; the employee's pages at 1440 px and the knowledge check; the
dialogs at 1440 px and the portal's dialogs; the two syncs (nothing was
connected); a mouse's press of a note when nothing had the focus; and some
points that its time did not reach.

#### The cover over a page that comes back

A browser can keep a page in its back-forward cache and show it again when the
person goes back. Since the seventh look both apps cover such a page until the
server confirms the sign-in. The cover is a screen of its own with the app's
name, the heading "Checking your sign-in" and one sentence, which a screen
reader is told. When the server asks for a code, the code question shows above
the cover.

While the server does not answer, or has not answered within ten seconds, the
cover says so and offers "Try again". While the code question shows, the cover
says nothing new, because that question is the server's answer.

A value shown only once (an authenticator key, recovery codes, a token) is not
shown again after such a return. A sign-in that was not finished, or the page of
an emailed link, is not shown at all. The cover then says "This page was left",
offers "Start again", and its sentence says the way on. For a link's page that
is the link in the email again. For a set-up that the server finished after the
page was left, it says that its recovery codes were never shown and where to
make new ones, and, while signing it out again does not work, that this browser
is still signed in to it. No code question shows above this cover.

In the console the cover's heading takes the focus as the page is left. (When
the code question shows and holds the focus, its field takes it instead.) The
heading keeps it while the page is covered, and each of the cover's sentences is
heard once. When the cover goes and a value shown once is gone, the focus goes
to the line that says so, or in Integration to the row's button, which that line
describes. Otherwise it goes back where it was. Nothing hidden under the cover,
such as a dialog left open or the phone's menu, can be reached meanwhile by
keyboard, pointer or a screen reader.

The console's cover is a dialog named by its heading, and its sentence has a
line of its own. At a return a screen reader is told that sentence once (the
line is written again a moment after the page is back), then the heading, as the
dialog's name, when it moves on in the cover. It is told nothing of the page
underneath.

The eighth look tried the cover in Chrome and in Firefox, and with a screen
reader in Chrome. Section 4 says where the cover falls short.

#### The eighth look (11-12 December)

It looked at the cover in real browsers, in four parts:

1. the look itself, after the cover's first round of fixes, in the night of 11
   to 12 December;
2. a repeat after the second round;
3. an experiment with the screen reader, which put possible cures into the
   running console by script and measured each against the console as it then
   was;
4. a last check, with the screen reader, of the cure as built.

The last three were on 12 December. The tools were Google Chrome 158 through its
developer tools, Mozilla Firefox 162 on Windows, driven through its
remote-control protocol and unpacked in a folder, and the NVDA screen reader
2026.3 with Chrome, a portable copy. Neither Firefox nor NVDA was installed.

In Chrome and in Firefox it walked the cover of both apps on real returns from
the back-forward cache. The page was covered as it came back, and nothing of it
showed before the server's answer. Then it stood as it had been, with its scroll
and its focus, and in Chrome with the phone's open menu and a dialog left open.
With the server stopped the cover said so and offered "Try again". A page left
for good said the sentence of its kind.

In Firefox the console's pages came back from that cache only once the look had
closed, in the page, the live-reload connection of the console's development
server, which the looks used (section 3). Firefox keeps no page with that
connection open, and a built console has none. In Firefox it also tried three of
the console's dialogs and five of the portal's, opened by a real mouse click
(2.3), the portal's Dismiss by mouse and by key, the tables' scroll boxes, and
an organisation address refused twice in a row.

The screen reader was used with Chrome only, and only on these points: in both
apps the cover at a return and as it went, with no answer from the server and at
"Try again", and the line left where a value shown once was; in the console also
a page left for good, the code question above the cover and an organisation
address refused twice. No screen of the apps was walked with it. NVDA ran with
no voice. What it would have said was read from its log, which holds what it
sent to speech and not what a real voice would have cut short. Its keys were
sent by the browser's developer tools, so they reached the page and not NVDA's
own keyboard handling. NVDA's own reading keys were not used, and what it said
came from the focus and from the pages' live regions.

What it found:

- The look itself found nine defects. One was of medium weight: at a return NVDA
  said the control that had the focus on the hidden page, a person's name,
  before the console's cover. The next round fixed all of them but a short noise
  (section 4).
- The repeat found them fixed except that one, which had only moved: NVDA now
  said that control at the first key under the cover, from its own memory of the
  page. It found four more small defects. In one, the console's checking cover
  showed a "Try again" that it had marked as hidden. A rule of the style sheet
  beat that mark, and jsdom applies no style rules, so every test had seen it
  hidden.
- The experiment measured seven possible cures with NVDA's log. The four that
  put the focus inside a dialog cured the defect. The three that only took the
  page out of what a screen reader reads did not.
- The cure built from it is the console's cover as a dialog. In the last check
  NVDA said nothing of the page at the first key under the cover, and "Try
  again" no longer shows while the cover checks. What is left is in section 4.

It did not check:

- NVDA with Firefox, where the cover takes the focus only as the page comes
  back, so what a screen reader says there may differ; the screen readers JAWS,
  VoiceOver and TalkBack; Safari and Microsoft Edge;
- a phone. A phone's browser may take a page as left when a person only switches
  to their authenticator app. If one does, the set-up comes back as "This page
  was left", and "Start again" brings it back;
- a real F5 under the cover in Chrome (in Firefox it reloads the page); a tab
  truly in the background (only simulated); the code question on a really new
  network (checked on a staged one); a finger's tap on a table's control (the
  looks' tools send only a mouse press);
- the portal administrator's "Mark as reviewed?" opened by a mouse click in
  Firefox (nothing waited for review then); what a screen reader is told of the
  portal's cover under the code question and for a page left for good (only the
  console's was heard there);
- the cover as the last fixes left it, in Firefox (the last two parts used
  Chrome only); the question "Still there?", asked before an idle sign-in ends,
  above the cover; and some points that its time did not reach.

### 2.3 By reading the code

Reviewers read the code of both apps against WCAG 2.2 after each round of the
redesign but its last two, from 29 November to 12 December 2026. They were AI
agents that had not written the code. What each review found went into the next
round of fixes.

The review of 5 December found one point of medium weight and nine small ones.
The medium one: in both apps, the notes that stay until dismissed could cover
most of a very short window, such as a phone held sideways or a page zoomed to
400 %. It is fixed. In a window 480 px tall or less both apps put the notes in
the page's flow, after its content (section 4 says what that costs). The nine
small ones are fixed too, the portal's last two among them: F8 to reach a note's
Dismiss, and three failures that are now said under the control pressed as well
as at the top. The review of those fixes, on the same day, found ten small
points. Seven, all in the console, are fixed; three were sentences of this page
and were corrected.

A review of 6 December found one point of medium weight and six small ones, all
fixed in the code. The medium one: in the console, a dialog opened by a click in
Safari (on a Mac or an iPhone) or in Firefox on macOS gave the focus back to the
view's name when it closed, not to the button clicked. Among the small ones,
each Copy button of the console's Integration tab turned its word to "Copied"
beside a line that said so. Each is now named for what it copies ("Copy webhook
address", "Copy beacon address", "Copy Landing-page snippet", "Copy New service
token", and "Copy" with its secret's name for a value shown once). Its word
stays "Copy", and a line under it says what it did ("Copied."). Only the medium
point was seen in Firefox. In Firefox 162 on Windows the eighth look opened
three of the console's dialogs by a real mouse click, and each gave the focus
back to the button clicked. But Firefox on Windows gives a clicked button the
focus itself, so that look does not show the case the point was about (Safari,
and Firefox on macOS). None of the seven was seen in Safari or with a screen
reader (section 3).

The review of those fixes, also on 6 December, found that the medium point's fix
had worked only where the browser left the focus on the page body. Safari and
Firefox on macOS put it on the clicked button's nearest focusable ancestor: the
page's main region, a table's box or a dialog's box. Now the clicked button is
taken wherever the focus sits on something that holds it, in both apps. It found
three small points, fixed too. The portal's Dismiss now follows both of the
console's rules: a screen reader's virtual pointer counts as the keyboard, and
the focus never falls to the page body. In the console each wait for a view's
name has its own five seconds, and a line already said is not said again. In
Firefox 162 on Windows the eighth look also opened five of the portal's dialogs
by a real mouse click, and each gave the focus back to the button clicked, for
the reason above and not in the case of the medium point. A note's Dismiss in
the portal, by mouse and by key, left the focus where it had been, never on the
page body. A screen reader's press of it was not tried, and the console's waits
for a view's name were not looked at. None of these points was seen in Safari or
with a screen reader.

A reviewer for the front ends (React, the plain scripts and accessibility
against WCAG 2.2, level AA) then read the round that built the cover, with the
fixes of that last review (6 December, in the evening; it found nothing in those
fixes), and the cover's first two rounds of fixes (11 and 12 December):

- In the cover's round it found one point of medium weight. In both apps the
  line in the place of a value shown once was not heard after a return, and the
  focus that had been in what was dropped went to the view's name. It also found
  seven small ones, among them "Try again" making a screen reader read the
  cover's sentence twice and a finger's tap taken for the keyboard in a table's
  box, and a question about phones that no look has answered (section 3).
- In the first round of fixes it found two of medium weight. In the portal that
  line was still not heard when the focus was where the screen itself had put
  it, and in the console a set-up's answer that came after its page had been
  left still signed the browser in. It also found six small ones, among them the
  focus left on a hidden control while the cover said the server did not answer,
  and a question that the eighth look answered: NVDA, in Chrome, reads a focused
  status line.
- In the second it found six small ones, among them a page left for good whose
  heading was written again at a return, which a screen reader may say again,
  and the focus falling to the page body as the code question closed.

No review read the third and fourth rounds of fixes (12 December). The fourth
was heard with the screen reader in the console as built instead, in the last
check of the eighth look (2.2).

## 3. What was not tested

- The newest screens, as they stand on 23 December 2026. These are not checked
  for accessibility at all, neither by a test nor by a look: in the console, the
  AI provider page, the Simulations page with a run's demo inbox, live trace and
  calculation, the page "How this score is calculated", and the part "How this
  score adds up" of a person's details; and a local run's landing page and its
  teaching page. Checking them is planned for after the submission of 31
  December 2026.
- The cover over a page that comes back, with axe-core, in both apps. No axe
  test draws it. It has tests of its own and was looked at in a browser (2.2).
- What changed on the other screens after 12 December 2026, for example the
  download of a policy's document in the portal. The automated tests of section
  2.1 run on these screens; no look and no accessibility review followed.
- A screen reader in a person's hands. No test or look put one in a person's
  hands, on either app. Only the eighth look ran a screen reader: NVDA 2026.3,
  with no voice, its keys sent by the browser's developer tools, in Chrome, on
  the cover and a few other points (2.2). JAWS, VoiceOver and TalkBack were not
  used, nor NVDA with Firefox. The rest of what a screen reader gets was judged
  from the accessibility tree and the code.
- Speech input, voice control, switch access, a screen magnifier. No look used
  them (such as Dragon, Windows Voice Access or Apple's Voice Control).
- Other browsers. The audit and every look but the seventh used Chrome; the
  seventh used the coding tool's browser pane (Chromium). Firefox 162 on Windows
  was used in the eighth look only, for the cover and the other points it names
  (2.2). Safari and Microsoft Edge were not used, nor any browser on macOS.
- Real phones and tablets. No real device was used; touch was emulated in
  Chrome, in the walks through the console. So it is not known whether a phone's
  browser takes a page as left when a person only switches to their
  authenticator app. If one does, the set-up comes back as "This page was left",
  and "Start again" brings it back. No finger's tap on a table's control was
  tried: the looks' tools send only a mouse press.
- Zoom at 200 % and 400 %, and text spacing. They were not checked as such; the
  320 px width and windows 360 px and 228 px tall stand in for 400 % zoom only
  in part.
- A real contrast theme. Windows' contrast themes were emulated by Chrome's
  forced colours, never switched on in Windows itself.
- Printing. Nothing was printed or seen in a print preview; the fifth and the
  sixth look only applied the console's print rules on screen.
- Other keyboard layouts and other languages than the computer's.
- An installed app. Chrome offers to install both apps; neither was installed.
- A production build of the console. The looks used its development server,
  which is also what `run_web.bat` starts.
- What an organisation adds, and what lies outside the pages: a lesson's text
  and its video (whose captions and audio description are its provider's), a
  policy's file, the outside sites that the seeded lessons link to, and the
  emails both apps send.

## 4. Known limits

### Both apps

- A sign-in ends 8 hours after it began, in both apps, and nobody can make it
  longer. WCAG 2.2.1 allows a time limit that is essential, and this one protects
  the account. The other limit, 30 minutes without use, can be put off: both apps
  ask "Still there?" two minutes before it. A sign-in that is not finished waits
  5 minutes for the code, or 30 while two-step sign-in is being set up. These two
  cannot be made longer either: start again with the password.
- At a change of page the two apps differ. The console takes its notes away when
  another page, organisation or account is shown. The portal keeps its notes
  from page to page until each is dismissed (a sign-out takes them all).
- Both apps show three notes at most. A fourth takes the place of the oldest, in
  the console of the oldest without Undo, whether it was read or not. A person
  who reads slowly can lose a note that way.
- In a window 480 px tall or less (a phone held sideways, a page zoomed to
  400 %) both apps put their notes in the page's flow, after its content, where
  they cover nothing. A new note can then be out of sight until the person
  scrolls to the page's end (in both apps F8 also takes the focus there).

### The console

- In a window wider than 680 px the console's top bar stays at the top while the
  page scrolls, also when the window is short: on a phone held sideways its rows
  take a large part of the screen. The portal's bar scrolls away with the page
  in a window less than 480 px tall.
- Back, Forward or an address typed in while a dialog is open is put back
  without a word. The dialog keeps the focus, and a screen reader hears nothing
  of it.
- When marking campaign alerts as seen fails after the alerts were closed,
  nothing says so. They stay new, and their next opening marks them again, and
  says so if that fails while they are open.
- The fields for a stored secret (the Claude key, the GoPhish API key, the Entra
  client secret and the LDAP bind password) are text fields drawn as dots, so
  that the browser does not offer to save the secret. A screen reader reads
  aloud what is typed there, as in any text field.

### The portal

- A note that comes while one of the portal's dialogs is open is drawn behind
  it, and a screen reader is not told of it: everything outside an open dialog
  is out of its reach until the dialog closes.
- The header value on Ticketing and the service token on Settings are text
  fields drawn as dots too, as in the console. A screen reader reads aloud what
  is typed there.
- After a missed knowledge check with attempts left, the result is drawn under
  the Submit button, on a narrow screen mostly below the window's foot, and
  nothing scrolls it into view. The focus stays on Submit, and a screen reader
  hears the result at once.

### The cover

- In both apps, in Chrome, NVDA says the cover's sentence at a return but not
  its heading. (The next two limits differ; the portal's cover was not measured
  under the code question or for a page left for good.) In the console the
  heading comes as the dialog's name when the person moves on to the cover's
  button.
- In the console, at the first return to a page left for good, NVDA reads the
  cover by itself: the eighth look heard the heading four times and the first
  half of its sentence once, not the way on ("Start again to go on."). At a
  later return it heard the sentence once.
- In the console, when the code question was open as the page was left, the
  return is not announced: NVDA said nothing until a key was pressed (the look
  watched 15 seconds of that silence).
- In the console, after the right code is typed under the cover, the cover's
  sentence is not said. NVDA gets only a bare "dialog" and "heading, level 1",
  and the focus goes to the view's heading, not back where it was before the
  question.
- In the console, while the cover checks it has nothing that Tab can reach, so
  Tab goes to the browser's own bar. When the page comes back, NVDA then says
  nothing of it until the person comes back into the page.
- In both apps, Firefox does not let a page move its focus while it is being
  left. The page goes into the back-forward cache with the focus on the control
  under the cover, and the cover takes it as the page comes back. What a screen
  reader says there was not measured.
- In the portal, after a return with no answer, the first Tab makes NVDA say
  that sentence a second time, as the text of the dialog that the focus enters.
- In both apps, a cover that the server answers at once goes before a screen
  reader has read it. At a return NVDA now says nothing of it. When "Try again"
  is answered at once it still says a bare "heading, level 2" in the portal. In
  the console it said a stray "blank" as the page came back after "Try again",
  once in the experiment, with a possible cure in the page, and once in the last
  check.

## 5. Telling the project of a problem

This is an academic project (Capstone 2). Its repository names no address for
reports, as `SECURITY.md` (section 8) says of security. An organisation that
runs the apps should name a contact for accessibility beside its security
contact. A useful report says which app and which screen, the browser and its
version, the device, and what was used: a keyboard, a screen reader (which one),
zoom, a contrast theme.

## 6. Supported browsers

### Looked at, and not looked at

Google Chrome on Windows was looked at in the audit and the first six looks of
section 2.2 (version 158 in the audit, the fourth look and the fifth), at real
widths and in its emulation of a touch phone, a contrast theme, motion, a slow
or missing network and short windows. The seventh used the coding tool's browser
pane (Chromium), at real widths. The eighth used Chrome 158 and Mozilla Firefox
162 on Windows, for the cover and the other points it names, Chrome also with
the NVDA screen reader.

Not looked at: Safari, Microsoft Edge, any browser on macOS, and any browser on
a real phone or tablet. Nothing here says that they work or that they fail: no
look used them.

### What the code relies on

A browser without one of these features is not supported. They are named without
a version: check them in the browser at hand.

- Both apps: the `inert` attribute (an open phone drawer or dialog keeps the
  rest of the page out of reach); `matchMedia`, followed while the page is open
  (`prefers-color-scheme` for the theme, and the widths of the fold and the
  phone's drawer); regular expressions with Unicode property escapes (`\p{Nd}`:
  a two-step code's six digits, in any script); and in the style sheets
  `:focus-visible` (the focus ring), the media features `prefers-reduced-motion`
  and `forced-colors`, `position: sticky`, `min()`, `inset` and `scroll-margin`.
- The console: `localStorage`, where the account signed in is kept (its address,
  role, organisation, department and when its sign-in ends; removed at a
  sign-out or when the server ends the sign-in), so without it the console
  cannot be signed in to; `Intl.ListFormat` (Search's field says what it
  searches), `Intl.DateTimeFormat` with `timeStyle` and `hourCycle` (24-hour
  times), `AbortController`, and JavaScript modules (its page loads its code as
  one).
- The portal's page: the `<dialog>` element with `showModal()` (its dialogs),
  `crypto.getRandomValues` (the page's token for its own actions),
  `TextEncoder`, and the DOM's `replaceChildren` and `toggleAttribute`.

### Used where the browser allows it

- `localStorage` for choices: the theme and the fold in both apps, and in the
  console the organisation a super administrator last opened and People's saved
  views. Without it, a choice holds for that page only.
- The portal's `sessionStorage`: a sign-in that a tab left, tried again at the
  next load.
- `navigator.clipboard`: a copy button that cannot copy says so, and the key,
  the codes, an address, the landing-page snippet or a secret's new value stay
  on screen to copy by hand.
- In the console, `ResizeObserver`: the room kept for the notes is measured
  again when they change size; without it, when the window does.
- In both apps, `-webkit-text-security`: the dots in the fields for a stored
  secret. Without it the secret can be read on the screen while it is typed.

### Not needed

`crypto.subtle` (the portal works out the SHA-256 it needs itself, in
`portal/app/static/js/core.js`), a service worker (neither app has one) and
`:has()` (neither style sheet uses it).
