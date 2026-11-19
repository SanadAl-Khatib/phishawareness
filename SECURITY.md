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
| Landing page beacon | Shared ingest token | Post event *metadata* for one tenant |
| The two services to each other | Per-tenant service token over REST (`X-Portal-Token`) | The `/portal` signal surface only |

Everything an authenticated user reaches is scoped to their tenant by
`enforce_tenant`, and a departmental viewer is further scoped to their own
department. The measurement core **never stores credentials** - by construction
there is no password/secret column on the event path, and the ingestion
endpoints actively reject credential-shaped fields.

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
  existence changes; a 401 says which (`{"detail", "code"}`). Cookie-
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
  the portal says in its own words): no code is spent, no session started,
  nothing mailed. When the portal cannot finish a sign-in after that call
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
  codes and ends every sign-in of theirs. Using a recovery code, a change, a
  reset (the administrator as the actor) and the guessing traces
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
  it again and asks for the next code (N125). Only the sign-out is not paused:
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
  hour, 50 per organisation a day); only the roster's refusal (`"code":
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
  End, Forget and "This wasn't me" ask for no code of their own: they only
  take access away (on a network the session has not used they wait for the
  code like every request - see above). *The upkeep job*
  (a thread in each app, every 5 minutes; `UPKEEP` / `PORTAL_UPKEEP`) sends
  the delayed emails, delivers the
  portal's outbox, writes the wrong-password counts and the daily summary, and
  once a day deletes, in batches of 500, the sign-in records older than 90
  days (events, devices, sessions that ended, used / revoked / expired account
  links) - never the audit logs, the two-step tables or accounts. Every email
  and outbox row is claimed by an UPDATE first, so two processes send it once.
  Each step of a run stands on its own: a busy database is logged (by name, never
  the error's text) and the next run tries again; any other database error is
  logged by name about once a day, any other failure with its traceback, and
  the run goes on to the next step.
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
  included - is refused (409) before anything happens. The page signs out only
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
  landing beacon is token-gated. Both store **metadata only**, discard any
  submitted form payload, and reject credential-shaped fields. Both are behind
  the per-IP rate limiter.
- **Secrets:** integration secrets (webhook/beacon/GoPhish/Entra/LDAP/portal
  service token) are stored write-only - status is exposed as a boolean,
  values are shown once at most (on rotate), and never logged (audit records
  booleans). Every one of these is also **encrypted at rest** with Fernet -
  the six backend Tenant columns (`webhook_secret`, `ingest_token`,
  `gophish_api_key`, `entra_client_secret`, `ldap_bind_password`,
  `portal_service_token`; `backend/app/crypto.py`) and the portal's own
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
  row - its token is embedded in a public landing page, so a row per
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
- **Validation:** Pydantic models enforce types, enums, and length caps
  throughout; a forbidden-key guard blocks credential-like fields.


## 4. Hardening applied in this pass

**Transport / headers**
- Added a **security-headers** middleware to both services: `X-Content-Type-
  Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`,
  `Permissions-Policy`, and a **Content-Security-Policy** (`default-src 'none'`
  on the JSON API; a locked, self+inline policy on the portal SPA with
  `frame-ancestors 'none'`, `object-src 'none'`, `base-uri`). `Strict-Transport-
  Security` is emitted in production. API responses are `Cache-Control: no-store`.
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
  / admin-login) to blunt credential brute-forcing.

**Injection / integrity**
- **CSV export** now neutralises spreadsheet **formula injection** (cells that
  begin with `= + - @` or a control char are quoted).
- **Event ingestion** (JSON + CSV) now rejects events that reference a campaign
  or employee **outside the caller's tenant**, closing a cross-tenant integrity
  gap, and the CSV parser is per-row fault-tolerant (a malformed row is counted,
  never a 500).
- **LDAP** search uses an admin-set filter with **no user-supplied
  interpolation**, so there is no LDAP-filter injection surface.

**File uploads**
- All uploads are **size-capped** (event/roster CSV via `MAX_UPLOAD_MB`, default
  10 MB; portal policy docs 15 MB) so a large file can't exhaust memory.
- Portal policy uploads are **extension-allowlisted** and the stored filename is
  **sanitised** (basename + safe charset), preventing path traversal.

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
  audit-logged (see §5).

**Fail-closed in production**
- The GoPhish webhook and the landing beacon **reject unsigned/untokened
  requests in production** (they stay permissive only in development, where no
  secret is configured).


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
- **Two-step sign-in - what remains.** (1) Until an account has set it up,
  its password alone can set it up - inherent in enrolling at the first
  sign-in; the Users table shows who has not yet, and invitation links expire.
  (2) The first step tells whether the password was right (it goes on to the
  code); what that is worth is limited by the second step - five tries per
  sign-in, a pause after ten wrong codes in a quarter of an hour or thirty
  in a day, each following pause longer - and by the sign-in rate limit.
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
- **Sessions are server-side and revocable in both apps** (sign-out, a newer
  sign-in, a password / role / account change, a new `SECRET_KEY` /
  `PORTAL_SECRET_KEY`; in the portal also a completed reset link, leaving the
  organisation, and - for administrators - PhishAwareness ending its session).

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
      false / no; off only in the tests): without them no delayed email, no
      portal alert reaches the administrators, no wrong password is written,
      no daily summary is sent and nothing older than 90 days is deleted.
- [ ] Behind a reverse proxy, set `FORWARDED_ALLOW_IPS` to the proxy's
      address for both apps, so the sign-in watch sees the client's network.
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
