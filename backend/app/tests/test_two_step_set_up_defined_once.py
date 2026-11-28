"""One definition of "two-step sign-in is set up", and the server console's
reset at its edges (Phase 6b review FX20 / C4 + P8).

"Set up" had three definitions: app/accounts/mfa.py (a confirmed secret),
the users list (a confirmation time) and the server console's reset (any
row at all). So the console "reset" a super administrator who was only
half way through setting it up - ended that sign-in, wrote the audit row and
mailed "was reset" - where the route answers 409 for the same state. Now
everything asks mfa: is_set_up, and set_up_ids for a list. The console's
`--email ""` (an unset shell variable) no longer counts as no address - it
reset the only super administrator - and a notice that may not have gone out
is warned about.
"""
import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app import admin_recovery
from app.accounts import mfa
from app.db import models as m
from app.mail import mailer
from app.main import app
from app.tests.accounts import make_user, sent_mail, sign_in


@pytest.fixture
def org(fresh_db, dev_mail):
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Northwind")
        s.add(tenant)
        s.commit()
        return tenant.id


def _half_set_up(user, session_id="the-sign-in"):
    """At the QR screen: a secret waits, nothing is confirmed."""
    with base.SessionLocal() as s:
        mfa.begin(s, user["id"], session_id)
        s.commit()


def _audit():
    with base.SessionLocal() as s:
        return s.query(m.AuditLog).filter_by(action="reset_two_step").count()


def test_mfa_says_which_accounts_have_it_set_up(org):
    done = make_user(org, "operator")
    halfway = make_user(org, "operator", two_step=False)
    _half_set_up(halfway)
    never = make_user(org, "operator", two_step=False)
    with base.SessionLocal() as s:
        assert mfa.set_up_ids(s, [done["id"], halfway["id"], never["id"]]) == {done["id"]}
        assert mfa.set_up_ids(s, []) == set()
        assert [mfa.is_set_up(s, u["id"]) for u in (done, halfway, never)] == [True, False, False]


def test_the_users_list_asks_mfa(org):
    boss = make_user(org, "org_admin")
    odd = make_user(org, "operator")
    with base.SessionLocal() as s:                     # a confirmation time without a secret: not set up
        s.query(m.UserTotp).filter_by(user_id=odd["id"]).update({"secret": None})
        s.commit()
    browser = TestClient(app)
    sign_in(browser, boss["email"], boss["password"])
    listed = {u["email"]: u["two_step"] for u in browser.get(f"/api/v1/tenants/{org}/manage/users").json()}
    assert (listed[boss["email"]], listed[odd["email"]]) == (True, False)
    with base.SessionLocal() as s:
        assert not mfa.is_set_up(s, odd["id"])


def test_a_super_administrator_half_way_through_setting_it_up_has_nothing_to_reset(org, capsys):
    root = make_user(None, "super_admin", two_step=False)
    _half_set_up(root)
    assert admin_recovery.main(["--reset-two-step"]) == 3
    assert "nothing to reset" in capsys.readouterr().err
    assert _audit() == 0
    with base.SessionLocal() as s:                     # the waiting secret is left as it was
        assert s.query(m.UserTotp).filter_by(user_id=root["id"]).one().pending_secret
    assert mailer.wait_until_sent() and sent_mail(root["email"]) == []


@pytest.mark.parametrize("blank", ["", "   "])
def test_an_empty_address_is_refused_not_taken_for_none(org, capsys, blank):
    root = make_user(None, "super_admin")
    assert admin_recovery.main(["--reset-two-step", "--email", blank]) == 3
    assert "--email is empty" in capsys.readouterr().err
    with base.SessionLocal() as s:
        assert mfa.is_set_up(s, root["id"])
    assert _audit() == 0


def test_an_empty_address_alone_is_still_no_action(org):
    with pytest.raises(SystemExit) as stopped:
        admin_recovery.main(["--email", ""])
    assert stopped.value.code == 2


def test_a_notice_that_may_not_have_gone_out_is_warned_about(org, capsys, monkeypatch):
    root = make_user(None, "super_admin")
    with monkeypatch.context() as unsent:          # the script's wait only - not the teardown's (FX129)
        unsent.setattr(mailer, "wait_until_sent", lambda *a, **k: False)
        assert admin_recovery.main(["--reset-two-step"]) == 0          # the reset itself happened
    captured = capsys.readouterr()
    assert "was reset" in captured.out
    assert root["email"] in captured.err and "may not have gone out" in captured.err
    with base.SessionLocal() as s:
        assert not mfa.is_set_up(s, root["id"])


def test_a_changed_account_says_whether_it_has_it_set_up(org):
    boss = make_user(org, "org_admin")
    done = make_user(org, "operator")
    halfway = make_user(org, "operator", two_step=False)
    _half_set_up(halfway)
    browser = TestClient(app)
    sign_in(browser, boss["email"], boss["password"])
    headers = {"X-CSRF-Token": browser.cookies["pa_csrf"]}
    answers = [browser.patch(f"/api/v1/tenants/{org}/manage/users/{u['id']}",
                             json={"role": "dept_viewer", "department_scope": "Finance"}, headers=headers)
               for u in (done, halfway)]
    assert [(r.status_code, r.json()["two_step"]) for r in answers] == [(200, True), (200, False)]
