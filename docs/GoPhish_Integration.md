# GoPhish integration guide

Campaigns to real mailboxes are run by GoPhish, a separate program with an MIT
licence, made for authorised simulations. It sends the email, hosts the landing
page and tracks the clicks. This platform scores what GoPhish reports. GoPhish
sends a webhook for each event of a recipient, and the platform turns it into an
event of its own.

This guide is the reference: the webhook, the link between the two campaigns,
the events, the signals of the landing page's script, and what a script of your
own may send. The steps of a first campaign are in `GoPhish_Runbook.md`, the
console's side in `INTEGRATIONS_GUIDE.md`. The platform's own local runs need no
GoPhish and send no mail (`Administration.md`, "Simulations: local runs").

```
   ┌────────────┐   webhook per event    ┌────────────────────────────┐
   │  GoPhish   │ ─────────────────────► │  /integrations/gophish/    │
   │            │  Sent/Opened/Clicked/  │  webhook  (this platform)  │
   │            │  Submitted/Reported    │  -> the scores             │
   └────────────┘                        └────────────────────────────┘
```

## 1. What you need

- A running GoPhish, used only for authorised simulations, with recipients who
  agreed or mailboxes your team controls.
- This platform where GoPhish can reach it. With both on one computer that is
  `http://localhost:8000`. From another machine it is an HTTPS address of your
  reverse proxy: the one-click start listens on its own computer only. Put that
  address into `PUBLIC_BASE_URL`, because the console builds the webhook's
  address from it.
- The people you will target on the staff list, with the same address that
  GoPhish has for them. The webhook finds a person by it.

## 2. Settings in GoPhish

Leave **Capture Passwords** off on every landing page. The platform never needs
what was typed, only that a form was sent, and it drops the content of a form
that GoPhish sends it. GoPhish itself would keep a captured password in its
database in clear text.

**Capture Submitted Data** may be on. In GoPhish 0.12.1 the field **Redirect
to** appears only with it, and that field takes people to your teaching page
after the form.

## 3. Configure the webhook

1. In the console open **Manage > Integration** and go to the panel **GoPhish
   webhook**. Copy the address there. It has the form
   `https://<your-console-host>/api/v1/integrations/gophish/webhook?tenant_id=<TENANT_ID>`.
2. Beside "Webhook signing secret" press **Generate**, and type the code your
   authenticator app shows under **Code from your own authenticator app**. Then
   copy the value. It is shown once, and only administrators can make one.
3. In GoPhish, signed in as an administrator, open **Webhooks** and press **New
   Webhook**. Enter a name, the address as **URL** and the value as **Secret**,
   tick **Is active**, and press **Save changes**.
4. Press **Ping** in the webhook's row. It succeeds only when the address and
   the secret are right.

An installation with one organisation can have the secret in `backend/.env`
instead:

```bash
GOPHISH_WEBHOOK_SECRET="<the same secret>"
```

A secret made in the console comes before this one. When the installation has
several organisations, each needs its own: outside development the one in the
file is then not used.

GoPhish signs each request with
`X-Gophish-Signature: sha256=<hmac-sha256 of the raw body>`, and the platform
compares the signature in constant time. A wrong or missing signature gets a
401. Only while no secret is set at all are unsigned events taken, and only in
development (`ENV` is `development`, `dev`, `local` or `test`).

## 4. Link each GoPhish campaign to a local campaign

GoPhish knows a campaign by a number, `campaign_id`. The platform has to know
which of its own campaigns that is. The link can be made in four ways:

- Launch the campaign from the console (`INTEGRATIONS_GUIDE.md`, section 4). It
  is linked by itself.
- Press **Sync now**. A campaign that the platform does not know yet is added
  and linked, as Tier 2 and `credential_harvest`. If that is wrong, correct it
  with **Edit** in the campaign's row in **Manage > Campaigns**.
- Make the campaign in **Manage > Campaigns** with **+ New campaign** and enter
  the number under **GoPhish campaign id (optional)**.
- Link a campaign that is already there by a call, below. The console has no
  field for that.

### Service tokens for scripts

A script uses a service token, never a person's sign-in. A sign-in is a session
on the server whose key lives in the browser's cookie, and a person's newest
sign-in ends the earlier one, so a script finds nothing there to use. An
organisation's administrator makes a token for the scopes a script needs, in the
console (**Manage > Integration**, "Service tokens for scripts") or with
`POST /api/v1/tenants/<TID>/manage/service-tokens`
`{"name": "nightly import", "scopes": ["campaigns:link"], "expires_in_days": 365, "code": "<6 digits>"}`.
The code is the one the administrator's own authenticator app shows now. Without
it no token is made: neither an open session nor another token is enough.
The token (`pa_svc_...`) is shown once, and only its SHA-256 is stored. It works
for that organisation only, for at most a year, and can be revoked there at any
time. The audit log names its actions `service:<name>`.

| Scope | Opens |
|---|---|
| `campaigns:link` | `POST /api/v1/tenants/<TID>/campaigns/<ID>/link` |
| `events:write` | `POST /api/v1/tenants/<TID>/events` and `/events/csv` (each request at most `MAX_UPLOAD_MB`, 10 MB unless set) |
| `scores:recompute` | `POST /api/v1/tenants/<TID>/recompute` |

### The call that links

```bash
curl -X POST https://<host>/api/v1/tenants/<TID>/campaigns/<LOCAL_CAMPAIGN_ID>/link \
  -H "Authorization: Bearer <service token>" \
  -H "content-type: application/json" \
  -d '{"external_ref": "<gophish_campaign_id>"}'
```

`<LOCAL_CAMPAIGN_ID>` is the platform's own id of the campaign; section 6 says
where to read it. The token needs the scope `campaigns:link`. The number must
belong to a campaign that the organisation's own GoPhish connection can see, or
the call is refused with a 422. Without a connection nobody can check the
number; it is then taken in development and where there is one organisation, and
refused elsewhere (409). A campaign whose vector is "mixed" cannot be linked,
and a local run never is.

### Events that come before the link

An event whose campaign has no link here is acknowledged with a 200 and not
stored. The answer says `unmapped`, and so do the server log and the audit log,
with the campaign and the person. The same happens when a person is not on the
staff list. Once the link is there, press **Sync now** (Manage > Integration):
it brings what was missed, and adds people who are missing, but nobody who was
removed from the list.

An event is left out in the same way, with the reason `another_rid`, when it
names another GoPhish id for a person than the one this campaign has for them.
GoPhish gives a person one id in a campaign, so the event belongs to another
campaign with the same number: one of a GoPhish that was set up anew (below).
**Sync now** brings that event too, when the platform is connected to the
GoPhish that told it.

### The date of a linked campaign

The scores weigh a campaign by its age (half after 180 days). The age of a
linked campaign counts from the day GoPhish launched it, whether a sync, Manage
or the call above set its number. A campaign planned for later has the day it
goes out.

Every **Sync now** also corrects campaigns that were linked earlier and carry
another date, such as the day of their first sync. The scores of people who
failed an old campaign then go down at the next Recompute, or the nightly one.
The line after **Sync now** says how many campaigns were corrected, and so does
the audit log's `sync_gophish` entry (`campaigns_redated`). A campaign with
results from more than a day before that launch keeps its own date.

### When GoPhish was set up anew

A new GoPhish counts its campaigns from 1 again, so it gives a new campaign a
number that an old campaign here still has. The next **Sync now** sees that,
because the old campaign has results from more than a day before the new launch,
and recipients whose ids GoPhish does not list. The number is then taken off the
old campaign, which keeps its results, its people, its date and its tier.
GoPhish's campaign gets one of its own, or the one you made for that number in
**Manage > Campaigns**. What the webhook and the landing page had already told
of the new campaign goes there with the number.

What the landing page's script tells waits one day at most for the recipient's
id. So press **Sync now** within a day of every campaign that was started in
GoPhish itself, or those signals are lost.

It works the other way round too, when you connect an older GoPhish after the
new one. A campaign here loses its number when it is dated more than a day after
the launch in GoPhish and has recipients whose ids GoPhish does not list. The
older campaign comes in as one of its own.

The line after **Sync now** says how many campaigns have lost their number,
unless the sync broke off. The audit log always has it: an entry
`unlink_gophish` for each. A launch from the console does the same at once, and
its answer names the old campaign.

The old GoPhish may go on running, with its webhook on. An open, a click, a form
and a report by the email's own link name the recipient's id, so they are stored
on the old campaign, which needs no number for that. A send names no id, and
neither does a report that GoPhish reads from a mailbox: these are stored on the
new campaign of that number. So switch the webhook of the old GoPhish off while it
still sends, or when it reads a report mailbox.

The platform must know the ids of the old campaign's recipients. Press **Sync
now** once more before you connect the new GoPhish. While the old one still tells
of a campaign, do not delete that campaign here or take its number off by the call
below.

If you connect the old GoPhish again, its campaigns get their numbers back at the
next **Sync now**, as long as a sync or a launch took them off. A number that you
took off by the call below does not come back by itself. Connect the old GoPhish
and send the call twice: for the newer campaign with `{"external_ref": ""}`, then
for the old one with its old number. After that press **Sync now**. To go back to
the new GoPhish, send the two calls the other way round.

In two cases the ids do not tell whether an old campaign here is another one. It
then keeps its number and its date, the line after **Sync now** counts it among
those that kept their date, and the server log names the number:

- The campaign was linked to another number before, for example because the first
  one was a mistake. Its oldest results are from then. Leave it as it is.
- GoPhish was set up anew, and the platform has no ids for the old campaign's
  recipients, because it is from a version that did not keep them. GoPhish's new
  results are then stored on the old campaign, so take the number off it: send
  the call that links (above) for the old campaign with `{"external_ref": ""}`.
  Then press **Sync now**: GoPhish's campaign gets one of its own. What earlier
  syncs stored on the old campaign stays there and counts in both, so send the
  call before the first sync with the new GoPhish if you can.

A launch from the console can tell two campaigns apart where a sync cannot: when
GoPhish was set up anew within a day of the old campaign, and when the old
campaign was launched from the console and no event of it was ever stored here,
by a webhook or a sync. If you launch in GoPhish itself in such a case, take the
number off the old campaign by the call above first.

## 5. Event mapping

| GoPhish event   | Stored event type | Notes |
|-----------------|-------------------|-------|
| `Email Sent`    | `sent`            | who was sent the campaign, and when; scores nothing by itself (below) |
| `Email Opened`  | `opened`          | from a tracking picture, so unreliable; few points |
| `Clicked Link`  | `clicked`         | |
| `Submitted Data`| `submitted`       | the form's content is dropped, only the fact is kept |
| `Email Reported`| `reported`        | protects: it lowers the risk |
| `Error Sending Email` | *(ignored)* | nobody was sent it |
| `Proxied request` | *(ignored)*     | |

### Sends and ignored emails

A send says who was sent the campaign, and when. By itself it scores nothing.
When a person's only events in a campaign are sends, the campaign is ignored: it
is never part of the HRS, its band or its counts. In the Susceptibility Index it
counts as a zero from 7 days after the last send, so a person who leaves
simulated emails alone is shown as harder to fool. Until then they may still
open it.

A local run that was completed or halted before those 7 days had passed is not
counted at all, not later either. An ignored email makes a person look safer in
the index, so it counts only when they had the full 7 days to react. A GoPhish
campaign counts whenever it was completed. An email GoPhish could not send
("Error Sending Email") is no send.

Only the webhook, the sync and a local run's own send record one: the events
endpoints do not take a `sent` event. **Manage > Campaigns** shows how many
people were sent each campaign in its column **Sent**, apart from its events.

### Upgrading an older install: the sends of past campaigns

Versions from before 22 December 2026 dropped "Email Sent". The first **Sync
now** after the upgrade records the sends of every campaign GoPhish still lists,
each with its own time; a second sync stores nothing twice. At the next
Recompute, or the nightly one, the Susceptibility Index of people who ignored a
past campaign can therefore go down, once. It stays as it is for somebody whose
index is 0, or whose campaigns are few and old. What is counted has changed
then, and the people have not.

The HRS and the bands do not change by it, and the portal does not read the
index, so nobody gets training because of it. The same sync can lower the HRS
where it corrects the date of an old campaign (section 4). An organisation that
uses only the webhook gets no back-fill: there, campaigns count from the first
one sent after the upgrade.

### The signals of the landing page's script

The stay on a page, the focus on a field and typing without sending come from
the script `instrumentation/beacon.js` (set up in `instrumentation/README.md`),
as `dwell`, `field_focus` and `typed_no_submit`. The stay is told once it passes
10 seconds and again each time the page is hidden or left, and only the time the
page was shown is counted. The typing is told each time the page is hidden,
until the form is sent.

Your GoPhish landing pages load the file from where you host it. A copy from
before 20 December 2026 goes on working by its older rule: it tells both once,
when the page was first hidden, so a visitor who looks at another tab early
loses them. Copy the new file there.

Two things keep these three signals from you on a GoPhish page, and nothing says
so.

The first is the platform's own setting, and on a new install it stops all of
them. The server takes the script's reports only from pages at the web addresses
in `CORS_ORIGINS`, by default the console's two (`http://localhost:5173` and
`http://127.0.0.1:5173`). A GoPhish landing page stands at another address, so
every browser drops the reports; tried in Microsoft Edge on 23 December 2026,
nothing arrived. If the landing page is on another domain than the console, you
can add its address (such as `https://sim.example.org`) to `CORS_ORIGINS` in
`backend/.env` beside the console's, and then start the backend again: it reads
the file only at its start. In the same trial the stay, the field and the typing
then arrived, but a report sent while the page was being closed was sometimes
lost. Never add an address on the console's own host or domain, another port
included: a page there can then read the platform's answers in the name of
whoever is signed in to the console in that browser.

The second is a browser that blocks trackers. Tried in Brave on 22 December
2026: set to block trackers aggressively, it never asks for a file called
`beacon.js`. At its standard setting too, it drops what the script tells when
the page stands on another site than this platform.

The click and the sent form come from GoPhish itself and are not touched. So on
a GoPhish page a stay, a field or typing that is missing may still have
happened, and the measured depth is a lower bound. A local run's page holds the
script inside itself and tells the server it came from: there nothing was
stopped.

Download and chatbot events come from neither GoPhish nor this script. Send them
to the events endpoints (`/tenants/{tid}/events` or `/events/csv`) under the
names of section 6.

## 6. Extending beyond GoPhish: download and chatbot signals

Two of the model's vectors, `attachment_download` and `chatbot` (see
[`lure_tier_definitions.md`](lure_tier_definitions.md)), need signals that
GoPhish never sends: `download`, `chatbot_turn` and `chatbot_disclosure`. The
landing page's script cannot send them either. They are left out of
`ALLOWED_EVENTS` in `backend/app/integrations/beacon.py` on purpose, because
that endpoint is public and takes only what a landing page can see by itself.

They have to come from something of your own: a tracked download link for an
`attachment_download` lure, or the server behind a chatbot simulator for a
`chatbot` lure. It holds a service token with `events:write` (section 4) and
calls the same endpoint as every other script:

```bash
curl -X POST https://<host>/api/v1/tenants/<TID>/events \
  -H "Authorization: Bearer <service token>" \
  -H "content-type: application/json" \
  -d '{
    "events": [
      {"campaign_id": "<CAMPAIGN_ID>", "employee_id": "<EMPLOYEE_ID>", "event_type": "download"},
      {"campaign_id": "<CAMPAIGN_ID>", "employee_id": "<EMPLOYEE_ID>", "event_type": "chatbot_turn"},
      {"campaign_id": "<CAMPAIGN_ID>", "employee_id": "<EMPLOYEE_ID>", "event_type": "chatbot_turn"},
      {"campaign_id": "<CAMPAIGN_ID>", "employee_id": "<EMPLOYEE_ID>", "event_type": "chatbot_disclosure"}
    ]
  }'
```

`campaign_id` and `employee_id` are the platform's own ids, and not GoPhish's
numbers. A service token cannot read them, and the console's lists do not show
them. An operator or administrator who is signed in to the console opens another
tab in the same browser and enters the console's address with
`/api/v1/tenants/<TID>/manage/campaigns` or
`/api/v1/tenants/<TID>/manage/employees` after it. The answer lists the
campaigns or the people, each with its `id`.

The same events can be sent as a CSV file to `/events/csv`, in the form field
`file`. The columns are `campaign_id`, `employee_id` and `event_type`, then `value`
(the seconds of a `dwell`), `breached` and `occurred_at`, which may be missing.
`backend/data/sample_events.csv` shows the form, with made-up ids. Write
`occurred_at` as `2026-12-22T09:15:00+02:00`. A time without an offset is taken as
UTC, and an event without a time gets the moment it arrives. A row that cannot be
used is counted under `rejected`, and the rest goes in.

Send one event per occurrence, and nothing else: your script must send nothing a
person typed. An event for a campaign or a person that is not the
organisation's, or for a local run, is counted under `rejected` in the answer
and not stored.

You may attach `event_metadata`, to say where an event came from. A field in it
is refused when its name is or holds a credential's word (`app/api/schemas.py`
lists them), however deep it stands: `password`, `user_password`, `smsOTP`. That
refuses harmless names with such a word too, as `token_count` and `card_id`:
give yours a name without one. Data more than 6 levels deep (the metadata itself
is the first), with more than 200 names and list entries, or with a name longer
than 100 characters, is refused as well. A refusal is a 422 that says why, and
none of the request's events is stored. A text under any other name is kept as
sent.

Outside `event_metadata`, a field that is none of the event's own
(`campaign_id`, `employee_id`, `event_type`, `value`, `breached`,
`occurred_at`), `password` too, is not stored, and nothing tells you: the answer
is still a 200. So a 200 does not mean that your script sent nothing it should
not.

| `event_type`         | Meaning                                       | Points toward Compromise Depth |
|----------------------|-----------------------------------------------|:---:|
| `download`           | the attachment of the email was opened        | 15 |
| `chatbot_turn`       | one reply of the person to the chatbot        | 8 per turn, 30 at most |
| `chatbot_disclosure` | a secret or a one-time code told to the chatbot | 15 |

[`lure_tier_definitions.md`](lure_tier_definitions.md), sections 7 and 8, shows
how these points become the depth and the penetration ratio.

## 7. Recompute scores

Events are stored as they arrive. The scores are worked out when somebody asks,
so that a campaign is scored as a whole. A script does it with a service token
with `scores:recompute`:

```bash
curl -X POST https://<host>/api/v1/tenants/<TID>/recompute \
  -H "Authorization: Bearer <service token>"
```

Its answer counts what it scored (`employees_scored`, `campaign_scores`). When
scores read after its own read were saved first, by another recompute, the
portal's floor write or the nightly one, it leaves those as they are and says
so: `"left": "newer scores were stored after its read"`, with `newer_scores_at`,
when those were read.

Run it after a campaign completes, or every few minutes from a scheduled task
while one runs. The backend itself recomputes every organisation once a night
(`NIGHTLY_RECOMPUTE`, at `NIGHTLY_RECOMPUTE_AT`, 02:00 by default), so a
schedule of your own is only for fresher scores while a campaign runs.

## 8. Check the connection

1. **Ping** on GoPhish's **Webhooks** page succeeds.
2. Send yourself a small GoPhish campaign and click its link. **Connection
   status**, at the top of **Manage > Integration**, then counts the events under
   "GoPhish webhook" and says when the last new one came. It counts what **Sync
   now** brought there too, so look before you press that.
3. Press **Recompute**. Your own score has moved.

## What the platform does not do here

It sends no mail for these campaigns, shows and copies no landing page, and
stores no credentials. It only translates GoPhish's notices into events. The
simulation itself stays in GoPhish, which you run under your own authorisation
and rules.
