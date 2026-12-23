"""Phase 9c, stage 5 - the final review's SEC-3 (D/c72_stage5_findings.md; PLAN_PHASE9C_BUILD.md section
12's row "only named fields leave"; N3334; SECURITY.md section 5): what an organisation typed - its
profile's name, industry and language, and the department, which a roster import fills - is cleaned before
it leaves for Anthropic: no email address, phone number or invisible character of any of them is in the
request.

The code cleaned all four; no test said so (only an event's texts were given an address), and each cleaning
could be taken out with every test green. One case for each text and each kind, asked of the request the
mock HTTP client really gets (drafting.write, the caps, the client): the text in its place, its own words
kept, and nothing of what was put in it anywhere in the request.
"""
from __future__ import annotations

import json

import pytest
from sqlalchemy import update

import app.db.base as base
from app.ai import prompt
from app.db import models as m
from app.tests import test_ai_draft_written as written
from app.tests.test_ai_draft_written import Mock, write

own_key, run = written.own_key, written.run             # the fixtures

ADDRESS, NUMBER, INVISIBLE = "z.quorvex@n.test", "+44 20 7946 0001", chr(0x200B)
PUT_IN = {                                              # (what the text becomes, what may not leave of it)
    "an email address": (lambda plain: f"{plain} {ADDRESS}", [ADDRESS, "quorvex", "@", "n.test"]),
    "a phone number": (lambda plain: f"{plain} {NUMBER}", [NUMBER, NUMBER.replace(" ", ""), "7946", "0001"]),
    "a zero-width character": (lambda plain: plain[:1] + INVISIBLE + plain[1:], [INVISIBLE, "200b"]),
}


def _profile(tid, **values):
    return update(m.CompanyProfile).where(m.CompanyProfile.tenant_id == tid).values(**values)


TEXTS = {                              # (its own words, the row it is typed in, where the request holds it)
    "the organisation's name": ("Northwind Trading", lambda run, typed: _profile(run["tid"], org_name=typed),
                                lambda data: data["organisation"]["name"]),
    "its industry": ("Logistics", lambda run, typed: _profile(run["tid"], industry=typed),
                     lambda data: data["organisation"]["industry"]),
    "its language": ("en", lambda run, typed: _profile(run["tid"], locale=typed),
                     lambda data: data["organisation"]["language"]),
    "a department run's department": (
        "Finance", lambda run, typed: update(m.SimRun).where(m.SimRun.campaign_id == run["run"])
        .values(department=typed), lambda data: data["department"]),
    "the department its people share": (
        "Finance", lambda run, typed: update(m.Employee).where(m.Employee.tenant_id == run["tid"])
        .values(department=typed), lambda data: data["department"]),
}


def _texts(value) -> list[str]:
    """Every text of a JSON value, its keys too."""
    if isinstance(value, dict):
        return [t for item in value.items() for t in _texts(item)]
    if isinstance(value, (list, tuple)):
        return [t for item in value for t in _texts(item)]
    return [value] if isinstance(value, str) else []


@pytest.mark.parametrize("put", PUT_IN)
@pytest.mark.parametrize("text", TEXTS)
def test_what_an_organisation_typed_leaves_with_no_contact_nor_invisible_character(run, text, put):
    (plain, typed_in, held), (typed, never) = TEXTS[text], PUT_IN[put]
    with base.SessionLocal() as s:
        assert s.execute(typed_in(run, typed(plain))).rowcount >= 1
        s.commit()
    mock = Mock()
    write(run, mock)
    (request,) = mock.requests
    body = json.loads(request.content)
    (asked,) = body["messages"]
    data = json.loads(asked["content"].removeprefix(prompt.OPEN).removesuffix(prompt.CLOSE))
    assert held(data) == plain                                       # its own words, and they alone
    sent = "\n".join([request.content.decode("utf-8"), *_texts(body), *_texts(data)]).lower()
    assert [piece for piece in never if piece.lower() in sent] == []
