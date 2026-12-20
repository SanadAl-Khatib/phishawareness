"""Phase 9c, C2 - the scoring model (PLAN_PHASE9C_BUILD.md section 8; GATE1_PHASE9C.md decision 30 (1);
N3125, SR-05): `GET /api/v1/tenants/{tid}/scoring/model` serves today's constants, read live from
constants.py, each by its name there; the organisation's mode and alpha as its scores use them
(service.resolve_scoring_settings), read by their two columns alone - never the organisation's row, whose
load decrypts its six secrets; and Saad's learned values from the frozen scoring/learned.py. Any role of the
organisation (wider than Settings' managers-only read of the mode and alpha - N3125); another
organisation's path 403, an unknown one 404, no session 401.

The served constants are held to constants.py's SOURCE, read here as text (its top-level assignments,
evaluated as literals) - not to the module the route reads, so a copy made at import or a value set anywhere
else would show: every number and every table of numbers by its name, BANDS as each band's lower bound (the
rule band_for reads), nothing else. The learned values' test against docs/Evaluation.md's table is Doc6's
(BD-15), not this file's.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.config import settings
from app.db import models as m
from app.main import app
from app.scoring import constants as C
from app.scoring import learned
from app.tests import test_scoring_secret_it_cannot_read as f1
from app.tests.accounts import headers_for

CONSTANTS_PY = Path(__file__).resolve().parents[1] / "scoring" / "constants.py"
# constants.py's numbers and tables of numbers, by hand (at cd6ee35; IGNORED_AFTER_DAYS since Phase 9c's D1):
# the names the model serves
NAMES = {"CD_POINTS", "DWELL_THRESHOLD_SECONDS", "CHATBOT_TURN_CAP", "CD_CAP",
         "REPORTED_AFTER_CLICK_MULTIPLIER", "PROTECTIVE_CREDIT_R", "TIER_SEVERITY", "TIER_SUSCEPTIBILITY",
         "DECAY_HALF_LIFE_DAYS", "IGNORED_AFTER_DAYS", "CAMPAIGN_RISK_CAP", "EVIDENCE_FLOOR", "BANDS",
         "ROLE_SENSITIVITY", "DEFAULT_ROLE_SENSITIVITY"}


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


def _organisation(name="Acme", **scoring) -> str:
    with base.SessionLocal() as s:
        tenant = m.Tenant(name=name, **scoring)
        s.add(tenant)
        s.commit()
        return tenant.id


def _model(client, tid, auth):
    r = client.get(f"/api/v1/tenants/{tid}/scoring/model", headers=auth)
    assert r.status_code == 200, r.text
    return r.json()


def _from_the_source() -> dict:
    """constants.py's top-level constants as its text writes them, served as the model serves them."""
    out = {}
    for node in ast.parse(CONSTANTS_PY.read_text(encoding="utf-8")).body:
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name) and node.targets[0].id.isupper()):
            continue
        try:
            value = ast.literal_eval(node.value)
        except ValueError:                     # frozenset({...}): words, not numbers
            continue
        name = node.targets[0].id
        if name == "BANDS":
            out[name] = {label: low for low, _high, label in value}
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            out[name] = value
        elif isinstance(value, dict) and all(isinstance(v, (int, float)) for v in value.values()):
            out[name] = {str(k): v for k, v in value.items()}
    return out


def test_the_constants_served_are_constants_pys_own(client):
    tid = _organisation()
    served = _model(client, tid, headers_for(client, tid, "operator"))["constants"]
    assert served == _from_the_source()
    assert set(served) == NAMES
    # by hand: the half-life of 180 days since Phase 9b - never GATE1_PHASE9B.md section 7's stale 90
    assert served["DECAY_HALF_LIFE_DAYS"] == 180
    assert served["CD_POINTS"] == {"opened": 2, "clicked": 15, "dwell_over_threshold": 5, "field_focus": 5,
                                   "typed_no_submit": 10, "submitted": 30, "download": 15, "chatbot_turn": 8,
                                   "chatbot_disclosure": 15}
    assert (served["TIER_SEVERITY"], served["TIER_SUSCEPTIBILITY"]) == ({"1": 1.0, "2": 1.3, "3": 1.6},
                                                                        {"1": 1.4, "2": 1.2, "3": 1.0})
    assert served["BANDS"] == {"Low": 0, "Moderate": 25, "High": 50, "Critical": 75}
    assert (served["REPORTED_AFTER_CLICK_MULTIPLIER"], served["PROTECTIVE_CREDIT_R"],
            served["EVIDENCE_FLOOR"]) == (0.4, -10.0, 1.0)
    assert served["IGNORED_AFTER_DAYS"] == 7          # (d)'s wait (decision 25 (1))


def test_the_constants_are_read_at_each_request(client, monkeypatch):
    tid = _organisation()
    auth = headers_for(client, tid, "operator")
    monkeypatch.setattr(C, "DECAY_HALF_LIFE_DAYS", 365)
    monkeypatch.setitem(C.CD_POINTS, "clicked", 16)
    served = _model(client, tid, auth)["constants"]
    assert (served["DECAY_HALF_LIFE_DAYS"], served["CD_POINTS"]["clicked"]) == (365, 16)


def test_the_organisations_mode_and_alpha_as_its_scores_use_them(client, monkeypatch):
    monkeypatch.setattr(settings, "HRS_AGGREGATION", "average")
    monkeypatch.setattr(settings, "HRS_BLEND_ALPHA", 0.5)
    own = _organisation(hrs_aggregation="blend", hrs_blend_alpha=0.3)
    inherits = _organisation("Inherits")
    assert {k: v for k, v in _model(client, own, headers_for(client, own, "dept_viewer")).items()
            if k in ("mode", "alpha")} == {"mode": "blend", "alpha": 0.3}
    assert {k: v for k, v in _model(client, inherits, headers_for(client, inherits, "dept_viewer")).items()
            if k in ("mode", "alpha")} == {"mode": "average", "alpha": 0.5}


def test_its_two_columns_alone_are_read_so_unreadable_secrets_change_nothing(client, monkeypatch):
    """F1's organisation whose six secret columns were saved under another key: its row cannot load
    (_saved_under_another_key checks it), and the model is served all the same."""
    monkeypatch.setattr(settings, "HRS_AGGREGATION", "average")
    tid = _organisation("Unreadable", hrs_aggregation="blend", hrs_blend_alpha=0.2)
    auth = headers_for(client, tid, "operator")
    f1._saved_under_another_key(tid)
    got = _model(client, tid, auth)
    assert (got["mode"], got["alpha"]) == ("blend", 0.2)


def test_saads_learned_values_as_the_frozen_module_holds_them(client):
    tid = _organisation()
    got = _model(client, tid, headers_for(client, tid, "operator"))["learned"]
    assert (got["source"], got["date"], got["units"], got["caveats"]) == (
        learned.SOURCE, "2026-11-28", learned.UNITS, list(learned.CAVEATS))
    assert set(got["values"]) == {"engages", "gives_secret", "searched"}
    # by hand, from his result files (GATE1_PHASE9B.md section 7's table): a few of each column
    engages, secret, searched = (got["values"][k] for k in ("engages", "gives_secret", "searched"))
    assert (engages["clicked"], engages["opened"], engages["reported_after_engaging_points"],
            engages["tier_severity"], engages["peak_share"]) == (15.0, 3.4, -13.2, {"1": 1.0, "2": 1.37,
                                                                                    "3": 1.48}, -0.48)
    assert (secret["submitted"], secret["chatbot_disclosure"], secret["reported_without_engaging"]) == (
        30.0, -7.6, -48.0)
    assert (searched["half_life_days"], searched["reported_after_engaging"], searched["tier_severity"],
            searched["peak_share"]) == (2000, 0.7, {"1": 1.4, "2": 1.3, "3": 1.0}, 0)
    # his regression learns no half-life: its features' is fixed, never today's
    assert engages["feature_half_life_days"] == secret["feature_half_life_days"] == 730
    assert "half_life_days" not in engages and "half_life_days" not in secret


def test_the_learned_module_cannot_be_changed_at_run_time():
    with pytest.raises(TypeError):
        learned.VALUES["engages"]["clicked"] = 16          # type: ignore[index]
    with pytest.raises(TypeError):
        learned.VALUES["engages"]["tier_severity"][2] = 1.4   # type: ignore[index]
    with pytest.raises(TypeError):
        learned.VALUES["more"] = {}                        # type: ignore[index]
    assert isinstance(learned.CAVEATS, tuple)


# --- who may read it -------------------------------------------------------------------------------------
@pytest.mark.parametrize("role", ["org_admin", "operator", "dept_viewer"])
def test_any_role_of_the_organisation_and_the_super_admin(client, role):
    tid = _organisation()
    _model(client, tid, headers_for(client, tid, role))
    _model(client, tid, headers_for(client, None, "super_admin"))


def test_another_organisations_an_unknown_one_and_no_session(client):
    tid, other = _organisation(), _organisation("Other")
    assert client.get(f"/api/v1/tenants/{other}/scoring/model",
                      headers=headers_for(client, tid, "dept_viewer")).status_code == 403
    unknown = client.get("/api/v1/tenants/00000000-0000-0000-0000-000000000000/scoring/model",
                         headers=headers_for(client, None, "super_admin"))
    assert (unknown.status_code, unknown.json()) == (404, {"detail": "tenant not found"})
    r = TestClient(app).get(f"/api/v1/tenants/{tid}/scoring/model")     # a browser with no session
    assert (r.status_code, r.json()["code"]) == (401, "signed_out")
