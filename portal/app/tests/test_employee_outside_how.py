"""How an employee's entry of the outside kinds came about (Phase 7b, W1's server half; the manager's call
N508; the backend's twin is test_outside_how.py): `how` on every entry of `outside_country` and
`blocked_country` in both of the portal's lists - the Activity review (GET /api/portal/admin/activity/review)
and the employee's Security page (GET /api/portal/security): "sign_in", "session" or "late"
(test_employee_outside_how_late.py); null on every other kind. The real sign-ins and requests run;
PhishAwareness is conftest's fake; only the client's address and the clocks are replaced."""
from __future__ import annotations

from app.tests import test_admin_allow_until as allow
from app.tests import test_employee_session_countries as s
from app.tests import test_employee_sign_in_countries as c
from app.tests.test_admin_activity_review import _event

mail_env, table, clock, people = c.mail_env, c.table, c.clock, c.people          # their fixtures
OUTSIDE_KINDS = ("outside_country", "blocked_country")


def _how(entries) -> list[tuple[str, object]]:
    return [(e["kind"], e.get("how", "absent")) for e in entries if e["kind"] in OUTSIDE_KINDS]


def _lists(fake_pa, browser, admin_ip=c.FR_IP) -> tuple[list, list]:
    """(the Activity review's - an administrator signed in from `admin_ip` -, the employee's Security
    page's)."""
    review = allow._admin(fake_pa, ip=admin_ip).get(allow.REVIEW)
    mine = browser.get("/api/portal/security")
    assert review.status_code == 200 and mine.status_code == 200, (review.text, mine.text)
    return _how(review.json()["entries"]), _how(mine.json()["events"])


def test_a_sign_in_from_outside_is_a_sign_in(fake_pa, people):
    c._set("alert")
    browser, _, r = c._code_step(c.US_IP)
    assert r.status_code == 200, r.text                              # Alert lets it in: on record
    assert _lists(fake_pa, browser) == ([("outside_country", "sign_in")], [("outside_country", "sign_in")])


def test_a_running_sessions_use_from_outside_is_a_session(fake_pa, people):
    running = s._signed_in()                                         # from France
    c._set("block")
    s._from(running, c.US_IP).get(s.SESSION)                         # refused from outside: on record
    assert _lists(fake_pa, running) == ([("blocked_country", "session")], [("blocked_country", "session")])


def test_every_other_kind_says_no_how(fake_pa, people):
    running = s._signed_in()
    _event(c._id(c.ANN), "copied_device")
    review = allow._admin(fake_pa).get(allow.REVIEW).json()["entries"]
    mine = running.get("/api/portal/security").json()["events"]
    [listed] = [e for e in review if e["kind"] == "copied_device"]
    [seen] = [e for e in mine if e["kind"] == "copied_device"]
    assert (listed.get("how", "absent"), seen.get("how", "absent")) == (None, None)
