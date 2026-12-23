# GoPhish runbook: a first campaign

GoPhish sends the simulated email to real mailboxes and hosts its landing page.
This platform measures what people do with it. These are the steps of a first
campaign with both on one Windows computer, as the one-click setup puts them
there, and you as the only recipient. (The platform's own local runs need no
GoPhish and send no mail: `docs/Administration.md`, "Simulations: local runs".)

> Get approval before anything technical. A phishing simulation on real people,
> colleagues too, needs a written yes from your supervisor, the ethics board or
> whoever owns the mailboxes, and an agreement on who takes part. It takes
> longest, so ask first.

## 0. What connects to what

```
   GoPhish  ──(webhook: sent/opened/clicked/submitted/reported)──►  /integrations/gophish/webhook
   Landing  ──(script: dwell/field_focus/typed_no_submit)────────►  /integrations/beacon/events
   page                                                                  │
                                                                         ▼
                                                             InteractionEvent rows
                                                                         │  Recompute
                                                                         ▼
                                                               HRS / dashboards
```

The webhook alone is enough for the main steps. The script on the landing page
adds the stay, the focus on a field and typing without sending.

## 1. Start GoPhish

1. `setup.bat` has put GoPhish 0.12.1 beside the project's folder, and
   `Start-PhishAwareness.bat` starts it with everything else (`run_gophish.bat`
   starts it alone). On another system, download the release for it from the
   GoPhish project and run it.
2. On its first start, GoPhish's window shows the line "Please login with the
   username admin and the password", with a password. Open
   `https://127.0.0.1:3333`, accept the browser's warning about GoPhish's own
   certificate, sign in with them, and change the password.
3. Under **Sending Profiles** press **New Profile** and enter a mail server you
   are authorised to send from. **Send Test Email** sends one to yourself.
4. Write the email under **Email Templates**; `{{.URL}}` stands for the link in
   it.
5. Make the page under **Landing Pages**. You can paste
   `instrumentation/example_landing.html` as its HTML. Leave **Capture
   Passwords** off. Tick **Capture Submitted Data** and enter the address of
   your teaching page under **Redirect to**.

## 2. Connect the two

1. In the console open **Manage > Integration**. On the panel **GoPhish sync**
   enter `https://127.0.0.1:3333` as **GoPhish admin URL** and the key from
   GoPhish's **Account Settings** as **API key**, and press **Save & connect**.
   The line above the form then says "connected to".
2. On the panel **GoPhish webhook** copy the address. Press **Generate** beside
   "Webhook signing secret", type the code your authenticator app shows, and copy
   the value, which is shown once.
3. In GoPhish open **Webhooks** and press **New Webhook**. Enter a name, the
   address as **URL**, the value as **Secret**, tick **Is active**, and press
   **Save changes**.
4. Press **Ping** in its row. "Ping of ... webhook succeeded" means that the
   address and the secret are right.

From now on GoPhish posts each send, open, click, sent form and report as it
happens. The platform drops the content of a form and keeps only that it was
sent.

## 3. Put the people on the staff list

GoPhish and the platform recognise a person by the email address, so it has to
be the same on both sides. Under **Manage > Employees** press **+ Add employee**
for a single person, here yourself, or **Import CSV** for a file with the
columns `full_name`, `email`, `department` and `job_title`. A directory works
too (`docs/INTEGRATIONS_GUIDE.md`).

## 4. Launch

The short way is the console, on the panel **GoPhish campaign control**:

1. Press **Load content**, then **Push group**. The group in GoPhish now holds
   the active people of the staff list, or of one department.
2. Fill in the form. **Phishing URL** is the address under which the recipients
   reach GoPhish's landing page: GoPhish serves it on port 80 of its computer,
   so for yourself `http://127.0.0.1` is enough. (Not `http://localhost`: the
   browser would send GoPhish's page the console's cookies.) Choose the tier and
   the vector that fit the email, because the scores use them.
3. Tick the line that the simulation is authorised, and press **Launch
   campaign**. The campaign is linked by itself.
4. Press **Sync now** once.

If you launch in GoPhish instead, the campaign gets a number there. It is the
last part of the address of the campaign's page (`/campaigns/<number>`). Make
the campaign here before the first sync: **Manage > Campaigns**, **+ New
campaign**, with its tier, its vector and the number under **GoPhish campaign id
(optional)**. Without that, **Sync now** adds it as Tier 2 and
`credential_harvest`. Correct the two with **Edit** in the campaign's row before
you press **Recompute** (`docs/lure_tier_definitions.md`, section 5).

## 5. Run it, then score

1. Open the email, click the link and send the form, as a recipient would.
2. Watch the events arrive: in GoPhish on the campaign's page, here under
   **Connection status** at the top of **Manage > Integration**. The platform's
   audit log, a table of its database, has an entry `ingest_gophish_event` for
   each, and `ingest_beacon_events` for the script's.
3. Press **Recompute** in the console's top bar, and the new events count in the
   scores at once. The backend also recomputes by itself once a night, by
   default at 02:00 by the server's local clock (`NIGHTLY_RECOMPUTE_AT`; in
   Docker the container's clock, UTC unless docker-compose.yml gives it a zone;
   off with `NIGHTLY_RECOMPUTE=0`). That one cannot be started by hand.
4. Open **People** and choose yourself. The person's details show the steps that
   were reached and what they added to the score.

## 6. The landing page's script (optional)

`instrumentation/README.md` has the script and how to put it on the page. Read
before that what keeps its signals away: on a new install the platform takes
none from a GoPhish page, and a tracker blocker can stop the script
(`docs/GoPhish_Integration.md`, section 5). The console's panel **Landing-page
beacon** has the address and the snippet, and shows the token once, when you
press **Generate** and type the code your authenticator app shows. Before you
paste the snippet, replace `beacon.js` in its last line with the full address
where you host the file. With the name alone, a GoPhish page does not load the
script, and nothing says so.

## If something does not work

| What you see | Why | What helps |
|---|---|---|
| **Save & connect** is refused, with `INTEGRATION_HOST_ALLOWLIST` in the message | GoPhish is on another computer that the installation does not allow | name it there (`docs/INTEGRATIONS_GUIDE.md`, section 1) |
| **Ping** fails with a 401 | the secret in GoPhish is not the one here | **Rotate** the secret in the console and enter the new one in GoPhish. With several organisations each needs its own: outside development `GOPHISH_WEBHOOK_SECRET` in `backend/.env` is then not used |
| the API window shows a line "gophish webhook unmapped", with the reason at its end | the campaign has no link (its `external_ref` is empty or another number), or the person is not on the staff list. With `another_rid` the number still belongs to a campaign from before GoPhish was set up anew | link the campaign or add the person; then **Sync now**, which brings what was missed. For `another_rid` **Sync now** is enough, except in a few rare cases, such as a GoPhish that was set up anew within a day of the old campaign: then take the number off the old campaign first (`docs/GoPhish_Integration.md`, end of section 4) |
| the stay, the focus and the typing are missing | the page's address is not in `CORS_ORIGINS`, or the browser stopped the script | `docs/GoPhish_Integration.md`, section 5; nothing says so on the screen |
| the script's post gets a 401 | `token` in the page is not the one here | **Rotate** "Beacon ingest token" and put the new value into `window.PHISH_BEACON`. `BEACON_INGEST_TOKEN` in `backend/.env` counts only while no token was made in the console |
| the script's post gets a 422 | it holds a field the platform does not take | right as it is: the script sends the kind of a signal and the seconds of a stay, and nothing else is taken |
| the scores did not change after a campaign | nobody has recomputed; the nightly recompute runs once a night (02:00 by the server's local clock by default, `NIGHTLY_RECOMPUTE_AT`; in Docker the container's clock, UTC unless docker-compose.yml gives it a zone; off with `NIGHTLY_RECOMPUTE=0`) and cannot be run by hand | **Recompute**, which counts the new events at once |
