"""Remove, and where an active allowance shows (Phase 7b, step 6 item 2:
N191, N212, N214; design calls N335 onward).

Any administrator who may act on the person (the "To review" list's own rule)
removes an active allowance: from the next sign-in or request it lets nothing
through; it is on the record and the owner is told. The list carries each
entry's active allowances in every state, and `state=allowed` lists the
entries an allowance is active on - reviewed or not, whatever their age; the
90-day cleanup keeps such an entry while its allowance is active. Only the
client's address, the clock and the mail transport are replaced; the country
data is the made-up sample (2.x France, 3.x the US, 1.0.16.x Japan)."""
from __future__ import annotations

from datetime import timedelta

import pytest

import app.db.base as base
from app.accounts import sessions, upkeep
from app.api import routes_review
from app.db import models as m
from app.tests import test_allow_until as allowing
from app.tests.accounts import login, make_user
from app.tests.test_allow_until import FR, NOTICE, NOW, US, _allow, _blocked, _bodies, _browser, _sign_in

org = allowing.org                        # its fixture: the same organisation, people and setting
K = m.SignInEventKind
REMOVED = "sign_in_allowance_removed"


def _remove(admin, allowance_id, ip=FR):
    client = _browser(ip)
    auth = {"Authorization": f"Bearer {login(client, admin)}"}
    return client.post(f"/api/v1/review/allowances/{allowance_id}/remove", headers=auth)


def _list(admin, state, ip=FR):
    client = _browser(ip)
    auth = {"Authorization": f"Bearer {login(client, admin)}"}
    r = client.get("/api/v1/review", params={"state": state}, headers=auth)
    assert r.status_code == 200, r.text
    return r.json()["entries"]


def _given(admin, entry, **body):
    r = _allow(admin, entry, **body)
    assert r.status_code == 200, r.text
    return r.json()["allowance"]


def _records():
    with base.SessionLocal() as s:
        return [(a.actor, a.detail) for a in s.query(m.AuditLog).filter_by(action=REMOVED)]


# --- Remove ------------------------------------------------------------------------------------------
def test_remove_ends_an_allowance_at_once_and_the_owner_is_told(org):
    amy = org["amy"]
    given = _given(org["boss"], _blocked(amy), scope="these")
    abroad, done = _sign_in(amy, US)
    assert done.status_code == 200                                       # let through while it stands
    r = _remove(org["boss2"], given["id"])                                # not the one who gave it
    assert (r.status_code, r.json()) == (200, {"status": "removed"})
    with base.SessionLocal() as s:
        row = s.get(m.SignInAllowance, given["id"])
        assert (row.removed_by, row.removed_at is not None) == ("boss2@northwind.test", True)
    assert _records() == [("boss2@northwind.test", {"account": "amy@northwind.test", "scope": "listed",
                                                    "countries": ["US"], "until": "2026-11-19",
                                                    "given_by": "boss@northwind.test"})]
    [(subject, body)] = [x for x in _bodies("amy@northwind.test") if routes_review.WITHDRAWN in x[0]]
    assert subject == NOTICE + routes_review.WITHDRAWN
    assert "Was allowed: from United States (US) until the end of 19 November 2026\n" in body
    assert "Withdrawn by: boss2@northwind[.]test\n" in body
    for admin in ("boss@northwind.test", "boss2@northwind.test", "root@example.test"):
        assert [x for x in _bodies(admin) if "withdrawn" in x[0].lower()] == []    # only the owner is told
    r = abroad.get("/api/v1/auth/session")                               # her running session there
    assert (r.status_code, r.json().get("code")) == (401, "outside_country")
    _, done = _sign_in(amy, US)
    assert (done.status_code, done.json()["code"]) == (403, "needs_approval")


def test_each_allowance_is_removed_on_its_own(org, monkeypatch):
    amy = org["amy"]
    entry = _blocked(amy)
    first = _given(org["boss"], entry, scope="these")
    monkeypatch.setattr(sessions, "_now", lambda: NOW + timedelta(minutes=1))
    second = _given(org["boss"], entry, scope="chosen", countries=["US", "JP"])
    [listed] = _list(org["boss2"], "allowed")
    assert listed["allowances"] == [second, first]                       # newest first, as the entries
    assert _remove(org["boss2"], first["id"]).status_code == 200
    [listed] = _list(org["boss2"], "allowed")
    assert (listed["id"], listed["allowances"]) == (entry, [second])
    assert _sign_in(amy, US)[1].status_code == 200                       # the other still lets the US in


def test_who_may_remove_which(org):
    given = _given(org["boss"], _blocked(org["amy"]), scope="these")["id"]
    assert _remove(org["elsewhere"], given, ip="5.1.1.9").status_code == 404    # another organisation's
    assert _remove(org["root"], given).status_code == 404               # not an account root reviews here
    assert _remove(org["boss"], "no-such-allowance").status_code == 404
    for role in ("operator", "dept_viewer"):
        assert _remove(make_user(org["tid"], role), given).status_code == 403
    assert _records() == []
    assert _remove(org["boss"], given).status_code == 200               # the giver may too
    assert _remove(org["boss2"], given).status_code == 404              # removed already
    assert len(_records()) == 1


def test_nobody_removes_their_own_and_another_administrator_may(org):
    given = _given(org["root"], _blocked(org["boss"]), scope="these")["id"]
    r = _remove(org["boss"], given)
    assert (r.status_code, r.json()["detail"]) == (404, routes_review.NO_ALLOWANCE)
    assert _remove(org["root"], given).status_code == 200


def test_the_date_said_is_the_organisations_own_day(org):
    """New York's 19 November ends at 05:00 UTC on the 20th: the record and
    the owner's notice say the 19th."""
    with base.SessionLocal() as s:
        s.get(m.SignInCountries, org["tid"]).time_zone = "America/New_York"
        s.commit()
    given = _given(org["boss"], _blocked(org["amy"]), scope="these")
    assert given["until"].startswith("2026-11-20T05:00:00")
    assert _remove(org["boss2"], given["id"]).status_code == 200
    assert _records()[0][1]["until"] == "2026-11-19"
    [(_, body)] = [x for x in _bodies("amy@northwind.test") if routes_review.WITHDRAWN in x[0]]
    assert "until the end of 19 November 2026\n" in body


def test_with_the_setting_gone_the_date_is_said_by_utc(org):
    given = _given(org["boss"], _blocked(org["amy"]), scope="these")
    with base.SessionLocal() as s:
        s.delete(s.get(m.SignInCountries, org["tid"]))
        s.commit()
    assert _remove(org["boss2"], given["id"]).status_code == 200
    assert _records()[0][1]["until"] == "2026-11-19"                     # 23:00 UTC on the 19th


def test_an_allowance_that_ran_out_is_not_removed(org, monkeypatch):
    given = _given(org["boss"], _blocked(org["amy"]), scope="these")["id"]
    with base.SessionLocal() as s:
        end = s.get(m.SignInAllowance, given).until
    monkeypatch.setattr(sessions, "_now", lambda: end)
    assert _remove(org["boss2"], given).status_code == 404
    assert _records() == [] and [x for x in _bodies("amy@northwind.test")
                                 if routes_review.WITHDRAWN in x[0]] == []


# --- where an active allowance shows -------------------------------------------------------------------
def test_an_entry_carries_its_active_allowances_and_allowed_lists_it(org, monkeypatch):
    entry = _blocked(org["amy"])
    open_before = [x for x in _list(org["boss2"], "open") if x["id"] == entry]
    assert len(open_before) == 1 and open_before[0]["allowances"] == []
    given = _given(org["boss"], entry, scope="chosen", countries=["US", "JP"])
    [reviewed] = [x for x in _list(org["boss2"], "reviewed") if x["id"] == entry]
    assert reviewed["allowances"] == [given]
    assert set(given) == {"id", "scope", "countries", "until", "granted_by"}
    assert [(x["id"], x["allowances"]) for x in _list(org["boss2"], "allowed")] == [(entry, [given])]
    assert [x for x in _list(org["boss2"], "open") if x["id"] == entry] == []
    with base.SessionLocal() as s:
        end = s.get(m.SignInAllowance, given["id"]).until
    monkeypatch.setattr(sessions, "_now", lambda: end)                   # it has run out
    [reviewed] = [x for x in _list(org["boss2"], "reviewed") if x["id"] == entry]
    assert reviewed["allowances"] == [] and _list(org["boss2"], "allowed") == []


def test_allowed_lists_only_what_the_administrator_reviews(org):
    _given(org["boss"], _blocked(org["amy"]), scope="these")
    assert len(_list(org["boss2"], "allowed")) == 1
    assert _list(org["elsewhere"], "allowed", ip="5.1.1.9") == []
    assert _list(org["root"], "allowed") == []


def test_a_removed_allowance_shows_nowhere(org):
    entry = _blocked(org["amy"])
    given = _given(org["boss"], entry, scope="these")
    assert _remove(org["boss2"], given["id"]).status_code == 200
    [reviewed] = [x for x in _list(org["boss2"], "reviewed") if x["id"] == entry]
    assert reviewed["allowances"] == [] and _list(org["boss2"], "allowed") == []


def test_an_old_entry_stays_listed_and_kept_while_its_allowance_is_active(org, monkeypatch):
    """The entry is past the list's 90 days and the cleanup's: `allowed` still
    lists it, and the cleanup keeps it until its allowance has ended."""
    entry = _blocked(org["amy"])                                         # at NOW
    later = NOW + timedelta(days=89)
    monkeypatch.setattr(sessions, "_now", lambda: later)
    given = _given(org["boss"], entry, scope="these", until=str((later + timedelta(days=7)).date()))
    then = NOW + timedelta(days=91)
    monkeypatch.setattr(sessions, "_now", lambda: then)
    assert [x for x in _list(org["boss2"], "reviewed") if x["id"] == entry] == []
    assert [(x["id"], x["allowances"]) for x in _list(org["boss2"], "allowed")] == [(entry, [given])]
    upkeep.cleanup(then)
    with base.SessionLocal() as s:
        assert s.get(m.SignInEvent, entry) is not None                   # kept while it is active
    assert _remove(org["boss2"], given["id"]).status_code == 200
    upkeep.cleanup(then)
    with base.SessionLocal() as s:
        assert s.get(m.SignInEvent, entry) is None                       # ... and goes once it is removed


def test_an_allowance_without_its_entry_keeps_no_other_entry_from_the_cleanup(org):
    """An active allowance whose entry is gone (event_id NULL) must not hold
    every old entry back (a NULL in NOT IN would)."""
    with base.SessionLocal() as s:
        s.add(m.SignInAllowance(user_id=org["amy"]["id"], scope=m.AllowanceScope.any,
                                until=NOW + timedelta(days=3), granted_by="boss@northwind.test"))
        old = m.SignInEvent(user_id=org["amy"]["id"], app=m.SessionApp.console, kind=K.new_device,
                            created_at=NOW - timedelta(days=91))
        s.add(old)
        s.commit()
        old_id = old.id
    upkeep.cleanup(NOW)
    with base.SessionLocal() as s:
        assert s.get(m.SignInEvent, old_id) is None


@pytest.mark.parametrize("state", ["open", "reviewed", "allowed"])
def test_operators_and_viewers_see_no_list(org, state):
    client = _browser(FR)
    auth = {"Authorization": f"Bearer {login(client, make_user(org['tid'], 'operator'))}"}
    assert client.get("/api/v1/review", params={"state": state}, headers=auth).status_code == 403
