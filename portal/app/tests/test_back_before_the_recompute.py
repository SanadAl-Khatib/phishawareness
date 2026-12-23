"""The final security review's py-1, the portal's half: somebody who came back after leave was read as safe.
PhishAwareness drops the score of a person who left and stores one again at its next recompute; a sync in
between heard "active, 0 / Low, nothing engaged", kept that, cleared the in-person mark there - and after the
recompute the old score looked like a new phishing failure: a module for nothing.

The signal's `scored` says whether there is a score. Without one the portal keeps what it last knew and judges
nothing. (backend/app/tests/test_portal_scored.py shows that PhishAwareness answers as the fake here does.)"""
from datetime import datetime, timedelta, timezone

import pytest

import app.db as dbm
from app import models as m
from app import pa_client as pa
from app import remediation as rem
from app.tests.accounts import make_employee

ANN = "ann@acme.test"
DAY0 = datetime(2026, 11, 1, 9, 0, tzinfo=timezone.utc)
DAY = timedelta(days=1)


@pytest.fixture
def ann(client, fake_pa):
    """Ann: onboarded, High for 31 days, marked for in-person awareness (ticketing is off)."""
    uid = make_employee(fake_pa, ANN)
    _set(onboarded_at=DAY0 - DAY, status=m.STATUS_ACTIVE)
    fake_pa.emps[ANN]["risk_floor"] = 35.0
    fake_pa.set_state(ANN, hrs=56.7, campaigns=3, engaged=3)
    _sync(DAY0)
    with dbm.SessionLocal() as db:                       # the module of that failure is done
        for a in db.query(m.Assignment).filter_by(user_id=uid):
            a.status = "completed"
        db.query(m.PortalUser).one().status = m.STATUS_ACTIVE
        db.commit()
    assert "inperson_escalated" in _sync(DAY0 + 31 * DAY)
    assert fake_pa.emps[ANN]["needs_inperson_awareness"] is True
    return uid


def _set(**values):
    with dbm.SessionLocal() as db:
        user = db.query(m.PortalUser).filter_by(email=ANN).one()
        for name, value in values.items():
            setattr(user, name, value)
        db.commit()


def _sync(now) -> list:
    with dbm.SessionLocal() as db:
        return rem.sync_all(db, now)["results"][0]["actions"]


def _ann() -> m.PortalUser:
    with dbm.SessionLocal() as db:
        return db.query(m.PortalUser).filter_by(email=ANN).one()


def _kept():
    user = _ann()
    return user.last_hrs, user.last_band, user.last_campaigns_scored, user.last_campaigns_engaged


def _open_modules() -> list[str]:
    with dbm.SessionLocal() as db:
        return [a.reason for a in db.query(m.Assignment).filter(m.Assignment.status != "completed")]


def _away(fake_pa, now):
    """Her directory account is disabled, the night's recompute drops her score, the portal hears it."""
    fake_pa.emps[ANN]["active"] = False
    fake_pa.recompute()
    assert _sync(now) == ["departed"]


def test_the_reviews_sequence_keeps_the_mark_and_gives_no_module(ann, fake_pa):
    old = _kept()
    _away(fake_pa, DAY0 + 40 * DAY)
    fake_pa.emps[ANN]["active"] = True                                        # back, not recomputed yet
    assert fake_pa.get_by_email(None, ANN)["scored"] is False
    assert _sync(DAY0 + 60 * DAY) == ["returned"]
    assert _kept() == old == (56.7, "High", 3, 3)
    assert fake_pa.emps[ANN]["needs_inperson_awareness"] is True
    assert _ann().inperson_escalated and _ann().status == m.STATUS_FLAGGED  # a marked person is shown as one
    assert _sync(DAY0 + 60 * DAY + timedelta(minutes=5)) == []
    fake_pa.recompute()                                                     # the old score again: nothing new
    assert _sync(DAY0 + 61 * DAY) == []
    assert _kept() == old and _open_modules() == [] and _ann().status == m.STATUS_FLAGGED


def test_what_she_does_after_it_still_counts(ann, fake_pa):
    _away(fake_pa, DAY0 + 40 * DAY)
    fake_pa.emps[ANN]["active"] = True
    _sync(DAY0 + 60 * DAY)
    fake_pa.recompute()
    fake_pa.set_state(ANN, hrs=70, campaigns=4, engaged=4)                    # a new click
    assert [a.split(":")[0] for a in _sync(DAY0 + 61 * DAY)] == ["remediation"]


def test_a_lower_score_after_the_recompute_clears_the_mark(ann, fake_pa):
    """The mark was kept for want of a score, not for good."""
    _away(fake_pa, DAY0 + 40 * DAY)
    fake_pa.emps[ANN]["active"] = True
    _sync(DAY0 + 60 * DAY)
    fake_pa.recompute()
    fake_pa.set_state(ANN, hrs=12)
    assert _sync(DAY0 + 61 * DAY) == ["inperson_cleared"]
    assert _ann().status == m.STATUS_ACTIVE and not _ann().inperson_escalated


@pytest.mark.parametrize("reason,onboarded,status", [(m.REASON_POLICY, True, m.STATUS_REMEDIATION),
                                                     (m.REASON_ONBOARDING, False, m.STATUS_ONBOARDING)])
def test_a_cleared_mark_leaves_what_is_still_to_do(ann, fake_pa, reason, onboarded, status):
    """Before, a returner with a module open was REMEDIATION and stayed it; FLAGGED must not lose that."""
    with dbm.SessionLocal() as db:
        module = db.query(m.Module).first()
        db.add(m.Assignment(user_id=ann, module_id=module.id, reason=reason))
        if not onboarded:
            db.query(m.PortalUser).one().onboarded_at = None
        db.commit()
    _away(fake_pa, DAY0 + 40 * DAY)
    fake_pa.emps[ANN]["active"] = True
    _sync(DAY0 + 60 * DAY)
    assert _ann().status == m.STATUS_FLAGGED
    fake_pa.recompute()
    fake_pa.set_state(ANN, hrs=12)
    _sync(DAY0 + 61 * DAY)
    assert _ann().status == status


@pytest.mark.parametrize("says", ["nothing", None, "no", 0])
def test_an_older_phishawareness_is_believed(ann, fake_pa, monkeypatch, says):
    """Only a clear False is "no score": without the key the answer counts as one, as every sync took it."""
    real = fake_pa.get_by_email

    def older(db, email):
        record = real(db, email)
        del record["scored"]
        return record if says == "nothing" else {**record, "scored": says}
    monkeypatch.setattr(pa, "get_by_email", older)
    fake_pa.set_state(ANN, hrs=12)
    assert _sync(DAY0 + 40 * DAY) == ["inperson_cleared"]
    assert _kept()[:2] == (12.0, "Low")


def test_an_unscored_person_is_still_followed(ann, fake_pa):
    """Who she is, and that the portal heard of her, do not wait for a score."""
    _away(fake_pa, DAY0 + 40 * DAY)
    fake_pa.emps[ANN].update(active=True, department="Legal")
    _sync(DAY0 + 60 * DAY)
    fake_pa.emps[ANN]["department"] = "Board"
    now = DAY0 + 60 * DAY + timedelta(minutes=5)
    _sync(now)
    assert (_ann().department, _ann().last_synced_at) == ("Board", now)


def test_a_missing_floor_is_pushed_and_its_answer_is_a_score(ann, fake_pa):
    """The floor's write recomputes the organisation, so its answer is her old score: kept, no new failure."""
    _away(fake_pa, DAY0 + 40 * DAY)
    fake_pa.emps[ANN].update(active=True, risk_floor=None)
    assert _sync(DAY0 + 60 * DAY) == ["returned", "floor_pushed"]
    assert _kept() == (56.7, "High", 3, 3) and _open_modules() == []


def test_a_write_answered_without_a_score_changes_no_score(ann, fake_pa, monkeypatch):
    """She left while the floor was written: the answer is 0 / Low and no score. Kept, it would make her old
    one a new failure when she is back."""
    fake_pa.emps[ANN]["risk_floor"] = None
    real = fake_pa.set_risk_floor

    def left_meanwhile(db, pid, value):
        fake_pa.emps[ANN]["active"] = False
        return real(db, pid, value)
    monkeypatch.setattr(pa, "set_risk_floor", left_meanwhile)
    assert "floor_pushed" in _sync(DAY0 + 40 * DAY)
    assert _kept() == (56.7, "High", 3, 3)
