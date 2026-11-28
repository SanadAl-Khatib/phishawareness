"""The portal's words of "Allow until" (Phase 7b, review FX34 - the browser check's W3 and the
ALLOW_UNAVAILABLE causes; design calls N533-N536; the backend's twin is test_allowance_and_alert_words.py):
* W3: the employee's emails of an allowance and of its Remove say that an administrator did it - not
  "If this was you, there is nothing to do. If it was not, ...", which is about the employee's own act;
* when nothing was allowed because PhishAwareness could not tell the other administrators of a wider
  choice, the administrator hears the cause: it did not answer (as before); it answered that none of them
  could be emailed (its 503 `not_sent`); or it refused (a 403, 404 or 422 of its own - the portal's
  connection, a sign-in no portal proved). With "All countries" the code was used by then: the step-up
  came first (its day of wider allowances full: agent D's ALLOW_DAY_FULL_CODE, tested with FX46).
The real routes run; PhishAwareness is conftest's fake - or, for the call itself, httpx's answer is."""
from __future__ import annotations

import pytest

from app import pa_client as pa
from app import routes_admin
from app.tests import test_admin_allow_until as allow
from app.tests import test_employee_sign_in_countries as c

mail_env, table, clock, people = c.mail_env, c.table, c.clock, c.people          # their fixtures
WORDS = {"organisation": "T1", "employee": c.ANN, "scope": "listed", "countries": ["US", "JP"],
         "until": allow.TODAY, "stopped_from": ["US"]}


# --- W3: the employee's emails ----------------------------------------------------------------------------
def test_the_employees_emails_say_an_administrator_allowed_it_and_withdrew_it(fake_pa, people):
    entry = allow._blocked()
    boss = allow._admin(fake_pa)
    r = allow._allow(boss, entry)
    assert r.status_code == 200, r.text
    assert allow._remove(boss, r.json()["allowance"]["id"]).status_code == 200
    [(_, allowed)] = allow._notices(routes_admin.ALLOWED)
    [(_, withdrawn)] = allow._notices(routes_admin.WITHDRAWN)
    assert ("An administrator gave you this permission: there is nothing to do. If you did not ask for it, "
            "tell an administrator of your organisation - they can remove it.\n") in allowed
    assert ("An administrator withdrew it: there is nothing to do. If you still need to sign in from there, "
            "ask an administrator of your organisation.\n") in withdrawn
    for body in (allowed, withdrawn):
        assert "If this was you" not in body and "If it was not" not in body
        assert "This notice has no links on purpose" in body


# --- the call that tells PhishAwareness: which answer is which cause ---------------------------------------
@pytest.mark.parametrize(("answer", "code"), [
    (allow._Answer(503, {"detail": "The administrators could not be emailed just now - try again later.",
                         "code": "not_sent"}), "not_sent"),
    (allow._Answer(403, {"detail": "This session was not signed in through the organisation's portal."}),
     None),
    (allow._Answer(404, {"detail": "No such organisation."}), None),
    (allow._Answer(422, {"detail": "until: a day from today to 30 days on"}), None),
])
def test_an_answer_of_phishawareness_is_no_missing_answer(monkeypatch, answer, code):
    monkeypatch.setattr(pa.httpx, "post", lambda url, **kw: answer)
    with pytest.raises(pa.PAError) as said:
        pa.portal_allowed("https://pa.test", "pas_token", True, **WORDS)
    assert not isinstance(said.value, pa.PAUnavailable)
    assert (said.value.status, said.value.code) == (answer.status_code, code)
    assert said.value.detail == answer.json()["detail"]


@pytest.mark.parametrize("answer", [allow._Answer(503, {"detail": "The server is busy - try again."}),
                                    allow._Answer(503), allow._Answer(500), allow._Answer(502)])
def test_a_busy_or_failing_phishawareness_is_still_no_answer(monkeypatch, answer):
    monkeypatch.setattr(pa.httpx, "post", lambda url, **kw: answer)
    with pytest.raises(pa.PAUnavailable):
        pa.portal_allowed("https://pa.test", "pas_token", True, **WORDS)


# --- what the administrator is told ----------------------------------------------------------------------
@pytest.mark.parametrize(("refusal", "status", "said", "with_code"), [
    (pa.PAError("none emailed", status=503, code="not_sent"), 503,
     "PhishAwareness could not email your other administrators just now, so nothing was allowed - they must "
     "hear of a wider choice. Try again later.", False),
    (pa.PAError("none emailed", status=503, code="not_sent"), 503,
     "PhishAwareness could not email your other administrators just now, so nothing was allowed. Try again "
     "later with a new code - the one you typed has been used.", True),
    (pa.PAError("HTTP 403", status=403, detail="This session was not signed in through the organisation's "
                                              "portal."), 403,
     "PhishAwareness refused to tell your other administrators of this wider choice, so nothing was allowed. "
     "Check the PhishAwareness connection under Settings, then sign in again. You can still allow \"These "
     "countries only\".", False),
    (pa.PAError("HTTP 404", status=404, detail="No such organisation."), 403,
     "PhishAwareness refused to tell your other administrators of this wider choice, so nothing was allowed "
     "- the code you typed has been used. Check the PhishAwareness connection under Settings, then sign in "
     "again. You can still allow \"These countries only\".", True),
], ids=["not_sent", "not_sent with a code", "refused", "refused with a code"])
def test_the_administrator_hears_why_nothing_was_allowed(fake_pa, people, refusal, status, said, with_code):
    entry = allow._blocked()
    boss = allow._admin(fake_pa)
    fake_pa.allowed_refusal = refusal
    body = {"code": "123456"} if with_code else {"countries": ["US", "JP"]}
    r = allow._allow(boss, entry, scope="any" if with_code else "chosen", **body)
    assert (r.status_code, r.json()["detail"]) == (status, said)
    assert allow._allowances() == [] and allow._entry(entry) == (None, None)          # nothing kept
    assert allow._records("sign_in_allowed") == [] and allow._notices(routes_admin.ALLOWED) == []
