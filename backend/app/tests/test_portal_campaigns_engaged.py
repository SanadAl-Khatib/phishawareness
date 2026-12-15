"""Phase 9b (the user's answer 6; the manager's N2920): the portal's signal also serves
`campaigns_engaged` - how many of the organisation's campaigns the person ENGAGED with: at least one event
of scoring.constants.ENGAGEMENT_EVENTS, clicked or deeper - the engine's own definition of engaging, the one
that decides the protective credit (engine.score_campaign). An open alone, a report alone, an open and a
report: none; a report after engaging still counts. The portal gave an elevated person a module "after a
phishing failure" whenever their count of SCORED campaigns rose - and a campaign is scored on any event, a
report or an open too (GATE1_PHASE9B.md 6.1): now its sync reacts to this count (portal/app/remediation.py).

Counted from the stored events when the signal is served - no stored column, no migration: the stored
campaign rows cannot tell an engaged campaign from an opened-only one (an open alone has depth 2, a stay of
10 s or less earns none, a report after engaging multiplies the depth by 0.4). The list counts everyone in
ONE grouped query; one person's signal (by email, and the two writes' answers) counts for that person, by
their own index - never the whole organisation's events for one person.
"""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from itertools import count

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

import app.db.base as base
from app.db import models as m
from app.main import app
from app.scoring.constants import ENGAGEMENT_EVENTS
from app.tests.accounts import headers_for

TOKEN = "portal-service-token-engaged-0123456789abcdef"      # a test value, not a secret
OTHER_TOKEN = "portal-service-token-other-0123456789abcdef"
T0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
# By hand, from the engine's definition (constants.py:48-55, engine.score_campaign): every step past
# opening the email engages - a dwell event too, however short (it earns no depth at 10 s or less, but a
# report after it earns no credit); opening and reporting do not.
ENGAGING = ("clicked", "dwell", "field_focus", "typed_no_submit", "submitted", "download", "chatbot_turn",
            "chatbot_disclosure")
NOT_ENGAGING = ("opened", "reported")
_n = count(1)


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


def _email(eid) -> str:
    with base.SessionLocal() as s:
        return s.get(m.Employee, eid).email


def _by_email(client, tid, eid, token=TOKEN) -> dict:
    r = client.get(f"/api/v1/tenants/{tid}/portal/employees/by-email", params={"email": _email(eid)},
                   headers={"X-Portal-Token": token})
    assert r.status_code == 200, r.text
    return r.json()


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


@pytest.mark.parametrize("kinds,engaged", [
    (("opened",), 0),                         # an open alone engages nothing
    (("reported",), 0),                       # a report alone: the protective credit, no failure
    (("opened", "reported"), 0),              # opened, then reported: still nothing engaged
    (("opened", "clicked"), 1),               # a click: engaged
    (("opened", "clicked", "reported"), 1),   # a report after engaging still counts (partial credit only)
    *[((kind,), 1) for kind in ENGAGING],     # each engaging step alone - a 4 s stay too
])
def test_an_open_or_a_report_alone_engages_nothing(client, kinds, engaged):
    """One campaign holding these events counts `engaged` - the same in both reads."""
    tid = _tenant()
    eid = _person(tid)
    _events(tid, _campaign(tid), eid, *kinds)
    assert _by_email(client, tid, eid)["campaigns_engaged"] == engaged
    assert _listed(client, tid) == {eid: engaged}


def test_a_campaign_counts_once_however_deep(client):
    """Campaigns are counted, not events: a click, a field focused and a submission in one campaign is
    one (3 events, 1 campaign); a click in each of two more makes three."""
    tid = _tenant()
    eid = _person(tid)
    _events(tid, _campaign(tid), eid, "opened", "clicked", "field_focus", "submitted")
    assert _by_email(client, tid, eid)["campaigns_engaged"] == 1
    for _ in range(2):
        _events(tid, _campaign(tid), eid, "clicked")
    assert _by_email(client, tid, eid)["campaigns_engaged"] == 3


def test_the_list_gives_each_person_by_emails_count_in_one_query(client):
    """Four people, by hand: Ann engaged with two campaigns (a click then a report; a submission) and only
    opened a third - 2; Bo reported one and opened another - 0; Cy has no events at all - 0; Di clicked
    one - 1. The list says the same as each by-email answer, and reads the events ONCE for everyone (one
    grouped statement - not one per person); one person's answer reads them once too."""
    tid = _tenant()
    ann, bo, cy, di = (_person(tid) for _ in range(4))
    c1, c2, c3 = (_campaign(tid) for _ in range(3))
    _events(tid, c1, ann, "opened", "clicked", "reported")
    _events(tid, c2, ann, "clicked", "submitted")
    _events(tid, c3, ann, "opened")
    _events(tid, c1, bo, "reported")
    _events(tid, c2, bo, "opened")
    _events(tid, c1, di, "clicked")
    expected = {ann: 2, bo: 0, cy: 0, di: 1}
    with _reading_events() as listing:
        assert _listed(client, tid) == expected
    assert len(listing) == 1, listing
    for eid, engaged in expected.items():
        with _reading_events() as one:
            assert _by_email(client, tid, eid)["campaigns_engaged"] == engaged
        assert len(one) == 1, one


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
    assert _by_email(client, acme, ann)["campaigns_engaged"] == 0
    assert _listed(client, acme) == {ann: 0}
    assert _by_email(client, globex, twin, OTHER_TOKEN)["campaigns_engaged"] == 1
    _events(acme, _campaign(acme), ann, "clicked")
    assert _by_email(client, acme, ann)["campaigns_engaged"] == 1
    assert _listed(client, acme) == {ann: 1}


def test_a_deleted_campaign_is_not_counted(client):
    """A campaign deleted in the console (Manage -> Campaigns) takes its events with it
    (manage/campaigns.py): the person clicked in two campaigns - 2; one is deleted - 1."""
    tid = _tenant()
    eid = _person(tid)
    kept, gone = _campaign(tid), _campaign(tid)
    _events(tid, kept, eid, "clicked")
    _events(tid, gone, eid, "clicked", "submitted")
    assert _by_email(client, tid, eid)["campaigns_engaged"] == 2
    r = client.delete(f"/api/v1/tenants/{tid}/manage/campaigns/{gone}", headers=headers_for(client, tid))
    assert r.status_code == 200, r.text
    assert _by_email(client, tid, eid)["campaigns_engaged"] == 1
    assert _listed(client, tid) == {eid: 1}


def test_the_writes_answer_with_the_count_too(client):
    """The portal keeps the floor write's answer as its snapshot (remediation._complete_onboarding,
    _push_missing_floor): both writes answer the signal with the same count as by-email - 1 (a click),
    not 2 (the other campaign was only reported)."""
    tid = _tenant()
    eid = _person(tid)
    _events(tid, _campaign(tid), eid, "clicked")
    _events(tid, _campaign(tid), eid, "reported")
    p, token = f"/api/v1/tenants/{tid}/portal/employees/{eid}", {"X-Portal-Token": TOKEN}
    floor = client.post(f"{p}/risk-floor", json={"value": 35}, headers=token)
    flag = client.post(f"{p}/inperson-flag", json={"on": True, "reason": "x"}, headers=token)
    assert (floor.status_code, flag.status_code) == (200, 200), (floor.text, flag.text)
    assert floor.json()["campaigns_engaged"] == flag.json()["campaigns_engaged"] == 1
    assert _by_email(client, tid, eid)["campaigns_engaged"] == 1


def _reads_of_events(statement, parameters) -> list[str]:
    """The steps of SQLite's plan for the statement that read the events table: "SEARCH
    interaction_events USING INDEX ... (its conditions)" or "SCAN interaction_events" - the whole table
    ("... TABLE interaction_events" before SQLite 3.36)."""
    with base.engine.connect() as conn:
        plan = [row[3] for row in conn.exec_driver_sql("EXPLAIN QUERY PLAN " + statement, parameters)]
    return [step for step in plan if "interaction_events" in step.split()[1:3]]


def test_the_counts_read_the_events_by_index(client):
    """SQLite has no statistics here (nothing runs ANALYZE), so it picks an index by rule: a condition on
    the events' own organisation made it read one person's events through the organisation's index - all
    of the organisation's events, at every by-email answer, once per account per sync (on the 12,000-person
    sample about 214,000 rows each). The count goes by the campaign's organisation instead: one person's
    statement reads only their own events (an index searched on employee_id); the list's searches the
    events by an index too (of the organisation's campaigns); neither scans the table. On the migrated
    schema (fresh_db), the statements exactly as sent."""
    tid = _tenant()
    eid = _person(tid)
    _events(tid, _campaign(tid), eid, "clicked")
    with _reading_events() as one:
        _by_email(client, tid, eid)
    with _reading_events() as listing:
        _listed(client, tid)
    [one], [listed] = one, listing
    one_reads, list_reads = _reads_of_events(*one), _reads_of_events(*listed)
    assert one_reads and all(s.startswith("SEARCH") and "employee_id=" in s for s in one_reads), one_reads
    assert list_reads and all(s.startswith("SEARCH") for s in list_reads), list_reads
