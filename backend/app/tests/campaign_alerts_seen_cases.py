"""Phase 8, N1404 - the user's answer of 30 Nov ("2. D"): Campaign alerts' "seen" is remembered on the
server, per account. The cases the SQLite tests (test_campaign_alerts_seen.py) and test_postgres.py run alike.

* What an account has seen of a campaign is the campaign's `submitted` figure as the campaigns read serves
  it to that account - one count, one place (N1503). A mark stores the smaller of that figure now and the
  larger of what was stored and the figure the alerts showed (N1513 - it replaced N1501's smaller of the two,
  built as N1657), only when what the account is served now is the department its read named (N1511), and
  only for the campaigns it is served (N1502); no row: nothing seen (everything is new, once).
* Two tabs of one account mark at the same moment - made certain on the engine (`after_cursor_execute`, as
  allow_until_deletion_cases.py): tab 1 is held right after it has read the figures (FIGURES - what is
  stored and the write come after) and tab 2's whole mark comes then. Tab 1 holds the account's row
  (sessions.lock_person - SQLite: the write lock; Postgres: FOR UPDATE): tab 2 waits for it, then stores the
  larger of the two figures (N1513) - never a failure on the key (N1655).
* A campaign deleted at the same moment (Manage's real route), in both orders: the mark first - it holds the
  campaign (Postgres: FOR KEY SHARE; SQLite: the write lock), the deletion waits, then takes the new row
  with it (ON DELETE CASCADE); the deletion first - the mark waits for it, finds the campaign gone and
  stores nothing. Without the holds either order ends in a foreign key error: a 500. So does an account
  removed while its own mark comes: the mark waits, finds it gone, stores nothing.
* A viewer moved to another department at the same moment (N1504), in both orders: the mark first - the
  change waits for the viewer's row, then drops what was just stored; the change first (a department, or
  another role) - the mark waits, reads the account again under its row, finds it served something other
  than the department its read named (N1511), and stores nothing; moved and moved back before the mark takes
  the row - it is served that department again, and the mark is stored, counted for what it is served now
  (N1664). Never a row of the department they left.
* The migration (c7d8e9f0a1b2): the table, its key, its cascades, its downgrade.
"""
from __future__ import annotations

import threading

from fastapi.testclient import TestClient
from sqlalchemy import event, inspect, text

import app.db.base as base
from app.db import models as m
from app.main import app
from app.tests.accounts import login, make_user, own_code
from app.tests.allow_until_cleanup_cases import _waits
from app.tests.allow_until_deletion_cases import _a_write_not_from, _answer, _said, _status
from app.tests.test_department_viewer_campaigns import _campaign, _event, _person, _tenant

SEEN_REVISION = "c7d8e9f0a1b2"
BEFORE = "b6c7d8e9f0a1"
# the one count (N1503) - read by the mark under the account's row; what is stored comes after it (N1513)
FIGURES = ("SELECT INTERACTION_EVENTS.CAMPAIGN_ID AS INTERACTION_EVENTS_CAMPAIGN_ID, "
           "INTERACTION_EVENTS.EVENT_TYPE AS INTERACTION_EVENTS_EVENT_TYPE, COUNT(DISTINCT")
DELETE_CAMPAIGN = "DELETE FROM CAMPAIGNS"                 # Manage's deletion of a campaign, its own row
MOVE_RIGHTS = "DELETE FROM CAMPAIGN_ALERTS_SEEN"          # a change of what an account is served
REMOVE_ACCOUNT = "DELETE FROM USERS"                      # Manage's removal of an account, its own row


def read(client, tid: str, auth: dict) -> dict:
    """The campaigns read, by campaign id."""
    r = client.get(f"/api/v1/tenants/{tid}/dashboard/campaigns", headers=auth)
    assert r.status_code == 200, r.text
    return {c["campaign_id"]: c for c in r.json()}


def mark(client, tid: str, auth: dict, figures: dict, department: str | None = None):
    """The mark: each campaign named with the figure the alerts showed, and the department the read gave
    (N1511: None - the whole organisation - for every role but a department viewer)."""
    return client.post(f"/api/v1/tenants/{tid}/dashboard/campaigns/seen", headers=auth, json={
        "campaigns": [{"campaign_id": cid, "submitted": n} for cid, n in figures.items()],
        "department": department})


def stored(tid: str) -> dict:
    """What the database holds for the organisation: (account, campaign) -> the figure seen."""
    with base.SessionLocal() as db:
        rows = db.execute(text("SELECT user_id, campaign_id, seen FROM campaign_alerts_seen "
                               "WHERE tenant_id = :t"), {"t": tid}).all()
    return {(user, campaign): n for user, campaign, n in rows}


def organisation():
    """An organisation and its campaigns by name: Spring - three people submitted (two of Finance, one of
    Sales); Autumn - one of Finance; Quiet - one of Finance opened it, nobody submitted."""
    tid = _tenant()
    f1, f2, s1 = _person(tid, "Finance"), _person(tid, "Finance"), _person(tid, "Sales")
    camps = {name: _campaign(tid, name) for name in ("Spring", "Autumn", "Quiet")}
    for who in (f1, f2, s1):
        _event(tid, camps["Spring"], who, "submitted")
    _event(tid, camps["Autumn"], f1, "submitted")
    _event(tid, camps["Quiet"], f1, "opened")
    return tid, camps


def signed_in(tid: str | None, role: str = "org_admin", **kw):
    """An account of `role`, signed in on a client of its own: (the client, its headers, the account)."""
    client, account = TestClient(app), make_user(tid, role, **kw)
    return client, {"Authorization": f"Bearer {login(client, account)}"}, account


# --- the read and the mark ---------------------------------------------------------------------------------
def a_mark_is_this_accounts_own() -> None:
    """Point 5: no row - `seen` 0 on every campaign (an integer), everything new. A mark (N1501): the
    smaller of the figure shown and the server's now - Spring shown 2 while 3 submitted (one came after the
    read: it stays new), Autumn shown 5 while 1 submitted (never more than there is). Only for that
    account: another's still 0."""
    tid, camps = organisation()
    client, auth, ann = signed_in(tid)
    other, other_auth, _ = signed_in(tid, "operator")
    first = read(client, tid, auth)
    assert {name: first[cid]["seen"] for name, cid in camps.items()} == {"Spring": 0, "Autumn": 0, "Quiet": 0}
    assert all(type(c["seen"]) is int for c in first.values())
    r = mark(client, tid, auth, {camps["Spring"]: 2, camps["Autumn"]: 5})
    assert (r.status_code, r.json()) == (200, {"status": "seen"}), r.text
    after = read(client, tid, auth)
    assert {name: (after[cid]["submitted"], after[cid]["seen"]) for name, cid in camps.items()} == {
        "Spring": (3, 2), "Autumn": (1, 1), "Quiet": (0, 0)}
    theirs = read(other, tid, other_auth)
    assert {name: theirs[cid]["seen"] for name, cid in camps.items()} == {
        "Spring": 0, "Autumn": 0, "Quiet": 0}
    assert stored(tid) == {(ann["id"], camps["Spring"]): 2, (ann["id"], camps["Autumn"]): 1}


def a_department_viewers_mark_agrees_with_their_read() -> None:
    """N1503: a Sales viewer is served Spring with Sales's figure (1 of the organisation's 3). Marked with
    the organisation's figure, their own - the read's own answer - is stored, and nothing is new for them."""
    tid, camps = organisation()
    client, auth, viewer = signed_in(tid, "dept_viewer", department_scope="Sales")
    admin, admin_auth, _ = signed_in(tid)
    spring = camps["Spring"]
    theirs = read(client, tid, auth)[spring]
    assert (theirs["submitted"], read(admin, tid, admin_auth)[spring]["submitted"]) == (1, 3)
    assert mark(client, tid, auth, {spring: 3}, theirs["department"]).status_code == 200
    assert stored(tid) == {(viewer["id"], spring): theirs["submitted"]}
    again = read(client, tid, auth)[spring]
    assert (again["submitted"], again["seen"]) == (1, 1)


def an_id_of_another_shape_is_refused() -> None:
    """S-2 (N1665): a campaign id that is not the model's own shape - here a NUL, which Postgres's driver
    refuses outright - is refused at the edge, 422, on every engine; nothing is stored."""
    tid, camps = organisation()
    client, auth, _ = signed_in(tid)
    r = mark(client, tid, auth, {camps["Spring"]: 1, "\x00": 1})
    assert r.status_code == 422, r.text
    assert stored(tid) == {}


def the_read_names_the_department_its_figures_count() -> None:
    """N1511: every campaign of the read carries `department` - the department whose people its figures count:
    a viewer's own, None (the whole organisation) for an administrator, an operator, a super administrator."""
    tid, camps = organisation()
    for role, kw, department in (("org_admin", {}, None), ("operator", {"department_scope": "Sales"}, None),
                                 ("dept_viewer", {"department_scope": "Sales"}, "Sales"),
                                 ("super_admin", {}, None)):
        client, auth, _ = signed_in(None if role == "super_admin" else tid, role, **kw)
        listed = read(client, tid, auth)
        assert listed and {c["department"] for c in listed.values()} == {department}, role


def a_tab_read_before_a_move_marks_nothing_after_it() -> None:
    """S-1, N1511: a Finance viewer's tab read the campaigns (Finance's figures); an administrator moves the
    viewer to Sales; the tab's alerts then mark what its read showed, saying "Finance" - nothing is
    stored, the same 200. A read after the move says "Sales" and its figures; that mark is stored."""
    tid, camps = organisation()
    client, auth, viewer, move = _moved(tid)
    spring = camps["Spring"]
    before = read(client, tid, auth)[spring]
    assert (before["department"], before["submitted"]) == ("Finance", 2)
    assert move().status_code == 200
    r = mark(client, tid, auth, {spring: before["submitted"]}, before["department"])
    assert (r.status_code, r.json()) == (200, {"status": "seen"})
    assert stored(tid) == {}
    after = read(client, tid, auth)[spring]
    assert (after["department"], after["submitted"], after["seen"]) == ("Sales", 1, 0)
    assert mark(client, tid, auth, {spring: after["submitted"]}, after["department"]).status_code == 200
    assert stored(tid) == {(viewer["id"], spring): 1}


# --- at the same moment ------------------------------------------------------------------------------
def _meanwhile(after: str, start, seen: dict):
    """An engine listener: once `after` has been sent, `start()` runs in a worker thread, and the listener
    returns when that worker waits for a lock the first one holds (or has ended without waiting)."""
    def listener(conn, cursor, statement, parameters, context, executemany):
        if "worker" in seen or not _said(statement).startswith(after):
            return
        with _a_write_not_from(threading.get_ident()) as began:
            seen["worker"] = threading.Thread(target=start)
            seen["worker"].start()
            seen["waited"] = _waits(seen["worker"], began)
    return listener


def _both(first, after: str, second, seen: dict):
    """`first()`; the moment it has sent `after`, `second()` in a worker. Their answers (or a 500's
    exception)."""
    listener = _meanwhile(after, lambda: seen.update(second=_answer(second)), seen)
    event.listen(base.engine, "after_cursor_execute", listener)
    try:
        said = _answer(first)
    finally:
        event.remove(base.engine, "after_cursor_execute", listener)
    assert "worker" in seen, repr(said)
    seen["worker"].join(30)
    return said, seen["second"]


def _two_hundreds(said, who: str) -> None:
    assert tuple(_status(a) for a in said) == (200, 200), f"{who} = {said}"


def two_tabs_at_once() -> None:
    """Point 4: tab 1 has read the figures - holding the account's row - when tab 2's mark comes: tab 2
    waits, then stores its figure over tab 1's - the larger of the two (N1513). Both 200, one row."""
    tid, camps = organisation()
    _, auth, ann = signed_in(tid)
    tab1, tab2, spring, seen = TestClient(app), TestClient(app), camps["Spring"], {}
    _two_hundreds(_both(lambda: mark(tab1, tid, auth, {spring: 1}), FIGURES,
                        lambda: mark(tab2, tid, auth, {spring: 2}), seen), "(tab 1, tab 2)")
    assert seen["waited"] is True, "tab 2 did not wait for tab 1's hold on the account"
    assert stored(tid) == {(ann["id"], spring): 2}


def _delete_campaign(remover, auth: dict, tid: str, campaign: str):
    return lambda: remover.delete(f"/api/v1/tenants/{tid}/manage/campaigns/{campaign}", headers=auth)


def the_mark_first_then_the_deletion() -> None:
    """The mark holds the account and the campaign (it has read the figures) when another administrator
    deletes the campaign: the deletion waits, then takes the new row with the campaign. Both 200."""
    tid, camps = organisation()
    _, auth, _ = signed_in(tid)
    remover, remover_auth, _ = signed_in(tid)
    tab, spring, seen = TestClient(app), camps["Spring"], {}
    _two_hundreds(_both(lambda: mark(tab, tid, auth, {spring: 3}), FIGURES,
                        _delete_campaign(remover, remover_auth, tid, spring), seen),
                  "(the mark, the deletion)")
    assert seen["waited"] is True, "the deletion did not wait for the mark"
    with base.SessionLocal() as db:
        assert db.get(m.Campaign, spring) is None
    assert stored(tid) == {}, "the row went with its campaign"


def the_deletion_first_then_the_mark() -> None:
    """The deletion has deleted the campaign - not committed yet - when the mark comes: the mark waits,
    finds it gone and stores only the campaign still there. Both 200."""
    tid, camps = organisation()
    _, auth, _ = signed_in(tid)
    remover, remover_auth, _ = signed_in(tid)
    tab, spring, autumn, seen = TestClient(app), camps["Spring"], camps["Autumn"], {}
    _two_hundreds(_both(_delete_campaign(remover, remover_auth, tid, spring), DELETE_CAMPAIGN,
                        lambda: mark(tab, tid, auth, {spring: 3, autumn: 1}), seen),
                  "(the deletion, the mark)")
    assert seen["waited"] is True, "the mark did not wait for the deletion"
    assert list(stored(tid).values()) == [1]


def _moved(tid: str):
    """A Finance viewer (client, headers, account) and the change that moves them to Sales, by an
    administrator of the organisation on a client of their own (not a super administrator: their visit
    note would write meanwhile), who types a code of their own: another role is a higher one."""
    client, auth, viewer = signed_in(tid, "dept_viewer", department_scope="Finance")
    admin, admin_auth, _ = signed_in(tid)

    def move(to: str = "Sales", **change):
        return admin.patch(f"/api/v1/tenants/{tid}/manage/users/{viewer['id']}", headers=admin_auth,
                           json={**(change or {"department_scope": to}), "code": own_code(admin_auth)})
    return client, auth, viewer, move


def the_mark_first_then_a_new_department() -> None:
    """N1504: the viewer's mark holds their row (it has read the figures - Finance's) when an administrator
    moves them to Sales: the change waits, then drops the row just stored. Both 200; nothing of Finance's
    stays."""
    tid, camps = organisation()
    _, auth, _, move = _moved(tid)
    tab, spring, seen = TestClient(app), camps["Spring"], {}
    _two_hundreds(_both(lambda: mark(tab, tid, auth, {spring: 2}, "Finance"), FIGURES, move, seen),
                  "(the mark, the change)")
    assert seen["waited"] is True, "the change did not wait for the mark"
    assert stored(tid) == {}


def a_new_department_first_then_the_mark() -> None:
    """N1504: the change holds the viewer's row and has dropped their rows - not committed yet - when a mark
    of theirs comes, begun as Finance's: the mark waits, then finds them served Sales's figures, and stores
    nothing. Both 200."""
    tid, camps = organisation()
    _, auth, _, move = _moved(tid)
    tab, spring, seen = TestClient(app), camps["Spring"], {}
    _two_hundreds(_both(move, MOVE_RIGHTS, lambda: mark(tab, tid, auth, {spring: 2}, "Finance"), seen),
                  "(the change, the mark)")
    assert seen["waited"] is True, "the mark did not wait for the change"
    assert stored(tid) == {}


def the_account_removed_first_then_its_mark() -> None:
    """The account has been removed - not committed yet - when a mark of its own comes (its session was
    checked before): the mark waits for the account's row, finds it gone, and stores nothing - no foreign key
    error. Both 200."""
    tid, camps = organisation()
    _, auth, ann = signed_in(tid, "operator")
    remover, remover_auth, _ = signed_in(tid)
    tab, spring, seen = TestClient(app), camps["Spring"], {}

    def remove():
        return remover.delete(f"/api/v1/tenants/{tid}/manage/users/{ann['id']}", headers=remover_auth)
    _two_hundreds(_both(remove, REMOVE_ACCOUNT, lambda: mark(tab, tid, auth, {spring: 2}), seen),
                  "(the removal, the mark)")
    assert seen["waited"] is True, "the mark did not wait for the removal"
    assert stored(tid) == {}


def the_department_changed_back_under_a_mark() -> None:
    """N1511: the viewer read as Finance, then was moved to Sales; their mark - the read's figure, "Finance" -
    is checked as a Sales viewer's, and before it takes their row they are moved back to Finance. Under
    the row they are served Finance, as the read said: the mark is stored with Finance's figure - counted
    for what the account is served NOW, never for what the request was checked as. Both 200."""
    tid, camps = organisation()
    client, auth, viewer, move = _moved(tid)
    spring, autumn, seen = camps["Spring"], camps["Autumn"], {}
    before = read(client, tid, auth)[spring]
    assert (before["department"], before["submitted"]) == ("Finance", 2)
    assert move().status_code == 200
    # the mark's first statement after its check: short_wait's (SQLite: its busy timeout; Postgres: its
    # lock timeout)
    first = "PRAGMA BUSY_TIMEOUT" if base.engine.dialect.name == "sqlite" else "SET LOCAL LOCK_TIMEOUT"
    _two_hundreds(_both(lambda: mark(TestClient(app), tid, auth, {spring: 2, autumn: 1}, "Finance"), first,
                        lambda: move("Finance"), seen), "(the mark, the change back)")
    # Autumn reached Finance only: a mark counted as the request was checked (Sales) would leave it out
    assert stored(tid) == {(viewer["id"], spring): 2, (viewer["id"], autumn): 1}


def a_new_role_first_then_the_mark() -> None:
    """N1511: the change makes the Finance viewer an operator - it holds their row and has dropped their
    rows, not committed yet - when a mark of theirs comes, begun as a Finance viewer's and saying "Finance":
    the mark waits, then finds them served the whole organisation, and stores nothing. Both 200."""
    tid, camps = organisation()
    _, auth, _, move = _moved(tid)
    tab, spring, seen = TestClient(app), camps["Spring"], {}
    _two_hundreds(_both(lambda: move(role="operator"), MOVE_RIGHTS,
                        lambda: mark(tab, tid, auth, {spring: 2}, "Finance"), seen), "(the change, the mark)")
    assert seen["waited"] is True, "the mark did not wait for the change"
    assert stored(tid) == {}

AT_ONCE = (two_tabs_at_once, the_mark_first_then_the_deletion, the_deletion_first_then_the_mark,
           the_mark_first_then_a_new_department, a_new_department_first_then_the_mark,
           the_account_removed_first_then_its_mark, the_department_changed_back_under_a_mark,
           a_new_role_first_then_the_mark)


# --- the migration -----------------------------------------------------------------------------------
def the_seen_table_and_its_cascades(eng) -> None:
    """N1650: one row per account and campaign - a second is refused; it goes with its account, its
    organisation and its campaign (ON DELETE CASCADE on each key, each with an index its search can use).
    downgrade(): only the table goes - every account, organisation and campaign stays - and it upgrades
    again, empty."""
    import pytest
    from sqlalchemy.exc import IntegrityError

    from app.tests.migration_cases import (
        _NOW,
        _add_tenant,
        _add_user,
        _downgrade,
        _index_names,
        _insert,
        _upgrade,
    )
    indexes = {"ix_campaign_alerts_seen_campaign_id", "ix_campaign_alerts_seen_tenant_id"}
    _upgrade(eng, SEEN_REVISION)
    with eng.begin() as c:
        _add_tenant(c)                                                    # t1
        _insert(c, "tenants", {"id": "t2", "name": "Beta", "created_at": _NOW})
        _add_user(c, "u1", "one@acme.test", "x", status="active")
        _add_user(c, "u2", "two@acme.test", "x", status="active")
        for cid in ("c1", "c2"):
            _insert(c, "campaigns", {"id": cid, "tenant_id": "t1", "name": cid, "tier": 1, "status": "draft",
                                     "attack_vector": "credential_harvest", "created_at": _NOW})
        for user, campaign, tenant, n in (("u1", "c1", "t1", 2), ("u1", "c2", "t1", 0), ("u2", "c1", "t1", 1),
                                          ("u2", "c2", "t2", 4)):
            _insert(c, "campaign_alerts_seen", {"user_id": user, "campaign_id": campaign, "tenant_id": tenant,
                                                "seen": n})
    with pytest.raises(IntegrityError), eng.begin() as c:                # the same account and campaign
        _insert(c, "campaign_alerts_seen", {"user_id": "u1", "campaign_id": "c1", "tenant_id": "t1",
                                            "seen": 5})
    with eng.connect() as c:
        key = inspect(c).get_pk_constraint("campaign_alerts_seen")["constrained_columns"]
        assert key == ["user_id", "campaign_id"]
        assert indexes <= _index_names(c, "campaign_alerts_seen")

    def left() -> list:
        with eng.connect() as c:
            rows = c.execute(text("SELECT user_id, campaign_id FROM campaign_alerts_seen"))
            return sorted(tuple(r) for r in rows)
    for gone, rows in (("DELETE FROM users WHERE id = 'u1'", [("u2", "c1"), ("u2", "c2")]),
                       ("DELETE FROM tenants WHERE id = 't2'", [("u2", "c1")]),
                       ("DELETE FROM campaigns WHERE id = 'c1'", [])):
        with eng.begin() as c:
            c.execute(text(gone))
        assert left() == rows, gone
    with eng.begin() as c:
        _insert(c, "campaign_alerts_seen", {"user_id": "u2", "campaign_id": "c2", "tenant_id": "t1",
                                            "seen": 1})
    _downgrade(eng, BEFORE)
    with eng.connect() as c:
        assert "campaign_alerts_seen" not in inspect(c).get_table_names()
        kept = [c.execute(text(f"SELECT count(*) FROM {t}")).scalar()
                for t in ("tenants", "users", "campaigns")]
        assert kept == [1, 1, 1]
    _upgrade(eng, SEEN_REVISION)
    with eng.connect() as c:
        assert c.execute(text("SELECT count(*) FROM campaign_alerts_seen")).scalar() == 0
        assert indexes <= _index_names(c, "campaign_alerts_seen")
