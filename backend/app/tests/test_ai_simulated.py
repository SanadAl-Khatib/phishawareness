"""Phase 9c, K5 (PLAN_PHASE9C_BUILD.md 5.4's simulated provider; section 12's row "the simulated provider
offered"; decision 15): the simulated provider - offline, the same answer every time for a tier and vector,
passed through the same output gate, stored with provider "simulated" and shown everywhere with the label
"Simulated - not written by Claude". The tests and CI use it; it is offered (never silently used) when Claude
fails, refuses or is off.
"""
from __future__ import annotations

import ast
import copy
from pathlib import Path

import pytest

from app.ai import gate, schema, simulated
from app.db import models as m

KINDS = [(tier, vector) for tier in (1, 2, 3) for vector in ("credential_harvest", "link_only")]


def test_the_label_and_the_provider():
    assert simulated.LABEL == "Simulated - not written by Claude"
    assert simulated.PROVIDER == m.DraftProvider.simulated.value == "simulated"


@pytest.mark.parametrize("tier, vector", KINDS)
def test_the_same_answer_every_time(tier, vector):
    first = simulated.draft(tier, vector)
    first["paragraphs"].append("changed by a caller")
    first["subject"] = "changed"
    assert simulated.draft(tier, vector) == simulated.draft(tier, vector) != first
    raw = simulated.answer(tier, vector)
    raw["paragraphs"].append("changed by a caller")
    assert simulated.answer(tier, vector) == simulated.answer(tier, vector) != raw


@pytest.mark.parametrize("tier, vector", KINDS)
def test_each_answer_passes_the_gate_unchanged(tier, vector):
    raw = simulated.answer(tier, vector)
    assert set(raw) == set(schema.FIELDS)
    assert gate.check(copy.deepcopy(raw)) == raw
    assert simulated.draft(tier, vector) == raw


def test_the_answer_goes_through_the_same_gate(monkeypatch):
    fixed = copy.deepcopy(simulated.ANSWERS)
    fixed[(2, "link_only")]["subject"] = "See https://evil.example/now today"
    monkeypatch.setattr(simulated, "ANSWERS", fixed)
    assert simulated.draft(2, "link_only")["subject"] == "See today"
    fixed[(2, "link_only")]["subject"] = "https://evil.example/"
    with pytest.raises(gate.GateFailed):
        simulated.draft(2, "link_only")


def test_six_answers_each_its_own():
    assert len({simulated.answer(t, v)["subject"] for t, v in KINDS}) == 6


@pytest.mark.parametrize("tier, vector", KINDS)
def test_tier_three_is_from_your_manager_alone(tier, vector):
    assert (simulated.answer(tier, vector)["sender_role"] == "Your manager") == (tier == 3)


@pytest.mark.parametrize("tier, vector", KINDS)
def test_only_the_credential_harvest_answers_ask_to_sign_in(tier, vector):
    text = " ".join(simulated.answer(tier, vector)["paragraphs"]).lower()
    assert ("sign in" in text) == (vector == "credential_harvest")


@pytest.mark.parametrize("tier, vector", [(0, "link_only"), (4, "link_only"), (2, "chatbot"), (2, "mixed"),
                                          (2, "attachment_download"), (None, None)])
def test_a_tier_or_vector_with_no_answer_is_refused(tier, vector):
    with pytest.raises(ValueError):
        simulated.draft(tier, vector)


def test_it_calls_nothing():
    """Offline: the module imports nothing that could reach Claude or the network."""
    tree = ast.parse(Path(simulated.__file__).read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported |= {f"{node.module}.{alias.name}" for alias in node.names}
    assert imported <= {"__future__.annotations", "copy", "app.ai.gate", "app.db.models"}
