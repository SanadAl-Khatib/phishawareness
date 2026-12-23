"""Phase 9c, R1-R3, R8 and R9 (PLAN_PHASE9C_BUILD.md section 7 and 2.3; BD-03): the local runs' answers in
the API description are the plan's shapes - the console's batch (R10, simApi.js) codes against them.

`Run`, its person, `DraftRow` with its `Draft`, the kept draft, the list's row, the run form's context with
its profile and event, `Message` with its body, and the trace with its person: each with exactly the plan's
fields, and each `time` written as a date-time. `DraftRow` has two fields more (R2, design calls N3462,
N3463 - told to R10-a): `rescued` (a boolean) and `preview` - the draft in our frame as one person of the
run will receive it (`Preview`: whom it is for, the From line, the subject and the `Message` body). The
draft, the approval, the send, the halt and the complete answer `Run`, as one run's read does; the open and
the report `Message`.
"""
import pytest

from app.main import app

BASE = "/api/v1/tenants/{tenant_id}/sim"
SPEC = app.openapi()

RUN = {"id", "name", "tier", "vector", "status", "department", "people", "created_at", "created_by",
       "sent_at", "sent_by", "halted_at", "halted_by", "completed_at", "completed_by", "drafting_since",
       "drafts", "kept"}
PERSON = {"employee_id", "full_name", "department", "effective_tier"}
DRAFT_ROW = {"id", "kind", "tier", "provider", "status", "model_asked", "model_served", "cost_micro_usd",
             "elapsed_ms", "stop_reason", "refusal_category", "error_kind", "content", "kept_from_at",
             "created_at", "created_by", "approved_at", "approved_by", "rescued", "preview"}
PREVIEW = {"full_name", "sender_name", "sender_address", "subject", "body"}
DRAFT = {"subject", "sender_role", "greeting", "paragraphs", "button_label", "sign_off", "red_flags"}
KEPT = {"id", "kind", "approved_at"}
ROW = {"id", "name", "tier", "vector", "status", "people", "created_at", "sent_at"}
CONTEXT = {"ticked", "profile", "events", "per_run_cap"}       # the last R10-a's found item (N3581)
PROFILE = {"org_name", "industry", "locale", "sending_domain"}
EVENT = {"id", "title", "event_date"}
MESSAGE = {"id", "employee_id", "full_name", "sender_name", "sender_address", "subject", "body", "link",
           "simulated", "kept_from_at", "sent_at", "opened_at", "reported_at"}
BODY = {"greeting", "paragraphs", "button_label", "sign_off"}
TRACE = {"run_id", "status", "as_of", "people"}
SIGNALS = {"sent_at", "opened_at", "clicked_at", "field_focus_at", "typed_at", "submitted_at", "reported_at"}
TRACE_PERSON = SIGNALS | {"employee_id", "full_name", "longest_stay_s", "compromise_depth",
                          "penetration_ratio"}


def _named(ref):
    return SPEC["components"]["schemas"][ref["$ref"].rsplit("/", 1)[1]]


def _ref_in(schema):
    """The component a property names - itself, inside a list, or beside null."""
    if "$ref" in schema:
        return schema
    if "items" in schema:
        return _ref_in(schema["items"])
    return next(_ref_in(s) for s in schema["anyOf"] if s.get("type") != "null")


def _answer(path, method, status):
    return SPEC["paths"][BASE + path][method]["responses"][status]["content"]["application/json"]["schema"]


def _is_time(schema):
    return schema.get("format") == "date-time" or any(s.get("format") == "date-time"
                                                      for s in schema.get("anyOf", []))


RUN_SCHEMA = _named(_answer("/runs", "post", "201"))
ROW_SCHEMA = _named(_ref_in(_answer("/runs", "get", "200")))
CONTEXT_SCHEMA = _named(_answer("/context", "get", "200"))
MESSAGES = _answer("/runs/{run_id}/messages", "get", "200")
MESSAGE_SCHEMA = _named(_ref_in(MESSAGES))
TRACE_SCHEMA = _named(_answer("/runs/{run_id}/trace", "get", "200"))
TRACE_PERSON_SCHEMA = _named(_ref_in(TRACE_SCHEMA["properties"]["people"]))


@pytest.mark.parametrize("schema, fields, times", [
    (RUN_SCHEMA, RUN, {"created_at", "sent_at", "halted_at", "completed_at", "drafting_since"}),
    (_named(_ref_in(RUN_SCHEMA["properties"]["people"])), PERSON, set()),
    (_named(_ref_in(RUN_SCHEMA["properties"]["drafts"])), DRAFT_ROW, {"kept_from_at", "created_at",
                                                                     "approved_at"}),
    (_named(_ref_in(_named(_ref_in(RUN_SCHEMA["properties"]["drafts"]))["properties"]["content"])), DRAFT,
     set()),
    (_named(_ref_in(_named(_ref_in(RUN_SCHEMA["properties"]["drafts"]))["properties"]["preview"])), PREVIEW,
     set()),
    (_named(_ref_in(RUN_SCHEMA["properties"]["kept"])), KEPT, {"approved_at"}),
    (ROW_SCHEMA, ROW, {"created_at", "sent_at"}),
    (CONTEXT_SCHEMA, CONTEXT, set()),
    (_named(_ref_in(CONTEXT_SCHEMA["properties"]["profile"])), PROFILE, set()),
    (_named(_ref_in(CONTEXT_SCHEMA["properties"]["events"])), EVENT, {"event_date"}),
    (MESSAGE_SCHEMA, MESSAGE, {"kept_from_at", "sent_at", "opened_at", "reported_at"}),
    (_named(_ref_in(MESSAGE_SCHEMA["properties"]["body"])), BODY, set()),
    (TRACE_SCHEMA, TRACE, {"as_of"}),
    (TRACE_PERSON_SCHEMA, TRACE_PERSON, SIGNALS),
], ids=["Run", "person", "DraftRow", "Draft", "preview", "kept", "list row", "context", "profile", "event",
        "Message", "body", "trace", "trace person"])
def test_each_answer_has_the_plans_fields_and_its_times_are_date_times(schema, fields, times):
    assert set(schema["properties"]) == fields
    assert {name for name, prop in schema["properties"].items() if _is_time(prop)} == times


def test_one_run_answers_the_same_run_as_the_create():
    assert _answer("/runs/{run_id}", "get", "200") == _answer("/runs", "post", "201")


@pytest.mark.parametrize("how", ["draft", "approve", "send", "halt", "complete"])
def test_the_draft_approval_send_halt_and_complete_answer_the_same_run(how):
    assert _answer(f"/runs/{{run_id}}/{how}", "post", "200") == _answer("/runs", "post", "201")


def test_the_context_says_the_people_a_run_may_have_as_a_whole_number():
    assert CONTEXT_SCHEMA["properties"]["per_run_cap"]["type"] == "integer"
    assert "per_run_cap" in CONTEXT_SCHEMA["required"]


def test_the_send_takes_the_tick_and_the_drafts_shown_which_an_older_client_leaves_out():
    body = _named(SPEC["paths"][BASE + "/runs/{run_id}/send"]["post"]["requestBody"]["content"]
                  ["application/json"]["schema"])
    assert (set(body["properties"]), body["required"], body["additionalProperties"]) == (
        {"authorized", "drafts"}, ["authorized"], False)
    [ids] = [s["items"] for s in body["properties"]["drafts"]["anyOf"] if s["type"] == "array"]
    assert ids["type"] == "string"


def test_the_messages_read_answers_a_list_of_messages():
    assert MESSAGES["type"] == "array"
    message = MESSAGE_SCHEMA["properties"]
    assert message["simulated"]["type"] == "boolean"
    assert sorted(s["type"] for s in message["link"]["anyOf"]) == ["null", "string"]    # no rid: null - N3214
    assert "link" in MESSAGE_SCHEMA["required"]
    assert message["body"]["$ref"].endswith("/MessageBodyOut")
    assert _named(_ref_in(message["body"]))["properties"]["paragraphs"]["type"] == "array"


@pytest.mark.parametrize("how", ["open", "report"])
def test_the_open_and_the_report_answer_the_message(how):
    assert _answer(f"/runs/{{run_id}}/messages/{{message_id}}/{how}", "post", "200") == _ref_in(MESSAGES)


def test_the_traces_depth_and_ratio_are_numbers_and_its_longest_stay_whole_seconds_or_null():
    person = TRACE_PERSON_SCHEMA["properties"]
    assert person["compromise_depth"]["type"] == person["penetration_ratio"]["type"] == "number"
    assert {"compromise_depth", "penetration_ratio"} <= set(TRACE_PERSON_SCHEMA["required"])
    assert sorted(s["type"] for s in person["longest_stay_s"]["anyOf"]) == ["integer", "null"]


def test_a_draft_says_whether_a_fallback_served_it_and_its_preview_may_be_null():
    row = _named(_ref_in(RUN_SCHEMA["properties"]["drafts"]))
    assert row["properties"]["rescued"]["type"] == "boolean" and "rescued" in row["required"]
    kinds = sorted(s.get("type", "object") for s in row["properties"]["preview"]["anyOf"])
    assert kinds == ["null", "object"]
    preview = _named(_ref_in(row["properties"]["preview"]))
    assert preview["properties"]["body"]["$ref"].endswith("/MessageBodyOut")
