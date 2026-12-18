"""Audit M1 (Phase 5c): the portal's link to PhishAwareness is never left
behind silently. The mapping (pa_employee_id) is made at activation /
confirmation and by every sync; the sync tells "on no roster record" from
"PhishAwareness unreachable"; the onboarding risk floor that could not be
pushed is pushed by the next sync; every PhishAwareness failure is logged."""
import ast
from pathlib import Path

import pytest

import app.db as dbm
from app import models as m
from app import pa_client as pa
from app import remediation as rem
from app.config import settings
from app.tests.accounts import employee, make_employee
from app.tests.conftest import auth, complete_assignment

APP = Path(__file__).resolve().parents[1]
_REAL_GET_BY_EMAIL = pa.get_by_email       # before the fake_pa fixture replaces it


def _sync_one(email):
    db = dbm.SessionLocal()
    try:
        user = db.query(m.PortalUser).filter_by(email=email).one()
        res = rem.sync_user(db, user)
        db.refresh(user)
        db.expunge(user)
        return res, user
    finally:
        db.close()


def _set(email, **values):
    db = dbm.SessionLocal()
    try:
        u = db.query(m.PortalUser).filter_by(email=email).one()
        for k, v in values.items():
            setattr(u, k, v)
        db.commit()
    finally:
        db.close()


def test_the_sync_maps_an_account_that_was_never_mapped(client, fake_pa):
    """Found in the real portal.db (2026-09-29): 3 accounts, none mapped."""
    make_employee(fake_pa, "ann@acme.test")
    _set("ann@acme.test", pa_employee_id=None)
    res, user = _sync_one("ann@acme.test")
    assert user.pa_employee_id == "pa-ann@acme.test"
    assert "pa_unreachable" not in res["actions"]


def test_on_no_roster_record_is_not_reported_as_unreachable(client, fake_pa, monkeypatch):
    make_employee(fake_pa, "ann@acme.test")
    del fake_pa.emps["ann@acme.test"]
    warned = []
    monkeypatch.setattr(rem.log, "warning", lambda *a, **k: warned.append(a[0] % a[1:]))
    res, _ = _sync_one("ann@acme.test")
    assert res["actions"] == ["not_on_roster"]
    assert warned and "roster" in warned[0] and "ann@acme.test" not in warned[0]


def test_unreachable_is_still_unreachable(client, fake_pa, monkeypatch):
    make_employee(fake_pa, "ann@acme.test")

    def down(db, email):
        raise pa.PAError("GET -> 503", status=503)
    monkeypatch.setattr(pa, "get_by_email", down)
    res, _ = _sync_one("ann@acme.test")
    assert res["actions"] == ["pa_unreachable"]


def test_a_floor_that_could_not_be_pushed_is_pushed_by_the_next_sync(client, fake_pa,
                                                                     monkeypatch):
    tok = employee(client, fake_pa, "ann@acme.test")["session"]
    warned = []
    monkeypatch.setattr(rem.log, "warning", lambda *a, **k: warned.append(a[0] % a[1:]))
    real = fake_pa.set_risk_floor

    def down(db, pid, value):
        raise pa.PAError("POST -> 503", status=503)
    monkeypatch.setattr(pa, "set_risk_floor", down)
    a = next(x for x in client.get("/api/portal/assignments", headers=auth(tok)).json()
             if x["module"]["kind"] == "onboarding")
    r = complete_assignment(client, tok, a["id"], a["module"]["key"], a["module"]["min_seconds"])
    assert r.json()["user"]["status"] == "active"            # onboarding still completes
    assert fake_pa.emps["ann@acme.test"]["risk_floor"] is None
    assert warned and "floor" in warned[0]                    # never a silent `pass`
    assert "HTTP 503" in warned[0] and "ann@acme" not in warned[0]      # RF8
    warned.clear()
    res, _ = _sync_one("ann@acme.test")                       # still down
    assert "floor_pending" in res["actions"]
    # a 5xx may come after PhishAwareness stored the floor - its route commits it first (the Python
    # review's S2): said as such, and the next sync looks (here it is not there: pushed below)
    assert len(warned) == 1 and "may have been stored (HTTP 503) - the next sync looks" in warned[0]
    assert "ann@acme" not in warned[0]

    monkeypatch.setattr(pa, "set_risk_floor", real)
    res, user = _sync_one("ann@acme.test")
    assert "floor_pushed" in res["actions"]
    assert fake_pa.emps["ann@acme.test"]["risk_floor"] == 35
    res, _ = _sync_one("ann@acme.test")
    assert "floor_pushed" not in res["actions"]               # once is enough


def test_no_floor_is_pushed_before_onboarding_is_done(client, fake_pa):
    make_employee(fake_pa, "ann@acme.test")
    res, _ = _sync_one("ann@acme.test")
    assert "floor_pushed" not in res["actions"]
    assert fake_pa.emps["ann@acme.test"]["risk_floor"] is None


def test_an_unconfirmed_account_never_pushes_a_floor(client, fake_pa):
    """RF6 (review S3): an account made before 5c may have been made by
    someone else with this address (audit H3) - until the address is
    confirmed, its onboarding must not set a floor on the real person's
    PhishAwareness record."""
    from datetime import datetime, timezone
    make_employee(fake_pa, "old@acme.test")
    _set("old@acme.test", onboarded_at=datetime.now(timezone.utc), confirmed_at=None)
    res, _ = _sync_one("old@acme.test")
    assert fake_pa.emps["old@acme.test"]["risk_floor"] is None
    assert not {"floor_pushed", "floor_pending"} & set(res["actions"])
    _set("old@acme.test", confirmed_at=datetime.now(timezone.utc))
    res, _ = _sync_one("old@acme.test")
    assert "floor_pushed" in res["actions"]                  # confirmed: pushed


def test_a_sync_says_once_why_phishawareness_could_not_be_asked(client, fake_pa,
                                                                 monkeypatch):
    """RF8 (review SF-2): a manual sync with PhishAwareness not configured
    logged nothing at all; now one summary line says how many and why."""
    make_employee(fake_pa, "ann@acme.test")
    make_employee(fake_pa, "bob@acme.test")
    monkeypatch.setattr(pa, "get_by_email", _REAL_GET_BY_EMAIL)   # the real client:
    monkeypatch.setattr(settings, "PA_SERVICE_TOKEN", "")         # no token anywhere
    warned = []
    monkeypatch.setattr(rem.log, "warning", lambda *a, **k: warned.append(a[0] % a[1:]))
    db = dbm.SessionLocal()
    try:
        out = rem.sync_all(db)
    finally:
        db.close()
    assert [r["actions"] for r in out["results"]] == [["pa_unreachable"]] * 2
    assert warned == ["sync: PhishAwareness could not be asked about 2 of 2 accounts "
                      "(not configured: no service token or tenant id)"]


@pytest.mark.parametrize("step", ["escalate", "clear"])
def test_a_postponed_in_person_step_says_why_without_the_address(client, fake_pa,
                                                                 monkeypatch, step):
    """RF8: the in-person flag lines named the person unmasked and gave the
    exception's text; now masked, with what kind of failure it was."""
    make_employee(fake_pa, "ann@acme.test")

    def refuse(db, pid, on, reason=None):
        raise pa.PAError("POST -> 401", status=401,
                         detail="invalid or missing portal service token")
    monkeypatch.setattr(pa, "set_inperson_flag", refuse)
    warned = []
    monkeypatch.setattr(rem.log, "warning", lambda *a, **k: warned.append(a[0] % a[1:]))
    db = dbm.SessionLocal()
    try:
        user = db.query(m.PortalUser).filter_by(email="ann@acme.test").one()
        if step == "escalate":
            assert rem._escalate_inperson(db, user, 40) is False
        else:
            assert rem._deescalate_inperson(db, user) is False
    finally:
        db.close()
    assert len(warned) == 1
    assert "HTTP 401: invalid or missing portal service token" in warned[0]
    assert "ann@acme" not in warned[0]


def test_a_failed_ticket_line_does_not_name_the_person(client, fake_pa, monkeypatch):
    make_employee(fake_pa, "ann@acme.test")
    monkeypatch.setattr(rem.ticket, "raise_inperson_ticket",
                        lambda db, user, days, reason: {"ok": False, "response": "500"})
    warned = []
    monkeypatch.setattr(rem.log, "warning", lambda *a, **k: warned.append(a[0] % a[1:]))
    db = dbm.SessionLocal()
    try:
        user = db.query(m.PortalUser).filter_by(email="ann@acme.test").one()
        assert rem._escalate_inperson(db, user, 40, pa_flagged=True) is False
    finally:
        db.close()
    assert len(warned) == 1 and "ticket" in warned[0] and "ann@acme" not in warned[0]


def test_the_sync_counts_who_it_could_not_sync(client, fake_pa, monkeypatch):
    """RF9 (review SF-3): a portal whose accounts are on no roster record (or
    whose PhishAwareness cannot be asked) looked like a healthy sync."""
    for who in ("ann", "bob", "cat"):
        make_employee(fake_pa, f"{who}@acme.test")
    del fake_pa.emps["bob@acme.test"]                             # left the roster
    real = pa.get_by_email

    def cat_down(db, email):
        if email == "cat@acme.test":
            raise pa.PAError("GET -> 503", status=503)
        return real(db, email)
    monkeypatch.setattr(pa, "get_by_email", cat_down)
    db = dbm.SessionLocal()
    try:
        out = rem.sync_all(db)
    finally:
        db.close()
    assert (out["synced"], out["not_on_roster"], out["unreachable"]) == (3, 1, 1)


@pytest.mark.parametrize("failure", ["not_on_roster", "unreachable"])
def test_a_failed_lookup_is_not_a_sync(client, fake_pa, monkeypatch, failure):
    """RF9: last_synced_at (the admin overview's "last sync") said the account
    was synced when PhishAwareness had not answered for it."""
    make_employee(fake_pa, "ann@acme.test")
    if failure == "not_on_roster":
        del fake_pa.emps["ann@acme.test"]
    else:
        def down(db, email):
            raise pa.PAError("GET -> 503", status=503)
        monkeypatch.setattr(pa, "get_by_email", down)
    res, user = _sync_one("ann@acme.test")
    assert res["actions"] == ["pa_unreachable" if failure == "unreachable" else failure]
    assert user.last_synced_at is None


@pytest.mark.parametrize("off,warned_expected", [(2, True), (1, False)])
def test_most_accounts_off_the_roster_is_a_misconfiguration(client, fake_pa, monkeypatch,
                                                           off, warned_expected):
    """RF9: when most accounts are on no roster record, the portal is likely
    bound to the wrong organisation - one warning says so."""
    for who in ("ann", "bob", "cat"):
        make_employee(fake_pa, f"{who}@acme.test")
    for who in ("ann", "bob")[:off]:
        del fake_pa.emps[f"{who}@acme.test"]
    warned = []
    monkeypatch.setattr(rem.log, "warning", lambda *a, **k: warned.append(a[0] % a[1:]))
    db = dbm.SessionLocal()
    try:
        out = rem.sync_all(db)
    finally:
        db.close()
    assert rem.looks_misbound(out) is warned_expected
    said = [w for w in warned if "right PhishAwareness organisation" in w]
    assert said == ([f"sync: {off} of 3 accounts are on no roster record - is the portal "
                     "bound to the right PhishAwareness organisation (its tenant id)?"]
                    if warned_expected else [])


@pytest.mark.parametrize("off,synced,misbound", [(0, 0, False), (1, 2, False), (2, 3, True),
                                                (1, 1, True)])
def test_more_than_half_off_the_roster_is_misbound(off, synced, misbound):
    assert rem.looks_misbound({"not_on_roster": off, "synced": synced}) is misbound


def test_an_activation_always_names_its_roster_record():
    """Review RF26 (code L4): on_activated(person=None) skipped the mapping -
    an activation is always checked against a roster record, so it is
    required."""
    import inspect
    param = inspect.signature(rem.on_activated).parameters["person"]
    assert param.default is inspect.Parameter.empty
    body = inspect.getsource(rem.on_activated)
    assert "if person" not in body and "_apply_snapshot(user, person)" in body


def test_an_empty_answer_leaves_the_account_as_it_was(client, fake_pa, monkeypatch):
    """Re-review RR1: the reviewer's scenario through the real client - a
    flagged High account met an empty 200 from a proxy and came out 0 / Low,
    unflagged, with "inperson_cleared". Now it is "pa_unreachable" and
    nothing changes."""
    import httpx

    from app.tests.conftest import set_setting
    make_employee(fake_pa, "ann@acme.test")
    _set("ann@acme.test", last_hrs=80.0, last_band="Critical", last_campaigns_scored=5,
         inperson_escalated=True, status=m.STATUS_FLAGGED)
    set_setting(pa_base_url="https://pa.example", pa_tenant_id="T-1", pa_service_token="tok")
    monkeypatch.setattr(pa, "get_by_email", _REAL_GET_BY_EMAIL)
    monkeypatch.setattr(httpx, "request", lambda *a, **k: httpx.Response(200))
    res, user = _sync_one("ann@acme.test")
    assert res["actions"] == ["pa_unreachable"] and "unusable answer" in res["why"]
    assert (user.last_hrs, user.last_band, user.last_campaigns_scored) == (80.0, "Critical", 5)
    assert user.inperson_escalated and user.status == m.STATUS_FLAGGED


def test_a_webhook_answer_cannot_forge_a_log_line(client, fake_pa, monkeypatch):
    """Re-review RR3 (security LOW): the ticket-failure line printed the
    webhook's raw response body (line breaks included)."""
    make_employee(fake_pa, "ann@acme.test")
    body = "Bad Request" + chr(13) + chr(10) + "2026-09-29 12:00:00 INFO forged line" + "x" * 400
    monkeypatch.setattr(rem.ticket, "raise_inperson_ticket",
                        lambda db, user, days, reason: {"ok": False, "response": body})
    warned = []
    monkeypatch.setattr(rem.log, "warning", lambda *a, **k: warned.append(a[0] % a[1:]))
    db = dbm.SessionLocal()
    try:
        user = db.query(m.PortalUser).filter_by(email="ann@acme.test").one()
        assert rem._escalate_inperson(db, user, 40, pa_flagged=True) is False
    finally:
        db.close()
    assert len(warned) == 1 and "Bad Request??2026" in warned[0]
    assert all(c.isprintable() for c in warned[0]) and len(warned[0]) < 300


def test_the_profile_follows_the_roster(client, fake_pa):
    """The roster is the source of truth for who someone is (H3)."""
    make_employee(fake_pa, "ann@acme.test", full_name="Ann Archer", department="Finance")
    fake_pa.emps["ann@acme.test"].update(full_name="Ann Baker", department="Legal",
                                         job_title="Counsel", seniority_level="Manager")
    _, user = _sync_one("ann@acme.test")
    assert (user.full_name, user.department, user.job_title, user.seniority_level) == (
        "Ann Baker", "Legal", "Counsel", "Manager")


def test_no_phishawareness_failure_is_swallowed_silently():
    """Audit M1 was an `except pa.PAError: pass`: none may come back."""
    for path in APP.rglob("*.py"):           # app/accounts, app/mail too (review RF23)
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ExceptHandler) and "PAError" in ast.unparse(node.type or ""):
                assert not all(isinstance(s, ast.Pass) for s in node.body), (
                    f"{path.name}:{node.lineno}")


def test_onboarding_is_saved_before_phishawareness_is_asked_for_the_floor(client, fake_pa,
                                                                          monkeypatch):
    """Review SF-1: an unexpected failure of the floor push lost the finished
    onboarding for good (nothing retries a floor for someone not onboarded)."""
    import pytest
    tok = employee(client, fake_pa, "ann@acme.test")["session"]

    def broken(db, pid, value):
        raise RuntimeError("an unexpected bug")
    monkeypatch.setattr(pa, "set_risk_floor", broken)
    a = next(x for x in client.get("/api/portal/assignments", headers=auth(tok)).json()
             if x["module"]["kind"] == "onboarding")
    with pytest.raises(RuntimeError):
        complete_assignment(client, tok, a["id"], a["module"]["key"], a["module"]["min_seconds"])
    db = dbm.SessionLocal()
    try:
        user = db.query(m.PortalUser).filter_by(email="ann@acme.test").one()
        assert user.onboarded_at is not None and user.status == m.STATUS_ACTIVE
    finally:
        db.close()
