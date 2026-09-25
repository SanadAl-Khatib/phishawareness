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
