"""Phase 9c, S3 (PLAN_PHASE9C_BUILD.md section 3; GATE1_PHASE9C.md section 6 (a) and (c), decision 33; TR-24):
9b's shapes, pinned - so that going back to 9b keeps the database.

9b reads every row 9c leaves behind. An Enum(native_enum=False) column is a VARCHAR with no check, and a value
its enum does not name fails the row's read (LookupError): so every such column of 9b keeps its value set as
it was at 67151f3 - written out here by hand, never read from the code it pins. interaction_events.event_type
alone may gain one value, "sent" ((d), D1 - 9b's reads leave a kind they do not know out:
models.known_event_kinds): its ten values stay, and nothing else may come. An Enum column added to a 9b table
later is a shape 9b cannot read either. The stored reasons stay a JSON list of strings - what 9b's console
accepts (frontend/src/api.js personsCampaignShaped: `Array.isArray(c.reasons) && c.reasons.every(aText)`).
"""
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Enum, text

import app.db.base as base
from app.db.base import Base
from app.main import app
from app.tests.accounts import headers_for, seed_headers

# the tables of 9b as at 67151f3
TABLES_9B = {
    "tenants", "company_profiles", "company_events", "employees", "campaigns", "campaign_targets",
    "beacon_pending", "interaction_events", "campaign_scores", "employee_scores", "campaign_alerts_seen",
    "users", "account_links", "setup_codes", "auth_sessions", "service_tokens", "user_totp", "recovery_codes",
    "devices",
    "sign_in_events", "session_networks", "sign_in_countries", "sign_in_allowances", "network_countries",
    "country_lookup_days", "audit_log",
}
VECTORS = {"link_only", "credential_harvest", "attachment_download", "chatbot", "mixed"}
APPS = {"console", "portal_admin"}
# every Enum column of 9b but the events' kind, and its value set as at 67151f3 (models.py)
PINNED = {
    ("employees", "seniority_level"): {"Staff", "Manager", "Director", "Exec"},
    ("campaigns", "attack_vector"): VECTORS,
    ("campaigns", "status"): {"draft", "scheduled", "running", "completed", "halted"},
    ("campaign_targets", "assigned_vector"): VECTORS,
    ("users", "role"): {"super_admin", "org_admin", "operator", "dept_viewer"},
    ("users", "status"): {"invited", "active", "disabled"},
    ("account_links", "purpose"): {"setup", "invite", "reset"},
    ("setup_codes", "purpose"): {"first_run", "recovery"},
    ("auth_sessions", "app"): APPS,
    ("auth_sessions", "stage"): {"pending", "enrol", "active"},
    ("devices", "app"): APPS,
    ("sign_in_events", "app"): APPS,
    ("sign_in_events", "kind"): {
        "new_device", "new_network", "copied_device", "tries_used_up", "code_lock", "different_browser",
        "network_code_failed", "wasnt_me", "device_forgotten", "unfinished", "bad_code", "network_paused",
        "wrong_password", "heavy_guessing", "wasnt_me_mail_failed", "outside_country", "blocked_country"},
    ("sign_in_countries", "mode"): {"off", "alert", "block"},
    ("sign_in_allowances", "scope"): {"listed", "any"},
}
EVENT_TYPE = ("interaction_events", "event_type")
EVENT_KINDS_9B = {"opened", "clicked", "dwell", "field_focus", "typed_no_submit", "submitted", "download",
                  "chatbot_turn", "chatbot_disclosure", "reported"}


def _enum_columns() -> dict:
    """(table, column) -> its Enum type, for every Enum column of today's models."""
    return {(table.name, column.name): column.type for table in Base.metadata.sorted_tables
            for column in table.columns if isinstance(column.type, Enum)}


def read_by_9b(kinds: set) -> bool:
    """The events' kinds 9b reads: its ten, every one - and at most "sent" besides (TR-24)."""
    return EVENT_KINDS_9B <= kinds and kinds - EVENT_KINDS_9B <= {"sent"}


def test_the_list_of_9bs_tables_is_whole():
    assert TABLES_9B <= set(Base.metadata.tables)
    assert {table for table, _ in PINNED} | {EVENT_TYPE[0]} <= TABLES_9B


def test_every_enum_column_of_9b_keeps_its_value_set():
    found = {key: set(kind.enums) for key, kind in _enum_columns().items()
             if key[0] in TABLES_9B and key != EVENT_TYPE}
    assert found == PINNED


def test_each_stays_a_string_with_no_check():
    for key, kind in _enum_columns().items():
        if key[0] in TABLES_9B:
            assert (kind.native_enum, kind.create_constraint) == (False, False), key


def test_the_events_kinds_are_9bs_ten_and_at_most_sent():
    """It passes today, and with "sent" added (D1): the rule is checked on both - and refuses another kind, or
    one of the ten gone."""
    assert read_by_9b(set(_enum_columns()[EVENT_TYPE].enums))
    assert read_by_9b(EVENT_KINDS_9B | {"sent"})
    assert not read_by_9b(EVENT_KINDS_9B | {"viewed"})
    assert not read_by_9b(EVENT_KINDS_9B - {"reported"} | {"sent"})


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


def test_the_stored_reasons_stay_a_json_list_of_strings(client):
    """After a Recompute of a generated organisation: every stored campaign score's reasons are a JSON list of
    strings, and the drill-down serves them so - each campaign of each person 9b's drawer draws."""
    body = client.post("/api/v1/seed/synthetic", headers=seed_headers(),
                       json={"n_employees": 8, "n_campaigns": 3, "seed": 23}).json()
    tid = body["tenant_id"]
    auth = headers_for(client, tid, "org_admin")
    assert client.post(f"/api/v1/tenants/{tid}/recompute", headers=auth).status_code == 200
    with base.engine.connect() as c:
        stored = c.execute(text("SELECT reasons FROM campaign_scores WHERE tenant_id = :t"),
                           {"t": tid}).scalars()
        reasons = [value if isinstance(value, list) else json.loads(value) for value in stored]
    assert reasons and all(isinstance(r, list) and r and all(isinstance(w, str) for w in r) for r in reasons)
    people = client.get(f"/api/v1/tenants/{tid}/dashboard/employees", headers=auth).json()
    for person in people[:4]:
        shown = client.get(f"/api/v1/tenants/{tid}/dashboard/employees/{person['employee_id']}", headers=auth)
        assert shown.status_code == 200, shown.text
        for campaign in shown.json()["campaigns"]:
            words = campaign["reasons"]
            assert isinstance(words, list) and all(isinstance(w, str) for w in words)
