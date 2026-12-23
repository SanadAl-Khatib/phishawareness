"""The final security review's po-app-2: when an address went to somebody new, the old person's portal account
became the new person's, and the old password and authenticator opened it: Ann, who had left, read the new
Ann's name, department and risk.

An account changes hands in two ways: a closed account opens again (a directory gives the new hire the SAME
staff record, so the portal cannot tell them from the same person coming back), or the address has another
staff record with another name. In both, nothing that was set up until then opens the account: the password
is set aside, two-step sign-in is reset, every sign-in ends. Whoever reads the mailbox now gets in with
"Forgot password?". With another record the onboarding starts again too.

Another record with the SAME name is the same person: a roster emptied and imported again gives everybody a
new record, and must lock nobody out (N3830). What the rule costs is tested as well: a person who really
comes back needs a new password and authenticator, and loses nothing else."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import app.db as dbm
from app import models as m
from app import pa_client as pa
from app import remediation as rem
from app import security
from app.accounts import devices, links, mfa, signup
from app.config import settings
from app.mail import mailer, outbox
from app.main import app
from app.tests.accounts import (
    admin_sign_in,
    choose_password,
    make_employee,
    password_step,
    recovery_codes_for,
    secret_of,
    sign_in,
    step_headers,
)
from app.tests.conftest import auth

pytestmark = pytest.mark.usefixtures("file_db")
ANN, BOB, CAT = "ann@acme.test", "bob@acme.test", "cat@acme.test"
NEW = "Lantern-Orchid-Quarry-58"
PORTAL = "https://portal.example.test"
T0 = datetime(2026, 12, 1, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def mail_env(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "ENV", "development")
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    monkeypatch.setattr(settings, "MAIL_OUTBOX_DIR", str(tmp_path / "outbox"))
    monkeypatch.setattr(settings, "PORTAL_URL", PORTAL)
    monkeypatch.setattr(signup, "_noticed", {})


@pytest.fixture
def three(client, fake_pa):
    """Ann, Bob and Cat: onboarded, a policy read, a device known."""
    ids = {}
    for who in (ANN, BOB, CAT):
        ids[who] = uid = make_employee(fake_pa, who, full_name=who[:3].title() + " Smith")
        with dbm.SessionLocal() as db:
            user = db.get(m.PortalUser, uid)
            user.onboarded_at, user.status = T0, m.STATUS_ACTIVE
            for a in db.query(m.Assignment).filter_by(user_id=uid):
                a.status, a.completed_at, a.best_score = "completed", T0, 1.0
            policy = db.query(m.Policy).first()
            db.add(m.PolicyAck(policy_id=policy.id, user_id=uid, acknowledged_at=T0))
            db.add(m.PortalDevice(user_id=uid, cookie_hash=devices.hashlib.sha256(who.encode()).hexdigest(),
                                  ua_family="Firefox", ip_prefix="198.51.100.0/24"))
            db.commit()
        fake_pa.emps[who]["risk_floor"] = 35.0
    return ids


def _sync(now=None) -> dict:
    with dbm.SessionLocal() as db:
        return rem.sync_all(db, now)


def _actions(out, who=ANN) -> list:
    return next(r["actions"] for r in out["results"] if r["email"] == who)


def _user(who=ANN) -> m.PortalUser:
    with dbm.SessionLocal() as db:
        return db.query(m.PortalUser).filter_by(email=who).one()


def _count(model, uid) -> int:
    with dbm.SessionLocal() as db:
        return db.query(model).filter_by(user_id=uid).count()


def _mails(to=ANN) -> list[dict]:
    assert signup.wait_until_done(10) and mailer.wait_until_sent(10)
    return [x for x in (outbox.read(y["id"]) for y in outbox.list_messages()) if x["to"] == to]


def _by_the_mailbox(who=ANN, password=NEW) -> dict:
    """"Forgot password?", the link in the mailbox, a new password, a new authenticator."""
    browser = TestClient(app)
    assert browser.post("/api/portal/auth/forgot", json={"email": who}).status_code == 202
    link = [x for x in _mails(who) if "Reset" in x["subject"]][-1]["body"]
    token = link.split(f"{PORTAL}/#link=")[1].split()[0]
    r = browser.post("/api/portal/account/link/complete", json={"token": token, "password": password})
    assert r.status_code == 200, r.text
    begun = password_step(browser, who, password)
    assert begun.json()["next"] == "set_up"                       # no authenticator of anybody's
    del begun
    return sign_in(browser, who, password)


def _another_record(fake_pa, who=ANN, **now):
    """The address has another staff record, somebody new's: their name is another one."""
    _imported_again(fake_pa, who, **{"full_name": "Noor Newcomer", **now})


def _imported_again(fake_pa, who=ANN, **now):
    """The address has another staff record, of the same person: the roster was made anew."""
    fake_pa.emps[who] = {**fake_pa.emps[who], "employee_id": f"pa-new-{who}", "risk_floor": None, **now}


def _closed(fake_pa, who=ANN):
    fake_pa.emps[who]["active"] = False
    _sync()
    assert _user(who).status == m.STATUS_DEPARTED
    fake_pa.emps[who]["active"] = True


def _nothing_old_opens_it(who, uid, session, codes):
    assert TestClient(app).get("/api/portal/me", headers=auth(session)).status_code == 401
    assert password_step(TestClient(app), who).status_code == 401
    assert _user(who).password_hash == security.RESET_BY_OWNER
    assert secret_of(who) is None and codes
    assert _count(m.PortalRecoveryCode, uid) == 0 and _count(m.PortalDevice, uid) == 0


# --- the two ways -----------------------------------------------------------------------------
def test_a_closed_account_that_opens_again_opens_for_the_mailbox_alone(client, three, fake_pa):
    """The likeliest way: the new hire's directory account takes the same staff record."""
    codes = recovery_codes_for(three[ANN])
    old = sign_in(client, ANN)["session"]
    _closed(fake_pa)
    fake_pa.emps[ANN].update(full_name="Ann Newcomer", department="Board")
    assert "returned" in _actions(_sync())
    _nothing_old_opens_it(ANN, three[ANN], old, codes)
    user = _by_the_mailbox()["user"]
    assert user["full_name"] == "Ann Newcomer"
    # somebody who really came back keeps what they finished
    kept = _user()
    assert (kept.status, kept.onboarded_at) == (m.STATUS_ACTIVE, T0) and _count(m.PolicyAck, three[ANN]) == 1


def test_another_staff_record_for_the_address_is_another_person(client, three, fake_pa):
    codes = recovery_codes_for(three[ANN])
    old = sign_in(client, ANN)["session"]
    _another_record(fake_pa, full_name="Ann Newcomer", department="Board", job_title="Chief Counsel")
    out = _sync()
    assert "new_record" in _actions(out) and out["reset"] == 1
    _nothing_old_opens_it(ANN, three[ANN], old, codes)
    user = _user()
    assert user.pa_employee_id == f"pa-new-{ANN}"
    assert (user.full_name, user.department) == ("Ann Newcomer", "Board")
    # a new person's start: the onboarding again, no policy read, no floor until it is done
    assert (user.status, user.onboarded_at) == (m.STATUS_ONBOARDING, None)
    assert _count(m.PolicyAck, three[ANN]) == 0 and fake_pa.emps[ANN]["risk_floor"] is None
    token = _by_the_mailbox()["session"]
    todo = client.get("/api/portal/assignments", headers=auth(token)).json()
    assert [a["status"] for a in todo if a["reason"] == "onboarding"].count("assigned") == 1
    # and the account is theirs from now on: the next syncs take nothing away
    for _ in range(2):
        assert not {"new_record", "returned"} & set(_actions(_sync()))
    assert client.get("/api/portal/me", headers=auth(token)).status_code == 200


def test_a_closed_account_with_another_persons_record_is_both(client, three, fake_pa):
    _closed(fake_pa)
    _another_record(fake_pa)
    assert {"returned", "new_record"} <= set(_actions(_sync()))
    assert (_user().status, _user().onboarded_at) == (m.STATUS_ONBOARDING, None)
    assert password_step(TestClient(app), ANN).status_code == 401
    assert len([r for r in _records() if r.action.startswith("account_reset")]) == 1
    _by_the_mailbox()


def test_the_old_persons_score_and_marks_are_not_the_new_persons(client, three, fake_pa):
    """Ann had been High for weeks and was marked; the new Ann is High from her first day. No module "after a
    phishing failure" for the difference between two people, and no ticket for the old one's weeks."""
    with dbm.SessionLocal() as db:
        user = db.get(m.PortalUser, three[ANN])
        user.elevated_since, user.inperson_escalated = T0 - timedelta(days=90), True
        user.last_hrs, user.last_band = 5.0, "Low"
        user.last_campaigns_scored, user.last_campaigns_engaged = 1, 0
        user.escalation_attempted_at = T0
        db.commit()
    _another_record(fake_pa)
    fake_pa.set_state(ANN, hrs=60, campaigns=4, engaged=3)
    now = datetime.now(timezone.utc)
    out = _sync(now)
    assert not [a for a in _actions(out) if a.startswith(("remediation", "inperson"))]
    user = _user()
    assert (user.elevated_since, user.inperson_escalated, user.escalation_attempted_at) == (now, False, None)
    assert (user.last_band, user.last_campaigns_engaged) == ("High", 3)


def _with_open_work(uid) -> None:
    """Of Ann's: a module after a phishing failure, half watched, its exam failed once; one for a policy; and
    a lesson she finished."""
    with dbm.SessionLocal() as db:
        ladder = db.query(m.Module).filter_by(kind=m.KIND_REMEDIATION).order_by(m.Module.level).all()
        failure = m.Assignment(user_id=uid, module_id=ladder[0].id, reason=m.REASON_FAILURE,
                               status="in_progress", watched_seconds=500, attempts=1, failed_attempts=1)
        db.add_all([failure, m.Assignment(user_id=uid, module_id=ladder[1].id, reason=m.REASON_POLICY),
                    m.Assignment(user_id=uid, module_id=ladder[1].id, reason=m.REASON_FAILURE,
                                 status="completed", completed_at=T0)])
        db.flush()
        db.add(m.ExamAttempt(assignment_id=failure.id, user_id=uid, module_id=ladder[0].id, score=0.2,
                             passed=False))
        db.commit()


def test_the_old_persons_open_modules_do_not_go_to_the_new_person(client, three, fake_pa):
    """People-3 of the check of the fixes (N3848): Noor got Ann's module "after a phishing failure" with the
    minutes Ann had watched. The failed exam hangs on it: it goes first, or the whole sync stops there."""
    _with_open_work(three[ANN])
    _with_open_work(three[BOB])
    _another_record(fake_pa)
    out = _sync()
    assert "new_record" in _actions(out) and _actions(out, BOB) == []
    with dbm.SessionLocal() as db:
        rows = [(a.reason, a.status, a.watched_seconds) for a in db.query(m.Assignment).filter_by(
            user_id=three[ANN]).order_by(m.Assignment.status, m.Assignment.reason)]
        [reset] = db.query(m.PortalAuditLog).filter_by(action="account_reset_new_record")
    assert rows == [(m.REASON_ONBOARDING, "assigned", 0), (m.REASON_ONBOARDING, "completed", 0),
                    (m.REASON_FAILURE, "completed", 0)]
    assert _count(m.ExamAttempt, three[ANN]) == 0 and _count(m.ExamAttempt, three[BOB]) == 1
    assert len(reset.detail["modules_withdrawn"]) == 2
    token = _by_the_mailbox()["session"]
    todo = client.get("/api/portal/assignments", headers=auth(token)).json()
    assert [a["reason"] for a in todo if a["status"] != "completed"] == ["onboarding"]


def test_a_half_done_onboarding_starts_again_for_the_new_person(client, three, fake_pa):
    with dbm.SessionLocal() as db:
        user = db.get(m.PortalUser, three[ANN])
        user.onboarded_at, user.status = None, m.STATUS_ONBOARDING
        for a in db.query(m.Assignment).filter_by(user_id=three[ANN]):
            a.status, a.completed_at, a.watched_seconds = "in_progress", None, 400
        db.commit()
    _another_record(fake_pa)
    _sync()
    with dbm.SessionLocal() as db:
        [a] = db.query(m.Assignment).filter_by(user_id=three[ANN])
        assert (a.reason, a.status, a.watched_seconds) == (m.REASON_ONBOARDING, "assigned", 0)


def test_two_people_whose_addresses_were_swapped_both_start_anew(client, three, fake_pa):
    """Each account now stands for the other person: neither may open it with what they knew."""
    ann, bob = fake_pa.emps[ANN], fake_pa.emps[BOB]
    fake_pa.emps[ANN], fake_pa.emps[BOB] = {**bob, "email": ANN}, {**ann, "email": BOB}
    out = _sync()
    assert "new_record" in _actions(out, ANN) and "new_record" in _actions(out, BOB)
    assert (out["closed"], out["reset"]) == (0, 2)
    for who, name in ((ANN, "Bob Smith"), (BOB, "Ann Smith")):
        assert password_step(TestClient(app), who).status_code == 401
        assert _by_the_mailbox(who)["user"]["full_name"] == name


# --- nobody loses their account for nothing ---------------------------------------------------
def test_an_ordinary_sync_takes_nothing_away(client, three, fake_pa):
    token = sign_in(client, ANN)["session"]
    before, secret = _user().password_hash, secret_of(ANN)
    fake_pa.emps[ANN].update(full_name="Ann Married", department="Legal", job_title="Lead")
    known = _count(m.PortalDevice, three[ANN])
    for _ in range(3):
        _sync()
    assert client.get("/api/portal/me", headers=auth(token)).json()["full_name"] == "Ann Married"
    assert (_user().password_hash, secret_of(ANN), _user().onboarded_at) == (before, secret, T0)
    assert _count(m.PolicyAck, three[ANN]) == 1 and _records() == []
    assert _count(m.PortalDevice, three[ANN]) == known > 0


@pytest.mark.parametrize("hiccup", [pa.PAError("GET -> 503", status=503), pa.PAError("no answer"),
                                    pa.PAError("odd", status=200, kind="answer"),
                                    pa.PAError("404", status=404, detail="tenant not found")])
def test_a_sync_that_heard_nothing_takes_nothing_away(client, three, fake_pa, monkeypatch, hiccup):
    token = sign_in(client, ANN)["session"]

    def down(db, email):
        raise hiccup
    real = pa.get_by_email
    monkeypatch.setattr(pa, "get_by_email", down)
    _sync()
    monkeypatch.setattr(pa, "get_by_email", real)
    _sync()
    assert client.get("/api/portal/me", headers=auth(token)).status_code == 200
    assert password_step(TestClient(app), ANN).status_code == 200 and _records() == []


def test_an_account_with_no_record_yet_is_linked_and_nothing_else(client, three, fake_pa):
    """Accounts from before the link was kept (found in a real portal.db): the first link is no change."""
    with dbm.SessionLocal() as db:
        db.get(m.PortalUser, three[ANN]).pa_employee_id = None
        db.commit()
    token = sign_in(client, ANN)["session"]
    assert "new_record" not in _actions(_sync())
    assert _user().pa_employee_id == f"pa-{ANN}"
    assert client.get("/api/portal/me", headers=auth(token)).status_code == 200


# --- the same person under another record (N3830) ----------------------------------------------
def _as_it_was(who, uid) -> tuple:
    """Everything of an account that an import must not touch."""
    user = _user(who)
    with dbm.SessionLocal() as db:
        running = db.query(m.PortalSession).filter_by(subject=uid, revoked_at=None).count()
        training = sorted((a.module_id, a.status, a.reason)
                          for a in db.query(m.Assignment).filter_by(user_id=uid))
    return (user.password_hash, secret_of(who), user.status, user.onboarded_at, user.confirmed_at, running,
            training, *(_count(table, uid) for table in (m.PolicyAck, m.PortalDevice, m.PortalRecoveryCode)))


def test_a_roster_deleted_and_imported_again_locks_nobody_out(client, three, fake_pa):
    """Everybody has another record and the name they had: every sign-in, password, authenticator, policy
    read and onboarding stays. It is on the record once each, and the next sync has nothing to do."""
    tokens = {who: sign_in(TestClient(app), who)["session"] for who in three}
    recovery_codes_for(three[ANN])
    before = {who: _as_it_was(who, uid) for who, uid in three.items()}
    for who in three:
        _imported_again(fake_pa, who)
    out = _sync()
    assert (out["record_changed"], out["reset"], out["closed"], out["not_on_roster"]) == (3, 0, 0, 0)
    assert {who: _as_it_was(who, uid) for who, uid in three.items()} == before
    for who, token in tokens.items():
        assert client.get("/api/portal/me", headers=auth(token)).status_code == 200
        assert _user(who).pa_employee_id == f"pa-new-{who}" and _mails(who) == []
    assert sorted((r.action, r.subject_email, r.detail["record_before"], r.detail["record"])
                  for r in _records()) == [
        ("roster_record_changed", who, f"pa-{who}", f"pa-new-{who}") for who in sorted(three)]
    again = _sync()
    assert (again["record_changed"], again["changed"]) == (0, 0) and len(_records()) == 3
    assert {who: _as_it_was(who, uid) for who, uid in three.items()} == before


def test_one_address_given_on_in_that_import_starts_anew_alone(client, three, fake_pa):
    bob = sign_in(client, BOB)["session"]
    before = {who: _as_it_was(who, three[who]) for who in (BOB, CAT)}
    for who in three:
        _imported_again(fake_pa, who)
    fake_pa.emps[ANN]["full_name"] = "Ann Newcomer"
    out = _sync()
    assert (out["record_changed"], out["reset"]) == (2, 1)
    assert "new_record" in _actions(out, ANN) and _user(ANN).status == m.STATUS_ONBOARDING
    assert password_step(TestClient(app), ANN).status_code == 401
    assert {who: _as_it_was(who, three[who]) for who in (BOB, CAT)} == before
    assert client.get("/api/portal/me", headers=auth(bob)).status_code == 200


E_ACUTE, UMLAUT, COMBINED = chr(0xe9), chr(0xfc), "e" + chr(0x301)


@pytest.mark.parametrize("had,now,same", [
    ("Ann Smith", "ann SMITH", True),
    ("Sanad Al-Khatib", "Al-Khatib, Sanad", True),
    ("Ann Smith", "  Ann   Smith ", True),
    (f"Ren{E_ACUTE} M{UMLAUT}ller", "Rene Muller", True),
    (f"Ren{E_ACUTE} Roy", f"Ren{COMBINED} Roy", True),
    ("Ann Smith", "Ann Newcomer", False),                       # another surname
    ("Ann Smith", "Ann", False),                                # a part of the name is not the name
    ("Ann Ann Smith", "Ann Smith", False),
    ("Ann Smith", "", False), ("Ann Smith", "   ", False), ("Ann Smith", None, False),
    ("", "Ann Smith", False), ("", "", False), ("-", ".", False),
])
def test_the_name_says_whether_it_is_the_same_person(client, three, fake_pa, had, now, same):
    """Without case, accents and spaces, the words in any order. A name that is not there says nothing:
    another person, the safe side."""
    with dbm.SessionLocal() as db:
        db.get(m.PortalUser, three[ANN]).full_name = had
        db.commit()
    _imported_again(fake_pa, full_name=now)
    out = _sync()
    assert (out["record_changed"], out["reset"]) == ((1, 0) if same else (0, 1))
    assert password_step(TestClient(app), ANN).status_code == (200 if same else 401)


def test_a_closed_account_loses_its_ways_in_whatever_the_name(client, three, fake_pa):
    """The first rule stands beside this one: who comes back needs a new password, and keeps what they
    finished."""
    _closed(fake_pa)
    _imported_again(fake_pa)
    out = _sync()
    assert {"returned", "record_changed"} <= set(_actions(out)) and "new_record" not in _actions(out)
    assert password_step(TestClient(app), ANN).status_code == 401
    assert (_user().status, _user().onboarded_at) == (m.STATUS_ACTIVE, T0)
    assert _count(m.PolicyAck, three[ANN]) == 1
    assert [r.action for r in _records()] == ["account_closed_inactive", "roster_record_changed",
                                              "account_reset_returned"]


def test_two_records_are_not_compared(client, three, fake_pa):
    """The counts belong to a record. In another organisation the same person has engaged with five
    campaigns, here with three: no new failure for anybody, and what they do from now on is one."""
    with dbm.SessionLocal() as db:
        user = db.get(m.PortalUser, three[ANN])
        user.last_hrs, user.last_band = 5.0, "Low"
        user.last_campaigns_scored, user.last_campaigns_engaged = 3, 3
        db.commit()
    _imported_again(fake_pa, risk_floor=35.0)
    fake_pa.set_state(ANN, hrs=60, campaigns=5, engaged=5)
    assert _actions(_sync()) == ["record_changed"]
    fake_pa.set_state(ANN, hrs=62, campaigns=6, engaged=6)
    assert [a.split(":")[0] for a in _actions(_sync())] == ["remediation"]


def _marked(uid) -> datetime:
    """Ann has been High for 40 days and is marked for in-person awareness, here and there."""
    now = datetime.now(timezone.utc)
    with dbm.SessionLocal() as db:
        user = db.get(m.PortalUser, uid)
        user.elevated_since, user.inperson_escalated = now - timedelta(days=40), True
        user.status = m.STATUS_FLAGGED
        user.last_hrs, user.last_band = 60.0, "High"
        user.last_campaigns_scored, user.last_campaigns_engaged = 3, 3
        db.commit()
    return now


@pytest.fixture
def tickets(monkeypatch):
    sent = []
    monkeypatch.setattr(rem.ticket, "raise_inperson_ticket",
                        lambda db, user, days, reason: sent.append(user.email) or {"ok": True})
    return sent


def test_the_mark_for_in_person_awareness_goes_to_the_new_record(client, three, fake_pa, tickets):
    """People-2 (N3847): PhishAwareness keeps the mark on the staff record, and a new record has none. The
    account kept it, so nothing set it again while Ann stayed High: the console never showed her mark."""
    now = _marked(three[ANN])
    _imported_again(fake_pa, risk_floor=35.0)
    fake_pa.set_state(ANN, hrs=60, campaigns=3, engaged=3)
    assert _actions(_sync(now)) == ["record_changed", "inperson_marked_again"]
    her = fake_pa.emps[ANN]
    assert her["needs_inperson_awareness"] is True and "for 40 days" in her["inperson_reason"]
    assert (_user().inperson_escalated, _user().status, tickets) == (True, m.STATUS_FLAGGED, [])
    assert _actions(_sync(now + timedelta(minutes=5))) == []
    # and it goes, on both sides, when she is no longer High
    fake_pa.set_state(ANN, hrs=20, campaigns=3, engaged=3)
    assert _actions(_sync(now + timedelta(days=1))) == ["inperson_cleared"]
    assert her["needs_inperson_awareness"] is False and _user().inperson_escalated is False


def test_a_mark_that_did_not_arrive_is_tried_again_an_hour_later(client, three, fake_pa, tickets, monkeypatch):
    now = _marked(three[ANN])
    _imported_again(fake_pa, risk_floor=35.0)
    fake_pa.set_state(ANN, hrs=60, campaigns=3, engaged=3)
    real, asked = pa.set_inperson_flag, []

    def down(db, pid, on, reason=None):
        asked.append(pid)
        raise pa.PAError("no answer")
    monkeypatch.setattr(pa, "set_inperson_flag", down)
    assert _actions(_sync(now)) == ["record_changed", "inperson_pending"]
    assert _actions(_sync(now + timedelta(minutes=5))) == ["inperson_pending"] and len(asked) == 1
    assert _user().inperson_escalated is True                         # what the portal knows stays
    monkeypatch.setattr(pa, "set_inperson_flag", real)
    assert _actions(_sync(now + timedelta(hours=2))) == ["inperson_marked_again"] and tickets == []


def test_an_older_phishawareness_that_sends_no_mark_is_not_asked(client, three, fake_pa, tickets):
    now = _marked(three[ANN])
    fake_pa.set_state(ANN, hrs=60, campaigns=3, engaged=3)
    del fake_pa.emps[ANN]["needs_inperson_awareness"]
    assert _actions(_sync(now)) == []


@pytest.mark.parametrize("others,closed", [(1, False), (3, True)])
def test_a_relinked_person_counts_as_missing_beside_a_removed_one(client, three, fake_pa, others, closed):
    """Bob has a new record, Cat is gone. Of three people that is most, and nobody is closed in that sync:
    what was made anew may not be whole yet. Of five it is not."""
    for n in range(others - 1):
        make_employee(fake_pa, f"p{n}@acme.test")
    _imported_again(fake_pa, BOB)
    del fake_pa.emps[CAT]
    out = _sync()
    assert (out["record_changed"], out["closed"], out["not_closed"]) == ((1, 1, 0) if closed else (1, 0, 1))
    assert (_user(CAT).status == m.STATUS_DEPARTED) is closed and _user(BOB).status == m.STATUS_ACTIVE
    _sync()                                                       # Bob is linked now: Cat alone is missing
    assert _user(CAT).status == m.STATUS_DEPARTED


@pytest.mark.parametrize("change", [_another_record, _imported_again])
def test_another_organisation_with_some_of_the_addresses_closes_nobody(client, three, fake_pa, change):
    """The portal bound to the demo organisation by mistake: it knows Ann's address under a record of its
    own, and neither Bob nor Cat. Two of five missing is not "most"; three of five are not who they were."""
    for who in ("dan@acme.test", "eve@acme.test"):
        make_employee(fake_pa, who)
    change(fake_pa, ANN)
    del fake_pa.emps[BOB], fake_pa.emps[CAT]
    out = _sync()
    assert (out["not_on_roster"], out["closed"], out["not_closed"]) == (2, 0, 2)
    assert out["reset"] + out["record_changed"] == 1
    assert _user(BOB).status == _user(CAT).status == m.STATUS_ACTIVE and "tenant ID" in out["not_closed_why"]


def test_an_administrators_own_sign_in_stays(client, three, fake_pa):
    """She administers the portal and has an account of her own in it: only the account changes hands."""
    h = auth(admin_sign_in(client, ANN)["session"])
    _another_record(fake_pa)
    out = client.post("/api/portal/admin/sync", headers=h).json()
    assert out["reset"] == 1
    assert client.get("/api/portal/admin/overview", headers=h).status_code == 200


# --- a sign-in, or a link, at the same time ---------------------------------------------------
def test_a_sign_in_half_way_does_not_get_in(client, three, fake_pa):
    from app.tests.accounts import code_for
    half = password_step(client, ANN)
    code = code_for(secret_of(ANN))
    _another_record(fake_pa)
    _sync()
    r = client.post("/api/portal/auth/login/code", headers=step_headers(half), json={"code": code})
    assert r.status_code == 401 and r.json()["code"] == "start_again"


def test_a_link_from_before_does_not_open_it(client, three, fake_pa):
    """Ann asked for a reset link before her mailbox was given on: it is no way in for her."""
    with dbm.SessionLocal() as db:
        token, _ = links.issue(db, ANN, m.LINK_RESET, user_id=three[ANN])
        db.commit()
    _another_record(fake_pa)
    _sync()
    r = client.post("/api/portal/account/link/complete", json={"token": token, "password": NEW})
    assert r.status_code == 400


def test_the_new_person_may_be_faster_than_the_sync(client, three, fake_pa):
    """"Forgot password?" before any sync has seen the new record: the link proves the mailbox, so the
    password just chosen stays - and the old person's authenticator does not stand in the way."""
    codes = recovery_codes_for(three[ANN])
    old = sign_in(client, ANN)["session"]
    _another_record(fake_pa, full_name="Ann Newcomer")
    token = _by_the_mailbox()["session"]
    assert TestClient(app).get("/api/portal/me", headers=auth(old)).status_code == 401
    assert codes and _count(m.PortalRecoveryCode, three[ANN]) <= 10
    user = _user()
    assert (user.pa_employee_id, user.onboarded_at) == (f"pa-new-{ANN}", None)
    assert _count(m.PolicyAck, three[ANN]) == 0
    assert "new_record" not in _actions(_sync())
    assert client.get("/api/portal/me", headers=auth(token)).status_code == 200


@pytest.mark.parametrize("closed", [False, True])
def test_a_link_used_while_the_sync_was_asking_wins(client, three, fake_pa, monkeypatch, closed):
    """The new person's link is used between PhishAwareness's answer and what the sync does with it: judged
    again under the person's lock, or the password just chosen would be set aside too."""
    if closed:
        _closed(fake_pa)
    _another_record(fake_pa, full_name="Ann Newcomer")
    real = pa.get_by_email

    def slow(db, email):
        record = real(db, email)
        if email == ANN:
            monkeypatch.setattr(pa, "get_by_email", real)
            with dbm.SessionLocal() as other:
                token, _ = links.issue(other, ANN, m.LINK_RESET, user_id=three[ANN])
                other.commit()
            r = TestClient(app).post("/api/portal/account/link/complete",
                                     json={"token": token, "password": NEW})
            assert r.status_code == 200, r.text
        return record
    monkeypatch.setattr(pa, "get_by_email", slow)
    assert not {"new_record", "returned"} & set(_actions(_sync()))
    assert password_step(TestClient(app), ANN, NEW).status_code == 200
    assert len([r for r in _records() if r.action == "account_reset_new_record"]) == 1


def test_the_same_person_with_a_link_before_the_sync_keeps_the_rest(client, three, fake_pa):
    """The roster was imported again, and she used "Forgot password?" before any sync: a new password, and
    nothing else is touched."""
    secret = secret_of(ANN)
    _imported_again(fake_pa, full_name="SMITH, Ann")
    choose_password(client, ANN, NEW)
    user = _user()
    assert (user.pa_employee_id, user.onboarded_at, user.status) == (f"pa-new-{ANN}", T0, m.STATUS_ACTIVE)
    assert secret_of(ANN) == secret and _count(m.PolicyAck, three[ANN]) == 1
    [row] = _records()
    assert (row.action, row.actor_email) == ("roster_record_changed", ANN)
    assert _actions(_sync()) in ([], ["floor_pushed"]) and len(_records()) == 1
    assert password_step(TestClient(app), ANN, NEW).json()["next"] == "code"


def test_an_ordinary_reset_link_still_leaves_the_authenticator(client, three, fake_pa):
    secret = secret_of(ANN)
    with dbm.SessionLocal() as db:
        token, _ = links.issue(db, ANN, m.LINK_RESET, user_id=three[ANN])
        db.commit()
    r = client.post("/api/portal/account/link/complete", json={"token": token, "password": NEW})
    assert r.status_code == 200 and secret_of(ANN) == secret and _user().onboarded_at == T0


# --- the record and the notice ----------------------------------------------------------------
def _records() -> list[m.PortalAuditLog]:
    with dbm.SessionLocal() as db:
        return db.query(m.PortalAuditLog).order_by(text("rowid")).all()        # as they were written


def test_the_administrators_can_read_what_was_reset_and_why(client, three, fake_pa):
    sign_in(client, ANN)
    _another_record(fake_pa, full_name="Ann Newcomer")
    _closed(fake_pa, BOB)
    _sync()
    h = auth(admin_sign_in(client)["session"])
    rows = [r for r in client.get("/api/portal/admin/activity", headers=h).json()
            if r["action"].startswith("account_reset")]
    ann, bob = (next(r for r in rows if r["subject_email"] == who) for who in (ANN, BOB))
    assert {r["actor_email"] for r in rows} == {"the portal's sync"} and len(rows) == 2
    assert ann["action"] == "account_reset_new_record"
    with dbm.SessionLocal() as db:
        title = db.query(m.Policy).first().title
    assert ann["detail"] == {
        "sessions_ended": 1, "had_two_step": True, "devices_forgotten": 2, "was_closed": False,
        "name_before": "Ann Smith", "record_before": f"pa-{ANN}", "record": f"pa-new-{ANN}",
        "acknowledgements_withdrawn": [{"policy": title, "at": T0.isoformat()}], "modules_withdrawn": []}
    assert bob["action"] == "account_reset_returned"
    assert bob["detail"] == {"sessions_ended": 0, "had_two_step": True, "devices_forgotten": 1}


def test_the_mailbox_is_told_once_without_a_link(client, three, fake_pa):
    _closed(fake_pa)
    for _ in range(3):
        _sync()
    [mail] = _mails()
    assert mail["subject"] == "Awareness Portal security notice: Your account waits for a new password"
    assert "Forgot password" in mail["body"] and "authenticator" in mail["body"]
    assert "#link=" not in mail["body"]


def test_a_reset_is_whole_or_not_at_all(client, three, fake_pa, monkeypatch):
    """A failure in the middle keeps the account as it was, and the next sync does it."""
    def broken(db, user_id):
        raise RuntimeError("an unexpected bug")
    real = mfa.reset
    monkeypatch.setattr(mfa, "reset", broken)
    _another_record(fake_pa)
    with pytest.raises(RuntimeError):
        _sync()
    user = _user()
    assert (user.pa_employee_id, user.onboarded_at) == (f"pa-{ANN}", T0) and security.is_password_hash(
        user.password_hash)
    assert _mails() == [] and _records() == []
    monkeypatch.setattr(mfa, "reset", real)
    _sync()
    assert _user().password_hash == security.RESET_BY_OWNER


def test_a_closed_account_whose_new_record_cannot_be_kept_stays_closed(client, three, fake_pa):
    """A text of the new record holds a NUL (N1816): nothing of that person's sync is kept, the opening
    neither."""
    _closed(fake_pa)
    fake_pa.emps[ANN]["full_name"] = "Ann" + chr(0)
    assert _actions(_sync()) == ["not_synced"]
    assert _user().status == m.STATUS_DEPARTED and _mails() == []
    assert password_step(TestClient(app), ANN).status_code == 403
