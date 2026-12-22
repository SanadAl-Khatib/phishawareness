"""Phase 9c, chat 71 (Doc6; decision 30 (1), BD-15): docs/Evaluation.md's numbers are the code's.

* The table of the study's learned values is app/scoring/learned.py's, cell by cell, beside today's weights -
  constants.py's own and the server's default alpha - so that neither can change without the document. It is
  the same table as the console's page "How this score is calculated".
* The score-sanity section: how many scenarios there are, each named, and the figures it quotes. It said
  "9 / 9" after D1 had added a tenth, and quoted a run from before the v0.6 recalibration (28.1 / 36.6 / 45.0
  for the three tiers, where the engine has given 45.0 / 58.5 / 72.0 since). Each figure is read here from the
  scenario's own answer. README.md counts the scenarios too.
* What an ignored campaign does (D1), which the section had as a plan for Phase 9c.

The documents are read as files, their lines joined."""
from __future__ import annotations

import re
from pathlib import Path

from app.config import Settings
from app.scoring import constants as C
from app.scoring import learned
from eval.scenarios import SCENARIOS, run_scenarios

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
    said = _section("**What his models learned.**", "| Weight |")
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
    listed = _section("### Scenarios and what each proves", "### Metric")
    assert [int(n) for n in re.findall(r"(?:^| )(\d+)\. \*\*", listed)] == list(range(1, count + 1))
    assert f"**{count} / {count} scenarios pass.**" in DOC
    assert f"| E1 Scoring validity | scenarios passing | {count} / {count} | **{count} / {count}** |" in DOC
    readme = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())
    assert f"plus a {WORDS[count]}-scenario score-sanity gate" in readme


def test_the_result_quotes_what_the_scenarios_give():
    said, of = _section("### Result", "### Reproduce"), _details()
    t1, t2, t3 = _figures(of["tier severity ordering"])
    assert f"Tier severity: HRS {t1} / {t2} / {t3} for Tiers 1 / 2 / 3 at equal depth." in said
    easy, hard = _figures(of["susceptibility inversion"])
    assert f"Susceptibility inversion: {easy} (T1) vs {hard} (T3) on identical events." in said
    submitted, clicked = _figures(of["submitted-T1 outranks clicked-T3 (HRS)"])
    assert f"Submitted-T1 ({submitted}) > Clicked-T3 ({clicked})." in said
    recent, old = _figures(of["recency decay"])
    assert f"Recency: recent-failure {recent} vs old-failure {old} on identical events." in said
    hrs, same, still, alone, waiting, counted = _figures(
        of["an ignored campaign lowers only the susceptibility, after 7 days"])
    assert hrs == same == still and alone == waiting
    assert (f"An ignored campaign: the Susceptibility Index {alone}, and {counted} once it counts; the HRS "
            f"{hrs} in both cases.") in said


# --- (d): the ignored campaigns -----------------------------------------------------------------------------
def test_what_an_ignored_campaign_does_is_said_as_built():
    study = _section("### The study of the weights (December 2026)", "## 3. E2")
    assert "**For Phase 9c:**" not in study and 'today a target means "listed"' not in study
    built = _section("**Added in Phase 9c:**", "The data is synthetic")
    assert f"from {C.IGNORED_AFTER_DAYS} days after the send" in built
    assert "in the Susceptibility Index only" in built
    # its gain was measured on the sample, not on recorded sends: said beside the figures
    assert "not measured again on recorded sends" in built
