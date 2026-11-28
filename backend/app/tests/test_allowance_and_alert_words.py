"""The servers' words of "Allow until" and of the country alerts (Phase 7b, review FX34 - the browser
check's W2, W3, W5 and the portal's ALLOW_UNAVAILABLE causes; design calls N533-N536):
* W2: every "What to do" line ends with a full stop - the administrators' Block alerts (a console
  sign-in; an employee's, through N12) and the wider-allowance alerts;
* W3: the person's emails of an allowance and of its Remove say that an administrator did it - not
  "If this was you, there is nothing to do. If it was not, ...", which is about the person's own act;
* W5: the console's wider-allowance alert says what to do - remove it, and where: on the Allowed list,
  where the entry is once allowed - as the portal's does; and both wider-allowance alerts close
  without the reset text, which is about a stolen sign-in;
* the portal hears WHY nothing may be kept: none of its other administrators could be emailed - the
  503 carries the code `not_sent` (PhishAwareness did answer).
Only the client's address, the clock and the mail transport are replaced. The portal's own words are in
its test_allowance_words.py."""
from __future__ import annotations

from app.accounts import sign_in_watch
from app.api import routes_portal, routes_review
from app.mail import mailer
from app.tests import test_allow_until as allow
from app.tests import test_allowance_remove as removal
from app.tests import test_portal_allowed as told
from app.tests import test_portal_countries as pc
from app.tests import test_portal_security_alerts as alerts
from app.tests import test_portal_step_up as step_up
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import make_user

org = allow.org                                                  # the Northwind of test_allow_until
tid, clock, roster = watch.tid, watch.clock, alerts.roster       # N12's organisation and its roster
portal, acme, admin = step_up.portal, step_up.tid, told.admin    # the portal server and Acme's admin


# --- W2: the Block alerts' "What to do" ------------------------------------------------------------------
def test_the_block_alerts_what_to_do_ends_with_a_full_stop(org):
    allow._blocked(org["amy"])
    [(_, body)] = [x for x in allow._bodies("boss@northwind.test") if sign_in_watch.BLOCKED_ADMIN in x[0]]
    assert ("What to do: if the owner really is there, you can allow it: in the console, open To review - "
            "the choice is on this sign-in's entry.\n") in body


def test_the_employee_block_alerts_what_to_do_ends_with_a_full_stop(roster, clock):
    people = pc._org(roster)
    pc._trusts(roster)
    assert pc._alert(roster, kind="blocked_country", country="US").status_code == 200
    [(_, body)] = pc._bodies(people["admin"]["email"])
    assert ("What to do: if the employee really is there, you can allow it: on the portal's admin pages, "
            "open Activity - the choice is on this sign-in's entry.\n") in body


# --- W3: the person's emails of an allowance and of its Remove --------------------------------------------
def test_the_persons_emails_say_an_administrator_allowed_it_and_withdrew_it(org):
    entry = allow._blocked(org["amy"])
    r = allow._allow(org["boss"], entry, scope="these")
    assert r.status_code == 200, r.text
    assert removal._remove(org["boss2"], r.json()["allowance"]["id"]).status_code == 200
    bodies = allow._bodies("amy@northwind.test")
    [allowed] = [body for subject, body in bodies if routes_review.ALLOWED in subject]
    [withdrawn] = [body for subject, body in bodies if routes_review.WITHDRAWN in subject]
    assert ("An administrator gave you this permission: there is nothing to do. If you did not ask for it, "
            "tell an administrator of your organisation - they can remove it.\n") in allowed
    assert ("An administrator withdrew it: there is nothing to do. If you still need to sign in from there, "
            "ask an administrator of your organisation.\n") in withdrawn
    for body in (allowed, withdrawn):
        assert "If this was you" not in body and "If it was not" not in body
        assert "This notice has no links on purpose" in body


# --- W5: the wider-allowance alerts ---------------------------------------------------------------------
def test_the_wider_allowance_alert_says_to_remove_it_and_where(org):
    entry = allow._blocked(org["amy"])
    assert allow._allow(org["boss"], entry, scope="chosen", countries=["US", "JP"]).status_code == 200
    [(_, body)] = [x for x in allow._bodies("boss2@northwind.test") if routes_review.WIDER_ADMIN in x[0]]
    assert ("What to do: if it should not be, remove it: in the console, open To review, then Allowed - it "
            "is on the account's stopped sign-in.\n") in body
    assert ("The account's owner was told too. If you do not know why it was given, ask the administrator "
            "who gave it. Open PhishAwareness yourself - type its address or use your own bookmark, not a "
            "link in an email.\n") in body
    assert "reset link" not in body and "two-step" not in body


def test_the_portals_wider_allowance_alert_says_where_and_closes_without_the_reset_text(portal, acme, admin):
    _, h = admin
    make_user(acme, "org_admin", email="boss2@acme.test")
    assert told._tell(portal, h, acme).json() == {"status": "ok"}
    [(_, body)] = told._alerts("boss2@acme.test")
    assert ("What to do: if it should not be, remove it: on the portal's admin pages, open Activity, then "
            "Allowed - it is on the employee's stopped sign-in.\n") in body
    assert ("If you do not know why it was given, ask the administrator who gave it. Open the portal's admin "
            "pages yourself - type their address or use your own bookmark, not a link in an email.\n") in body
    assert "two-step" not in body and "reported it" not in body


# --- the portal hears why nothing may be kept ---------------------------------------------------------
def test_no_administrator_emailed_is_answered_with_its_own_code(portal, acme, admin, monkeypatch):
    _, h = admin
    make_user(acme, "org_admin", email="boss2@acme.test")

    def refused(mail):
        raise mailer.MailDeliveryError("the mail server refused it")

    monkeypatch.setattr(mailer, "send", refused)
    r = told._tell(portal, h, acme)
    assert (r.status_code, r.json()) == (503, {"detail": routes_portal.NOT_SENT, "code": "not_sent"})
