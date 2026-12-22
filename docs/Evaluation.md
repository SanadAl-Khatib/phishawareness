# Evaluation Plan & Results

AI-Powered Phishing Awareness & Risk-Scoring Platform - Capstone 2.

This document defines how the platform is evaluated, the metrics used, how
to reproduce every result, and the current findings. It is written to drop
into the capstone report. It covers the **measurement layer**: the scores
and the events they rest on. GoPhish is evaluated only through the events
it feeds in. The emails Claude drafts for the prototype's local runs
(Phase 9c) have not been rated: E3's panel is where they would be.

## 1. Evaluation questions

The build has three claims that need evidence, each mapped to an evaluation:

| # | Claim | Evaluation | Type |
|---|-------|------------|------|
| E1 | The risk score is **valid** - it orders people the way a security team would expect, and behaves sensibly as behaviour and difficulty vary. | Score-sanity scenarios | Automated |
| E2 | The **tracking** the score depends on is accurate - recorded events match what recipients actually did. | Tracking-accuracy study | Semi-automated (needs QA runs) |
| E3 | The simulated lures are **realistic** enough to elicit representative behaviour. | Blind rater panel | Human study |

A fourth, supporting line of evidence is ordinary **software correctness**:
119 automated tests over the schema, scoring engine, API, access control,
the GoPhish/directory adapters, secret encryption, session/CSRF handling,
and the remediation portal.

## 2. E1 - Scoring validity (score-sanity)

### Method
Because there is no labelled ground-truth "true risk" for a person, we
evaluate the score the way numerical models without gold labels are
evaluated: **property-based / metamorphic testing**. We assert relationships
that must hold for any defensible risk model, using scripted scenarios with
a known expected ordering, and check the engine honours them. This also
guards against regressions whenever the scoring constants are re-tuned.

### Scenarios and what each proves
1. **Depth monotonicity** - going further in a campaign never lowers risk.
2. **Tier severity ordering** - at equal depth, a harder lure (Tier 3)
   scores higher than an easier one (severity view).
3. **Susceptibility inversion** - the secondary index inverts this: being
   fooled by an *easy* lure signals higher susceptibility.
4. **Submitted-T1 outranks Clicked-T3** - depth dominates tier, so
   submitting credentials to an easy lure is worse than merely clicking a
   hard one. (The headline decision the model encodes.)
5. **Reporting is protective** - reporting before clicking yields zero
   compromise and sits below any real engagement.
6. **Recency decay** - with identical events, the person whose *severe*
   failure is recent scores higher than one whose severe failure is old.
7. **Penetration fairness** - a click on a link-only lure is 100% of that
   vector's reachable depth, while the same click on a credential lure is
   far short of its ceiling.
8. **Org-overlay separation** - role changes org-priority but not the
   individual HRS (identical behaviour ⇒ identical HRS).
9. **An ignored campaign** - a campaign the person was sent and did
   nothing with changes nothing in the HRS, and lowers the susceptibility
   index once 7 days have passed.
10. **Band boundaries** - scores map to the correct Low/Moderate/High/
    Critical bands at the boundary values.

### Metric
Pass/fail per scenario; the suite is a hard gate (any failure fails the
process).

### Result
**10 / 10 scenarios pass.** Illustrative values from a run:

- Tier severity: HRS 45.0 / 58.5 / 72.0 for Tiers 1 / 2 / 3 at equal depth.
- Susceptibility inversion: 63.0 (T1) vs 45.0 (T3) on identical events.
- Submitted-T1 (57.0) > Clicked-T3 (27.2).
- Recency: recent-failure 45.8 vs old-failure 26.2 on identical events.
- An ignored campaign: the Susceptibility Index 21.2, and 11.4 once it
  counts; the HRS 15.1 in both cases.

### Reproduce
```bash
cd backend && python scripts/run_eval.py      # section 1
# or as part of the test suite:
python -m pytest app/tests/test_eval.py app/tests/test_scoring.py -q
```

### Threats to validity
Property tests confirm the model is *self-consistent and sensible*, not that
its absolute numbers match real-world compromise probability. Calibration
against real outcomes (below) is future work. Two modelling choices worth
noting in the report. The distribution skews Low: by default the headline
HRS is the blend (`HRS_AGGREGATION=blend`, alpha 0.5), and half of it is
the decay-weighted average, which spreads a single severe failure over all
of the person's scored campaigns (each campaign with an event of theirs
beyond the send, an open or a report too); the other half, the worst decayed campaign (the
peak), keeps a recent one in view. And a lone campaign fades too: the
evidence floor takes the total weight as at least 1, so a person's only
campaign scores its risk times its weight, which halves every 180 days (a
weighted mean alone would cancel the weight). Both are faithful to the
agreed formula; the half-life, the floor and the points are tunable in
`constants.py`, the aggregation by `HRS_AGGREGATION` and `HRS_BLEND_ALPHA`
or, for one organisation, in the console's Settings.

### The study of the weights (December 2026)
**What was tested.** The team's study by Saad Thibian asked whether learned
models, or a retuned formula, rank people better than ours. It ran on a
synthetic sample - one simulated company of 12,000 people from our own
simulator, not real staff - with two questions: who engages next (A: a
click or deeper) and who gives a secret (B: the form submitted or the
chatbot told), ranked within each campaign; weights were chosen on the
campaigns of January-April 2026 and judged on May-October. In Phase 9b we
checked it:

- **His scripts, re-run:** 445 of his 502 result fields agree to four
  decimals; the other 57 are all one model's (gradient boosting).
- **The hidden truth he could not use** - the simulator's own "how easily
  fooled" level of each person: on the test campaigns its correlation is
  0.505 with our HRS and 0.553 with our Susceptibility Index as they were,
  at the 90-day half-life (0.547 and 0.591 at 180 days), and 0.628 with
  his retuned formula, the best of his approaches.
- **His search, reproduced and widened:** our code lands on his weights, but
  the best lies on a plateau - equally good sets put 0.9 %, 4.4 % or 0.1 %
  of the test rows in High or Critical (0.7 % at the 90-day half-life): "a
  choice about the bands, not about accuracy".
- **The bands people see** under each change: of the 11,670 active people,
  461 are flagged (High or Critical) at the 90-day half-life and 481 at
  180, 14 under his four changes together.

**What was kept, and why.**

- **The half-life, 90 -> 180 days** (he proposed 365). Its gain on test
  holds for A (+0.0044 in ranking); for B, the HRS's own question, it does
  not (+0.0043, but its 95 % range when people and campaigns are drawn
  again, [-0.0009, +0.0119], reaches below zero). So 180 was not chosen
  over 90 for its ranking: a longer half-life lets a score rest on more
  evidence. And not 365, because 180 follows a person's change sooner: 365
  adds nothing over it on test (on validation it is slightly better), and
  147 people stay flagged for 30 days, to the portal's in-person step,
  against 109 at 180 and 71 at 90; 481 are flagged at 180. One half-life
  serves both scores: the Susceptibility Index's correlation with the truth
  rises from 0.553 to 0.591.
- **The blend, not the average only.** The average alone ranks worse; with
  the reporting credit dropped too it ranks a little better, but the
  flagged group shrinks - 141 people instead of 461 under the average
  alone (at the 90-day half-life), 14 under his four changes; of the 721
  who gave a password or a secret in the last month, 418 are flagged at the
  90-day half-life and 14 would be. The peak keeps a recent dangerous
  failure in view.
- **The -10 reporting credit:** dropping it alone changes nothing that
  holds, and his own logistic regression finds reporting protective.
- **Today's points and tiers:** his search's seven other numbers carry
  little, and his reversed tiers would make the HRS the Susceptibility
  Index.

**What his models learned.** The table sets today's weights beside his. The
formula uses none of them; the console shows the same values on its page
"How this score is calculated". How to read it:

- The two "learned" columns are the coefficients of his logistic
  regression, one for each question, turned into points. Each column is
  scaled so that one step equals today's value: clicked = 15 for the first,
  sent the form = 30 for the second.
- A negative value means that the step made that outcome less likely in the
  next campaign. It is not a penalty. A negative share of the peak means
  that the worst campaign told nothing beyond the average.
- His models look at the past with a fixed 730-day half-life, so they
  learned none.
- The last column is the formula his search chose on the validation
  campaigns. It also counts an ignored campaign as zero risk.

| Weight | Today | Learned: who engages next | Learned: who gives a secret | His searched formula |
|---|---|---|---|---|
| Opened the email | 2 | 3.4 | 34 | 10 |
| Clicked the link | 15 | 15 | 56.5 | 15 |
| Stayed on the page over 10 s | 5 | -0.1 | 8.9 | 10 |
| Focused a credential field | 5 | 3.3 | 2.5 | 5 |
| Typed, never sent the form | 10 | -1.5 | -7 | 0 |
| Sent the form | 30 | 10.6 | 30 | 30 |
| Downloaded the attachment | 15 | 9.9 | 35.1 | 25 |
| A turn with the chatbot | 8 | 1.5 | 6.8 | 4 |
| Told the chatbot a secret | 15 | 1.3 | -7.6 | 15 |
| The chatbot's turns together, at most | 30 | - | - | 30 |
| Reported without engaging (the campaign's risk) | -10 | -16.8 | -48 | 0 |
| Reported after engaging (the depth multiplied) | x0.4 | - | - | x0.7 |
| Reported after engaging (points, in his models) | - | -13.2 | -58.2 | - |
| Tier 1's weight (HRS) | 1 | 1 | 1 | 1.4 |
| Tier 2's weight (HRS) | 1.3 | 1.37 | 1.28 | 1.3 |
| Tier 3's weight (HRS) | 1.6 | 1.48 | 1.27 | 1 |
| The peak's share (the blend's alpha) | 0.5 | -0.48 | -0.24 | 0 |
| The half-life (days) | 180 | 730 (fixed) | 730 (fixed) | 2000 |

**Added in Phase 9c:** a campaign the person was sent and ignored counts as
zero risk, in the Susceptibility Index only, from 7 days after the send. A
local run that was completed or halted before those 7 days had passed is not
counted: its people did not have the full time to react.
The platform records who was sent an email since then; before, a target
meant "listed", not "sent". In the HRS it would dilute a recent dangerous
failure, so there it counts nothing. On the study's sample, on top of the
180 days, it brings the index's correlation with the hidden truth from
0.591 to 0.606. Two limits. The gain comes from a rule of our simulator,
that people who are easier to fool open more emails; real open tracking is
noisier. And it was measured on the sample's lists of targets, not measured
again on recorded sends.

The data is synthetic - one simulated company, one simulator: how real
staff forget, improve or decline is unknown, and the half-life is the most
exposed to it.

## 3. E2 - Tracking accuracy

### Method
The score is only as trustworthy as its inputs, so the tracker is validated
independently. Run a **scripted QA campaign** against a small set of team
mailboxes where a tester performs a *known* sequence of actions (open only;
open + click; open + click + submit; report; etc.). This scripted log is
the **ground truth**. Compare it to what the tracker captured and this
platform ingested.

An event is identified by `(employee, campaign, stage)`; repeated events of
the same stage collapse to one, so we measure **stage detection**, not raw
counts.

### Metrics
Precision, recall, and F1 - overall and per event type - where a false
negative is a real action the tracker missed and a false positive is an
event it reported that didn't happen (e.g. a prefetch/scanner open).

### Reproduce
Place the two logs (lists of `{employee_id, campaign_id, event_type}`) into
`eval/tracking_accuracy.py` (replace `_demo()`), then:
```bash
cd backend && python -m eval.tracking_accuracy
```

### Status
Harness verified on synthetic logs (demo: overall P/R/F1 ~ 0.86 with one
injected miss and one spurious open; `clicked` recall 0.50 from the missed
click). The first field figures, from two local runs, are below. **The numbers
of the method's own campaign - GoPhish and team mailboxes - are to be collected
during the Oct 2026-Feb 2027 QA runs** and pasted into the results table of
section 6.

### Results: the first field figures
On 22 December 2026 two of the platform's own local runs (the console's
Simulations page) were played by a script and compared with what the platform
had recorded. Both were credential-harvest runs of 9 made-up people each (run 1,
Tier 3; run 2, Tier 1), 18 people in all. The logs are in
`backend/eval/field_runs.json`; the figures are `eval/tracking_accuracy.py`'s,
by person, run and kind of signal.

| Signal | Run 1: done | Run 1: recorded | Run 2: done | Run 2: recorded |
|---|---|---|---|---|
| Sent | 9 | 9 | 9 | 9 |
| Opened | 8 | 8 | 7 | 7 |
| Clicked the link | 7 | 7 | 5 | 5 |
| Looked at the page | 6 | 6 | 5 | 5 |
| Focused a field | 4 | 4 | 4 | 4 |
| Typed without sending | 1 | 1 | 1 | 1 |
| Sent the form | 2 | 2 | 2 | 2 |
| Reported | 3 | 3 | 1 | 1 |
| All | 40 | 40 | 34 | 34 |

The platform recorded 40 of 40 in run 1 and 34 of 34 in run 2: none was missed,
and none was recorded that was not done. Precision, recall and F1 are 1.00 in
both runs, overall and for each kind.

These are small, friendly runs, and the figures say no more than that:

- Run 1's script was written down after its visits, run 2's before. Run 2 is the
  cleaner of the two.
- One of run 1's clicks was a test request, not a person's click.
- In both, one tester drove one browser on one PC, by a script.
- The browser of both runs let the page's script run. One set to block trackers
  strictly did not, the same day: the stay, the field and the typing were
  missing, and nothing said so. Since then a local run's page holds its script
  itself, and Brave and Microsoft Edge stop nothing of it.
- An open and a report are buttons of the demo inbox, so the figures say nothing
  about how well an open is seen in a real mailbox.
- Nothing here went through GoPhish: its email, its landing pages, its webhook
  and its sync are still to be measured in the QA runs.

### Threats to validity
Open-tracking is inherently noisy (image proxies and security scanners
inflate opens; blocked images suppress them), so `opened` precision/recall
will be the weakest and should be reported with that caveat. Click/submit
are far more reliable and matter more to the score.

The stay, the field focus and the typing come from a script in the visitor's
browser. A browser that blocks trackers can stop it on a GoPhish page, where it
is a file of its own and often tells another site (`docs/GoPhish_Integration.md`,
section 5), and nothing says so. There the recall of these three depends on the
browsers people use, and a measured compromise depth is a lower bound.

## 4. E3 - Email realism

### Method
A **blind rater panel**: assemble a set mixing genuine corporate emails and
simulated lures across tiers. Raters, blind to which is which, (a) rate each
for believability on a 1-5 scale and (b) guess whether it is a simulation.

### Metrics
- **Mean realism** (1-5), overall and for simulations vs real emails.
- **Detection rate** - how often raters correctly flag a simulation
  (lower ⇒ more convincing).
- **False-alarm rate** - how often raters flag a *real* email as simulated
  (contextualises detection: if raters call everything a sim, a low
  detection rate is meaningless).

### Reproduce
Collect ratings with `eval/templates/realism_ratings_template.csv`
(`rater_id, email_id, is_simulation, guessed_simulation, realism`), then
aggregate:
```bash
cd backend && python -m eval.email_realism         # runs on the template
# in code: aggregate_realism_csv(open('your_ratings.csv').read())
```

### Status
Aggregation logic verified on template data. **Panel to be run** with the
team's lure set; results pasted below.

### Threats to validity
Rater pool size and composition (familiarity with the impersonated brands)
strongly affect detection; report N and recruitment. Realism is a proxy for
"elicits representative behaviour", not a guarantee of it.

## 5. Software correctness (supporting)

119 automated tests, all passing (93 backend + 26 portal):

- **17** scoring-engine tests (depth, tiers, decay, penetration, org
  overlay, explainability).
- **11** management tests (campaigns/roster/users CRUD, CSV import/export,
  integration configuration).
- **11** directory & GoPhish adapter tests (Entra/LDAP sync, GoPhish group
  and campaign lifecycle, the authorization gate), including a check that a
  "Submitted Data" event carrying a captured password is stored as a
  `submitted` event with **no credential value persisted**.
- **10** security regression tests (response headers, JWT expiry/alg
  enforcement, session cookies, CSRF, CSV formula-injection escaping).
- **9** API/auth tests (seed->login->ingest->recompute->dashboard, RBAC, the
  credential-rejection guardrail on JSON and CSV, departmental-viewer
  scoping).
- **8** webhook/beacon ingestion tests (HMAC verification, credential-drop,
  per-tenant secret, sync idempotency, and the unmapped-event diagnostics:
  an audit row on the HMAC-verified webhook path, deliberately none on the
  public beacon path).
- **7** portal-hook tests (risk floor, in-person mark, dashboard badge).
- **6** production-hardening tests, **6** secret-encryption tests, **4**
  evaluation-harness tests, **4** beacon-trends tests (backend).
- **26** portal-side tests (the escalation flow against a fake
  PhishAwareness, encryption including the legacy-credential scrub on
  upgrade, and the service-token client).

```bash
# from the repository root, with the backend virtualenv active
cd backend && python -m pytest app/tests -q
cd ../portal && python -m pytest app/tests -q   # the portal reuses that venv
```

On Windows without the virtualenv activated, call its interpreter directly:

```bat
backend\.venv\Scripts\python.exe -m pytest backend\app\tests -q
backend\.venv\Scripts\python.exe -m pytest portal\app\tests -q
```

## 6. Results summary

| Evaluation | Metric | Target | Result |
|-----------|--------|--------|--------|
| E1 Scoring validity | scenarios passing | 10 / 10 | **10 / 10** |
| Software correctness | tests passing | all | **119 / 119** |
| E2 Tracking accuracy | click/submit F1 | >= 0.95 | two local runs, 1.00; _GoPhish QA run pending_ |
| E2 Tracking accuracy | open F1 | report w/ caveat | two local runs, 1.00; _GoPhish QA run pending_ |
| E3 Realism | mean realism (sims) | >= 3.5 / 5 | _panel pending_ |
| E3 Realism | detection rate | <= 0.5 | _panel pending_ |

## 7. Reproducing everything at once

```bash
cd backend
python -m pip install -r requirements-dev.txt
python -m pytest app/tests -q      # correctness + E1
python scripts/run_eval.py         # E1 + E2/E3 harness demonstrations
python scripts/run_synthetic.py    # end-to-end pipeline on synthetic data
```

## 8. Limitations

- E1 establishes internal validity (self-consistency), not calibration to
  real compromise rates; calibration needs longitudinal outcome data.
- E2 and E3 require live runs and a rater panel; the harness and templates
  are complete and tested. For E2 the first figures are from two local runs
  (section 3); the rest of the numbers are to be filled from the scheduled
  runs.
- The synthetic distribution is illustrative and inherits the two modelling
  choices noted in §2; it is not evidence about a real population.
