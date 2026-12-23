"""
Organisations (Phase 5b-1 task 8, audit N6, decision G, Gate 1 Q1): the super
administrator lists organisations and creates one together with the
invitation of its first organisation administrator - one unit: if the email
cannot be sent, nothing is kept. Whenever the super administrator opens an
organisation's data, that organisation's audit log says so (once per
sign-in per organisation, with the session, IP and browser - Phase 6a-1) -
written by the server on the way in, so no client can skip it.
"""
import os

os.environ.setdefault("DATABASE_URL", "sqlite://")

from concurrent.futures import ThreadPoolExecutor  # noqa: E402
from datetime import timedelta  # noqa: E402
from types import SimpleNamespace  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.db.base as base  # noqa: E402
from app.accounts import oversight  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import models as m  # noqa: E402
from app.mail import outbox  # noqa: E402
from app.main import app  # noqa: E402
from app.tests.accounts import (  # noqa: E402
    link_token,
    login,
    login_with,
    make_user,
    own_code,
    sent_mail,
    slow_link_issue,
)

GOOD = "violet-harbor-ceramic-47"
ORGS = "/api/v1/organisations"


@pytest.fixture
def client(fresh_db, dev_mail):
    return TestClient(app)


def _db():
    return base.SessionLocal()


@pytest.fixture
def root(client):
    user = make_user(None, "super_admin", email="root@pa.test")
    return SimpleNamespace(user=user, h={"Authorization": f"Bearer {login(client, user)}"})


def _create(client, root, name="Northwind Traders", email="boss@northwind.test"):
    return client.post(ORGS, headers=root.h,
                       json={"name": name, "admin_email": email, "code": own_code(root.h)})


def _tenants():
    with _db() as db:
        return sorted(t.name for t in db.query(m.Tenant))


def _audit(action, tenant_id=None):
    with _db() as db:
        q = db.query(m.AuditLog).filter_by(action=action)
        if tenant_id:
            q = q.filter_by(tenant_id=tenant_id)
        return [(a.tenant_id, a.actor, a.detail) for a in q.order_by(m.AuditLog.created_at)]


# --- creating and listing ------------------------------------------------------
def test_the_super_admin_creates_an_organisation_with_its_first_admin(client, root):
    r = _create(client, root)
    assert r.status_code == 201
    body = r.json()
    assert (body["name"], body["users"], body["invited"], body["employees"], body["outbox"]) == (
        "Northwind Traders", 0, 1, 0, True)
    with _db() as db:
        admin = db.query(m.User).filter_by(email="boss@northwind.test").one()
        assert (admin.tenant_id, admin.role, admin.status) == (
            body["id"], m.UserRole.org_admin, m.UserStatus.invited)
    mail, = sent_mail("boss@northwind.test")
    assert "Northwind Traders" in mail["body"] and "organisation administrator" in mail["body"]
    r = client.post("/api/v1/account/link/complete",
                    json={"token": link_token(mail), "password": GOOD})
    assert r.status_code == 200
    boss = {"Authorization": f"Bearer {login_with(client, 'boss@northwind.test', GOOD)}"}
    assert client.get(f"/api/v1/tenants/{body['id']}/manage/users", headers=boss).status_code == 200
    assert _audit("create_organisation") == [
        (body["id"], "root@pa.test", {"name": "Northwind Traders",
                                     "admin_email": "boss@northwind.test"})]


def test_the_list_counts_people_and_accounts(client, root):
    tid = _create(client, root).json()["id"]
    with _db() as db:
        db.add(m.Employee(tenant_id=tid, full_name="Ann", email="ann@northwind.test",
                          department="IT", job_title="Dev"))
        db.add(m.Employee(tenant_id=tid, full_name="Gone", email="gone@northwind.test",
                          department="IT", job_title="Dev", active=False))   # has left
        db.commit()
    make_user(tid, "operator", email="op@northwind.test")
    listed = client.get(ORGS, headers=root.h).json()
    assert [(o["name"], o["users"], o["invited"], o["employees"]) for o in listed] == [
        ("Northwind Traders", 1, 1, 1)]


@pytest.mark.parametrize(("name", "email", "status"), [
    ("", "boss@northwind.test", 422), ("   ", "boss@northwind.test", 422),
    ("Bad" + chr(7) + "Name", "boss@northwind.test", 422), ("x" * 201, "boss@northwind.test", 422),
    ("Fine Name", "not-an-address", 422), ("Fine Name", "root@pa.test", 409),
    ("Fine Name", "a" * 60 + "@" + ".".join(["b" * 50] * 3) + ".test", 422),
])
def test_a_bad_organisation_creates_nothing(client, root, name, email, status):
    assert _create(client, root, name, email).status_code == status
    assert _tenants() == [] and sent_mail() == []
    assert _audit("create_organisation") == [] and _audit("organisation_mail_failed") == []


def test_two_organisations_cannot_share_a_name(client, root):
    _create(client, root)
    assert _create(client, root, "  northwind TRADERS ", "other@northwind.test").status_code == 409
    assert _tenants() == ["Northwind Traders"]


def test_only_the_super_admin_manages_organisations(client, root):
    tid = _create(client, root).json()["id"]
    boss = make_user(tid, "org_admin", email="boss2@northwind.test")
    h = {"Authorization": f"Bearer {login(client, boss)}"}
    assert client.get(ORGS, headers=h).status_code == 403
    assert client.post(ORGS, headers=h, json={"name": "X", "admin_email": "x@x.test",
                                               "code": own_code(h)}).status_code == 403
    assert TestClient(app).get(ORGS).status_code == 401           # no session at all


def test_nothing_is_kept_when_the_invitation_cannot_be_sent(client, root, monkeypatch):
    for name, value in (("SMTP_HOST", "127.0.0.1"), ("SMTP_PORT", 1), ("SMTP_TLS", "none"),
                        ("SMTP_FROM", "pa@pa.test")):
        monkeypatch.setattr(settings, name, value)
    r = _create(client, root)
    assert r.status_code == 502 and "Nothing was created" in r.json()["detail"]
    assert _tenants() == []
    with _db() as db:
        assert db.query(m.User).count() == 1                     # only the super admin
    assert _audit("organisation_mail_failed") == [
        (None, "root@pa.test", {"name": "Northwind Traders", "admin_email": "boss@northwind.test"})]


def test_nothing_is_kept_when_sending_fails_in_an_unexpected_way(client, root, monkeypatch):
    def save(msg):
        raise OSError("disk full")
    with monkeypatch.context() as failing:   # only the failure ends with it - not the test's outbox (FX115)
        failing.setattr(outbox, "save", save)
        r = _create(TestClient(app, raise_server_exceptions=False), root)
    assert r.status_code == 500 and "Nothing was created" in r.json()["detail"]
    assert _tenants() == []
    assert _create(client, root).status_code == 201


def test_a_failed_undo_is_reported_and_logged(client, root, monkeypatch):
    """If what was saved cannot be taken back (something was added to the new
    organisation meanwhile), the answer and the log say so - no bare 500."""
    from app.api import mail_errors
    logged = []
    monkeypatch.setattr(mail_errors.log, "exception", lambda *a, **k: logged.append(a))

    def save(msg):
        with _db() as db:                      # someone adds a person to the new organisation
            tenant = db.query(m.Tenant).one()
            db.add(m.Employee(tenant_id=tenant.id, email="p@northwind.test", full_name="P",
                              department="Sales", job_title="Clerk"))
            db.commit()
        raise OSError("disk full")
    monkeypatch.setattr(outbox, "save", save)
    r = _create(TestClient(app, raise_server_exceptions=False), root)
    assert r.status_code == 500 and "could not be taken back" in r.json()["detail"]
    with _db() as db:
        tenant_id = db.query(m.Tenant.id).scalar()
    assert _tenants() == ["Northwind Traders"]
    assert logged and f"organisation {tenant_id}" in str(logged[0])    # names what is left


def _used_then_failed(client, monkeypatch, password):
    """The mail server accepts the message, the person uses the link, THEN
    the server reports an error (review DB-L5)."""
    from app.mail import mailer
    real_save = outbox.save

    def save(msg):
        real_save(msg)
        token = link_token({"body": msg.get_body().get_content()})
        assert client.post("/api/v1/account/link/complete",
                           json={"token": token, "password": password}).status_code == 200
        raise mailer.MailDeliveryError("the server hung up after accepting the message")
    monkeypatch.setattr(outbox, "save", save)


def test_an_organisation_whose_admin_set_up_before_the_failure_report_is_kept(
        client, root, monkeypatch):
    _used_then_failed(client, monkeypatch, "violet-harbor-ceramic-47")
    assert _create(client, root).status_code == 201
    assert _tenants() == ["Northwind Traders"]
    assert _audit("organisation_mail_failed") == []


def test_no_connection_is_held_while_the_invitation_is_sent(client, root, monkeypatch, fresh_db):
    real_save, held = outbox.save, []

    def save(msg):
        held.append(fresh_db.pool.checkedout())
        return real_save(msg)
    monkeypatch.setattr(outbox, "save", save)
    assert _create(client, root).status_code == 201
    assert held == [0]


# --- Q1: opening an organisation is on its record ----------------------------------
def _live_session(user) -> str:
    with _db() as db:
        return db.query(m.AuthSession).filter_by(user_id=user["id"], revoked_at=None).one().id


def _notes(tid):
    with _db() as db:
        return [(a.session_id, a.ip, a.user_agent) for a in db.query(m.AuditLog).filter_by(
            action=oversight.OPENED, tenant_id=tid).order_by(m.AuditLog.created_at)]


def test_opening_an_organisation_is_written_to_its_audit_log_once_per_sign_in(
        client, root, monkeypatch):
    tid = _create(client, root).json()["id"]
    other = _create(client, root, "Contoso", "boss@contoso.test").json()["id"]
    for _ in range(3):
        assert client.get(f"/api/v1/tenants/{tid}/manage/users", headers=root.h).status_code == 200
    opened = _audit(oversight.OPENED, tid)
    assert opened == [(tid, "root@pa.test", {"super_admin_id": root.user["id"]})]
    assert _audit(oversight.OPENED, other) == []                   # only the one opened
    first = _live_session(root.user)
    assert _notes(tid) == [(first, "testclient", "testclient")]   # which sign-in, from where
    real_now = oversight._now
    monkeypatch.setattr(oversight, "_now", lambda: real_now() + timedelta(hours=7, minutes=59))
    client.get(f"/api/v1/tenants/{tid}/manage/users", headers=root.h)
    assert len(_notes(tid)) == 1                                   # the same sign-in, however late
    again = {"Authorization": f"Bearer {login(client, root.user)}"}  # a new sign-in
    assert client.get(f"/api/v1/tenants/{tid}/manage/users", headers=again).status_code == 200
    assert [n[0] for n in _notes(tid)] == [first, _live_session(root.user)]


def test_the_memory_of_notes_forgets_sign_ins_older_than_8_hours(client, root, monkeypatch):
    long_ago = oversight._now() - timedelta(hours=8, minutes=1)
    monkeypatch.setattr(oversight, "_noted", {("an-old-session", "an-org"): long_ago})
    tid = _create(client, root).json()["id"]
    client.get(f"/api/v1/tenants/{tid}/manage/users", headers=root.h)     # a note is written
    assert list(oversight._noted) == [(_live_session(root.user), tid)]


def test_an_organisations_own_people_are_not_noted(client, root):
    tid = _create(client, root).json()["id"]
    boss = make_user(tid, "org_admin", email="boss2@northwind.test")
    h = {"Authorization": f"Bearer {login(client, boss)}"}
    client.get(f"/api/v1/tenants/{tid}/manage/users", headers=h)
    assert _audit(oversight.OPENED) == []


def test_a_made_up_organisation_is_not_noted(client, root):
    r = client.get("/api/v1/tenants/no-such-tenant/manage/users", headers=root.h)
    assert r.status_code == 404
    assert _audit(oversight.OPENED) == []


def test_listing_organisations_opens_none_of_them(client, root):
    _create(client, root)
    client.get(ORGS, headers=root.h)
    assert _audit(oversight.OPENED) == []


def test_parallel_requests_opening_an_organisation_write_one_note(client, root, monkeypatch):
    """Review CR-L4 / FA-L1: the console loads its panels in parallel; the
    check-then-insert let several requests each write a row. A slow write
    (the disk) holds the window open, so every request checks before any
    row exists - only the lock keeps it to one."""
    import time
    from concurrent.futures import ThreadPoolExecutor
    real_insert = oversight._insert

    def slow_insert(*args):
        time.sleep(0.3)
        real_insert(*args)
    monkeypatch.setattr(oversight, "_insert", slow_insert)
    real_record, records = oversight._record, []

    def counting_record(*args):
        records.append(args[2])
        return real_record(*args)
    monkeypatch.setattr(oversight, "_record", counting_record)
    tid = _create(client, root).json()["id"]
    urls = [f"/api/v1/tenants/{tid}/dashboard/summary", f"/api/v1/tenants/{tid}/manage/users",
            f"/api/v1/tenants/{tid}/dashboard/departments"] * 3
    with ThreadPoolExecutor(max_workers=len(urls)) as pool:
        codes = list(pool.map(lambda u: TestClient(app).get(u, headers=root.h).status_code, urls))
    assert codes == [200] * len(urls)
    assert len(_audit(oversight.OPENED, tid)) == 1
    assert records == [tid]                 # the others found it noted - no query of their own


def test_after_a_restart_a_sign_in_already_noted_is_not_noted_again(client, root, monkeypatch):
    tid = _create(client, root).json()["id"]
    client.get(f"/api/v1/tenants/{tid}/manage/users", headers=root.h)
    monkeypatch.setattr(oversight, "_noted", {})                   # a new process
    client.get(f"/api/v1/tenants/{tid}/manage/users", headers=root.h)
    assert len(_audit(oversight.OPENED, tid)) == 1


def test_a_note_that_cannot_be_written_refuses_the_request_quickly(
        client, root, monkeypatch, fresh_db):
    """Review DB-M3 / SF-L2: a roster import holds SQLite's write lock for its
    whole run - the super admin's GET waited 30 s for it and then failed with a
    bare 500. Now: a short wait, a clear 503 (fail closed: no data without the
    note), and a line in the log. An organisation already noted needs no write."""
    import time

    from sqlalchemy import create_engine
    noted = _create(client, root).json()["id"]
    client.get(f"/api/v1/tenants/{noted}/manage/users", headers=root.h)        # noted now
    fresh = _create(client, root, "Contoso", "boss@contoso.test").json()["id"]
    logged = []
    monkeypatch.setattr(oversight.log, "error", lambda *a, **k: logged.append(a[0] % a[1:]))
    other = create_engine(fresh_db.url, connect_args={"timeout": 0.2})
    writer = other.connect()
    writer.exec_driver_sql("BEGIN IMMEDIATE")                       # an import is running
    try:
        started = time.monotonic()
        r = client.get(f"/api/v1/tenants/{fresh}/manage/users", headers=root.h)
        took = time.monotonic() - started
        assert r.status_code == 503 and "try again" in r.json()["detail"]
        assert took < 10
        assert logged and fresh in logged[0]
        assert client.get(f"/api/v1/tenants/{noted}/manage/users",     # no write needed
                          headers=root.h).status_code == 200
    finally:
        writer.exec_driver_sql("ROLLBACK")
        writer.close()
        other.dispose()
    later = oversight._now() + oversight.RETRY_AFTER + timedelta(seconds=1)
    monkeypatch.setattr(oversight, "_now", lambda: later)          # after Retry-After
    assert client.get(f"/api/v1/tenants/{fresh}/manage/users", headers=root.h).status_code == 200
    assert len(_audit(oversight.OPENED, fresh)) == 1


def test_a_console_on_another_origin_can_read_when_to_try_again(client, root, fresh_db):
    """Phase 5b-2: the console waits for the busy 503's Retry-After before its
    one automatic retry. Retry-After is not a CORS-safelisted header, so a
    console served from another origin (VITE_API_BASE) could not read it
    unless the answer exposes it."""
    from sqlalchemy import create_engine
    origin = "http://localhost:5173"                                # an allowed origin
    fresh = _create(client, root).json()["id"]
    other = create_engine(fresh_db.url, connect_args={"timeout": 0.2})
    writer = other.connect()
    writer.exec_driver_sql("BEGIN IMMEDIATE")                       # the note cannot be written
    try:
        r = client.get(f"/api/v1/tenants/{fresh}/manage/users",
                       headers={**root.h, "Origin": origin})
    finally:
        writer.exec_driver_sql("ROLLBACK")
        writer.close()
        other.dispose()
    assert r.status_code == 503
    assert r.headers["retry-after"] == str(int(oversight.RETRY_AFTER.total_seconds()))
    assert r.headers.get("access-control-allow-origin") == origin
    assert r.headers.get("access-control-allow-credentials") == "true"   # else the browser hides it all
    exposed = [h.strip().lower() for h in r.headers.get("access-control-expose-headers", "").split(",")]
    assert "retry-after" in exposed


def test_parallel_notes_that_cannot_be_written_fail_together_and_noted_ones_never_wait(
        client, root, monkeypatch, fresh_db):
    """Focused review M2: one process-wide lock was held across the 2 s wait,
    so the console's parallel panels got their 503s one after another (2, 4,
    ... 14 s) - and an organisation ALREADY noted waited behind them too."""
    import threading
    import time
    from concurrent.futures import ThreadPoolExecutor

    from sqlalchemy import create_engine
    noted = _create(client, root).json()["id"]
    client.get(f"/api/v1/tenants/{noted}/manage/users", headers=root.h)
    fresh = _create(client, root, "Contoso", "boss@contoso.test").json()["id"]
    monkeypatch.setattr(oversight.log, "error", lambda *a, **k: None)
    other = create_engine(fresh_db.url, connect_args={"timeout": 0.2})
    writer = other.connect()
    writer.exec_driver_sql("BEGIN IMMEDIATE")                       # an import is running
    took = {}

    def get(tid, label):
        started = time.monotonic()
        code = TestClient(app).get(f"/api/v1/tenants/{tid}/dashboard/summary",
                                   headers=root.h).status_code
        took.setdefault(label, []).append((code, time.monotonic() - started))
    try:
        with ThreadPoolExecutor(max_workers=7) as pool:
            for _ in range(6):
                pool.submit(get, fresh, "fresh")
            time.sleep(0.5)                                         # they are waiting now
            threading.Thread(target=get, args=(noted, "noted")).run()
    finally:
        writer.exec_driver_sql("ROLLBACK")
        writer.close()
        other.dispose()
    assert [code for code, _ in took["fresh"]] == [503] * 6
    assert max(t for _, t in took["fresh"]) < 4.5                   # together, not in a queue
    (code, seconds), = took["noted"]
    assert code == 200 and seconds < 1.5                            # never behind them


def test_a_note_that_just_failed_is_not_retried_by_every_request(client, root, monkeypatch, fresh_db):
    """Within Retry-After a failed note is refused at once - no request sits
    through another 2 s wait for the same organisation."""
    import time

    from sqlalchemy import create_engine
    fresh = _create(client, root).json()["id"]
    monkeypatch.setattr(oversight.log, "error", lambda *a, **k: None)
    other = create_engine(fresh_db.url, connect_args={"timeout": 0.2})
    writer = other.connect()
    writer.exec_driver_sql("BEGIN IMMEDIATE")
    try:
        url = f"/api/v1/tenants/{fresh}/manage/users"
        assert client.get(url, headers=root.h).status_code == 503
        started = time.monotonic()
        assert client.get(url, headers=root.h).status_code == 503
        assert time.monotonic() - started < 1
    finally:
        writer.exec_driver_sql("ROLLBACK")
        writer.close()
        other.dispose()


def test_within_a_sign_in_opening_it_again_runs_no_query(client, root, monkeypatch):
    """Review DB-L7: the check ran two queries (loading the organisation
    decrypts its secrets) on every request of the super admin."""
    tid = _create(client, root).json()["id"]
    real_record, calls = oversight._record, []

    def counting(*args):
        calls.append(args[2])
        return real_record(*args)
    monkeypatch.setattr(oversight, "_record", counting)
    for _ in range(4):
        assert client.get(f"/api/v1/tenants/{tid}/manage/users", headers=root.h).status_code == 200
    assert calls == [tid]


@pytest.mark.parametrize("second", [("Contoso", "Boss@Northwind.test"),
                                    ("NORTHWIND traders", "kim@contoso.test")],
                         ids=["the address", "the name"])
def test_what_is_taken_at_the_same_moment_is_refused_cleanly(client, root, monkeypatch, second):
    """Two super administrators at once: one organisation is made, the other request gets the 409."""
    other = SimpleNamespace(h={"Authorization": f"Bearer {login(client, make_user(None, 'super_admin'))}"})
    slow_link_issue(monkeypatch)               # the first is still writing: the second waits for it
    asked = [(root, "Northwind Traders", "boss@northwind.test"), (other, *second)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        answers = list(pool.map(lambda one: _create(TestClient(app, raise_server_exceptions=False), *one)
                                .status_code, asked))
    assert sorted(answers) == [201, 409] and len(_tenants()) == 1
    with _db() as db:
        assert db.query(m.User).filter_by(role=m.UserRole.org_admin).count() == 1


@pytest.mark.parametrize("again", [
    "\u00c4rzte Nord", "\u00c4RZTE NORD", "\u00e4rzte nord", "\u00c4rzte  Nord",
    "A\u0308rzte Nord",                      # the same letter, written as A + combining mark
], ids=["same", "upper", "lower", "spaces", "decomposed"])
def test_an_organisation_name_is_taken_whatever_its_case_or_form(client, root, again):
    """Review CR-L3 / DB-L6: SQLite's lower() folds only ASCII - the same
    non-English name could be created twice (Postgres answered 409)."""
    assert _create(client, root, "\u00c4rzte Nord").status_code == 201
    r = _create(client, root, again, "other@aerzte.test")
    assert r.status_code == 409
    assert _tenants() == ["\u00c4rzte Nord"]


def test_an_organisation_already_noted_needs_no_lock(client, root):
    """Focused review M2: once noted for this sign-in nothing waits - not
    even behind a slow write for the same organisation still in flight."""
    import time
    tid = _create(client, root).json()["id"]
    url = f"/api/v1/tenants/{tid}/manage/users"
    client.get(url, headers=root.h)                                  # noted
    with oversight._locks[(root.user["id"], tid)]:                   # a slow write holds it
        started = time.monotonic()
        assert client.get(url, headers=root.h).status_code == 200
        assert time.monotonic() - started < 1


def test_a_note_stuck_behind_another_is_refused_within_the_wait(client, root):
    """A write that hangs (no connection free in the pool, say) must not make
    the next request for that organisation wait with it."""
    import threading
    tid = _create(client, root).json()["id"]
    key = (root.user["id"], tid)
    lock = oversight._locks.setdefault(key, threading.Lock())
    answers = []
    with lock:                                                       # the stuck write
        other = threading.Thread(target=lambda: answers.append(client.get(
            f"/api/v1/tenants/{tid}/manage/users", headers=root.h).status_code))
        other.start()
        other.join(oversight.BUSY_WAIT_MS / 1000 + 3)
        assert answers == [503]
    other.join(5)
