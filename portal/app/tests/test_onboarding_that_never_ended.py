"""The final security review's po-app-10: an onboarding whose end was lost, or that had no module, never
ended. The pass is saved, then the server stops before the person is marked onboarded: passing again changes
nothing. Or the onboarding module was retired when they signed up: nothing to do, for good. PhishAwareness
never got the baseline floor either, so they read 0 / Low.

The sync looks at everybody whose onboarding is not over: all done, it ends; none given, the active modules
are given now; no module there is, they wait and the sync's answer says so."""
import logging
from datetime import datetime, timedelta, timezone

import pytest

import app.db as dbm
from app import models as m
from app import pa_client as pa
from app import remediation as rem
from app.tests.accounts import employee, make_employee, sign_in
from app.tests.conftest import auth, complete_assignment

ANN = "ann@acme.test"


def _sync(later=timedelta(hours=1)) -> dict:
    """A sync an hour from now: the request that ended (or should have ended) an onboarding is over."""
    with dbm.SessionLocal() as db:
        return rem.sync_all(db, datetime.now(timezone.utc) + later)


def _actions(out) -> list:
    return out["results"][0]["actions"]


def _ann() -> m.PortalUser:
    with dbm.SessionLocal() as db:
        return db.query(m.PortalUser).filter_by(email=ANN).one()


def _set(**values):
    with dbm.SessionLocal() as db:
        user = db.query(m.PortalUser).filter_by(email=ANN).one()
        for name, value in values.items():
            setattr(user, name, value)
        db.commit()


def _onboarding(active: bool):
    with dbm.SessionLocal() as db:
        db.query(m.Module).filter_by(kind=m.KIND_ONBOARDING).update({"active": active})
        db.commit()


def _given() -> list[tuple]:
    with dbm.SessionLocal() as db:
        return [(a.reason, a.status) for a in db.query(m.Assignment)]


def _all_done():
    """The last pass was saved, what follows it was not."""
    with dbm.SessionLocal() as db:
        db.query(m.Assignment).filter_by(reason=m.REASON_ONBOARDING).update(
            {"status": "completed", "completed_at": m._now()})
        db.commit()


@pytest.fixture
def floors(fake_pa, monkeypatch):
    """Every floor written to PhishAwareness: each write recomputes a whole organisation."""
    seen, real = [], fake_pa.set_risk_floor
    monkeypatch.setattr(pa, "set_risk_floor",
                        lambda db, pid, value: seen.append(value) or real(db, pid, value))
    return seen


def test_an_end_that_was_lost_is_made_good_by_the_next_sync(client, fake_pa, floors, monkeypatch):
    """The review's own case: the module is saved as passed, the next step fails."""
    tok = employee(client, fake_pa, ANN)["session"]
    a = next(x for x in client.get("/api/portal/assignments", headers=auth(tok)).json()
             if x["module"]["kind"] == "onboarding")

    def stopped(db, user, assignment):
        raise RuntimeError("the server stopped here")
    real = rem.on_module_completed
    monkeypatch.setattr(rem, "on_module_completed", stopped)
    with pytest.raises(RuntimeError):
        complete_assignment(client, tok, a["id"], a["module"]["key"], a["module"]["min_seconds"])
    monkeypatch.setattr(rem, "on_module_completed", real)
    assert _given() == [("onboarding", "completed")] and _ann().status == m.STATUS_ONBOARDING

    assert _actions(_sync()) == ["onboarding_ended", "floor_pushed"]
    assert _ann().status == m.STATUS_ACTIVE and _ann().onboarded_at is not None
    assert floors == [35.0] and fake_pa.emps[ANN]["risk_floor"] == 35.0        # once
    assert _actions(_sync()) == [] and floors == [35.0]


def test_an_end_that_is_only_just_being_made_is_left_to_its_request(client, fake_pa, floors):
    """The request saves the pass, then marks her onboarded and writes the floor (a whole recompute): a sync
    in between must not do the same beside it."""
    make_employee(fake_pa, ANN)
    _all_done()
    assert _actions(_sync(timedelta(minutes=4))) == [] and floors == [] and _ann().onboarded_at is None
    assert "onboarding_ended" in _actions(_sync(timedelta(minutes=6)))


@pytest.mark.parametrize("passed", [True, False])
def test_an_onboarding_module_given_by_hand_counts(client, fake_pa, floors, passed):
    """The way out an administrator tries first: the page's "Assign" sends the reason "manual"."""
    _onboarding(active=False)
    uid = make_employee(fake_pa, ANN)
    with dbm.SessionLocal() as db:
        module = m.Module(key="our-own", title="Our own", kind=m.KIND_ONBOARDING, lesson_html="x")
        db.add(module)
        db.flush()
        db.add(m.Assignment(user_id=uid, module_id=module.id, reason=m.REASON_MANUAL,
                            **({"status": "completed", "completed_at": m._now()} if passed else {})))
        db.commit()
    assert _actions(_sync()) == (["onboarding_ended", "floor_pushed"] if passed else [])
    assert len(_given()) == 1


def test_a_module_made_later_reaches_who_had_none(client, fake_pa, floors):
    _onboarding(active=False)
    make_employee(fake_pa, ANN)
    assert _given() == []
    out = _sync()
    assert _actions(out) == ["no_onboarding_module"] and _given() == []
    assert _ann().status == m.STATUS_ONBOARDING and _ann().onboarded_at is None and floors == []
    _onboarding(active=True)
    assert _actions(_sync()) == ["onboarding_given"] and _given() == [("onboarding", "assigned")]
    assert _actions(_sync()) == [] and _given() == [("onboarding", "assigned")]          # once
    tok = sign_in(client, ANN)["session"]
    [a] = client.get("/api/portal/assignments", headers=auth(tok)).json()
    r = complete_assignment(client, tok, a["id"], a["module"]["key"], a["module"]["min_seconds"])
    assert r.json()["user"]["status"] == "active" and floors == [35.0]


def _passes_to_noor(fake_pa):
    """Ann finished her onboarding; her address has another person's record now."""
    _all_done()
    _set(onboarded_at=m._now() - timedelta(days=9), status=m.STATUS_ACTIVE, full_name="Ann Smith")
    fake_pa.emps[ANN].update(employee_id="pa-noor", full_name="Noor Newcomer", risk_floor=None)


def test_the_onboarding_of_the_person_before_is_not_the_new_persons(client, fake_pa, floors):
    """People-4 (N3849): no onboarding module is active when the address changes hands. Ann's finished one
    made Noor a trained employee, and a module made later never reached her."""
    make_employee(fake_pa, ANN)
    _passes_to_noor(fake_pa)
    _onboarding(active=False)
    for later in (timedelta(0), timedelta(hours=1)):
        out = _sync(later)
        assert "no_onboarding_module" in _actions(out) and out["no_onboarding_module"] == 1
        assert _ann().status == m.STATUS_ONBOARDING and _ann().onboarded_at is None and floors == []
    _onboarding(active=True)
    assert _actions(_sync()) == ["onboarding_given"]


def test_nor_does_another_module_of_the_new_persons_end_it(client, fake_pa, floors):
    """The same by the other way: whatever Noor finishes, "all of her onboarding" was Ann's."""
    uid = make_employee(fake_pa, ANN)
    _passes_to_noor(fake_pa)
    _onboarding(active=False)
    _sync(timedelta(0))
    with dbm.SessionLocal() as db:
        user = db.get(m.PortalUser, uid)
        a = m.Assignment(user_id=uid, reason=m.REASON_FAILURE, status="completed", completed_at=m._now(),
                         module_id=db.query(m.Module).filter_by(kind=m.KIND_REMEDIATION).first().id)
        db.add(a)
        db.commit()
        rem.on_module_completed(db, user, a)
    assert _ann().onboarded_at is None and floors == []


def test_her_own_onboarding_counts_whatever_the_clock_did(client, fake_pa, floors):
    """The address changed hands while the server's clock was a month ahead; it is right again when Noor
    finishes: her onboarding is not taken for one of the person before."""
    uid = make_employee(fake_pa, ANN)
    _passes_to_noor(fake_pa)
    _sync(timedelta(0))
    with dbm.SessionLocal() as db:
        db.query(m.PortalAuditLog).filter_by(action="account_reset_new_record").update(
            {"at": m._now() + timedelta(days=30)})
        [a] = db.query(m.Assignment).filter_by(user_id=uid, status="assigned")
        a.status, a.completed_at = "completed", m._now()
        db.commit()
        rem.on_module_completed(db, db.get(m.PortalUser, uid), a)
    assert _ann().status == m.STATUS_ACTIVE and floors == [35.0]


def test_the_administrator_is_told_that_somebody_waits(client, fake_pa, monkeypatch, caplog):
    """Nobody is called trained who had no training: they wait, and it is said."""
    monkeypatch.setattr(logging.getLogger("app"), "propagate", True)
    _onboarding(active=False)
    make_employee(fake_pa, ANN)
    make_employee(fake_pa, "bob@acme.test")
    out = _sync()
    assert (out["no_onboarding_module"], out["changed"]) == (2, 0)
    [line] = {r.getMessage() for r in caplog.records if "wait for an onboarding" in r.getMessage()}
    assert line.startswith("sync: 2 people wait for an onboarding") and "acme.test" not in line
    _onboarding(active=True)
    assert _sync()["no_onboarding_module"] == 0


def test_a_module_open_meanwhile_makes_it_remediation(client, fake_pa):
    uid = make_employee(fake_pa, ANN)
    with dbm.SessionLocal() as db:
        module = db.query(m.Module).filter_by(kind=m.KIND_REMEDIATION).first()
        db.add(m.Assignment(user_id=uid, module_id=module.id, reason=m.REASON_POLICY))
        db.commit()
    _all_done()
    assert "onboarding_ended" in _actions(_sync())
    assert _ann().status == m.STATUS_REMEDIATION


def test_somebody_flagged_during_it_ends_it_too(client, fake_pa):
    """FLAGGED hid the onboarding: its end was never looked for, and no floor pushed."""
    make_employee(fake_pa, ANN)
    fake_pa.set_state(ANN, hrs=80, campaigns=2, engaged=1)
    _set(status=m.STATUS_FLAGGED, inperson_escalated=True, last_hrs=80.0, last_band="Critical",
         last_campaigns_scored=2, last_campaigns_engaged=1)
    _all_done()
    assert {"onboarding_ended", "floor_pushed"} <= set(_actions(_sync()))
    assert _ann().status == m.STATUS_FLAGGED and _ann().onboarded_at is not None


def test_an_unconfirmed_account_still_pushes_no_floor(client, fake_pa, floors):
    """The rule of audit H3 and review S3 holds on this way too: somebody else may have made the account."""
    make_employee(fake_pa, ANN)
    _set(confirmed_at=None)
    _all_done()
    assert _actions(_sync()) == ["onboarding_ended"] and floors == []


@pytest.mark.parametrize("case", ["half done", "done before", "left"])
def test_the_others_are_left_as_they_are(client, fake_pa, floors, case):
    uid = make_employee(fake_pa, ANN)
    fake_pa.emps[ANN]["risk_floor"] = 35.0
    if case == "half done":
        with dbm.SessionLocal() as db:
            module = db.query(m.Module).filter_by(kind=m.KIND_REMEDIATION).first()
            db.add(m.Assignment(user_id=uid, module_id=module.id, reason=m.REASON_ONBOARDING,
                                status="completed"))
            db.commit()
    if case == "done before":                       # another onboarding module, made after hers was over
        _all_done()
        _set(status=m.STATUS_ACTIVE, onboarded_at=datetime(2026, 1, 1, tzinfo=timezone.utc))
        with dbm.SessionLocal() as db:
            db.add(m.Module(key="onboarding-2", title="More", kind=m.KIND_ONBOARDING, lesson_html="x"))
            db.commit()
    if case == "left":
        _all_done()
        fake_pa.emps[ANN]["active"] = False
    given, before = _given(), _ann().onboarded_at
    actions = _actions(_sync())
    assert not [a for a in actions if "onboarding" in a]
    assert _given() == given and _ann().onboarded_at == before and floors == []


# --- two looks at one moment (py-8's rule, for this look too) ------------------------------------
@pytest.mark.parametrize("meanwhile", ["ended", "given"])
def test_what_another_request_did_meanwhile_is_seen(client, fake_pa, floors, file_db, monkeypatch, meanwhile):
    """The person is held before the sync looks at their onboarding, so it sees what another request saved
    while it asked PhishAwareness: an end that was made, or a module an administrator gave by hand."""
    _onboarding(active=meanwhile == "ended")
    uid = make_employee(fake_pa, ANN)
    ended = datetime(2026, 12, 1, tzinfo=timezone.utc)
    if meanwhile == "ended":
        _all_done()
    _onboarding(active=True)
    real, seen = rem._hold, []

    def hold(db, user):
        if not seen:                                        # the other request is a moment faster
            seen.append(1)
            with dbm.SessionLocal() as other:
                if meanwhile == "ended":
                    other.get(m.PortalUser, uid).onboarded_at = ended
                    other.get(m.PortalUser, uid).status = m.STATUS_ACTIVE
                else:
                    module = m.Module(key="our-own", title="Our own", kind=m.KIND_ONBOARDING, lesson_html="x")
                    other.add(module)
                    other.flush()
                    other.add(m.Assignment(user_id=uid, module_id=module.id, reason=m.REASON_MANUAL))
                other.commit()
        real(db, user)
    monkeypatch.setattr(rem, "_hold", hold)
    actions = _actions(_sync())
    assert seen and not [a for a in actions if a.startswith("onboarding")]
    if meanwhile == "ended":
        assert (_ann().onboarded_at, _ann().status) == (ended, m.STATUS_ACTIVE)
    else:
        assert _given() == [("manual", "assigned")]


def test_nobody_who_is_through_is_held(client, fake_pa, monkeypatch):
    """The hold is the database's one write lock: a sync takes it for who still has an onboarding, not for
    all."""
    make_employee(fake_pa, ANN)
    _set(status=m.STATUS_ACTIVE, onboarded_at=datetime(2026, 1, 1, tzinfo=timezone.utc))
    fake_pa.emps[ANN]["risk_floor"] = 35.0
    monkeypatch.setattr(rem, "_hold", lambda db, user: pytest.fail("held"))
    assert _actions(_sync()) == []


def test_somebody_without_a_score_yet_is_helped_too(client, fake_pa, floors):
    """A new person has no score before PhishAwareness's first recompute (py-1): they are who this is for."""
    make_employee(fake_pa, ANN)
    _all_done()
    assert fake_pa.get_by_email(None, ANN)["scored"] is False
    assert _actions(_sync()) == ["onboarding_ended", "floor_pushed"] and floors == [35.0]
