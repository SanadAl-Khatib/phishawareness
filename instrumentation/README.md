# The landing page's script

The platform scores what people do with a simulated email. GoPhish reports the
main steps through its signed webhook: opened, clicked, form sent, reported.
`beacon.js` reports what GoPhish cannot see on a landing page that GoPhish
hosts:

| Signal | When it is told | Depth points | From |
|---|---|---|---|
| `clicked` | the page loads, which is the click on the link | 15 | the script or GoPhish (counted once in the score) |
| `dwell` (seconds) | the page has been shown for more than 10 s, and again each time it is hidden or left; the platform keeps the longest | 5, above 10 s | the script |
| `field_focus` | a field of a sign-in form gets the focus: a password field, or one whose name, id or autocomplete holds `pass`, `pwd`, `otp`, `secret`, `user`, `email`, `login` or `account` | 5 | the script |
| `typed_no_submit` | the page is hidden or left after typing, with the form not sent | 10 | the script |
| `submitted` | the form is sent to GoPhish | 30 | GoPhish's webhook only |

Two things can keep these signals away, and nothing says so. On a new install
the platform takes none from a GoPhish page, because the page stands at another
web address than the console. A browser that blocks trackers can stop this
script, or what it tells. `docs/GoPhish_Integration.md`, section 5, has both and
what can be done. A stay, a field focus or typing that is missing may still have
happened.

## Files

- `beacon.js`: the script for a simulation's landing page.
- `example_landing.html`: a sign-in page with the script already in it. Its
  inputs have no `name` attribute, so its form posts an empty body.

A local run needs none of the steps below: the backend serves its own landing
page with the script inside it, from its own copy,
`backend/app/static/beacon.js`, kept byte for byte the same as this one. There
the platform makes each person's `rid` itself, records a sent form on the
server, and takes events only while the run is running
(`docs/Administration.md`, "Simulations: local runs").

## Who the events belong to

The script's token stands in a public page, so anybody who receives a simulation
can read it. For that reason the script names the recipient only by GoPhish's id
for each recipient, `rid`. GoPhish adds it to every address of a landing page
(`?rid=...`). It is random, and a colleague cannot guess yours. Knowing
somebody's email address is not enough to put an event on their record.

The platform learns which `rid` is whose from sources it trusts: the answer to a
launch, the GoPhish sync and the signed webhook. The page often loads before
GoPhish's webhook arrives, so events for a `rid` that is not known yet wait for
it, at most a day and for at most 5,000 recipients of an organisation. The
endpoint answers `202 {"status": "accepted"}` either way, so it cannot be used
to find out who is a recipient.

The script never reports a sent form, and the server refuses such a report from
it. GoPhish receives the form itself and reports it through its signed webhook.

## The privacy contract

The script and the server's endpoint are built so that neither can carry a
password:

- `beacon.js` never reads any input's `.value` and never looks at a key that was
  pressed. "Typing happened" is a yes or no.
- The only number it sends is the seconds the page was shown. Time in the
  background (another tab, a minimised window) is not counted.
- The endpoint (`/api/v1/integrations/beacon/events`) takes only `clicked`,
  `dwell`, `field_focus` and `typed_no_submit`. It refuses the whole report when
  an event carries a number other than the seconds of `dwell`, or any field it
  does not know (`password`, `otp`, `secret`, ...).
- The landing page's inputs have no `name` attribute. A browser sends only named
  fields, so the form that reaches GoPhish is empty: GoPhish learns that a form
  was sent and nothing else.

In GoPhish, leave **Capture Passwords** off. Tick **Capture Submitted Data**,
because the field **Redirect to** appears only with it, and enter there the
address of your page that says "this was a phishing simulation".

## The token

A shared token keeps strangers from posting events. In the console open **Manage
> Integration**, and on the panel **Landing-page beacon** press **Generate**
beside "Beacon ingest token" and type the code your authenticator app shows. The
value is shown once, and the snippet below it then holds it. Before you paste
the snippet, replace `beacon.js` in its last line with the full address where
you host the file, as step 3 below has it. With the name alone, a GoPhish page
does not load the script, and nothing says so. An installation with one
organisation can set the token in `backend/.env` instead:

```
BEACON_INGEST_TOKEN=<long-random-string>
```

The token stands in a public page, so it is no real secret. Make a new one for
each programme, and never use one that protects something else. What stops a
colleague from misusing it is the `rid`. Without any token the server takes
reports in development only.

## Wiring

1. Launch the campaign from **Manage > Integration**, or link it as
   `docs/GoPhish_Integration.md`, section 4, says. A linked campaign needs its
   real attack vector: GoPhish sends one template and one landing page, so
   "mixed" is refused.
2. Put `beacon.js` where the recipients' browsers can load it. (GoPhish's own
   server can host it. By GoPhish's source it serves the folder
   `static/endpoint` beside its program under `/static/`; we have not tried it.)
3. Paste this into the GoPhish landing page, once. It works for every campaign
   that uses the page, with no campaign id to fill in:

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

   The script reads the `rid` from the page's address. If the address of your
   landing page does not have `?rid=`, add `rid: "{{.RId}}"` to the settings,
   and GoPhish fills it in.
4. See that the signals can arrive (`docs/GoPhish_Integration.md`, section 5):
   the page's address has to be one the platform takes them from. Open the page
   from a test email, stay on it for more than 10 seconds, and look at "Landing
   beacon" under **Connection status** on **Manage > Integration**.
5. Run the campaign, and press **Recompute** (or wait for the nightly
   recompute), so that the events count in the scores.
