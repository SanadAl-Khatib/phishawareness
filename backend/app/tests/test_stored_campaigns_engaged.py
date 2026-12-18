"""Phase 9b's fix pass (the manager's N2926 - its F2): how many of a person's scored campaigns they ENGAGED
with - a click or deeper (engine.CampaignScore.engaged, the test that decides the protective credit) - is
stored with their scores at each recompute (employee_scores.campaigns_engaged), so that the portal's signal
serves it from the same moment as campaigns_scored, the HRS and the band. It was counted from the events
whenever the signal was served (74e72dc): at an account's first sync after the upgrade - its kept count not
known - an engagement already in the events but not yet in the stored scores went into the portal's kept
count, and the next sync never saw the count rise. The engine's part is in test_scoring.py, the migration's
in migration_cases.py, the signal's in test_portal_campaigns_engaged.py."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

import app.db.base as base
from app.db import models as m
from app.scoring.persist import persist_scores
from app.scoring.service import score_tenant_from_db

T = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
ANN, BO, CY = "ann@acme.test", "bo@acme.test", "cy@acme.test"


def _organisation() -> dict:
    """Ann clicked Winter and then reported it, only opened Spring, and stayed 4 s on Summer's page (no
    depth: not over 10 s) - nothing else; Bo only reported Winter; Cy has no event. Its ids by name."""
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Acme")
        s.add(tenant)
        s.flush()
        ids = {"tid": tenant.id}
        for title in ("Winter", "Spring", "Summer"):
            camp = m.Campaign(tenant_id=tenant.id, name=title, tier=1, status=m.CampaignStatus.completed,
                              attack_vector=m.AttackVector.credential_harvest, created_at=T)
            s.add(camp)
            s.flush()
            ids[title] = camp.id
        for email in (ANN, BO, CY):
            person = m.Employee(tenant_id=tenant.id, full_name=email.split("@")[0].title(), email=email,
                                department="Finance", job_title="Clerk")
            s.add(person)
            s.flush()
            ids[email] = person.id
        s.commit()
    for email, title, kind in ((ANN, "Winter", "clicked"), (ANN, "Winter", "reported"),
                               (ANN, "Spring", "opened"), (ANN, "Summer", "dwell"),
                               (BO, "Winter", "reported")):
        _event(ids, email, title, kind)
    return ids


def _event(ids: dict, email: str, title: str, kind: str) -> None:
    with base.SessionLocal() as s:
        s.add(m.InteractionEvent(tenant_id=ids["tid"], campaign_id=ids[title], employee_id=ids[email],
                                 event_type=m.EventType(kind), value=4.0 if kind == "dwell" else None,
                                 occurred_at=T + timedelta(minutes=1)))
        s.commit()


def _recompute(tid: str) -> None:
    """What Recompute does (api/routes.py recompute: its read moment, N3080, then its read and its store), at
    T."""
    with base.SessionLocal() as s:
        read_at = m._now()
        persist_scores(s, tid, *score_tenant_from_db(s, tid, as_of=T), read_at=read_at)


def _stored(tid: str) -> dict:
    """{address: (campaigns scored, campaigns engaged)} as the stored rows hold them - read back."""
    e, p = m.EmployeeScoreRow, m.Employee
    with base.SessionLocal() as s:
        return {email: (scored, engaged) for email, scored, engaged in s.execute(
            select(p.email, e.campaigns_scored, e.campaigns_engaged).join(p, p.id == e.employee_id)
            .where(e.tenant_id == tid))}


def test_a_recompute_stores_each_persons_count_with_their_scores(fresh_db):
    ids = _organisation()
    _recompute(ids["tid"])
    # by hand: Ann 3 scored, 2 engaged - Winter's click (the report after it changes nothing) and Summer's
    # short stay; Spring was only opened. Bo 1 scored, 0 engaged - a report alone. Cy 0 and 0 - a row all
    # the same ("No campaigns scored yet")
    assert _stored(ids["tid"]) == {ANN: (3, 2), BO: (1, 0), CY: (0, 0)}


def test_the_count_is_the_last_recomputes(fresh_db):
    """Replaced with the scores, as campaigns_scored is: Bo clicks Spring after a recompute - stored 1 and 0
    until the next one, then 2 and 1."""
    ids = _organisation()
    _recompute(ids["tid"])
    _event(ids, BO, "Spring", "clicked")
    assert _stored(ids["tid"])[BO] == (1, 0)
    _recompute(ids["tid"])
    assert _stored(ids["tid"]) == {ANN: (3, 2), BO: (2, 1), CY: (0, 0)}
