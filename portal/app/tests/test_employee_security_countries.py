"""The countries on an employee's own Security page (Phase 7b, step 9 item 2:
N410 - the backend's test_event_countries.py, for the portal).

Each event of GET /api/portal/security says where its network is, as the
Activity list does (sign_in_watch.where_from): for `outside_country` and
`blocked_country` as it was written - the registries' answer, the lookup
service's, the countries that were outside; for every other kind, the
registries' answer for its network now - in memory, no read. Codes with
their names ("France (FR)", "a private network", "an unknown country").
Only the client's address, the clock and PhishAwareness are replaced; the
country data is the made-up sample (2.x France, 3.x the US, 5.x Germany)."""
from __future__ import annotations

import app.db as dbm
from app import countries
from app.accounts import sign_in_watch
from app.tests import test_employee_sign_in_countries as c

mail_env, table, clock, people = c.mail_env, c.table, c.clock, c.people          # their fixtures
PAGE = "/api/portal/security"
FRANCE = {"code": "FR", "name": "France (FR)"}
GERMANY = {"code": "DE", "name": "Germany (DE)"}
STATES = {"code": "US", "name": "United States (US)"}
UNKNOWN = {"code": "unknown", "name": "an unknown country"}


def _page(ip=c.FR_IP) -> list[dict]:
    """Ann signs in from `ip` and reads her own Security page: its events."""
    browser, _, done = c._code_step(ip)
    assert done.status_code == 200, done.text
    r = browser.get(PAGE)
    assert r.status_code == 200, r.text
    return r.json()["events"]


def _written(kind, *, network, detail=None) -> None:
    """An event as the sign-in watch writes it (the reader is what is tested)."""
    with dbm.SessionLocal() as db:
        sign_in_watch._event(db, c._id(c.ANN), kind, session_id=None, family=None, network=network, now=c.NOW,
                             detail=detail, listed=True)
        db.commit()


def _by_kind(events) -> dict:
    return {e["kind"]: e["country"] for e in events}


# --- the two country kinds: as they were written ------------------------------------------------------
def test_a_blocked_sign_in_says_where_it_was_on_her_security_page(people):
    c._set("block")
    assert c._code_step(c.US_IP)[2].status_code == 403                    # stopped: from the US
    stopped = _by_kind(_page())["blocked_country"]                        # then in from France
    assert stopped == {"files": STATES, "lookup": None, "outside": [STATES]}


def test_a_sign_in_let_in_by_alert_says_an_unknown_country_in_words(people):
    c._set("alert")
    assert _by_kind(_page(c.UNLISTED_IP))["outside_country"] == {"files": UNKNOWN, "lookup": None,
                                                                 "outside": [UNKNOWN]}


def test_both_answers_are_said_when_the_lookup_was_asked(people):
    """The files put the network in France, the lookup service in Germany
    (N205): both, and Germany the one outside."""
    _written(sign_in_watch.BLOCKED_KIND, network="2.1.2.0/24",
             detail={"country": "FR", "second": "DE", "outside": ["DE"], "admins": True})
    assert _by_kind(_page())["blocked_country"] == {"files": FRANCE, "lookup": GERMANY, "outside": [GERMANY]}


def test_the_country_kinds_say_theirs_with_no_country_data_now(people, monkeypatch):
    _written(sign_in_watch.OUTSIDE_KIND, network="3.200.1.0/24",
             detail={"country": "US", "outside": ["US"], "admins": True})
    _written(sign_in_watch.COPIED_KIND, network="2.1.2.0/24")
    browser, _, done = c._code_step(c.FR_IP)
    assert done.status_code == 200, done.text
    monkeypatch.setattr(countries, "_table", None)
    said = _by_kind(browser.get(PAGE).json()["events"])
    assert said["outside_country"] == {"files": STATES, "lookup": None, "outside": [STATES]}
    assert said["copied_device"] is None                                  # another kind: nothing to say


# --- every other kind: the files' answer for its network now ---------------------------------------
def test_another_kind_says_where_its_network_is_now(people):
    _written(sign_in_watch.COPIED_KIND, network="2.1.2.0/24")
    _written(sign_in_watch.DIFFERENT_BROWSER_KIND, network="192.168.1.0/24")
    _written(sign_in_watch.WASNT_ME_KIND, network=None)
    said = _by_kind(_page(c.DE_IP))
    assert said["copied_device"] == {"files": FRANCE, "lookup": None, "outside": []}
    assert said["different_browser"] == {"files": {"code": "private", "name": "a private network"},
                                         "lookup": None, "outside": []}
    assert said["wasnt_me"] is None
