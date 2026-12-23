"""Phase 9c, S2 (PLAN_PHASE9C_BUILD.md section 3; the user's yes to N3123): the local runs' three tables in
the ORM.

* sim_runs marks a campaign as a local run (one row a campaign); ai_drafts holds a run's drafts; sim_messages
  each person's email of a run. Their value sets are the plan's: a draft's kind main or tier2_fallback
  (decision 4's second draft), its provider anthropic or simulated, its status ready, refused, failed or
  approved.
* The ORM leaves the deletes to the database: Manage's delete of a campaign - its events and targets by query,
  then the campaign - takes the run, its drafts and its messages by the database's cascade, the run never
  loaded (`Campaign.sim_run` is passive), on SQLite as on Postgres (whose cases are migration_cases.py's).
* A message reads its target (the rid), its person and its draft; a run reads its campaign, and a campaign its
  run.
"""
import os

os.environ.setdefault("DATABASE_URL", "sqlite://")

import pytest  # noqa: E402
from sqlalchemy import create_engine, event, func, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.db import models as m  # noqa: E402
from app.db.base import Base  # noqa: E402

RID = "Rr" * 11                  # 22 characters, as secrets.token_urlsafe(16) makes them (decision 20)
BODY = {"greeting": "Hello Ann", "paragraphs": ["Please check your mailbox."], "button_label": "Open",
        "sign_off": "IT Service Desk"}


@pytest.fixture
def db(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'runs.db').as_posix()}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def _a_run(db) -> str:
    """An organisation's local run: Ann its one person, her target with our rid, the run's approved draft and
    her message - and an event. The campaign's id."""
    tenant = m.Tenant(name="Acme")
    db.add(tenant)
    db.flush()
    ann = m.Employee(tenant_id=tenant.id, full_name="Ann Lee", email="ann@acme.example", department="Finance",
                     job_title="Clerk")
    run = m.Campaign(tenant_id=tenant.id, name="Spring", tier=2,
                     attack_vector=m.AttackVector.credential_harvest,
                     status=m.CampaignStatus.running)
    db.add_all([ann, run])
    db.flush()
    target = m.CampaignTarget(tenant_id=tenant.id, campaign_id=run.id, employee_id=ann.id, effective_tier=2,
                              assigned_vector=m.AttackVector.credential_harvest, gophish_rid=RID)
    db.add_all([target, m.SimRun(campaign_id=run.id, tenant_id=tenant.id, created_by="op@acme.test"),
                m.InteractionEvent(tenant_id=tenant.id, campaign_id=run.id, employee_id=ann.id,
                                   event_type=m.EventType.clicked)])
    db.flush()
    draft = m.AIDraft(tenant_id=tenant.id, campaign_id=run.id, kind=m.DraftKind.main, tier=2,
                      vector=m.AttackVector.credential_harvest, provider=m.DraftProvider.anthropic,
                      status=m.DraftStatus.approved, created_by="op@acme.test", approved_by="op@acme.test")
    db.add(draft)
    db.flush()
    db.add(m.SimMessage(tenant_id=tenant.id, campaign_id=run.id, target_id=target.id, employee_id=ann.id,
                        draft_id=draft.id, sender_name="IT Service Desk", sender_address="it@acme.example",
                        subject="Your mailbox", body=BODY))
    db.commit()
    return run.id


def _left(db) -> list[int]:
    return [db.execute(select(func.count()).select_from(t)).scalar()
            for t in (m.SimRun, m.AIDraft, m.SimMessage)]


def test_the_value_sets_are_the_plans():
    assert [k.value for k in m.DraftKind] == ["main", "tier2_fallback"]
    assert [p.value for p in m.DraftProvider] == ["anthropic", "simulated"]
    assert [s.value for s in m.DraftStatus] == ["ready", "refused", "failed", "approved"]


def test_a_draft_and_a_message_start_as_the_plan_says(db):
    cid = _a_run(db)
    draft = db.execute(select(m.AIDraft)).scalar_one()
    assert (draft.events_used, draft.cost_micro_usd, draft.content, draft.usage, draft.kept_from_id) == (
        [], 0, None, None, None)
    assert draft.created_at is not None and draft.approved_at is None
    message = db.execute(select(m.SimMessage)).scalar_one()
    assert message.body == BODY and message.sent_at is not None
    run = db.get(m.SimRun, cid)
    assert (run.department, run.sent_at, run.halted_at, run.completed_at, run.drafting_since) == (
        None, None, None, None, None)
    assert run.created_at is not None


def test_a_message_reads_its_target_person_and_draft_and_a_run_its_campaign(db):
    cid = _a_run(db)
    db.expire_all()
    message = db.execute(select(m.SimMessage)).scalar_one()
    assert (message.target.gophish_rid, message.employee.full_name, message.draft.provider) == (
        RID, "Ann Lee", m.DraftProvider.anthropic)
    campaign = db.get(m.Campaign, cid)
    assert campaign.sim_run.created_by == "op@acme.test" and campaign.sim_run.campaign is campaign


def test_manages_delete_of_a_run_leaves_the_cascade_to_the_database(db):
    """manage/campaigns.py delete_campaign's order: the events and the targets by query, then db.delete(the
    campaign). The run, its drafts and its messages go with the database's cascade - the ORM never reads the
    run (passive_deletes) - and nothing of them is left."""
    cid = _a_run(db)
    db.expire_all()
    campaign = db.get(m.Campaign, cid)
    said = []

    def heard(conn, cursor, statement, parameters, context, executemany):
        said.append(" ".join(statement.split()).lower())
    event.listen(db.get_bind(), "before_cursor_execute", heard)
    try:
        db.query(m.InteractionEvent).filter_by(campaign_id=cid).delete()
        db.query(m.CampaignTarget).filter_by(campaign_id=cid).delete()
        db.delete(campaign)
        db.commit()
    finally:
        event.remove(db.get_bind(), "before_cursor_execute", heard)
    assert not [s for s in said if "from sim_runs" in s], said
    assert _left(db) == [0, 0, 0]
    assert db.get(m.Campaign, cid) is None
