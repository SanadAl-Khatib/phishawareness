"""Phase 9b (the user's answer 6; the manager's N2920): the portal's signal also serves `campaigns_engaged` -
how many of the person's scored campaigns they ENGAGED with: at least one event of
scoring.constants.ENGAGEMENT_EVENTS, clicked or deeper - the engine's own definition of engaging, the one that
decides the protective credit (engine.CampaignScore.engaged). An open alone, a report alone, an open and a
report: none; a report after engaging still counts. The portal gave an elevated person a module "after a
phishing failure" whenever their count of SCORED campaigns rose - and a campaign is scored on any event, a
report or an open too (GATE1_PHASE9B.md 6.1): now its sync reacts to this count (portal/app/remediation.py).

Counted at the last recompute, with the scores (the fix pass, N2926 - the manager's F2): the signal serves the
person's stored score row, so the count is of the same moment as campaigns_scored, the HRS and the band. It
was counted from the events whenever the signal was served: at an account's first sync after the upgrade an
engagement not yet in the stored scores went into the portal's kept count and was never seen to rise. So: no
score row yet (no recompute) - 0, as campaigns_scored; a row stored before the count existed (the migration
leaves it NULL) - null until the next recompute, and the portal goes by campaigns_scored for that sync
(N2921); an event after a recompute shows at the next one. The signal reads no events at all.
"""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from itertools import count
from pathlib import Path

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session

import app.db.base as base
from app.db import models as m
from app.db.migrate import alembic_config, migrate_to_head
from app.main import app
from app.scoring.constants import ENGAGEMENT_EVENTS
from app.scoring.persist import persist_scores
from app.scoring.service import score_tenant_from_db
from app.tests.accounts import headers_for

TOKEN = "portal-service-token-engaged-0123456789abcdef"      # a test value, not a secret
OTHER_TOKEN = "portal-service-token-other-0123456789abcdef"
T0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
BEFORE_THE_COUNT = "c7d8e9f0a1b2"     # the revision before employee_scores.campaigns_engaged (d8e9f0a1b2c3)
# By hand, from the engine's definition (constants.py:48-55, engine.score_campaign): every step past
# opening the email engages - a dwell event too, however short (it earns no depth at 10 s or less, but a
# report after it earns no credit); opening and reporting do not.
ENGAGING = ("clicked", "dwell", "field_focus", "typed_no_submit", "submitted", "download", "chatbot_turn",
            "chatbot_disclosure")
NOT_ENGAGING = ("opened", "reported", "sent")     # a send alone scores nothing at all (Phase 9c, D1)
_n = count(1)
BACKEND = Path(__file__).resolve().parents[2]


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


def _tenant(name="Acme", token=TOKEN) -> str:
    with base.SessionLocal() as s:
        tenant = m.Tenant(name=name, portal_service_token=token)
        s.add(tenant)
        s.commit()
        return tenant.id


def _person(tid, email=None) -> str:
    with base.SessionLocal() as s:
        n = next(_n)
        person = m.Employee(tenant_id=tid, full_name=f"Person {n}", email=email or f"person{n}@acme.test",
                            department="Ops", job_title="Analyst")
        s.add(person)
        s.commit()
        return person.id


def _campaign(tid) -> str:
    with base.SessionLocal() as s:
        camp = m.Campaign(tenant_id=tid, name=f"Campaign {next(_n)}", tier=1,
                          attack_vector=m.AttackVector.credential_harvest, status=m.CampaignStatus.completed)
        s.add(camp)
        s.commit()
        return camp.id


def _events(tid, cid, eid, *kinds) -> None:
    """`eid`'s events in campaign `cid`, a minute apart, stamped with organisation `tid` - a stay of 4 s
    (no depth: it is not over 10 s)."""
    with base.SessionLocal() as s:
        for i, kind in enumerate(kinds):
            s.add(m.InteractionEvent(tenant_id=tid, campaign_id=cid, employee_id=eid,
                                     event_type=m.EventType(kind), value=4.0 if kind == "dwell" else None,
                                     occurred_at=T0 + timedelta(minutes=i)))
        s.commit()


def _recompute(tid) -> None:
    """What Recompute does (api/routes.py recompute: its read moment, N3080, then its read and its store;
    the nightly step stores the same)."""
    with base.SessionLocal() as s:
        read_at = m._now()
        persist_scores(s, tid, *score_tenant_from_db(s, tid), read_at=read_at)


def _email(eid) -> str:
    with base.SessionLocal() as s:
        return s.get(m.Employee, eid).email


def _by_email(client, tid, eid, token=TOKEN) -> dict:
    r = client.get(f"/api/v1/tenants/{tid}/portal/employees/by-email", params={"email": _email(eid)},
                   headers={"X-Portal-Token": token})
    assert r.status_code == 200, r.text
    return r.json()


def _counts(client, tid, eid, token=TOKEN) -> tuple:
    """(campaigns scored, campaigns engaged) of one person's by-email answer."""
    signal = _by_email(client, tid, eid, token)
    return signal["campaigns_scored"], signal["campaigns_engaged"]


def _listed(client, tid, token=TOKEN) -> dict:
    r = client.get(f"/api/v1/tenants/{tid}/portal/employees", headers={"X-Portal-Token": token})
    assert r.status_code == 200, r.text
    return {row["employee_id"]: row["campaigns_engaged"] for row in r.json()}


@contextmanager
def _reading_events():
    """Every statement sent meanwhile that reads the events table, with its parameters."""
    seen = []

    def note(conn, cursor, statement, parameters, context, executemany):
        if "interaction_events" in statement:
            seen.append((statement, parameters))
    event.listen(base.engine, "before_cursor_execute", note)
    try:
        yield seen
    finally:
        event.remove(base.engine, "before_cursor_execute", note)


def test_every_event_type_is_either_engaging_or_not():
    """The two lists above are the whole of EventType - a new event type must be put in one of them (is it
    a step past opening the email?) - and the engaging one is the engine's ENGAGEMENT_EVENTS."""
    assert {t.value for t in m.EventType} == set(ENGAGING) | set(NOT_ENGAGING), \
        "a new event type: is it engaging (scoring.constants.ENGAGEMENT_EVENTS) or not?"
    assert ENGAGEMENT_EVENTS == frozenset(ENGAGING)


def test_before_any_recompute_the_count_is_0_as_campaigns_scored(client):
    """No score row yet - nothing was recomputed since the click: 0 engaged, as 0 scored, in both reads."""
    tid = _tenant()
    eid = _person(tid)
    _events(tid, _campaign(tid), eid, "clicked")
    assert _counts(client, tid, eid) == (0, 0)
    assert _listed(client, tid) == {eid: 0}


@pytest.mark.parametrize("kinds,engaged", [
    (("opened",), 0),                         # an open alone engages nothing
    (("reported",), 0),                       # a report alone: the protective credit, no failure
    (("opened", "reported"), 0),              # opened, then reported: still nothing engaged
    (("opened", "clicked"), 1),               # a click: engaged
    (("opened", "clicked", "reported"), 1),   # a report after engaging still counts (partial credit only)
    *[((kind,), 1) for kind in ENGAGING],     # each engaging step alone - a 4 s stay too
])
def test_an_open_or_a_report_alone_engages_nothing(client, kinds, engaged):
    """One campaign holding these events, recomputed: 1 scored (any event scores it), `engaged` engaged - the
    same in both reads."""
    tid = _tenant()
    eid = _person(tid)
    _events(tid, _campaign(tid), eid, *kinds)
    _recompute(tid)
    assert _counts(client, tid, eid) == (1, engaged)
    assert _listed(client, tid) == {eid: engaged}


def test_a_campaign_counts_once_however_deep(client):
    """Campaigns are counted, not events: a click, a field focused and a submission in one campaign is
    one (3 events, 1 campaign); a click in each of two more makes three, at the next recompute."""
    tid = _tenant()
    eid = _person(tid)
    _events(tid, _campaign(tid), eid, "opened", "clicked", "field_focus", "submitted")
    _recompute(tid)
    assert _counts(client, tid, eid) == (1, 1)
    for _ in range(2):
        _events(tid, _campaign(tid), eid, "clicked")
    _recompute(tid)
    assert _counts(client, tid, eid) == (3, 3)


def test_an_engagement_after_the_recompute_shows_at_the_next_one(client):
    """The count is the stored scores' - a snapshot, as campaigns_scored and the band are: Bo reported a
    campaign (1 scored, 0 engaged), then clicked its link - still (1, 0) in both reads until the next
    recompute, then (1, 1): the same campaign, so campaigns_scored does not rise - only the engaged count
    shows the failure."""
    tid = _tenant()
    bo = _person(tid)
    camp = _campaign(tid)
    _events(tid, camp, bo, "reported")
    _recompute(tid)
    assert _counts(client, tid, bo) == (1, 0)
    _events(tid, camp, bo, "clicked")
    assert _counts(client, tid, bo) == (1, 0)
    assert _listed(client, tid) == {bo: 0}
    _recompute(tid)
    assert _counts(client, tid, bo) == (1, 1)
    assert _listed(client, tid) == {bo: 1}


def test_the_list_gives_each_person_by_emails_count_and_neither_reads_the_events(client):
    """Four people, by hand: Ann engaged with two campaigns (a click then a report; a submission) and only
    opened a third - 2; Bo reported one and opened another - 0; Cy has no events at all - 0; Di clicked
    one - 1. The list says the same as each by-email answer; neither sends a statement that reads the events
    table - the count is the stored row's."""
    tid = _tenant()
    ann, bo, cy, di = (_person(tid) for _ in range(4))
    c1, c2, c3 = (_campaign(tid) for _ in range(3))
    _events(tid, c1, ann, "opened", "clicked", "reported")
    _events(tid, c2, ann, "clicked", "submitted")
    _events(tid, c3, ann, "opened")
    _events(tid, c1, bo, "reported")
    _events(tid, c2, bo, "opened")
    _events(tid, c1, di, "clicked")
    _recompute(tid)
    expected = {ann: 2, bo: 0, cy: 0, di: 1}
    with _reading_events() as read:
        assert _listed(client, tid) == expected
        for eid, engaged in expected.items():
            assert _by_email(client, tid, eid)["campaigns_engaged"] == engaged
    assert read == []


def test_another_organisations_campaign_is_not_counted(client):
    """Only this organisation's campaigns count. Globex has a person at Ann's very address, who clicked
    Globex's campaign: Acme's Ann is someone else - 0. And an event of Acme's Ann on Globex's campaign (a
    row no ingestion path writes: each takes the campaign from the organisation's own) is not counted
    either - 0, while her click on Acme's own campaign counts: 1."""
    acme, globex = _tenant(), _tenant("Globex", OTHER_TOKEN)
    ann = _person(acme, "ann@shared.test")
    twin = _person(globex, "ann@shared.test")
    theirs = _campaign(globex)
    _events(globex, theirs, twin, "clicked", "submitted")
    _events(acme, theirs, ann, "clicked")
    for tid in (acme, globex):
        _recompute(tid)
    assert _by_email(client, acme, ann)["campaigns_engaged"] == 0
    assert _listed(client, acme) == {ann: 0}
    assert _by_email(client, globex, twin, OTHER_TOKEN)["campaigns_engaged"] == 1
    _events(acme, _campaign(acme), ann, "clicked")
    _recompute(acme)
    assert _by_email(client, acme, ann)["campaigns_engaged"] == 1
    assert _listed(client, acme) == {ann: 1}


def test_a_deleted_campaign_counts_until_the_next_recompute(client):
    """A campaign deleted in the console (Manage -> Campaigns) takes its events and its campaign scores
    with it (manage/campaigns.py), but a person's stored score stays until the next recompute
    (GATE1_PHASE9B.md 6.3) - and the count with it, as campaigns_scored: the person clicked in two
    campaigns - (2, 2); one is deleted - still (2, 2); recomputed - (1, 1). The portal takes the fall for
    no failure (remediation._failed_again)."""
    tid = _tenant()
    eid = _person(tid)
    kept, gone = _campaign(tid), _campaign(tid)
    _events(tid, kept, eid, "clicked")
    _events(tid, gone, eid, "clicked", "submitted")
    _recompute(tid)
    assert _counts(client, tid, eid) == (2, 2)
    r = client.delete(f"/api/v1/tenants/{tid}/manage/campaigns/{gone}", headers=headers_for(client, tid))
    assert r.status_code == 200, r.text
    assert _counts(client, tid, eid) == (2, 2)
    _recompute(tid)
    assert _counts(client, tid, eid) == (1, 1)
    assert _listed(client, tid) == {eid: 1}


def test_the_writes_answer_with_the_count_too(client):
    """The portal keeps the floor write's answer as its snapshot (remediation._complete_onboarding,
    _push_missing_floor). Nothing recomputed yet: by-email 0. The floor write re-folds the organisation's
    scores (a recompute): its answer 1 - the click; not 2: the other campaign was only reported. The
    in-person write answers with the stored count - 1, as by-email."""
    tid = _tenant()
    eid = _person(tid)
    _events(tid, _campaign(tid), eid, "clicked")
    _events(tid, _campaign(tid), eid, "reported")
    assert _counts(client, tid, eid) == (0, 0)
    p, token = f"/api/v1/tenants/{tid}/portal/employees/{eid}", {"X-Portal-Token": TOKEN}
    floor = client.post(f"{p}/risk-floor", json={"value": 35}, headers=token)
    flag = client.post(f"{p}/inperson-flag", json={"on": True, "reason": "x"}, headers=token)
    assert (floor.status_code, flag.status_code) == (200, 200), (floor.text, flag.text)
    assert [(a.json()["campaigns_scored"], a.json()["campaigns_engaged"]) for a in (floor, flag)] == [(2, 1),
                                                                                                    (2, 1)]
    assert _counts(client, tid, eid) == (2, 1)


@pytest.fixture
def stored_before_the_count(tmp_path):
    """The application on a database whose scores were stored before the count existed: migrated to the
    revision before it, Ann - who clicked Acme's campaign - and her score row as that schema holds it (1
    campaign scored, no count), then brought to the head as a starting backend does (migrate_to_head: the
    migration leaves her row's count NULL). Then put back. The ids."""
    path = tmp_path / "upgraded.db"
    url = f"sqlite:///{path.as_posix()}"
    eng = create_engine(url, **base.engine_options(url))
    with eng.connect() as c:
        command.upgrade(alembic_config(c), BEFORE_THE_COUNT)
        c.commit()
    with Session(eng) as s:                 # every other table is as today's models have it
        tenant = m.Tenant(name="Acme", portal_service_token=TOKEN)
        s.add(tenant)
        s.flush()
        ann = m.Employee(tenant_id=tenant.id, full_name="Ann", email="ann@acme.test", department="Ops",
                         job_title="Analyst")
        camp = m.Campaign(tenant_id=tenant.id, name="Winter", tier=1, status=m.CampaignStatus.completed,
                          attack_vector=m.AttackVector.credential_harvest, created_at=T0)
        s.add_all([ann, camp])
        s.flush()
        s.add(m.InteractionEvent(tenant_id=tenant.id, campaign_id=camp.id, employee_id=ann.id,
                                 event_type=m.EventType.clicked, occurred_at=T0))
        # as the recompute before the upgrade stored it: a click on a tier-1 campaign - risk 15 x 1.0, the
        # index 15 x 1.4
        s.execute(text("INSERT INTO employee_scores (id, tenant_id, employee_id, hrs, hrs_band, "
                       "susceptibility_index, org_risk, campaigns_scored, summary, computed_at) "
                       "VALUES ('score-ann', :t, :e, 15.0, 'Low', 21.0, 15.0, 1, 'stored before', :c)"),
                  {"t": tenant.id, "e": ann.id, "c": T0.strftime("%Y-%m-%d %H:%M:%S.%f")})
        s.commit()
        ids = {"tid": tenant.id, "ann": ann.id}
    migrate_to_head(eng)
    old_engine, old_bind = base.engine, base.SessionLocal.kw.get("bind")
    base.engine = eng
    base.SessionLocal.configure(bind=eng)
    try:
        yield ids
    finally:
        base.SessionLocal.configure(bind=old_bind)
        base.engine = old_engine
        eng.dispose()


def test_a_score_stored_before_the_count_is_served_as_null_until_the_next_recompute(stored_before_the_count):
    """After the upgrade, before any recompute: her stored row says 1 scored and no count - null in both
    reads (the portal's _count reads it as "not known": that sync goes by campaigns_scored, N2921). The next
    recompute stores the count: (1, 1)."""
    client = TestClient(app)
    tid, ann = stored_before_the_count["tid"], stored_before_the_count["ann"]
    assert _counts(client, tid, ann) == (1, None)
    assert _listed(client, tid) == {ann: None}
    _recompute(tid)
    assert _counts(client, tid, ann) == (1, 1)
    assert _listed(client, tid) == {ann: 1}


def test_the_portal_guide_says_the_count_is_the_scores():
    """docs/PORTAL_GUIDE.md section 4 - its "Phishing failure" row and the paragraphs under the table - says
    when the count is counted and when it is not known, as above: a change of either fails here until the
    guide follows."""
    guide = " ".join((BACKEND.parent / "docs" / "PORTAL_GUIDE.md").read_text(encoding="utf-8").split())
    rule = guide[guide.index("## 4. The remediation / escalation policy"):
                 guide.index("## 5. Training content")]
    assert "PhishAwareness's `campaigns_engaged`, counted at its last recompute with the scores, rose" in rule
    assert ("PhishAwareness counts the campaigns engaged with when it recomputes the scores: at "
            "**Recompute**, at the portal's floor write, or in its own step once a night. The count comes "
            "with the HRS, the band and the campaigns scored, so a click shows at the first sync after "
            "that recompute") in rule
    assert ("for a person whose scores PhishAwareness stored before its own upgrade (it sends no count for "
            "them until its next recompute)") in rule
