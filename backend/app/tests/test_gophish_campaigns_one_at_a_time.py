"""GoPhish is asked for its short list, and for one campaign after the other (the check of the review's fixes,
py-1; design call N3861). All of them in one answer are about 700 bytes a person and campaign: above the 50 MB
an answer may have from 36 campaigns of 2,000 people on, and then the status, the list and Sync now failed for
good. The answers here are GoPhish 0.12.1's (gophish_date_cases.Org)."""
from __future__ import annotations

import io
import json
from urllib.error import HTTPError, URLError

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


def _refused(status: int) -> HTTPError:
    return HTTPError("https://gp.dates.test", status, "Refused", None, io.BytesIO(b"{}"))


@pytest.mark.parametrize("away, why", [
    (TimeoutError(), gophish_sync.NOT_IN_TIME), (ConnectionResetError(), gophish_sync.BROKE_OFF),
    (URLError("refused"), "cannot reach GoPhish (refused)"),
    *((_refused(status), f"GoPhish API error {status}: Refused")
      for status in (401, 403, 429, 502, 503, 504))],
    ids=lambda what: str(getattr(what, "code", type(what).__name__)))
def test_a_sync_stops_where_gophish_is_away_and_says_what_it_has(away, why):
    """The second campaign's question finds GoPhish away, too slow, or refusing every question: the first is
    synced, the answer and the trail say it, and the next try goes on as any sync."""
    org = Org(*(listed(n, events=FAILED) for n in (1, 2, 3)))
    org.fails = {"2": away}
    said = org.ask("POST", f"{GP}/sync", status=502)["detail"]
    assert said == (f"GoPhish: {why}. 1 campaign(s) were synced before that. Press Sync now again for the "
                    "rest.")
    assert (_numbers(org), _trail(org)) == (["1"], [{"campaigns": 1, "events": 4, "stopped": True}])
    assert org.asked[-1] == "/campaigns/2/results"
    org.fails = {}
    assert org.sync()["events_ingested"] == 8


TOO_LARGE = "GoPhish's answer cannot be taken: the answer is larger than 0 MB"


@pytest.mark.parametrize("why", [TOO_LARGE, "GoPhish API error 500: Refused",
                                 "GoPhish API error 400: Refused"])
def test_a_campaign_that_fails_for_itself_alone_is_passed_over(monkeypatch, caplog, why):
    """Each sync stopped at it, and no later campaign ever came in, however often Sync now was pressed
    (people-8 of the check of batch K; N3966)."""
    org = Org(*(listed(n, events=FAILED * (40 if n == 2 and why == TOO_LARGE else 1)) for n in (1, 2, 3)))
    if why == TOO_LARGE:
        monkeypatch.setattr(outbound, "ANSWER_BYTES", 8000)
    else:
        org.fails = {"2": _refused(int(why.split()[3].rstrip(":")))}
    for _ in range(2):
        if why != TOO_LARGE:
            org.fails["2"] = _refused(org.fails["2"].code)          # its body is read once
        out = org.sync()
        assert (out["campaigns_synced"], out["campaigns_not_synced"], _numbers(org)) == (2, 1, ["1", "3"])
        assert [d for d in out["details"] if "not_synced" in d] == [
            {"gophish_id": "2", "name": "GoPhish 2", "not_synced": why}]
    assert [r.getMessage() for r in caplog.records if "passed over" in r.getMessage()] == [
        f"gophish sync: campaign 2 passed over in tenant {org.tid}: {why}"] * 2


def test_a_sync_without_a_place_in_the_middle_says_one_full_stop(monkeypatch):
    """calls-4: the reason is a whole sentence with its own full stop."""
    org = Org(listed(1, events=FAILED), listed(2, events=FAILED))
    org.fails = {"2": outbound.TooManyCalls(outbound.AT_ONCE.format(n=10))}
    said = org.ask("POST", f"{GP}/sync", status=502)["detail"]
    assert said == ("GoPhish: 10 other requests of your organisation are still waiting for an answer from "
                    "GoPhish or the directory. Try again in a minute. 1 campaign(s) were synced before that. "
                    "Press Sync now again for the rest.")


def test_the_short_list_may_take_as_long_as_a_whole_answer(monkeypatch):
    """GoPhish 0.12.1 counts its people for each campaign of the list anew, without an index: 27.5 s for 40
    campaigns of 11,000 people, all of it before the first byte (people-4 of the check of batch K; N3965). Any
    other question is answered at once, or not at all."""
    org = Org(listed(1, events=FAILED))
    waits, real = [], gophish_sync.ask
    monkeypatch.setattr(gophish_sync, "ask", lambda req, timeout, verify: waits.append(
        (req.full_url.rsplit("/", 1)[1], timeout)) or real(req, timeout, verify))
    org.sync()
    org.ask("GET", f"{GP}/status")
    org.ask("GET", f"{GP}/campaigns")
    assert waits == [("summary", outbound.ANSWER_S), ("results", 20)] + [("summary", outbound.ANSWER_S)] * 2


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
