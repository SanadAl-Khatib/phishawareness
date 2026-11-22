"""The administrators' alerts say where the reset is (Phase 7a, the user's Gate 2 answer F3, point 3 - the
browser checks' point 16).

* The alert after "This wasn't me" (and every other alert of an account - one template) said "you can reset
  their password or two-step sign-in there": "there" read as the "To review" list, which has no reset. It
  names the console's place now: Manage, then Users, the buttons on the account's row ("Send reset link",
  "Reset two-step sign-in") - and that an organisation administrator's account is the super administrator's
  to manage (ManageUsers.jsx `manageable`), who opens its organisation first (Manage needs one).
* The employees' alert (N12) said "you can reset the employee's two-step sign-in there" after "under
  Activity": the reset is not on the Activity page. It names the portal's place now: Employees, the
  employee's View, the button "Reset two-step sign-in".
"""
from app.mail import mailer
from app.tests import test_portal_security_alerts as alerts
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import sent_mail
from app.tests.test_security_page import S, _post
from app.tests.test_sign_in_watch import ALERT, _browser, _org, _sign_in

tid, clock = watch.tid, watch.clock      # its fixtures: an organisation with a portal token, a set clock
roster, _alert = alerts.roster, alerts._alert   # the N12 tests' employees and their request

CONSOLE_RESET = ("If you cannot reach the owner, you can send them a new reset link or reset their "
                 "two-step sign-in: in the console, open Manage, then Users - the buttons are on the "
                 "account's row. An organisation administrator's account is managed by the super "
                 "administrator, who opens its organisation first.")
PORTAL_RESET = ("If someone else may have their sign-in, you can reset the employee's two-step sign-in: "
                "on the portal's admin pages, open Employees, then the employee's View - the button is "
                "Reset two-step sign-in.")


def _alerts_to(email) -> list[str]:
    assert mailer.wait_until_sent()
    return [msg["body"] for msg in sent_mail(email) if msg["subject"].startswith(ALERT)]


def test_the_alert_after_this_wasnt_me_says_where_the_reset_is(tid, clock):
    people = _org(tid)
    victim = people["operator"]
    browser = _browser()
    _sign_in(victim, clock, browser)
    assert _post(browser, f"{S}/wasnt-me").status_code == 200
    for admin in ("admin", "admin2"):
        [body] = _alerts_to(people[admin]["email"])
        assert "look at it under To review." in body
        assert CONSOLE_RESET in body
        assert " there." not in body


def test_the_employees_alert_says_where_the_reset_is(roster, clock):
    people = _org(roster)
    assert _alert(roster, kind="wasnt_me").status_code in (200, 202)
    [body] = _alerts_to(people["admin"]["email"])
    assert "look at the employee's sign-ins under Activity." in body
    assert PORTAL_RESET in body
    assert " there." not in body
