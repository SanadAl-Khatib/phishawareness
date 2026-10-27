"""The administrators' "To review" list (Phase 7a; design calls N20, N43-N45 and the
user's Gate 1 answers Q2, Q4 (a)).

* What waits: the sign-in watch's events put on the list (listed_at) and not yet
  reviewed - copied device cookies, too many wrong codes after the password,
  locks, a session used from another browser, wrong codes from a new network,
  "This wasn't me". The high-risk ones (Q2) are marked.
* Who sees an entry: exactly whoever is told of that account's high-risk events
  (sign_in_watch.admins_to_tell) - an organisation's administrators see its
  accounts but their own; the super administrator sees the organisation
  administrators' own, and the accounts of an organisation with no active
  administrator; a super administrator's own entries are nobody's.
* Reviewed (with an optional note) takes an entry off the list - on the record;
  the reviewed ones of the last 90 days can be looked at again.
* Only administrators; by cookie every change needs the session's CSRF value.
"""
from datetime import timedelta

import pytest

import app.db.base as base
from app.db import models as m
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import make_user
from app.tests.test_sign_in_watch import _browser, _org, _sign_in

tid, clock = watch.tid, watch.clock      # its fixtures: an organisation with a portal token, a set clock
R = "/api/v1/review"
K = m.SignInEventKind


def _listed(user, kind, *, minutes_ago=0, clock, listed=True, network="198.51.100.0/24"):
    at = clock[0] - timedelta(minutes=minutes_ago)
    with base.SessionLocal() as s:
        row = m.SignInEvent(user_id=user["id"], app=m.SessionApp.console, kind=kind,
                            ua_family="Chrome on Windows", ip_prefix=network, created_at=at,
                            notified_at=at, listed_at=at if listed else None)
        s.add(row)
        s.commit()
        return row.id


def _admin_browser(user, clock):
    browser = _browser()
    _sign_in(user, clock, browser)
    return browser


def _entries(browser, state=None):
    r = browser.get(R, params={"state": state} if state else None)
    assert r.status_code == 200, r.text
    return r.json()["entries"]


def _review(browser, entry_id, note=None, csrf=True):
    headers = {"X-CSRF-Token": browser.cookies.get("pa_csrf")} if csrf else {}
    return browser.post(f"{R}/{entry_id}/reviewed", json={} if note is None else {"note": note},
                        headers=headers)


@pytest.fixture
def people(tid, clock):
    """_org's people, an organisation with nobody to administer it, and events
    that wait on the list (one of each person's) plus one that does not."""
    people = _org(tid)
    with base.SessionLocal() as s:
        lonely = m.Tenant(name="Fabrikam")
        s.add(lonely)
        s.commit()
        lonely_id = lonely.id
    people["alone"], people["lonely_id"] = make_user(lonely_id, "operator"), lonely_id
    people["viewer"] = make_user(tid, "dept_viewer", department_scope="Sales")
    for minutes, (name, kind) in enumerate([("operator", K.copied_device), ("admin2", K.code_lock),
                                            ("admin", K.different_browser), ("foreign", K.wasnt_me),
                                            ("alone", K.tries_used_up), ("boss", K.network_code_failed)]):
        people[f"{name}_event"] = _listed(people[name], kind, minutes_ago=minutes, clock=clock)
    _listed(people["operator"], K.new_device, minutes_ago=10, clock=clock, listed=False)
    return people


# --- who sees what ---------------------------------------------------------------------------------
def test_an_organisation_administrator_sees_their_organisations_accounts_but_their_own(people, clock):
    entries = _entries(_admin_browser(people["admin"], clock))
    assert [(e["account"], e["kind"], e["high"]) for e in entries] == [
        (people["operator"]["email"], "copied_device", True),             # newest first
        (people["admin2"]["email"], "code_lock", True)]
    first = entries[0]
    assert (first["role"], first["organisation"], first["app"], first["browser"], first["network"]) == (
        "operator", "Northwind", "console", "Chrome on Windows", "198.51.100.0/24")
    assert first["reviewed_at"] is None and first["id"] == people["operator_event"]


def test_the_super_administrator_sees_the_organisation_administrators_and_the_unadministered(people, clock):
    entries = _entries(_admin_browser(people["boss"], clock))
    assert sorted((e["account"], e["kind"], e["high"]) for e in entries) == sorted([
        (people["admin2"]["email"], "code_lock", True),
        (people["admin"]["email"], "different_browser", True),
        (people["foreign"]["email"], "wasnt_me", True),
        (people["alone"]["email"], "tries_used_up", False)])              # its own: nobody's


def test_an_organisation_whose_administrator_is_disabled_is_the_super_administrators(people, clock):
    with base.SessionLocal() as s:
        abandoned = m.Tenant(name="Tailspin")
        s.add(abandoned)
        s.commit()
        abandoned_id = abandoned.id
    left = make_user(abandoned_id, "org_admin")
    worker = make_user(abandoned_id, "operator")
    with base.SessionLocal() as s:
        s.get(m.User, left["id"]).status = m.UserStatus.disabled
        s.commit()
    entry = _listed(worker, K.code_lock, clock=clock)
    assert entry in [e["id"] for e in _entries(_admin_browser(people["boss"], clock))]


@pytest.mark.parametrize("who", ["operator", "viewer"])
def test_only_administrators_see_the_list(people, clock, who):
    browser = _admin_browser(people[who], clock)
    assert browser.get(R).status_code == 403
    assert _review(browser, people["operator_event"]).status_code == 403


def test_only_the_last_90_days_are_listed(people, clock):
    old = _listed(people["operator"], K.code_lock, minutes_ago=91 * 24 * 60, clock=clock)
    assert old not in [e["id"] for e in _entries(_admin_browser(people["admin"], clock))]


# --- reviewed --------------------------------------------------------------------------------------
def test_reviewed_takes_an_entry_off_the_list(people, clock, tid):
    browser = _admin_browser(people["admin"], clock)
    r = _review(browser, people["operator_event"], note="Asked them - it was their new laptop.")
    assert (r.status_code, r.json()) == (200, {"status": "reviewed"})
    assert [e["id"] for e in _entries(browser)] == [people["admin2_event"]]
    reviewed = _entries(browser, "reviewed")
    assert [(e["id"], e["reviewed_by"], e["note"]) for e in reviewed] == [
        (people["operator_event"], people["admin"]["email"], "Asked them - it was their new laptop.")]
    assert reviewed[0]["reviewed_at"] is not None
    with base.SessionLocal() as s:
        row = s.query(m.AuditLog).filter_by(actor=people["admin"]["email"], action="sign_in_reviewed").one()
        assert row.tenant_id == tid                                  # the account's organisation
        assert row.detail == {"account": people["operator"]["email"], "kind": "copied_device", "note": True}


@pytest.mark.parametrize("note", [None, "", "   "])
def test_a_note_is_optional(people, clock, note):
    browser = _admin_browser(people["admin"], clock)
    assert _review(browser, people["admin2_event"], note=note).status_code == 200
    assert _entries(browser, "reviewed")[0]["note"] is None


def test_the_super_administrator_reviews_for_an_unadministered_organisation(people, clock):
    browser = _admin_browser(people["boss"], clock)
    assert _review(browser, people["alone_event"]).status_code == 200
    with base.SessionLocal() as s:
        assert s.query(m.AuditLog).filter_by(action="sign_in_reviewed").one().tenant_id == people["lonely_id"]


@pytest.mark.parametrize("whose", ["admin_event", "foreign_event", "boss_event"])
def test_nobody_reviews_what_they_cannot_see(people, clock, whose):
    browser = _admin_browser(people["admin"], clock)
    assert _review(browser, people[whose]).status_code == 404


def test_an_entry_is_reviewed_once_and_unknown_ones_are_not_found(people, clock):
    browser = _admin_browser(people["admin"], clock)
    assert _review(browser, people["operator_event"]).status_code == 200
    assert _review(browser, people["operator_event"]).status_code == 404
    assert _review(browser, "no-such-entry").status_code == 404


def test_a_note_has_a_limit(people, clock):
    browser = _admin_browser(people["admin"], clock)
    assert _review(browser, people["operator_event"], note="x" * 501).status_code == 422
    assert _review(browser, people["operator_event"], note="x" * 500).status_code == 200


def test_reviewing_needs_the_csrf_value(people, clock):
    browser = _admin_browser(people["admin"], clock)
    r = _review(browser, people["operator_event"], csrf=False)
    assert r.status_code == 403 and "code" not in r.json()
