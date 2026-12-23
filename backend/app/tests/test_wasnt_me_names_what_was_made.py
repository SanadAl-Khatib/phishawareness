"""The alert of "This wasn't me" names what the account made lately (the final security review, be-auth-6 and
critic-2; design call N3765).

"This wasn't me" ends every sign-in of the account and takes its password, devices and recovery codes. What
somebody made with the stolen sign-in stays: an operator invited to a mailbox of their own, a service token
for a year, the portal's new service token whose value they copied, a role they raised. Neither email said a
word of it - "What happened" read as if all was undone. Both name it now, so that somebody looks.
"""
from datetime import datetime, timedelta, timezone

import pytest

import app.db.base as base
from app.accounts import sessions, sign_in_watch
from app.db import models as m
from app.mail import mailer
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import make_user, sent_mail
from app.tests.test_security_page import _post
from app.tests.test_sign_in_watch import ALERT, NOTICE, _browser, _code, _org, _sign_in

tid, clock = watch.tid, watch.clock
REPORT = "/api/v1/security/wasnt-me"
MADE = "What it made: in its sign-ins of the last 7 days the account made what follows."


@pytest.fixture
def now(clock):
    """The clock of the sign-ins at the server's own time: the audit log's rows are stamped with it."""
    clock[0] = datetime.now(timezone.utc) - timedelta(minutes=1)
    return clock


@pytest.fixture
def stolen(tid, now):
    """The organisation's people, and its administrator's browser as somebody else holds it."""
    people = _org(tid)
    browser = _browser()
    _sign_in(people["admin"], now, browser)
    return people, browser, f"/api/v1/tenants/{tid}/manage"


def _report(browser):
    r = _post(browser, REPORT)
    assert r.status_code == 200, r.text
    assert mailer.wait_until_sent()


def _said(person, subject):
    [mail] = [x for x in sent_mail(person["email"]) if x["subject"] == subject]
    return " ".join(mail["body"].replace("[.]", ".").split())


def _alert(person):
    return _said(person, ALERT + sign_in_watch.WASNT_ME_ADMIN)


def _new(browser, url, person, now, **body):
    """What needs the code of `person`'s own authenticator (since 23 December 2026): whoever makes it here
    had that code as well - read off the phone, or typed for them by the owner."""
    return _post(browser, url, json={**body, "code": _code(person["totp_secret"], now)})


def _role(stolen, whom, now, **change):
    """A change of `whom`'s account, with a code: a higher role needs one too."""
    people, browser, of = stolen
    return browser.patch(f"{of}/users/{whom['id']}", headers={"X-CSRF-Token": browser.cookies["pa_csrf"]},
                         json={**change, "code": _code(people["admin"]["totp_secret"], now)})


def _make(stolen, now):
    """An operator, a token for scripts and the portal's token - one after the other."""
    people, browser, of = stolen
    admin = people["admin"]
    assert _new(browser, f"{of}/users", admin, now, email="helper@evil.test",
                role="operator").status_code == 201
    token = _new(browser, f"{of}/service-tokens", admin, now, name="nightly",
                 scopes=["events:write", "scores:recompute"], expires_in_days=365)
    assert token.status_code == 201, token.text
    assert _new(browser, f"{of}/integration/rotate", admin, now,
                field="portal_service_token").status_code == 200
    return token.json()["id"]


def test_both_emails_name_what_the_sign_in_made(stolen, tid, now):
    people, browser, of = stolen
    viewer = make_user(tid, "dept_viewer")
    _make(stolen, now)
    r = _role(stolen, viewer, now, role="operator")
    assert r.status_code == 200, r.text
    _report(browser)
    owner = _said(people["admin"], NOTICE + sign_in_watch.WASNT_ME)
    for body in (_alert(people["admin2"]), _alert(people["boss"]), owner):
        assert MADE in body and "remove what its owner did not make" in body
        # the accounts and tokens first, the newest of them first; then the roles, then the secrets (N3851)
        lines = ['UTC: a service token, "nightly", that may send events, recompute scores',
                 "UTC: an invitation as operator: helper@evil.test",
                 f"UTC: another role, operator: {viewer['email']}",
                 "UTC: a new portal service token - its value was shown once"]
        at = [body.index(line) for line in lines]
        assert at == sorted(at)
        assert f"{datetime.now(timezone.utc):%Y-%m-%d}" in body


def _many(stolen, viewer, how, now) -> None:
    """What a script does with the stolen sign-in afterwards, so that nobody reads what it made."""
    people, browser, of = stolen
    csrf = {"X-CSRF-Token": browser.cookies["pa_csrf"]}
    for n in range(210 if how != "rotations" else 12):
        if how == "rotations":
            r = _new(browser, f"{of}/integration/rotate", people["admin"], now, field="ingest_token")
        else:
            r = browser.patch(f"{of}/users/{viewer['id']}", headers=csrf,
                              json={} if how == "no change" else {"department_scope": f"D{n % 2}"})
        assert r.status_code == 200, r.text


@pytest.mark.parametrize("how", ["no change", "departments", "rotations"])
def test_what_it_made_cannot_be_buried_under_other_work(stolen, tid, now, how):
    """In-1 of the check of the fixes (N3851): the newest 200 rows were read and judged afterwards, and each
    edit of an account wrote one, a real change of a department too. After 200 of them neither email named
    anything. Ten rotations of one secret filled the ten lines."""
    people, browser, of = stolen
    viewer = make_user(tid, "dept_viewer")
    _make(stolen, now)
    _many(stolen, viewer, how, now)
    _report(browser)
    for body in (_alert(people["admin2"]), _said(people["admin"], NOTICE + sign_in_watch.WASNT_ME)):
        assert "helper@evil.test" in body and '"nightly"' in body and "a new portal service token" in body
        assert body.count("beacon ingest token") == (how == "rotations")          # each secret once
        assert "And: " not in body


def test_an_account_whose_role_was_changed_twice_is_named_once(stolen, tid, now):
    people, browser, _ = stolen
    viewer = make_user(tid, "dept_viewer")
    for change in ({"role": "operator"}, {"role": "dept_viewer", "department_scope": "Sales"},
                   {"role": "operator"}):
        assert _role(stolen, viewer, now, **change).status_code == 200
    _report(browser)
    body = _alert(people["admin2"])
    assert body.count(viewer["email"]) == 1 and "another role, operator" in body


def test_a_role_is_still_named_after_another_edit_of_the_same_account(stolen, tid, now):
    """The last row of an account is of the edits that changed a role alone: a change of the department that
    follows does not take its place."""
    people, browser, _ = stolen
    viewer = make_user(tid, "dept_viewer")
    for change in ({"role": "operator"}, {"department_scope": "Sales"}, {}):
        assert _role(stolen, viewer, now, **change).status_code == 200
    _report(browser)
    assert f"another role, operator: {viewer['email']}" in _alert(people["admin2"])


def test_what_was_taken_back_is_left_out(stolen, now):
    people, browser, of = stolen
    token_id = _make(stolen, now)
    with base.SessionLocal() as s:
        helper = s.query(m.User).filter_by(email="helper@evil.test").one().id
    csrf = {"X-CSRF-Token": browser.cookies["pa_csrf"]}
    assert browser.delete(f"{of}/users/{helper}", headers=csrf).status_code == 200
    assert browser.delete(f"{of}/service-tokens/{token_id}", headers=csrf).status_code == 200
    _report(browser)
    body = _alert(people["admin2"])
    assert "helper@evil.test" not in body and "nightly" not in body
    assert "a new portal service token" in body


def test_a_service_token_that_has_run_out_is_left_out(stolen, now):
    people, browser, of = stolen
    token_id = _make(stolen, now)
    with base.SessionLocal() as s:
        s.get(m.ServiceToken, token_id).expires_at = datetime.now(timezone.utc) - timedelta(minutes=2)
        s.commit()
    _report(browser)
    body = _alert(people["admin2"])
    assert "nightly" not in body and "helper@evil.test" in body


def test_only_what_this_account_made_in_the_last_week(stolen, now):
    people, browser, of = stolen
    _make(stolen, now)
    colleague = _browser(ip="203.0.113.77")
    _sign_in(people["admin2"], now, colleague)
    assert _new(colleague, f"{of}/users", people["admin2"], now, email="newcomer@acme.test",
                role="operator").status_code == 201
    with base.SessionLocal() as s:
        old = datetime.now(timezone.utc) - sign_in_watch.MADE_SINCE - timedelta(hours=1)
        s.query(m.AuditLog).filter_by(action="invite_user", actor=people["admin"]["email"]).update(
            {"created_at": old})
        s.commit()
    _report(browser)
    body = _alert(people["boss"])
    assert "newcomer" not in body and "helper@evil.test" not in body and '"nightly"' in body


def test_one_made_by_an_earlier_sign_in_of_the_week_is_named(stolen, now):
    people, browser, of = stolen
    _make(stolen, now)
    _sign_in(people["admin"], now, browser)                           # the owner, again: another session
    _report(browser)
    assert "helper@evil.test" in _alert(people["admin2"])


def test_a_long_list_says_how_many_more(stolen, now):
    people, browser, of = stolen
    for n in range(13):
        assert _new(browser, f"{of}/service-tokens", people["admin"], now, name=f"token {n}",
                    scopes=["events:write"], expires_in_days=30).status_code == 201
    _report(browser)
    body = _alert(people["admin2"])
    assert body.count("a service token,") == sign_in_watch.LINES_MAX == 10
    assert '"token 12"' in body and '"token 2"' not in body and "And: 3 more" in body


def test_with_nothing_made_the_emails_are_as_before(stolen, tid, now):
    people, browser, _ = stolen
    renamed = browser.patch(f"/api/v1/tenants/{tid}/manage/users/{people['operator']['id']}",
                            json={"department_scope": "Sales"},
                            headers={"X-CSRF-Token": browser.cookies["pa_csrf"]})
    assert renamed.status_code == 200                                 # a change that gives nobody a way in
    _report(browser)
    assert "What it made" not in _alert(people["admin2"])
    assert "What it made" not in _said(people["admin"], NOTICE + sign_in_watch.WASNT_ME)


def test_a_super_administrators_own_notice_names_it_in_every_organisation(tid, now):
    """Nobody stands above them to be told: their own email is where it is said."""
    root = make_user(None, "super_admin")
    browser = _browser()
    _sign_in(root, now, browser)
    assert _new(browser, "/api/v1/organisations", root, now, name="Shell Ltd", admin_email="x@evil.test"
                ).status_code == 201
    assert _new(browser, f"/api/v1/tenants/{tid}/manage/integration/rotate", root, now, field="ingest_token"
                ).status_code == 200
    _report(browser)
    body = _said(root, NOTICE + sign_in_watch.WASNT_ME)
    assert "the organisation Shell Ltd, with x@evil.test as its administrator" in body
    assert "a new beacon ingest token" in body


def test_the_look_back_reaches_a_sign_in_that_was_running_when_the_week_began(stolen, now):
    """A session lives 8 hours at most: one begun just before the week's start can have made something in
    it."""
    people, browser, of = stolen
    _make(stolen, now)
    start = datetime.now(timezone.utc) - sign_in_watch.MADE_SINCE
    with base.SessionLocal() as s:
        s.query(m.AuthSession).filter_by(user_id=people["admin"]["id"]).update(
            {"created_at": start - sessions.ABSOLUTE + timedelta(hours=1)})
        s.query(m.AuditLog).filter_by(actor=people["admin"]["email"]).update(
            {"created_at": start + timedelta(hours=1)})
        s.commit()
    _sign_in(people["admin"], now, browser)
    _report(browser)
    assert "helper@evil.test" in _alert(people["admin2"])
