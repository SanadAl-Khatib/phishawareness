# Landing-page instrumentation

The scoring platform grades *interaction metadata*. GoPhish supplies the coarse
backbone (opened / clicked / submitted / reported) through its HMAC-signed
webhook. This kit supplies the finer signals GoPhish cannot observe, which are
what make the compromise-depth ladder meaningful:

| Signal | Emitted when | Depth points | Source |
|---|---|---|---|
| `clicked` | landing page loads (the click-through) | 15 | beacon or GoPhish (stored once) |
| `dwell` (seconds) | the page has been shown for more than 10 s, and again each time it is hidden or left; the platform keeps the longest | +5 if > 10s | beacon |
| `field_focus` | a credential-type field is focused | +5 | beacon |
| `typed_no_submit` | the page is hidden or left after typing, with the form not sent | +10 | beacon |
| `submitted` | the form is posted to GoPhish | +30 | **GoPhish webhook only** |

## Files

- **`beacon.js`** - the client beacon. Drop it on the simulation landing page.
- **`example_landing.html`** - a ready sign-in page wired to the beacon. Its
  inputs have no `name` attribute, so its form posts an *empty* body.

A browser that blocks trackers can stop this script, or what it tells, and
nothing says so (`docs/GoPhish_Integration.md`, section 5): a stay, a field focus
or typing that is missing may still have happened.

A local run (Phase 9c) needs none of the steps below: the backend serves its
own landing page with the script inside it, from its own copy,
`backend/app/static/beacon.js`, kept byte for byte the same as this one. There
the platform makes each person's `rid` itself, records a sent form on the
server, and takes events only while the run is running
(`docs/Administration.md`, "Simulations").

## Who the events belong to

The beacon's token sits in a public page, so anyone who receives a simulation
can read it. The beacon therefore identifies the recipient **only** by GoPhish's
per-recipient id, `rid`: GoPhish adds it to every landing-page URL (`?rid=...`),
it is random, and a colleague cannot guess yours. Knowing someone's email is not
enough to put an event on their record.

The platform learns which `rid` belongs to whom from trusted sources only: the
campaign launch result, the GoPhish sync, and the signed webhook. Beacon events
for a `rid` it hasn't learned yet (the page often loads before GoPhish's own
webhook arrives) wait at most a day, capped per tenant, and are applied when the
`rid` arrives. The endpoint answers `202 {"status": "accepted"}` either way, so
it cannot be used to test which recipients exist.

A **submission is never reported by the beacon** - the server refuses it. GoPhish
receives the form post itself and reports it through the signed webhook.

## The privacy contract (read this)

The beacon and the server endpoint are built so that capturing a credential is
not merely *disallowed* but *impossible by construction*:

- `beacon.js` never reads any input's `.value`, and never inspects keystroke
  characters. "Typing happened" is a boolean; the content is never touched.
- The only number transmitted is the seconds the page was shown. Time in the
  background (another tab, a minimised window) is not counted.
- The server endpoint (`/api/v1/integrations/beacon/events`) accepts **only**
  `clicked`, `dwell`, `field_focus` and `typed_no_submit`, rejects any event
  carrying a scalar other than `dwell` seconds, and rejects the whole batch if a
  field name looks like a credential (`password`, `otp`, `secret`, ...).
- The landing page's inputs carry **no `name` attribute**. A browser only
  submits named fields, so when the form posts to GoPhish the body is empty:
  GoPhish records *that* a submission happened and nothing else.

In GoPhish, set the landing page's **Capture Submitted Data -> ON** (so the
submission itself is recorded), **Capture Passwords -> OFF**, and **Redirect to**
your "this was a phishing simulation" teaching page.

## Server configuration

Set a shared token so random traffic can't post events:

```
BEACON_INGEST_TOKEN=<long-random-string>
```

Embed the same value in `window.PHISH_BEACON.token`. The token is a spam-guard
embedded in a public page - treat it as such (rotate it per program, don't
reuse a real secret). What stops a colleague misusing it is the `rid`, not the
token.

## Wiring

1. Launch the campaign from **Integration -> GoPhish** (or link an existing
   GoPhish campaign in **Manage -> Campaigns**). A linked campaign needs its
   real attack vector - GoPhish sends one template and one landing page, so
   "mixed" is refused.
2. Paste this into the GoPhish landing page, once - it works for every campaign
   that reuses the page, with no campaign id to fill in:

   ```html
   <script>
     window.PHISH_BEACON = {
       endpoint: "https://<your-platform>/api/v1/integrations/beacon/events",
       tenantId: "<tenant-uuid>",
       token:    "<BEACON_INGEST_TOKEN>"
     };
   </script>
   <script src="https://<where-you-host>/beacon.js" defer></script>
   ```

   The `rid` is read from the page URL. If your landing-page URL doesn't carry
   `?rid=`, add `rid: "{{.RId}}"` to the config and GoPhish fills it in.
3. Run the campaign. Events flow in; hit **Recompute** (or let the scheduled job
   run) to fold them into HRS.
