# Difficulty tiers of a simulated email

*A reference for the scoring model. A lure is the simulated phishing email with
everything it leads to. This document says how hard each kind of lure is to spot
and what that difficulty does to a person's score. It contains no lure, only the
characteristics of the three tiers and the warning signs to teach.*

The platform writes lure text in two places, in both of them by Claude or by the
labelled simulated writer. One is the email of a local run. The other is the
**Sample draft** on the console's AI provider page, written for a made-up
organisation, shown once and never kept. The fixed prompt behind both
(`backend/app/ai/prompt.py`) describes the same three tiers.

---

## 1. Why tiers exist

A person who falls for a crude mass email full of typing errors tells us something
else than one who falls for a well-made email written for them. Every campaign
therefore has a difficulty tier, from 1 (easy to spot) to 3 (hard), and the
scoring engine uses the tier in two ways:

| View | Coefficients in the code | Tier 1 | Tier 2 | Tier 3 | Used for |
|------|--------------------------|:------:|:------:|:------:|----------|
| Severity: how dangerous the mistake is | `TIER_SEVERITY` | 1.0 | 1.3 | 1.6 | Human Risk Score (HRS) |
| Susceptibility: how easily the person is fooled | `TIER_SUSCEPTIBILITY` | 1.4 | 1.2 | 1.0 | Susceptibility Index |

The two run in opposite directions on purpose:

- Severity rises with the tier. Falling for the hardest and most realistic attack
  has the most dangerous outcome, so Tier 3 has the highest weight (1.6). The HRS,
  the platform's main score, uses this view.
- Susceptibility falls with the tier. An easy lure is one that most people would
  spot, so being fooled by it says more about the person, and Tier 1 has the
  highest weight (1.4).

A person who keeps falling for easy lures can therefore be Moderate in the HRS
and still have a high Susceptibility Index. The two call for different training.

---

## 2. How the tier enters the score

The Compromise Depth (CD) of a campaign is the sum of the points for the stages a
person reached in it: `opened` 2, `clicked` 15, `dwell>10s` 5, `field_focus` 5,
`typed_no_submit` 10, `submitted` 30, `download` 15, `chatbot_disclosure` 15, and
the chatbot's turns together at most 30. It is capped at 100 per campaign.

The campaign's risk is `r = CD x tier coefficient`, capped at 100. It stands
directly on the scale of the bands, which have no gaps: Low is below 25, Moderate
from 25, High from 50 and Critical from 75. The score as shown decides, with its
one decimal, so 24.9 is Low and 25.0 is Moderate. The examples show a campaign's risk on its own day; the older
the campaign, the less of it is left in the score.

Example A: a click and nothing more (CD = opened 2 + clicked 15 = 17).

| | Tier 1 | Tier 2 | Tier 3 |
|---|:---:|:---:|:---:|
| Severity `r = 17 x t` | 17.0 (Low) | 22.1 (Low) | 27.2 (Moderate) |

The person did the same thing in all three columns. In a convincing Tier 3 lure
the click already counts as Moderate; in an obvious Tier 1 lure it stays Low.

Example B: the whole form sent (CD = 2+15+5+5+30 = 57; the 10 points for typing
count only while the form is not sent).

| | Tier 1 | Tier 2 | Tier 3 |
|---|:---:|:---:|:---:|
| Severity `r = 57 x t` | 57.0 (High) | 74.1 (High) | 91.2 (Critical) |
| Susceptibility `r = 57 x t` | 79.8 (Critical) | 68.4 (High) | 57.0 (High) |

Sending the form is serious on every tier. The susceptibility view turns the
order round: there the mistake in the easy Tier 1 lure weighs most.

---

## 3. The three tiers

Each tier is described by what a trained person, or a mail filter, would look at
in an email. The warning signs at the end of each tier are what the training
should teach people to notice.

### Tier 1: low sophistication (broad, obvious)

Purpose: a basic check that finds people who click almost anything. The lure is
easy to spot, with several obvious signs.

- Sender: a clearly wrong or free-mail address, a display name that has nothing
  to do with the domain.
- Personalisation: none, only a general greeting ("Dear user", "Dear customer").
- Pretext: implausible or exaggerated (a lottery, an unexpected refund, "account
  will be deleted in 24h").
- Craft: spelling and grammar errors, distorted logos, uneven formatting.
- Targeting: sent in bulk, the same for everyone.
- Typical vectors: `link_only`, sometimes `credential_harvest` with a crude page.
- Coefficients: severity 1.0, susceptibility 1.4.
- A mistake here means high susceptibility: the person skips the basic checks.
- Warning signs to teach: a sender that does not fit, a general greeting, urgency
  together with a reward, visible errors, a link that shows another address when
  the mouse is on it.

### Tier 2: moderate sophistication (plausible, semi-targeted)

Purpose: the realistic everyday phishing email that most employees really get. It
takes some care to spot, with one or two small signs.

- Sender: a look-alike or believable internal sender or service (for example an
  "IT Service Desk").
- Personalisation: light (the right first name, the department, the name of a
  real internal system).
- Pretext: believable and routine (a password that expires, a shared document, an
  HR form, a delivery notice).
- Craft: clean text, the right branding, few obvious errors or none.
- Targeting: a group (a department or a role), not one person.
- Typical vectors: `credential_harvest`, `attachment_download`, `link_only`.
- Coefficients: severity 1.3, susceptibility 1.2.
- A mistake here means a realistic gap. This tier is the closest to the attacks
  people meet outside the training.
- Warning signs to teach: a domain that is almost right, an unexpected request to
  sign in, "verify" or "re-enter" requests, a tone or a process slightly
  different from the usual.

### Tier 3: high sophistication (targeted, spear phishing)

Purpose: to measure how people hold out against a determined attacker who has
prepared for them. The lure is hard to spot. It has few signs or none, so a
careful eye is not enough and people need a fixed way to check.

- Sender: a forged address or an exact look-alike domain; it may name a real
  colleague or manager.
- Personalisation: heavy (the role, the current project, the manager's name, a
  recent internal event).
- Pretext: fits the situation and the moment (a real deadline, a migration, an
  announcement).
- Craft: professional text and branding that cannot be told from the real ones,
  with the right signatures and footers.
- Targeting: one person or a small, valuable group (executives, finance,
  administrators).
- Typical vectors: `credential_harvest`, `attachment_download`, `chatbot`.
- Coefficients: severity 1.6, susceptibility 1.0.
- A mistake here means the highest severity: careful people fall for it too, and
  the damage can be large.
- Warning signs to teach: check a sensitive request through another channel; ask
  "does this request fit our process?"; look twice at every request for a
  sign-in, a payment or a password, however genuine the message looks.

---

## 4. Tiers and attack vectors

The penetration ratio is the depth a person reached, divided by the deepest one
person can reach with that vector. The vector limits how far a person can go; the
tier has nothing to do with it and only scales the depth that was reached.

| Vector | Reachable stages | Deepest CD | Notes |
|--------|------------------|:----------:|-------|
| `link_only` | opened, clicked | 17 | Shows only who clicks; there is no field for a password. |
| `credential_harvest` | opened, clicked, dwell, field_focus, typed_no_submit or submitted | 57 | All stages of a sign-in page. The stages between the click and the form come from the page's script. |
| `attachment_download` | opened, clicked, download | 32 | For lures that would deliver malware. |
| `chatbot` | opened, clicked, chatbot_turn (<=30), chatbot_disclosure | 62 | Social engineering in a conversation. |
| `mixed` | those of the person's own vector | - | Only in the synthetic sample data, where each person is given one of the vectors above (`assigned_vector`). A real campaign that is set to `mixed` is scored as `credential_harvest`. |

---

## 5. Setting the tier in the platform

Each campaign has a `tier` (1-3) and an `attack_vector`. Where they are set
depends on how the campaign is made:

- In **Manage > Campaigns**, choose both in the form that **+ New campaign**
  opens. **Edit** in the campaign's row changes them later. A service token
  cannot change them: the endpoint for it
  (`PATCH /api/v1/tenants/{tenant_id}/manage/campaigns/{campaign_id}`) refuses
  every service token.
- For a GoPhish campaign launched from the console (**Manage > Integration**),
  choose both in the launch form.
- A campaign that was started in GoPhish and comes in with **Sync now** gets Tier 2
  and `credential_harvest`. Correct them with **Edit**; the next sync keeps what
  you chose. Or make the campaign first, in **Manage > Campaigns**, with its
  GoPhish number, its tier and its vector. **Sync now** then finds it and keeps
  them.
- For a local run, choose both when you make it on the **Simulations** page. They
  never change, because the email is written for them.

The scores use the campaign's tier as it is at the recompute. The vector counts in
no score, only in the penetration ratio (section 4). A campaign with a GoPhish
number cannot be set to `mixed`; the platform asks for its real vector.

Tier 3 imitates the person's own manager. A Tier 3 campaign is therefore scored as
Tier 2 for a person with no manager on file.

The tier is decided before the lure is written: by its author in GoPhish, or for
a local run by the person who makes the run. The platform does not judge the text
itself. It scores what people then do.

---

## 6. Calibration

- The coefficients are in `backend/app/scoring/constants.py`. To tune the model,
  change them there; no other code of the engine has to change.
- The two views keep "dangerous when it happens" (severity, the HRS) apart from
  "likely to happen" (susceptibility), so a training programme can act on both.
- The tier only scales what a person did. A person's seniority does not touch
  their HRS; it counts only in the separate organisation risk. So no score goes
  up because of who somebody is, only because of what they did with a lure of a
  known difficulty.

---

## 7. The deepest depth of each vector

The penetration ratio divides by `vector_max_depth`: the points of exactly the
stages the vector can reach, added up. Typing without sending (10) and sending
the form (30) exclude each other, so only the larger one counts.

| Vector | opened 2 | clicked 15 | dwell 5 | field_focus 5 | typed 10 | submitted 30 | download 15 | chatbot_turn <=30 | chatbot_disc 15 | Max CD |
|---|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|
| `link_only` | ✓ | ✓ | | | | | | | | 17 |
| `credential_harvest` | ✓ | ✓ | ✓ | ✓ | or submitted | ✓ | | | | 57 |
| `attachment_download` | ✓ | ✓ | | | | | ✓ | | | 32 |
| `chatbot` | ✓ | ✓ | | | | | | ✓ | ✓ | 62 |

For `chatbot_turn` the table takes the most that all turns together can give
(`CHATBOT_TURN_CAP = 30`), where a single turn gives 8. In a `mixed` sample
campaign each person's own vector (`assigned_vector`) decides the Max CD.

`download`, `chatbot_turn` and `chatbot_disclosure` come neither from GoPhish nor
from the landing page's script. [`GoPhish_Integration.md`](GoPhish_Integration.md),
section 6, shows with an example how your own attachment tracking or chatbot can
send them to the standard ingestion endpoint.

## 8. The penetration ratio in examples

`penetration_ratio = depth_reached / vector_max_depth` (0-1). It answers "how far
did they go, of how far this lure could take them" and says nothing about the
danger. A person's details show it as "reached N%", from the scores saved at the
last recompute, by hand or at night. Percentages saved before 22 December 2026
still counted both the typing and the sent form for a credential lure (67); the
next recompute corrects them. No depth, HRS or band changes with it.

| Scenario | Stages reached | depth | vector max | penetration |
|---|---|:--:|:--:|:--:|
| Credential lure, clicked + dwelled + focused, no submit | 2+15+5+5 | 27 | 57 | 0.47 |
| Credential lure, full submit | 2+15+5+5+30 | 57 | 57 | 1.00 |
| Link-only lure, clicked | 2+15 | 17 | 17 | 1.00 |
| Attachment lure, opened + clicked, no download | 2+15 | 17 | 32 | 0.53 |

Rows 2 and 3 both reach 1.00. The click in the link-only lure has a low severity
(`r = 17 x tier`), the sent form a much higher one (`r = 57 x tier`). The ratio
tells how completely a person followed the lure, the severity how dangerous that
was. The platform reports both, so an operator can tell "all the way in a weak
lure" from "all the way in a dangerous one".

## 9. Special cases

- Somebody who reports the email and does nothing past opening it has CD 0 on any
  tier, so a penetration of 0, and the campaign's severity risk is the
  protective credit of `-10`.
- Somebody who reports it but also clicked or went further has their CD multiplied
  by `0.4`, before the tier coefficient and before the penetration ratio.
- The age of a campaign lowers its risk `r`, never its CD. The penetration ratio
  uses the full depth, so it always describes what happened at the time.
- The tier and the vector do not depend on each other. A Tier 3 `link_only` lure
  can still reach only CD 17: a harder lure adds no stages, it gives the same ones
  more weight.
