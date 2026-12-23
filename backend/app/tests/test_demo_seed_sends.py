"""The demo seed's sends (Phase 9c, L3 - PLAN_PHASE9C_BUILD.md section 6; decision 32 (2); CP-03; design
calls N3530-N3534; the manager's N3330): backend/scripts/demo_seed.py records a "sent" event for every target
of the demo's made-up history, as a real campaign's and a local run's send do. Beside anything the person did
it scores nothing; for the people who did nothing it is what makes (d) show on the day - an ignored campaign
counts as 0 in the Susceptibility Index's own total, 7 days after its send (D1). The demo database was first
seeded on 20 December 2026, before this part: a later start adds the missing sends, works the scores out
again, and changes nothing else; the start after it adds nothing.

The history is the generator's, with the fixed seed 9302. As its own output gives it (never read from the
seed): eight campaigns, 15 to 149 days before the first seed; 348 (campaign, person) targets, 62 of them -
39 people's - with no event.

Worked out by hand, one person - Zaid Salti, Finance Manager (zaid.salti.19@northwind.example), days before
the first seed:
    the chatbot campaign, 57 days, Tier 1: opened                      CD  2, x 1.4 =  2.8 in the SI
    an attachment campaign, 28 days, Tier 1: opened, clicked, download CD 32, x 1.4 = 44.8 in the SI
    the mixed campaign, 70 days, and a credential campaign, 143 days: nothing - ignored
    w = 0.5 ** (days / 180)
    SI without the sends = (2.8 w57 + 44.8 w28) / (w57 + w28)              = 25.0
    SI with them         = (2.8 w57 + 44.8 w28) / (w57 + w28 + w70 + w143) = 14.0
N days later each w is smaller by the one factor 0.5 ** (N / 180), which cancels while the first sum stays
above the evidence floor of 1 (1.70 on the first day: until about day 138) - so the two figures are the same
on the judges' day, 1 January 2027 (day 12), and weeks later.

Every database here is a scratch file under the run's own temp folder - never the demo's (4.11)."""
import importlib.util
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select, text, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

from app.db import models as m
from app.db.base import Base
from app.scoring.constants import IGNORED_AFTER_DAYS
from app.scoring.service import load_tenant_inputs, score_tenant_from_db
from app.synthetic import generate_dataset

BACKEND = Path(__file__).resolve().parents[2]
ZAID = "zaid.salti.19@northwind.example"
TARGETS = 348                      # the generator's (campaign, person) targets, counted from its output;
SILENT, PEOPLE = 62, 39            # those with no event, and how many people they are
LATER = [12, 45]                   # the judges' day; some weeks after


def _load():
    script = BACKEND / "scripts" / "demo_seed.py"
    spec = importlib.util.spec_from_file_location("demo_seed_for_its_sends", script)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod                 # a dataclass looks its module up
    spec.loader.exec_module(mod)
    return mod


ds = _load()
TID = ds.DEMO_TENANT_ID


@pytest.fixture
def scratch(fresh_db):
    """A session on a new, migrated scratch database of this test's own (conftest's fresh_db)."""
    with sessionmaker(bind=fresh_db, autoflush=False, expire_on_commit=False)() as db:
        yield db


def _ago(days):
    return datetime.now(timezone.utc) - timedelta(days=days)


def _first_part(db, monkeypatch, days=0):
    """The demo database as the seed's first part (L2) made it `days` ago: no send."""
    with monkeypatch.context() as patch:
        patch.setattr(ds, "_add_sends", lambda _db: 0, raising=False)
        ds.seed(db, now=_ago(days))
    assert not _sends(db)


def _sends(db, tid=TID):
    e = m.InteractionEvent
    return db.query(e).filter(e.tenant_id == tid, e.event_type == m.EventType.sent).all()


def _acted(db):
    """The (campaign, person) pairs with an event other than a send."""
    e = m.InteractionEvent
    return {tuple(r) for r in db.execute(select(e.campaign_id, e.employee_id)
                                         .where(e.tenant_id == TID, e.event_type != m.EventType.sent))}


def _only_the_ignored_keep_their_send(db):
    """The sends of the people who did something, taken away: what (d) needs, and no more."""
    acted = _acted(db)
    for send in _sends(db):
        if (send.campaign_id, send.employee_id) in acted:
            db.delete(send)
    db.commit()
    assert len(_sends(db)) == SILENT


def _raw(db):
    """Every table's rows as they are stored."""
    return {t.name: Counter(tuple(r) for r in db.execute(text(f'SELECT * FROM "{t.name}"')))
            for t in Base.metadata.sorted_tables}


def _stored(db, email=ZAID):
    s, e = m.EmployeeScoreRow, m.Employee
    return db.execute(select(s.hrs, s.susceptibility_index, s.summary).join(e, e.id == s.employee_id)
                      .where(e.tenant_id == TID, e.email == email)).one()


# --- which sends -----------------------------------------------------------------------------------------
def test_the_first_seed_records_a_send_for_every_target_of_the_history(scratch):
    """Exactly the generator's targets, once each, at the campaign's own moment - never after the person's
    first event of it, and 15 days old at least, so each ignored one counts from the first day
    (IGNORED_AFTER_DAYS is 7); shaped as the history's other events (no source: Integration's "other")."""
    now = datetime.now(timezone.utc)
    done = ds.seed(scratch, now=now)
    made = generate_dataset(n_employees=60, n_campaigns=8, seed=9302, now=now)
    dated = {c.campaign_id: c.campaign_date for c in made.campaigns}
    address = {e.employee_id: e.email for e in made.employees}
    targets = {(dated[cid], address[eid]) for cid, eid in made.assigned}
    silent = set(made.assigned) - {(ev.campaign_id, ev.employee_id) for ev in made.events}
    assert (len(targets), len(silent), len(set(dated.values()))) == (TARGETS, SILENT, 8)

    c, e = m.Campaign, m.InteractionEvent
    rows = scratch.execute(select(e, c.created_at, m.Employee.email).join(c, c.id == e.campaign_id)
                           .join(m.Employee, m.Employee.id == e.employee_id)
                           .where(e.tenant_id == TID, e.event_type == m.EventType.sent)).all()
    assert len(rows) == TARGETS == scratch.query(m.CampaignTarget).filter_by(tenant_id=TID).count()
    assert {(at, email) for _, at, email in rows} == targets
    first = {}
    for ev in scratch.query(e).filter(e.tenant_id == TID, e.event_type != m.EventType.sent):
        key = ev.campaign_id, ev.employee_id
        first[key] = min(first.get(key, ev.occurred_at), ev.occurred_at)
    assert len(first) == TARGETS - SILENT
    for sent, at, _ in rows:
        assert sent.occurred_at == at <= now - timedelta(days=15) < now - timedelta(days=IGNORED_AFTER_DAYS)
        assert sent.occurred_at <= first.get((sent.campaign_id, sent.employee_id), at)
        assert (sent.value, sent.breached, sent.event_metadata) == (None, None, None)
    assert "sends" in done.added and done.sends == TARGETS
    assert done.interaction_events == len(made.events)      # what people did: no send among them


# --- what they show --------------------------------------------------------------------------------------
@pytest.mark.parametrize("days", [0, *LATER, 90])
def test_one_persons_susceptibility_falls_as_worked_out_by_hand(scratch, monkeypatch, days):
    """The sum in this file's first words, for the first day, the judges' day and later ones."""
    _first_part(scratch, monkeypatch)
    zaid = scratch.query(m.Employee).filter_by(tenant_id=TID, email=ZAID).one()
    born = scratch.execute(select(m.Tenant.created_at).where(m.Tenant.id == TID)).scalar()
    at = born + timedelta(days=days)
    before = score_tenant_from_db(scratch, TID, as_of=at)[0][zaid.id]
    ds.seed(scratch)
    after = score_tenant_from_db(scratch, TID, as_of=at)[0][zaid.id]

    def w(age):
        return 0.5 ** ((age + days) / 180)
    num, own = 2.8 * w(57) + 44.8 * w(28), w(57) + w(28)
    assert own > 1                                               # above the evidence floor
    assert round(num / own, 1) == 25.0 and round(num / (own + w(70) + w(143)), 1) == 14.0
    assert (before.susceptibility_index, after.susceptibility_index) == (25.0, 14.0)
    assert (before.hrs, before.hrs_band) == (after.hrs, after.hrs_band)
    assert "susceptibility 25/100 across 2 campaign(s). " in before.summary
    assert "susceptibility 14/100 across 2 campaign(s) and 2 ignored. " in after.summary


@pytest.mark.parametrize("days", [0, *LATER])
def test_no_hrs_and_no_count_changes_only_the_susceptibility_of_who_ignored_one(scratch, monkeypatch, days):
    """Everyone, at one moment before and after the sends: the HRS, its band, the organisation risk, both
    counts and every campaign score as they were; the Susceptibility Index lower for each person who ignored a
    campaign, as their own weights give it, and the same for everyone else."""
    _first_part(scratch, monkeypatch, days)
    at = datetime.now(timezone.utc)
    before, rows_before = score_tenant_from_db(scratch, TID, as_of=at)
    ds.seed(scratch)
    after, rows_after = score_tenant_from_db(scratch, TID, as_of=at)
    assert rows_after == rows_before and len(rows_before) == TARGETS - SILENT

    dates = dict(scratch.execute(select(m.Campaign.id, m.Campaign.created_at)).all())

    def w(campaign_id):
        return 0.5 ** ((at - dates[campaign_id]).total_seconds() / 86400 / 180)
    acted, ignored = _acted(scratch), Counter()
    for send in _sends(scratch):
        if (send.campaign_id, send.employee_id) not in acted:
            ignored[send.employee_id] += w(send.campaign_id)
    lowered = 0
    for eid, was in before.items():
        now = after[eid]
        assert (now.hrs, now.hrs_band, now.org_risk, now.campaigns_scored, now.campaigns_engaged) \
            == (was.hrs, was.hrs_band, was.org_risk, was.campaigns_scored, was.campaigns_engaged)
        num = sum(cs.campaign_risk_susceptibility * w(cs.campaign_id) for cs in was.campaign_scores)
        own = sum(w(cs.campaign_id) for cs in was.campaign_scores)
        assert now.susceptibility_index == pytest.approx(num / max(own + ignored[eid], 1), abs=0.051)
        if eid in ignored:
            lowered += now.susceptibility_index < was.susceptibility_index
        else:
            assert now.susceptibility_index == was.susceptibility_index
    assert len(ignored) == lowered == PEOPLE


def test_a_send_beside_what_a_person_did_changes_no_score_and_no_line_of_the_explanation(scratch):
    """Every score with a send for everyone equals the score with sends for the ignored alone (the manager's
    N3330) - and so does the explanation the drawer draws, as a live run's will: a campaign with a send and an
    open, a click or a report has the same steps, points and words, no step for the send, and is not among the
    ignored ones."""
    ds.seed(scratch)
    assert len(_sends(scratch)) == TARGETS
    at = datetime.now(timezone.utc)

    def read():
        inputs = load_tenant_inputs(scratch, TID)
        scores, rows = inputs.score(at)
        return (scores, {(eid, cs.campaign_id): cs for eid, cs in rows},
                {eid: inputs.explain(eid, as_of=at) for eid in scores})
    scores, rows, explained = read()
    acted = _acted(scratch)
    _only_the_ignored_keep_their_send(scratch)
    alone, rows_alone, explained_alone = read()
    assert len(scores) == 60 and set(rows) == {(eid, cid) for cid, eid in acted} and rows == rows_alone
    for eid, one in scores.items():
        other = alone[eid]
        assert (one.hrs, one.hrs_band, one.susceptibility_index, one.org_risk, one.campaigns_scored,
                one.campaigns_engaged, one.campaigns_ignored, one.summary) \
            == (other.hrs, other.hrs_band, other.susceptibility_index, other.org_risk, other.campaigns_scored,
                other.campaigns_engaged, other.campaigns_ignored, other.summary)
        x, y = explained[eid], explained_alone[eid]
        assert (x.hrs, x.si, x.average, x.peak, x.peak_campaign_id) == (y.hrs, y.si, y.average, y.peak,
                                                                        y.peak_campaign_id)
        steps, steps_alone = ({c.campaign_id: (c.steps, c.caps, c.report_rule, c.cd, c.r, c.rw)
                               for c in one_of.campaigns} for one_of in (x, y))
        assert steps == steps_alone
        assert all(step.stage != "sent" and "sent" not in step.words.split()
                   for c in x.campaigns for step in c.steps)
        silent = {i.campaign_id for i in x.ignored}
        assert silent == {i.campaign_id for i in y.ignored} and not silent & set(steps)
    assert sum(len(x.ignored) for x in explained.values()) == SILENT


# --- a later start on the demo database made before this part (decision 8 (1); CP-03) --------------------
@pytest.mark.parametrize("days", LATER)
def test_a_later_start_adds_the_missing_sends_and_the_one_after_it_nothing(scratch, monkeypatch, days):
    """The stored scores - what the console shows - rest on the sends at once, with no Recompute pressed:
    worked out again in the same transaction (NIGHTLY_RECOMPUTE is off in the demo). The third start adds
    nothing and stores nothing."""
    _first_part(scratch, monkeypatch, days)
    before, counts = _raw(scratch), {name: sum(rows.values()) for name, rows in _raw(scratch).items()}
    hrs = _stored(scratch).hrs
    assert _stored(scratch).susceptibility_index == 25.0

    done = ds.seed(scratch)
    assert done.added == ["sends"] and done.sends == TARGETS == len(_sends(scratch))
    after = _raw(scratch)
    assert {name: sum(rows.values()) for name, rows in after.items()} \
        == {**counts, "interaction_events": counts["interaction_events"] + TARGETS,
            "audit_log": counts["audit_log"] + 1}
    assert {name for name in before if after[name] != before[name]} \
        == {"interaction_events", "audit_log", "employee_scores", "campaign_scores"}
    assert not before["interaction_events"] - after["interaction_events"]      # every event stays as it was
    stored = _stored(scratch)
    assert stored.susceptibility_index == 14.0 and "and 2 ignored" in stored.summary
    assert stored.hrs == pytest.approx(hrs, abs=0.051)                         # the seconds between the two
    row = scratch.query(m.AuditLog).order_by(m.AuditLog.created_at.desc()).first()
    assert (row.actor, row.action, row.detail) == ("demo-seed", "demo_seed",
                                                   {"added": ["sends"], "sends": TARGETS})

    third = ds.seed(scratch)
    assert third.added == [] and third.sends == 0 and _raw(scratch) == after


def test_a_later_start_adds_only_the_sends_that_are_missing(scratch):
    """Some there already: each of the others once, those there as they are."""
    ds.seed(scratch)
    _only_the_ignored_keep_their_send(scratch)
    before = _raw(scratch)["interaction_events"]
    done = ds.seed(scratch)
    assert done.added == ["sends"] and done.sends == TARGETS - SILENT
    pairs = [(e.campaign_id, e.employee_id) for e in _sends(scratch)]
    assert len(pairs) == len(set(pairs)) == TARGETS
    assert not before - _raw(scratch)["interaction_events"]


def test_a_later_start_leaves_what_the_user_changed(scratch, monkeypatch):
    """What was changed by hand since the first seed stays: a campaign renamed and one deleted, a person
    retitled and one who left (their history gets its sends all the same); an event recorded since stays too -
    a kind this version does not know included - and the send is never dated after it, even where it was dated
    before its campaign (N3534). A local run's people, a campaign made in Manage and another organisation's
    history get none."""
    _first_part(scratch, monkeypatch, 12)
    c, t = m.Campaign, m.CampaignTarget
    oldest, second, *_, newest = scratch.query(c).filter_by(tenant_id=TID).order_by(c.created_at).all()
    targets = {(x.campaign_id, x.employee_id) for x in scratch.query(t)}
    silent = targets - _acted(scratch)
    newest.name = "Renamed by hand"
    deleted = second.id
    for model in (m.CampaignScoreRow, m.InteractionEvent, m.CampaignTarget):
        scratch.query(model).filter_by(campaign_id=deleted).delete()
    scratch.delete(second)
    left_id, retitled_id, answered_id, unknown_id = sorted(e for cid, e in silent if cid == oldest.id)[:4]
    scratch.get(m.Employee, left_id).active = False
    scratch.get(m.Employee, retitled_id).job_title = "Chief of Something Else"
    early = oldest.created_at - timedelta(hours=2)
    scratch.add(m.InteractionEvent(tenant_id=TID, campaign_id=oldest.id, employee_id=answered_id,
                                   event_type=m.EventType.opened, occurred_at=early))
    scratch.add(m.InteractionEvent(tenant_id=TID, campaign_id=oldest.id, employee_id=answered_id,
                                   event_type=m.EventType.clicked, occurred_at=_ago(1)))
    unknown = m.InteractionEvent(tenant_id=TID, campaign_id=oldest.id, employee_id=unknown_id,
                                 event_type=m.EventType.opened, occurred_at=_ago(1))
    scratch.add(unknown)
    scratch.flush()
    scratch.execute(text("UPDATE interaction_events SET event_type = 'bounced' WHERE id = :i"),
                    {"i": unknown.id})
    # a run not sent yet, and one whose row is older than the organisation (a clock that was moved back)
    for name, at in (("A run", _ago(0)), ("A run, the clock back", _ago(200))):
        run = c(tenant_id=TID, name=name, tier=1, attack_vector=m.AttackVector.link_only, created_at=at)
        scratch.add(run)
        scratch.flush()
        scratch.add(m.SimRun(campaign_id=run.id, tenant_id=TID, created_by="admin@northwind.example"))
        scratch.add(t(tenant_id=TID, campaign_id=run.id, employee_id=left_id, effective_tier=1,
                      assigned_vector=m.AttackVector.link_only))
    # a campaign made in Manage since; another organisation's old one
    other = m.Tenant(name="Another organisation", created_at=_ago(0))
    scratch.add(other)
    scratch.flush()
    theirs = m.Employee(tenant_id=other.id, full_name="A B", email="a.b@another.example", department="HR",
                        job_title="Clerk")
    scratch.add(theirs)
    scratch.flush()
    for tid, person, at in ((TID, left_id, _ago(9)), (other.id, theirs.id, _ago(60))):
        campaign = c(tenant_id=tid, name="By hand", tier=1, attack_vector=m.AttackVector.link_only,
                     status=m.CampaignStatus.completed, created_at=at)
        scratch.add(campaign)
        scratch.flush()
        scratch.add(t(tenant_id=tid, campaign_id=campaign.id, employee_id=person, effective_tier=1,
                      assigned_vector=m.AttackVector.link_only))
    scratch.commit()
    before = _raw(scratch)

    assert ds.seed(scratch).added == ["sends"]
    dates = dict(scratch.execute(select(c.id, c.created_at)).all())
    expected = {(cid, eid): dates[cid] for cid, eid in targets if cid != deleted}
    assert (oldest.id, left_id) in expected and (oldest.id, unknown_id) in expected
    expected[oldest.id, answered_id] = early
    sends = [((e.campaign_id, e.employee_id), e.occurred_at) for e in _sends(scratch)]
    assert len(sends) == len(expected) and dict(sends) == expected
    assert not _sends(scratch, other.id)
    after = _raw(scratch)
    assert {name for name in before if after[name] != before[name]} \
        == {"interaction_events", "audit_log", "employee_scores", "campaign_scores"}
    assert not before["interaction_events"] - after["interaction_events"]
    assert ds.seed(scratch).added == [] and _raw(scratch) == after


# --- two starts at once -------------------------------------------------------------------------------------
@pytest.mark.parametrize("made", [False, True], ids=["a new demo database", "a later start"])
def test_a_start_holds_the_databases_write_lock_before_it_looks(scratch, fresh_db, monkeypatch, made):
    """Start-Demo.bat double-clicked twice: no rule of the database keeps two equal sends apart, so a start
    takes SQLite's write lock before it looks at what is missing - the other waits, then finds nothing
    missing (N3532). On a new database too, where the lock's UPDATE meets no row."""
    if made:
        _first_part(scratch, monkeypatch, 12)
    second = create_engine(fresh_db.url, connect_args={"timeout": 0.05})
    met, there = [], ds._organisation_there

    def look(db):
        with second.connect() as conn, pytest.raises(OperationalError, match="locked"):
            conn.exec_driver_sql("BEGIN IMMEDIATE")
        met.append(True)
        return there(db)
    monkeypatch.setattr(ds, "_organisation_there", look)
    try:
        added = ds.seed(scratch).added
        assert met == [True] and "sends" in added and ("organisation" in added) is not made
        with second.connect() as conn:                       # let go at its end
            conn.exec_driver_sql("BEGIN IMMEDIATE")
            conn.rollback()
    finally:
        second.dispose()


# --- all or nothing; what it says -------------------------------------------------------------------------
@pytest.mark.parametrize("breaks", ["score_tenant_from_db", "persist_scores"])
def test_a_later_start_whose_scoring_fails_adds_no_send(scratch, monkeypatch, breaks):
    """One transaction: the sends and the scores that rest on them, or neither - the next start adds both."""
    _first_part(scratch, monkeypatch, 12)
    before = _raw(scratch)

    def broken(*_a, **_k):
        raise RuntimeError("scoring broke")
    with monkeypatch.context() as patch:
        patch.setattr(ds, breaks, broken)
        with pytest.raises(RuntimeError, match="scoring broke"):
            ds.seed(scratch)
    assert _raw(scratch) == before
    assert ds.seed(scratch).added == ["sends"]


def test_a_start_that_adds_no_send_leaves_the_stored_scores(scratch):
    """The scores are worked out again only for what they rest on: a later start that adds another part - the
    profile - stores no score."""
    ds.seed(scratch, now=_ago(12))
    scratch.query(m.CompanyProfile).filter_by(tenant_id=TID).delete()
    scratch.execute(update(m.EmployeeScoreRow).values(hrs=1.5))
    scratch.commit()
    assert ds.seed(scratch).added == ["profile"]
    assert set(scratch.execute(select(m.EmployeeScoreRow.hrs)).scalars()) == {1.5}


def test_the_start_says_the_sends_it_added(scratch, monkeypatch, capsys):
    """Start-Demo.bat's window: on a new demo database beside the organisation, on a later start alone - and
    then that the scores were worked out again."""
    path = Path("demo") / ds.DEMO_DB_NAME
    ds._say(path, ds.seed(scratch))
    first = capsys.readouterr().out
    n = scratch.execute(select(func.count()).select_from(m.InteractionEvent)).scalar()
    assert f"{n - TARGETS} interaction events and their scores" in first
    assert f"added {TARGETS} sends" in first and "again" not in first
    # never "has a lower one": for somebody whose index is 0, or whose campaigns are few and old, it stays
    # (test_what_the_upgrade_does_to_the_index.py)
    assert "who did nothing with one can have a lower Susceptibility Index for it" in first
    scratch.query(m.InteractionEvent).filter_by(event_type=m.EventType.sent).delete()
    scratch.commit()
    ds._say(path, ds.seed(scratch))
    later = capsys.readouterr().out
    assert f"added {TARGETS} sends" in later and "worked its scores out again" in later
    assert "added the demo organisation" not in later and "nothing was missing" not in later
    ds._say(path, ds.seed(scratch))
    assert "nothing was missing" in capsys.readouterr().out
