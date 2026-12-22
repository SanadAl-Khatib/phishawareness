"""Phase 9c, chat 72 - a local run's age counts from its SEND, not from the day it was made (the fourteenth
adversarial check's fig-1; the manager's N3660).

A run is made and sent in two dated steps. Its campaign's date - what the decay weight is counted from
(engine.py: w = 0.5 ** (age in days / 180)) - was the create's, so a run prepared the evening before was
scored as a day old seconds after its send: 74.9 High where the same run made at the send gave 75.2 Critical,
and ten days ahead 72.4. The send now dates the campaign at its own moment - the one its sent_at, its
messages and its "sent" events carry -, in the send's one transaction; sim_runs.created_at, which the pages
say as "Made", stays the create's.

By hand (scoring/constants.py): opened 2 + clicked 15 + the form sent 30 = CD 47; Tier 3 with a manager on
file: r 47 x 1.6 = 75.2 (the Susceptibility Index 47 x 1.0 = 47.0), the person's only campaign, so the HRS is
r x w: Critical from 75, High from 50, Moderate from 25. Two minutes after the send w is 0.999995.
One clock for every module on the way, moved by the test; every step through its own route.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.api import routes_dashboard, routes_explain, sim_landing, sim_runs
from app.config import settings
from app.db import models as m
from app.main import app
from app.scoring import service
from app.tests.local_runs import draft, make_run, organisation, person, runs_path, send, signed_in

T = datetime(2026, 12, 23, 10, 0, tzinfo=timezone.utc)      # the send
DAY, MINUTE = timedelta(days=1), timedelta(minutes=1)


class _Clock:
    now = T


@pytest.fixture
def clock(monkeypatch):
    """The run's, the link page's, the explanation's, the stored rows' and the scoring's "now" (Recompute's
    route takes no moment of its own). Sessions keep theirs."""
    c = _Clock()

    class _Now(datetime):
        @classmethod
        def now(cls, tz=None):
            return c.now

    for module in (sim_runs, sim_landing, routes_explain, m):
        monkeypatch.setattr(module, "_now", lambda: c.now)
    monkeypatch.setattr(service, "datetime", _Now)
    return c


@pytest.fixture
def client(fresh_db, clock, monkeypatch):
    monkeypatch.setattr(settings, "SIM_LANDING_BASE", "")      # the default: http://127.0.0.1:8000
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def acme(client):
    tid = organisation("Acme")
    with base.SessionLocal() as s:
        s.get(m.Tenant, tid).ingest_token = "acme-own-beacon-token-0123456789"
        s.commit()
    person(tid, "Mia Stone", email="mia.stone@acme.example", department="Sales")
    return tid


@pytest.fixture
def auth(client, acme):
    return signed_in(acme, "operator")[0]


def _report(tid, name):
    return person(tid, name, manager_email="mia.stone@acme.example")


def _made(client, tid, auth, who, **kw) -> str:
    """A Tier 3 run of one person made now, its draft approved: its id."""
    run = make_run(client, tid, auth, [who], tier=3, **kw)
    draft(run["id"])
    return run["id"]


def _get(client, tid, auth, path):
    r = client.get(f"/api/v1/tenants/{tid}{path}", headers=auth)
    assert r.status_code == 200, r.text
    return r.json()


def _sent(client, tid, run_id, auth):
    r = send(client, tid, run_id, auth)
    assert r.status_code == 200, r.text
    return r.json()


def _opens_clicks_and_sends_the_form(client, tid, auth, run_id):
    """The run's one person: their message opened in the demo inbox, its link followed, the form sent with
    nothing typed."""
    (msg,) = _get(client, tid, auth, f"/sim/runs/{run_id}/messages")
    assert client.post(runs_path(tid, f"/{run_id}/messages/{msg['id']}/open"), headers=auth,
                       json={}).status_code == 200
    browser = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000))
    assert "<title>Sign in</title>" in browser.get(msg["link"]).text
    assert "<title>This was a phishing simulation</title>" in browser.post(msg["link"]).text


def _campaign_date(run_id):
    with base.SessionLocal() as s:
        return s.get(m.Campaign, run_id).created_at


# --- the scores ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("ahead", [timedelta(hours=22), 10 * DAY], ids=["the evening before", "10 days"])
def test_a_run_prepared_ahead_scores_as_one_made_at_its_send(client, clock, acme, auth, ahead):
    """Ann's run is made `ahead` of the send, Bob's at it; both do the same. Two minutes after the send every
    figure of Ann's is Bob's - 75.2, Critical -: the run's explanation, their own with the campaign's age and
    weight, the score ahead (75.2 x 0.5 = 37.6 at +180 days) and what a Recompute stores."""
    ann, bob = _report(acme, "Ann Lee"), _report(acme, "Bob Ray")
    clock.now = T - ahead
    early = _made(client, acme, auth, ann)
    clock.now = T
    runs = {ann: early, bob: _made(client, acme, auth, bob)}
    for run_id in runs.values():
        _sent(client, acme, run_id, auth)
    clock.now = T + MINUTE
    for run_id in runs.values():
        _opens_clicks_and_sends_the_form(client, acme, auth, run_id)
    clock.now = T + 2 * MINUTE

    for who, run_id in runs.items():
        (of_run,) = _get(client, acme, auth, f"/sim/runs/{run_id}/explanation")["people"]
        assert (of_run["cd"], of_run["r"], of_run["hrs_before"], of_run["hrs_now"], of_run["band_now"],
                of_run["run_share"]) == (47, 75.2, 0.0, 75.2, "Critical", 75.2)
        own = _get(client, acme, auth, f"/dashboard/employees/{who}/explanation")
        (c,) = own["campaigns"]
        assert (own["hrs"], own["band"], own["si"]) == (75.2, "Critical", 47.0)
        assert c["age_days"] == pytest.approx(2 / 1440)               # two minutes, never a day
        assert c["w"] == pytest.approx(0.9999947, abs=1e-7)
        later = _get(client, acme, auth, f"/dashboard/employees/{who}/explanation?as_of_days=180")
        assert (later["hrs"], later["band"], later["campaigns"][0]["age_days"]) == (
            37.6, "Moderate", pytest.approx(180 + 2 / 1440))

    assert client.post(f"/api/v1/tenants/{acme}/recompute", headers=auth).status_code == 200
    for who in runs:
        stored = _get(client, acme, auth, f"/dashboard/employees/{who}")
        assert (stored["hrs"], stored["hrs_band"], stored["susceptibility_index"]) == (75.2, "Critical", 47.0)


def test_an_ignored_runs_seven_days_and_its_age_both_count_from_its_send(client, clock, acme, auth):
    """Made 10 days before its send, and nothing done with it: a second before 7 days from the send it does
    not count, at 7 days it does - a 0 of weight 0.5 ** (7 / 180) = 0.9734 in the Susceptibility Index's
    total -, 7 days old, never 17."""
    ann = _report(acme, "Ann Lee")
    clock.now = T - 10 * DAY
    run_id = _made(client, acme, auth, ann)
    clock.now = T
    _sent(client, acme, run_id, auth)

    def ignored(at):
        clock.now = at
        got = _get(client, acme, auth, f"/dashboard/employees/{ann}/explanation")
        assert got["campaigns"] == []
        (i,) = got["ignored"]
        assert (i["campaign_id"], datetime.fromisoformat(i["sent_at"])) == (run_id, T)
        return i["counts"], round(i["days_since_sent"], 3), round(i["age_days"], 3), round(i["w"], 4)

    assert ignored(T + 7 * DAY - timedelta(seconds=1)) == (False, 7.0, 7.0, 0.9734)
    assert ignored(T + 7 * DAY) == (True, 7.0, 7.0, 0.9734)


def test_the_trends_count_the_run_from_its_send(client, clock, acme, auth, monkeypatch):
    """The person's trend and the organisation's (Ann, and Mia at 0): the day before the send, between the
    create and it, nothing; an hour after it 75.2 x 0.5 ** (1/24 / 180) = 75.19; ten days after it 75.2 x
    0.5 ** (10 / 180) = 72.36."""
    ann = _report(acme, "Ann Lee")
    clock.now = T - 10 * DAY
    run_id = _made(client, acme, auth, ann)
    clock.now = T
    _sent(client, acme, run_id, auth)
    clock.now = T + MINUTE
    _opens_clicks_and_sends_the_form(client, acme, auth, run_id)
    monkeypatch.setattr(routes_dashboard, "_trend_dates",
                        lambda weeks, step_days: [T - DAY, T + timedelta(hours=1), T + 10 * DAY])
    own = _get(client, acme, auth, f"/dashboard/employees/{ann}/trend")["points"]
    assert [(p["hrs"], p["hrs_band"]) for p in own] == [(0.0, "Low"), (75.2, "Critical"), (72.4, "High")]
    whole = _get(client, acme, auth, "/dashboard/trend")["points"]
    assert [(p["mean_hrs"], p["high_or_critical"], p["n"]) for p in whole] == [(0.0, 0, 2), (37.6, 1, 2),
                                                                              (36.2, 1, 2)]


# --- the dates said -----------------------------------------------------------------------------------------
def test_made_stays_the_create_and_the_campaigns_date_is_the_sends(client, clock, acme, auth):
    """The run's page and the list of runs say when it was made: the create, before the send and after it. Its
    campaign's date is the send's own moment - its sent_at, its messages' and its "sent" event's - and an end
    leaves it."""
    ann = _report(acme, "Ann Lee")
    made = T - 10 * DAY
    clock.now = made
    run_id = _made(client, acme, auth, ann)
    assert _campaign_date(run_id) == made

    def said():
        rows = [_get(client, acme, auth, f"/sim/runs/{run_id}"), *_get(client, acme, auth, "/sim/runs")]
        return [tuple(r[k] and datetime.fromisoformat(r[k]) for k in ("created_at", "sent_at")) for r in rows]

    assert said() == [(made, None)] * 2
    clock.now = T
    _sent(client, acme, run_id, auth)
    assert said() == [(made, T)] * 2
    assert _campaign_date(run_id) == T
    with base.SessionLocal() as s:
        assert s.query(m.SimMessage.sent_at).filter_by(campaign_id=run_id).scalar() == T
        assert s.query(m.InteractionEvent.occurred_at).filter_by(campaign_id=run_id).scalar() == T
    clock.now = T + DAY
    assert client.post(runs_path(acme, f"/{run_id}/halt"), headers=auth).status_code == 200
    assert _campaign_date(run_id) == T
    assert said() == [(made, T)] * 2


def test_the_campaign_lists_take_a_sent_run_by_its_send(client, clock, acme, auth):
    """Manage's list and the Overview's, the newest first: a run made before another campaign and sent after
    it comes before it once it is sent."""
    clock.now = T - 10 * DAY
    run_id = _made(client, acme, auth, _report(acme, "Ann Lee"))
    with base.SessionLocal() as s:
        other = m.Campaign(tenant_id=acme, name="Autumn", tier=1, attack_vector=m.AttackVector.link_only,
                           status=m.CampaignStatus.completed, created_at=T - 5 * DAY)
        s.add(other)
        s.commit()
        other_id = other.id

    def listed():
        return ([(c["id"], datetime.fromisoformat(c["created_at"]))
                 for c in _get(client, acme, auth, "/manage/campaigns")],
                [(c["campaign_id"], datetime.fromisoformat(c["created_at"]))
                 for c in _get(client, acme, auth, "/dashboard/campaigns")])

    autumn = (other_id, T - 5 * DAY)
    assert listed() == ([autumn, (run_id, T - 10 * DAY)],) * 2
    clock.now = T
    _sent(client, acme, run_id, auth)
    assert listed() == ([(run_id, T), autumn],) * 2


def test_a_send_that_fails_leaves_the_date(client, clock, acme, auth, monkeypatch):
    """The date is written with the send, in its one transaction: a send that breaks at its last step leaves
    the run as it was - and a refused one too (test_local_run_sent.py's _state holds that for each
    refusal)."""
    clock.now = T - 10 * DAY
    run_id = _made(client, acme, auth, _report(acme, "Ann Lee"))
    clock.now = T

    def broken(*args, **kwargs):
        raise RuntimeError("the audit row cannot be written")

    with monkeypatch.context() as patch:
        patch.setattr(sim_runs, "_audit", broken)
        assert send(client, acme, run_id, auth).status_code == 500
    with base.SessionLocal() as s:
        campaign, run = s.get(m.Campaign, run_id), s.get(m.SimRun, run_id)
        assert (campaign.created_at, campaign.status, run.sent_at) == (T - 10 * DAY, m.CampaignStatus.draft,
                                                                       None)
    _sent(client, acme, run_id, auth)                    # and it is sent all the same, once it can be
    assert _campaign_date(run_id) == T
