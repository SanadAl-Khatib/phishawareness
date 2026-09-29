"""Roster-only sign-up (audit H3, Phase 5c).

Before: anyone could register with a colleague's address, choose its
password, see that person's risk score and do their training - and any
unknown address created a roster record in PhishAwareness. Now the sign-up
takes an address only and always gives the same answer; the work happens in
the background: an ACTIVE person on the organisation's roster gets an
activation link by email (the account itself is made when it is used), an
existing account gets a link-free notice, anyone else gets nothing.
"""
import queue
import threading
from datetime import datetime, timedelta, timezone

import pytest

import app.db as dbm
from app import models as m
from app import pa_client as pa
from app.accounts import links, signup
from app.config import settings
from app.mail import mailer, outbox
from app.tests.accounts import make_employee, on_roster

PORTAL = "https://portal.example.test"


@pytest.fixture(autouse=True)
def mail_env(monkeypatch, tmp_path):
    """Development, no SMTP, a private outbox; a fresh notice memory."""
    monkeypatch.setattr(settings, "ENV", "development")
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    monkeypatch.setattr(settings, "MAIL_OUTBOX_DIR", str(tmp_path / "outbox"))
    monkeypatch.setattr(settings, "PORTAL_URL", PORTAL)
    monkeypatch.setattr(signup, "_noticed", {})
    return tmp_path / "outbox"


def _sign_up(client, email):
    r = client.post("/api/portal/auth/register", json={"email": email})
    assert signup.wait_until_done(10) and mailer.wait_until_sent(10)
    return r


def _mail():
    return [outbox.read(x["id"]) for x in outbox.list_messages()]


def _links():
    db = dbm.SessionLocal()
    try:
        return db.query(m.AccountLink).all()
    finally:
        db.close()


def _users():
    db = dbm.SessionLocal()
    try:
        return [u.email for u in db.query(m.PortalUser).all()]
    finally:
        db.close()


def test_a_roster_person_gets_an_activation_link_and_no_account_yet(client, fake_pa):
    on_roster(fake_pa, "ann@acme.test", full_name="Ann Archer")
    r = _sign_up(client, "ann@acme.test")
    assert r.status_code == 202
    [mail] = _mail()
    assert mail["to"] == "ann@acme.test" and "Confirm your email" in mail["subject"]
    token = mail["body"].split(f"{PORTAL}/#link=")[1].split()[0]
    [link] = _links()
    assert link.purpose == m.LINK_ACTIVATION and link.email == "ann@acme.test"
    assert link.user_id is None and link.token_hash == links.hash_token(token)
    assert _users() == []                      # the account is made when the link is used


def test_every_address_gets_the_same_answer(client, fake_pa, monkeypatch):
    """Known, unknown, departed, an existing account, a malformed address,
    PhishAwareness unreachable: one status, one body."""
    on_roster(fake_pa, "ann@acme.test")
    on_roster(fake_pa, "gone@acme.test")["active"] = False
    make_employee(fake_pa, "has@acme.test")
    answers = {(r.status_code, r.text) for r in (
        _sign_up(client, "ann@acme.test"), _sign_up(client, "nobody@acme.test"),
        _sign_up(client, "gone@acme.test"), _sign_up(client, "has@acme.test"),
        _sign_up(client, "not an address"), _sign_up(client, ""))}

    def unreachable(db, email):
        raise pa.PAError("GET /x: connection refused")
    monkeypatch.setattr(pa, "get_by_email", unreachable)
    r = _sign_up(client, "zed@acme.test")
    answers.add((r.status_code, r.text))
    assert len(answers) == 1
    status, text = answers.pop()
    assert status == 202 and "staff list" in text and "ann" not in text


@pytest.mark.parametrize("case", ["unknown", "departed", "unreachable", "malformed"])
def test_anyone_else_gets_nothing(client, fake_pa, monkeypatch, case):
    email = {"malformed": "ann@acme"}.get(case, "ann@acme.test")
    if case == "departed":
        on_roster(fake_pa, email)["active"] = False
    if case == "unreachable":
        on_roster(fake_pa, email)

        def unreachable(db, address):
            raise pa.PAError("GET /x -> 503: busy", status=503)
        monkeypatch.setattr(pa, "get_by_email", unreachable)
    logged = []
    for level in ("info", "warning"):
        monkeypatch.setattr(signup.log, level, lambda *a, **k: logged.append(a[0] % a[1:]))
    assert _sign_up(client, email).status_code == 202
    assert _mail() == [] and _links() == [] and _users() == []
    assert logged and all("ann@" not in line for line in logged)       # masked
    assert all(line.startswith("sign-up: ") for line in logged)        # RF5


def test_the_roster_is_never_written_at_sign_up(client, fake_pa):
    """The old sign-up called PhishAwareness's `ensure`, adding any address
    to the roster (roster pollution) - the portal has no such call any more."""
    assert not hasattr(pa, "ensure_employee")
    _sign_up(client, "stranger@acme.test")
    on_roster(fake_pa, "ann@acme.test")
    _sign_up(client, "ann@acme.test")
    assert "stranger@acme.test" not in fake_pa.emps


def test_the_work_is_done_in_the_background_without_a_database_session(client, fake_pa,
                                                                        monkeypatch):
    """The answer cannot depend on the roster: the request only queues the
    address; the lookup runs on the sign-up worker with no session open."""
    on_roster(fake_pa, "ann@acme.test")
    seen = {}
    real = fake_pa.get_by_email

    def spy(conn, email):
        seen.update(thread=threading.current_thread().name, conn=conn)
        return real(conn, email)
    monkeypatch.setattr(pa, "get_by_email", spy)
    _sign_up(client, "ann@acme.test")
    assert seen["thread"] == "signup-worker" and isinstance(seen["conn"], pa.PAConn)


def test_the_address_is_read_the_way_the_roster_spells_it(client, fake_pa):
    on_roster(fake_pa, "ann@acme.test")
    _sign_up(client, "  Ann@ACME.test ")
    [link] = _links()
    assert link.email == "ann@acme.test" and _mail()[0]["to"] == "ann@acme.test"


def test_an_existing_account_gets_a_notice_without_a_link(client, fake_pa):
    make_employee(fake_pa, "has@acme.test")
    _sign_up(client, "has@acme.test")
    [mail] = _mail()
    assert mail["to"] == "has@acme.test" and "security notice" in mail["subject"].lower()
    assert "://" not in mail["body"] and "Forgot password" in mail["body"]
    assert _links() == []
    _sign_up(client, "has@acme.test")          # at most one notice an hour
    assert len(_mail()) == 1


def test_an_account_made_before_5c_gets_its_confirmation_link(client, fake_pa):
    """Gate 1 Q1: an unconfirmed account's owner proves the address with the
    confirmation link, which also sets a new password."""
    uid = make_employee(fake_pa, "old@acme.test")
    db = dbm.SessionLocal()
    try:
        db.get(m.PortalUser, uid).confirmed_at = None
        db.commit()
    finally:
        db.close()
    _sign_up(client, "old@acme.test")
    [mail] = _mail()
    assert "keep using" in mail["subject"] and f"{PORTAL}/#link=" in mail["body"]
    assert "asked for" in mail["body"] and "signed in" not in mail["body"]      # RF5
    [link] = _links()
    assert link.purpose == m.LINK_CONFIRM and link.user_id == uid


def test_the_answer_promises_no_link_lifetime():
    """RF5: a sign-up sends an activation link (72 h) or, to an account made
    before 5c, a confirmation link (24 h) - the one answer cannot say which."""
    from app.routes_account import SIGNUP_ANSWER
    assert "hour" not in SIGNUP_ANSWER


def test_three_links_an_hour_per_address(client, fake_pa, monkeypatch):
    on_roster(fake_pa, "ann@acme.test")
    now = {"t": datetime(2026, 9, 29, 12, 0, tzinfo=timezone.utc)}
    monkeypatch.setattr(signup, "_now", lambda: now["t"])
    for _ in range(4):
        _sign_up(client, "ann@acme.test")
    assert len(_links()) == 3 and len(_mail()) == 3
    now["t"] += timedelta(hours=1, seconds=1)
    _sign_up(client, "ann@acme.test")
    assert len(_links()) == 4


def test_a_full_queue_drops_the_request_and_still_answers(client, fake_pa, monkeypatch):
    import queue
    logged = []
    monkeypatch.setattr(signup.log, "error", lambda *a, **k: logged.append(a[0] % a[1:]))
    monkeypatch.setattr(signup, "_queue", queue.Queue(maxsize=1))
    monkeypatch.setattr(signup, "_start_worker", lambda: None)     # nothing takes them out
    first = client.post("/api/portal/auth/register", json={"email": "a@acme.test"})
    second = client.post("/api/portal/auth/register", json={"email": "b@acme.test"})
    assert first.status_code == second.status_code == 202 and first.text == second.text
    assert len(logged) == 1 and "b***@acme.test" in logged[0]


def test_a_bug_in_the_background_work_is_logged_and_the_next_request_still_runs(
        client, fake_pa, monkeypatch):
    on_roster(fake_pa, "ann@acme.test")
    logged = []
    monkeypatch.setattr(signup.log, "exception", lambda *a, **k: logged.append(a[0] % a[1:]))
    real = signup._handle
    monkeypatch.setattr(signup, "_handle", lambda e: 1 / 0 if e.startswith("x") else real(e))
    _sign_up(client, "x@acme.test")
    _sign_up(client, "ann@acme.test")
    assert logged and "x***@acme.test" in logged[0]
    assert len(_links()) == 1


def test_shutdown_waits_for_queued_sign_ups(monkeypatch):
    from fastapi.testclient import TestClient

    import app.main as main_module
    waited = []
    monkeypatch.setattr(main_module, "wait_for_sign_ups",
                        lambda timeout: waited.append(timeout) or True)
    with TestClient(main_module.app):
        assert waited == []
    assert waited and waited[0] > 0


@pytest.mark.parametrize("which", ["sign-up requests", "account emails"])
def test_a_shutdown_that_gives_up_waiting_says_so(monkeypatch, which):
    """Review RF18 (silent-failure SF-6): when the 25 s wait ran out, the
    sign-ups or emails still queued were dropped without a word."""
    from fastapi.testclient import TestClient

    import app.main as main_module
    monkeypatch.setattr(main_module, "wait_for_sign_ups", lambda t: which != "sign-up requests")
    monkeypatch.setattr(main_module, "wait_for_queued_mail", lambda t: which != "account emails")
    errors = []
    monkeypatch.setattr(main_module.log, "error", lambda *a, **k: errors.append(a[0] % a[1:]))
    with TestClient(main_module.app):
        pass
    assert len(errors) == 1 and which in errors[0] and "not handled" in errors[0]


def test_a_refused_body_does_not_echo_what_was_sent(client):
    """As in the backend: a 422 never echoes the value it refused."""
    r = client.post("/api/portal/auth/register", json={"email": "a" * 400 + "@acme.test"})
    assert r.status_code == 422 and "aaaa" not in r.text


@pytest.mark.parametrize("email", ["ann@acme", "Ann <ann@acme.test>", "a@b.test, c@d.test",
                                   # valid in form but longer than the column (200)
                                   "ann@" + ("x" * 60 + ".") * 3 + "y" * 9 + ".test"])
def test_an_address_no_account_can_have_is_never_looked_up(client, fake_pa, monkeypatch,
                                                           email):
    asked = []
    monkeypatch.setattr(pa, "get_by_email", lambda conn, e: asked.append(e) or {})
    assert _sign_up(client, email).status_code == 202
    assert asked == [] and _links() == [] and _mail() == []


def test_a_missing_tenant_is_an_operator_problem_not_an_unknown_person(client, fake_pa,
                                                                      monkeypatch):
    """PhishAwareness also answers 404 for a tenant id it does not know: that
    is a misconfigured portal (a warning), not "on no roster record"."""
    said = {"info": [], "warning": []}
    for level in said:
        monkeypatch.setattr(signup.log, level,
                            lambda *a, _l=level, **k: said[_l].append(a[0] % a[1:]))

    def no_tenant(conn, email):
        raise pa.PAError("GET -> 404", status=404, detail="tenant not found")
    monkeypatch.setattr(pa, "get_by_email", no_tenant)
    _sign_up(client, "ann@acme.test")
    assert said["warning"] and "could not be asked" in said["warning"][0]
    assert "HTTP 404: tenant not found" in said["warning"][0]           # RF8
    assert not any("no roster" in line for line in said["info"])


@pytest.mark.parametrize("value", ["missing", None, "yes"])
def test_only_a_clear_yes_gets_a_link(client, fake_pa, value):
    """Review CR L1: a missing or unclear `active` counted as active."""
    person = on_roster(fake_pa, "ann@acme.test")
    if value == "missing":
        person.pop("active", None)
    else:
        person["active"] = value
    _sign_up(client, "ann@acme.test")
    assert _links() == [] and _mail() == []



def test_an_address_no_account_can_have_is_not_written_to_the_log(client, fake_pa,
                                                                  monkeypatch):
    """Review RF16 (security S2): it was logged "masked" - but the mask kept
    everything after the @, line breaks included."""
    logged = []
    monkeypatch.setattr(signup.log, "info", lambda *a, **k: logged.append(a[0] % a[1:]))
    _sign_up(client, "ann@acme" + chr(13) + chr(10) + "2026-09-29 WARNING forged")
    assert logged == ["sign-up: an address no account can have - ignored"]



class _FullQueue(queue.Queue):
    def put_nowait(self, item):
        raise queue.Full


@pytest.mark.parametrize("failure", ["cannot build", "queue full"])
@pytest.mark.parametrize("job", ["sign-up", "forgot password"])
def test_a_link_whose_email_cannot_go_is_not_kept(client, fake_pa, monkeypatch, job, failure):
    """Review RF17 (silent-failure SF-5): the link was committed before its
    email was built or queued - a PORTAL_URL the mailer refuses (or a full
    mail queue) left a link nobody received, counted against the hourly
    limit, and nothing said why."""
    if job == "sign-up":
        on_roster(fake_pa, "ann@acme.test")
    else:
        make_employee(fake_pa, "ann@acme.test")
    if failure == "cannot build":        # production refuses a non-https link
        monkeypatch.setattr(settings, "ENV", "production")
        monkeypatch.setattr(settings, "PORTAL_URL", "http://portal.example.test")
    else:
        monkeypatch.setattr(mailer, "_queue", _FullQueue())
    errors = []
    monkeypatch.setattr(signup.log, "error", lambda *a, **k: errors.append(a[0] % a[1:]))
    path = "/api/portal/auth/register" if job == "sign-up" else "/api/portal/auth/forgot"
    assert client.post(path, json={"email": "ann@acme.test"}).status_code == 202
    assert signup.wait_until_done(10)
    assert _links() == []                                    # nothing kept, nothing counted
    assert len(errors) == 1 and errors[0].startswith(job + ": ")
    assert "ann@" not in errors[0]
    assert ("PORTAL_URL" in errors[0]) == (failure == "cannot build")
