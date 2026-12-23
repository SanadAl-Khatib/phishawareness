"""A higher role needs a code of the administrator's OWN authenticator (the user's word of 23 December 2026:
"sure close it"; design calls N4000 to N4004).

An invitation, a new organisation, a service token and a new secret had asked for one since the same day
(test_own_code_for_new_access.py); a role change did not. With a stolen session of an administrator, an
account the thief already had could be raised, and it stayed raised when the session was over.

Asked when the new role ranks above the role the account has: dept_viewer < operator < org_admin <
super_admin. Not asked, and not looked at, for a lower or the same role or for a department alone. It comes
after everything else that can refuse the request, so that such a refusal leaves the code good.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import event, text

import app.db.base as base
from app.accounts import mfa, sessions, totp
from app.api import schemas, two_step
from app.db import models as m
from app.mail import mailer
from app.main import app
from app.tests import raise_role_cases as cases
from app.tests.accounts import make_user, recovery_codes_for, sent_mail, sign_in

WRONG = {"detail": "That code is not right. Type the code your authenticator app shows now.",
         "code": "wrong_code"}
NEEDED = {"detail": "A higher role needs the code your own authenticator app shows now. Nothing was changed."}


@pytest.fixture
def org(fresh_db, dev_mail, monkeypatch):
    clock = [datetime(2026, 12, 23, 9, 0, 15, tzinfo=timezone.utc)]
    monkeypatch.setattr(sessions, "_now", lambda: clock[0])
    monkeypatch.setattr(mfa, "_now", lambda: clock[0])
    monkeypatch.setattr(totp, "_time", lambda: clock[0].timestamp())
    with base.SessionLocal() as s:
        s.add_all([north := m.Tenant(name="Northwind"), other := m.Tenant(name="Contoso")])
        s.commit()
        tid, elsewhere = north.id, other.id
    invited = make_user(tid, "dept_viewer", two_step=False)
    with base.SessionLocal() as s:
        row = s.get(m.User, invited["id"])
        row.status, row.password_hash, row.confirmed_at = m.UserStatus.invited, None, None
        s.commit()
    return SimpleNamespace(
        tid=tid, engine=fresh_db, clock=clock, invited=invited, stranger=make_user(elsewhere, "operator"),
        root=make_user(None, "super_admin"), boss=make_user(tid, "org_admin"),
        admin=make_user(tid, "org_admin"), operator=make_user(tid, "operator"),
        viewer=make_user(tid, "dept_viewer"))


class Asker:
    """`who`, signed in, and their changes of other accounts."""

    def __init__(self, org, who="boss"):
        self.org, self.user = org, getattr(org, who)
        self.browser = TestClient(app, raise_server_exceptions=False)
        org.clock[0] += timedelta(seconds=30)
        sign_in(self.browser, self.user["email"], self.user["password"])

    def code(self):
        """What the administrator's authenticator shows, one step later (each code works once)."""
        self.org.clock[0] += timedelta(seconds=30)
        return totp.code_at(self.user["totp_secret"], totp.step_at())

    def wrong(self):
        shown = {totp.code_at(self.user["totp_secret"], totp.step_at() + n) for n in range(-1, 14)}
        return next(code for code in ("000000", "111111", "222222") if code not in shown)

    def change(self, target, **body):
        return self.browser.patch(
            f"/api/v1/tenants/{self.org.tid}/manage/users/{getattr(self.org, target)['id']}", json=body,
            headers={"X-CSRF-Token": self.browser.cookies["pa_csrf"]})

    def misses(self):
        with base.SessionLocal() as s:
            return s.query(m.UserTotp).filter_by(user_id=self.user["id"]).one().failed_count

    def still_good(self, code):
        with base.SessionLocal() as s:
            return mfa.check(s, self.user["id"], code) == mfa.BY_APP


def _trail(action):
    with base.SessionLocal() as s:
        return [(a.tenant_id, a.actor, a.detail) for a in s.query(m.AuditLog).filter_by(action=action)]


def _kept(org):
    """What a refused change must leave alone: every account, every session's end, the record of changes."""
    with base.SessionLocal() as s:
        return ([str(row) for row in s.execute(m.User.__table__.select().order_by(m.User.id))],
                sorted((x.id, x.revoked_reason) for x in s.query(m.AuthSession)),
                s.query(m.AuditLog).filter_by(action="update_user").count())


def _role(org, target):
    with base.SessionLocal() as s:
        return s.get(m.User, getattr(org, target)["id"]).role.value


def _signed_in(org, target):
    """`target`, signed in on a browser of their own: does its session still work?"""
    browser = TestClient(app)
    org.clock[0] += timedelta(seconds=30)
    sign_in(browser, getattr(org, target)["email"], getattr(org, target)["password"])
    return lambda: browser.get("/api/v1/auth/session").status_code == 200


def test_the_order_of_the_roles_has_every_role_once():
    assert schemas.ROLES_BY_RANK == ("dept_viewer", "operator", "org_admin", "super_admin")
    assert set(schemas.ROLES_BY_RANK) == schemas.VALID_ROLES == {role.value for role in m.UserRole}


# --- a higher role ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("who, target, role", [
    ("boss", "viewer", "operator"), ("root", "viewer", "org_admin"), ("root", "operator", "org_admin"),
    ("boss", "invited", "operator")])                 # who has not set the account up yet counts the same
def test_a_higher_role_needs_the_code_and_uses_it_up(org, who, target, role):
    here = _signed_in(org, target) if target != "invited" else None
    before, asker = _role(org, target), Asker(org, who)
    kept = _kept(org)
    r = asker.change(target, role=role)
    assert (r.status_code, r.json()) == (422, NEEDED)
    r = asker.change(target, role=role, code=asker.wrong())
    assert (r.status_code, r.json()) == (403, WRONG)
    assert _kept(org) == kept and (here is None or here()) and asker.misses() == 1
    code = asker.code()
    r = asker.change(target, role=role, code=code)
    assert (r.status_code, r.json()["role"], _role(org, target)) == (200, role, role), r.text
    assert here is None or not here()                                         # signed out, as ever
    person = getattr(org, target)
    assert _trail("update_user") == [(org.tid, asker.user["email"], {
        "id": person["id"], "email": person["email"], "role": [before, role]})]


def test_a_code_raises_one_account_and_no_second_one(org):
    asker = Asker(org, "root")
    code = asker.code()
    assert asker.change("viewer", role="org_admin", code=code).status_code == 200
    r = asker.change("operator", role="org_admin", code=code)
    assert (r.status_code, r.json()) == (403, WRONG) and _role(org, "operator") == "operator"
    # a double click: the same role by now, so the used code is not looked at
    assert asker.change("viewer", role="org_admin", code=code).status_code == 200 and asker.misses() == 1


@pytest.mark.parametrize("typed", ["", "1" * 65], ids=["empty", "too long"])
def test_a_code_of_no_codes_length_is_refused_at_the_edge(org, typed):
    asker, kept = Asker(org), _kept(org)
    r = asker.change("viewer", role="operator", code=typed)
    assert r.status_code == 422 and [e["loc"] for e in r.json()["detail"]] == [["body", "code"]]
    assert asker.change("viewer", role="operator", code=None).json() == NEEDED              # null: no code
    assert _kept(org)[0] == kept[0] and asker.misses() == 0 and _trail("step_up_refused") == []


def test_a_wrong_code_is_on_the_record_with_whom_it_was_to_raise(org):
    asker = Asker(org)
    assert asker.change("viewer", role="operator", code=asker.wrong()).status_code == 403
    assert _trail("step_up_refused") == [(org.tid, org.boss["email"], {
        "at": "raise_role", "organisation": org.tid, "id": org.viewer["id"], "email": org.viewer["email"],
        "role": ["dept_viewer", "operator"]})]
    assert asker.browser.get("/api/v1/auth/session").status_code == 200                      # still signed in


def test_neither_the_sign_ins_own_code_nor_a_recovery_code_is_one(org):
    asker, spare = Asker(org), recovery_codes_for(org.boss)
    for code in (totp.code_at(org.boss["totp_secret"], totp.step_at()), spare[0]):
        r = asker.change("viewer", role="operator", code=code)
        assert (r.status_code, r.json()) == (403, WRONG)
    assert _role(org, "viewer") == "dept_viewer" and asker.misses() == 2
    with base.SessionLocal() as s:
        assert mfa.recovery_codes_left(s, org.boss["id"]) == 10


def test_ten_wrong_codes_lock_and_a_right_one_raises_nobody_then(org):
    asker, kept = Asker(org), _kept(org)
    wrong = asker.wrong()
    said = [asker.change("viewer", role="operator", code=wrong) for _ in range(10)]
    assert [r.status_code for r in said] == [403] * 9 + [429]
    assert (said[-1].json()["code"], said[-1].headers["Retry-After"]) == ("locked", "900")
    assert mailer.wait_until_sent() and len(sent_mail(org.boss["email"])) == 1        # the person is told
    right = asker.change("viewer", role="operator", code=asker.code())
    assert (right.status_code, right.json()["code"]) == (429, "locked")
    assert _kept(org) == kept
    [(_, _, lock)] = _trail("two_step_locked")
    assert (lock["at"], lock["id"]) == ("raise_role", org.viewer["id"])
    # a lower role still goes through: no code is looked at
    assert asker.change("operator", role="dept_viewer", department_scope="IT").status_code == 200


def test_an_authenticator_key_this_server_cannot_read_is_said_so(org):
    asker, kept = Asker(org), _kept(org)
    with base.SessionLocal() as s:
        s.execute(text("UPDATE user_totp SET secret = :v WHERE user_id = :u"),
                  {"v": Fernet(Fernet.generate_key()).encrypt(b"JBSWY3DPEHPK3PXP").decode(),
                   "u": org.boss["id"]})
        s.commit()
    r = asker.change("viewer", role="operator", code="123456")
    assert (r.status_code, r.json()["code"]) == (403, "two_step_unreadable")
    assert _kept(org) == kept and _trail("step_up_refused") == []


def test_a_busy_database_is_said_so_and_the_code_is_still_good(org, monkeypatch):
    asker, kept = Asker(org), _kept(org)
    code = asker.code()
    with monkeypatch.context() as short, org.engine.connect() as holder:
        short.setattr(two_step, "SIGN_IN_WAIT_MS", 300)
        holder.exec_driver_sql("BEGIN IMMEDIATE")          # a roster import holds the write lock
        r = asker.change("viewer", role="operator", code=code)
        holder.exec_driver_sql("ROLLBACK")
    assert (r.status_code, r.headers.get("Retry-After"), r.json()) == (
        503, "5", {"detail": "The server is busy - try again in a moment."})
    assert _kept(org) == kept and asker.misses() == 0
    assert asker.change("viewer", role="operator", code=code).status_code == 200


# --- no higher role: no code, and none is looked at ----------------------------------------------------
@pytest.mark.parametrize("who, target, change", [
    ("root", "admin", {"role": "operator"}), ("boss", "operator", {"role": "operator"}),
    ("boss", "operator", {"role": "dept_viewer", "department_scope": "IT"}),
    ("root", "admin", {"role": "org_admin", "department_scope": "IT"}),
    ("boss", "viewer", {"department_scope": "Sales"}), ("boss", "operator", {})], ids=str)
def test_a_lower_or_the_same_role_and_a_department_take_none(org, who, target, change):
    asker = Asker(org, who)
    code = asker.code()
    for typed in ({}, {"code": asker.wrong()}, {"code": code}):
        r = asker.change(target, **change, **typed)
        assert r.status_code == 200, r.text
    assert asker.misses() == 0 and _trail("step_up_refused") == [] and asker.still_good(code)


# --- what else refuses the request comes first: the code is still good --------------------------------
@pytest.mark.parametrize("who, target, change, status", [
    ("boss", "operator", {"role": "org_admin"}, 403), ("boss", "operator", {"role": "super_admin"}, 403),
    ("root", "admin", {"role": "super_admin"}, 403), ("boss", "admin", {"role": "operator"}, 403),
    ("boss", "stranger", {"role": "org_admin"}, 404), ("root", "stranger", {"role": "org_admin"}, 404),
    ("boss", "viewer", {"role": "boss"}, 422),
    ("boss", "viewer", {"role": "operator", "department_scope": "F" * 121}, 422),
    ("operator", "viewer", {"role": "operator"}, 403)], ids=str)
def test_another_refusal_comes_first_and_leaves_the_code_good(org, who, target, change, status):
    asker, kept = Asker(org, who), _kept(org)
    code = asker.code()
    for typed in ({}, {"code": asker.wrong()}, {"code": code}):
        r = asker.change(target, **change, **typed)
        assert r.status_code == status and "code" not in r.json() and r.json() != NEEDED, r.text
    assert _kept(org) == kept and asker.misses() == 0 and _trail("step_up_refused") == []
    assert asker.still_good(code)


# --- the role as it is under the lock ---------------------------------------------------------------------
@pytest.mark.parametrize("case", cases.CASES, ids=lambda case: case.__name__)
def test_two_administrators_at_the_same_moment(fresh_db, dev_mail, case):
    case()


def _just_before_the_lock(org, statement):
    """`statement` is committed on another connection when the request, its first reads done, takes its
    first lock."""
    done = []

    def meanwhile(conn, cursor, sent, *_):
        if not done and " ".join(sent.split()).startswith("UPDATE users SET id=users.id"):
            done.append(sent)
            with org.engine.connect() as other:
                other.exec_driver_sql(statement)
                other.commit()
    event.listen(org.engine, "before_cursor_execute", meanwhile)
    return done


@pytest.mark.parametrize("meanwhile, status, left", [
    ("UPDATE users SET role = 'org_admin' WHERE id = '{id}'", 403, "org_admin"),
    ("UPDATE users SET role = 'operator' WHERE id = '{id}'", 200, "operator"),
    ("DELETE FROM users WHERE id = '{id}'", 404, None)], ids=["administrator", "operator", "removed"])
def test_an_account_changed_before_the_lock_is_judged_as_it_is_now(org, meanwhile, status, left):
    """The administrator raises a viewer. Another one has just made the account an administrator (not this
    one's to change any more), or an operator (the same role: no code used), or removed it."""
    asker = Asker(org)
    code = asker.code()
    done = _just_before_the_lock(org, meanwhile.format(id=org.viewer["id"]))
    r = asker.change("viewer", role="operator", code=code)
    assert done and r.status_code == status, r.text
    with base.SessionLocal() as s:
        row = s.get(m.User, org.viewer["id"])
        assert (row.role.value if row else None) == left
    assert asker.misses() == 0 and asker.still_good(code)


def test_both_persons_rows_are_taken_in_one_order(org, monkeypatch):
    """As a reset of two-step sign-in takes them: whoever changes whom, the smaller id first."""
    people = [make_user(org.tid, "dept_viewer")["id"]]
    while not min(people) < org.boss["id"] < max(people):
        people.append(make_user(org.tid, "dept_viewer")["id"])
    asker, taken = Asker(org), []
    lock = sessions.lock_person
    monkeypatch.setattr(sessions, "lock_person", lambda db, person: (taken.append(person), lock(db, person)))
    for person in (min(people), max(people)):
        taken.clear()
        org.picked = {"id": person}
        assert asker.change("picked", role="operator", code=asker.code()).status_code == 200
        assert taken[:2] == sorted([org.boss["id"], person])


# --- the guides ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("guide, said", [
    ("docs/Administration.md", "**Edit**. A higher role needs the code your app shows under **Code from your "
                               "own authenticator app**; a lower one or a department needs none."),
    ("docs/Administration.md", "A new invitation and a higher role ask for your own code,"),
    ("README.md", "and `PATCH /tenants/{t}/manage/users/{id}`, the last one only when it gives an account a "
                  "higher role."),
    ("README.md", "A higher role without a code is a 422; a lower one or a new department needs none."),
    ("SECURITY.md", "- Lowering a role, changing a department and removing an account ask for no code."),
])
def test_a_guide_says_when_a_change_of_an_account_takes_a_code(guide, said):
    text = (Path(__file__).resolve().parents[3] / guide).read_text(encoding="utf-8")
    assert said in " ".join(text.split())


def test_a_removal_takes_no_code_as_the_limits_say(org):
    asker = Asker(org)
    r = asker.browser.delete(f"/api/v1/tenants/{org.tid}/manage/users/{org.viewer['id']}",
                             headers={"X-CSRF-Token": asker.browser.cookies["pa_csrf"]})
    assert r.status_code == 200
    assert [gone["email"] for _, _, gone in _trail("delete_user")] == [org.viewer["email"]]
