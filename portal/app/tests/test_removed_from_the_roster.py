"""The final security review's po-app-1 = po-auth-1 = py-3: a person deleted from the PhishAwareness roster
kept their portal account, the running session and every later sign-in, and no page could close it. Only
"Mark as departed" closed one.

The sync closes such an account now, in a second pass over everybody it asked about. It must never close one
of a person who still works there: the portal asks by address, so a corrected address answers the same
"employee not found" as a leaver, and a wrong organisation, an empty roster or half an answer looks like many
leavers. Every one of those has a test here."""
import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import app.db as dbm
from app import models as m
from app import pa_client as pa
from app import remediation as rem
from app.main import app
from app.tests.accounts import admin_sign_in, make_employee, password_step, sign_in
from app.tests.conftest import auth

ANN, BOB, CAT = "ann@acme.test", "bob@acme.test", "cat@acme.test"
SYNC = "/api/portal/admin/sync"
_REAL_LIST = pa.list_signals                               # before fake_pa replaces it


@pytest.fixture
def three(client, fake_pa):
    """Ann, Bob and Cat, each with an account."""
    return {who: make_employee(fake_pa, who) for who in (ANN, BOB, CAT)}


def _sync() -> dict:
    with dbm.SessionLocal() as db:
        return rem.sync_all(db)


def _actions(out) -> dict:
    return {r["email"]: r["actions"] for r in out["results"]}


def _user(who) -> m.PortalUser:
    with dbm.SessionLocal() as db:
        return db.query(m.PortalUser).filter_by(email=who).one()


def _open(who) -> bool:
    return _user(who).status != m.STATUS_DEPARTED


def _me(token):
    r = TestClient(app).get("/api/portal/me", headers=auth(token))
    return r.status_code, r.json().get("code")


def _records(action=None):
    with dbm.SessionLocal() as db:
        rows = db.query(m.PortalAuditLog).order_by(text("rowid")).all()          # as they were written
        return [r for r in rows if action in (None, r.action)]


# --- a leaver ---------------------------------------------------------------------------------
def test_a_person_removed_from_the_roster_is_closed_and_signed_out(client, three, fake_pa):
    ann = sign_in(client, ANN)["session"]
    bob = sign_in(TestClient(app), BOB)["session"]
    half = password_step(TestClient(app), ANN)                      # a sign-in half-way: it ends too
    assert half.status_code == 200
    with dbm.SessionLocal() as db:
        db.query(m.PortalUser).filter_by(email=ANN).one().escalation_attempted_at = m._now()
        db.commit()
    del fake_pa.emps[ANN]
    out = _sync()
    assert _actions(out)[ANN] == ["not_on_roster", "departed"]
    assert (out["synced"], out["changed"], out["not_on_roster"], out["closed"]) == (3, 1, 1, 1)
    assert (out["not_closed"], out["not_closed_why"]) == (0, None)
    assert _me(ann) == (401, "removed") and _me(bob) == (200, None)
    r = password_step(TestClient(app), ANN)
    assert r.status_code == 403 and r.json()["detail"] == "this account is closed"
    user = _user(ANN)
    assert (user.status, user.elevated_since, user.escalation_attempted_at) == (m.STATUS_DEPARTED, None, None)
    with dbm.SessionLocal() as db:
        still = db.query(m.PortalSession).filter_by(subject=three[ANN], revoked_at=None).count()
    assert still == 0


def test_the_administrators_can_read_what_was_closed_and_why(client, three, fake_pa):
    del fake_pa.emps[ANN]
    fake_pa.emps[BOB]["active"] = False                             # marked as departed: closed as before
    sign_in(client, ANN)
    _sync()
    h = auth(admin_sign_in(client)["session"])
    rows = {r["subject_email"]: r for r in client.get("/api/portal/admin/activity", headers=h).json()}
    assert rows[ANN]["action"] == "account_closed_removed"
    assert rows[BOB]["action"] == "account_closed_inactive"
    assert {r["actor_email"] for r in rows.values()} == {"the portal's sync"}
    assert rows[ANN]["detail"] == {"sessions_ended": 1} and rows[BOB]["detail"] == {"sessions_ended": 0}


def test_a_closed_account_is_left_alone_by_the_next_syncs(client, three, fake_pa, monkeypatch, caplog):
    del fake_pa.emps[ANN]
    _sync()
    monkeypatch.setattr(pa, "list_signals", lambda db: pytest.fail("the list was asked for again"))
    monkeypatch.setattr(logging.getLogger("app"), "propagate", True)
    caplog.clear()
    out = _sync()
    assert _actions(out)[ANN] == ["stays_closed"]
    # nothing left to say of it: neither a count for the administrator nor a line at every sync
    assert (out["synced"], out["changed"], out["not_on_roster"], out["not_closed"]) == (2, 0, 0, 0)
    assert not [r for r in caplog.records if "roster" in r.getMessage()]
    assert len(_records()) == 1


def test_a_person_closed_before_the_first_sync_of_theirs_is_no_exception(client, three, fake_pa):
    """last_synced_at says nothing: somebody activated and removed within one interval."""
    assert _user(ANN).last_synced_at is None
    del fake_pa.emps[ANN]
    _sync()
    assert not _open(ANN)


# --- a changed address ------------------------------------------------------------------------
def _rename(fake_pa, old, new):
    record = fake_pa.emps.pop(old)
    record["email"] = new
    fake_pa.emps[new] = record


def test_a_changed_address_closes_nobody(client, three, fake_pa):
    """Corrected in Manage, or renamed by a directory sync: she still works there."""
    ann = sign_in(client, ANN)["session"]
    _rename(fake_pa, ANN, "ann.newname@acme.test")
    out = _sync()
    assert _actions(out)[ANN] == ["not_on_roster", "address_changed"]
    assert (out["changed"], out["address_changed"], out["closed"], out["not_closed"]) == (0, 1, 0, 0)
    assert _me(ann) == (200, None) and _open(ANN)


def test_the_administrators_are_told_of_it_once(client, three, fake_pa):
    _rename(fake_pa, ANN, "ann.newname@acme.test")
    for _ in range(3):
        _sync()
    [row] = _records()
    assert (row.action, row.subject_email) == ("roster_address_changed", ANN)
    assert row.detail == {"address": "ann.newname@acme.test"}
    _rename(fake_pa, "ann.newname@acme.test", "ann.other@acme.test")
    _sync()
    assert [r.detail["address"] for r in _records()] == ["ann.newname@acme.test", "ann.other@acme.test"]


@pytest.mark.parametrize("leaves", ["removed", "inactive"])
def test_a_person_with_a_changed_address_who_then_leaves_is_closed(client, three, fake_pa, leaves):
    _rename(fake_pa, ANN, "ann.newname@acme.test")
    _sync()
    if leaves == "removed":
        del fake_pa.emps["ann.newname@acme.test"]
    else:
        fake_pa.emps["ann.newname@acme.test"]["active"] = False     # the list names active people only
    _sync()
    assert not _open(ANN)


# --- answers that must close nobody -----------------------------------------------------------
@pytest.mark.parametrize("gone,closed", [((ANN,), True), ((ANN, BOB), False), ((ANN, BOB, CAT), False)])
def test_nobody_is_closed_when_most_are_missing(client, three, fake_pa, gone, closed):
    """The wrong organisation, or an empty roster (all three): the rule there is (looks_misbound)."""
    for who in gone:
        del fake_pa.emps[who]
    out = _sync()
    assert [_open(who) for who in gone] == [not closed] * len(gone)
    assert out["not_closed"] == (0 if closed else len(gone))
    if not closed:
        assert "More than half" in out["not_closed_why"] and "tenant ID" in out["not_closed_why"]
        assert _records() == []


def test_a_portal_with_one_account_says_that_it_closes_nobody(client, fake_pa):
    """One of one is "most of them": the known rest of the rule, said rather than left to be found."""
    make_employee(fake_pa, ANN)
    fake_pa.emps.clear()
    out = _sync()
    assert _open(ANN) and (out["not_closed"], bool(out["not_closed_why"])) == (1, True)


def test_accounts_that_could_not_be_asked_about_are_no_evidence(client, three, fake_pa, monkeypatch):
    """PhishAwareness answered for two people, "not on the roster" for both: most of what was heard, though
    not most of the accounts."""
    for n in range(4):
        make_employee(fake_pa, f"p{n}@acme.test")
    real = pa.get_by_email

    def hiccup(db, email):
        if email in (ANN, BOB):
            raise pa.PAError("GET by-email -> 404", status=404, detail="employee not found")
        if email.startswith("p") or email == CAT:
            raise pa.PAError("GET -> 503", status=503)
        return real(db, email)
    monkeypatch.setattr(pa, "get_by_email", hiccup)
    del fake_pa.emps[ANN], fake_pa.emps[BOB]
    out = _sync()
    assert (out["not_on_roster"], out["unreachable"]) == (2, 5) and not rem.looks_misbound(out)
    assert _open(ANN) and _open(BOB) and out["not_closed"] == 2


def test_closed_accounts_do_not_hide_a_wrong_organisation(client, three, fake_pa):
    """Six people closed over the years and four at work; the portal is then bound to another organisation.
    Four of ten is not "most", and must not close the four: a closed account says nothing about the
    binding."""
    for who in (ANN, BOB):
        fake_pa.emps[who]["active"] = False
    for n in range(4):
        make_employee(fake_pa, f"left{n}@acme.test")
        fake_pa.emps[f"left{n}@acme.test"]["active"] = False
    for n in range(3):
        make_employee(fake_pa, f"here{n}@acme.test")
    _sync()
    here = [CAT, *(f"here{n}@acme.test" for n in range(3))]
    fake_pa.emps.clear()                                           # the other organisation knows none of them
    out = _sync()
    assert all(_open(who) for who in here)
    assert (out["synced"], out["not_on_roster"], out["not_closed"]) == (4, 4, 4)
    assert rem.looks_misbound(out)                                  # /health goes by the same two numbers


def test_two_answers_that_do_not_agree_close_nobody(client, three, fake_pa, monkeypatch):
    """By her address she is not found, and the list still names her id, or her address under another id (she
    was added again a moment ago). Left for the next sync."""
    ann = dict(fake_pa.emps[ANN])
    del fake_pa.emps[ANN]
    others = [dict(fake_pa.emps[who]) for who in (BOB, CAT)]
    for listed in (ann, {**ann, "employee_id": "pa-new-record"}, {**ann, "email": "ANN@Acme.Test "}):
        monkeypatch.setattr(pa, "list_signals", lambda db, listed=listed: [listed, *others])
        out = _sync()
        assert _open(ANN) and _actions(out)[ANN] == ["not_on_roster"], listed
        assert out["not_closed"] == 1 and _records() == []


@pytest.mark.parametrize("answer", ["fails", "empty", "half"])
def test_a_list_that_did_not_come_whole_closes_nobody(client, three, fake_pa, monkeypatch, answer):
    """Bob and Cat have just been answered for by address: a list without one of them is not the whole
    list."""
    del fake_pa.emps[ANN]

    def listed(db):
        if answer == "fails":
            raise pa.PAError("GET employees -> 503", status=503)
        return [dict(fake_pa.emps[BOB])] if answer == "half" else []
    monkeypatch.setattr(pa, "list_signals", listed)
    out = _sync()
    assert _open(ANN) and _records() == []
    assert out["not_closed"] == 1 and "staff list" in out["not_closed_why"]
    monkeypatch.setattr(pa, "list_signals", fake_pa.list_signals)
    _sync()                                                         # the next sync hears it whole
    assert not _open(ANN)


def test_an_account_never_linked_to_a_record_is_only_reported(client, three, fake_pa):
    """No id to look for (an account from before the link was kept): it stays open, and is counted."""
    with dbm.SessionLocal() as db:
        db.query(m.PortalUser).filter_by(email=ANN).one().pa_employee_id = None
        db.commit()
    del fake_pa.emps[ANN]
    out = _sync()
    assert _open(ANN) and (out["not_closed"], out["closed"]) == (1, 0)
    assert "never linked" in out["not_closed_why"]


def test_a_new_link_made_while_the_list_was_read_wins(client, three, fake_pa, monkeypatch):
    """Her administrator adds her again, and her confirmation link maps the account, while PhishAwareness
    still answers the sync's list: what was judged is not what is there any more."""
    del fake_pa.emps[ANN]

    def listed(db):
        with dbm.SessionLocal() as other:
            other.query(m.PortalUser).filter_by(email=ANN).one().pa_employee_id = "pa-new-record"
            other.commit()
        return fake_pa.list_signals(db)
    monkeypatch.setattr(pa, "list_signals", listed)
    _sync()
    assert _open(ANN)


def test_the_list_is_asked_for_once_and_only_when_somebody_is_missing(client, three, fake_pa, monkeypatch):
    asked = []
    monkeypatch.setattr(pa, "list_signals", lambda db: asked.append(1) or fake_pa.list_signals(db))
    _sync()
    assert asked == []
    for n in range(4):
        make_employee(fake_pa, f"p{n}@acme.test")
    del fake_pa.emps[ANN], fake_pa.emps[BOB]
    _sync()
    assert asked == [1] and not _open(ANN) and not _open(BOB)


# --- an administrator who is an employee too --------------------------------------------------
def test_an_administrators_own_sign_in_stays(client, three, fake_pa):
    """Her employee account closes; her administrator's sign-in is PhishAwareness's to end."""
    employee = sign_in(TestClient(app), ANN)["session"]
    h = auth(admin_sign_in(client, ANN)["session"])
    del fake_pa.emps[ANN]
    r = client.post(SYNC, headers=h)
    assert r.status_code == 200 and r.json()["closed"] == 1
    assert _me(employee) == (401, "removed")
    assert client.get("/api/portal/admin/overview", headers=h).json()["by_status"]["departed"] == 1


# --- the real calls ---------------------------------------------------------------------------
@pytest.mark.parametrize("answer", [{}, {"detail": "x"}, "a page", [["id"]], [{"employee_id": ""}],
                                    [{"employee_id": "e1", "email": "a@acme.test"}, None],
                                    [{"employee_id": "e1"}], [{"employee_id": 7, "email": "a@acme.test"}]])
def test_a_list_that_is_none_is_never_taken_for_one(client, monkeypatch, answer):
    import httpx
    monkeypatch.setattr(httpx, "request", lambda *a, **k: httpx.Response(200, json=answer))
    with pytest.raises(pa.PAError) as caught:
        _REAL_LIST(pa.PAConn("https://pa.example", "T-1", "tok"))
    assert caught.value.kind == "answer"


def test_the_list_as_phishawareness_sends_it_is_taken(client, monkeypatch):
    import httpx
    people = [{"employee_id": "e1", "email": "a@acme.test", "hrs": 1.0}]
    seen = {}

    def answer(method, url, **kw):
        seen.update(kw, url=url)
        return httpx.Response(200, json=people)
    monkeypatch.setattr(httpx, "request", answer)
    assert _REAL_LIST(pa.PAConn("https://pa.example", "T-1", "tok")) == people
    assert seen["timeout"] == pa.LIST_TIMEOUT > 15        # 12,000 people take it about 8 s


def test_an_answer_about_somebody_else_is_no_answer(client, monkeypatch):
    """A proxy that hands out another caller's answer: nothing of it is taken, so nobody is closed or renamed
    by it."""
    import httpx
    record = {"employee_id": "e2", "email": "bob@acme.test", "active": False}
    monkeypatch.setattr(httpx, "request", lambda *a, **k: httpx.Response(200, json=record))
    from app.tests.test_mapping import _REAL_GET_BY_EMAIL as real
    conn = pa.PAConn("https://pa.example", "T-1", "tok")
    with pytest.raises(pa.PAError) as caught:
        real(conn, "ann@acme.test")
    assert caught.value.kind == "answer" and "bob" not in pa.describe(caught.value)
    assert real(conn, " Bob@acme.test")["employee_id"] == "e2"
