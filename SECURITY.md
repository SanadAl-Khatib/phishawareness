# Security review and secure-coding notes

*PhishAwareness: phishing awareness and risk scoring*

This document is for whoever has to decide whether the product can be trusted.
It says who can reach what (section 2), what the code does about it (sections 3
and 4), what it does not do (section 5) and how to set up a server so that all
of this holds (section 6). It describes the code of 23 December 2026: the
measurement backend (`backend/`), the awareness and remediation portal
(`portal/`) and the web console (`frontend/`).

## 1. Scope and method

The review covers authentication and sessions, roles and the separation of
organisations, injection (SQL, LDAP, CSV), calls the server can be made to send
(SSRF), secrets, input validation, file uploads, rate limits, transport and
response headers, what an error gives away, cross-site scripting, and the
packages the product is built from.

It was done in passes. An audit on 25 September 2026 listed 46 findings, and all
of them are closed. Every later phase of the work ended with reviews of its own.
On 22 December the whole product was read again at commit `4551a37`, by nine
reviewers and a second one for each finding who tried to disprove it. Nothing
critical or high was reported. 19 findings of medium weight, 49 of low weight and
9 smaller ones were confirmed, some of them the same defect found twice, and a
last reader added ten more, three of them medium. What needed a change of the
code was changed on 22 and 23 December. Those changes were then reviewed in the
same way, which found 27 more points: two medium ones, none above. What was
changed for these, and what was added on 23 December, was reviewed again in
several smaller rounds. They found 59 points, some of them twice: fourteen medium
ones, none above, most of them about the GoPhish sync. The last round followed a
fault that the tests on GitHub found on 23 December: when two administrators saved
two addresses of GoPhish at the same moment, the key of the new address could go to
the old one. An address and its secret are read together now, in both apps. All of
this was settled on 23 December. What was accepted or left for later is in section 5.

The reviewers were AI agents (Claude), directed by the project's author. No
outside company has tested the product, and it has not yet run on a public
server with real users.

## 2. Trust boundaries

| Who | How they prove it | What they reach |
|---|---|---|
| Console user (organisation administrator, operator, department viewer) | The password, then a code from an authenticator app or a recovery code. That starts a session on the server; the browser holds its token in an httpOnly cookie | Their own organisation. A department viewer: their department |
| Super administrator (one for each install) | The same | Every organisation. The first request of a sign-in for an organisation's data is written to that organisation's audit log; when it cannot be written, the request is refused |
| Portal employee | An account of the portal's own: the password, then a code; a session as above | Their own training, their own risk score and band, the policies and the record of their own sign-ins |
| Portal administrator | A console account that is an administrator or an operator. The portal has the backend check the password and the code, and keeps the token of the session this starts, encrypted, on its own server | The one organisation the portal serves |
| An organisation's script | A service token (`Authorization: Bearer pa_svc_...`) with named scopes and an end date | Only the endpoints of its scopes, for its own organisation |
| GoPhish | A webhook signed with HMAC-SHA256 | Adds events, as metadata, to one organisation |
| The script on a GoPhish landing page (the beacon) | A token that stands in the page, so everybody who receives a simulation can read it, and the recipient's random id from the page's address | Adds a click, a stay, a field's focus or typing for that recipient. Never a sent form |
| A local run's link (`/sim/l?rid=...`) | The link's own random id, and only from a browser on the computer that runs the backend | Records the click, the sent form and what the page saw (the stay, a field, typing) for that one person in that one running run. The page shows the organisation's id and the beacon token, and nothing of a person |
| The portal's server | The organisation's portal service token (`X-Portal-Token`) | The seven endpoints for portals (section 3), and its word counts for the address an administrator signs in from |

Every request for an organisation's data is compared with the account's own
organisation (`enforce_tenant`); only the super administrator passes for another
one. A department viewer is held to one department as well.

A department viewer is served only the campaigns that reached the department:
one of its active people was targeted or has an event in it. Any other campaign
is left out of every list and count, as if it did not exist. A local run reaches
them when it is sent; until then it is in none of their lists.

What an account has been shown in Campaign alerts is kept on the server: for
each account and campaign, how many people had submitted, as that account is
served the figure. It is a number, never a name or an address. A mark is stored
only while the account is still served the figures it was made from, it is never
set above the server's own count, and an older page does not lower what a newer
one marked. A mark for a campaign the account is not served is passed over
without a word; one whose id has not the shape of a campaign id is refused
(422). The marks go with the account, the campaign or the organisation, and when
the account is served another department or the whole organisation. They are not
on the audit log. Because this is a count, as many people leaving as new ones
submitting reads as nothing new.

### Open the console on `localhost`, not on `127.0.0.1`

A browser keeps cookies by host name and takes no notice of the port. A local
run's landing page answers only on the computer's own address (`127.0.0.1` or
`[::1]`), so a console opened on `localhost` never sends it the console's
cookies. A request that brings one all the same, because the console was opened
on `127.0.0.1`, gets the page "This was a phishing simulation", and nothing is
recorded.

### No place for a credential

The measurement core has no password or secret column on the event path. A field
that arrives with a credential's name is not always refused, though:

- in the data a script attaches to an event (`event_metadata`) it is refused
  with a 422 (section 4, "Input validation", says which names, and what such
  data may still hold);
- beside an event's own fields, or beside the list of events, it is dropped, as
  every field the API does not know is: the answer is a 200 and does not say so;
- in a CSV file a column of exactly such a name (`password`, `token`, ...)
  refuses the whole file with a 400, while one that only holds such a word, like
  `user_password`, is dropped, as every column the import does not know is;
- the landing beacon refuses a post with any field it does not know (422), and
  GoPhish's webhook drops the form's content.

What is dropped is never stored or logged, but it did reach the server. A script
must send nothing a person typed, whatever the answer.

## 3. Controls: accounts and sign-in

### Passwords

Both apps store a password as PBKDF2-HMAC-SHA256 with 200,000 rounds and a
random salt of 16 bytes for each account, and compare in constant time
(`hmac.compare_digest`). An unknown address, an account that cannot sign in yet
and a wrong password each cost one password hash and get the same answer, so a
refusal does not tell which addresses have an account.

A new password has 12 to 128 characters. It is refused when it holds the
person's name or address, the organisation's name or the product's, four equal
characters in a row, a run such as `1234` or `qwert`, one chunk repeated over
and over, or fewer than five different characters, and when it stands on the
list of 702,091 leaked passwords that comes with each app. While that list
cannot be read, no password can be set at all.

Then both apps ask Have I Been Pwned about it
(`https://api.pwnedpasswords.com/range/`). Only the first five characters of the
password's SHA-1 leave the server; the service answers with every ending it
knows for them, and the comparison is made here. Without an answer within 5
seconds the list decides alone, and the log says so.
`PASSWORD_BREACH_CHECK=local` turns the question off in the backend and
`PORTAL_PASSWORD_BREACH_CHECK=local` in the portal.

Nobody is handed a password. An account starts with an emailed link, which works
once and holds 256 random bits; the database keeps only its SHA-256. An
invitation and the portal's activation link last 72 hours, the first set-up of
an install 24, a reset one hour. The link carries its token behind the `#`,
which a browser does not send to a server, and it always points at the address
in `CONSOLE_URL` or `PORTAL_URL`, never at one taken from a request. The page
takes the token out of the address bar at once, so Back does not lead to it. The
browser's own history may still hold the address as it was opened, so open such a
link on a computer of your own. "Forgot
password?" and the portal's sign-up give one answer whoever asks, and the portal
makes an account only for an active person on the staff list, by whoever opens
the link in that mailbox.

### Sessions

Sessions live on the server. The browser holds a random token of 256 bits in an
httpOnly cookie (`pa_session` in the console; `portal_session` and
`portal_admin_session` in the portal), and the database keeps only
`HMAC-SHA256(SECRET_KEY, token)`. So a copied database signs nobody in, and a
new `SECRET_KEY` or `PORTAL_SECRET_KEY` ends every session. The console's
session cookies are SameSite=Lax, the portal's SameSite=Strict; under
`ENV=production` they are `Secure` and carry the `__Host-` prefix as well. The
token is also taken as `Authorization: Bearer`, for a client without cookies.

A session ends 30 minutes after its last request and 8 hours after the sign-in
at the latest. Both are fixed in the code. It also ends at a sign-out, when the
same person signs in again (one session for each person and app, and the old
browser is told when, from which browser and from which network), when the
password or the role changes, and when the account is removed. In the portal a
used reset link ends it, and so does the sync that sees somebody leave. The
answer to an ended session is a 401 that says which of these it was
(`{"detail", "code"}`); the cookie outlives the session by half an hour so that
the browser can still be told.

Both pages ask "Still there?" two minutes before the idle end. The 8-hour end
cannot be moved (WCAG 2.2.1 allows such a limit as essential), so the pages only
say when it comes: the console counts the last 15 minutes, the portal says it
two minutes before. Asking whether one is still signed in, a lesson's heartbeat
and the live view of a local run do not count as activity.

A sign-in, a sign-out and a change of two-step sign-in wait at most 5 seconds
for a busy database. After that the answer is a 503 with `Retry-After` and
nothing is written: a sign-out refused in this way leaves the session running,
and the page says so. The time of the last request is written once a minute at
most, so a session can end up to a minute early, never late. While the database
is busy that write is skipped, and the session can then end earlier still.

### Requests from another site or another tab

A request that changes something and is signed in by cookie must carry
`X-CSRF-Token` with a value bound to that session,
`HMAC(SECRET_KEY, "csrf:" + session id)`. Another site can make a browser send
the cookie, but it can neither read that value nor work it out.

Each tab names the account it shows (`X-Console-As` in the console,
`X-Portal-As` in the portal). When the browser's session belongs to somebody
else by then, running or ended, the request is refused with a 409
(`other_account`) before anything happens. Nothing is written, counted or signed
out, and the tab does not hear when or where the other account signed in. A
request without the header is not refused, and an unfinished sign-in is not
compared.

The first step of a console user's or an employee's sign-in is refused (403, no
password looked at) when the browser marks the request as another site's
(`Sec-Fetch-Site`), unless, for the console, it comes from an origin in
`CORS_ORIGINS`. The portal's administrator sign-in does not make this check. An
answer removes the cookies of an unfinished sign-in or of the console's session
only for a request that brought them, so another site's link or form can neither
end a sign-in nor sign anybody out.

Both pages cover themselves when they are left. A page that the browser gives
back from its back-forward cache (Back or Forward) is covered before it can show
anything of the account. It is uncovered only by a session question asked after
its return and answered for that tab's account while the page is shown. An
answer to a question sent before the page was left does not uncover it, nor does
a "Stay" answered late. A screen that took the account's place only for a while
(in the console an account link's page, or a sign-out the server answered busy)
confirms nothing: the account's pages are covered again until that answer. While
the server does not answer, or has not answered within ten seconds, the cover
stays and says so, but for the code question of a new network, which is the
server's answer. What this leaves open is in section 5.

### Two-step sign-in

Every account signs in with its password and a code from an authenticator app:
console users, the portal's administrators and its employees. There is no
account without it and no switch that turns it off. The codes are TOTP (RFC
6238: SHA-1, 6 digits, 30 seconds, one step of tolerance either side), made with
Python's standard library and tested on the RFCs' own vectors. The portal holds
copies of the console's code (`portal/app/accounts/{totp,mfa,qr}.py`), and a
test fails when one of them drifts.

The password signs nobody in. It starts an unfinished sign-in that opens nothing
and is kept in a cookie pair of its own (`pa_pending` or `portal_pending`,
SameSite=Strict). This waits 5 minutes for the code, or 30 while two-step
sign-in is being set up, and takes 5 tries; nothing on the page extends either
limit, because an unfinished sign-in is a proved password and nothing else. The
right code turns it into a session with a new token. A browser has one such
cookie pair. A page therefore sends the proof of the sign-in it began itself:
when another tab has begun a newer one, the request is refused
(`not_this_sign_in`) with nothing checked, counted or ended, and so is one for
another step (`wrong_step`).

An account without an authenticator sets one up at its first sign-in. The key is
shown as a QR code, which the page draws itself, and as text. It belongs to that
one sign-in and counts only once a code made from it has been typed. Then ten
recovery codes are shown, once: 80 random bits each, kept as SHA-256, each good
for one use. Using one is written to the audit log and emailed to the account.

Each code from the app is accepted once. Of two requests that bring the same
code exactly one wins, on SQLite and on Postgres.

Ten wrong codes within 15 minutes, or thirty within a day, pause the account's
code checks: a right code is then not even looked at. The first pause lasts 15
minutes. One that follows within a day of the last one's end lasts an hour, the
next 4 hours, and then 24 hours each time; from a day's thirtieth wrong code on,
every further one pauses again. The password step and running sessions are not
touched, and no pause is for good, because whoever holds a password must not be
able to lock its owner out. Guessing leaves a trace in the audit log:
`sign_in_tries_used_up`, `two_step_locked` and `step_up_refused`, each with the
sign-in and the address it came from (for the portal's administrators their own,
as the portal forwards it).

Some changes ask a signed-in person for a fresh code of their own authenticator,
so that a session left open or stolen cannot make them:

- new recovery codes, or another authenticator app;
- the reset of somebody's two-step sign-in;
- the invitation of a new account, and a new organisation, which invites its
  administrator;
- a higher role for an account (department viewer, operator, organisation
  administrator, the lowest first);
- a service token for scripts, and a new webhook secret, beacon token or portal
  service token;
- the trusted countries, and an "Allow until" for all countries;
- the Claude key, its removal, and which organisations may use Claude;
- the portal's connection to PhishAwareness.

A wrong code there is a 403 that counts on the account and never ends the
session. A recovery code counts only for changing the app of a lost phone. For
an invitation, a higher role, an organisation, a token and a secret the code is
looked at last, so a request refused for something else leaves it unused. The
one exception is a mail server that does not take the invitation: by then the
code is used. Whether a role is higher is judged on the role the account has at
that moment, with its row locked, so a change by another administrator in
between counts. Sending an invitation again and a password reset ask for none,
because both go to the address the account already has. A lower role and another
department ask for none either (section 5).

An organisation administrator resets the two-step sign-in of operators,
department viewers and, in the portal, employees; the super administrator resets
anybody's but their own; nobody resets their own account. A reset removes the
authenticator and the recovery codes, ends every sign-in of the account, and is
written to the audit log and emailed. For an employee, PhishAwareness checks the
administrator's code, because the portal holds no copy of an administrator's
key; while PhishAwareness does not answer, nothing is reset (503). The super
administrator's own is reset on the server, with
`python -m app.admin_recovery --reset-two-step`.

Replacing the authenticator ends the account's other sign-ins. The new app's key
waits 30 minutes at most and takes 5 wrong codes, counted on the key and not on
the account; the fifth is written to the audit log (`new_app_tries_used_up`),
and Cancel drops the key at once.

A password reset keeps two-step sign-in, so once that is set up, control of the
mailbox alone does not take an account over. There is one exception, in the
portal. When a closed account opens again, or when an address has another staff
record under another name, the sync sets the old password aside, removes the
authenticator and ends the sessions, because the address may be a new person's
by then. "Forgot password?" is the way in for whoever reads that mailbox now.

When a server cannot read an account's authenticator key, because it was saved
under another encryption key, the code step says so (`two_step_unreadable`) and
counts no try. A recovery code still signs in, and a reset works.

### The portal's administrators

An administrator of the portal is a console account. The portal sends the
address, the password and the code to the backend in one call
(`/api/v1/auth/verify`), which starts a separate session for the portal and
leaves the person's console session alone. Whichever of the three is wrong, the
answer is the same; an account whose code checks are paused gets it too. Three
refusals come after a right password and before the code is looked at:
`not_for_the_portal` (a department viewer, or another organisation's account),
`set_up_first` and `two_step_unreadable`. No code is used up by them. Such an
answer tells the caller that the password was right, so the owner is emailed 15
minutes later and an entry goes on the "To review" list, unless the owner
completes a sign-in to either app first.

The portal keeps the token of that session on its own server and sends it only
to the PhishAwareness it came from. It asks there whether the session still
stands: once a minute at most for reading, and before every change (any method
but `GET`, `HEAD` and `OPTIONS`). What has ended there ends here. The role and
the organisation always come from that answer, which must be about the same
account. Without an answer the portal goes on for up to 5 minutes after the last
good one and then refuses with a 503, and it waits 15 seconds before it asks for
that session again.

Changing the connection itself (the URL, the organisation or the service token)
needs the administrator's own code, checked by the PhishAwareness the session
came from. An organisation administrator can set only their own organisation
there; the super administrator any. An operator runs the training but cannot
change the portal's settings or its ticketing, publish lessons and policies,
reset anybody or read the Activity page.

The portal forwards the administrator's own address, browser and device cookie
with its service token, so the session records them, and so the administrator's
address pays for the sign-in and not the portal server's. It pays from a budget
of that portal's own, and all of one organisation's forwarded sign-ins together
have ten times the budget of one address. A forwarding whose token is wrong is
not believed: the caller's address is recorded, with no network.

### Service tokens and the portal's token

An organisation's scripts use service tokens: `pa_svc_` and 256 random bits,
shown once, kept as SHA-256, for named scopes (`events:write`, `campaigns:link`,
`scores:recompute`), good for a year at most and revocable at any time. They
open nothing that is meant for people, and the audit log names the actor
`service:<name>`.

The portal's own work uses the organisation's portal service token, made under
Manage, then Integration, and sent as `X-Portal-Token`. It opens seven endpoints
below `/api/v1/tenants/{tenant_id}/portal`, and no campaign, roster change or
user management:

- `GET /employees` and `GET /employees/by-email` read a person's name, address,
  department, job title, seniority, scores and in-person mark;
- `POST /employees/{employee_id}/risk-floor` and
  `POST /employees/{employee_id}/inperson-flag` set or clear the baseline floor
  and the in-person mark;
- `GET /sign-in-countries` reads the organisation's trusted countries;
- `POST /security-alerts` and `POST /review-summary` have the backend email the
  organisation's administrators, in the backend's own words. There is at most
  one alert an hour for an employee and kind (for the two country kinds, for
  each country as well), 50 a day for the organisation (and 100 of the two
  country kinds), and one summary a day.

The same token proves the address that the portal forwards with an
administrator's sign-in. So whoever steals it can read the staff list with its
scores, change those two marks, cause those emails and name a false address for
a sign-in; they still need the password and the code. A new token stops the old
one at once.

### New devices, networks and browsers

Both apps watch every sign-in and every signed-in request and tell the owner
what they notice. The User-Agent and the address are what the browser and the
network say: this tells a different browser from the usual one, it does not
identify anybody.

Each browser that completes a sign-in gets a device cookie (`pa_device` or
`portal_device`): 128 random bits, kept as SHA-256, httpOnly, SameSite=Lax, for
365 days. It opens nothing, and a sign-out keeps it. After a sign-in the owner
gets an email about:

- a new device, once a day at most for each app and browser;
- a new network, once a day at most for the account. A network is an IPv4 /24 or
  an IPv6 /48, and it is new when no completed sign-in of the person came from
  it in 90 days;
- a device cookie that had been given to another browser. The cookie is
  replaced;
- a sign-in that used up its tries, once an hour at most;
- every pause of the code checks.

The very first sign-in of an account brings neither of the first two. An email
the mail server refuses does not count as sent: the next such event mails again,
and the log names the event.

A session used from another browser than the one it signed in with ends at once
(`different_browser`). A request from a network that the session has not
confirmed, and that no completed sign-in of the person used in 90 days, is
paused with a 401 (`confirm_again`) until the owner types a code from their
authenticator app; the session has not ended, and the page sends the waiting
requests again afterwards. A waiting request that carries a code itself is not
sent again, because the same code would be refused: the page asks for the next
one. Only the sign-out is never paused. The code confirms that one network and
no other, and five wrong codes from one network end the session
(`network_code_failed`) and count on the account as well.

In that question both pages hold back anything but six decimal digits, of any
script, and say so; no try is counted. The browser's own list of digits decides
there. Six digits of a script the server does not know are sent and refused as a
wrong code, and six of a script the browser does not know are held back.

A copied device cookie, a pause of the code checks, another browser, wrong codes
from a new network, "This wasn't me" and a use from outside the trusted
countries are high-risk events. The person hears of them at once, and so do the
organisation's other active administrators. For an organisation administrator's
own account the super administrator hears too, as they do when there is nobody
else; the super administrator's own events go to them alone. The portal does not
know who an organisation's administrators are, so it tells them through the
backend. An alert that the backend refuses because the address is on no staff
list is given up. Any other refusal is tried again, and given up after a day
with a line in the log; the entry stays on the portal's Activity page.

A sign-in that stopped after the right password is emailed to the owner 15
minutes after its time ran out (at the portal's administrator pages 15 minutes
after the try), unless a completed sign-in followed. The same goes for a console
or an employee's session paused on a new network that nobody confirmed, 15
minutes after the pause. A session in the portal's administrator pages is paused
too, but nobody is emailed about the pause (section 5). There is at most one
such email an hour, and it lists up to 10 of them. Wrong passwords for an
existing account are counted in memory by the minute, so the refusal takes no
longer for it, and written by the upkeep job. They stand on the owner's Security
page and are never emailed; 20 within an hour put one entry a day on the "To
review" list. A wrong password for an unknown address leaves nothing.

"To review" is a list for administrators: the console's page of that name, and
the portal's Activity page for employees. It holds the high-risk events, the
sign-ins that stopped after a right password and heavy guessing. An
administrator marks an entry reviewed, with a note if they like; who did it and
when is kept and written to the audit log. When something new waits, the
administrators get one summary email a day.

### The Security page and "This wasn't me"

Every account has a page of its own with its running sign-ins, the ones that
wait for a code, its devices, its completed sign-ins and how each ended, what
was noticed, and the wrong passwords: the newest 100 of each, from 90 days. The
owner can end another sign-in there and forget a device, whose next sign-in is
then a new device's; a sign-in running on it goes on.

"This wasn't me" ends every sign-in of the account, for a console account also
those in the portal's administrator pages. It sets the password aside, cancels
the unused recovery codes, forgets every device, makes the networks of earlier
sign-ins new again, tells the administrators and emails the owner a link, good
for an hour, to choose a new password. The page says whether that link went out;
one that did not is on the "To review" list. The authenticator stays. What the
account made stays as well, because colleagues and scripts may depend on it, and
both emails list what a console account's sign-ins of the last 7 days made and
still stands: accounts it invited, roles it changed, service tokens, new
secrets, organisations. None of the three buttons asks for a code of its own,
since they only take access away. On a network the session has not used they
wait for the code, like every request.

### The upkeep job

A thread in each app runs every 5 minutes (`UPKEEP`, `PORTAL_UPKEEP`). It sends
the delayed emails, writes the wrong-password counts and fetches the country
data. Once a day it sends the administrators' summary and deletes, in batches of
500, sign-in records older than 90 days: events, devices, ended sessions, used
or expired account links and ended "Allow until" permissions (the lookup
service's answers after 7 days). The cleanup never touches an audit log, an
authenticator or an account. The portal's job also delivers its alerts and reads
the organisation's trusted countries; the backend's also recomputes every
organisation's scores once a night (`NIGHTLY_RECOMPUTE`) and, on SQLite, empties
the `-wal`.

Each email and alert is claimed by an UPDATE before it is sent, so two processes
do not send it twice. A step that fails does not stop the others. A busy
database is tried again at the next run; a failure that comes back is logged
about once a day, and a database error by its name, never with its text, which
holds the SQL.

### Trusted countries

An organisation can say from which countries its people sign in to the console,
to the portal's administrator pages and to the portal. Its administrators and
the super administrator set it in the console (Manage, then Settings): Off,
which is the default, Alert or Block; 1 to 30 countries; the organisation's time
zone, whose midnight ends its days; and a tick for a second source. A save needs
the administrator's own code, is written to the audit log and is emailed to the
other administrators, and the portal follows within 5 minutes. It is refused,
with nothing saved and the code not used, when this server has no country data
or cannot see the saver's address, when the second source is ticked and none is
set up, and when the saver's own network is outside the new list. The last one
keeps an organisation administrator from locking themselves out.

Where a network is comes from the internet registries' daily file, the NRO's
combined "delegated-extended" file
(`https://ftp.ripe.net/pub/stats/ripencc/nro-stats/latest/`). The upkeep job
fetches it once a day over HTTPS when its published SHA-256 has changed, checks
it against that sum and parses it. It replaces the copy in use only when each
registry still has at least 80% of its lines. A server without internet takes
the file with `python -m app.countries import <file or folder>`. The country is
the one the block was registered to. A private network counts as inside, one
that the file does not place counts as outside. Without any country data the
check is skipped, so nobody is locked out, and the administrators are told.

Alert lets a sign-in from outside go on, emails the person and the
administrators and puts an entry on "To review". Block stops it, once the
password and the code were right (403 `needs_approval`): no session starts, the
code is used up, a two-step set-up made there is undone, and a recovery code
typed there is spent, which the page and an email say. The refusal names no
country, because whoever typed the code may not be the owner and would learn
where to move. The emails go once a day for each person and country under Alert,
once an hour under Block; a session puts at most 20 such entries on record in an
hour, while the setting goes on applying to each request.

Running sessions are checked at every request in the same way. Under Block a
request from outside is refused with a 401 (`outside_country`) that does not end
the session: the next one from a trusted network works. The super administrator,
who belongs to no organisation, and service tokens are never checked.

There is one relief, the day trust. A device that completed a sign-in, or typed
the code to go on, on a network inside the trusted countries is not asked for
the code again on other networks inside until the organisation's midnight. It
holds for console users and employees, not for the portal's administrators.

The second source is an outside lookup service, IPinfo Lite, which the operator
sets up (`COUNTRY_LOOKUP=ipinfo` and its token `COUNTRY_LOOKUP_KEY`; the portal
has its own, `PORTAL_COUNTRY_LOOKUP` and `PORTAL_COUNTRY_LOOKUP_KEY`) and an
organisation ticks. Only a network's first address goes to
`https://api.ipinfo.io/lite/`: never the client's own address or who signs in.
The token travels in a header, no redirect is followed, and a question ends
after 5 seconds. A network is asked about when the file calls it inside; under
Block also when it does not, so that the time a code takes says nothing about
the list. An answer is used for 24 hours and deleted after 7 days. The service
can add a stop and never remove one: outside is what either source calls
outside. At a sign-in Block waits 2 seconds at most, and a later answer counts
from the session's next request. Three failures in a row stop the questions for
5 minutes, and at most 10,000 go out a day (`COUNTRY_LOOKUP_DAILY_MAX`), 50 for
one account in each process. Without an answer the file decides alone, and the
daily summary says how often that was.

The lookup's data is under CC BY-SA 4.0. Its credit line, "IP address data is
powered by IPinfo", linked to `https://ipinfo.io`, stands wherever one of its
answers is shown; an email that names one carries the line as plain text.

On a sign-in that Block stopped, another administrator, never the person
themselves, can let that person in with "Allow until": from the countries that
were outside then, from chosen ones, or from all countries, which needs that
administrator's code. It lasts to the end of a day at most 30 days on. The
person is emailed, a permission wider than the entry is emailed to the other
administrators as well, and Remove ends it at once. A sign-in that it lets in
stands on the person's Security page, and nobody is emailed about the country.
On the portal the other administrators are told through the backend before
anything is kept, of at most 20 such widenings for an organisation in 24 hours.
When they cannot be told, nothing is allowed; the same widening again within the
hour is kept without a second email.

The portal keeps its own copy of the setting and its own country data, so an
employee's sign-in never waits for PhishAwareness. The copy stands while
PhishAwareness is away; only when PhishAwareness itself has answered for a day
that it has no such organisation or setting does it turn to Off. The setting
page says when the portal last read it. `SIGN_IN_COUNTRIES=off` and
`PORTAL_SIGN_IN_COUNTRIES=off` are the emergency switches, each for its own app:
they make every organisation Off there. Any value but an on or an off word
counts as on.

## 4. Controls: data, requests and outside connections

### Who may do what

Each route either serves an account its own affairs or names the roles it takes
(`require_roles`). The super administrator passes at all of these.

| Action | Organisation administrator | Operator | Department viewer |
|---|---|---|---|
| Read the dashboards, export the scores | yes | yes | their department |
| Make, change and delete campaigns and people; import people and events; run the directory and GoPhish syncs; launch a GoPhish campaign; play a local run; recompute | yes | yes | no |
| Delete a campaign in GoPhish itself | yes | no | no |
| Accounts, service tokens, secrets, the GoPhish and directory connections, the scoring settings, the trusted countries, "To review" | yes | no | no |

Organisations and the AI provider page belong to the super administrator alone.
An organisation administrator invites, changes and removes operators and
department viewers; organisation administrators are the super administrator's.
An operator can delete any campaign of their organisation with its events and
scores, and any person with theirs. That cannot be undone, and the audit log
keeps the deleted one's id, not its name. Of a person it also keeps marks, an
HMAC-SHA256 of the address and of the ids GoPhish gave them, so that a GoPhish
sync does not bring them back. A change of a person's address leaves such a mark
of the earlier one. Whoever can read the database can test an address they guess
against a mark. Somebody who was removed under a version from before 23 December
2026 has no mark, and the next sync can bring them back once. Six kinds of
entries hold a person's address itself, and keep it after the person was deleted:

- that of a person added by hand;
- that of a GoPhish event the platform could not place, such as a click that came
  after the delete;
- that of an alert about somebody's sign-in to a portal;
- that of an "Allow until" on the portal that was wider than its entry;
- that of a wrong code an administrator typed on the portal, before the reset of
  an employee's two-step sign-in or an "Allow until" for all countries;
- that of two records of the same address, which an upgrade made into one.

### SQL, CSV and LDAP

Data access goes through SQLAlchemy with bound parameters. A few statements are
written out as SQL: those of the key rotation, the schema upgrades and SQLite's
own settings. The names in them come from the code, and no text of a request is
put into any.

A cell of the CSV export that begins with `=`, `+`, `-`, `@`, a tab or a
carriage return gets a quote in front of it, so that a spreadsheet does not run
it as a formula. An event that names a campaign or a person of another
organisation is refused, in JSON and in CSV; a bad row is counted, and the rest
of the file goes in. The LDAP search uses the filter an administrator has set,
and nothing a user typed is put into it.

### Events from outside

GoPhish's webhook is verified with the organisation's secret (HMAC-SHA256,
compared in constant time). The beacon must carry the organisation's token. Both
keep metadata only. The webhook reads the recipient's id out of the form's data
and drops the rest; the beacon refuses a post with any field it does not know,
and "submitted" is refused there too, since its token is public. A wrong token,
a wrong signature and an unknown organisation get the same 401, so the answer
does not tell which organisations exist.

An install with one organisation may use a server-wide secret and token
(`GOPHISH_WEBHOOK_SECRET`, `BEACON_INGEST_TOKEN`). With several, each needs its
own: outside a development environment its events are refused without one. In a
development environment, which is the default, the server-wide ones serve every
organisation, and while none is set, unsigned events are taken.

The webhook answers an event it cannot place with a reason code alone
(`campaign_not_linked`, `employee_not_found`, `another_rid`): the address, sent
back, would let whoever holds the secret try out the staff list. An
administrator still has to find out who was meant. So the server log names the
address, and so does a row in the organisation's audit log, which is safe there
because the request was signed. The beacon answers every post it takes with the same words, whether or
not it knows the recipient's id, and says nothing about an unknown one in the
log either. The events of an id it does not know wait for GoPhish to name it,
for a day at most and for 5,000 ids of an organisation. The beacon path
deliberately writes no audit row for them, because its token stands in a public
page and anybody could fill the audit log with rows.

### Stored secrets

An integration's secret can be written and replaced but not read back. The pages
say only whether one is set; a secret the platform makes itself is shown once,
when it is made. Neither the audit log nor the server log holds a value.

They are also encrypted in the database, with Fernet: `ENCRYPTION_KEY` for the
backend, `PORTAL_ENCRYPTION_KEY` for the portal. Under these keys stand

- in the backend, for each organisation: `webhook_secret`, `ingest_token`,
  `gophish_api_key`, `entra_client_secret`, `ldap_bind_password` and
  `portal_service_token`; the authenticator key of every account
  (`user_totp.secret`, and `pending_secret` while a new one waits); the
  install's Claude key (`ai_provider.api_key`);
- in the portal: the authenticator key of every employee
  (`portal_user_totp.secret` and `pending_secret`), the PhishAwareness token of
  every administrator's session (`portal_sessions.backend_token`), the service
  token (`settings.pa_service_token`) and the ticketing header
  (`ticket_config.auth_header_value`).

So a copy of a database alone opens none of them, as long as the key is the
install's own. Passwords, session tokens, links, recovery codes and service
tokens are not encrypted but hashed, as section 3 says. What the application
saves is always encrypted: a text that is itself one of our encrypted values,
taken from a copy of the database and saved as another organisation's secret,
comes back as that text and not opened.

A key is changed without losing anything: the old one goes into
`ENCRYPTION_OLD_KEYS` (`PORTAL_ENCRYPTION_OLD_KEYS`) and
`scripts/rotate_encryption_key.py` moves every secret to the new one. A secret
that a server cannot read, because its key is gone, stops only what needs that
secret, and the page says which one to enter again. The portal starts with such
secrets too.

A stored GoPhish key, LDAP password or ticketing header belongs to the server it
was saved for. When the scheme, the host or the port of the address changes and
no new secret comes with it, the old one is deleted, so an administrator who
changes the address cannot have the secret sent somewhere they can read it.

Values that earlier versions left behind are removed: a `portal.db` from before
the service token held an operator's address and password in clear, and the
portal's start blanks both columns.

### Connections to outside services

An administrator types some of the addresses the server then calls. These are
checked before they are saved and again before a call:

- GoPhish and LDAP: `http(s)` or `ldap(s)`, and a host that the server's
  operator allows. These are the server's own `GOPHISH_API_URL` and `LDAP_URI`,
  the hosts listed in `INTEGRATION_HOST_ALLOWLIST` (`.corp.example` includes
  subdomains, `*` means any public host), and this computer itself (`localhost`)
  while the install has one organisation. With several, `localhost` passes only
  when it is listed exactly or is one of those two settings. A link-local
  address, such as a cloud's metadata service, passes only when it is listed
  exactly.
- The portal's ticketing webhook: any public host, and an internal one only when
  `PORTAL_TICKET_HOST_ALLOWLIST` names it.
- Entra: Microsoft's two hosts, `login.microsoftonline.com` and
  `graph.microsoft.com`, and no other. The directory id an administrator types
  can only be an id or a domain name.

The portal's own connection to PhishAwareness is checked against no list of
hosts. Its address must begin with `http://` or `https://`, and changing it
needs the administrator's own code (section 5).

None of these calls follows a redirect, and LDAP referrals are not followed. An
answer has an end: 60 seconds and 50 MB for GoPhish, Entra and LDAP, 15 seconds
for the ticketing system, of whose answer only the first few KB are read. The
database connection is given back before the call, so a slow server of one
organisation does not hold up the others' requests to the database. An
organisation can have ten calls to its GoPhish, Entra and LDAP under way at
once; the next one is refused with a sentence and not sent.

The certificate of a GoPhish or LDAP server is checked for every host but
`localhost`, where GoPhish's own self-signed certificate is the norm.
`GOPHISH_VERIFY_TLS` and `LDAP_VERIFY_TLS` force the check on or off, and an
organisation can set its own for GoPhish under Manage, then Integration. A mail
server's certificate is always checked, and mail without TLS goes only to a
relay on the same machine.

### Claude, the AI provider

The emails of an organisation's local runs (below) may be drafted by Claude,
Anthropic's model. Every call goes through one package, `backend/app/ai`.

There is one key for the whole install. The super administrator saves it on the
console's AI provider page, and every endpoint behind that page
(`/api/v1/ai-provider`) is open to that role alone. Saving or removing the key,
and changing which organisations may use Claude, each need the administrator's
own authenticator code; the model and the caps are saved without one. The key is
write-only: no answer, log line or audit entry holds it, and the page says only
whether a key is set, when and by whom. It is stored encrypted and re-keyed with
the other secrets. Its column (`models.AIKeySecret`) decrypts only in the one
read made for a call and refuses every other, so the page opens even when the
key cannot be read. It is not accepted while `ENCRYPTION_KEY` is a value
published with PhishAwareness. Only an API key's form is accepted: `sk-ant-api`,
two digits and a dash, or `sk-ant-usr-`, then 80 to 300 letters, digits, dashes
or underscores. An OAuth token or an Admin key pasted by mistake is refused and
never quoted back.

A call goes to `https://api.anthropic.com` and nowhere else. The address is
fixed in the code, a redirect is not followed, and the `ANTHROPIC_*` variables
of the server's environment are ignored, except `ANTHROPIC_CUSTOM_HEADERS`,
which stops every call while it is set. A call ends for the person who asked
after 150 seconds at most, and no database transaction is open meanwhile. What
is sent is in section 5.

What comes back is untrusted text. Before a draft is kept,
`backend/app/ai/gate.py` takes web and email addresses, phone numbers, HTML,
template braces and invisible characters out of it, and stores a draft that is
then incomplete or too long as failed. The console draws a draft as text, never
as HTML, and the one link of an email is ours, never Claude's.

The caps are taken before a call is sent: at most two calls at once and one
draft at a time for a run; 50 drafts and 5 US dollars a UTC day on a new
install, the Test button and sample drafts counted too. A call's worst case is
reserved first and then settled to the cost worked out from the answer's token
counts. Three failures in a row stop the calls for five minutes. `AI_DRAFTS=off`
stops every call; a value that is neither on nor off is taken as off, the safe
side for a switch that spends money and sends data out.

### Local runs

A local run is a small phishing exercise whose emails go to a demo inbox in the
console; no email leaves the server. The organisation's administrators, its
operators and the super administrator make, approve, send and end one. A
department viewer is refused (403) on every endpoint of a run, and a request for
another organisation's run is refused or answered as not found. The super
administrator must have allowed the organisation first. A run takes at most 10
active people of that organisation, each with an address on a reserved domain
(`.example`, `.test`, `.invalid`, `.localhost`), which no real mailbox has; this
is checked when the run is made and again when it is sent. Nothing is sent
before a person has approved the draft each recipient gets and has ticked that
the run is authorised. Each recipient's link carries an id of 128 random bits.

The landing page (`/sim/l`) answers 404, as an unknown address does, unless the
request comes from the computer the backend runs on, names that computer's own
address (`127.0.0.1` or `[::1]`, never `localhost`) and carries no header a
proxy adds. A request that brings a cookie of a console session, or a form that
carries anything, records nothing. Its pages are fixed files: no text of a draft
is ever put on them, their form fields have no name, so that a sent form is
empty, and their content security policy runs only their own scripts, by a nonce
made for each answer. The page's script is in the page, which asks for no other
file, and never reads what is typed. What it saw goes to `/sim/seen`, which
stands behind the same checks and then does what the public beacon does, by the
same code: the same token, the same refusals.

A link records only while its run is running: Halt and Complete end that for
good. The public beacon records nothing for a local run that is not running, and
for a Link only run, whose page has no form, the click alone. The other ways to
a campaign refuse a local run: a GoPhish link, a change of its status, tier or
vector in Manage, and events sent through the API or a CSV file.

Each step is on the audit log: the run made, each draft with who asked for it
and which model wrote it, the approval, the send with its people, the halt or
completion, each open and report pressed in the inbox, and each event that the
landing page adds. A longer stay that only replaces a shorter one has no row of
its own.

### Input validation

Pydantic models hold every request to types, allowed values and lengths. The
framework would quote a refused value in its 422; both apps take it out, so a
refused password does not come back in an answer. A few messages of our own name
a wrong word, such as an unknown event type.

In the data a script may attach to an event (`event_metadata`), a field whose
name is or holds a credential's word (`password`, `otp`, `token`, `card`, ...)
is refused, however deep it stands: `user_password`, `smsOTP`, and harmless
names such as `token_count` and `card_id` too. Data more than 6 levels deep,
with more than 200 names and list entries, or with a name longer than 100
characters, is refused as well, the name before anything is worked out of it. A
text under any other name is kept as sent, so a script must send nothing a
person typed.

A text with a NUL character (0x00) never reaches either app's database: the
database layer of each refuses it before anything is sent, on SQLite and on
Postgres alike. A request that brought the NUL, in its path, its query or its
body, is answered 422 with one sentence. So is one whose body the application
read as a form, a file or a stream, or did not read at all, because the server
does not look at such a body again. When the NUL was in a text that another
system sent while the request ran, or in one kept from before, the answer is a
500 with a sentence of its own, and the server log names the request, the table
and the field, never the value. A staff file with a NUL is refused whole and its
row named. A directory or GoPhish sync passes over the one record, counts it as
not synced and takes the rest; the portal's sync passes over the one person, and
a ticket's row keeps a note in place of such a text.

A text kept before this check is not cleaned. Three queries find one. On SQLite
any text column may hold it:
`SELECT rowid FROM <table> WHERE instr(CAST(<column> AS BLOB), x'00') > 0`. A
json column of SQLite holds the escape `\u0000` instead:
`SELECT rowid FROM <table> WHERE instr(replace(<column>, '\\', ''), '\u0000') > 0`.
On Postgres only a json column can hold one:
`SELECT id FROM <table> WHERE <column>::text ~ '(^|[^\\])(\\\\)*\\u0000'`. The
last two tell the escape from the six characters `\u0000` typed as text by the
backslashes before it. Tests run each of the three on its own database.

### The size of requests and files

Both apps limit every request's body (`body_limit.py`) to 1 MB, and on the
upload addresses to the upload's own cap. A body that declares more is refused
before any of it is read. One that does not say how large it is gets cut off
where it passes the limit. The answer is a 413 either way. The upload addresses,
and the one that takes a script's batch of events, accept a body only from a
caller with a live sign-in or service token; anybody else gets the usual 401,
and nothing of the file reaches the disk. The GoPhish webhook has a limit of its
own, 256 KB.

The cap for a CSV file is `MAX_UPLOAD_MB`, 10 MB by default; a policy document
in the portal may have 15 MB. The two CSV imports read a file a row at a time,
each row only as wide as it is, so a small file of thousands of columns cannot
fill the memory (`backend/app/api/uploads.py`). The events import keeps no row
of the file, only the events it will store, until all are written at once. The
staff import keeps the people it will write, from a file of at most 50,000 rows,
and checks every row before it takes the organisation's lock.

A policy document must have one of nine endings (`.pdf`, `.docx`, `.html` and
the like), and its name on the server is made anew from safe characters, so it
cannot lead out of the folder. Signed-in employees get it from the policy folder
alone, and always as a file to save (`attachment`, `application/octet-stream`,
`nosniff`): an uploaded page never opens as one of the portal's.

### Lessons and policies written by administrators

The HTML of a lesson or a policy goes through an allowlist on the server
(`portal/app/sanitize.py`). Formatting tags stay. `<script>`, `<iframe>`, event
handlers, inline styles and `javascript:` links go. A text longer than 100,000
characters is refused, and so is one with so many unfinished tags that reading
it would hold the server. A lesson's link must be `http(s)`. A video must be an
`https` embed on YouTube, Vimeo or a host listed in `PORTAL_VIDEO_EMBED_HOSTS`;
the employee's browser loads it from there.

### Response headers

Every answer of both apps carries `X-Content-Type-Options: nosniff`,
`X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, a `Permissions-Policy`
and, but for the API description, a content security policy; the backend adds
`Cross-Origin-Opener-Policy` and `Cross-Origin-Resource-Policy`, both
`same-origin`. That holds for a 429, for what CORS answers itself and for a
crash's 500, whose body is the framework's own ("Internal Server Error") and
says nothing of the error; the traceback goes to the log. The policy of the JSON
API is `default-src 'none'`. The portal's page runs scripts from its own files
only and allows inline styles; it may not be framed, and it frames only the
video hosts above. API answers are `Cache-Control: no-store`. The portal page's
own files are `no-cache`, so a new page never runs with old scripts. Under
`ENV=production` `Strict-Transport-Security` is added, and `/docs`, `/redoc` and
`/openapi.json` are gone.

The console's files come from whatever web server an install puts in front of
them. `docs/Administration.md` ("Serving the console") gives the headers that
server must send. The development server that `run_web.bat` and `Start-Demo.bat`
start refuses to be framed and lets no other origin read it.

### Rate limits

Sign-in, the first set-up, the account links, "Forgot password?" and changes of
one's own two-step sign-in share a budget of 60 requests a minute for each
address in the backend (`RATE_LIMIT_PER_MINUTE`). The portal has a budget of the
same size for its sign-in, sign-up and link pages
(`PORTAL_RATE_LIMIT_PER_MINUTE`). The beacon has ten times that, the webhook
fifty times. In the portal an employee's second step, lesson heartbeats and exam
answers are counted for each person. An IPv6 caller is counted by its network: a
/64 has the budget of one IPv4 address, and a whole /48 ten times that.

### Outside a development environment

`ENV` and `PORTAL_ENV` name the environment, and only `development`, `dev`,
`local` and `test` count as development. Unset, `ENV` is `development`, and
`PORTAL_ENV` takes what `ENV` says. Under any other word, `staging` or a
mistyped `production` too:

- the apps refuse to start with a key published in this repository, with a
  `SECRET_KEY` or `PORTAL_SECRET_KEY` shorter than 32 characters, or with a
  malformed encryption key;
- the webhook and the beacon refuse what is not signed or carries no token;
- the rate limits are on;
- email goes only through a mail server, and its links must be `https`;
- the outbox viewer and "Load sample data" do not exist, and three settings made
  for trying things out have no effect: `DEV_LOOPBACK_COUNTRY`,
  `PORTAL_DEV_LOOPBACK_COUNTRY` and `PORTAL_CORS_ORIGINS=*`.

The `Secure` and `__Host-` cookies, `Strict-Transport-Security` and the missing
`/docs` need `production` (or `prod`) itself. A browser would not keep such
cookies from a staging server on plain http.

### Logs and the audit log

Both apps log to the standard output of their process, and uvicorn writes its
start lines and a crash's traceback to the standard error. Neither app keeps a
file: keeping and rotating both outputs is the host's work. Text from outside is
cut to one line of printable characters where it is logged, so it cannot forge
the next line, and most lines about email show an address masked. No password,
authenticator code, token or key is written to the log. The one-time code for
the first set-up is printed on the standard output while there is no super
administrator, so whoever can read that output can make the account.

The backend's audit log (`audit_log`) and the portal's (`portal_audit_log`) say
who did what and when. A row written by a person's request in the console also
names the session, the address and the browser; one by a script names the token.
Both outlive the account a row is about. The 90-day cleanup leaves both alone.
The program takes a row back itself in two cases: the record of an alert or a
summary that no administrator could be emailed, so that it is tried again, and
those of an organisation whose first invitation could not be sent.

Every time in the two databases is UTC. The console and the portal show it in the
time of the reader's computer.

### What a browser keeps

When drawing a page of the console fails, a card with one sentence and Reload
takes its place. The error goes to the browser's own console with its name, its
message and the components, never the page's text or data.

The console keeps these in the browser's `localStorage`, none of them a secret:

- the signed-in profile (`phish_session`: address, role, organisation,
  department and when the sign-in ends), until a sign-out, an end the server
  says, or the next sign-in;
- the super administrator's last organisation (`phish_org`, its id), until
  another is opened;
- for each organisation, the filters and the sort of People
  (`phish_people_view_<organisation id>`), never the search text; they go at a
  sign-out, at an end the server says and when another account signs in;
- the theme (`phish_console_theme`) and whether the sidebar is folded
  (`phish_nav_collapsed`).

A value of another shape than the console writes counts as none. The portal's
page keeps the theme and the fold (`portal_theme`, `portal_nav_collapsed`) and,
for one tab, a mark that a sign-in left there is still to be signed out; it
holds no token.

Each entry that the console writes in a tab's history carries a short mark made
from the signed-in account's address, with no address in it. The mark stays
after the sign-out, and in a tab the browser restores later. Someone with access
to that browser can test an address they guess against it, and so can a script
on the console's own address.

### Deleted data in the SQLite files

Every SQLite connection of both apps sets `PRAGMA secure_delete = ON`, whatever
SQLite's own default is. A delete then overwrites the row where it lies with
zeros: its table cell, its index entries and the pages it frees. In the portal
the zeros are in the file once the delete is committed. The backend runs in WAL
mode, so there its upkeep job empties the `-wal` at the end of every run
(`PRAGMA wal_checkpoint(TRUNCATE)`), and the zeros reach the file then. What can
still stand after a delete is in section 5. On Postgres nothing of this is set.

## 5. Known limits and accepted risks

What follows is known and has not been cured. Most of it was accepted because
the cure would break a feature or cost more than the risk is worth; where a cure
is only waiting, the text says so.

### Administrators and their sessions

- Lowering a role, changing a department and removing an account ask for no
  code. Somebody who holds an administrator's open session can do all three:
  take access away, or move a department viewer to another department, whose
  people and scores that account then reads. A new account or a higher role
  takes a code of the administrator's own app (section 3), which the session
  alone does not give. The audit log keeps every such change.
- "This wasn't me" takes back nothing that the account made. Its emails list what
  the account's sign-ins of the last 7 days made, ten entries at most and then
  how many more; the administrators have to remove what the owner did not make.
- An organisation administrator with their own password and phone can switch the
  trusted countries off, let one account in from all countries for up to 30
  days, and read every score of the organisation. The other administrators hear
  of the first two.
- The backend's audit log has no page and no export. It is read in the database,
  and whoever can write to the database can change it.
- Publishing or withdrawing a lesson or a policy in the portal leaves no entry
  on the portal's record. A policy keeps the address of who published it; a
  lesson does not.
- The portal has no button that deletes an account. Closing one ends its
  sign-ins; the name, the training done, the tickets and the record of what was
  done to it stay.
- The portal hears that somebody has left at its next sync, which runs every
  five minutes while the automatic sync is on. It closes no removed account
  while more than half of its accounts are missing from the staff list, which is
  the sign of a wrong tenant ID, so a portal with a single account does not
  close it. The account of somebody marked as departed in PhishAwareness is
  closed whatever the others look like.
- When an address passes to a new person of the same name and no sync closed the
  old account in between, the portal takes the two for one person. When it does
  see that the address has changed hands, the training done and an "Allow until"
  given to the old person stay with the account.
- The HTML of lessons and policies is written by organisation administrators and
  read by employees. It is cleaned (section 4), and those administrators are
  trusted, so what is left is a mistake in the allowlist.

### Outside connections

- The platform exists to call an organisation's own GoPhish, directory and
  ticketing system, some of them on internal addresses. A host the operator
  lists can be called, whatever answers there.
- A host name is looked up when it is checked and once more when the connection
  is made. A name server under an attacker's control can give two different
  answers (DNS rebinding). An egress allowlist in front of both apps is the
  cure, and the checklist asks for it.
- The address of the portal's own connection to PhishAwareness is checked for
  `http://` or `https://` only, because the backend is often on this same
  computer. An organisation administrator can enter an internal or link-local
  address there, a cloud's metadata service included. The portal's server then
  calls it and sends the portal's service token with the call. The change needs
  that administrator's own code and is on the portal's record.
- The ticketing webhook may go to any public host. Each ticket holds the
  person's name, address, department, job title, score and band.
- An `ldap://` address sends the service account's password over the network in
  clear, and an `http://` address the GoPhish key or the ticketing header. Use
  `ldaps://` and `https://`. `GOPHISH_VERIFY_TLS=0`, or the same choice for one
  organisation, accepts any certificate, so whoever stands between the servers
  can read the key.
- A slow outside server no longer holds database connections, but each waiting
  call holds one of the server's 40 worker threads for up to 60 seconds. One
  organisation can have ten such calls under way (section 4), so its slow server
  alone does not stop the others. Four organisations with ten each do. The
  look-up of a host name before the call is not counted.

### GoPhish landing pages

- The stay, the field focus and the typing on a GoPhish page come from a script
  in the visitor's browser. A browser that blocks trackers can refuse that
  script, and nothing says so. The click and the sent form still arrive, because
  GoPhish tells them itself, so a compromise depth measured there is a lower
  bound.
- The platform takes the script's signals only from the web addresses in
  `CORS_ORIGINS`. A page on any other address cannot report them, in any
  browser. Add a landing page's address only when the page is on another domain
  than the console, and then start the backend again
  (`docs/GoPhish_Integration.md`, section 5). Never add one on the console's own
  host or domain, another port included: its scripts could then call the API
  with the cookies of somebody who is signed in to the console.
- With "Capture Submitted Data" on, GoPhish itself keeps what people type into a
  landing page's named fields, except passwords. With "Capture Passwords" on as
  well it keeps the passwords too, in clear text. It sends the form with its
  webhook. The platform drops it, but by then it has crossed the network and
  stands in GoPhish's own database. A launch from the console warns when
  "Capture Passwords" is on and does not stop.
- The beacon's token stands in the page. Whoever received a simulation can use
  it to add clicks, stays and typing to their own record. A colleague's record
  needs that colleague's random id.

### Two-step sign-in

- Until an account has set it up, its password alone can set it up. Invitation
  links expire, and the Users table and the portal's employee list show who has
  not yet.
- The first step tells whether the password was right. What that is worth is
  limited by the second step and by the sign-in budget. That budget holds back
  one network; somebody with several can go on guessing passwords, and at the
  portal they can use up the budget that all administrators of an organisation
  share, ten times one address's.
- Someone who holds a password can try up to 29 codes a day without a pause:
  about 1 chance in 11,500 a day, as 3 codes in a million are valid at any
  moment. The owner is emailed when a sign-in uses up its tries, at every pause
  and after a sign-in that stopped, and the administrators find each of these on
  "To review".
- Recovery codes are kept as SHA-256 without a key of ours: 80 random bits
  cannot be guessed, and this way a change of key locks nobody out.
- A one-time code can be passed on by a look-alike page while it is typed.
  Sign-in that resists this (passkeys) is not part of the product; its training
  covers the look-alike page itself.
- A browser that does not send `Sec-Fetch-Site` (Safari before 16.4) does not
  say that a form came from another site. Another site can then start a sign-in
  there, for an account of its own that has no authenticator yet. A console or
  portal page opened afterwards takes that sign-in up and shows "Signing in as"
  with that account's address. Whoever sets it up without reading the address
  works in the other account.
- While PhishAwareness does not answer, nobody resets an employee's two-step
  sign-in, and nobody changes the portal's connection in Settings. If
  PhishAwareness has moved for good, the server's operator changes the
  connection in the `settings` row of the portal's database; an empty value
  falls back to `PA_BASE_URL`, `PA_TENANT_ID` or `PA_SERVICE_TOKEN`. A super
  administrator who sets another organisation there signs the old one's
  administrators out until it is set back.
- The portal's Activity page shows the newest 200 entries. Older ones stay in
  the database; there is no search and no export.

### New devices, "This wasn't me" and the emails

- After "This wasn't me" somebody who holds both the authenticator's key and the
  mailbox can still get back in, until the app is replaced or an administrator
  resets two-step sign-in. Resetting it automatically would let the mailbox
  alone take the account. The emails say to replace the app if its key may be
  known.
- An owner without their phone needs an administrator's reset after "This wasn't
  me", and the super administrator the server's
  `app.admin_recovery --reset-two-step`.
- Anyone with a live session can press "This wasn't me", End or Forget. They
  only take access away, and the administrators hear of the first. On a network
  that the session has not used they wait for the code, so an owner without the
  phone cannot press them there. They sign out and sign in again with a recovery
  code, or ask an administrator, whose reset signs them out everywhere.
- The code question of a new network has no Cancel and takes no recovery code:
  the way out is the sign-out. One left open is signed out on the server when
  the idle half hour runs out, and the person learns it when they type the code.
- The browser check compares the kind of browser and of system that the
  User-Agent names ("Chrome on Windows"), not its version. A copied session
  cookie used from the same kind of browser and a known network is not noticed.
  From a new network it meets the code question.
- A portal administrator's session that the portal ends, for another browser or
  for wrong codes, is told to nobody when PhishAwareness cannot be reached at
  that moment, or when the portal has no readable token for that session. The
  session ends all the same, and the portal's log says that nobody was told, and
  why.
- A pause of a session in the portal's administrator pages is emailed to nobody
  and stands on no page. So a copied cookie that is tried there from another
  network, with the same kind of browser, is stopped, but the owner and the
  other administrators hear of it only when five wrong codes end the session.
- An employee's alert beyond the organisation's budget of the day reaches no
  administrator by email. The entry stands on the Activity page.
- The portal's daily summary goes through PhishAwareness. While that cannot be
  told, or can email none of the administrators, the entries wait on the
  Activity page and count in the next day's summary, which says how many there
  are and never which.
- One device cookie serves both sign-ins of the portal. When an administrator is
  given a new one because theirs had been copied, an employee who then signs in
  on that browser looks like a new device, for one email.
- A code typed while the account's checks are paused is not counted against the
  administrator's network at the portal, because the portal cannot tell it from
  one that was looked at.
- Wrong passwords are held in memory until the next upkeep run. A process that
  stops loses up to five minutes of them, and at most 10,000 entries wait.
- A mail server that does not answer makes the upkeep job and an employee's
  alert wait, up to 20 seconds for each step. A delayed email that it refuses is
  tried again after as long as its events have waited, between 5 minutes and an
  hour, and given up when an event is a day old. One error line then names it. A
  sign-in that stopped after the right password stays on "To review"; a session
  paused on a new network is on record only. When one administrator got the
  summary and another's was refused, it is not sent again.
- The Security page and "To review" show the newest 100 entries of a kind from
  90 days. There is no search and no export, and the cleanup deletes older ones.
- The portal sets aside the networks of an administrator's sign-ins from before
  their "This wasn't me" by PhishAwareness's time, moved to its own clock. A
  portal sign-in completed in the very moment of the report counts as after it.
  A time that cannot be read sets nothing aside, and the log says so once.
- A session notes at most 10 networks it was paused on. It is paused on every
  other one too, without a record.
- A request without a usable address has nothing to compare and goes on as from
  a known network, which each process logs once. Behind a reverse proxy that is
  not named in `FORWARDED_ALLOW_IPS` (section 6) every client has the proxy's
  address, and no network is ever new.

### Trusted countries

1. The registries' file says where a block was registered, not where it is used.
   Clouds, multinationals, satellite and relay services and a phone that roams
   through its home network put people somewhere else. Some honest sign-ins are
   flagged, and a phone abroad may look inside. Hence Alert first, Block by
   choice, and "Allow until".
2. A VPN or proxy that leaves the internet inside a trusted country passes.
   Neither source can tell.
3. A block given to another country is wrong until the next good file, and a
   broken or compromised registry site could mislabel blocks until somebody
   notices: false alerts and stops, never lost data. IPv6 blocks smaller than a
   /48 count as unknown, so outside, unless the /48's first /64 is held. Teredo
   and 6to4 addresses and the registries' region codes EU and AP count as
   outside or unknown.
4. The day trust has a price. Whoever steals a session's cookies and its device
   cookie passes the code question on any network inside until the
   organisation's midnight. An organisation that wants the code on every new
   network keeps the setting Off. The portal's administrators have no day trust,
   so they are asked on each new network.
5. The check is as good as the client's address. Behind a reverse proxy it needs
   `FORWARDED_ALLOW_IPS`: with `*` any client could choose its own address, a
   private one counts as inside, and Block would check nothing. A request with
   no usable address is not checked, and the log says so at once and then about
   once a day. The setting page shows "Your address now".
6. The super administrator is never checked. If every administrator of an
   organisation is abroad under Block, the ways back are the super
   administrator, "Allow until", `SIGN_IN_COUNTRIES=off` and
   `app.admin_recovery`. The refusal says "Your administrators have been told"
   whoever was told; with no other active organisation administrator and no
   active super administrator, nobody was.
7. A save with the second source ticked waits 2 seconds for its answer about the
   saver's own network. Without one it goes by the file alone, and the page says
   so: a later answer may then put the saver outside.
8. The portal's service token vouches for the address the portal forwards, so a
   stolen one can name an address inside for an administrator's sign-in.
9. Where an organisation ticks the lookup service, IPinfo, a company in the
   United States, learns the networks its users sign in from and the server's
   own address. That is personal data processed there: its terms are at
   `https://ipinfo.io/terms-of-service`, its data-processing agreement, which
   every IPinfo account accepts, at
   `https://ipinfo.io/data-processing-agreement`, and its privacy policy at
   `https://ipinfo.io/privacy-policy`. The operator checks their own
   data-protection duties before setting it up. Unticking stops it, for the
   portal within 5 minutes. Unsetting `COUNTRY_LOOKUP` or its key stops it from
   the backend's next start; the portal has its own two, which count from the
   portal's next start. The file alone is a complete check.
10. A wrong or compromised provider can only add stops: false alerts and blocks
    until an administrator allows the person or unticks it. If it calls everyone
    outside under Block, the super administrator unticks it, or the operator
    unsets the key or sets `SIGN_IN_COUNTRIES=off` (at the portal
    `PORTAL_SIGN_IN_COUNTRIES=off`) and starts that app again. A provider that
    is down or over its limit leaves the file to decide alone, and so does
    whoever uses up the daily cap.
    A question that was sent and failed is not asked again for the sign-ins and
    sessions that asked it. One that was refused before it was sent is asked
    again after 5 minutes, or the next UTC day when a daily cap refused it. A
    leaked token lets others use up its limit.
11. An answer that comes after Block's 2 seconds lets that sign-in in by the
    file, and it has then replaced the owner's earlier session. "Outside" stops
    it from its next request, and a device with the day trust may make a few
    requests from such a network first. A late answer that meets a busy database
    is tried twice more, 2 seconds apart, and holds one of the lookup's 4
    workers for up to about 19 seconds. Still busy, it is logged with the
    session. Then only a later request of that session from that network puts it
    on record, and a day trust given with the question stays until the
    organisation's midnight. The name lookup (DNS) has no time limit of its own,
    so a slow resolver can hold a worker past the 5 seconds; the sign-in itself
    waits 2 at most.
12. A portal without a lookup service of its own goes by the file alone. A late
    "outside" that PhishAwareness's own service gives for an administrator's
    sign-in is emailed, but the portal does not refuse by it. When an "Allow
    until" let an administrator in from outside by the file alone, the question
    asked after that sign-in is PhishAwareness's in every case. Its answer is
    kept there for a day and judges that person's next sign-in from that
    network, not the running portal session, and nobody is told of it.
13. The 90-day cleanup keeps an entry while an "Allow until" on it is active, 30
    days longer at most.
14. The daily summary can be late or incomplete about the countries. When a run
    fails between marking an organisation's lines as said and mailing them, the
    lines come with a later run, or the next day if the process stopped in that
    moment. Within an hour of a start it does not say yet that a portal has not
    read its setting. A summary that could not be told at all is tried a day
    later, and the lookup's misses of the day before are then never told.
15. The setting page's figures about the lookup (its last answer, yesterday's
    misses) are the whole install's, so one organisation's administrators see
    when any organisation's sign-ins last asked it.
16. At the portal's administrator pages, an administrator who is also an
    employee under another address can allow their own employee account, since
    the portal compares addresses. A removed "Allow until" lets an
    administrator's own requests through until the portal's next check of their
    session, within a minute. "Am I still signed in?" and the code question tell
    PhishAwareness of a network outside once for each session, network and kind,
    which counts as the administrator's activity there.
17. A reset or activation link opened in a portal tab takes the tab over, also
    from the account signed in there or from a sign-in still on its way, whose
    late yes is signed out quietly. While the link's page is up, the tab shows
    neither "Still there?" nor Sign out for that account. A sign-out that could
    not be made is not shown there, and the account then stays signed in in the
    browser until another tab signs it out, the link's "Save my password" does,
    or the server ends it.
18. A process learns that the day's cap (`COUNTRY_LOOKUP_DAILY_MAX`) is met only
    when a question finds no place under it. The questions that already wait
    behind that one, 64 at most, are then not sent and not asked again for their
    sessions, nor is one that a database error stops before it goes out. The
    file alone judges those networks while the sessions last, and the summary
    counts them as unanswered.
19. On Postgres, when two administrators allow each other's stopped sign-ins in
    the same second, one is told that the server is busy and tries again.

### Claude and the local runs

- Anthropic is a processor where the super administrator has set a Claude key
  and allowed an organisation. For each draft, Anthropic (a US company) receives
  that organisation's name, industry and language, the chosen events' titles,
  descriptions, tags and dates, the tier, the attack vector and the run's
  department. The platform never sends it a person's name, email address, phone,
  office, start date, projects, job title or scores, a manager's name or role,
  the profile's key contacts or sending domain, the traced link or its id (but
  see the next point on an event's text). Like any HTTPS service it also sees
  the server's own address, and the client library names its version, the
  operating system and the Python version. The Test button and a sample draft
  send no organisation's data. The request pins no processing region. A draft
  that one Claude model declines may be passed by Anthropic to another of its
  models.
- The platform does not search an event's text for names. Addresses and phone
  numbers are taken out of it before it is sent, but a person's name written in
  an event's title or description would go to Anthropic. Today only the demo
  seed writes events, all made up; whoever adds others must keep people out of
  them.
- Anthropic deletes API inputs and outputs automatically within 30 days, except
  where it needs them longer to enforce its Usage Policy, to comply with the law
  or under another agreement. Content that its automated trust and safety
  systems flag as violating that policy is kept for up to 2 years, and the
  scores they gave it for up to 7 (its privacy centre, article 7996866:
  `https://privacy.claude.com`). By default it does not train its models on what
  its commercial products, the API among them, receive or answer (article
  7996868). Both were read on 22 December 2026 and can change, so check them
  again. The operator checks their own data-protection duties and reads
  Anthropic's usage policy (`https://www.anthropic.com/legal/aup`) before
  setting a key; removing the key or unticking the organisation stops it from
  the next call on, `AI_DRAFTS=off` from the backend's next start.
- Every copy of the database holds the Claude key, encrypted under this
  install's `ENCRYPTION_KEY`: a backup, the `.pre-<revision>-<time>.bak` a
  migration keeps, the demo's kept copy (`demo/phishawareness-demo.kept.db`) and
  the copies set aside beside it. Protect each as you protect `backend/.env`,
  which holds the key that opens them. A change of `ENCRYPTION_KEY` re-encrypts
  one database, not the demo's files: `backend/.env.example` says what to do for
  those before the previous key is removed. Removing the Claude key leaves it in
  the copies made before; revoking it in the Claude Console is what retires it.
- The output check is a list of rules and proves nothing. An address written in
  a way the rules do not know can stay in a draft, as text and never as a link.
  The last check is a person's, who reads the draft and approves it.
- The caps' day is the UTC day. The spend is an estimate, from token counts and
  a price table in the code; the Claude Console shows the real figure and can
  hold a monthly spend limit of its own. A call cut off by a crash or a stop of
  the server keeps its worst case reserved until midnight UTC, so less may be
  left for that day than the real spend would leave. The count of failures is
  kept in memory and starts again with the server.
- A local run works only on the computer that runs the backend. In the Docker
  setup, and behind a reverse proxy, its landing page answers 404, so no run can
  be followed there. A proxy on the same computer that passes the backend's own
  address as the host and adds no header of its own is not recognised: it would
  open the page to whoever reaches the proxy and holds a link.
- A link stands for its person, whoever opens it. A colleague at the same
  computer, or a program that opens links, records that person's click. The demo
  inbox's Open and Report are pressed by a manager in the person's place, and
  the audit log names the manager.
- A run's messages hold each person's first name, and in a Tier 3 run their
  manager's name and address, readable in the database as the staff list is.
  They are kept until the run or the person is deleted.
- The fields for the Claude key and for the other connections' secrets, in the
  console and in the portal, are text fields drawn as dots, because a browser
  offers to save what stands in a password field. A screen reader can read them
  aloud while they are typed, and the text can be copied until it is saved.

### Pages given back by the browser

- The browser's own pictures of a page are taken from the last frame painted
  before it was left: the swipe-back preview (Chrome on Android, Safari), the
  tab strip's, the tab switcher's and the system's app switcher's. The page has
  no say in them, and they can show what it showed.
- The cover hides and does not erase. A page kept in the browser's cache holds
  its data in memory until it comes back and an answer ends it, also a value
  shown only once: an authenticator key, recovery codes, a link's token and the
  passwords typed with it, a value just made in Manage. Such a value is dropped
  at the return and never shown again. It is not dropped at the leaving, which
  may lead nowhere: a person who only went to the authenticator app keeps the
  key.
- The page of a sign-in that is not finished, or of an account link, is not
  shown again at all after a return ("This page was left"); "Start again" loads
  the console fresh. The sign-in itself is not given up there. Until its time
  ends (30 minutes while two-step sign-in is being set up) it can be taken up
  again at that browser, by "Start again" or by loading the app, and its set-up
  shows the same key.
- A plain load of the console draws its menu from the stored profile (the
  address, the role and the department) before the server's first answer.
- When the answer to a finished set-up comes after its page was left for good,
  the console does not take it. It signs that new session out at once, as its
  own account, and the cover says that two-step sign-in was set up but its
  recovery codes were never shown. Recovery codes that were shown at a sign-in
  and are dropped at a return take their session with them in the same way.
  After a leaving that led nowhere only "Start again" drops them: it sends that
  sign-out before the page loads afresh and does not wait for its answer.
- Such a sign-out can fail. It is tried again while the page lives, and the
  cover says that the browser is still signed in, except where a pasted account
  link had replaced the screen. No try survives a load of the page. When the
  page did not survive in the browser's cache, the late answer still sets the
  browser's session, and no script is left to sign it out. In each of these
  cases the session ends by itself at its idle end.

### Deleted data in the SQLite files

All of this was measured with each app's own engine.

- Until the backend's upkeep job next empties the `-wal` (every 5 minutes), the
  database file keeps a deleted row that was in it, and the `-wal` keeps what
  was written before the delete.
- That run cannot finish while another connection holds an old snapshot, such as
  a database viewer left open, or the write lock. It waits 100 ms at most, and
  the next run tries again; a `-wal` that no run could empty for a day is a
  warning in the log once a day. While it copies the `-wal` into the file it
  holds the write lock: 15 to 16 ms for about 1,000 frames (4 MB), 156 to 188 ms
  for about 8,000 (34 MB). With `UPKEEP` off it never runs. After a stop between
  a delete and the next run, the `-wal` stands beside the file until the first
  run after the next start, which comes at once.
- What was deleted before this setting existed keeps its bytes until SQLite uses
  the space again or a VACUUM rewrites the file.
- A copy, whether a backup or the `<file>.pre-<revision>-<time>.bak` a migration
  keeps, holds what the file held when it was made, its free space too.
- The portal's `-journal`, deleted at each commit, and the backend's `-wal`, cut
  to nothing at each emptying, leave their blocks in the disk's free space,
  where SQLite cannot reach.
- A delete overwrites the row where it lies, not an earlier copy of it that
  SQLite left in an unused part of a page when it split or merged pages. That
  copy stands in the file, in both apps, until SQLite writes over it or a VACUUM
  rewrites the file. In a measurement, which is no bound, 2 of 300 employees who
  had been edited and then removed still had their names in the backend's file,
  and 23 of 1,500 rows deleted from a busy table still stood in the portal's;
  none of 2,610 recovery codes used, replaced or reset did, and none of the 721
  sessions that the cleanup deleted.

The key rotation makes a VACUUM each time it succeeds. To make one, stop the app
and run `python scripts/rotate_encryption_key.py --backup` from `backend/`, or
for the portal from `portal/`. With the key unchanged it re-encrypts the secrets
under the same key, rewrites the file and empties the `-wal`. It ends with 0, or
with 75 when the file could not be compacted: run it again.

Postgres keeps a deleted row in its data files and its write-ahead log until
their space is used again.

### Running a server

- The rate limits, the wrong passwords that wait, the lookup's pause after
  failures and its limit for one account are kept in the memory of each process.
  Two processes allow twice as much, and a restart begins anew. The launchers
  and the Docker image start one process.
- An office on one IPv6 /64 shares one budget, as an office behind one IPv4
  address does.
- On `ENV=staging`, or any other word that is neither development nor
  production, the session cookies are sent over plain http too, HSTS is missing
  and `/docs` is open.
- A recompute runs inside its request. One operator who starts 40 of them at the
  same moment, with a script, keeps every other request waiting for about half a
  minute.
- uvicorn's access log writes each request's method, path and query. The portal
  asks PhishAwareness about a person by their address
  (`/employees/by-email?email=...`), so the backend's access log holds the
  addresses of the employees who use the portal. Keep it as you keep the staff
  list.

## 6. Production deployment checklist

The order is the order of the work on a new server. Install the packages first,
as the `README.md` shows under "Setup without the scripts"; on Windows
`setup.bat` does it. `python` in the commands of this document is the one in
`backend/.venv`, which the portal uses too.

Settings go into `backend/.env` and `portal/.env` or into the environment, which
wins over the file. The script in the second box makes both files: add your
lines to them. The `.env.example` beside each shows what can be set. Never copy
it over a `.env` that is there, because that file holds the app's only
encryption key. `docker-compose.yml` starts Postgres and the backend alone and
takes its settings from a `.env` beside it; the portal and the console are set
up by hand in every case.

### Before the first start

- [ ] `ENV=production` for the backend and `PORTAL_ENV=production` for the
  portal, spelled exactly so. Both apps then refuse to start on a published,
  short or malformed key. Only `production` (or `prod`) turns every safeguard on
  (section 4, "Outside a development environment").
- [ ] Keys of this install's own: `SECRET_KEY`, `ENCRYPTION_KEY`,
  `PORTAL_SECRET_KEY` and `PORTAL_ENCRYPTION_KEY`.
  `backend/scripts/make_local_secrets.py`, run with the backend's Python, makes
  all four and writes them into `backend/.env` and `portal/.env`. With Docker
  the backend takes `SECRET_KEY` and `ENCRYPTION_KEY` from the `.env` beside
  `docker-compose.yml` and never reads `backend/.env`: put them there. Keep a
  copy of every `.env` in use, apart from the backups of the databases. Without
  the encryption key no authenticator code can be checked and every stored
  secret has to be entered again.
- [ ] The addresses people type, both `https`: `CONSOLE_URL` for the console and
  `PORTAL_URL` for the portal. Every emailed link points there. With an address
  that is not `https`, or with the default, no link can be sent: the first
  set-up, an invitation and a new organisation are refused with a sentence that
  names `CONSOLE_URL`, and "This wasn't me" takes the sign-ins away but says that
  its reset link was not sent. `PUBLIC_BASE_URL` is the backend's address as
  GoPhish and the landing pages reach it.
- [ ] A mail server for each app: `SMTP_HOST`, `SMTP_FROM` and, where it asks
  for them, `SMTP_USER` and `SMTP_PASSWORD`; for the portal the same names with
  `PORTAL_` in front. The first set-up needs it already. The reset link of "This
  wasn't me", the alerts and the daily summary are emails too. The connection to
  it uses STARTTLS on port 587. `SMTP_TLS=ssl` is for a server that wants TLS from
  the start (port 465), and `none` only for a relay on the same machine.
  `SMTP_PORT` sets another port, and `SMTP_CA_FILE` names the certificate file
  (PEM) of a company's own authority. The portal has the same three with `PORTAL_`
  in front.
- [ ] Databases. The backend: a managed Postgres
  (`DATABASE_URL=postgresql+psycopg2://...`), backed up. The portal: its SQLite
  file on persistent storage, `portal.db` unless `PORTAL_DATABASE_URL` says
  otherwise, backed up together with the uploaded policies in
  `portal/data/policies`. The portal is not made for Postgres: its packages hold
  no driver, and it does not upgrade its tables there. Its file holds every
  employee's account and authenticator key.
- [ ] `CORS_ORIGINS`: the console's `https` address, and a GoPhish landing
  page's only when that page is on another domain than the console. Never one on
  the console's own host or domain (section 5). `PORTAL_CORS_ORIGINS` stays
  empty.
- [ ] Hosts that administrators may enter: `INTEGRATION_HOST_ALLOWLIST` names
  the GoPhish and LDAP servers, or saving their addresses is refused.
  `PORTAL_TICKET_HOST_ALLOWLIST` names a ticketing system on an internal
  address; a public one needs no entry.
- [ ] Leave alone what is safe without a value. `RATE_LIMIT_PER_MINUTE` and
  `PORTAL_RATE_LIMIT_PER_MINUTE` are 60 outside development, and 0 turns them
  off. `GOPHISH_VERIFY_TLS` unset checks the certificate of every host but
  `localhost`; an organisation whose GoPhish needs something else sets it under
  Manage, then Integration.
- [ ] Keep the upkeep jobs on (`UPKEEP`, `PORTAL_UPKEEP`: on unless 0 / false /
  no / off; off only in the tests). Without them no delayed email and no daily
  summary goes out, no portal alert reaches the administrators, no wrong
  password is written down, nothing older than 90 days is deleted and no
  organisation's scores are recomputed at night. The country file is not fetched
  either, so on a new server the trusted countries check nobody until one is
  imported. The backend's `-wal` is not emptied, so a deleted row's bytes can
  stand in it.
- [ ] Leave the portal's automatic sync on (`PORTAL_AUTO_SYNC_SECONDS`, 300 by
  default). At 0 it runs only when an administrator presses Sync, and people who
  left the organisation keep their portal account until then. A `portal/.env`
  copied from an older example file may still say 0.

### The network

- [ ] End TLS at a reverse proxy in front of both apps and the console, and cap
  the size of a request's body there as well.
- [ ] Set `FORWARDED_ALLOW_IPS` to the proxy's address, for both apps (in Docker
  the address that the container sees). Never set it to `*`: any client could
  then choose its own address, and the network and country checks would check
  nothing. `run_api.bat` and `run_portal.bat` take it from `backend/.env` and
  `portal/.env`. A start command of your own needs `--env-file .env`, or the
  variable in the environment it starts in. uvicorn takes the value before the
  app reads its `.env`, so without either the line in the file does nothing and
  nobody is told.
- [ ] Start each app as one process, from its own folder:
  `python -m uvicorn app.main:app --port 8000 --env-file .env` in `backend/`,
  and the same with `--port 8100` in `portal/`. Both listen on `127.0.0.1` only.
  For a proxy on another machine add `--host`, and let nobody but the proxy
  reach the port. In Docker the backend's port is open on that computer only; set
  `API_BIND=0.0.0.0` in the `.env` beside `docker-compose.yml` for the same case.
- [ ] Build the console (`npm ci`, then `npm run build` in `frontend/`) and
  serve `frontend/dist/` on the API's own host name, with `/api` passed on to
  the backend. The web server must send the headers that
  `docs/Administration.md` lists under "Serving the console (the web host)".
  `run_web.bat` starts a development server and is not for this.
- [ ] Let the servers reach only what they need (an egress allowlist):

| Host | Which app | What for |
|---|---|---|
| your Postgres server | backend | its database |
| your mail server | both | every email |
| `api.pwnedpasswords.com` | both | the check of new passwords, unless `PASSWORD_BREACH_CHECK` and `PORTAL_PASSWORD_BREACH_CHECK` are `local` |
| `ftp.ripe.net` | both | the daily country file, unless `COUNTRY_DOWNLOAD` and `PORTAL_COUNTRY_DOWNLOAD` are 0 |
| the backend | portal | everything it asks PhishAwareness |
| your GoPhish and LDAP servers | backend | launches and syncs |
| `login.microsoftonline.com`, `graph.microsoft.com` | backend | the Entra sync |
| your ticketing system | portal | tickets |
| `api.ipinfo.io` | both | the lookup service, where one is set up |
| `api.anthropic.com` | backend | Claude, where a key is set |

### The first start

- [ ] Start the backend. While there is no super administrator it prints a
  one-time set-up code on its console. Enter it in the web console at once, with
  the super administrator's address, and finish the set-up through the emailed
  link, before the output is passed on to a log server that others read.
- [ ] Create the organisations. For each one, under Manage, then Integration,
  generate the webhook secret and the beacon token, and enter the first in
  GoPhish's webhook. Without them its events are refused. Leave "Capture
  Passwords" off on every GoPhish landing page. The organisation, each secret and
  the token in the next box ask for a code of your own authenticator app. A code
  works once, so wait for the next one between two of them.
- [ ] Generate the organisation's portal service token there too, and put
  `PA_BASE_URL`, `PA_TENANT_ID` (the id at the end of the webhook URL on that
  page) and `PA_SERVICE_TOKEN` into `portal/.env` before the portal's first
  start. One portal serves one organisation. Without a tenant ID the portal
  belongs to the organisation of whoever signs in to its administrator pages
  first, another organisation's operator included. `PA_BASE_URL` must be `https`
  unless the backend runs on the same machine, because the administrators'
  passwords and codes go there. `PA_VERIFY_TLS` stays on.
- [ ] Look at each app once. `/health` says `"status": "ok"`; the portal's is
  `degraded` while its mail or `PORTAL_URL` is not set, the backend's does not
  look at mail, so read its first log lines for that. `/docs` is a 404, and an
  answer carries `Strict-Transport-Security`. "Your address now", on the
  console's setting for the sign-in countries, names your own country and not a
  private network; if it does not, the proxy setting above is wrong.

### Where an organisation uses them

- [ ] Trusted countries: the folders `COUNTRY_DATA_DIR` and
  `PORTAL_COUNTRY_DATA_DIR` on persistent storage, or a file taken in with
  `python -m app.countries import`. With the lookup service, its token kept like
  the other secrets, and the data-protection check first (section 5).
- [ ] Claude, where a key is set: outbound HTTPS from the backend to
  `api.anthropic.com`; the data-protection check and Anthropic's usage policy
  first (section 5); a monthly spend limit in the Claude Console; every copy of
  the database kept as safe as `backend/.env`. Where Claude is not wanted:
  `AI_DRAFTS=off` in the backend's environment.

### From then on

- [ ] Back up both databases and test that a copy opens with the keys you kept.
  Keep the audit logs with them, and keep and rotate what the apps print on the
  standard output and the standard error, which is their log.
- [ ] After an upgrade read the first lines each app prints. A mail setting that
  cannot work is named there, and so is a word that `UPKEEP`,
  `NIGHTLY_RECOMPUTE`, `SIGN_IN_COUNTRIES` or `PORTAL_SIGN_IN_COUNTRIES` does
  not know. A mistyped `AI_DRAFTS` is named only when it is first read. A
  mistyped `PORTAL_UPKEEP`, `COUNTRY_DOWNLOAD` or `PORTAL_COUNTRY_DOWNLOAD` is
  never named and counts as on.
- [ ] Ask `/health` of each app with a monitoring tool; it needs no sign-in.
  `"password_check": "unavailable"` means that the list of leaked passwords cannot
  be read: the status is then `degraded`, and nobody can set a password. The
  portal's answer also has `mail` (`unconfigured` when it can send no email) and
  `auto_sync`, with the time of the last automatic sync and `ok`. A sync that
  failed does not change the status, so watch `ok` as well.

## 7. Testing and dependency audit

The checks behind this document are automated tests. The continuous integration
runs them on every push to the main branch and on every pull request
(`.github/workflows/ci.yml`); between two pushes the same commands are run on
the author's computer. `docs/Evaluation.md`, section 5, has the table of the
suites with the numbers of the last full run and its date; the commands there
print today's numbers.

A few places to look, in `backend/app/tests` and `portal/app/tests`:
`test_security.py` in each (headers; in the backend old tokens and formula
injection, in the portal the HTML cleaner), `test_local_run_events_rejected.py`
(events of another organisation), `test_mfa.py`, `test_outbound.py`,
`test_secret_dropped_with_its_address.py`,
`test_an_env_that_is_not_development.py` and `test_kept_nul_queries.py`. The
sentences of this document that name a limit, a setting or an address are held
to the code by tests of their own, among them
`frontend/src/SecurityGuide.test.js`.

Every package is pinned with its hash, and the installs refuse one that does not
match. The continuous integration asks for known weaknesses each time:
`pip-audit` for the packages of both apps, on Linux and on Windows, and
`npm audit` for the console's, which fails from the level "high" on. The last
recorded run of these audits, on 23 December 2026 at commit `fa7e85b0`, found
nothing.

## 8. Reporting a weakness

This is an academic project (Capstone 2), and its repository names no address
for reports. An organisation that runs the product should add one here, with a
policy for coordinated disclosure.
