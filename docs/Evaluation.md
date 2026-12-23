# Evaluation: plan and results

This document says how the platform is evaluated, what the results are so far,
and how to repeat each of them. It covers the measurement layer: the scores and
the events they rest on. GoPhish is evaluated only through the events it feeds
in. The emails that Claude drafts for the prototype's local runs have not been
rated; the panel of section 4 is where they would be.

## 1. Evaluation questions

The project makes three claims that need evidence. Each has an evaluation of its
own:

| # | Claim | Evaluation | Type |
|---|-------|------------|------|
| E1 | The risk score is valid: it puts people in the order a security team would expect, and it reacts sensibly when behaviour and difficulty change. | Score-sanity scenarios | Automated |
| E2 | The tracking behind the score is accurate: the recorded events are what the recipients did. | Tracking-accuracy study | Semi-automated (needs test runs) |
| E3 | The simulated emails are realistic enough to bring out people's usual behaviour. | Blind rater panel | Human study |

A fourth line of evidence supports them: ordinary software correctness, which the
automated tests of both apps check (section 5).

## 2. E1: scoring validity (score sanity)

### Method

Nobody can say what a person's "true risk" is, so there is no right answer to
compare a score with. A model like that can still be checked with property-based
(metamorphic) tests. A scripted scenario states an order that any sensible risk
model must give and checks that the engine gives it. The same scenarios warn when
a change of the scoring constants breaks one of these rules.

### Scenarios and what each proves

1. Depth: going further in a campaign never lowers the risk.
2. Tier, in the severity view: at the same depth, a harder lure (Tier 3) scores
   higher than an easier one.
3. Tier, in the Susceptibility Index: the order is the other way round, because
   being fooled by an easy lure says more about the person.
4. Depth against tier: sending the form of an easy lure (Tier 1) scores higher
   than only clicking in a hard one (Tier 3). This is the main decision in the
   model.
5. Reporting protects: a person who reports the email and goes no further scores
   0, never more than a person who clicked.
6. Age: of two people with the same events, the one whose serious failure is
   recent scores higher than the one whose serious failure is old.
7. Penetration ratio: a click in a link-only lure is 100% of the depth that lure
   can reach. The same click in a credential lure is far below its deepest point.
8. Seniority: it changes the organisation risk and never the HRS. The same
   behaviour gives the same HRS.
9. An ignored campaign: a campaign the person was sent and did nothing with
   changes nothing in the HRS, and lowers the Susceptibility Index once 7 days
   have passed.
10. Bands: a score at the edge of a band falls into the right one of Low,
    Moderate, High and Critical.

### Metric

Each scenario passes or fails. One failure ends the program with an error code,
and the continuous integration (`.github/workflows/ci.yml`) runs the program on
every pull request.

### Result

10 of 10 scenarios pass. Some values from a run:

- Tier severity: HRS 45.0 / 58.5 / 72.0 for Tiers 1 / 2 / 3 at equal depth.
- Susceptibility Index: 63.0 on Tier 1 and 45.0 on Tier 3 for the same events.
- Depth against tier: 57.0 for the form sent on Tier 1, 27.2 for a click on
  Tier 3.
- Age: 45.8 when the serious failure is recent, 26.2 when it is old, for the same
  events.
- An ignored campaign: the Susceptibility Index is 21.2, and 11.4 once it counts;
  the HRS is 15.1 in both cases.

### Reproduce

```bash
cd backend && python scripts/run_eval.py      # its first part
# or as part of the test suite:
python -m pytest app/tests/test_eval.py app/tests/test_scoring.py -q
```

The PowerShell that comes with Windows (5.1) does not know `&&`. Type two lines
there: `cd backend`, then `.venv\Scripts\python.exe scripts\run_eval.py`. The
commands of sections 3 and 4 work in the same way, with
`.venv\Scripts\python.exe` for `python`. Section 5 has its own for Windows.

### Threats to validity

The scenarios show that the model is sensible and consistent with itself. They do
not show that its numbers match how likely a real person is to be caught. That
takes a comparison with real outcomes, which is future work.

The scenarios work out the HRS as the average, the engine's own default, while
the platform's default is the blend. All ten also pass with the blend and with
the peak.

Two choices in the model explain much of what the scores look like:

- Most people score low. By default the headline HRS is the blend
  (`HRS_AGGREGATION=blend`, alpha 0.5). Half of it is the decay-weighted average,
  which spreads one serious failure over all of the person's scored campaigns
  (each campaign with an event of theirs beyond the send, an open or a report
  too). The other half is the peak, the worst campaign after its age is counted;
  it keeps a recent failure in view.
- A single campaign fades too. The evidence floor takes the total weight as at
  least 1, so a person's only campaign scores its risk times its weight, which
  halves every 180 days. In a plain weighted mean the weight would cancel out.

Both follow the agreed formula. The half-life, the floor and the points can be
changed in `backend/app/scoring/constants.py`; the aggregation with
`HRS_AGGREGATION` and `HRS_BLEND_ALPHA` or, for one organisation, in the console's
Settings.

### The study of the weights (December 2026)

#### What was tested

Can learned weights, or our own formula with other weights, rank people better
than ours does? Saad Thibian, a member of the team, studied this on a synthetic
sample: one simulated company of 12,000 people from our own simulator, no real
staff. He asked two questions. A: who engages next, that is, clicks or goes
further? B: who gives away a secret, that is, sends the form or tells the chatbot?
People were ranked within each campaign. The weights were chosen on the campaigns
of January-April 2026 and judged on those of May-October.

The measure of ranking is the AUC. Take one person who then failed and one who did
not: the AUC says how often the score had put the first above the second, so 0.5
is chance and 1 is perfect. Our HRS of that time, with a half-life of 90 days, had
0.646 for A and 0.715 for B.

#### What we checked

- His scripts, run again: 445 of his 502 result fields agree to four decimals. The
  other 57 all belong to one model, gradient boosting.
- The hidden truth, which he could not use. For each simulated person the
  simulator keeps a level of how easily they are fooled. On the test campaigns its
  correlation was 0.505 with our HRS and 0.553 with our Susceptibility Index, both
  at the 90-day half-life (0.547 and 0.591 at 180 days). With his retuned formula,
  the best of his approaches, it was 0.628.
- His search, repeated and widened. Our code finds the same weights, but other
  sets are as good: three of them put 0.9 %, 4.4 % or 0.1 % of the test rows in
  High or Critical (0.7 % with our weights at the 90-day half-life). A choice
  between such sets is a choice about the bands, not about accuracy.
- The bands that people see. Of the 11,670 active people, 461 are flagged (High or
  Critical) at the 90-day half-life and 481 at 180 days. Under his four changes
  together (a half-life of 365 days, the average only, no reporting credit, and
  ignored campaigns as zero risk) it would be 14.

#### What was kept, and why

- The half-life went from 90 to 180 days; he had proposed 365. On the test
  campaigns the gain in ranking holds for A (+0.0044). For B, the HRS's own
  question, it does not: it is +0.0043, but its 95 % range when people and
  campaigns are drawn again, [-0.0009, +0.0119], reaches below zero. So 180 was
  not chosen over 90 for its ranking. A longer half-life lets a score rest on more
  evidence.
- Why not 365? On the test campaigns it adds nothing over 180 (on the validation
  campaigns it is slightly better), and 180 follows a person's change sooner. Under
  365 days 147 people stay flagged for 30 days, which is when the portal by default
  asks for an in-person session, against 109 under 180 and 71 under 90. One half-life
  serves both scores: the Susceptibility Index's correlation with the truth rises
  from 0.553 to 0.591.
- The HRS stays the blend. The average alone ranks worse. Without the reporting
  credit as well it ranks a little better, but far fewer people are flagged: 141
  instead of 461 under the average alone (at the 90-day half-life), 14 under his
  four changes. Of the 721 people who gave away a password or a secret in the last
  month, 418 are flagged at the 90-day half-life; under his four changes 14 would
  be. The peak keeps a recent dangerous failure in view.
- The credit of -10 for reporting stays. Dropping it alone changes nothing that
  holds, and his own logistic regression finds that reporting protects.
- The points and the tiers stay as they are. The seven other numbers of his search
  carry little, and his reversed tiers would turn the HRS into the Susceptibility
  Index.

#### What his models learned

The table sets today's weights beside his. The formula uses none of them; the
console shows the same values on its page "How this score is calculated". How to
read it:

- The two "learned" columns are the coefficients of his logistic regression, one
  for each question, turned into points. Each column is scaled so that one step
  equals today's value: clicked = 15 for the first, sent the form = 30 for the
  second.
- A negative value means that the step made that outcome less likely in the next
  campaign. It is not a penalty. A negative share of the peak means that the worst
  campaign told nothing beyond the average.
- His models look at the past with a fixed 730-day half-life, so they learned
  none.
- The last column is the formula his search chose on the validation campaigns. It
  also counts an ignored campaign as zero risk.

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

#### Ignored campaigns

One more of his proposals was accepted in part. A campaign the person was sent and
ignored counts as zero risk, in the Susceptibility Index only, from 7 days after
the send. A local run that was completed or halted before those 7 days had passed
is not counted: its people did not have the full time to react. In the HRS an
ignored campaign counts nothing, because there it would dilute a recent dangerous
failure. The platform records who was sent an email since December 2026; before
that, a target meant "listed", not "sent".

On the study's sample, on top of the 180 days, the rule brings the index's
correlation with the hidden truth from 0.591 to 0.606. Two limits belong to this
figure. The gain comes from a rule of our simulator, that people who are easier to
fool open more emails, and real open tracking is noisier. It was also measured on
the sample's lists of targets, not measured again on recorded sends.

#### The limit of the whole study

The data is synthetic: one simulated company, one simulator. How real staff
forget, improve or decline is unknown, and the half-life is the most exposed to
it.

## 3. E2: tracking accuracy

### Method

A score can only be as right as its events, so the tracker is checked by itself.
In a scripted campaign sent to a small set of the team's mailboxes, a tester
performs a known list of actions: open only; open and click; open, click and send
the form; report; and so on. That list is the ground truth. It is compared with
what the platform recorded.

An event is identified by `(employee, campaign, stage)`. Repeated events of the
same stage count once, so the study measures whether a stage is detected, not how
often.

### Metrics

Precision, recall and F1, overall and for each kind of event. A false negative is
a real action that the tracker missed. A false positive is an event it reported
that did not happen, for example an open made by a mail scanner.

### Reproduce

Place the two logs (lists of `{employee_id, campaign_id, event_type}`) into
`eval/tracking_accuracy.py` (replace `_demo()`), then:
```bash
cd backend && python -m eval.tracking_accuracy
```

### Status

The program was checked on made-up logs with one missed click and one false open:
overall precision, recall and F1 are about 0.86, and the recall of `clicked` is
0.50. The first field figures come from two local runs and stand below. The
figures that the method asks for, from GoPhish and the team's mailboxes, do not
exist yet. They are planned for test runs between October 2026 and February 2027
and will go into the table of section 6.

### Results: the first field figures

On 22 December 2026 two of the platform's own local runs (the console's
Simulations page) were played by a script, and its list of actions was compared
with what the platform had recorded. Both were credential-harvest runs of 9
made-up people each (run 1, Tier 3; run 2, Tier 1), 18 people in all. The logs
are in `backend/eval/field_runs.json`; the figures are
`eval/tracking_accuracy.py`'s, by person, run and kind of signal. To work the
table out again from that file, run
`python -m pytest app/tests/test_evaluation_document.py -q` in `backend`: it
gives the logs to `eval/tracking_accuracy.py` and compares every figure of the
table.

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

These runs were small and the conditions good. What the figures cannot say:

- Run 1's script was written down after its visits, run 2's before. Run 2 is the
  cleaner of the two.
- One of run 1's clicks was a test request, not a person's click.
- In both, one tester drove one browser on one PC, by a script.
- The browser of both runs let the page's script run. On the same day a browser
  set to block trackers strictly did not: the stay, the field and the typing were
  missing, and nothing said so. Since then a local run's page holds its script
  itself, and Brave and Microsoft Edge stop nothing of it.
- An open and a report are buttons of the demo inbox, so the figures say nothing
  about how well an open is seen in a real mailbox.
- Nothing here went through GoPhish. Its email, its landing pages, its webhook and
  its sync are still to be measured.

### Threats to validity

Opens are hard to measure in real mailboxes. Image proxies and security scanners
report opens that no person made, and blocked images hide real ones. So the
precision and recall of `opened` will be the weakest, and have to be reported with
this warning. Clicks and sent forms are far more reliable and matter more to the
score.

The stay, the field focus and the typing come from a script in the visitor's
browser. On a GoPhish page two things can keep them away, and nothing says so:

- A browser that blocks trackers. There the script is a file of its own, which
  such a browser can refuse (`docs/GoPhish_Integration.md`, section 5).
- The platform's own setting. It takes these signals only from the web addresses
  in `CORS_ORIGINS`, by default the console's two. A page on any other address
  cannot report them, in any browser, until its address is added there. Only a
  page on another domain than the console may be added:
  `docs/GoPhish_Integration.md`, section 5, says why and how.

The click and the sent form still arrive, because GoPhish tells them itself. A
measured compromise depth is a lower bound there.

## 4. E3: email realism

### Method

A blind panel of raters gets a mix of genuine company emails and simulated ones of
every tier, and is not told which is which. Each rater marks how believable every
email is, from 1 to 5, and guesses whether it is a simulation.

### Metrics

- Mean realism (1-5), overall and for simulations against real emails.
- Detection rate: how often raters recognise a simulation. A lower rate means a
  more convincing email.
- False-alarm rate: how often raters call a real email a simulation. It puts the
  detection rate in proportion, because raters who suspect everything also
  recognise every simulation.

### Reproduce

Collect ratings with `eval/templates/realism_ratings_template.csv`
(`rater_id, email_id, is_simulation, guessed_simulation, realism`), then
aggregate:
```bash
cd backend && python -m eval.email_realism         # runs on the template
# in code: aggregate_realism_csv(open('your_ratings.csv').read())
```

### Status

The program that adds up the ratings was checked on template data. The panel has
not been run.

### Threats to validity

The size of the panel and the people in it (do they know the imitated senders?)
affect detection strongly, so the number of raters and how they were found must be
reported. Realism stands in for "brings out people's usual behaviour" and does not
prove it.

## 5. Software correctness (supporting)

The last full run of all tests was on 23 December 2026, at commit `7e2aa573`, and
no test failed:

| Suite | Passed | Command | Folder |
|---|---|---|---|
| Backend | 8,792 | `python -m pytest app/tests -q` | `backend` |
| Backend on PostgreSQL 16 | 370 | `python -m pytest app/tests/test_postgres.py -q` | `backend` |
| Portal | 3,101 | `python -m pytest app/tests -q` | `portal` |
| Portal on PostgreSQL 16 | 14 | `python -m pytest app/tests/test_nul_refused_on_postgres.py -q` | `portal` |
| Console | 4,154 | `npm test` | `frontend` |
| Portal's page | 1,972 | `npm run test:portal` | `frontend` |

That is 18,403 tests. A test that runs with five inputs counts as five. The
backend skipped 5 more and the portal 2: they need file permissions that Windows
does not have, or an account that may create symbolic links, or they are the
PostgreSQL files, which run by themselves with `TEST_POSTGRES_URL` set. The numbers
grow with the code; each command prints today's.

On the same day the tests of the backend, the portal, the console and the portal's
page also ran in a fresh copy of the repository, without any local file and in UTC,
as on GitHub, and none failed. GitHub's own run then found one fault that had never
shown here, in the tests on PostgreSQL: a key that could go to an address saved a
moment before. It was corrected, and the full run above is the one after that.

Where to look in `backend/app/tests`:

- The scoring engine (depth, tiers, decay, penetration, organisation risk,
  explanations): `test_scoring.py`, `test_deepest_depth.py`,
  `test_ignored_campaigns.py`, `test_score_explanation.py`.
- The evaluation programs: `test_eval.py`. The numbers in this document:
  `test_evaluation_document.py`.
- Campaigns, the staff list, users, CSV import and export, integration settings:
  `test_manage.py`, `test_csv_imports.py`.
- The directories (Entra, LDAP) and GoPhish groups, launches and the question
  whether a launch is authorised: `test_directory_gophish.py`.
- The webhook, the sync and the landing page's script: `test_integrations.py`,
  `test_beacon_stays.py`. A "Submitted Data" event that carries a captured password
  is stored as a `submitted` event with no credential value. An event that cannot be
  placed gets an audit row when it came through the signed webhook, and none when it
  came through the public address of the script.
- Sessions, cookies, CSRF, response headers and formulas in CSV exports:
  `test_security.py`, `test_console_sessions.py`. Sign-ins with the old tokens
  (JWT) are refused.
- Roles, and the refusal of credentials in JSON and CSV: `test_api.py`.
- The portal's way in (risk floor, in-person mark): `test_portal.py`.
- Encryption of stored secrets: `test_crypto.py`, `test_lost_key.py`.
- Claude's drafts: the files `test_ai_*.py`. The local runs: `test_local_run*.py`.
  No test calls the real Claude service (`test_no_real_claude_client.py`).

The portal's tests are in `portal/app/tests`, its page's in `portal/spa-tests`, and
the console's beside its code in `frontend/src`.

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
| E1 Scoring validity | scenarios passing | 10 / 10 | 10 / 10 |
| Software correctness | tests passing | all | all (section 5) |
| E2 Tracking accuracy | click/submit F1 | >= 0.95 | 1.00 in two local runs; GoPhish not measured yet |
| E2 Tracking accuracy | open F1 | reported with its warning | 1.00 in two local runs; GoPhish not measured yet |
| E3 Realism | mean realism (simulations) | >= 3.5 / 5 | panel not run yet |
| E3 Realism | detection rate | <= 0.5 | panel not run yet |

## 7. Reproducing everything at once

```bash
cd backend
python -m pip install -r requirements-dev.txt
python -m pytest app/tests -q      # correctness + E1
python scripts/run_eval.py         # E1 + E2/E3 harness demonstrations
python scripts/run_synthetic.py    # end-to-end pipeline on synthetic data
```

## 8. Limitations

- E1 shows that the score is consistent with itself. It does not tie the score to
  how often real people are caught; that needs outcomes collected over a longer
  time.
- E2 and E3 need live campaigns and a panel. The programs and the templates for
  them are complete and tested. For E2 the first figures are from two local runs
  (section 3); everything else is still to be measured.
- The synthetic distribution is an illustration. It inherits the two modelling
  choices of section 2 and is no evidence about a real population.
