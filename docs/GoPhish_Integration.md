# GoPhish Integration Guide

For a campaign to real mailboxes this platform is the **scoring and
analytics** layer. The campaign itself - sending mail, hosting landing
pages, tracking clicks - is run by **GoPhish** (MIT-licensed, purpose-built
for authorised simulations). This guide connects the two: GoPhish emits a
webhook per recipient event, and the adapter here translates those events
into the scoring pipeline. (The platform's own local runs, Phase 9c, need no
GoPhish and send no mail: `Administration.md`, "Simulations".)

```
   ┌────────────┐   webhook per event    ┌───────────────────────────┐
   │  GoPhish   │ ─────────────────────► │  /integrations/gophish/    │
   │ (engine)   │  Sent/Opened/Clicked/  │  webhook  (this platform)  │
   │            │  Submitted/Reported    │  -> scoring pipeline        │
   └────────────┘                        └───────────────────────────┘
```

## 1. Prerequisites

- A running GoPhish instance used strictly for **authorised** simulations
  against consented recipients / mailboxes your team controls.
- This platform running and reachable from GoPhish over HTTPS.
- The employees you'll target already loaded here (their `email` must match
  the recipient email GoPhish uses - that's the join key).

## 2. Recommended GoPhish hardening

**Disable password capture in GoPhish.** When building a landing page,
leave **"Capture Passwords"** unchecked (you can keep "Capture Submitted
Data" to know a submission happened). This platform never needs the typed
credential - only the fact that a submission occurred. The adapter also
**drops any captured payload** it receives (defence in depth), but turning
it off at the source is the right default for a privacy-respecting program.

## 3. Configure the webhook

In GoPhish -> **Webhooks** -> New:

- **URL:** `https://<your-console-host>/api/v1/integrations/gophish/webhook?tenant_id=<TENANT_ID>`
- **Secret:** a long random string.

Then set the same secret on this platform so inbound signatures are
verified:

```bash
export GOPHISH_WEBHOOK_SECRET="<the same secret>"
```

If the secret is unset here, signatures are **not** verified - acceptable
for local testing only. GoPhish signs each request with
`X-Gophish-Signature: sha256=<hmac-sha256 of the raw body>`; the adapter
validates it with a constant-time comparison.

## 4. Link each GoPhish campaign to a local campaign

**Scripts use a service token, never a person's sign-in.** A sign-in is a
server-side session that lives in the browser's cookie (and the newest
sign-in of a person ends the earlier one), so the console's login gives a
script nothing to use. An organisation admin makes a service token for the
scopes a script needs - in the console (**Manage > Integration**, "Service tokens") or
with `POST /api/v1/tenants/<TID>/manage/service-tokens`
`{"name": "nightly import", "scopes": ["campaigns:link"], "expires_in_days": 365}`.
The token (`pa_svc_...`) is shown **once**; only its SHA-256 is stored. It
works for that organisation only, for at most a year, and can be revoked
there at any time. The audit log names its actions `service:<name>`.

| Scope | Opens |
|---|---|
| `campaigns:link` | `POST /api/v1/tenants/<TID>/campaigns/<ID>/link` |
| `events:write` | `POST /api/v1/tenants/<TID>/events` and `/events/csv` (each request at most `MAX_UPLOAD_MB`, 10 MB unless set) |
| `scores:recompute` | `POST /api/v1/tenants/<TID>/recompute` |

GoPhish identifies campaigns by a numeric `campaign_id`. Associate it with
the corresponding local campaign once (a service token with
`campaigns:link`, or an operator / org-admin in the console):

```bash
curl -X POST https://<host>/api/v1/tenants/<TID>/campaigns/<LOCAL_CAMPAIGN_ID>/link \
  -H "Authorization: Bearer <service token>" \
  -H "content-type: application/json" \
  -d '{"external_ref": "<gophish_campaign_id>"}'
```

Inbound events whose `campaign_id` has no linked local campaign are
acknowledged but not stored (the response says so), so GoPhish won't
retry-storm while you fix the link. Then press **Sync now** (Manage >
Integration): it brings what was missed.

### The date of a linked campaign

The scores weigh a campaign by its age (half after 180 days). The age of a
linked campaign counts from the day GoPhish launched it, whether a sync, Manage
or the link call above set its number. A campaign planned for later has the day
it goes out.

Every **Sync now** also corrects campaigns that were linked earlier and carry
another date, such as the day of their first sync. The scores of people who
failed an old campaign then go down at the next Recompute, or the nightly one.
The audit log's `sync_gophish` entry says how many campaigns were corrected
(`campaigns_redated`).

## 5. Event mapping

| GoPhish event   | Stored event type | Notes |
|-----------------|-------------------|-------|
| `Email Sent`    | `sent`            | who was sent the campaign, and when; scores nothing by itself (below) |
| `Email Opened`  | `opened`          | open-pixel; unreliable, low weight |
| `Clicked Link`  | `clicked`         | |
| `Submitted Data`| `submitted`       | **payload discarded**; only the fact is kept |
| `Email Reported`| `reported`        | protective - lowers risk |
| `Error Sending Email` | *(ignored)* | nobody was sent it |
| `Proxied request` | *(ignored)*     | |

**A send** says who was sent the campaign, and when. By itself it scores
nothing. When a person's only events in a campaign are sends, the campaign
is ignored: it is never part of the HRS, its band or its counts. In the
Susceptibility Index it counts as a zero from 7 days after the last send, so
a person who leaves simulated emails alone is shown as harder to fool. Until
then they may still open it. A local run that was completed or halted before
those 7 days had passed is not counted at all, not later either. An ignored
email makes a person look safer in the index, so it counts only when they had
the full 7 days to react. A GoPhish campaign counts whenever it was completed.
An email GoPhish could not send ("Error Sending
Email") is no send. Only the webhook, the sync and a local run's own send
record one: the events endpoints do not take a `sent` event.

**Manage > Campaigns** shows how many people were sent each campaign, in its
**Sent** column, apart from its events.

### Upgrading to Phase 9c: the sends of past campaigns

Versions before Phase 9c dropped "Email Sent". The first **Sync now** after
the upgrade records the sends of every campaign GoPhish still lists, each
with its own time; a second sync stores nothing twice. At the next
Recompute, or the nightly one, the Susceptibility Index of people who ignored
a past campaign can therefore go down, once. It stays as it is for somebody
whose index is 0, or whose campaigns are few and old. That is a change in what
is counted, not in the people. The HRS and the bands do not change by it, and
the portal does not read the index, so nobody gets training because of it. The
same sync can lower the HRS where it corrects the date of an old campaign
(section 4). An organisation that uses only the webhook gets no back-fill:
there, campaigns count from the first one sent after the upgrade.

### The landing-page beacon

Dwell time, field-focus and typed-no-submit come from the beacon
(`instrumentation/beacon.js`, set up in `instrumentation/README.md`), as
`dwell`, `field_focus` and `typed_no_submit`. Phase 9c changed when it tells
them. The stay is told once it passes 10 seconds and again each time the
page is hidden or left, and only the time the page was shown is counted; the
typing is told each time the page is hidden, until the form is sent. Before,
both were told once, when the page was first hidden, so a visitor who looked
at another tab early lost them. Your GoPhish landing pages load the file
from where you host it: copy the new file there. An old copy goes on
working, with the old rule.

**A browser that blocks trackers can keep these three from you, and nothing
says so.** Tried in Brave on 22 December 2026: set to block trackers
aggressively, it never asks for a file called `beacon.js`. At its standard
setting too, it drops what the script tells when the page stands on another
site than this platform. The click and the sent form come from GoPhish itself
and are not touched. So on a GoPhish page a stay, a field or typing that is
missing may still have happened, and the measured depth is a lower bound. A
local run's page holds the script inside itself and tells the server it came
from: there nothing was stopped.

Download and chatbot events come from neither: POST them to the standard
ingestion endpoints (`/tenants/{tid}/events` or `/events/csv`) under the
same event-type names (section 6), and they score the same.

## 6. Extending beyond GoPhish: download & chatbot signals

Two of the model's vectors - `attachment_download` and `chatbot` (see
[`lure_tier_definitions.md`](lure_tier_definitions.md)) - need signals GoPhish
never emits and the landing-page beacon deliberately doesn't accept either:
`download`, `chatbot_turn`, and `chatbot_disclosure` are excluded from
`ALLOWED_EVENTS` in `backend/app/integrations/beacon.py` on purpose, because
that endpoint is a public, token-only surface meant only for the passive
signals a landing page can observe by itself.

These richer events are expected to come from **your own instrumented
surface** instead - a tracked download link/redirect for an
`attachment_download` lure, or a chatbot-simulator backend for a `chatbot`
lure - something that can hold a service token with `events:write` (section 4)
and call the same authenticated ingestion endpoint everything else here uses:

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

`campaign_id`/`employee_id` are this platform's own internal IDs (the same
ones from `/manage/campaigns` and `/manage/employees`), not GoPhish's numeric
IDs - same join convention as everywhere else in this guide. Send one event per
occurrence, and nothing else: your script must send nothing a person typed.

You may attach `event_metadata`, to say where an event came from. A field in it
is refused when its name is or holds a credential's word (`app/api/schemas.py`
lists them), however deep it stands: `password`, `user_password`, `smsOTP`. That
refuses harmless names with such a word too, as `token_count` and `card_id`: give
yours a name without one. Data more than 6 levels deep (the metadata itself is
the first), with more than 200 names and list entries, or with a name longer than
100 characters, is refused as well. A refusal is a 422 that says why, and none of
the request's events is stored. A text under any other name is kept as sent.

Outside `event_metadata`, a field that is none of the event's own (`campaign_id`,
`employee_id`, `event_type`, `value`, `breached`, `occurred_at`), `password` too,
is not stored, and nothing tells you: the answer is still a 200. So a 200 does not
mean that your script sent nothing it should not.

| `event_type`          | Meaning                                    | Points toward Compromise Depth |
|------------------------|--------------------------------------------|:---:|
| `download`             | opened/downloaded the lure attachment      | 15 (flat) |
| `chatbot_turn`         | one meaningful reply in the chatbot        | 8 per turn, capped at 30 total |
| `chatbot_disclosure`   | disclosed a secret/OTP to the chatbot      | 15 (flat) |

See [`lure_tier_definitions.md`](lure_tier_definitions.md) §7-8 for how these
points combine with tier and vector into the full Compromise Depth and
penetration-ratio math - the worked examples there cover both vectors end to
end.

## 7. Recompute scores

Events accumulate as they arrive. Scores are recomputed on demand so a run
is scored as a batch (a service token with `scores:recompute`):

```bash
curl -X POST https://<host>/api/v1/tenants/<TID>/recompute \
  -H "Authorization: Bearer <service token>"
```

Its answer counts what it scored (`employees_scored`, `campaign_scores`); when
scores read after its own read were saved first - by another recompute, the
portal's floor write or the nightly one - it leaves those as they are and says
so: `"left": "newer scores were stored after its read"`, with
`newer_scores_at`, when those were read.

Run it after a campaign completes, or on a schedule (e.g. a cron / task
that calls `recompute` every few minutes during an active campaign). The
backend itself recomputes every organisation once a night
(`NIGHTLY_RECOMPUTE`, at `NIGHTLY_RECOMPUTE_AT` - 02:00 by default), so a
schedule is only for fresher scores while a campaign runs.

## 8. Verifying the connection

- GoPhish -> Webhooks -> **Ping** should return success once the URL/secret
  are set.
- Send yourself a test email from a small GoPhish campaign, click it, and
  confirm the event appears (the webhook response is `{"status":"recorded"}`)
  and the person's score moves after a `recompute`.

## What the adapter deliberately does NOT do

It does not send mail, render or clone pages, or store credentials. It is a
one-way translator from GoPhish's event notifications into interaction
metadata. For these campaigns the simulation surface stays entirely in
GoPhish, which you operate under your own authorisation and rules of
engagement.
