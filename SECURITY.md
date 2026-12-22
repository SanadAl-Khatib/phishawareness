# Security Review & Secure-Coding Notes

*PhishAwareness - AI-Powered Phishing Awareness & Risk-Scoring Platform*
*Covers the measurement backend, the Awareness & Remediation Portal, and the
web console. This document records the trust model, the controls in place, the
hardening applied in the secure-coding pass, the residual/accepted risks, and a
production deployment checklist.*

---

## 1. Scope & method

Reviewed for: authentication & session handling, authorization + multi-tenant
isolation, injection (SQL / LDAP / CSV), SSRF, secret handling, input
validation, file uploads, rate limiting, transport/response-header hardening,
error/information disclosure, cross-site scripting, and dependency risk.

The review covered `backend/` (FastAPI measurement API), `portal/` (the
separate FastAPI training/remediation service), and `frontend/` (the React
console) plus the vanilla-JS portal SPA. Findings were fixed in code and locked
in with regression tests (`backend/app/tests/test_security.py`,
`portal/app/tests/test_security.py`).

## 2. Trust boundaries

| Actor | How they authenticate | Can reach |
|---|---|---|
| Console user (org_admin / operator / dept_viewer) | PhishAwareness sign-in in two steps - the password, then a code from the person's authenticator app (or a recovery code) -> server-side session (httpOnly cookie) | Their **own tenant** only (super_admin excepted) |
| Portal employee | Native portal account (PBKDF2) + two-step sign-in (the password, then a code from the employee's authenticator app or a recovery code - Phase 6c) -> server-side session: httpOnly cookie + session-bound CSRF, 30 min idle / 8 h, revocable | Their own training only |
| Portal admin | **Delegated**: the portal server checks the password and the authenticator's code (one call, one answer whichever is wrong) at the backend's `/auth/verify`, which starts a separate portal admin session; the portal keeps its token server-side (encrypted, never in the browser), re-checks it at most once a minute for reading and before every change (any method but GET / HEAD / OPTIONS - so a sign-in ended there changes nothing here from that moment while PhishAwareness answers; reading follows within a minute. While PhishAwareness does not answer, a change goes on for up to 5 minutes after its last good answer, then is refused (503); and for 15 s after a check it did not answer, a change does not ask again) (ended there -> ended here; role and organisation from the answer, which must be about the same account) and refuses after 5 minutes without an answer; the token goes only to the PhishAwareness the session came from | The single connected org |
| An organisation's scripts | Service token (`Authorization: Bearer pa_svc_...`) - per organisation, scoped, revocable | Only the endpoints of its scopes, for its own organisation |
| GoPhish server | HMAC-signed webhook | Post event *metadata* for one tenant |
| Landing page beacon | Shared ingest token | Post event *metadata* for one tenant - for a local run's link, only while that run is running |
| A local run's link (`/sim/l?rid=...`, Phase 9c) | The link's own random id, and only from a browser on the computer that runs the backend | Record the click and the sent form of that one person in that one running run. It reads nothing back |
| The two services to each other | Per-tenant service token over REST (`X-Portal-Token`) | The `/portal` signal surface only |

Everything an authenticated user reaches is scoped to their tenant by
`enforce_tenant`, and a departmental viewer is further scoped to their own
department. A departmental viewer is served only the campaigns that reached
their department's people - one of its active people was targeted or has an
event in it - and any other campaign is left out of every list and count, as
if it did not exist. A local run reaches them when it is sent; until then it is
in none of their lists. What an account has been shown in Campaign alerts is
kept on the server, per account and campaign (Phase 8, N1404): the
campaign's figure of submissions as that account is served it - a number,
never a name or an address. Each campaign of the campaigns read says the
department whose people its figures count (none for the whole
organisation); a mark says it back and is stored only when that is still
what the account is served (N1511), only for campaigns the account is served
(any other campaign id is passed over, with the same answer; a mark naming
an id that is not of a campaign id's shape is refused whole - 422, nothing
stored), and as the smaller of what the
server counts for that account then and the larger of what was stored and
what the alerts showed (N1513): an older page lowers nothing a newer one
marked, and a submission that came after the alerts' read stays new. It is
a count, not a list of people: as many people leaving as new ones
submitting reads as nothing new (N1503). A mark is not written to the audit
log - the account's own reading state, as its last-seen time is. The rows
go with their account, their campaign and their organisation, and when what
the account is served changes - a departmental viewer's department, or a
role to or from departmental viewer.

**Open the console on `localhost`, never on `127.0.0.1`** (Phase 9c). A
browser keeps cookies by host name, not by port. A local run's landing page
answers on the computer's own address only (`127.0.0.1` or `[::1]`), so a
console opened on `localhost` never sends it the console's cookies. A
request that brings one all the same (the console was opened on
`127.0.0.1`) gets the "This was a phishing simulation" page, and nothing is
recorded.

The measurement core **has no place for a credential**: there is no password or
secret column on the event path. A field that arrives with a credential's name
is not always refused, though:

- in the data a script attaches to an event (`event_metadata`) it is refused,
  with a 422 (section 3, "Validation", says which names, and what such data may
  still hold);
- beside an event's own fields, or beside the list of events, it is dropped, as
  every field the API does not know is: the answer is a 200 and does not say so;
- in a CSV file a column of exactly such a name (`password`, `token`, ...)
  refuses the whole file, with a 400; one that only holds such a word, as
  `user_password`, is dropped, as every column the import does not know is;
- the landing beacon refuses a post with any field it does not know, with a 422;
  GoPhish's webhook drops the form's content.

What is dropped is never stored or logged, but it did reach the server: a script
must send nothing a person typed, whatever the answer.

## 3. Controls already in place (verified)

- **Passwords:** PBKDF2-HMAC-SHA256, 200k rounds, per-user 16-byte salt,
  compared with `hmac.compare_digest` (constant-time). Both services.
- **Sessions (Phase 6a-1):** server-side. A sign-in's random token (256
  bits) lives only in an **httpOnly** cookie (`pa_session`; `__Host-` prefixed,
  `Secure` in production; `SameSite=Lax` everywhere - serve the built console
  on the API's own host, as Vite's proxy does in dev); the database keeps only `HMAC-SHA256(SECRET_KEY, token)`, so a copied
  database signs no one in and a new `SECRET_KEY` ends every session. A session
  ends after 30 minutes without a request, 8 hours after sign-in, on sign-out,
  when the same person signs in again (newest wins, one session per person per
  app - enforced by a partial unique index; the old browser is told when, from
  which browser family and network), or when the account's password, role or
  existence changes; a 401 says which (`{"detail", "code"}`). Each console
  tab names the account it shows (`X-Console-As`: the address, percent-encoded
  as UTF-8); a request whose session is another account's - live or ended, a
  sign-out included - is refused (409 `other_account`) before anything
  happens: no idle time moves, nothing is written, counted, paused, changed
  or signed out, no cookie is removed, and an ended one's end and newer
  sign-in are not told (Phase 8, N1005, N1127; checked after the
  same-browser check, before CSRF). A
  request without the header is not refused; the portal's admin sessions and
  an unfinished sign-in are not part of it. Cookie-
  authenticated state changes need the `X-CSRF-Token` value bound to that
  session (`HMAC(SECRET_KEY, "csrf:" + session id)`, `backend/app/api/csrf.py`).
  An audit row written by a person's request records its session id, IP
  address and browser; one written with a service token names the actor
  `service:<name>`. The session cookies live 8 h 30 min (the 8-hour end plus
  one idle period), so a browser still presents an ended session and is told
  why. Sign-in and sign-out wait at most 5 s for the database: a busy one
  answers 503 + `Retry-After` and writes nothing (a busy sign-out keeps the
  session - try again). The last-seen time (at most once a minute), a service
  token's last use and the super admin's visit note are written on the
  request's own connection and committed at once; when the database is busy
  the last-seen write backs off for 10 s instead of slowing every request.
  A page of either app the browser gives back from its back-forward cache (Back or
  Forward to a page that was left) shows nothing of the account on the
  browser's word alone (Phase 8, the user's Gate 2 choice G1): it is covered
  in its `pagehide` handler itself and again at `pageshow`, and uncovered only
  by a session question asked after its return and answered for that tab's
  account while the page is shown - never by an answer to a question sent
  before the page was left, nor by a "Stay" answered late; an end or another
  account shows its own screen, a screen that took the account's place only
  for a while (in the console: an account link's page, a sign-out the server
  answered busy) confirms nothing - the account's pages drawn again are
  covered again until that answer - and while the server does not answer, or
  has not answered within ten seconds, the cover stays and says so (but
  nothing new while the code to go on is asked for: that question is the
  server's answer; what remains: section 5).
  Scripts use
  **service tokens** (per organisation, scoped, SHA-256 stored, shown once,
  1-year default, revocable) - never a person's session. The portal's admin
  sign-in uses `/auth/verify`, which starts a separate portal admin session.
  The portal forwards the admin's own address and browser with its service
  token, so that session records them and the admin's address pays - on a
  sign-in budget of that portal's own, never that address's console budget
  (plus a per-organisation cap) - not the portal server's. The proof (the
  organisation's portal token, as its SHA-256) is remembered for 30 s per
  organisation (made-up names kept apart, so they never push a real one out),
  and names not remembered are looked up at most 10 x the sign-in budget a
  minute per caller address, on a count of their own - so made-up tokens or
  organisations cost no database read each beyond that, and a busy portal
  address never stops a real organisation's proof.
- **Two-step sign-in (Phase 6b):** every console account signs in with its
  password **and** a time-based one-time code from an authenticator app (TOTP,
  RFC 6238: SHA-1, 6 digits, 30 s, one step either side; standard library,
  pinned on the RFCs' test vectors) - there is no account without it and no
  switch to turn it off. The password signs nobody in: `/auth/login` starts
  an *unfinished* sign-in that opens nothing, kept in two cookies of its own
  (`pa_pending` httpOnly + `pa_pending_csrf`; SameSite=Strict, `__Host-`
  prefixed in production) - never the session's, so a sign-in begun in one
  tab leaves the session another tab uses alone. A browser has one such
  pair, and it belongs to the sign-in that set it: an answer removes a
  cookie pair (this one, or the session's at sign-out) only for a request
  that presented it, so another site's link or form can neither end a
  sign-in nor sign anyone out - nor start one: `/auth/login` refuses (403,
  before any password is checked) a browser request that the browser marks
  as another site's (`Sec-Fetch-Site`) unless it comes from an origin in
  `CORS_ORIGINS` (a console served from an origin of its own); a browser
  too old to say is held by the next rule only while its page is already in
  a sign-in of its own (section 5, two-step (6)). A second-step request must carry the CSRF
  value of the sign-in the cookie holds - a page still showing an earlier
  sign-in (another tab began a new one) is refused (`not_this_sign_in`) and
  nothing is checked, counted or ended, and the console sends the value of
  the sign-in the page itself began; a sign-in sent to the other step is
  refused (`wrong_step`), not ended. It lasts 5 minutes (30 while
  two-step sign-in is being set up) and gets 5 tries; neither limit can be
  extended on the page - an unfinished sign-in is a proved password and
  nothing else, so it must not stay open (the "essential" exception of WCAG
  2.2.1): when it runs out the cost is typing the password again, and the
  pages say the deadline where it is read out. The code completes it
  into a session with a **new** token (no fixation; the newest sign-in wins).
  An account without an authenticator sets one up at its first sign-in: the
  key - shown as a QR code that the page draws from rows of modules (no
  image, so any CSP allows it) and as text - belongs to that one sign-in and
  counts only once a code made from it is confirmed. Then ten **recovery
  codes** are shown once (80 random bits each, only their SHA-256 kept, each
  works once; using one is audited and emailed to the account). The key is
  stored Fernet-encrypted and takes part in key rotation. Each code is
  accepted **once** (one conditional UPDATE on the last used time step - of
  two requests with the same code exactly one wins, on SQLite and Postgres).
  Ten wrong codes within 15 minutes - or thirty within a day, for a guesser
  who stays under the quick count - pause the account's code checks: a right
  code is then not even looked at; the password step and running sessions
  are untouched, and the console's answer says until when (the portal's
  admin sign-in gives one answer whichever is wrong: a paused account reads
  "incorrect email, password or code" there until the pause ends, and the
  portal's sign-in page says so). The first pause lasts 15
  minutes; one that follows the end of the last within a day lasts longer -
  1 hour, 4 hours, then 24 hours each time - and from a day's thirtieth
  wrong code on every further one pauses again. Never for good: whoever
  holds a password must not be able to lock the owner out until an
  administrator steps in (an administrator's reset clears it). Guessing
  leaves a trace: a sign-in that used up its tries, the wrong code that
  paused an account and a refused step-up are each written to the audit log
  (`sign_in_tries_used_up`, `two_step_locked`, `step_up_refused`) with the
  sign-in, the address and the browser they came from - for the portal's
  admin sign-in the admin's own, as the portal forwards them. A person
  changing their own two-step sign-in (new recovery codes, another
  authenticator app) and an administrator **resetting** someone's lost one
  (org admin -> operators and department viewers; super admin -> org admins;
  nobody themselves) must each send a fresh code of their OWN authenticator -
  or, to change the app of a lost phone, one of their own recovery codes
  (used up, audited and emailed) - a step-up: a session alone, left open or
  stolen, changes nothing. A wrong
  one is a 403 counted on that account, never an ended session. A reset ends
  every sign-in of the account, is audited and emailed to it; the super
  administrator's own is reset on the server
  (`python -m app.admin_recovery --reset-two-step`). Replacing the
  authenticator ends the account's other sign-ins. The new app's key waits
  for the session that began the change 30 minutes at most and takes 5 wrong
  codes - counted on the key, not on the account; the last is audited
  (`new_app_tries_used_up`) - and **Cancel** drops it at once: a session left
  open or stolen later cannot guess at it for hours. The page says until when
  it waits; like the sign-in's, the limit is not extended (starting again
  costs one code). A **password reset keeps
  two-step sign-in** - control of the mailbox alone is not a takeover. The
  portal's admin sign-in sends password and code in one `/auth/verify` call
  and gets one answer whichever is wrong (a wrong code is counted on the
  account as at the console). An account the portal could never admit (not
  an administrator or operator, or another organisation's when the portal's
  token proves whose portal asks) is refused right after its password,
  before the code is looked at (`not_for_the_portal` with the reason, which
  the portal says in its own words): no code is spent and no session is
  started. That answer tells the caller the password was right, so the owner
  hears of it by email 15 minutes later and it goes on the "To review" list,
  unless the owner completes a sign-in to either app first. An account told to
  set two-step sign-in up first is treated the same way (N3763). When the
  portal cannot finish a sign-in after that call
  (PhishAwareness unreachable, its own database busy) it asks for a new
  code - the typed one may have been used. The upgrade that introduced all this ended
  every running sign-in. In the console the second step never reads as "you
  were signed out", a refused code says how many tries are left or until when
  the account is paused, and the recovery codes must be acknowledged before
  the console opens.
- **Two-step sign-in for portal employees (Phase 6c):** every employee signs
  in to the portal with the password **and** a code from an authenticator app
  (or one of ten recovery codes) - the same rules as the console's, from
  pinned copies of the console's code (`portal/app/accounts/{totp,mfa,qr}.py`;
  a test rebuilds each copy from the backend's file and fails on any drift):
  the password starts an unfinished sign-in in a cookie pair of its own
  (`portal_pending` httpOnly + `portal_pending_csrf`; SameSite=Strict,
  `__Host-` in production) that opens nothing; 5 minutes for the code (30 while
  setting two-step sign-in up), 5 tries, each code accepted once, the same
  escalating pause after ten wrong codes in 15 minutes or thirty in a day,
  the second step inside the sign-in rate limit, another site's page refused
  (`Sec-Fetch-Site`), a refused second step never read as "signed out". The
  page keeps the proof of the sign-in IT began and sends that - a newer
  sign-in from another tab is never counted on from it - and takes an
  unfinished sign-in up after a reload. An employee without an authenticator
  sets one up at the next sign-in (the entry is named "Awareness Portal", apart
  from a console entry the same person may have); the ten recovery codes are
  shown once and the dashboard waits until the employee says they are saved.
  The keys are Fernet-encrypted, and the portal's key rotation walks every
  encrypted column of every row (so a rotation also keeps portal admins
  signed in now). An employee's own changes - new recovery codes, another
  authenticator app (with the old app's code, or a recovery code when the
  phone is gone) - each need a fresh code of their own authenticator (403 /
  429, counted on their account, never a 401); the new app's key waits 30
  minutes / 5 wrong codes and **Cancel** drops it; replacing the app ends the
  employee's other sign-ins. A portal **organisation administrator** (not an
  operator) resets an employee's lost two-step sign-in - never an account with
  their own address - with a code of the ADMINISTRATOR's own authenticator,
  which PhishAwareness checks on the administrator's account
  (`POST /api/v1/auth/portal-session/step-up` with the portal's stored token of
  that admin session; counted and audited there like any step-up): the
  portal holds no copy of an administrator's key, and a portal admin session
  left open or stolen resets nobody. PhishAwareness not answering: nothing is
  reset (503). A reset removes the employee's authenticator and recovery
  codes and ends every sign-in of theirs. The sync does the same, and sets the
  password aside, when a closed account opens again and when an address has
  another roster record under another name, because the address may be a new
  person's by then; only there is the mailbox alone the way in. Using a
  recovery code, a change, a reset (the administrator as the actor) and the
  guessing traces
  (`sign_in_tries_used_up`, `two_step_locked`, `step_up_refused`,
  `new_app_tries_used_up`) are written to the portal's own `portal_audit_log`
  (no foreign keys: the record outlives the account), read-only for
  organisation administrators as the **Activity** list (the newest 200); the
  employee is emailed about recovery-code use, changes and a reset (no
  links). The first start of the portal with 6c ended every running employee
  session once (`two_step_required`), so everyone met the set-up at their next
  sign-in instead of up to 8 hours later.
- **New-device alerts, the Security page and "To review" (Phase 7a):** both
  apps watch every sign-in and every signed-in request, tell the owner what
  was noticed, and let them - and their administrators - act on it.
  *Devices:* each browser that completes a sign-in gets a device cookie
  (`pa_device` in PhishAwareness, `portal_device` in the portal; `pad_` + 128
  random bits, kept as a plain SHA-256, HttpOnly, SameSite=Lax, 365 days,
  `__Host-` in production; signing out keeps it). *At sign-in* the owner gets
  an email for a new device, for a new network (a /24 or /48 none of their
  completed sign-ins used in 90 days - at most one such email per account a
  day), for a device cookie another browser was given (high risk; the cookie
  is replaced), for a sign-in that used up its tries (at most one an hour) and
  for every lock of their code checks. A notice the mail server refuses (or the
  mail queue drops) does not count as told: its event loses the mark these
  limits read, so the next such event mails again, and the log names the event
  (review SF1). The same holds for the upkeep job's emails, sent once their
  claim is committed: a refused delayed email is due again at the next run,
  and a summary's entries none of their administrators got go in the next
  one; an employee's alert no administrator could be emailed comes off the
  record and is answered 503, so the portal's outbox tries again. The day of the upgrade is quiet: a
  person's first device is recorded without an email when it matches a sign-in
  of the last 90 days. *On every request with a session:* a session used from
  another browser than the one it signed in with ends at once
  (`different_browser`, high risk); a request from a network the session has
  not confirmed - and none of the person's completed sign-ins used in 90 days -
  is paused (401 `confirm_again`, not an end) until the owner types the code
  of their authenticator app (`POST /api/v1/auth/session/confirm`; the
  portal's employees `/api/portal/auth/session/confirm`, checked by the
  portal; the portal's administrators `/api/portal/admin/auth/session/confirm`,
  checked by PhishAwareness through the portal step-up, `at` "network"); the
  paused request then goes again (both apps' pages ask once for every request
  that waits) - except one that carries a two-step code (a step-up): the code
  that answered the pause has used that code's time, so the page does not send
  it again and asks for the next code (N125). Both apps' pages send only a
  complete code there (the user's Gate 2 answer A1): at most 64 characters
  that, with every white-space character dropped (the 29 that Python's
  `str.split()` drops, as `totp.normalise` does), are six decimal digits of
  any script - what the servers can read as the authenticator's code; one
  they cannot read counts as a wrong code. Anything else typed is not sent -
  no try is counted - and the field says "Type the 6 digits your
  authenticator app shows now."; a blank field is as before. The check uses
  the browser's own list of decimal digits: a browser whose list is newer
  than the server's can send six digits of a script the server does not know
  yet, and they are refused as a wrong code - as before this check. A browser
  whose list is older than the server's holds back six digits of a script it
  does not know: nothing is sent and no try is counted. Only the
  sign-out is not paused:
  End, Forget and "This wasn't me" on the Security page wait for the code like
  every other request, both apps (the user's Gate 2 answer A2 - see residual
  (3)). Each network is confirmed on its own - the owner's code
  elsewhere never lets another network in - and 5 wrong codes from one network
  end the whole session (`network_code_failed`, high risk; counted on the
  account's lock as well). *The high-risk events* - a copied device cookie, a
  lock, another browser, wrong codes from a new network, "This wasn't me" - are
  told at once to the person and to their administrators (the organisation's
  other active administrators; an organisation administrator's own account
  also to the super administrator; the super administrator's own only to
  themselves). The portal tells its employees' administrators through
  PhishAwareness: an outbox row per event, delivered by its upkeep job to
  `POST /api/v1/tenants/{tid}/portal/security-alerts` (the portal service
  token; closed kinds, the roster checked, one alert per employee and kind an
  hour - the two country kinds per employee, kind and place - and 50 per
  organisation a day, the country kinds 100 of their own; a "throttled"
  answer says why, and one the day's budget stopped leaves that country
  untold, so the portal queues it again); only the roster's refusal (`"code":
  "not_on_roster"`) gives an alert up - any other is tried again - and a time
  ahead of PhishAwareness's clock is told as now (review PY1). *A sign-in that stopped after the
  password* (no code, the set-up not finished, a network pause never
  answered) is emailed to the owner 15 minutes later unless a completed
  sign-in followed (one such email an hour; it lists at most 10 sign-ins, then
  how many more - and a session notes at most 10 networks it was paused on: on
  any other it is paused all the same, unnoted - N123), and it - like every high-risk
  event and heavy guessing - goes on the administrators' **To review** list
  (the console's "To review" tab for organisation administrators and the super
  administrator; the portal's Activity page), where an administrator marks it
  reviewed with an optional note (who, when and the note are kept and
  audited); PhishAwareness sends its administrators one summary email a day
  when something new waits (no links). *Wrong passwords* for an existing
  account are counted per minute in memory, off the request path (the 401
  writes nothing - no timing difference), written by the upkeep job and shown
  on the owner's Security page - never emailed; 20 within an hour put one
  entry a day on the "To review" list. Unknown addresses record nothing.
  *The Security page* (the console's Account view, every role; the portal's
  employee page "Security"): the running sign-ins (End for the others), the
  ones waiting for their code (End, one click), the devices of 90 days
  (Forget - behind a dialog that names the device and says what happens: its
  next sign-in counts as a new device, a sign-in running on it is not ended,
  it cannot be undone; Gate 2 C3), the
  completed sign-ins and why each ended, what was noticed and the wrong
  passwords - the newest 100 of each. **This wasn't me** (behind a dialog that
  says what happens) ends every sign-in of the account (`reported`), stops the
  password (the `!reset-by-owner` marker - every sign-in still costs one
  password hash) and emails a one-hour link to choose a new one (sent at once:
  the answer says whether it went; one not sent is on the administrators' list
  as `wasnt_me_mail_failed`, and the report stands - FX27), cancels the
  unused recovery codes, forgets every device and tells the administrators;
  the networks of the sign-ins before it count as new again (a session used
  from one asks for the code, the next sign-in from one is told - review S1),
  the portal administrators' portal sign-ins too: PhishAwareness's answers to
  the portal's admin sign-in and session checks carry the account's latest
  report (`reported_at`) and its clock (`now`), and the portal reads the
  report by its own clock (N129); the authenticator app stays (Gate 1 Q3).
  What the account made with a sign-in stays too, because colleagues and
  scripts may depend on it: an account it invited, a role it changed, a
  service token, a new secret, an organisation. So both emails list what its
  sign-ins of the last 7 days made and nobody has removed since (N3765).
  End, Forget and "This wasn't me" ask for no code of their own: they only
  take access away (on a network the session has not used they wait for the
  code like every request - see above). *The upkeep job*
  (a thread in each app, every 5 minutes; `UPKEEP` / `PORTAL_UPKEEP`) sends
  the delayed emails, delivers the
  portal's outbox, writes the wrong-password counts and the daily summary, and
  once a day deletes, in batches of 500, the sign-in records older than 90
  days (events, devices, sessions that ended, used / revoked / expired account
  links) - never the audit logs, the two-step tables or accounts; the
  backend's also recomputes every organisation's scores once a night
  (`NIGHTLY_RECOMPUTE`; each organisation's audit log says so), and on SQLite
  empties the `-wal` at every run, last (B1b -
  "Deleted data in the SQLite files", sections 3 and 5). Every email
  and outbox row is claimed by an UPDATE first, so two processes send it once.
  Each step of a run stands on its own: a busy database is logged (by name, never
  the error's text) and the next run tries again - except at the `-wal`'s
  emptying, where another connection keeping it from finishing is SQLite's
  answer, not an error: that run says nothing, and a `-wal` no run could empty
  for a day is a warning once a day; any other database error is
  logged by name about once a day, any other failure with its traceback, and
  the run goes on to the next step.
- **Trusted countries (Phase 7b):** an organisation can say from which
  countries its people sign in - to the console, to the portal's administrator
  pages and to the portal. *The setting* (the console's Manage -> Settings,
  "Sign-in countries"; the organisation's administrators and the super
  administrator; `GET` / `PUT .../manage/sign-in-countries`): Off (the
  default), Alert or Block, 1 to 30 trusted countries, the organisation's time
  zone (an IANA name - its days end at midnight there), and a tick for the
  second source below. A save needs the administrator's own authenticator code
  (a step-up, used once), is on the audit log and is emailed to the other
  administrators; the portal follows a change within 5 minutes. It refuses
  what would lock the organisation out or check nothing: Alert or Block with no
  country data on the server, with no address for the saving administrator, or
  from a network outside the countries being saved - by the registries' file
  or, with the tick, by the lookup service (no lock-out of the organisation
  administrator who saves - 409s with their reasons, the code not used); the
  tick without a lookup service. *Where an
  address is:* the network (a /24, or a /48 for IPv6) is looked up in the
  internet registries' daily file - the NRO's combined "delegated-extended"
  file (`https://ftp.ripe.net/pub/stats/ripencc/nro-stats/latest/`), fetched
  over HTTPS by the upkeep job once a day (`COUNTRY_DOWNLOAD`) when its SHA-256
  file says it changed, checked against that SHA-256, parsed and checked again
  (each registry at least 80% of the last good file's blocks; no overlapping
  blocks) before it replaces the copy in use (`COUNTRY_DATA_DIR`; a server
  without internet takes it, or the five registries' files, with `python -m
  app.countries import <file or folder>`). The country is the one the block was
  registered to - not where it is used. A private network counts as inside; an
  address the file does not place counts as outside. With no country data the
  check is skipped - never a lock-out - and the administrators are told (the
  setting page; the daily summary). *Alert* lets a sign-in from outside the
  trusted countries go on, emails the person and the administrators and puts
  it on "To review". *Block* stops it once the password and the code were
  right (403 `needs_approval`): no session, the code is used - a two-step
  set-up made there is undone, a recovery code used there is spent and its
  owner told, by email and on the page (the refusal's `recovery_used`: "The
  recovery code you typed is used up and will not work again." - only the
  right password and a right code reach that refusal, so it gives nothing
  away) -, the person and the administrators are emailed and it waits on
  "To review". Its sentence names no country: whoever typed the code learns
  nothing of the list (N324). The emails are bounded per person and country:
  one to the person and one to the administrators a day under Alert, an hour
  under Block; and a session puts at most 20 such entries on record an hour -
  past that, its uses from outside are neither recorded nor mailed that hour
  (the setting still applies to each; the log says so - N326). *Running
  sessions:* every request is checked as its sign-in was;
  under Block a request from a network outside is refused - a 401
  `outside_country` that is NOT an end: the session stands, the next request
  from a trusted network simply works, and both apps' pages say why until one
  does (both go by the order their requests were sent: a late answer to an
  earlier request neither ends the line nor brings it back - N467, FX68, N611,
  FX89).
  *The day trust* (Alert and Block): a device that completed a
  sign-in, or typed the code to go on (Phase 7a's N19), on a network inside
  is trusted until the
  organisation's midnight on every other network inside - the code to go on is
  not asked there (portal employees too; not the portal's administrators). *The
  second source (optional):* the operator may set an outside lookup service -
  IPinfo Lite, the one provider (`COUNTRY_LOOKUP=ipinfo` and its token
  `COUNTRY_LOOKUP_KEY`; the portal's own `PORTAL_COUNTRY_LOOKUP*`) - and an
  organisation may tick it. Then only a network's first address (never the
  client's own address, never who signs in) goes to `https://api.ipinfo.io/lite/`
  over HTTPS (the token in a header, no redirects, a size cap, a 5-second
  deadline), at most once a day per network, for networks the file calls inside
  - and under Block also at a right password from outside, so the time a wrong
  code takes tells nothing about the list (N325). A sign-in is outside when
  EITHER source says so: the service can add a stop, never remove one. At a
  sign-in, Block waits at most 2 seconds for its answer; a later answer counts
  from the next request. A breaker (3 failures in a row: no question for 5
  minutes), a daily cap (`COUNTRY_LOOKUP_DAILY_MAX`, 10,000) and a daily cap per
  account (50, counted in each process) bound it; without its answer the file
  decides alone, and the daily summary says how often that was. A question they kept back is asked
  again by the session's next request once 5 minutes have passed or the day
  has changed - a sign-in's, about the network it signed in from (FX16) -
  with the day trust that sign-in or code to go on gave, which an answer
  outside clears as a first answer would (FX82). One that either daily cap
  kept back is asked again only once the UTC day has changed - but not one
  the lookup had already taken: one a process took before it learned that
  `COUNTRY_LOOKUP_DAILY_MAX` was met, or one a database error stopped before
  it went out; their sessions do not ask about those networks again, and the
  file alone judges them (FX127, residual (21)). A session's question about
  one network counts as not asked once a UTC day at most, however often it is
  asked again - refused, or sent and failed (FX76, FX125). A sign-in counts
  there once, by the question asked after the file alone let it in - its
  password and code steps' own questions never count, refused or failed
  (FX121, FX125). A sign-in from outside that an allowance let in by the file
  alone asks that question too: an answer that places the network outside
  the trusted countries, in a country the allowance does not hold, stops the
  next request of a console session or a portal employee's session (FX126) -
  not a portal administrator's (residual (12)).
  IPinfo's data is under CC BY-SA 4.0:
  its credit line - "IP address data is powered by IPinfo", linked to
  `https://ipinfo.io` - is shown wherever one of its answers is (the setting
  page and the portal's Settings card, both review lists, both Security
  pages), and in these documents; an email that names one of its answers
  carries the line as plain text, on its own after the "From" - emails carry
  no links (FX35). *Allow
  until:* on a sign-in Block stopped, another administrator (never the person
  themself) may let that person in from outside until the end of a day at most
  30 days on (the organisation's days): from the countries that were outside
  then, from chosen countries (1 to 30), or from all countries - which needs
  that administrator's own code; the entry is marked reviewed with an optional
  note, the person is emailed, and an allowance wider than the entry is
  emailed to the other administrators (and the super administrator - who, when
  the account is not theirs to review, is told who can remove it: the
  organisation's administrators, FX116) - all on the record. Remove (asked first) ends one at once; the entries an allowance
  is active on have a list of their own ("Allowed"). The upkeep job deletes an
  allowance 90 days after it ended (removed or run out), the lookup's
  remembered answers after 7 days and its daily counts after 90 days - in
  both apps. *The portal* keeps its own
  copy of the setting (read from PhishAwareness by its upkeep job;
  PhishAwareness notes the reads - its setting page says when the portal last
  read it, or that it has not since the setting's last change, and its daily
  summary says when it has not for an hour), its own
  country data and its own lookup service, and checks its employees' sign-ins
  and requests itself - an employee never waits for PhishAwareness; its
  administrators' sessions are checked too (their allowances are
  PhishAwareness's), its new events reach the administrators through
  PhishAwareness (N12's two new kinds), and so does its daily summary. A
  wider allowance given on the portal is told through PhishAwareness first,
  bounded as N12 is: at most 20 an organisation in 24 hours, the same one
  once an hour (unless it was removed meanwhile: then it is told again -
  FX80, FX111), and only from a session the organisation's portal signed in
  (its forwarding proved at `/verify`) - nothing is kept that was not told.
  *Switches:* `SIGN_IN_COUNTRIES=off` (backend) and `PORTAL_SIGN_IN_COUNTRIES=off`
  (portal) make every organisation Off on that install - the emergency switch
  (any value but on or off is taken as on - the safe side; the start's log and
  the setting page say so: FX19);
  each is its own app's: with the backend's alone off, the portal still checks
  its sessions, and what it refuses is still put on record here (FX21);
  `DEV_LOOPBACK_COUNTRY` / `PORTAL_DEV_LOOPBACK_COUNTRY` give a loopback address
  a country for a test on one machine (any `ENV` but a development one
  refuses it). The super administrator is never checked (no organisation), and
  neither are service tokens (`pa_svc_`): the check is about people's sign-ins.
- **Claude, the AI provider (Phase 9c):** the emails of an organisation's
  local runs (below) may be drafted by Claude, Anthropic's model. Every call
  goes through one package, `backend/app/ai`. *The key* is one for the whole
  install. The super administrator saves it on the console's AI provider page;
  every endpoint behind that page (`/api/v1/ai-provider`) is open to that role
  alone. Saving or removing the key, and changing which organisations may use
  Claude, each need the administrator's own authenticator code; the model and
  the caps are saved without one. The key is write-only: no answer, log line
  or audit entry holds it, and the page says only whether a key is set, when
  and by whom. It is stored encrypted under `ENCRYPTION_KEY` and re-keyed with
  the other secrets. Its column (`models.AIKeySecret`) decrypts only in the
  one read made for a call and refuses every other, so the page opens even
  when the key cannot be read. It is not accepted while `ENCRYPTION_KEY` is a
  value published with PhishAwareness. Only an API key's form is accepted -
  `sk-ant-api`, two digits and a dash, or `sk-ant-usr-`, then 80 to 300
  letters, digits, dashes or underscores - so that an OAuth token or an Admin
  key pasted by mistake is refused, never quoted back. *The call* goes to
  `https://api.anthropic.com` and nowhere else: the address is fixed in the
  code, a redirect is not followed, and the `ANTHROPIC_*` variables of the
  server's environment are ignored, except `ANTHROPIC_CUSTOM_HEADERS`, which
  stops every call while it is set. A call ends for the person who asked after
  150 seconds at most, and no database transaction is open meanwhile. What is
  sent is in section 5. *What comes back* is untrusted text. Before a draft is
  kept, `backend/app/ai/gate.py` takes web and email addresses, phone numbers,
  HTML, template braces and invisible characters out of it, and stores a draft
  that is then incomplete or too long as failed. The console draws a draft as
  text, never as HTML, and the one link of an email is ours, never Claude's.
  *The caps* are taken before a call is sent: at most two calls at once and
  one draft at a time for a run; 50 drafts and 5 US dollars a UTC day on a new
  install, the Test button and sample drafts counted too. A call's worst case
  is reserved first and then settled to the cost worked out from the answer's
  token counts. Three failures in a row stop the calls for five minutes.
  `AI_DRAFTS=off` stops every call; a value that is neither on nor off is
  taken as off, the safe side for a switch that spends money and sends data
  out.
- **Local runs (Phase 9c):** a local run is a small phishing exercise whose
  emails go to a demo inbox in the console; no email leaves the server. The
  organisation's administrators, its operators and the super administrator
  make, approve, send and end one; a departmental viewer is refused (403) on
  every endpoint of a run, and another organisation's run is answered as not
  found. The super administrator must have allowed the organisation first. A
  run takes at most 10 active people of that organisation, each with an
  address on a reserved domain (`.example`, `.test`, `.invalid`,
  `.localhost`), which no real mailbox has; this is checked when the run is
  made and again when it is sent. Nothing is sent before a person has approved
  the draft each recipient gets and has ticked that the run is authorised.
  Each recipient's link carries an id of 128 random bits. *The landing page*
  (`/sim/l`) answers 404, as an unknown address does, unless the request comes
  from the computer the backend runs on, names that computer's own address
  (`127.0.0.1` or `[::1]`, never `localhost`) and carries no header a proxy
  adds. A request that brings a cookie of a console session, or a form that
  carries anything, records nothing. Its pages are fixed files: no text of a
  draft is ever put on them, their form fields have no name, so that a sent
  form is empty, and their content security policy runs only their own
  scripts, by a nonce made for each answer. The page's script is in the page,
  which asks for no other file, and never reads what is typed. What it saw goes
  to `/sim/seen`, which stands behind the same checks and then does what the
  public beacon does, by the same code: the same token, the same refusals. A
  link records only while its run is running: **Halt** and **Complete** end
  that for good. The other ways to a campaign refuse a local run: a GoPhish
  link, a change of its status, tier or vector in Manage, and events sent
  through the API or a CSV file. Each step is on the audit log: the run made,
  each draft with who asked for it and which model wrote it, the approval, the
  send with its people, the halt or completion, each open and report pressed
  in the inbox, and each event that the landing page adds. A
  longer stay that only replaces a shorter one has no row of its own.
- **Portal sessions (Phase 6a-2):** the portal has the same server-side sessions
  (`portal/app/sessions.py`): employees and administrators each get an httpOnly
  session cookie and a session-bound CSRF cookie (`portal_*` / `portal_admin_*`,
  SameSite=Strict, `__Host-` + Secure in production); 30 minutes idle, 8 hours at
  most, the newest sign-in wins (the old browser is told when / from which
  browser / network), a "Still there?" prompt two minutes before the idle end;
  lesson heartbeats do not count as activity. Two minutes before the 8-hour
  end the prompt only tells ("Your sign-in ends at HH:MM", "Keep working"
  first): that end is a security limit nothing extends - WCAG 2.2.1's
  exception for limits over 20 hours does not apply, its "essential"
  exception does (a session must end), and the user is warned ahead and
  loses nothing by staying on the page to save their work. A completed reset or confirmation
  link, and the sync seeing someone leave, end that employee's sessions. Each
  tab names the account it shows; a request for another account - a sign-out
  included - is refused (409) before anything happens. An employee's page drawn
  from what the tab has read already - no request - is drawn only while the
  browser's sign-in is still the one that was read under (its CSRF value, one per
  sign-in): after a sign-out, or another person's sign-in, in another tab, a page
  chosen in a tab left open is read again, and the server's answer (401, 409)
  takes the tab off the account (Phase 8, N1955). The page signs out only
  on the server's yes (otherwise it stays signed in and says so); a sign-out
  posted by another site (no cookie, no CSRF header) changes nothing; after
  saying why a sign-in ended, the page forgets it (`?ended=1` - a newer
  sign-in in another tab is left alone). An administrator's portal session
  keeps which PhishAwareness it came from: its token goes nowhere else (a
  changed address in Settings ends the session), changing the PhishAwareness
  connection in Settings - its URL, organisation or service token - needs
  the administrator's own code, which the PhishAwareness the session came
  from checks (`at: "connection"`; a session left open or stolen cannot
  point admin sign-in at a server of its own; an organisation administrator
  can set only their own organisation as the tenant - P14), the answer must be about
  that same account, a check that got no answer is not repeated for 15 s
  (the 5-minute rule still runs), and the request's database connection is
  released while PhishAwareness answers (3 s at most). No token is ever kept
  in the browser.
- **AuthZ:** role dependencies (`require_roles`) + per-tenant enforcement +
  department scoping. Destructive actions (delete campaign, delete user) are
  admin-only.
- **SQL injection:** all data access is through SQLAlchemy ORM / parameterized
  queries; no string-built SQL.
- **Inbound ingestion:** the GoPhish webhook is HMAC-verified (timing-safe); the
  landing beacon is token-gated. Both store **metadata only**: the webhook
  drops the form's content, the beacon refuses a post with any field it does
  not know. Both are behind the per-IP rate limiter. A local run's landing page
  (Phase 9c, above) records a click and a sent form itself, on the server; the
  public beacon still refuses "submitted", and records nothing for a local run
  that is not running; for a Link only run, whose page has no form, it records
  the click alone.
- **Secrets:** integration secrets (webhook/beacon/GoPhish/Entra/LDAP/portal
  service token) are stored write-only - status is exposed as a boolean,
  values are shown once at most (on rotate), and never logged (audit records
  booleans). Every one of these is also **encrypted at rest** with Fernet -
  the six backend Tenant columns (`webhook_secret`, `ingest_token`,
  `gophish_api_key`, `entra_client_secret`, `ldap_bind_password`,
  `portal_service_token`; `backend/app/crypto.py`), the install's Claude key
  (`ai_provider.api_key`, Phase 9c) and the portal's own
  `Setting.pa_service_token` and `TicketConfig.auth_header_value`
  (`portal/app/crypto.py`) - so a database dump or backup never exposes
  these in the clear, not just the API responses. The portal has no
  Alembic; an idempotent startup step (`ensure_secrets_encrypted`,
  called from the lifespan alongside the existing seed step) backfills any
  legacy plaintext value on boot.
- **Least-privilege service auth:** the portal's background automation
  authenticates to the `/portal` signal surface with a dedicated, rotatable,
  per-tenant token (`X-Portal-Token`) rather than a human operator/admin
  login - a leaked token can reach only those five endpoints, not campaign
  launch, roster, or user management. The portal's interactive admin login
  is a separate, unrelated delegated-auth check against PhishAwareness that
  persists nothing.
- **Observability of withheld detail:** the ingestion endpoints answer an
  unresolvable campaign/recipient with a generic reason code only
  (`campaign_not_linked` / `employee_not_found`), because echoing the
  looked-up email back would make a secret-gated endpoint a roster-
  enumeration oracle. The identifiers an operator needs are still recorded
  where only legitimate access can read them: both paths log them
  (`app/logging_config.py`), and the **HMAC-verified** GoPhish webhook also
  writes an `AuditLog` row. The beacon path deliberately writes no audit
  row for them - its token is embedded in a public landing page, so a row per
  request would let any reader of that page append unbounded rows to the
  tenant's audit trail. A rotated log absorbs that; the audit table cannot.
- **Upgrade hygiene:** credentials superseded by a design change are
  actively scrubbed, not merely abandoned. A `portal.db` created before the
  service-token change still held the operator's email and *plaintext
  password* in the columns the token replaced; nothing read them, and the
  encryption backfill only covers columns still in the model, so they would
  have survived indefinitely. The portal's startup schema patch now blanks
  both (blanking rather than `DROP COLUMN`: it works below SQLite 3.35 and
  does not rewrite the table).
- **Deleted data in the SQLite files:** every SQLite connection of both
  apps sets `PRAGMA secure_delete = ON` - the connect listeners of
  `backend/app/db/base.py` and `portal/app/db.py` (every engine: the apps',
  Alembic's, the key rotations') and the two connections of the copy taken
  before a migration or a key rotation. A delete then overwrites the row
  where it lies - its table cell, its index entries, the pages it frees -
  with zeros, on every SQLite build (the one Python bundles on Windows would
  keep its bytes). In the portal (SQLite's rollback journal) those zeros are
  in the database file once the delete is committed. The backend runs in WAL
  mode: its upkeep job empties the `-wal` at every run (every 5 minutes;
  `PRAGMA wal_checkpoint(TRUNCATE)`, its last step - it waits at most 100 ms
  for the database, then holds the write lock while it copies the `-wal`
  into the file), so the zeros reach the database file, and the `-wal`'s
  earlier frames are gone, at the job's next run. What a delete does not
  overwrite - an earlier copy of the row that SQLite's own page rebuilds
  left in an unused part of a page - and what else stays are in section 5,
  "Deleted data in the SQLite files". Postgres is not changed.
- **Validation:** Pydantic models enforce types, enums, and length caps
  throughout. In the data a script may attach to an event (`event_metadata`),
  a field whose name is or holds a credential's word (`password`, `otp`,
  `token`, `card`, ...) is refused, however deep it stands: `user_password`,
  `smsOTP`, and harmless names such as `token_count` and `card_id` too. Data
  more than 6 levels deep, with more than 200 names and list entries, or with a
  name longer than 100 characters, is refused as well - the name before anything
  is worked out of it. A text under any other name is kept as sent, so a script
  must send nothing a person typed. A text
  with a NUL character (0x00) never reaches either app's database: each
  app's database layer refuses it before anything is sent - on SQLite and on
  Postgres alike (Phase 8, N1806). A request that brought the NUL - in its
  path, its query or its body - is answered 422 with one sentence, and so is
  every request whose body the application read as a form, a file or a
  stream, or did not read at all: the server does not look at such a body
  again, so it counts as the request's (N2019). A 422 writes no line in
  either app's own log; the web server's access log - uvicorn's, on by
  default as the backend's Dockerfile and the portal's README start it -
  still records each request's method, path and query and its status, a NUL
  in them written as `%00`. A request that did not bring it - the NUL was in a text another
  system sent while it ran, or in one kept from before - is answered 500
  with a sentence of its own, and the server log names the request, the
  statement's table and the name of the value, never the value (N1816). A
  roster file's NUL refuses the whole
  import and names the file's row; a directory or GoPhish sync passes over
  the one record that holds one, counts it in its answer as not synced
  (N1827) and syncs the rest; the portal's sync passes
  over the one person, and a ticket's row keeps a note in place of a text
  that held one. Before, Postgres's driver refused such a text with an error
  of its own (a 500), and a json column kept it as an escape on which every
  later read of a value inside it (`->>`) failed. A text kept before this
  check is not cleaned. On SQLite any text column may hold one - `SELECT
  rowid FROM <table> WHERE instr(CAST(<column> AS BLOB), x'00') > 0` finds
  it, and for a json column `SELECT rowid FROM <table> WHERE
  instr(replace(<column>, '\\', ''), '\u0000') > 0` (once each escaped
  backslash `\\` is taken out, the stored text holds the escape `\u0000`
  only where a NUL was - never for the six characters `\u0000` as text; no
  JSON function is needed, so any SQLite the backend's Python can use runs
  it); on Postgres only a json column can - `SELECT id FROM <table> WHERE
  <column>::text ~ '(^|[^\\])(\\\\)*\\u0000'` (an odd number of
  backslashes before `u0000`: the escape, never the six characters `\u0000`
  as text). Tests run each of the three on its engine (review S56c-3).
- **The console's safety net (the user's Gate 2 answer E2):** an error while
  a page of the console is drawn shows a card - "This page could not be
  shown", one sentence and Reload - never a blank page. The error goes to the
  browser's console with its name, its message and the components it happened
  in - never the page's text, its props or its state. Only drawing is caught
  there: an error in an event handler or in a request's answer is handled
  where it happens, as before. What the console keeps in the browser's
  storage (the next point) is checked where it is read while drawing: a value
  of another shape than the console writes counts as none. The profile, an
  empty last organisation, the theme and the fold are then removed at once,
  so no reload meets them again (a profile of another shape: the signed-out
  page); People's saved view keeps only the filters and the sort People
  knows and is written again as soon as People is shown.
- **What the console keeps in the browser** (its `localStorage`, on that
  browser only - never a secret: the session's token is only in its httpOnly
  cookie):
  - the signed-in profile (`phish_session`: the account's address, role,
    organisation and department, and when its sign-in ends) - until a
    sign-out, an end the server says (a 401) or the next sign-in; a browser
    closed while signed in keeps it until the console is next opened there
    and hears that the session has ended;
  - the super administrator's last organisation (`phish_org`: its id) -
    until another is opened; a sign-out leaves it;
  - per organisation, People's saved view (`phish_people_view_<organisation
    id>`: its filters - department, band, role - and its sort, never its
    search text) - dropped at a sign-out, at an end the server says and when
    another account signs in on that browser; the same account signing in
    again keeps it (Phase 8, F3);
  - the theme (`phish_console_theme`) and whether the sidebar is folded
    (`phish_nav_collapsed`) - choices, not personal - until changed.

  Campaign alerts keep nothing there: what each account has been shown is
  kept on the server, per account (section 2; Phase 8, N1404). What earlier
  versions kept - Campaign alerts' `phish_campaign_alerts_<organisation id>`
  (per browser: each campaign's id and how many people had submitted in it)
  and `phish_signing_in` - is removed when the console loads.

  The tab's history holds one thing more (Phase 8, N1562): each entry the
  console writes in a tab's history carries a short mark made from the
  signed-in account's address (no address in it); it stays in the tab's
  history after the sign-out, so someone with access to that browser can test
  an address they guess against it - and in a tab the browser restores later;
  a script on the console's own address can read it too.


## 4. Hardening applied in this pass

**Transport / headers**
- Added a **security-headers** middleware to both services: `X-Content-Type-
  Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`,
  `Permissions-Policy`, and a **Content-Security-Policy** (`default-src 'none'`
  on the JSON API; a locked, self+inline policy on the portal SPA with
  `frame-ancestors 'none'`, `object-src 'none'`, `base-uri`). `Strict-Transport-
  Security` is emitted in production. In both services it is the outermost
  middleware, so every answer gets these headers on its way out - a rate
  limiter's 429 and an answer CORS makes itself included (the portal's since
  Phase 8, RS4). A crash's 500, which the framework makes outside every
  middleware, gets them too - from the same list, with `Cache-Control:
  no-store` wherever it is; its status and body stay the framework's own
  ("Internal Server Error", nothing of the error) and the traceback goes to the
  log as before (Phase 8, N1006). API answers are `Cache-Control: no-store`: the
  backend's, and since Phase 8 the portal's - every answer under `/api/`, and the
  development outbox's pages under `/dev/` (they hold live account links).
  The portal page's own files (`/` and every `.html`, `.js`, `.css` file) are
  `Cache-Control: no-cache`: the browser asks again at each use (an unchanged
  file is a short 304), so a new page never runs with old scripts (Phase 8).
  A browser that kept the page from before Phase 8 by its own guess still asks
  for the old `/app.js`: that address now answers with one reload, which brings
  the new page; the style sheet moved to `/css/portal.css`, so an old cached copy
  is never paired with the new page (item 1b).
- **Interactive API docs (`/docs`, `/redoc`, `/openapi.json`) are disabled in
  production** on both services.

**Auth / sessions**
- **No JWTs any more:** the console moved to server-side sessions in Phase 6a-1,
  the portal in Phase 6a-2; an old token - even one correctly signed - opens
  nothing, and PyJWT is no longer a dependency.
- **Two-step sign-in for every console account and for the portal's
  administrators** (Phase 6b; §3): an authenticator app's code after the
  password, recovery codes, replay protection, a lock on repeated wrong
  codes, and a step-up code before a reset or a change of one's own -
  **and for every portal employee** (Phase 6c; §3), including the
  employee's own page, an organisation administrator's reset behind the
  administrator's own code, and the portal's Activity list.
- The portal now has a **production secret fail-fast** (mirrors the backend):
  it refuses to start under `PORTAL_ENV=production` on the dev secret.
- Added a **per-IP rate limiter on the portal auth endpoints** (register / login
  / admin-login) to blunt credential brute-forcing. In both apps an IPv6 caller
  is counted by its network (N3762). One /64 has the budget of one IPv4 address,
  so an office on one /64 shares it the way an office behind one IPv4 address
  does; a whole /48 has ten times that.

**Injection / integrity**
- **CSV export** now neutralises spreadsheet **formula injection** (cells that
  begin with `= + - @` or a control char are quoted).
- **Event ingestion** (JSON + CSV) now rejects events that reference a campaign
  or employee **outside the caller's tenant**, closing a cross-tenant integrity
  gap, and the CSV parser is per-row fault-tolerant (a malformed row is counted,
  never a 500).
- **LDAP** search uses an admin-set filter with **no user-supplied
  interpolation**, so there is no LDAP-filter injection surface.

**File uploads and request size**
- Both apps limit **every request's body** (`body_limit.py`, N3766): 1 MB, and on
  the upload addresses below the upload's own cap. A body that declares more is
  refused before any of it is read; one that does not say how large it is gets
  cut off where it passes the limit (413 either way). The upload addresses, and
  the one that takes a script's batch of events, accept a body only from a
  caller with a live sign-in or service token (N3767). Anybody else gets the
  usual 401, and nothing of the file reaches the disk. The GoPhish webhook keeps
  its own limit of 256 KB.
- All uploads are **size-capped** (event/roster CSV via `MAX_UPLOAD_MB`, default
  10 MB; portal policy docs 15 MB) so a large file can't exhaust memory. The
  two CSV imports read a file a row at a time, each row only as wide as it is,
  so a small file of thousands of columns can't either
  (`backend/app/api/uploads.py`). The events import keeps no row. The roster
  import keeps the people it will write, from a file of at most 50,000 rows,
  and checks every row before it takes the organisation's lock.
- Portal policy uploads are **extension-allowlisted** and the stored filename is
  **sanitised** (basename + safe charset), preventing path traversal. A
  document is given to signed-in employees alone, only from the policy folder,
  and always as a file to save (`attachment`, `application/octet-stream`,
  `nosniff`) - an uploaded page never opens as one of the portal's.

**XSS**
- Admin-authored **lesson / policy HTML is sanitised server-side** through an
  allowlist parser (`portal/app/sanitize.py`): formatting tags are kept;
  `<script>`, `<iframe>`, event-handler attributes, inline styles and
  `javascript:` links are stripped. Module **resource/embed URLs are restricted
  to http(s)**.

**SSRF surface**
- Operator-configured outbound URLs are **scheme-validated**: the portal ticket
  webhook and PA connection must be `http(s)`, the GoPhish base URL `http(s)`,
  and the LDAP URI `ldap(s)`. These endpoints remain admin/operator-gated and
  audit-logged (see §5). The ticket webhook's stored auth header belongs to the
  server it was saved for: a new scheme, host or port without a new header value
  deletes it.

**Fail-closed outside development**
- The GoPhish webhook and the landing beacon **reject unsigned/untokened
  requests** under every `ENV` that is not a development one (`development`,
  `dev`, `local` or `test`), so also under `staging` or a mistyped `production`.
  In development they stay permissive as long as no secret is configured. The
  sign-in limit's default (60 a minute) follows the same list in both apps
  (N3768). The `Secure` and `__Host-` cookies, HSTS and the hidden `/docs` still
  need `production` itself, because a browser would not keep those cookies from
  a staging server on plain http.


## 5. Residual & accepted risks

- **SSRF by design.** The whole point of the integrations is that an operator
  points the platform at *their* GoPhish server, *their* directory, and *their*
  ticketing webhook - some of which are internal hosts. We scheme-validate and
  gate these to admin/operator + audit them, but we do not (and cannot) block
  internal targets without breaking the feature. In a locked-down deployment,
  put the services behind an **egress allowlist / proxy** so they can reach only
  the intended integration hosts.
- **Admin-authored HTML.** Portal admins can write lesson/policy HTML that other
  employees view. It is sanitised (§4), and admins are trusted operators
  (verified against PhishAwareness), so this is a low-severity, defence-in-depth
  item rather than an open XSS.
- **Portal service credential - resolved.** Background escalation used to run
  on a stored operator/admin login, so a compromised portal process carried
  the full operator blast radius. It now authenticates with a dedicated,
  minimally-scoped, rotatable token limited to the `/portal` signal surface
  (see §3, "Least-privilege service auth") - moved here from an accepted
  risk to a verified control.
- **GoPhish TLS.** GoPhish ships a self-signed admin cert, so `GOPHISH_VERIFY_TLS`
  defaults off for the local admin API. Set it **on** with a real certificate in
  production. This is now a **per-tenant** setting (Manage -> Integration ->
  GoPhish sync), not just a server-wide env var - each tenant verifies (or
  skips) TLS against its own GoPhish server independently, so one tenant's
  self-signed cert can't force every other tenant sharing this deployment to
  also disable verification.
- **Deleted data in the SQLite files - what still stands (B1).** Measured
  with each app's own engine. (1) The backend runs in WAL mode: until its
  upkeep job's next run (every 5 minutes) empties the `-wal`, the database
  file keeps a row that was in it, and the `-wal`'s frames written before
  the delete - the row's insert, say - keep its bytes. (2) That run cannot
  finish while another connection holds an old snapshot (a database viewer
  left open) or the write lock: it waits at most 100 ms for them and the
  next run tries again; a `-wal` no run could empty for a day is said in the
  log, a warning once a day. When it does run, it also holds the write lock
  while it copies the `-wal` into the file - measured (R2): 15-16 ms at about
  1,000 frames (4 MB), 156-188 ms at about 8,000 (34 MB); a writer whose own
  wait runs out first (a session's touch waits 500 ms) is skipped and tries
  again later. Nor does it run with the job switched off (`UPKEEP`).
  A stop between a delete and the next run leaves the `-wal` beside the file
  - neither app closes its connections when it stops - until the first run
  after the next start, which comes at once. (3) The setting does not reach back: what was deleted before
  this version keeps its bytes until SQLite reuses the space or a VACUUM
  rewrites the file - the key rotation (`scripts/rotate_encryption_key.py`,
  which `make_local_secrets.py` runs) VACUUMs the file and empties the `-wal`
  each time it succeeds. (4) A
  copy - a backup, or the `<file>.pre-<revision>-<time>.bak` a migration
  keeps - holds what the file held when it was made, free space and all.
  (5) The portal's `-journal`, deleted at each commit, and the backend's
  `-wal`, cut to nothing at each emptying, leave their blocks in the disk's
  free space, where SQLite cannot reach. (6) A delete overwrites the row
  where it lies, not an earlier copy of it that SQLite's own page rebuilds
  (a page split or merge, as rows around it are added, changed or removed)
  left in an unused part of a page still in use: that copy stands in the
  database file - in both apps, the backend's after its checkpoint too -
  until SQLite writes over that space or a VACUUM rewrites the file.
  Measured (R2), not a bound: 2 of 300 employees an administrator had edited
  and then removed still had their names in the backend's file after the
  job's run; 23 of 1,500 rows deleted from a busy table in the portal's
  file; 0 of 2,610 recovery codes used, replaced or reset, and 0 of 721
  sessions the 90-day cleanup deleted.
  The key rotation makes a VACUUM each time it succeeds; to make one, stop
  the app and run `python scripts/rotate_encryption_key.py --backup` from
  `backend/` (the portal: from `portal/`) - with the key unchanged it
  re-encrypts the secrets under the same key, then rewrites the file and
  empties the `-wal` (exit 0; 75: not compacted - run it again).
  Postgres keeps a deleted row in its data files and its write-ahead log
  until their space is reused.
- **Two-step sign-in - what remains.** (1) Until an account has set it up,
  its password alone can set it up - inherent in enrolling at the first
  sign-in; the Users table shows who has not yet, and invitation links expire.
  (2) The first step tells whether the password was right (it goes on to the
  code); what that is worth is limited by the second step - five tries per
  sign-in, a pause after ten wrong codes in a quarter of an hour or thirty
  in a day, each following pause longer - and by the sign-in rate limit.
  That limit holds back one network. Somebody with several networks can go on
  guessing, and while they do, they can use up the budget that all of an
  organisation's administrators share at the portal (ten times one address's).
  Someone who holds a password can still try up to 29 codes a day without a
  pause: about 1 chance in 11,500 a day (3 codes in a million are valid at
  any moment). Since Phase 7a this is no longer silent: the owner is
  emailed when a sign-in uses up its tries (at most one an hour), at every
  lock, and 15 minutes after a sign-in that stopped after the password, and
  their administrators find each of these on the "To review" list.
  (3) Recovery codes are kept as plain SHA-256 hashes: 80 random bits each
  are not guessable, and without a pepper a key rotation locks nobody out.
  (4) A one-time code can be relayed by a live look-alike page; sign-in that
  resists that (passkeys) is out of scope - the product's training covers
  the look-alike page itself. (5) Portal *employees* (Phase 6c) share (1)-(4):
  until an employee has set it up, the password alone sets it up (the
  admin's Employees list shows who has not yet); the same 29 codes a day; the
  same unpeppered recovery-code hashes; the same relayed code. An
  organisation administrator's reset needs PhishAwareness to answer - while it
  does not, nobody can be reset (it fails closed). The Activity list shows the
  newest 200 entries; older ones stay in the database (no search or export
  yet). (6) A browser without Fetch Metadata
  (Safari before 16.4) does not say that a form came from another site, so
  another site can still start a sign-in there for an account of its own
  that has no authenticator. A console page already in its own sign-in
  refuses to go on with it, but a console opened or reloaded afterwards takes
  it up and shows "Signing in as" with that account's address - whoever sets
  it up without reading the address works in the other account (re-review
  RR4; accepted with G52: such browsers are rare, and the address is shown).
  The portal's employee sign-in takes an unfinished sign-in up after a
  reload in the same way and shares this. (7) Changing the portal's
  PhishAwareness connection in Settings needs the administrator's own code,
  checked by the PhishAwareness the session came from (P10): while that
  PhishAwareness does not answer - it moved, or is down - Settings cannot
  change the connection (503), and the server operator changes it (the
  portal database's `settings` row; an empty value falls back to
  `PA_BASE_URL` / `PA_TENANT_ID` / `PA_SERVICE_TOKEN`). An organisation
  administrator can set only their own organisation's tenant ID (P14 - another
  one, or none, would hand the portal to another organisation and sign theirs
  out); a super administrator may set any, and setting another organisation's
  signs the old one's administrators out until it is set back.
- **New-device alerts - what remains (Phase 7a).** (1) After "This wasn't
  me", whoever holds both the authenticator app's key and the mailbox can
  still get back in until the app is replaced or an administrator resets
  two-step sign-in - accepted: resetting the app automatically would let the
  mailbox alone take the account (Gate 1 Q3); the notice and the
  administrators' email say to replace the app if its key may be known.
  (2) An owner without their phone needs an administrator's reset of two-step
  sign-in after "This wasn't me" (the super administrator: the server's
  `app.admin_recovery --reset-two-step`). (3) Anyone with a live session can
  press "This wasn't me", End or Forget - from a network the session has not
  used, only after the owner's code, as every request there - accepted: they
  only take access away, and the administrators are told. The cost of the
  code there (review R5, accepted by the user at Gate 2): an owner without
  the phone, on a network the session has not used, cannot press them - they
  sign out and sign in again with a recovery code, or ask an administrator,
  who can reset their two-step sign-in (the console's Manage -> Users; the
  portal's employee page), which signs them out everywhere. (4) The browser and its system are
  what the browser says (its User-Agent): a copied session cookie used with
  the same browser string is not caught by the browser check - the network
  check still asks for the code from a network the session has not used.
  (5) The super administrator's own high-risk events are told only to them
  (there is one). (6) A portal administrator's session ended by the portal -
  for another browser or for 5 wrong codes on a new network - tells nobody
  when PhishAwareness cannot be reached at that moment, or the portal cannot
  read the administrator's PhishAwareness token (another
  `PORTAL_ENCRYPTION_KEY`) or has none or no address for it (the portal's
  outbox carries employees' events only); the session here ends anyway, and
  the portal's log says nobody was told, and why (FX30). (7) The
  portal's daily summary goes through PhishAwareness (the portal does not
  know its administrators): while PhishAwareness cannot be told, or emails
  none of them, its "To review" entries wait on the Activity page and are
  counted in the next day's summary - which says how many, never which.
  (8) One `portal_device` cookie serves both portal sign-ins:
  when PhishAwareness answers an administrator with a fresh device value (its
  copied-cookie case), an employee signing in on that browser then looks like
  a new device (one email). (9) A 429 `locked` from PhishAwareness counts no
  wrong code against the administrator's network (the portal cannot tell the
  locking code from a check while locked). (10) The portal's alert delivery
  logs its repeating failures (PhishAwareness away or refusing an alert, no
  service token or one it cannot read - another `PORTAL_ENCRYPTION_KEY` -, a
  busy database) about once a day - counted per process, in memory; so does
  each app's upkeep for a step that fails for anything but a busy database
  (the rest of the run goes on). Each kind of failure is counted on its own
  (PhishAwareness's by its kind and status; the database's by SQLite's error
  name), so a new one is logged at once; in both apps a database error is
  "busy" only when the database says so (SQLite: SQLITE_BUSY, SQLITE_LOCKED;
  Postgres, for the backend: SQLSTATE class 40 or 55P03) - any other (a
  read-only database or transaction, a full disk, a broken constraint, a
  statement over its time limit, a lost connection - any error the database
  names) is logged by that name (`DiskFull 53100`), never with its text
  (the SQL and its parameters); a driver error the database did not name (a
  value the driver cannot bind - a bug in the app's own code) is logged with
  its traceback, the bound values hidden. The backend logs a sign-in forwarded by
  a portal whose token it cannot prove (the organisation named and why);
  such a sign-in names no network - not on its session, its wrong password
  (nor heavy guessing), its wrong code, a lock or the administrators' alerts
  (the caller is the portal server). (11) Wrong
  passwords are held
  in memory until the next upkeep run: a process that stops loses up to five
  minutes of counts; for an existing employee account the note costs a
  dictionary entry (the SQL is the same as for an unknown address - a test
  watches it). (12) Someone who leaves the code-to-go-on dialog open is signed
  out on the server when the idle half hour runs out, and learns it only when
  they type the code. (13) The code dialog has no Cancel: without the phone,
  the way out is to sign out and sign in again with a recovery code (the
  confirm step takes only the app's code). (14) The Security page and the
  "To review" list show the newest 100 entries of each kind of the last 90
  days - no search or export; older rows are deleted by the cleanup. (15) In
  the portal's employee Security page a refused End or Forget is announced in
  the page's alert line while the focus stays on its button (the portal's
  live regions take no focus); the console moves the focus to the refusal.
  (16) Behind a reverse proxy, the apps must trust its forwarded address
  (uvicorn `FORWARDED_ALLOW_IPS`) - otherwise every request comes from the
  proxy's network and the network checks see nothing new. A request with no
  usable address at all (none, or not an IP address) has nothing to compare:
  it goes on as from a known network, and each process logs that once (N34).
  (17) The upkeep
  job sends its emails in its own thread and an employee's alert is mailed
  before PhishAwareness answers the portal: a mail server that does not
  answer makes them wait its timeouts (20 s per step). A delayed email it
  refuses (or none set up) is tried again as long after as its events have
  waited since they came due - at least 5 minutes, at most an hour; once an
  event is a day old a refused send gives it up (N131): never sent, not
  counted as told, one error line names it - a sign-in that stopped after the
  right password stays on the administrators' review list, a session paused on
  a new network is then on record only. A
  summary's entries another administrator got are not sent again to the one
  whose mail was refused (the log names them; the entries stay on the list).
  (18) The portal sets aside its administrator's sign-ins made before their
  "This wasn't me" by PhishAwareness's report time, moved into the portal's
  clock: a portal sign-in completed in the very moment of the report (its
  PhishAwareness session started before it, the portal's record written
  after) counts as after it; an answer whose report time cannot be read
  sets nothing aside (the log says so once) - an older PhishAwareness that
  sends none, neither.
- **Trusted countries - what remains (Phase 7b).** (1) The registries' file
  says where a block was REGISTERED, not where it is used: clouds,
  multinationals, satellite and relay services and a phone roaming through its
  home network put people somewhere else - some honest sign-ins are flagged,
  and a phone abroad may look inside. Hence Alert first, Block by choice, and
  "Allow until". (2) A VPN or proxy that leaves the internet inside a trusted
  country passes - neither source can tell. (3) A block re-assigned to another
  country is wrong until the next good file; a broken or compromised registry
  site could mislabel blocks until noticed (false alerts and stops - never
  lost data). IPv6 blocks smaller than a /48 (exchange points' /64s) count as
  unknown - outside - unless the /48's first /64 is held (N219); Teredo / 6to4
  addresses and the registries' EU / AP region codes count outside or unknown.
  (4) The cost of the day trust: whoever steals a session's cookies AND its
  device cookie passes the code to go on from any network inside until the
  organisation's midnight - an organisation that wants the code on every new
  network keeps Off. A portal administrator has no day trust: their devices
  are PhishAwareness's (N364), so they are asked on each new network inside,
  as in 7a. (5) The check is only as good as the client's address: behind a
  reverse proxy set `FORWARDED_ALLOW_IPS` to the proxy's address - NEVER `*`,
  which lets any client choose its own address with X-Forwarded-For (a
  private one counts as inside): Block and the network checks would then check
  nothing, and the setting page could not see it. A request with no usable
  address is not checked (the log says so at once, then about once a day); the
  setting page shows "Your address now". (6) The super administrator is never
  checked (no organisation) and there is one per install: if every administrator of an
  organisation is abroad under Block, the super administrator, Remove /
  "Allow until", `SIGN_IN_COUNTRIES=off` or `app.admin_recovery` is the way
  back. A save cannot lock out the administrator who saves it. Block's
  sentence says "Your administrators have been told" whoever was told: with
  no other active organisation administrator and no active super
  administrator, nobody was. (7) An
  administrator with their password and their phone can switch the check off,
  or allow one account from all countries for up to 30 days - the other
  administrators are told, and it is on the record. (8) The portal's service
  token is the trust anchor for what the portal forwards: a stolen one can
  forward an inside address for an administrator's sign-in (as in 7a).
  Service tokens themselves (`pa_svc_`) are never checked by country - the
  check is about people's sign-ins (the early review's Q1). (9) The lookup
  service, where an organisation ticks it: IPinfo (a US company) learns the
  networks its users sign in from and the server's own address - personal
  data, processed in the United States (its terms:
  `https://ipinfo.io/terms-of-service`; its data-processing agreement, which
  every IPinfo account accepts: `https://ipinfo.io/data-processing-agreement`;
  its privacy policy: `https://ipinfo.io/privacy-policy`). The operator
  checks their own data-protection duties before setting it up; unticking it
  stops it (the portal follows within 5 minutes), and so does unsetting
  `COUNTRY_LOOKUP` / its key - for the portal's own questions, the portal's
  `PORTAL_COUNTRY_LOOKUP` / its key; the registries' file alone is a complete
  check. (10) A wrong or compromised provider can only add stops:
  false alerts and blocks until an administrator allows the person or unticks
  it (if it calls everyone outside under Block: the super administrator
  unticks it, or the operator unsets the key or sets `SIGN_IN_COUNTRIES=off` -
  at the portal its own key, or `PORTAL_SIGN_IN_COUNTRIES=off`).
  A provider that is down, slow or over its limit leaves the file to decide
  alone - and so does whoever uses up the daily cap; the daily summary says how
  often. A question that was sent but failed (the 5-second deadline, an error,
  the provider's limit) is not asked again for the sign-ins and sessions that
  asked it - the file decided for them; only one the lookup refused before
  taking it is asked again (FX16, FX122). One it had taken and then kept back
  unsent is not: one a process took before it learned that
  `COUNTRY_LOOKUP_DAILY_MAX` was met, or one a database error stopped before
  it went out (FX127, residual (21)). A leaked token lets others use up its
  limit.
  (11) Block's 2-second
  wait at a sign-in: an answer that comes later lets that sign-in in by the
  file (it has replaced the owner's earlier session); a late "outside" stops
  it from its next request - a day-trusted device may make a few requests
  from such a network first. A late answer that meets a busy database is
  tried twice more, 2 seconds apart (FX23) - holding one of the lookup's 4
  workers up to about 19 seconds meanwhile; still busy, it is logged with the
  session: then only a later request of that session from that network puts
  it on record and tells (Block refuses that request), and a day trust given
  with the question stays until the organisation's midnight. The service's
  name lookup (DNS) has no timeout of
  its own: a slow resolver can hold one of its 4 workers past the 5-second
  deadline (the sign-in itself waits 2 seconds at most). (12) A portal with no
  lookup service of its own checks by the file alone (N209, N370): there, a
  late "outside" that PhishAwareness's own service gives for an
  administrator's sign-in is emailed but not followed by the portal's refusal.
  Whether the portal has a service of its own or not: when an allowance let
  an administrator in from outside by the file alone, the question asked
  after that sign-in (FX126) is PhishAwareness's; its answer is kept there
  for a day and judges that person's next sign-in from that network, but not
  that portal session - the portal judges the session by its own file and
  its own service's answers, and a running session never asks about a
  network the file puts outside; nobody is told of that answer either, as
  that question has no callback (FX137).
  (13) The 90-day cleanup keeps an entry while an allowance on it is active
  (N336) - at most 30 days longer -, also one given at the moment the cleanup
  comes to that entry (FX30: the first to hold the entry goes on; an entry
  the cleanup deleted first is not found, and nothing is allowed). An
  allowance's end is the organisation's midnight; the review lists say it as
  the organisation's day. (14) The daily summary commits its claim on an
  organisation's trusted-countries lines before it claims the entries
  (N519). When that run then fails, it puts its claims back - but another
  process whose summary ran in between has skipped that organisation: those
  lines come with the failing process's next run that goes through (5
  minutes later at the earliest). A put-back that fails too (the database
  still busy) is kept and made first by that process's next run - its summary
  stays due while one is kept (FX104, FX128);
  a process that stops while one is kept leaves the claim, and that
  organisation's lines come the next day - late, never lost. (15) Two
  administrators who allow each other's stopped sign-ins in the same second
  (Postgres): one of them is told the server is busy and tries again; nothing
  is kept from the refused try (N635). (16) The daily summary's hour after
  which a portal "has not read" its setting counts from this server's start
  too, so a summary within an hour of a start never says it - and the first
  comes a minute after the start (N512). A summary that is not told (no
  administrator could be emailed; for the portal's, PhishAwareness away) is
  tried a day later with a new "yesterday": the lookup's misses of the day
  it missed are never told (that day's count stays in the database for 90
  days). (17) The setting page's lookup state - its last answer, yesterday's
  misses - is the whole install's: one organisation's administrators see
  when any organisation's sign-ins last asked it (the service, its key and
  its caps are shared). (18) At the portal's administrator pages: an
  administrator who is also a portal employee under another address can
  allow their own employee account (the portal compares addresses); a
  removed allowance still lets that administrator's own requests through
  until the portal's next check of their session, within a minute - as a new
  one counts from then; and "Am I still signed in?" and the code to go on
  still tell PhishAwareness of a network outside, once per session, network
  and kind, which counts as the administrator's activity there. (19) An entry
  a late answer wrote before the lists said how an entry came (W1) reads as a
  running session's use under Block and as a sign-in's own check under
  Alert. (20) A reset or sign-up link opened in a portal tab takes the tab
  over (N629) - from the account signed in there, and from a sign-in still on
  its way, whose late yes is signed out quietly when it comes (FX131, N841,
  N842). While the link's page is up, the tab shows no "Still there?" and no
  Sign out for the account it left; and the page draws nothing of a late yes
  whose quiet sign-out could not be made (a busy server, no answer). Either
  stays signed in in the browser until it signs out in a tab of its own or
  the server ends it - an employee's also until the link's "Save my
  password", which signs out the employee signed in here (or says it could
  not).
  (21) A process learns that the day's cap (`COUNTRY_LOOKUP_DAILY_MAX`) is
  met only when a question cannot take its place under it: then neither that
  question nor any other the process had taken that still waited for its
  place (in flight, 64 at most) is sent, nor is one a database error stops
  before it goes out. The lookup had taken them, so their sessions do not ask
  about those networks again - the file alone judges them while those
  sessions last - and they count in the summary's number as any question
  that brings no answer does (FX127, N639). One account's daily cap is not
  among them: it refuses a question before the lookup takes it.
- **Claude and the local runs - what remains (Phase 9c).** (1) Anthropic as a
  processor, where the super administrator has set a Claude key and allowed an
  organisation: for each draft, Anthropic (a US company) receives that
  organisation's name, industry and language, the chosen events' titles,
  descriptions, tags and dates, the tier, the attack vector and the run's
  department. The platform never sends it a person's name, email address,
  phone, office, start date, projects, job title or scores, a manager's name
  or role, the profile's key contacts or sending domain, the traced link or
  its id (an event's text: see (2)). Like any HTTPS service it also sees the
  server's own address, and the client library names its version, the
  operating system and the Python version. The Test button and a sample draft
  send no organisation's data. The request pins no processing region. A draft
  that one Claude model declines may be passed by Anthropic to another of its
  models. Anthropic deletes API inputs and outputs automatically within 30
  days, except where it needs them longer to enforce its Usage Policy, to
  comply with the law or under another agreement; content its automated trust
  and safety systems flag as violating that policy is kept for up to 2 years,
  and the scores they gave it for up to 7 (its privacy centre, article
  7996866: `https://privacy.claude.com`; read on 22 December 2026 - check it
  again, as it can change). By default it does not train its models on what
  its commercial products, the API among them, receive or answer (article
  7996868, read the same day). The operator checks their own data-protection
  duties and reads Anthropic's usage policy
  (`https://www.anthropic.com/legal/aup`) before setting a key; removing the
  key or unticking the organisation stops it from the next call on,
  `AI_DRAFTS=off` from the backend's next start. (2) The platform does not
  search an event's text for names: addresses and phone numbers are taken out
  of it before it is sent, but a person's name written in an event's title or
  description would go to Anthropic. Today only the demo seed writes events,
  all made up; whoever adds others must keep people out of them. (3) Every copy
  of the database holds the Claude key, encrypted under this install's
  `ENCRYPTION_KEY`: a backup,
  the `.pre-<revision>-<time>.bak` a migration keeps, the demo's kept copy
  (`demo/phishawareness-demo.kept.db`) and the copies set aside beside it.
  Protect each as you protect `backend/.env`, which holds the key that opens
  them. A change of `ENCRYPTION_KEY` re-encrypts one database, not the demo's
  files: `backend/.env.example` says what to do for those before the previous
  key is removed. Removing the Claude key leaves it in the copies made before;
  revoking it in the Claude Console is what retires it. (4) The output check is
  a list of rules, not a proof: an address written in a way the rules do not
  know can stay in a draft, as text and never as a link. The approval is the
  last check, by a person who has read the draft. (5) The caps' day is the UTC day.
  The spend is an estimate, from token counts and a price table in the code;
  the Claude Console shows the real figure and can hold a monthly spend limit
  of its own. A call cut off by a crash or a stop of the server keeps its
  worst case reserved until midnight UTC, so less may be left for that day
  than the real spend would leave. The breaker's count is kept in memory and
  starts again with the server. (6) A local run works only on the computer
  that runs the backend. In the Docker setup, and behind a reverse proxy, its
  landing page answers 404, so no run can be followed there. A proxy on the
  same computer that passes the backend's own address as the host and adds no
  header of its own is not recognised: it would open the page to whoever
  reaches the proxy and holds a link. (7) A link stands for its person,
  whoever opens it: a colleague at the same computer, or a program that opens
  links, records that person's click. The demo inbox's Open and Report are
  pressed by a manager in the person's place, and the audit log names the
  manager. (8) A run's messages hold each person's first name, and in a Tier 3
  run their manager's name and address, readable in the database as the roster
  is. They are kept until the run or the person is deleted.
- **Pages given back by the browser - what remains (Phase 8, G1).** (1) The
  browser's own pictures of a page - the swipe-back preview (Chrome on
  Android, Safari), the tab strip's, the tab switcher's and the system's app
  switcher's - are taken from the last frame painted before the page was
  left: outside the page's control, they can show what it showed. (2) The
  cover hides, it does not erase: a page kept in the cache holds its data in
  its memory and its document until it comes back and an answer ends it - a
  value shown only once too (an authenticator key, recovery codes, a link's
  token and the passwords typed with it, a value just made in Manage >
  Integration): it is dropped only at the return, then never shown again
  (G1b; not at the leaving, which may lead nowhere - a person who only went
  to the authenticator app keeps the key), and a sign-in not finished or a
  link's page is not shown again at all ("This page was left" - "Start
  again" loads the console fresh). A sign-in not finished is not given up
  there, though: until its time ends (30 minutes while two-step sign-in is
  being set up) it can be taken up again at that browser, by "Start again" or
  by loading the app, and its set-up shows the same key (N2411). (3) A plain load or a reload of the console draws its menu from the stored
  profile - the e-mail, role and department - before the server's first
  answer (no page came back from the cache there; N2309). (4) A set-up's yes
  that comes after its page was left for good is never taken: the console
  signs that new session out at once, as its own account, and the cover says
  that two-step sign-in was set up but its recovery codes were never shown
  (N2408, N2412 - refused or unanswered, it says the browser is still signed
  in to it, and tries again while the page lives). When the page did not
  survive in the browser's cache, though, that answer still sets the
  browser's session and no script is left to sign it out: it ends by itself
  at its idle end. A late yes whose screen a pasted account link had
  replaced is signed out too, but a failed sign-out is then tried again
  without being said; no try survives a load of the page (N2501, N2502). The
  recovery codes a yes in time showed at a sign-in take their session with
  them: when they are dropped at a return, it is signed out the same way,
  with the same tries, and the cover says so when that fails (N2418). After a
  leaving that led nowhere only "Start again" drops them, and it sends that
  sign-out before the page loads afresh, without waiting for its answer; a
  load by any other way sends none, and that session ends by itself at its
  idle end.
- **Sessions are server-side and revocable in both apps** (sign-out, a newer
  sign-in, a password / role / account change, a new `SECRET_KEY` /
  `PORTAL_SECRET_KEY`; in the portal also a completed reset link, leaving the
  organisation, and - for administrators - PhishAwareness ending its session).
  The portal hears that somebody left at its next sync, whether they were marked
  as departed or removed from the roster. It closes no removed account while more
  than half of the accounts are missing from the roster (the sign of a wrong tenant
  ID), so a portal with one account does not close it.

## 6. Production deployment checklist

- [ ] `ENV=production` (backend) and `PORTAL_ENV=production` (portal).
- [ ] Strong random `SECRET_KEY` and `PORTAL_SECRET_KEY` (both fail-fast on the
      dev default in production).
- [ ] Strong random `ENCRYPTION_KEY` (backend) and `PORTAL_ENCRYPTION_KEY`
      (portal) - both fail-fast on the dev default in production - the
      Fernet keys protecting every secret column at rest.
- [ ] `CORS_ORIGINS` set to the real console origin(s); portal CORS left closed
      unless a separate origin is needed.
- [ ] `RATE_LIMIT_PER_MINUTE` (backend) and `PORTAL_RATE_LIMIT_PER_MINUTE` set
      (e.g. 60 / 30).
- [ ] Per-tenant **webhook secret** and **beacon ingest token** configured (the
      endpoints fail closed in production otherwise).
- [ ] `GOPHISH_VERIFY_TLS=1` (server default) with a valid certificate; override
      per tenant under Manage -> Integration if a specific tenant's GoPhish
      server needs a different setting.
- [ ] Terminate **TLS** at a reverse proxy and cap request **body size** there
      too (belt-and-braces with `MAX_UPLOAD_MB`).
- [ ] Run behind an **egress allowlist** for the integration hosts (see §5).
- [ ] Keep the **upkeep jobs** on (`UPKEEP`, `PORTAL_UPKEEP` - on unless 0 /
      false / no / off; off only in the tests): without them no delayed email,
      no portal alert reaches the administrators, no wrong password is written,
      no daily summary is sent, nothing older than 90 days is deleted, no
      organisation's scores are recomputed at night and the backend's `-wal`
      is not emptied (a deleted row's bytes can stand in it).
- [ ] Leave the portal's automatic sync on (`PORTAL_AUTO_SYNC_SECONDS`, 300 by
      default). At 0 it runs only when an administrator presses Sync, and people
      who left the organisation keep their portal account until then.
- [ ] Behind a reverse proxy, set `FORWARDED_ALLOW_IPS` to the proxy's
      address for both apps, so the sign-in watch sees the client's network -
      never `*` (any client could then choose its address: the network and
      country checks would check nothing). `run_api.bat` and `run_portal.bat`
      take it from `backend/.env` and `portal/.env`. A start command of your
      own needs `--env-file .env`, or the variable in the environment it
      starts in: uvicorn takes the value before the app reads its `.env`, so
      without either the line in the file does nothing and nobody is told.
- [ ] Trusted countries (Phase 7b): outbound HTTPS from both apps to
      `ftp.ripe.net` for the daily country file (or a drop-in with `python -m
      app.countries import`), its folder (`COUNTRY_DATA_DIR`,
      `PORTAL_COUNTRY_DATA_DIR`) on persistent storage; with a lookup service,
      HTTPS to `api.ipinfo.io` and its token kept like the other secrets - and
      the data-protection check first (§5).
- [ ] Claude (Phase 9c), where a key is set: outbound HTTPS from the backend
      to `api.anthropic.com`; the data-protection check and Anthropic's usage
      policy first (§5); a monthly spend limit in the Claude Console; every
      copy of the database kept as safe as `backend/.env`. Where Claude is not
      wanted: `AI_DRAFTS=off` in the backend's environment.
- [ ] A working **mail** setup for both apps: the alerts, the "This wasn't
      me" reset link and the daily summary are emails.
- [ ] Use a managed database (Postgres) and back it up; keep the audit log.

## 7. Testing & dependency audit

- **119 automated tests pass** (93 backend + 26 portal), including a dedicated
  security regression suite: response headers, old-token refusal,
  CSV formula-injection escaping, the HTML sanitizer, cross-tenant event
  rejection, outbound-URL scheme validation, secret encryption/backfill,
  session-cookie + CSRF behaviour, and the portal service token.
- **`pip-audit`: no known vulnerabilities** in the backend dependency set at the
  time of review. Re-run it in CI on every dependency change.

## 8. Reporting

This is an academic Capstone project. For a real deployment, add a
`SECURITY.md` contact and a coordinated-disclosure policy, and wire `pip-audit`
(and `npm audit` for the console) into CI.
