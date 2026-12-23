"""
The account-link page's API (Phase 5b-1 task 5): inspect a link (whose it is,
without using it) and complete it by choosing a password. Setup and invite
links activate the account and confirm its address (decision H); a reset link
changes the password; a setup link also closes setup and - after a recovery -
disables the previous super administrator.
"""
import os

os.environ.setdefault("DATABASE_URL", "sqlite://")

import re  # noqa: E402
import urllib.request  # noqa: E402
from datetime import datetime, timedelta, timezone  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

import app.db.base as base  # noqa: E402
from app import admin_recovery  # noqa: E402
from app.accounts import breach, links, setup  # noqa: E402
from app.accounts import passwords as pw  # noqa: E402
from app.api.security import hash_password, verify_password  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import models as m  # noqa: E402
from app.main import app  # noqa: E402
from app.tests.accounts import link_token, sent_mail  # noqa: E402

GOOD = "violet-harbor-ceramic-47"
INSPECT, COMPLETE = "/api/v1/account/link/inspect", "/api/v1/account/link/complete"
P = m.LinkPurpose


@pytest.fixture
def client(fresh_db, dev_mail):
    return TestClient(app)


def _db():
    return base.SessionLocal()


def _account(email, *, purpose=P.invite, status=m.UserStatus.invited, password=None,
             role=m.UserRole.operator, org="Northwind Traders"):
    """An account in its own organisation with one link; returns (token, user id)."""
    with _db() as db:
        tenant = m.Tenant(name=org)
        db.add(tenant)
        db.flush()
        user = m.User(tenant_id=tenant.id, email=email, role=role, status=status,
                      password_hash=hash_password(password) if password else None)
        db.add(user)
        db.flush()
        token, _ = links.issue(db, user, purpose, created_by="admin@acme.test")
        db.commit()
        return token, user.id


def _user(uid):
    with _db() as db:
        return db.get(m.User, uid)


def _audit(action):
    with _db() as db:
        return [(a.actor, a.detail) for a in db.query(m.AuditLog).filter_by(action=action)]


# --- invite ------------------------------------------------------------------
def test_inspect_shows_whose_link_it_is_without_using_it(client):
    token, _ = _account("ann@acme.test")
    r = client.post(INSPECT, json={"token": token})
    assert r.status_code == 200
    body = r.json()
    assert (body["purpose"], body["email"], body["organisation"]) == (
        "invite", "ann@acme.test", "Northwind Traders")
    assert datetime.fromisoformat(body["expires_at"]) > datetime.now(timezone.utc) + timedelta(hours=71)
    assert client.post(INSPECT, json={"token": token}).status_code == 200    # still unused


def test_an_invite_link_activates_the_account_and_confirms_its_address(client):
    token, uid = _account("ann@acme.test")
    r = client.post(COMPLETE, json={"token": token, "password": GOOD})
    assert (r.status_code, r.json()) == (200, {"email": "ann@acme.test", "purpose": "invite"})
    user = _user(uid)
    assert user.status == m.UserStatus.active and user.confirmed_at is not None
    assert verify_password(GOOD, user.password_hash)
    assert _audit("account_activated") == [("ann@acme.test", {"purpose": "invite"})]


def test_a_link_works_once(client):
    token, _ = _account("ann@acme.test")
    assert client.post(COMPLETE, json={"token": token, "password": GOOD}).status_code == 200
    again = client.post(COMPLETE, json={"token": token, "password": "another-" + GOOD})
    assert again.status_code == 400
    assert client.post(INSPECT, json={"token": token}).status_code == 400


def test_a_refused_password_changes_nothing_and_says_every_reason(client):
    token, uid = _account("ann.lee@acme.test")
    r = client.post(COMPLETE, json={"token": token, "password": "northwind-ann-1234"})
    assert r.status_code == 422
    assert r.json() == {"detail": {"password": [pw.NAME, pw.ORG, pw.SEQUENCE]}}
    user = _user(uid)
    assert user.status == m.UserStatus.invited and user.password_hash is None
    assert client.post(COMPLETE, json={"token": token, "password": GOOD}).status_code == 200


def test_the_password_is_stored_in_its_normalised_form(client):
    token, uid = _account("ann@acme.test")
    fullwidth = "".join(chr(ord(c) + 0xFEE0) for c in "violet") + "-harbor-ceramic-47"
    assert client.post(COMPLETE, json={"token": token, "password": fullwidth}).status_code == 200
    assert verify_password(GOOD, _user(uid).password_hash)                  # NFKC form
    assert pw.normalise(fullwidth) == GOOD


def test_the_accounts_other_links_stop_working(client):
    token, uid = _account("ann@acme.test")
    with _db() as db:
        reset, _ = links.issue(db, db.get(m.User, uid), P.reset, created_by="x")
        db.commit()
    assert client.post(COMPLETE, json={"token": token, "password": GOOD}).status_code == 200
    assert client.post(INSPECT, json={"token": reset}).status_code == 400


# --- reset -------------------------------------------------------------------
def test_a_reset_link_changes_the_password_of_an_active_account(client):
    token, uid = _account("ann@acme.test", purpose=P.reset, status=m.UserStatus.active,
                          password="the-old-password-9")
    r = client.post(COMPLETE, json={"token": token, "password": GOOD})
    assert (r.status_code, r.json()["purpose"]) == (200, "reset")
    user = _user(uid)
    assert verify_password(GOOD, user.password_hash)
    assert not verify_password("the-old-password-9", user.password_hash)
    assert user.confirmed_at is not None          # the link proved the mailbox too
    assert _audit("password_reset") == [("ann@acme.test", {"purpose": "reset"})]


def test_a_disabled_account_cannot_use_a_link(client):
    token, uid = _account("ann@acme.test", purpose=P.reset, status=m.UserStatus.disabled,
                          password="the-old-password-9")
    for route, body in ((INSPECT, {"token": token}), (COMPLETE, {"token": token, "password": GOOD})):
        assert client.post(route, json=body).status_code == 400
    assert verify_password("the-old-password-9", _user(uid).password_hash)


def test_every_unusable_link_gets_the_same_answer(client):
    used, _ = _account("a@acme.test")
    client.post(COMPLETE, json={"token": used, "password": GOOD})
    revoked, rid = _account("b@acme.test")
    with _db() as db:
        links.revoke(db, rid)
        db.commit()
    expired, eid = _account("c@acme.test")
    with _db() as db:
        db.execute(text("UPDATE account_links SET expires_at = :t WHERE user_id = :u"),
                   {"t": datetime.now(timezone.utc) - timedelta(seconds=1), "u": eid})
        db.commit()
    answers = set()
    for token in (used, revoked, expired, "Z" * 43, "short", "../../etc/passwd"):
        for route, body in ((INSPECT, {"token": token}),
                            (COMPLETE, {"token": token, "password": GOOD})):
            r = client.post(route, json=body)
            answers.add((r.status_code, r.text))
    assert answers == {(400, '{"detail":"' + links.LinkInvalid().args[0] + '"}')}


# --- setup and recovery ------------------------------------------------------
_CODE = re.compile(r"\b([2-9A-HJ-NP-Z]{4}(?:-[2-9A-HJ-NP-Z]{4}){3})\b")


def _setup_link(client, capsys, email="owner@acme.test", recovery=False):
    if recovery:
        admin_recovery.main([])
    else:
        setup.on_startup()
    code, = _CODE.findall(capsys.readouterr().out)
    assert client.post("/api/v1/setup", json={"code": code, "email": email}).status_code == 202
    return link_token(sent_mail(email)[0])


def test_the_setup_link_activates_the_super_admin_and_closes_setup(client, capsys):
    token = _setup_link(client, capsys)
    r = client.post(COMPLETE, json={"token": token, "password": GOOD})
    assert (r.status_code, r.json()) == (200, {"email": "owner@acme.test", "purpose": "setup"})
    with _db() as db:
        owner = db.query(m.User).filter_by(email="owner@acme.test").one()
        assert (owner.role, owner.status, owner.tenant_id) == (
            m.UserRole.super_admin, m.UserStatus.active, None)
        assert owner.confirmed_at is not None
        assert db.get(m.SetupCode, m.SETUP_CODE_ROW) is None                 # code dead
    assert client.get("/api/v1/setup/status").json() == {"needed": False}
    assert _audit("super_admin_replaced") == []


def test_completing_a_recovery_disables_the_previous_super_admin(client, capsys):
    first = _setup_link(client, capsys, "lost@acme.test")
    client.post(COMPLETE, json={"token": first, "password": GOOD})
    with _db() as db:
        lost = db.query(m.User).filter_by(email="lost@acme.test").one()
        old_reset, _ = links.issue(db, lost, P.reset, created_by="x")
        db.commit()
    token = _setup_link(client, capsys, "new-owner@acme.test", recovery=True)
    assert client.post(COMPLETE, json={"token": token,
                                       "password": "copper-lantern-meadow-58"}).status_code == 200
    with _db() as db:
        status = {u.email: u.status for u in db.query(m.User)}
        assert db.get(m.SetupCode, m.SETUP_CODE_ROW) is None
    assert status == {"lost@acme.test": m.UserStatus.disabled,
                      "new-owner@acme.test": m.UserStatus.active}
    assert client.post(INSPECT, json={"token": old_reset}).status_code == 400
    with _db() as db:                    # revoked too, not only refused while disabled
        row = db.query(m.AccountLink).filter_by(token_hash=links.hash_token(old_reset)).one()
        assert row.revoked_at is not None
    assert _audit("super_admin_replaced") == [("new-owner@acme.test",
                                               {"disabled": ["lost@acme.test"]})]


# --- no write lock while Have I Been Pwned is asked ---------------------------
class _Answer:
    status = 200

    def __init__(self, body):
        self.body = body

    def read(self, n=-1):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_no_database_lock_is_held_while_the_breach_service_is_asked(client, monkeypatch, fresh_db):
    token, uid = _account("ann@acme.test")
    other = create_engine(fresh_db.url, connect_args={"timeout": 0.2})
    asked = []

    class Opener:
        handlers = []

        def open(self, req: urllib.request.Request, timeout=None):
            with other.begin() as c:            # another writer while we wait for HIBP
                c.execute(text("UPDATE users SET department_scope = department_scope"))
            # and the request holds no connection: its read transaction ended
            asked.append((req.full_url, fresh_db.pool.checkedout()))
            return _Answer(b"0000000000000000000000000000000000A:1\r\n")
    monkeypatch.setattr(settings, "PASSWORD_BREACH_CHECK", "hibp")
    monkeypatch.setattr(breach, "_OPENER", Opener())
    try:
        assert client.post(COMPLETE, json={"token": token, "password": GOOD}).status_code == 200
    finally:
        other.dispose()
    assert [held for _url, held in asked] == [0]
    assert _user(uid).status == m.UserStatus.active


def test_no_password_is_set_while_the_password_list_is_unavailable(client, monkeypatch, tmp_path):
    """Review FA-L4: a clear 503, never a bare 500 - and never a password
    accepted without the list."""
    token, uid = _account("ann@acme.test")
    target = tmp_path / "common_passwords.txt.gz"
    target.write_bytes(b"")
    monkeypatch.setattr(pw, "LIST_FILE", target)
    monkeypatch.setattr(pw, "_hashes", None)
    monkeypatch.setattr(pw, "_failure", None, raising=False)
    r = TestClient(app, raise_server_exceptions=False).post(
        COMPLETE, json={"token": token, "password": GOOD})
    assert r.status_code == 503 and "password check" in r.json()["detail"]
    assert _user(uid).status == m.UserStatus.invited
    health = client.get("/health").json()
    assert (health["status"], health["password_check"]) == ("degraded", "unavailable")


def test_the_password_is_hashed_before_the_write_begins(client, monkeypatch, fresh_db):
    """Review CR-L6 / DB-L8: PBKDF2 (~180 ms) ran after the link's UPDATE had
    taken SQLite's write lock - every other writer waited for it."""
    from app.api import routes_account
    token, uid = _account("ann@acme.test")
    other = create_engine(fresh_db.url, connect_args={"timeout": 0.2})
    real, wrote = routes_account.hash_password, []

    def hashing(password):
        with other.begin() as c:            # another writer while the password is hashed
            c.execute(text("UPDATE users SET department_scope = department_scope"))
        wrote.append(True)
        return real(password)
    monkeypatch.setattr(routes_account, "hash_password", hashing)
    try:
        r = TestClient(app, raise_server_exceptions=False).post(
            COMPLETE, json={"token": token, "password": GOOD})
    finally:
        other.dispose()
    assert r.status_code == 200 and wrote == [True]
    assert _user(uid).status == m.UserStatus.active


def test_a_rejected_password_is_not_echoed_in_the_validation_answer(client):
    """Review FA-L5: FastAPI's 422 carried the whole rejected value ("input")
    - a proxy or client that logs response bodies would store the password."""
    secret = "my-secret-passphrase-" * 60                # over the 1024 the schema accepts
    r = client.post(COMPLETE, json={"token": "x" * 43, "password": secret})
    assert r.status_code == 422
    assert "my-secret-passphrase" not in r.text
    detail = r.json()["detail"]
    assert detail and all("input" not in e and "ctx" not in e for e in detail)
    assert detail[0]["loc"] == ["body", "password"] and detail[0]["msg"]


_USERS = "/api/v1/tenants/{tenant_id}/manage/users"
DOCUMENTED = {                     # the refusals each account route can answer (review FA-M2)
    ("get", "/api/v1/setup/status"): {429},
    ("post", "/api/v1/setup"): {403, 404, 409, 422, 429, 500, 502, 503},
    ("post", "/api/v1/account/link/inspect"): {400, 429},
    ("post", "/api/v1/account/link/complete"): {400, 422, 429, 503},
    ("post", "/api/v1/account/forgot"): {429},
    ("get", "/api/v1/organisations"): {401, 403},
    ("post", "/api/v1/organisations"): {401, 403, 409, 422, 429, 500, 502, 503},
    ("get", _USERS): {401, 403, 404},
    ("post", _USERS): {401, 403, 404, 409, 422, 429, 500, 502, 503},
    ("post", _USERS + "/{user_id}/resend-invite"): {401, 403, 404, 409, 500, 502, 503},
    ("patch", _USERS + "/{user_id}"): {401, 403, 404, 422, 429, 503},
    ("delete", _USERS + "/{user_id}"): {400, 401, 403, 404},
    ("post", _USERS + "/{user_id}/reset-password"): {401, 403, 404, 409, 500, 502, 503},
}
# ... and those that ask for the administrator's own code (the change of an account: for a higher role): a
# refused one says which (`code`), another not
OWN_CODE = {("post", "/api/v1/organisations"), ("post", _USERS), ("patch", _USERS + "/{user_id}")}


@pytest.mark.parametrize(("method", "path"), sorted(DOCUMENTED), ids=lambda v: str(v))
def test_the_account_routes_document_their_refusals(method, path):
    """Review FA-M2: the API description showed only the success answer and
    FastAPI's validation list - a console (5b-2) or a generated client had to
    guess every refusal. Each one is described, with its body."""
    spec = app.openapi()
    responses = spec["paths"][path][method]["responses"]
    missing = DOCUMENTED[(method, path)] - {int(code) for code in responses if code.isdigit()}
    assert not missing, missing
    for code in DOCUMENTED[(method, path)] - {422}:
        schema = responses[str(code)]["content"]["application/json"]["schema"]
        body = "SessionEndedOut" if code == 401 else "ErrorOut"     # a 401 says why (review FX21)
        said = {"$ref": f"#/components/schemas/{body}"}
        if (method, path) in OWN_CODE and code in (403, 429):
            assert schema["anyOf"] == [said, {"$ref": "#/components/schemas/StepRefusedOut"}], (code, schema)
        else:
            assert schema == said, (code, schema)


def test_the_password_answer_is_described_as_it_is_sent():
    spec = app.openapi()
    r422 = spec["paths"]["/api/v1/account/link/complete"]["post"]["responses"]["422"]
    assert r422["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/PasswordProblems"}
    rules = spec["components"]["schemas"]["PasswordRules"]["properties"]["password"]
    assert rules["type"] == "array" and rules["items"] == {"type": "string"}
