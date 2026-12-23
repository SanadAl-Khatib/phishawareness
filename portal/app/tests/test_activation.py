"""The account link page API (Phase 5c, audit H3 + Gate 1 Q1): inspect a
link, then complete it with a password. Activation makes the account - from
the ROSTER, not from anything typed; confirmation (an account made before
5c) and reset set a new password. The backend's link design and answers."""
from datetime import datetime, timedelta, timezone

import pytest

import app.db as dbm
from app import models as m
from app import pa_client as pa
from app.accounts import links, passwords, signup
from app.config import settings
from app.mail import mailer, outbox
from app.tests.accounts import PASSWORD, make_employee, on_roster, sign_in

PORTAL = "https://portal.example.test"
NEW = "Lantern-Orchid-Quarry-58"                 # passes the rules
INSPECT, COMPLETE = "/api/portal/account/link/inspect", "/api/portal/account/link/complete"


@pytest.fixture(autouse=True)
def mail_env(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "ENV", "development")
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    monkeypatch.setattr(settings, "MAIL_OUTBOX_DIR", str(tmp_path / "outbox"))
    monkeypatch.setattr(settings, "PORTAL_URL", PORTAL)
    monkeypatch.setattr(signup, "_noticed", {})


def _issue(email, purpose=m.LINK_ACTIVATION, user_id=None, now=None):
    db = dbm.SessionLocal()
    try:
        token, _ = links.issue(db, email, purpose, user_id=user_id, now=now)
        db.commit()
        return token
    finally:
        db.close()


def _user(email):
    db = dbm.SessionLocal()
    try:
        u = db.query(m.PortalUser).filter_by(email=email).one_or_none()
        if u is not None:
            db.expunge(u)
        return u
    finally:
        db.close()


def _assignments(uid):
    db = dbm.SessionLocal()
    try:
        return db.query(m.Assignment).filter_by(user_id=uid).all()
    finally:
        db.close()


def _set(uid, **values):
    db = dbm.SessionLocal()
    try:
        u = db.get(m.PortalUser, uid)
        for k, v in values.items():
            setattr(u, k, v)
        db.commit()
    finally:
        db.close()


# --- the whole journey -------------------------------------------------------
def test_sign_up_then_activation_then_sign_in(client, fake_pa):
    on_roster(fake_pa, "ann@acme.test", full_name="Ann Archer", department="Finance",
              job_title="Analyst")
    client.post("/api/portal/auth/register", json={"email": "ann@acme.test"})
    assert signup.wait_until_done(10) and mailer.wait_until_sent(10)
    [mail] = [outbox.read(x["id"]) for x in outbox.list_messages()]
    token = mail["body"].split(f"{PORTAL}/#link=")[1].split()[0]

    seen = client.post(INSPECT, json={"token": token})
    assert seen.status_code == 200
    assert seen.json()["purpose"] == "activation" and seen.json()["email"] == "ann@acme.test"
    done = client.post(COMPLETE, json={"token": token, "password": NEW})
    assert done.status_code == 200 and done.json() == {"email": "ann@acme.test",
                                                       "purpose": "activation"}
    me = sign_in(client, "ann@acme.test", NEW)["user"]
    assert me["full_name"] == "Ann Archer" and me["department"] == "Finance"
    assert me["status"] == "onboarding" and me["outstanding_count"] >= 1
    assert client.post(COMPLETE, json={"token": token, "password": NEW}).status_code == 400


def test_the_account_is_made_from_the_roster_and_linked_to_it(client, fake_pa):
    person = on_roster(fake_pa, "ann@acme.test", full_name="Ann Archer",
                       department="Legal", job_title="Counsel")
    person["seniority_level"] = "Manager"
    token = _issue("ann@acme.test")
    assert client.post(COMPLETE, json={"token": token, "password": NEW}).status_code == 200
    user = _user("ann@acme.test")
    assert (user.full_name, user.department, user.job_title, user.seniority_level) == (
        "Ann Archer", "Legal", "Counsel", "Manager")
    assert user.pa_employee_id == person["employee_id"]          # M1: linked at once
    assert user.confirmed_at is not None and user.status == m.STATUS_ONBOARDING
    assert user.password_hash.startswith("pbkdf2$")
    kinds = {a.reason for a in _assignments(user.id)}
    assert kinds == {m.REASON_ONBOARDING}


def test_a_new_account_starts_with_its_campaign_counts_known(client, fake_pa):
    """Phase 9b (N2921): the activation keeps the roster record's counts - the
    campaigns scored (3) and, of them, those engaged with (2) - so the new
    account's first sync compares with a known count, never by the old rule."""
    person = on_roster(fake_pa, "ann@acme.test")
    person.update(campaigns_scored=3, campaigns_engaged=2, scored=True)
    token = _issue("ann@acme.test")
    assert client.post(COMPLETE, json={"token": token, "password": NEW}).status_code == 200
    user = _user("ann@acme.test")
    assert (user.last_campaigns_scored, user.last_campaigns_engaged) == (3, 2)


def test_using_a_link_ends_the_addresses_other_links(client, fake_pa):
    on_roster(fake_pa, "ann@acme.test")
    first, second = _issue("ann@acme.test"), _issue("ann@acme.test")
    assert client.post(COMPLETE, json={"token": second, "password": NEW}).status_code == 200
    assert client.post(INSPECT, json={"token": first}).status_code == 400


# --- refusals -----------------------------------------------------------------
@pytest.mark.parametrize("token", ["x" * 43, "not-a-token", ""])
def test_an_unusable_link_gets_the_one_answer(client, token):
    for path, body in ((INSPECT, {"token": token}),
                       (COMPLETE, {"token": token, "password": NEW})):
        r = client.post(path, json=body)
        assert r.status_code == 400 and r.json()["detail"] == str(links.LinkInvalid())


def test_the_link_is_checked_before_the_password(client):
    r = client.post(COMPLETE, json={"token": "x" * 43, "password": "short"})
    assert r.status_code == 400


def test_a_password_that_breaks_the_rules_is_refused_and_the_link_still_works(client,
                                                                              fake_pa):
    on_roster(fake_pa, "ann@acme.test", full_name="Ann Archer")
    token = _issue("ann@acme.test")
    for bad, rule in (("short", passwords.TOO_SHORT),
                      ("archer-violet-harbor-7", passwords.NAME),     # the roster's name
                      ("password1234", passwords.COMMON)):
        r = client.post(COMPLETE, json={"token": token, "password": bad})
        assert r.status_code == 422 and rule in r.json()["detail"]["password"], bad
        assert bad not in r.text
    assert client.post(INSPECT, json={"token": token}).status_code == 200
    assert _user("ann@acme.test") is None


def test_no_password_can_be_set_while_the_list_cannot_be_used(client, fake_pa,
                                                              monkeypatch):
    on_roster(fake_pa, "ann@acme.test")
    token = _issue("ann@acme.test")

    def unavailable(*a, **k):
        raise passwords.ListUnavailable("the list is missing")
    monkeypatch.setattr(passwords, "problems", unavailable)
    r = client.post(COMPLETE, json={"token": token, "password": NEW})
    assert r.status_code == 503 and "password check" in r.json()["detail"]
    assert client.post(INSPECT, json={"token": token}).status_code == 200


@pytest.mark.parametrize("case", ["departed", "gone"])
def test_someone_no_longer_on_the_roster_cannot_activate(client, fake_pa, case):
    on_roster(fake_pa, "ann@acme.test")
    token = _issue("ann@acme.test")
    if case == "departed":
        fake_pa.emps["ann@acme.test"]["active"] = False
    else:
        del fake_pa.emps["ann@acme.test"]
    r = client.post(COMPLETE, json={"token": token, "password": NEW})
    assert r.status_code == 403 and "staff list" in r.json()["detail"]
    assert _user("ann@acme.test") is None


def test_an_unreachable_roster_leaves_the_link_for_later(client, fake_pa, monkeypatch):
    on_roster(fake_pa, "ann@acme.test")
    token = _issue("ann@acme.test")

    def unreachable(conn, email):
        raise pa.PAError("GET -> 503", status=503, detail="busy")
    monkeypatch.setattr(pa, "get_by_email", unreachable)
    from app import routes_account
    warned = []
    monkeypatch.setattr(routes_account.log, "warning",
                        lambda *a, **k: warned.append(a[0] % a[1:]))
    r = client.post(COMPLETE, json={"token": token, "password": NEW})
    assert r.status_code == 503 and "try again" in r.json()["detail"]
    assert len(warned) == 1 and "HTTP 503: busy" in warned[0]            # RF8
    assert "ann@acme" not in warned[0]
    assert client.post(INSPECT, json={"token": token}).status_code == 200


def test_the_roster_is_asked_without_a_database_session(client, fake_pa, monkeypatch):
    on_roster(fake_pa, "ann@acme.test")
    token = _issue("ann@acme.test")
    seen = []
    real = fake_pa.get_by_email
    monkeypatch.setattr(pa, "get_by_email", lambda conn, e: seen.append(conn) or real(conn, e))
    client.post(COMPLETE, json={"token": token, "password": NEW})
    assert seen and all(isinstance(c, pa.PAConn) for c in seen)


def test_two_activations_of_one_address_make_one_account(client, fake_pa, monkeypatch):
    from app import routes_account
    warned = []
    monkeypatch.setattr(routes_account.log, "warning",
                        lambda *a, **k: warned.append(a[0] % a[1:]))
    on_roster(fake_pa, "ann@acme.test")
    first, second = _issue("ann@acme.test"), _issue("ann@acme.test")
    assert client.post(COMPLETE, json={"token": first, "password": NEW}).status_code == 200
    db = dbm.SessionLocal()
    try:                                     # as if the second link escaped the revoke
        db.query(m.AccountLink).update({"revoked_at": None})
        db.commit()
    finally:
        db.close()
    r = client.post(COMPLETE, json={"token": second, "password": "Other-Quarry-Lantern-61"})
    assert r.status_code == 400
    assert sign_in(client, "ann@acme.test", NEW)            # the first password stands
    # review RF20 (SF-8): the refusal is logged, not silent
    assert len(warned) == 1 and "already has an account" in warned[0]
    assert "ann@acme" not in warned[0]


def test_a_link_whose_account_is_gone_is_refused_and_logged(client, fake_pa, monkeypatch):
    """Review RF20: "cannot happen" (a confirm/reset link whose account is
    gone - the links are deleted with it, ON DELETE CASCADE) was refused
    silently; an error line says it happened. The state is made with foreign
    keys off for one step, as a copy restored without them could hold it."""
    from app import routes_account
    uid = make_employee(fake_pa, "ann@acme.test")
    token = _issue("ann@acme.test", m.LINK_RESET, user_id=uid)
    with dbm.engine.connect() as conn:          # the tests' one shared connection
        conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
        try:
            conn.exec_driver_sql("DELETE FROM assignments WHERE user_id = ?", (uid,))
            conn.exec_driver_sql("DELETE FROM portal_users WHERE id = ?", (uid,))
            conn.commit()
        finally:
            conn.rollback()      # SQLite ignores the pragma inside an open transaction (RR5)
            conn.exec_driver_sql("PRAGMA foreign_keys=ON")
            assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
    errors = []
    monkeypatch.setattr(routes_account.log, "error", lambda *a, **k: errors.append(a[0] % a[1:]))
    r = client.post(COMPLETE, json={"token": token, "password": NEW})
    assert r.status_code == 400
    assert len(errors) == 1 and "no longer exists" in errors[0] and "ann@acme" not in errors[0]


def test_an_expired_link_cannot_be_completed(client, fake_pa):
    on_roster(fake_pa, "ann@acme.test")
    token = _issue("ann@acme.test",
                   now=datetime.now(timezone.utc) - timedelta(hours=73))
    assert client.post(COMPLETE, json={"token": token, "password": NEW}).status_code == 400


# --- confirmation (accounts made before 5c) and reset ---------------------------
def test_confirming_an_old_account_sets_a_new_password_and_keeps_its_training(client,
                                                                            fake_pa):
    uid = make_employee(fake_pa, "old@acme.test")
    before = {a.id for a in _assignments(uid)}
    _set(uid, confirmed_at=None, pa_employee_id=None)
    token = _issue("old@acme.test", m.LINK_CONFIRM, user_id=uid)
    assert client.post(INSPECT, json={"token": token}).json()["purpose"] == "confirm"
    assert client.post(COMPLETE, json={"token": token, "password": NEW}).status_code == 200
    user = _user("old@acme.test")
    assert user.confirmed_at is not None and user.pa_employee_id == "pa-old@acme.test"  # M1
    assert {a.id for a in _assignments(uid)} == before
    assert client.post("/api/portal/auth/login", json={
        "email": "old@acme.test", "password": PASSWORD}).status_code == 401
    assert sign_in(client, "old@acme.test", NEW)


def test_a_reset_link_sets_a_new_password(client, fake_pa):
    uid = make_employee(fake_pa, "ann@acme.test")
    token = _issue("ann@acme.test", m.LINK_RESET, user_id=uid)
    assert client.post(COMPLETE, json={"token": token, "password": NEW}).status_code == 200
    assert client.post("/api/portal/auth/login", json={
        "email": "ann@acme.test", "password": PASSWORD}).status_code == 401
    assert sign_in(client, "ann@acme.test", NEW)


def test_passwords_are_kept_in_one_normal_form(client, fake_pa):
    """As in the backend: stored NFKC, so the full-width spelling someone
    chose signs in with the ordinary one too."""
    on_roster(fake_pa, "ann@acme.test")
    wide = "".join(chr(ord(c) + 0xFEE0) if "!" <= c <= "~" else c for c in NEW)
    token = _issue("ann@acme.test")
    assert client.post(COMPLETE, json={"token": token, "password": wide}).status_code == 200
    assert sign_in(client, "ann@acme.test", NEW)


def test_the_link_routes_share_the_sign_in_budget(client, monkeypatch):
    from app import middleware
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 2)
    middleware._reset()
    codes = [client.post(INSPECT, json={"token": "x" * 43}).status_code for _ in range(2)]
    codes.append(client.post(COMPLETE, json={"token": "x" * 43, "password": NEW}).status_code)
    middleware._reset()
    assert codes == [400, 400, 429]


def test_a_huge_password_is_refused_without_echoing_it(client):
    r = client.post(COMPLETE, json={"token": "x" * 43, "password": "p" * 5000})
    assert r.status_code == 422 and "pppp" not in r.text


def test_confirming_leaves_the_score_to_the_sync(client, fake_pa):
    """Review CR M1: confirmation copied the whole roster snapshot, so the
    next sync saw no new campaign and assigned no remediation for a failure
    scored in between. Phase 9b (N2920): a fresh failure is a new campaign
    ENGAGED with - 2 kept, PhishAwareness says 3 (a click), the band High
    both times: only the rise of that count makes it one, and confirmation
    leaves both counts as they were (3 scored, 2 engaged)."""
    from app import remediation as rem
    uid = make_employee(fake_pa, "old@acme.test")
    _set(uid, confirmed_at=None, pa_employee_id=None, last_campaigns_scored=3, last_campaigns_engaged=2,
         last_band="High", onboarded_at=datetime.now(timezone.utc), status=m.STATUS_ACTIVE)
    fake_pa.set_state("old@acme.test", hrs=70, band="High", campaigns=4, engaged=3)   # a fresh failure
    token = _issue("old@acme.test", m.LINK_CONFIRM, user_id=uid)
    assert client.post(COMPLETE, json={"token": token, "password": NEW}).status_code == 200
    user = _user("old@acme.test")
    assert user.pa_employee_id == "pa-old@acme.test"          # M1: linked
    assert (user.last_campaigns_scored, user.last_campaigns_engaged) == (3, 2)   # the sync's to compare
    db = dbm.SessionLocal()
    try:
        res = rem.sync_user(db, db.get(m.PortalUser, uid))
    finally:
        db.close()
    assert any(a.startswith("remediation:") for a in res["actions"]), res


@pytest.mark.parametrize("value", ["missing", None, "yes"])
def test_only_a_clear_yes_counts_as_on_the_staff_list(client, fake_pa, value):
    """Review CR L1: a missing or unclear `active` counted as active."""
    person = on_roster(fake_pa, "ann@acme.test")
    if value == "missing":
        person.pop("active", None)
    else:
        person["active"] = value
    token = _issue("ann@acme.test")
    assert client.post(COMPLETE, json={"token": token, "password": NEW}).status_code == 403
    assert _user("ann@acme.test") is None


# --- the organisation's name (review RF15) --------------------------------------
@pytest.mark.parametrize("purpose", [m.LINK_ACTIVATION, m.LINK_CONFIRM, m.LINK_RESET])
def test_the_organisation_name_is_not_a_password(client, fake_pa, purpose):
    """RF15 (security S4): the rule "not your organisation's name" never ran in
    the portal - it did not know the name. PhishAwareness now says it, and
    every link asks the roster at use (a reset too)."""
    if purpose == m.LINK_ACTIVATION:
        person, uid = on_roster(fake_pa, "ann@acme.test"), None
    else:
        uid = make_employee(fake_pa, "ann@acme.test")
        person = fake_pa.emps["ann@acme.test"]
        if purpose == m.LINK_CONFIRM:
            _set(uid, confirmed_at=None)
    person["organisation"] = "Northwind Trading"
    token = _issue("ann@acme.test", purpose, user_id=uid)
    r = client.post(COMPLETE, json={"token": token, "password": "Northwind-Lantern-Quarry-58"})
    assert r.status_code == 422 and passwords.ORG in r.json()["detail"]["password"]
    assert client.post(COMPLETE, json={"token": token, "password": NEW}).status_code == 200


def test_a_reset_is_refused_to_someone_who_left_the_roster(client, fake_pa):
    uid = make_employee(fake_pa, "ann@acme.test")
    token = _issue("ann@acme.test", m.LINK_RESET, user_id=uid)
    fake_pa.emps["ann@acme.test"]["active"] = False
    r = client.post(COMPLETE, json={"token": token, "password": NEW})
    assert r.status_code == 403 and "staff list" in r.json()["detail"]


def test_a_reset_waits_for_an_unreachable_roster(client, fake_pa, monkeypatch):
    uid = make_employee(fake_pa, "ann@acme.test")
    token = _issue("ann@acme.test", m.LINK_RESET, user_id=uid)

    asked = []

    def down(conn, email):
        asked.append(conn)
        raise pa.PAError("GET -> 503", status=503)
    monkeypatch.setattr(pa, "get_by_email", down)
    r = client.post(COMPLETE, json={"token": token, "password": NEW})
    assert r.status_code == 503 and "try again" in r.json()["detail"]
    assert len(asked) == 1 and isinstance(asked[0], pa.PAConn)     # a real connection
    assert client.post(INSPECT, json={"token": token}).status_code == 200    # link kept
