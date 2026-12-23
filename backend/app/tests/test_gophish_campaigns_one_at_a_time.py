"""GoPhish is asked for its short list, and for one campaign after the other (the check of the review's fixes,
py-1; design call N3861). All of them in one answer are about 700 bytes a person and campaign: above the 50 MB
an answer may have from 36 campaigns of 2,000 people on, and then the status, the list and Sync now failed for
good. The answers here are GoPhish 0.12.1's (gophish_date_cases.Org)."""
from __future__ import annotations

import json

import pytest

import app.db.base as base
from app.db import models as m
from app.integrations import gophish_sync, outbound
from app.tests.gophish_date_cases import FAILED, Org, listed

GP = "/manage/integration/gophish"


@pytest.fixture(autouse=True)
def _own_database(fresh_db):
    pass


def _numbers(org) -> list[str]:
    with base.SessionLocal() as s:
        return sorted(c.external_ref for c in s.query(m.Campaign).filter_by(tenant_id=org.tid))


def _trail(org) -> list[dict]:
    with base.SessionLocal() as s:
        return [r.detail for r in s.query(m.AuditLog).filter_by(tenant_id=org.tid, action="sync_gophish")
                .order_by(m.AuditLog.created_at)]


def test_campaigns_that_are_too_much_for_one_answer_together_are_synced(monkeypatch):
    org = Org(*(listed(n, events=FAILED) for n in range(1, 6)))
    whole = len(json.dumps(org.campaigns))
    monkeypatch.setattr(outbound, "ANSWER_BYTES", whole // 2)
    assert org.ask("GET", f"{GP}/status")["campaign_count"] == 5
    assert len(org.ask("GET", f"{GP}/campaigns")) == 5
    assert org.asked == ["/campaigns/summary"] * 2              # neither names a person, nor asks for one
    out = org.sync()
    assert (out["campaigns_synced"], out["events_ingested"]) == (5, 20)
    assert _numbers(org) == list("12345")
    assert _trail(org) == [{"campaigns": 5, "events": 20}]


def test_the_list_has_gophishs_own_numbers():
    """People, each counted once however often they opened: what GoPhish's own dashboard shows."""
    opened = ("Email Opened", FAILED[0][1])
    org = Org(listed(7, events=(*FAILED, opened, opened)))
    [row] = org.ask("GET", f"{GP}/campaigns")
    assert (row["id"], row["name"], row["linked"]) == (7, "GoPhish 7", False)
    assert row["stats"] == {"sent": 1, "opened": 1, "clicked": 1, "submitted": 1, "reported": 0}


def test_one_deleted_in_gophish_since_the_list_is_passed_over():
    org = Org(listed(1, events=FAILED), listed(2, events=FAILED), listed(3, events=FAILED))
    org.deleted = {"2"}
    assert org.sync()["campaigns_synced"] == 2
    assert _numbers(org) == ["1", "3"]


def test_a_sync_that_breaks_off_keeps_what_it_has_and_says_so(monkeypatch):
    """The second campaign's answer alone is too large: the first is synced, the answer and the trail say it,
    and the next try goes on as any sync."""
    large = listed(2, events=FAILED * 40)
    org = Org(listed(1, events=FAILED), large, listed(3, events=FAILED))
    monkeypatch.setattr(outbound, "ANSWER_BYTES", 8000)
    said = org.ask("POST", f"{GP}/sync", status=502)["detail"]
    assert said.startswith("GoPhish: GoPhish's answer cannot be taken: the answer is larger than")
    assert said.endswith("1 campaign(s) were synced before that. Press Sync now again for the rest.")
    assert (_numbers(org), _trail(org)) == (["1"], [{"campaigns": 1, "events": 4, "stopped": True}])
    monkeypatch.undo()
    org.campaigns[1] = listed(2, events=FAILED)
    assert org.sync()["events_ingested"] == 8


def test_one_that_breaks_off_at_the_first_says_only_why():
    org = Org(listed(1))
    org.deleted = {"1"}
    assert org.sync()["campaigns_synced"] == 0                  # none left: no error either
    org.campaigns = [{**listed(1), "id": "one"}]
    assert org.ask("POST", f"{GP}/sync", status=502)["detail"] == f"GoPhish: {gophish_sync.UNREADABLE}"
    assert [row for row in _trail(org) if "stopped" in row] == []


@pytest.mark.parametrize("answer", [[], {}, [{"id": 1}], {"campaigns": "none"}, {"campaigns": ["one"]},
                                    {"campaigns": [{"id": "../users/"}]}, {"campaigns": [{"id": None}]},
                                    "text", None],
                         ids=lambda answer: json.dumps(answer))
def test_an_answer_that_is_not_gophishs_short_list_says_so(monkeypatch, answer):
    org = Org(listed(1))
    monkeypatch.setattr(org, "_says", lambda _: Org._says(answer))
    status = org.ask("GET", f"{GP}/status")
    assert (status["reachable"], status["error"]) == (False, gophish_sync.UNREADABLE)
    for method, path in (("GET", "/campaigns"), ("POST", "/sync")):
        assert "could not be read" in org.ask(method, f"{GP}{path}", status=502)["detail"]


@pytest.mark.parametrize("none", [[], None])
def test_a_gophish_without_a_campaign_yet(none, monkeypatch):
    org = Org()
    monkeypatch.setattr(org, "_says", lambda _: Org._says({"total": 0, "campaigns": none}))
    status = org.ask("GET", f"{GP}/status")
    assert (status["reachable"], status["campaign_count"], status["error"]) == (True, 0, None)
    assert org.sync()["campaigns_synced"] == 0


def test_no_connection_and_no_lock_is_held_between_two_campaigns(one_connection_pool, monkeypatch):
    """One whose name cannot be stored too: it was passed over with the organisation's lock still held."""
    org = Org(listed(1), {**listed(2), "name": "a\x00b"}, listed(3))
    says, out = org._says, []

    def noted(answer):
        out.append(base.engine.pool.checkedout())
        return says(answer)
    monkeypatch.setattr(org, "_says", noted)
    assert org.sync()["campaigns_not_synced"] == 1
    assert out == [0, 0, 0, 0]
