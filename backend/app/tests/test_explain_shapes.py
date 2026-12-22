"""Phase 9c, C2 (PLAN_PHASE9C_BUILD.md section 8 and 2.3; BD-03): the explanations' answers in the API
description are the plan's shapes - the console's batch (CC-a, explainApi.js) codes against them - with the
two differences its design calls name: a campaign's `caps` beside the plan's `cap` (N3253), and the learned
values by column (N3351). Each with exactly these fields, each `time` a date-time and the learned `date` a
date; each refusal ErrorOut, the 401 SessionEndedOut (schemas.refusals).
"""
import pytest

from app.main import app

BASE = "/api/v1/tenants/{tenant_id}"
SPEC = app.openapi()

PERSON = {"employee_id", "live_at", "scores_as_of", "campaigns", "sum_w", "evidence_floor", "average", "peak",
          "peak_campaign_id", "mode", "alpha", "blend", "risk_floor", "hrs", "band", "band_low", "band_high",
          "si", "org_risk",
          "ignored", "sum_w_si", "ignored_after_days",                # N3562: the Susceptibility Index's side
          "as_of_days"}                                               # N3563: the what-if's days ahead
CAMPAIGN = {"campaign_id", "campaign_name", "effective_tier", "vector", "steps", "cap", "report_rule", "cd",
            "tier_weight_hrs", "tier_weight_si", "r", "age_days", "w", "rw", "share",
            "caps",                                                   # N3253: beside the plan's fields
            "r_si", "rw_si"}                                          # N3562
IGNORED = {"campaign_id", "campaign_name", "sent_at", "days_since_sent", "counts", "age_days", "w"}
STEP = {"stage", "points", "words"}
CAP = {"what", "limit", "before"}
RUN = {"run_id", "started_at", "people"}
RUN_PERSON = {"employee_id", "hrs_before", "band_before", "hrs_now", "band_now", "hrs_without_run",
              "run_share",
              "tier", "cd", "r", "report_rule",                       # N3332: the run's own score of them
              "risk_floor"}                                          # N3643: the floor that holds the HRS now
MODEL = {"constants", "mode", "alpha", "learned"}
LEARNED = {"source", "date", "units", "caveats", "values"}
PATHS = {"/dashboard/employees/{employee_id}/explanation", "/sim/runs/{run_id}/explanation", "/scoring/model"}


def _named(ref):
    return SPEC["components"]["schemas"][ref["$ref"].rsplit("/", 1)[1]]


def _ref_in(schema):
    if "$ref" in schema:
        return schema
    if "items" in schema:
        return _ref_in(schema["items"])
    return next(_ref_in(s) for s in schema["anyOf"] if s.get("type") != "null")


def _answer(path):
    return SPEC["paths"][BASE + path]["get"]["responses"]["200"]["content"]["application/json"]["schema"]


def _formats(schema, fmt):
    return {name for name, prop in schema["properties"].items()
            if prop.get("format") == fmt or any(s.get("format") == fmt for s in prop.get("anyOf", []))}


def _nullable(schema):
    return {name for name, prop in schema["properties"].items()
            if any(s.get("type") == "null" for s in prop.get("anyOf", []))}


PERSON_SCHEMA = _named(_answer("/dashboard/employees/{employee_id}/explanation"))
CAMPAIGN_SCHEMA = _named(_ref_in(PERSON_SCHEMA["properties"]["campaigns"]))
RUN_SCHEMA = _named(_answer("/sim/runs/{run_id}/explanation"))
MODEL_SCHEMA = _named(_answer("/scoring/model"))
LEARNED_SCHEMA = _named(_ref_in(MODEL_SCHEMA["properties"]["learned"]))


@pytest.mark.parametrize("schema, fields, times, nullable", [
    (PERSON_SCHEMA, PERSON, {"live_at", "scores_as_of"}, {"scores_as_of", "peak_campaign_id", "risk_floor"}),
    (CAMPAIGN_SCHEMA, CAMPAIGN, set(), {"cap", "report_rule"}),
    (_named(_ref_in(PERSON_SCHEMA["properties"]["ignored"])), IGNORED, {"sent_at"}, set()),
    (_named(_ref_in(CAMPAIGN_SCHEMA["properties"]["steps"])), STEP, set(), set()),
    (_named(_ref_in(CAMPAIGN_SCHEMA["properties"]["caps"])), CAP, set(), set()),
    (RUN_SCHEMA, RUN, {"started_at"}, {"started_at"}),
    (_named(_ref_in(RUN_SCHEMA["properties"]["people"])), RUN_PERSON, set(),
     {"hrs_before", "band_before", "report_rule", "risk_floor"}),
    (MODEL_SCHEMA, MODEL, set(), set()),
    (LEARNED_SCHEMA, LEARNED, set(), set()),
], ids=["person", "campaign", "ignored", "step", "cap", "run", "run's person", "model", "learned"])
def test_each_answer_has_the_plans_fields(schema, fields, times, nullable):
    assert set(schema["properties"]) == fields
    assert _formats(schema, "date-time") == times
    assert _nullable(schema) == nullable


def test_the_types_the_console_checks():
    campaign, person = CAMPAIGN_SCHEMA["properties"], RUN_SCHEMA["properties"]
    assert campaign["effective_tier"]["type"] == "integer"
    assert {campaign[k]["type"] for k in ("cd", "r", "w", "rw", "share", "age_days")} == {"number"}
    assert (campaign["steps"]["type"], campaign["caps"]["type"], person["people"]["type"]) == ("array",) * 3
    assert _formats(LEARNED_SCHEMA, "date") == {"date"}
    assert LEARNED_SCHEMA["properties"]["caveats"] == {"items": {"type": "string"}, "type": "array",
                                                       "title": "Caveats"}


def test_the_days_ahead_a_persons_score_is_offered_for():
    read = SPEC["paths"][BASE + "/dashboard/employees/{employee_id}/explanation"]["get"]
    (days,) = [p for p in read["parameters"] if p["in"] == "query"]
    assert (days["name"], days["required"], days["schema"]["enum"], days["schema"]["default"]) == (
        "as_of_days", False, [0, 30, 90, 180, 365], 0)


@pytest.mark.parametrize("path", sorted(PATHS))
def test_each_refusal_is_described(path):
    responses = SPEC["paths"][BASE + path]["get"]["responses"]
    assert {"401", "403", "404"} <= set(responses)
    assert responses["401"]["content"]["application/json"]["schema"]["$ref"].endswith("/SessionEndedOut")
    assert responses["404"]["content"]["application/json"]["schema"]["$ref"].endswith("/ErrorOut")
