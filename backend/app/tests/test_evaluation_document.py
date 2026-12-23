"""Phase 9c, chat 71 (Doc6; decision 30 (1), BD-15): docs/Evaluation.md's numbers are the code's.

* The table of the study's learned values is app/scoring/learned.py's, cell by cell, beside today's weights -
  constants.py's own and the server's default alpha - so that neither can change without the document. It is
  the same table as the console's page "How this score is calculated".
* The score-sanity section: how many scenarios there are, each named, and the figures it quotes. It said
  "9 / 9" after D1 had added a tenth, and quoted a run from before the v0.6 recalibration (28.1 / 36.6 / 45.0
  for the three tiers, where the engine has given 45.0 / 58.5 / 72.0 since). Each figure is read here from the
  scenario's own answer. README.md counts the scenarios too.
* What an ignored campaign does (D1), which the section had as a plan for Phase 9c.
* E2's first field figures (Doc-e): the table is eval/tracking_accuracy.py's own answer on the two runs' logs,
  backend/eval/field_runs.json - each person by their place in the run, what the script did and what the
  platform recorded, a repeated signal as often as it was stored - and what weakens them stands beside them.

Phase 11a (chat 75): the document's words went through the humanizer skill and every pin moved with them.
New: all ten scenarios are run with the blend and the peak too, as the document says; the test files and
commands of its section 5 are there; the only count of tests it gives is the dated one of that section's
table; and a GoPhish page's script is heard only from the addresses in CORS_ORIGINS.

The documents are read as files, their lines joined."""
from __future__ import annotations

import inspect
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import models as m
from app.main import app
from app.scoring import constants as C
from app.scoring import learned, score_employee
from eval import scenarios
from eval.scenarios import SCENARIOS, run_scenarios
from eval.tracking_accuracy import tracking_accuracy

ROOT = Path(__file__).resolve().parents[3]
RAW = (ROOT / "docs" / "Evaluation.md").read_text(encoding="utf-8")
DOC = " ".join(RAW.split())
WORDS = {9: "nine", 10: "ten", 11: "eleven", 12: "twelve"}


def _section(start: str, end: str) -> str:
    return DOC[DOC.index(start):DOC.index(end, DOC.index(start))]


# --- the learned values ------------------------------------------------------------------------------------
HEAD = ["Weight", "Today", "Learned: who engages next", "Learned: who gives a secret",
        "His searched formula"]
STEPS = {
    "opened": "Opened the email", "clicked": "Clicked the link",
    "dwell_over_threshold": f"Stayed on the page over {C.DWELL_THRESHOLD_SECONDS} s",
    "field_focus": "Focused a credential field", "typed_no_submit": "Typed, never sent the form",
    "submitted": "Sent the form", "download": "Downloaded the attachment",
    "chatbot_turn": "A turn with the chatbot", "chatbot_disclosure": "Told the chatbot a secret",
}


def _n(value) -> str:
    """A number as the table writes it: at most two decimals, no trailing zero (the page's own rule)."""
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _expected() -> list[list[str]]:
    engages, secret, searched = (learned.VALUES[k] for k in ("engages", "gives_secret", "searched"))
    rows = [[words, _n(C.CD_POINTS[k]), _n(engages[k]), _n(secret[k]), _n(searched[k])]
            for k, words in STEPS.items()]
    rows += [
        ["The chatbot's turns together, at most", _n(C.CHATBOT_TURN_CAP), "-", "-",
         _n(searched["chatbot_turn_cap"])],
        ["Reported without engaging (the campaign's risk)", _n(C.PROTECTIVE_CREDIT_R),
         *(_n(column["reported_without_engaging"]) for column in (engages, secret, searched))],
        ["Reported after engaging (the depth multiplied)", f"x{_n(C.REPORTED_AFTER_CLICK_MULTIPLIER)}", "-",
         "-", f"x{_n(searched['reported_after_engaging'])}"],
        ["Reported after engaging (points, in his models)", "-",
         *(_n(column["reported_after_engaging_points"]) for column in (engages, secret)), "-"],
    ]
    rows += [[f"Tier {tier}'s weight (HRS)", _n(C.TIER_SEVERITY[tier]),
              *(_n(column["tier_severity"][tier]) for column in (engages, secret, searched))]
             for tier in (1, 2, 3)]
    rows += [
        ["The peak's share (the blend's alpha)", _n(Settings.HRS_BLEND_ALPHA),
         *(_n(column["peak_share"]) for column in (engages, secret, searched))],
        ["The half-life (days)", _n(C.DECAY_HALF_LIFE_DAYS),
         *(f"{_n(column['feature_half_life_days'])} (fixed)" for column in (engages, secret)),
         _n(searched["half_life_days"])],
    ]
    return rows


def _table() -> list[list[str]]:
    lines = RAW.splitlines()
    at = next(n for n, line in enumerate(lines) if line.startswith("| Weight |"))
    found = []
    for line in lines[at:]:
        if not line.startswith("|"):
            break
        found.append([cell.strip() for cell in line.strip().strip("|").split("|")])
    return found


def test_the_table_of_the_learned_values_is_the_frozen_modules():
    head, rule, *rows = _table()
    assert head == HEAD
    assert set("".join(rule)) <= set("-:")
    assert rows == _expected()


def test_no_weight_of_the_module_is_left_out_of_the_table():
    """Every name of the module's three columns, and every step of today's formula, has its row."""
    in_the_table = set(STEPS) | {
        "chatbot_turn_cap", "reported_without_engaging", "reported_after_engaging",
        "reported_after_engaging_points", "tier_severity", "peak_share", "feature_half_life_days",
        "half_life_days"}
    assert {name for column in learned.VALUES.values() for name in column} == in_the_table
    assert set(C.CD_POINTS) == set(STEPS)


def test_the_words_under_the_table_say_its_units_and_what_a_negative_value_means():
    said = _section("#### What his models learned", "| Weight |")
    assert "clicked = 15 for the first, sent the form = 30 for the second" in said
    assert (C.CD_POINTS["clicked"], C.CD_POINTS["submitted"]) == (15, 30)
    assert "A negative value means that the step made that outcome less likely in the next campaign" in said
    assert "a fixed 730-day half-life" in said
    assert "The formula uses none of them" in said


# --- the scenarios ------------------------------------------------------------------------------------------
def _details() -> dict[str, str]:
    results = run_scenarios()
    assert all(ok for _, ok, _ in results), results
    return {name: detail for name, _, detail in results}


def _figures(detail: str) -> list[str]:
    return re.findall(r"(?<![\w.])\d+\.\d+", detail)


def test_every_scenario_is_listed_and_counted():
    count = len(SCENARIOS)
    listed = RAW[RAW.index("### Scenarios and what each proves"):RAW.index("### Metric")]
    assert [int(n) for n in re.findall(r"^(\d+)\. ", listed, re.M)] == list(range(1, count + 1))
    assert f"{count} of {count} scenarios pass." in DOC
    assert f"| E1 Scoring validity | scenarios passing | {count} / {count} | {count} / {count} |" in DOC
    readme = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())
    assert f"plus a {WORDS[count]}-scenario score-sanity gate" in readme


def test_the_result_quotes_what_the_scenarios_give():
    said, of = _section("### Result", "### Reproduce"), _details()
    t1, t2, t3 = _figures(of["tier severity ordering"])
    assert f"Tier severity: HRS {t1} / {t2} / {t3} for Tiers 1 / 2 / 3 at equal depth." in said
    easy, hard = _figures(of["susceptibility inversion"])
    assert f"Susceptibility Index: {easy} on Tier 1 and {hard} on Tier 3 for the same events." in said
    submitted, clicked = _figures(of["submitted-T1 outranks clicked-T3 (HRS)"])
    assert (f"Depth against tier: {submitted} for the form sent on Tier 1, {clicked} for a click on "
            "Tier 3.") in said
    recent, old = _figures(of["recency decay"])
    assert (f"Age: {recent} when the serious failure is recent, {old} when it is old, for the same "
            "events.") in said
    hrs, same, still, alone, waiting, counted = _figures(
        of["an ignored campaign lowers only the susceptibility, after 7 days"])
    assert hrs == same == still and alone == waiting
    assert (f"An ignored campaign: the Susceptibility Index is {alone}, and {counted} once it counts; the "
            f"HRS is {hrs} in both cases.") in said


@pytest.mark.parametrize("mode", ["average", "blend", "peak"])
def test_every_scenario_passes_with_each_way_to_make_the_hrs_as_the_document_says(monkeypatch, mode):
    """The scenarios take the engine's default, the average; the server's is the blend."""
    said = _section("### Threats to validity", "### The study of the weights")
    assert ("The scenarios work out the HRS as the average, the engine's own default, while the platform's "
            "default is the blend. All ten also pass with the blend and with the peak.") in said
    assert inspect.signature(score_employee).parameters["aggregation"].default == "average"
    assert Settings.HRS_AGGREGATION == "blend" and WORDS[len(SCENARIOS)] == "ten"
    asked = []

    def in_this_mode(*args, **kwargs):
        asked.append(mode)
        return score_employee(*args, aggregation=mode, **kwargs)
    monkeypatch.setattr(scenarios, "score_employee", in_this_mode)
    results = run_scenarios()
    assert asked and all(ok for _, ok, _ in results), results


# --- (d): the ignored campaigns -----------------------------------------------------------------------------
def test_what_an_ignored_campaign_does_is_said_as_built():
    study = _section("### The study of the weights (December 2026)", "## 3. E2")
    assert "For Phase 9c" not in study and 'today a target means "listed"' not in study
    built = _section("#### Ignored campaigns", "#### The limit of the whole study")
    assert f"from {C.IGNORED_AFTER_DAYS} days after the send" in built
    assert "in the Susceptibility Index only" in built
    # its gain was measured on the sample, not on recorded sends: said beside the figures
    assert "not measured again on recorded sends" in built


# --- E2: the first field figures ----------------------------------------------------------------------------
FIELD = json.loads((ROOT / "backend" / "eval" / "field_runs.json").read_text(encoding="utf-8"))
# each kind of signal as the table names it, in the order it comes
SIGNALS = {"sent": "Sent", "opened": "Opened", "clicked": "Clicked the link", "dwell": "Looked at the page",
           "field_focus": "Focused a field", "typed_no_submit": "Typed without sending",
           "submitted": "Sent the form", "reported": "Reported"}


def _field(run: dict) -> dict:
    """tracking_accuracy's own answer for one run of the file: what was done against what was recorded."""
    def log(name: str) -> list[dict]:
        return [{"employee_id": who, "campaign_id": run["run"], "event_type": kind}
                for who, kinds in run[name].items() for kind in kinds]
    return tracking_accuracy(log("done"), log("recorded"))


def test_the_field_figures_are_the_harness_s_own_on_the_two_runs_logs():
    said = _section("### Results: the first field figures", "### Threats to validity")
    one, two = (_field(run) for run in FIELD["runs"])
    rows = [[cell.strip() for cell in row.strip().strip("|").split("|")]
            for row in RAW[RAW.index("| Signal | Run 1"):].split("\n\n")[0].splitlines()]
    assert rows[0] == ["Signal", "Run 1: done", "Run 1: recorded", "Run 2: done", "Run 2: recorded"]
    assert [row[0] for row in rows[2:]] == [*SIGNALS.values(), "All"]
    by_kind = [(of["by_event_type"], of["overall"]) for of in (one, two)]
    assert set(by_kind[0][0]) == set(by_kind[1][0]) == set(SIGNALS) == {k.value for k in m.EventType} - {
        "download", "chatbot_turn", "chatbot_disclosure"}                       # what a local run can record
    for row, kind in zip(rows[2:], [*SIGNALS, None], strict=True):
        found = [kinds[kind] if kind else overall for kinds, overall in by_kind]
        assert row[1:] == [str(n) for x in found for n in (x["tp"] + x["fn"], x["tp"] + x["fp"])], row[0]
    for of, words in ((one, "run 1"), (two, "run 2")):
        done, right = of["ground_truth_events"], of["overall"]["tp"]
        assert f"{right} of {done} in {words}" in said
        assert of["overall"] == {"tp": right, "fp": 0, "fn": 0, "precision": 1.0, "recall": 1.0, "f1": 1.0}
    assert "none was missed, and none was recorded that was not done" in said
    assert "Precision, recall and F1 are 1.00 in both runs, overall and for each kind" in said


def test_the_field_figures_say_what_they_come_from_and_what_weakens_them():
    said = _section("### Results: the first field figures", "### Threats to validity")
    assert FIELD["date"] == "2026-12-22" and "On 22 December 2026" in said
    assert [run["tier"] for run in FIELD["runs"]] == [3, 1] and "(run 1, Tier 3; run 2, Tier 1)" in said
    assert {run["vector"] for run in FIELD["runs"]} == {"credential_harvest"}
    assert [len(run["done"]) for run in FIELD["runs"]] == [9, 9]
    assert "9 made-up people each" in said
    # the script of the first run was written down after its visits
    assert [run["script_written_before"] for run in FIELD["runs"]] == [False, True]
    assert "Run 1's script was written down after its visits, run 2's before" in said
    for limit in ("One of run 1's clicks was a test request, not a person's click",
                  "one tester drove one browser on one PC, by a script",
                  "An open and a report are buttons of the demo inbox",
                  "Nothing here went through GoPhish"):
        assert limit in said, limit
    assert "`backend/eval/field_runs.json`" in said
    # the way to work the table out again is this file's own test (chat 76, G48)
    assert "run `python -m pytest app/tests/test_evaluation_document.py -q` in `backend`" in said
    assert Path(__file__).name == "test_evaluation_document.py"
    # ... and wherever else the document speaks of them
    summary = _section("## 6. Results summary", "## 7.")
    assert summary.count("| 1.00 in two local runs; GoPhish not measured yet |") == 2
    assert "the first figures are from two local runs" in _section("## 8. Limitations", "- The synthetic")


def test_a_page_on_another_address_is_not_heard_by_default_as_the_threats_say(fresh_db):
    """The final security review's ai-sim-2: a beacon post from a GoPhish page is refused by its preflight."""
    threats = DOC[DOC.rindex("### Threats to validity", 0, DOC.index("## 4. E3")):DOC.index("## 4. E3")]
    assert ("It takes these signals only from the web addresses in `CORS_ORIGINS`, by default the console's "
            "two. A page on any other address cannot report them, in any browser, until its address is added "
            "there. Only a page on another domain than the console may be added") in threats
    assert len(Settings.CORS_ORIGINS.split(",")) == 2
    asks = {"Origin": "http://gophish.example", "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type"}
    with TestClient(app) as client:
        found = client.options("/api/v1/integrations/beacon", headers=asks)
        assert found.status_code == 400 and "access-control-allow-origin" not in found.headers
        own = client.options("/api/v1/integrations/beacon",
                             headers={**asks, "Origin": Settings.CORS_ORIGINS.split(",")[0]})
        assert own.status_code == 200 and own.headers["access-control-allow-origin"]


# --- section 5: the tests -----------------------------------------------------------------------------------
def test_the_test_files_and_commands_it_names_are_there():
    said = _section("## 5. Software correctness", "## 6.")
    tests = ROOT / "backend" / "app" / "tests"
    named = re.findall(r"`(test_[\w*]+\.py)`", said)
    assert len(named) > 15
    for name in named:
        assert list(tests.glob(name)), name
    commands = re.findall(r"`python -m pytest (app/tests\S*) -q` \| `(backend|portal)`", said)
    assert len(commands) == 4
    for path, folder in commands:
        assert (ROOT / folder / path).exists(), (folder, path)
    scripts = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))["scripts"]
    assert "| `npm test` | `frontend` |" in said and "test" in scripts
    assert "| `npm run test:portal` | `frontend` |" in said and "test:portal" in scripts
    assert (ROOT / "portal" / "spa-tests").is_dir()


def test_the_one_count_of_tests_is_dated_and_adds_up():
    said = _section("## 5. Software correctness", "## 6.")
    assert ("The last full run of all tests was on 23 December 2026, at commit `9ec1b08c`, and no test "
            "failed:") in said
    counts = [int(n.replace(",", "")) for n in re.findall(r"\| ([\d,]+) \| `(?:python|npm)", said)]
    assert len(counts) == 6 and f"That is {sum(counts):,} tests." in said
    assert "| Software correctness | tests passing | all | all (section 5) |" in DOC
    assert "119 automated tests" not in DOC and "119 / 119" not in DOC        # September's count, long gone
