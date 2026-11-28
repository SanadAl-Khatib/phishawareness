"""A 200 that is not PhishAwareness's own answer is no answer (Phase 7b, the re-review's RQB-2 - FX114; the
manager's call N634). Three calls of the portal's client tell PhishAwareness something its administrators must
hear of, and took any 200 as told without reading it: a wider "Allow until" (portal_allowed), an
administrator's running session outside the trusted countries (portal_outside), and a session the portal
ended for another browser or wrong codes (portal_logout with a reason). Something in front of PhishAwareness
answering 200 - a proxy's page, a wrong address - made the portal keep a widening nobody heard of, or never
tell again. Now each reads its answer's own fields: anything else - no JSON, another shape - is PAUnavailable
(not told): the wider allowance is refused as when PhishAwareness does not answer, the outside session is
told again by a later request. Only httpx.post (the outermost I/O) answers."""
from __future__ import annotations

import logging
from datetime import date

import pytest

import app.db as dbm
from app import models as m
from app import pa_client as pa
from app import routes_admin, security
from app.tests import test_admin_allow_until as allow
from app.tests import test_admin_session_countries as countries
from app.tests import test_employee_sign_in_countries as c

mail_env, table, clock, people = c.mail_env, c.table, c.clock, c.people          # their fixtures
_nothing_told_yet = countries._nothing_told_yet                                     # autouse: the memo
REAL_ALLOWED, REAL_OUTSIDE = pa.portal_allowed, pa.portal_outside                   # before fake_pa's
_Answer = allow._Answer
WORDS = {"organisation": "T1", "employee": c.ANN, "scope": "listed", "countries": ["US", "JP"],
         "until": date(2026, 11, 19), "stopped_from": ["US"]}
NOT_ITS_ANSWER = [_Answer(200), _Answer(200, {}), _Answer(200, {"status": "maybe"}), _Answer(200, ["ok"]),
                  _Answer(200, {"detail": "ok"}), _Answer(200, "ok")]
NOT_ITS_IDS = ["no JSON", "empty", "another status", "a list", "no status", "a string"]


def _answering(monkeypatch, *answers) -> list[str]:
    """httpx.post answers these in turn; the URLs asked."""
    asked, queue = [], list(answers)

    def post(url, **kw):
        asked.append(url)
        return queue.pop(0) if len(queue) > 1 else queue[0]
    monkeypatch.setattr(pa.httpx, "post", post)
    return asked


def _unusable(caught) -> None:
    assert isinstance(caught.value, pa.PAUnavailable) and caught.value.kind == "answer", repr(caught.value)
    assert pa.describe(caught.value).startswith("unusable answer: ")


# --- the client: each call reads its own answer ---------------------------------------------------------
@pytest.mark.parametrize("status", ["ok", "throttled"])
def test_a_wider_allowance_is_told_by_its_own_answers(monkeypatch, status):
    _answering(monkeypatch, _Answer(200, {"status": status}))
    assert pa.portal_allowed("https://pa.test", "pas_token", True, **WORDS) is None


@pytest.mark.parametrize("answer", NOT_ITS_ANSWER, ids=NOT_ITS_IDS)
def test_a_wider_allowance_answered_by_something_else_is_not_told(monkeypatch, answer):
    _answering(monkeypatch, answer)
    with pytest.raises(pa.PAError) as caught:
        pa.portal_allowed("https://pa.test", "pas_token", True, **WORDS)
    _unusable(caught)


def test_a_session_outside_is_told_by_its_own_answer(monkeypatch):
    _answering(monkeypatch, _Answer(200, {"status": "ok"}))
    assert pa.portal_outside("https://pa.test", "pas_token", True, network=c.US_NET, browser=None,
                             country="US", second=None) is None


@pytest.mark.parametrize("answer", NOT_ITS_ANSWER + [_Answer(200, {"status": "throttled"})],
                         ids=[*NOT_ITS_IDS, "the allowance's throttled"])
def test_a_session_outside_answered_by_something_else_is_not_told(monkeypatch, answer):
    _answering(monkeypatch, answer)
    with pytest.raises(pa.PAError) as caught:
        pa.portal_outside("https://pa.test", "pas_token", True, network=c.US_NET, browser=None,
                          country="US", second=None)
    _unusable(caught)


@pytest.mark.parametrize("why", [None, "different_browser"])
def test_a_sign_out_is_told_by_its_own_answer(monkeypatch, why):
    _answering(monkeypatch, _Answer(200, {"status": "logged_out"}))
    assert pa.portal_logout("https://pa.test", "pas_token", why=why) is None


@pytest.mark.parametrize("answer", NOT_ITS_ANSWER + [_Answer(200, {"status": "ok"})],
                         ids=[*NOT_ITS_IDS, "another call's ok"])
def test_a_sign_out_answered_by_something_else_is_not_told(monkeypatch, answer):
    _answering(monkeypatch, answer)
    with pytest.raises(pa.PAError) as caught:
        pa.portal_logout("https://pa.test", "pas_token", why="different_browser",
                         browser="Firefox on Windows", network=c.US_NET)
    _unusable(caught)


# --- what it does to the requests ---------------------------------------------------------------------
def test_a_wider_allowance_answered_by_a_proxys_page_keeps_nothing(fake_pa, people, monkeypatch, caplog):
    """As when PhishAwareness does not answer (N374): 503, nothing kept - not a widening nobody heard of."""
    entry, boss = allow._blocked(), allow._admin(fake_pa)
    monkeypatch.setattr(pa, "portal_allowed", REAL_ALLOWED)
    asked = _answering(monkeypatch, _Answer(200))                           # a 200 page, no JSON
    with caplog.at_level(logging.WARNING, logger="app.routes_admin"):
        r = allow._allow(boss, entry, scope="chosen", countries=["US", "JP"])
    assert (r.status_code, r.json().get("detail")) == (503, routes_admin.ALLOW_UNAVAILABLE), r.text
    assert len(asked) == 1 and asked[0].endswith("/api/v1/auth/portal-session/allowed"), asked
    assert allow._allowances() == [] and allow._entry(entry) == (None, None)
    assert any("unusable answer" in rec.getMessage() for rec in caplog.records)


def test_a_session_outside_answered_by_a_proxys_page_is_told_by_a_later_request(fake_pa, table, clock,
                                                                                 monkeypatch, caplog):
    """As when PhishAwareness cannot be told: refused all the same, logged, and a later request tries again -
    not noted as told for good."""
    browser = countries._signed_in(fake_pa)
    c._set("block")
    monkeypatch.setattr(pa, "portal_outside", REAL_OUTSIDE)
    asked = _answering(monkeypatch, _Answer(200), _Answer(200, {"status": "ok"}))
    away = countries._from(browser, c.US_IP)
    with caplog.at_level(logging.WARNING, logger="app.security"):
        assert countries._said(away.get(countries.OVERVIEW)) == countries.OUTSIDE_401
    assert any("could not be told" in rec.getMessage() and "unusable answer" in rec.getMessage()
               for rec in caplog.records)
    clock[0] += security.CHECK_PAUSE
    assert countries._said(away.get(countries.OVERVIEW)) == countries.OUTSIDE_401
    told = [url for url in asked if url.endswith("/portal-session/outside")]
    assert len(told) == 2                                                    # told again, and done
    clock[0] += security.CHECK_PAUSE
    assert countries._said(away.get(countries.OVERVIEW)) == countries.OUTSIDE_401
    assert len([url for url in asked if url.endswith("/portal-session/outside")]) == 2
    with dbm.SessionLocal() as db:
        assert db.query(m.PortalSignInEvent).count() == 0                   # the admins' are PhishAwareness's
