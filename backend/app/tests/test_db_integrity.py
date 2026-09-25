"""
Regression tests for database integrity (audit findings H14, H15, L6, L7).

H15: SQLite ignores FOREIGN KEY clauses unless every connection turns them on,
so rows could point at campaigns, employees or tenants that no longer exist.
"""
import os

os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

import app.db.base as base
base.engine = create_engine(
    "sqlite://", connect_args={"check_same_thread": False},
    poolclass=StaticPool, future=True)
base.SessionLocal.configure(bind=base.engine)

from app.main import app  # noqa: E402
from app.db import models as m  # noqa: E402
from app.db.base import init_db  # noqa: E402


@pytest.fixture(scope="module")
def client():
    init_db()
    return TestClient(app)


def _org(client, seed=11):
    """A seeded tenant -> (tenant id, org_admin headers)."""
    body = client.post("/api/v1/seed/synthetic",
                       json={"n_employees": 5, "n_campaigns": 2, "seed": seed}).json()
    u = next(u for u in body["demo_users"] if u["role"] == "org_admin")
    tok = client.post("/api/v1/auth/login", data={
        "username": u["email"], "password": u["password"]}).json()["access_token"]
    return body["tenant_id"], {"Authorization": f"Bearer {tok}"}


# --- H15 --------------------------------------------------------------------
def test_sqlite_enforces_foreign_keys(client):
    with base.engine.connect() as c:
        assert c.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
    with Session(base.engine) as s, pytest.raises(IntegrityError):
        s.add(m.InteractionEvent(tenant_id="no-tenant", campaign_id="no-campaign",
                                 employee_id="no-employee",
                                 event_type=m.EventType.clicked))
        s.flush()


def test_deleting_a_campaign_or_employee_still_works_with_enforcement(client):
    tid, h = _org(client)
    assert client.post(f"/api/v1/tenants/{tid}/recompute", headers=h).status_code == 200
    mg = f"/api/v1/tenants/{tid}/manage"
    camp = client.get(f"{mg}/campaigns", headers=h).json()[0]
    emp = client.get(f"{mg}/employees", headers=h).json()[0]
    assert client.delete(f"{mg}/campaigns/{camp['id']}", headers=h).status_code == 200
    assert client.delete(f"{mg}/employees/{emp['id']}", headers=h).status_code == 200


# --- H14 / L7: the score cache --------------------------------------------
def _score_counts(tid):
    with Session(base.engine) as s:
        return (s.query(m.EmployeeScoreRow).filter_by(tenant_id=tid).count(),
                s.query(m.CampaignScoreRow).filter_by(tenant_id=tid).count(),
                s.query(m.Employee).filter_by(tenant_id=tid).count())


def test_the_score_cache_holds_one_row_per_employee_and_campaign(client):
    tid, h = _org(client, seed=12)
    for _ in range(2):
        assert client.post(f"/api/v1/tenants/{tid}/recompute", headers=h).status_code == 200
    emp_rows, camp_rows, emps = _score_counts(tid)
    assert emp_rows == emps
    with Session(base.engine) as s:
        row = s.query(m.EmployeeScoreRow).filter_by(tenant_id=tid).first()
        s.add(m.EmployeeScoreRow(tenant_id=tid, employee_id=row.employee_id, hrs=1.0,
                                 hrs_band="Low", susceptibility_index=0.0, org_risk=0.0))
        with pytest.raises(IntegrityError):
            s.flush()
        s.rollback()
        c = s.query(m.CampaignScoreRow).filter_by(tenant_id=tid).first()
        s.add(m.CampaignScoreRow(
            tenant_id=tid, campaign_id=c.campaign_id, employee_id=c.employee_id,
            compromise_depth=0, campaign_risk_severity=0, campaign_risk_susceptibility=0,
            penetration_ratio=0))
        with pytest.raises(IntegrityError):
            s.flush()


def test_a_failed_recompute_leaves_the_previous_scores_in_place(client):
    from app.scoring.persist import persist_scores
    from app.scoring.service import score_tenant_from_db
    tid, h = _org(client, seed=13)
    assert client.post(f"/api/v1/tenants/{tid}/recompute", headers=h).status_code == 200
    before = _score_counts(tid)
    with Session(base.engine) as s:
        emp_scores, camp_scores = score_tenant_from_db(s, tid)
        emp_id, cs = camp_scores[0]
        cs.campaign_id = "no-such-campaign"          # the insert breaks mid-way
        with pytest.raises(IntegrityError):
            persist_scores(s, tid, emp_scores, camp_scores)
        assert s.query(m.Tenant).filter_by(id=tid).count() == 1    # session still usable
    assert _score_counts(tid) == before


def test_an_older_database_keeps_its_newest_cached_score(client):
    from datetime import datetime, timedelta, timezone
    import sqlalchemy as sa
    from app.db.base import Base
    from app.db.maintenance import ensure_score_cache_unique
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool, future=True)
    Base.metadata.create_all(engine)
    with engine.begin() as c:                       # as built before the rule existed
        c.exec_driver_sql("DROP INDEX uq_employee_scores_tenant_employee")
        c.exec_driver_sql("DROP INDEX uq_campaign_scores_campaign_employee")
    old = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with Session(engine) as s:
        t = m.Tenant(name="Legacy")
        s.add(t)
        s.flush()
        e = m.Employee(tenant_id=t.id, full_name="A", email="a@x.io",
                       department="D", job_title="J")
        camp = m.Campaign(tenant_id=t.id, name="C", tier=1,
                          attack_vector=m.AttackVector.link_only)
        s.add_all([e, camp])
        s.flush()
        for age, hrs in ((timedelta(0), 70.0), (timedelta(days=3), 10.0)):
            s.add(m.EmployeeScoreRow(tenant_id=t.id, employee_id=e.id, hrs=hrs,
                                     hrs_band="High", susceptibility_index=0, org_risk=0,
                                     computed_at=old + timedelta(days=5) - age))
            s.add(m.CampaignScoreRow(
                tenant_id=t.id, campaign_id=camp.id, employee_id=e.id,
                compromise_depth=hrs, campaign_risk_severity=0,
                campaign_risk_susceptibility=0, penetration_ratio=0,
                computed_at=old + timedelta(days=5) - age))
        s.commit()
    ensure_score_cache_unique(engine)
    ensure_score_cache_unique(engine)               # a no-op the second time
    with Session(engine) as s:
        assert [r.hrs for r in s.query(m.EmployeeScoreRow)] == [70.0]
        assert [r.compromise_depth for r in s.query(m.CampaignScoreRow)] == [70.0]
    names = {ix["name"] for t in ("employee_scores", "campaign_scores")
             for ix in sa.inspect(engine).get_indexes(t) if ix["unique"]}
    assert names == {"uq_employee_scores_tenant_employee",
                     "uq_campaign_scores_campaign_employee"}
