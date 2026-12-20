"""Phase 9c, D1 - C1's property test with sends (PLAN_PHASE9C_BUILD.md section 9 D1: "the explanation's
property test still equal to the stored figures"; section 12's rows "The explanation equals the engine" and
"(d)").

The generator's data writes no send, so this adds them: every target of every campaign is sent it at the
campaign's date (a GoPhish "Email Sent" or a local run's send), two people who ignored an older campaign are
sent it again two days before as_of (it waits from its last send - N3271), two new people are sent one
campaign and do nothing with it, and three have no campaign at all; floors as C1's test sets them. as_of is
three days after the newest campaign: its sends still wait, every older one's count. After a Recompute at
as_of, the explanation at the same as_of equals the stored figures for every person (C1's own checks - its
_person_holds holds the Susceptibility Index to its own total, the ignored campaigns' weights in it), and its
ignored campaigns are exactly those whose only events for the person are sends: none stored, none in the
HRS's sums, each counting once 7 days have passed since its last send, its weight its campaign's age's, and
the summary saying how many count. On the trend's path each point's explanation gives the service's score.
"""
from collections import Counter, defaultdict
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

import app.db.base as base
from app.db import models as m
from app.main import app
from app.scoring.persist import persist_scores
from app.scoring.service import load_tenant_inputs, resolve_scoring_settings, score_tenant_from_db
from app.tests.accounts import seed_headers
from app.tests.test_explanation_equals_the_stored_scores import _campaign_holds, _floors, _person_holds

WAIT = timedelta(days=7)                                    # IGNORED_AFTER_DAYS, by hand


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


def _sent_to_every_target(s, tid) -> None:
    """A "sent" for every target, at its campaign's date - before any event of the generator's (1 minute or
    more after it)."""
    rows = s.execute(select(m.CampaignTarget.campaign_id, m.CampaignTarget.employee_id, m.Campaign.created_at)
                     .join(m.Campaign, m.Campaign.id == m.CampaignTarget.campaign_id)
                     .where(m.CampaignTarget.tenant_id == tid)).all()
    s.add_all(m.InteractionEvent(tenant_id=tid, campaign_id=cid, employee_id=eid, event_type=m.EventType.sent,
                                 occurred_at=at, event_metadata={"source": "gophish"})
              for cid, eid, at in rows)


def _kinds(s, tid) -> dict:
    """{(person, campaign): (the kinds of their events there, their last send's time)}."""
    e = m.InteractionEvent
    kinds, last = defaultdict(set), {}
    for eid, cid, kind, at in s.execute(select(e.employee_id, e.campaign_id, e.event_type, e.occurred_at)
                                        .where(e.tenant_id == tid)):
        kinds[(eid, cid)].add(kind.value)
        if kind is m.EventType.sent:
            last[(eid, cid)] = max(at, last.get((eid, cid), at))
    return {key: (kinds[key], last.get(key)) for key in kinds}


@pytest.mark.parametrize("seed, people, campaigns, mode, alpha", [
    (23, 60, 10, None, None),           # the server's default: the blend, alpha 0.5
    (6, 50, 12, "average", None),
    (77, 50, 8, "peak", None),
    (11, 50, 15, "blend", 0.3),
])
def test_with_sends_the_explanation_equals_the_stored_scores(client, seed, people, campaigns, mode, alpha):
    tid = client.post("/api/v1/seed/synthetic", headers=seed_headers(),
                      json={"n_employees": people, "n_campaigns": campaigns, "seed": seed}
                      ).json()["tenant_id"]
    with base.SessionLocal() as s:
        s.execute(update(m.Tenant).where(m.Tenant.id == tid)
                  .values(hrs_aggregation=mode, hrs_blend_alpha=alpha))
        _sent_to_every_target(s, tid)
        as_of = s.execute(select(func.max(m.Campaign.created_at)).where(m.Campaign.tenant_id == tid)).scalar()
        as_of += timedelta(days=3)
        oldest = s.execute(select(m.Campaign).where(m.Campaign.tenant_id == tid)
                           .order_by(m.Campaign.created_at)).scalars().first()
        s.flush()
        # two people who ignored the oldest campaign are sent it again two days before as_of
        ignored_oldest = sorted(eid for (eid, cid), (kinds, _) in _kinds(s, tid).items()
                                if cid == oldest.id and kinds == {"sent"})
        for eid in ignored_oldest[:2]:
            s.add(m.InteractionEvent(tenant_id=tid, campaign_id=oldest.id, employee_id=eid,
                                     event_type=m.EventType.sent, occurred_at=as_of - timedelta(days=2)))
        for n in range(5):          # three people with no campaign, two sent the oldest and doing nothing
            new = m.Employee(tenant_id=tid, full_name=f"New {n}", email=f"new{n}@northwind.example",
                             department="HR", job_title="HR Associate", seniority_level="Staff")
            s.add(new)
            s.flush()
            if n >= 3:
                s.add(m.InteractionEvent(tenant_id=tid, campaign_id=oldest.id, employee_id=new.id,
                                         event_type=m.EventType.sent, occurred_at=oldest.created_at))
        s.commit()
        floors = _floors(score_tenant_from_db(s, tid, as_of=as_of)[0])
        for e in s.query(m.Employee).filter_by(tenant_id=tid, active=True):
            e.risk_floor = floors[e.id]
        s.commit()
    with base.SessionLocal() as s:          # the Recompute, at as_of (routes.recompute's two calls)
        read_at = m._now()
        employee_scores, campaign_scores = score_tenant_from_db(s, tid, as_of=as_of)
        assert persist_scores(s, tid, employee_scores, campaign_scores, read_at=read_at) is None

    with base.SessionLocal() as s:
        rows = {r.employee_id: r for r in s.query(m.EmployeeScoreRow).filter_by(tenant_id=tid)}
        stored = defaultdict(dict)
        for r in s.query(m.CampaignScoreRow).filter_by(tenant_id=tid):
            stored[r.employee_id][r.campaign_id] = r
        people_by_id = {e.id: e for e in s.query(m.Employee).filter_by(tenant_id=tid)}
        camps = {c.id: c for c in s.query(m.Campaign).filter_by(tenant_id=tid)}
        targets = {(t.campaign_id, t.employee_id): t
                   for t in s.query(m.CampaignTarget).filter_by(tenant_id=tid)}
        kinds = _kinds(s, tid)
        inputs = load_tenant_inputs(s, tid)
        used_mode, used_alpha = resolve_scoring_settings(s.get(m.Tenant, tid))
        seen = Counter()
        assert set(rows) == {eid for eid, e in people_by_id.items() if e.active}
        for eid, row in rows.items():
            person = people_by_id[eid]
            ex = inputs.explain(eid, as_of=as_of)
            assert {c.campaign_id for c in ex.campaigns} == set(stored[eid])
            for c in ex.campaigns:
                _campaign_holds(c, as_of, camps[c.campaign_id], person, targets.get((c.campaign_id, eid)),
                                stored[eid][c.campaign_id])
            _person_holds(ex, row, person.risk_floor, person.seniority_level.value, used_mode, used_alpha)
            # the ignored: exactly the campaigns whose only events of theirs are sends - none stored
            mine = {cid: value for (who, cid), value in kinds.items() if who == eid}
            only_sends = {cid for cid, (k, _) in mine.items() if k == {"sent"}}
            assert {i.campaign_id for i in ex.ignored} == only_sends
            assert not {i.campaign_id for i in ex.ignored} & set(stored[eid])
            for i in ex.ignored:
                camp = camps[i.campaign_id]
                assert (i.campaign_date, i.sent_at) == (camp.created_at, mine[i.campaign_id][1])
                assert i.days_since_sent == max((as_of - i.sent_at).total_seconds() / 86400, 0.0)
                assert i.counts == (as_of - i.sent_at >= WAIT)
                age = max((as_of - camp.created_at).total_seconds() / 86400, 0.0)
                assert i.age_days == pytest.approx(age, abs=1e-6)
                assert i.w == pytest.approx(0.5 ** (i.age_days / 180), rel=1e-9)
                seen["counted" if i.counts else "waiting"] += 1
                seen["sent again, waiting"] += (not i.counts and i.sent_at == as_of - timedelta(days=2))
            counted = sum(i.counts for i in ex.ignored)
            assert (f"{counted} ignored" in row.summary) if counted else ("ignored" not in row.summary)
            seen["ignored only"] += bool(counted) and not ex.campaigns
            seen["scored and ignored"] += bool(counted) and bool(ex.campaigns)
            seen["the SI's own total larger"] += ex.sum_w_si > ex.sum_w
    for key in ("counted", "waiting", "sent again, waiting", "ignored only", "scored and ignored",
                "the SI's own total larger"):
        assert seen[key], (key, dict(seen))


def test_on_the_trends_path_with_sends_each_point_explains_the_score_of_its_events(client):
    """The trend's points (as of each date, the events by then): every person's explanation gives the figures
    the service's score() gives them, the ignored that count included - a send after the date is none, a
    send of the last week waits."""
    tid = client.post("/api/v1/seed/synthetic", headers=seed_headers(),
                      json={"n_employees": 40, "n_campaigns": 10, "seed": 31}).json()["tenant_id"]
    with base.SessionLocal() as s:
        _sent_to_every_target(s, tid)
        newest = s.execute(select(func.max(m.Campaign.created_at))
                           .where(m.Campaign.tenant_id == tid)).scalar()
        for i, e in enumerate(s.query(m.Employee).filter_by(tenant_id=tid).order_by(m.Employee.id)):
            e.risk_floor = (None, 35.0, 20.0)[i % 3]
        s.commit()
        inputs = load_tenant_inputs(s, tid)
        counted, waiting = set(), 0
        for days in range(-160, 10, 3):
            point = newest + timedelta(days=days)
            scores, _ = inputs.score(point, until=point)
            for eid, es in scores.items():
                ex = inputs.explain(eid, as_of=point, until=point)
                assert (ex.hrs, ex.band, ex.si, ex.org_risk, len(ex.campaigns),
                        sum(i.counts for i in ex.ignored)) == (es.hrs, es.hrs_band, es.susceptibility_index,
                                                               es.org_risk, es.campaigns_scored,
                                                               es.campaigns_ignored), (days, eid)
                assert all(i.sent_at <= point for i in ex.ignored)
                counted.add(es.campaigns_ignored)
                waiting += sum(not i.counts for i in ex.ignored)
        assert len(counted) > 3 and waiting       # the points saw different numbers of ignored, and waits
