"""F1 (found by the manager while Phase 9b's round was built, chat 64; fixed in its fix pass - N2926's): an
organisation whose secret columns this server cannot decrypt - saved under another ENCRYPTION_KEY - is scored
and stored like any other. Before, the recompute path loaded the organisation's whole row - for its two
scoring settings (service.load_tenant_inputs), for its lock (persist_scores) and for the Recompute route's
check that it exists - and loading the row decrypts its six EncryptedSecret columns (crypto.decrypt raises
CryptoError on a value saved under another key): such an organisation could not be scored at all - not by
Recompute, not by the nightly step. Now each reads only what it needs - the two settings, the id - as the
summary's lock and the nightly step's list already did (tenancy.lock_roster, upkeep._organisations: FX60).

Two organisations hold the same people, campaigns and events, and the same scoring override - a blend of
alpha 0.2, while the server's default is the average (alpha 0.5): the stored figures show that both setting
columns are still read. In one of them all six secret columns hold values saved under another key, written
straight into the columns with SQL (the model would encrypt them under this server's key). Each path scores
and stores it, and what it stores equals what the ordinary organisation's same events give - and the figures
derived by hand. Only the clock is replaced: Recompute scores "now", so its clock is set to the campaigns'
date - the scores are taken at that moment by every path here."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import NoResultFound

import app.db.base as base
from app.accounts import upkeep
from app.config import settings
from app.crypto import CryptoError, EncryptedSecret
from app.db import models as m
from app.main import app
from app.scoring import service
from app.scoring.persist import persist_scores
from app.scoring.service import score_tenant_from_db
from app.tests.accounts import headers_for

T = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)     # the campaigns' date, their events', the scores'
SECRETS = ("webhook_secret", "ingest_token", "gophish_api_key", "portal_service_token", "entra_client_secret",
           "ldap_bind_password")
ANN, BO = "ann@shared.test", "bo@shared.test"          # the same addresses in both organisations
# By hand (scoring/constants.py; engine.score_campaign, score_employee), both campaigns tier 1, a credential
# harvest, sent at T and scored at T - each weighs 1 (no decay):
# * Ann clicked Winter: depth 15 - risk 15 x 1.0 = 15.0 (severity), 15 x 1.4 = 21.0 (susceptibility); she
#   clicked Spring and submitted: depth 15 + 30 = 45 - risk 45.0 and 63.0. Average (15 + 45) / 2 = 30.0, peak
#   45.0; the organisation's blend 0.2 x 45.0 + 0.8 x 30.0 = 33.0 - Moderate (25 to 49) - where the server's
#   average would give 30.0 and a blend of 0.5 37.5. Susceptibility (21 + 63) / 2 = 42.0; org risk 33.0 x
#   1.0 (no seniority); 2 campaigns scored, both engaged with (a click in each - N2926).
# * Bo only reported Winter: the protective credit, risk -10.0 on 1 of weight - clamped at 0: 0.0, Low;
#   susceptibility 0.0; 1 campaign scored, none engaged with (a report alone).
EXPECTED = {ANN: (33.0, "Moderate", 42.0, 33.0, 2, 2), BO: (0.0, "Low", 0.0, 0.0, 1, 0)}


@pytest.fixture
def orgs(fresh_db, monkeypatch):
    """(the ordinary organisation, the one whose secrets will be saved under another key) - their ids."""
    monkeypatch.setattr(settings, "HRS_AGGREGATION", "average")
    monkeypatch.setattr(settings, "HRS_BLEND_ALPHA", 0.5)
    return _organisation("Readable"), _organisation("Unreadable")


def _organisation(name: str) -> str:
    """An organisation scored with a blend of alpha 0.2 (its own override): its campaigns Winter and Spring
    (tier 1, a credential harvest, sent at T), Ann and Bo, and their events of the EXPECTED derivation."""
    with base.SessionLocal() as s:
        tenant = m.Tenant(name=name, hrs_aggregation="blend", hrs_blend_alpha=0.2)
        s.add(tenant)
        s.flush()
        winter, spring = (m.Campaign(tenant_id=tenant.id, name=title, tier=1,
                                     attack_vector=m.AttackVector.credential_harvest,
                                     status=m.CampaignStatus.completed, created_at=T)
                          for title in ("Winter", "Spring"))
        ann, bo = (m.Employee(tenant_id=tenant.id, full_name=email.split("@")[0].title(), email=email,
                              department="Finance", job_title="Clerk") for email in (ANN, BO))
        s.add_all([winter, spring, ann, bo])
        s.flush()
        ev = m.EventType
        for person, campaign, kind in ((ann, winter, ev.clicked), (ann, spring, ev.clicked),
                                       (ann, spring, ev.submitted), (bo, winter, ev.reported)):
            s.add(m.InteractionEvent(tenant_id=tenant.id, campaign_id=campaign.id, employee_id=person.id,
                                     event_type=kind, occurred_at=T))
        s.commit()
        return tenant.id


def _saved_under_another_key(tid: str) -> None:
    """All six secret columns of the organisation hold values saved under ANOTHER key - written straight into
    the columns, never through the model. The premise, checked: each of them fails when it is read (the row
    itself loads: N3750)."""
    other = Fernet(Fernet.generate_key())
    values = {column: other.encrypt(f"{column} under another key".encode()).decode() for column in SECRETS}
    with base.SessionLocal() as s:
        s.execute(text(f"UPDATE tenants SET {', '.join(f'{c} = :{c}' for c in SECRETS)} WHERE id = :id"),
                  {**values, "id": tid})
        s.commit()
    with base.SessionLocal() as s:
        for column in SECRETS:
            with pytest.raises(CryptoError):
                getattr(s.get(m.Tenant, tid), column)


def _figures(employee_scores: dict) -> dict:
    """{address: (hrs, band, susceptibility, org risk, campaigns scored, campaigns engaged)} - of
    score_tenant_from_db's answer."""
    with base.SessionLocal() as s:
        address = dict(s.execute(select(m.Employee.id, m.Employee.email)
                                 .where(m.Employee.id.in_(list(employee_scores)))).all())
    return {address[eid]: (es.hrs, es.hrs_band, es.susceptibility_index, es.org_risk, es.campaigns_scored,
                           es.campaigns_engaged) for eid, es in employee_scores.items()}


def _stored(tid: str) -> dict:
    """Everything the organisation's stored scores say - all but each row's id, organisation and computed_at -
    by the person's address and the campaign's name (the two organisations' ids differ)."""
    e, c, p, k = m.EmployeeScoreRow, m.CampaignScoreRow, m.Employee, m.Campaign
    with base.SessionLocal() as s:
        people = {email: (r.hrs, r.hrs_band, r.susceptibility_index, r.org_risk, r.campaigns_scored,
                          r.campaigns_engaged, r.summary)
                  for r, email in s.execute(select(e, p.email).join(p, p.id == e.employee_id)
                                            .where(e.tenant_id == tid))}
        campaigns = {(name, email): (r.compromise_depth, r.campaign_risk_severity,
                                     r.campaign_risk_susceptibility, r.penetration_ratio, r.reported,
                                     r.breached, r.reasons)
                     for r, name, email in s.execute(select(c, k.name, p.email)
                                                     .join(k, k.id == c.campaign_id)
                                                     .join(p, p.id == c.employee_id)
                                                     .where(c.tenant_id == tid))}
    return {"people": people, "campaigns": campaigns}


def _as_expected(stored: dict) -> dict:
    return {email: row[:6] for email, row in stored["people"].items()}


def test_the_six_are_every_secret_column_of_an_organisation():
    """A seventh secret column must be put in SECRETS too: every test here saves them all under another
    key."""
    secret = {c.name for c in m.Tenant.__table__.columns if isinstance(c.type, EncryptedSecret)}
    assert secret == set(SECRETS)


def test_it_is_scored(orgs):
    readable, unreadable = orgs
    _saved_under_another_key(unreadable)
    with base.SessionLocal() as s:
        theirs, _ = score_tenant_from_db(s, unreadable, as_of=T)
        ordinary, _ = score_tenant_from_db(s, readable, as_of=T)
    assert _figures(theirs) == _figures(ordinary) == EXPECTED


def test_its_scores_are_stored(orgs):
    """persist_scores alone: the scores are worked out while the secrets can still be read, the secrets are
    then saved under another key, and the scores stored - its lock must not load the row."""
    readable, unreadable = orgs
    with base.SessionLocal() as s:
        read_at = m._now()                       # before both reads (N3080)
        scores = score_tenant_from_db(s, unreadable, as_of=T)
        persist_scores(s, readable, *score_tenant_from_db(s, readable, as_of=T), read_at=read_at)
    _saved_under_another_key(unreadable)
    with base.SessionLocal() as s:
        persist_scores(s, unreadable, *scores, read_at=read_at)
    assert _stored(unreadable) == _stored(readable)
    assert _as_expected(_stored(unreadable)) == EXPECTED


class _AtT(datetime):
    """The scoring service's clock, at T: Recompute scores "now" (service.TenantScoringInputs.score)."""
    @classmethod
    def now(cls, tz=None):
        return T.astimezone(tz) if tz is not None else T.replace(tzinfo=None)


def test_recompute_recomputes_it(orgs, monkeypatch):
    """POST /api/v1/tenants/{id}/recompute - the console's button and a script's service token alike: its
    check that the organisation exists, the scoring and the store."""
    readable, unreadable = orgs
    client = TestClient(app)
    auth = {tid: headers_for(client, tid, "org_admin") for tid in orgs}
    _saved_under_another_key(unreadable)
    monkeypatch.setattr(service, "datetime", _AtT)
    for tid in (unreadable, readable):
        r = client.post(f"/api/v1/tenants/{tid}/recompute", headers=auth[tid])
        # by hand: Ann and Bo; three campaigns of theirs with events (Ann's two, Bo's Winter)
        assert (r.status_code, r.json()) == (200, {"tenant_id": tid, "employees_scored": 2,
                                                   "campaign_scores": 3}), r.text
    assert _stored(unreadable) == _stored(readable)
    assert _as_expected(_stored(unreadable)) == EXPECTED


def test_the_nightly_step_recomputes_it(orgs):
    """upkeep.recompute_organisation, as the nightly step calls it for each organisation: its scores and its
    audit row of the night."""
    readable, unreadable = orgs
    _saved_under_another_key(unreadable)
    night = T - timedelta(hours=1)                   # any night's boundary at or before the moment
    assert [upkeep.recompute_organisation(tid, night, T) for tid in (unreadable, readable)] == [True, True]
    assert _stored(unreadable) == _stored(readable)
    assert _as_expected(_stored(unreadable)) == EXPECTED
    a = m.AuditLog
    with base.SessionLocal() as s:
        [(at, detail)] = s.execute(select(a.created_at, a.detail).where(a.tenant_id == unreadable,
                                                                        a.action == upkeep.NIGHTLY)).all()
    assert (at, detail["employees_scored"], detail["campaign_scores"]) == (T, 2, 3)


def test_an_organisation_that_does_not_exist_is_still_refused(fresh_db):
    """What the checks by the id alone keep of the row's: Recompute of no such organisation is a 404 (a super
    administrator may name any), and persist_scores stores nothing for one (NoResultFound) - as when they
    loaded its row."""
    client = TestClient(app)
    r = client.post("/api/v1/tenants/no-such-organisation/recompute",
                    headers=headers_for(client, None, "super_admin"))
    assert (r.status_code, r.json()["detail"]) == (404, "tenant not found")
    with base.SessionLocal() as s, pytest.raises(NoResultFound):
        persist_scores(s, "no-such-organisation", {}, [], read_at=m._now())
