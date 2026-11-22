"""The countries on the Security page and on "To review" (Phase 7b, step 6
item 3: N195, N205, N212; design calls N339 onward).

Each event (the Security page) and each entry ("To review") says where its
network is: for `outside_country` and `blocked_country` as it was written -
the registries' answer, the lookup service's, the countries that were
outside; for every other kind, the registries' answer for its network now -
in memory, no read. Codes with their names ("France (FR)", "a private
network", "an unknown country"). Only the client's address, the clock and the
mail transport are replaced; the country data is the made-up sample (2.x
France, 3.x the US, 1.0.16.x Japan)."""
from __future__ import annotations

import app.db.base as base
from app import countries
from app.accounts import sign_in_watch
from app.db import models as m
from app.tests import test_allow_until as allowing
from app.tests.accounts import login
from app.tests.test_allow_until import FR, NOW, _blocked, _browser, _sign_in

org = allowing.org                        # its fixture: the same organisation, people and setting
K = m.SignInEventKind
FRANCE = {"code": "FR", "name": "France (FR)"}
GERMANY = {"code": "DE", "name": "Germany (DE)"}
STATES = {"code": "US", "name": "United States (US)"}


def _entries(admin, state="open"):
    client = _browser(FR)
    auth = {"Authorization": f"Bearer {login(client, admin)}"}
    r = client.get("/api/v1/review", params={"state": state}, headers=auth)
    assert r.status_code == 200, r.text
    return {x["id"]: x for x in r.json()["entries"]}


def _events(person):
    browser, done = _sign_in(person, FR)
    assert done.status_code == 200, done.text
    r = browser.get("/api/v1/security")
    assert r.status_code == 200, r.text
    return r.json()["events"]


def _written(person, kind, *, network, detail=None, listed=True):
    """An event as the sign-in watch writes it (the reader is what is tested)."""
    with base.SessionLocal() as s:
        row = sign_in_watch._event(s, person["id"], m.SessionApp.console, kind, session_id=None, family=None,
                                   network=network, now=NOW, detail=detail, listed=listed)
        s.commit()
        return row.id


# --- the two country kinds: as they were written ----------------------------------------------------------
def test_a_blocked_sign_in_says_where_it_was_on_the_list_and_on_the_security_page(org):
    entry = _blocked(org["amy"])                                         # from 3.200.1.7: the US
    assert _entries(org["boss"])[entry]["country"] == {"files": STATES, "lookup": None, "outside": [STATES]}
    [event] = [x for x in _events(org["amy"]) if x["kind"] == "blocked_country"]
    assert event["country"] == {"files": STATES, "lookup": None, "outside": [STATES]}


def test_both_answers_are_said_when_the_lookup_was_asked(org):
    """The files put the network in France, the lookup service in Germany
    (N205): both, and Germany the one outside."""
    entry = _written(org["amy"], K.blocked_country, network="2.1.2.0/24",
                     detail={"country": "FR", "second": "DE", "outside": ["DE"], "admins": True})
    said = _entries(org["boss"])[entry]["country"]
    assert said == {"files": FRANCE, "lookup": GERMANY, "outside": [GERMANY]}


def test_an_unknown_country_is_said_in_words(org):
    entry = _blocked(org["amy"], "9.9.9.9")                              # in no block of the files
    unknown = {"code": "unknown", "name": "an unknown country"}
    assert _entries(org["boss"])[entry]["country"] == {"files": unknown, "lookup": None, "outside": [unknown]}


def test_the_two_country_kinds_say_theirs_with_no_country_data_now(org, monkeypatch):
    entry = _written(org["amy"], K.outside_country, network="3.200.1.0/24",
                     detail={"country": "US", "outside": ["US"], "admins": True})
    monkeypatch.setattr(countries, "_table", None)
    assert _entries(org["boss"])[entry]["country"] == {"files": STATES, "lookup": None, "outside": [STATES]}


# --- every other kind: the files' answer for its network now -------------------------------------------
def test_another_kind_says_where_its_network_is_now(org):
    french = _written(org["amy"], K.copied_device, network="2.1.2.0/24")
    private = _written(org["amy"], K.different_browser, network="192.168.1.0/24")
    nowhere = _written(org["amy"], K.wasnt_me, network=None)
    listed = _entries(org["boss"])
    assert listed[french]["country"] == {"files": FRANCE, "lookup": None, "outside": []}
    assert listed[private]["country"] == {"files": {"code": "private", "name": "a private network"},
                                          "lookup": None, "outside": []}
    assert listed[nowhere]["country"] is None
    by_kind = {x["kind"]: x["country"] for x in _events(org["amy"])}
    assert by_kind["copied_device"] == {"files": FRANCE, "lookup": None, "outside": []}
    assert by_kind["wasnt_me"] is None


def test_with_no_country_data_another_kind_says_nothing(org, monkeypatch):
    entry = _written(org["amy"], K.copied_device, network="2.1.2.0/24")
    monkeypatch.setattr(countries, "_table", None)
    assert _entries(org["boss"])[entry]["country"] is None
