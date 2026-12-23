"""Service tokens for scripts (Phase 6a-1 task 9; Gate 1 Q4; decision
"Sessions": scripts use service tokens). A script never uses a person's
session: an organisation admin makes a token for named scopes - shown once,
only its SHA-256 kept, 1 year by default, revocable - and it opens only its
own organisation's endpoints for those scopes.
"""
import hashlib
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import app.db.base as base
from app.accounts import service_tokens
from app.db import models as m
from app.main import app
from app.tests.accounts import login, make_user, own_code

T = datetime(2026, 10, 8, 9, 0, tzinfo=timezone.utc)


def _at(value):
    return datetime.fromisoformat(value) if value else None


def _url(tid):
    return f"/api/v1/tenants/{tid}/manage/service-tokens"


def _tenant(name="Acme"):
    with base.SessionLocal() as s:
        tenant = m.Tenant(name=name)
        s.add(tenant)
        s.commit()
        return tenant.id


@pytest.fixture
def tid(fresh_db):
    return _tenant()


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


@pytest.fixture
def clock(monkeypatch):
    now = [T]
    monkeypatch.setattr(service_tokens, "_now", lambda: now[0])
    return now


def _admin(client, tid, role="org_admin"):
    return {"Authorization": f"Bearer {login(client, make_user(tid, role))}"}


def _make(client, tid, headers, scopes, name="nightly import", **extra):
    return client.post(_url(tid), headers=headers,
                       json={"name": name, "scopes": scopes, "code": own_code(headers), **extra})


def _token(client, tid, scopes):
    r = _make(client, tid, _admin(client, tid), scopes)
    assert r.status_code == 201, r.text
    return r.json()["token"]


# what each scope opens (anything but 401/403 = past the door)
ROUTES = {
    "events:write": ("post", "/api/v1/tenants/{tid}/events", {"events": []}),
    "scores:recompute": ("post", "/api/v1/tenants/{tid}/recompute", None),
    "campaigns:link": ("post", "/api/v1/tenants/{tid}/campaigns/no-such-campaign/link",
                       {"external_ref": "42"}),
}


def _call(client, scope, tid, token):
    method, path, body = ROUTES[scope]
    return getattr(client, method)(path.format(tid=tid), json=body,
                                   headers={"Authorization": f"Bearer {token}"})


def test_an_organisation_admin_makes_a_token_that_is_shown_once(client, tid, clock):
    r = _make(client, tid, _admin(client, tid), ["events:write", "scores:recompute"])
    assert r.status_code == 201
    made = r.json()
    token = made.pop("token")
    assert token.startswith("pa_svc_")
    assert _at(made.pop("expires_at")) == T + timedelta(days=365)
    assert made == {"id": made["id"], "name": "nightly import",
                    "scopes": ["events:write", "scores:recompute"]}
    with base.engine.connect() as c:
        stored = [str(v) for row in c.execute(text("SELECT * FROM service_tokens")) for v in row]
        kept = c.execute(text("SELECT token_hash FROM service_tokens")).scalar()
    assert kept == hashlib.sha256(token.encode()).hexdigest()
    assert not [v for v in stored if token[7:] in v]
    listed = client.get(_url(tid), headers=_admin(client, tid)).json()
    assert [set(t) for t in listed] == [{"id", "name", "scopes", "created_by", "created_at",
                                         "expires_at", "last_used_at", "revoked_at", "status"}]


@pytest.mark.parametrize("role", ["operator", "dept_viewer"])
def test_only_an_organisation_admin_makes_or_sees_tokens(client, tid, role):
    h = _admin(client, tid, role)
    assert _make(client, tid, h, ["events:write"]).status_code == 403
    assert client.get(_url(tid), headers=h).status_code == 403


def test_an_admin_of_another_organisation_cannot(client, tid):
    other = _tenant("Contoso")
    assert _make(client, tid, _admin(client, other), ["events:write"]).status_code == 403


@pytest.mark.parametrize("scope", sorted(ROUTES))
def test_a_token_opens_exactly_its_scopes(client, tid, scope):
    token = _token(client, tid, [scope])
    for other, _ in ROUTES.items():
        r = _call(client, other, tid, token)
        if other == scope:
            assert r.status_code not in (401, 403), r.text
        else:
            assert r.status_code == 403, (other, r.text)


def test_a_token_sends_events_as_a_csv_file_too(client, tid, clock):
    """Review FX24: the CSV import is the one ASYNC route a token opens - the
    same door: its scope opens it (and notes the use), another scope does
    not, a token that is not valid gets the 401."""
    def send(token):
        return client.post(f"/api/v1/tenants/{tid}/events/csv",
                           files={"file": ("events.csv", b"campaign_id,employee_id,event_type\n",
                                           "text/csv")},
                           headers={"Authorization": f"Bearer {token}"})
    r = send(_token(client, tid, ["events:write"]))
    assert r.status_code == 200, r.text
    assert send(_token(client, tid, ["scores:recompute"])).status_code == 403
    assert send("pa_svc_" + "A" * 43).status_code == 401
    used = [t for t in client.get(_url(tid), headers=_admin(client, tid)).json()
            if "events:write" in t["scopes"]]
    assert [_at(t["last_used_at"]) for t in used] == [T]


@pytest.mark.parametrize("method, path", [
    ("get", "/api/v1/tenants/{tid}/dashboard/summary"),
    ("get", "/api/v1/tenants/{tid}/manage/users"),
    ("get", "/api/v1/tenants/{tid}/manage/service-tokens"),
    ("post", "/api/v1/seed/synthetic"),
    ("get", "/api/v1/auth/session"),
])
def test_a_token_opens_nothing_meant_for_people(client, tid, method, path):
    token = _token(client, tid, sorted(ROUTES))
    r = getattr(client, method)(path.format(tid=tid), headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 403 and "service token" in r.json()["detail"]


def test_a_token_opens_only_its_own_organisation(client, tid):
    token = _token(client, tid, sorted(ROUTES))
    other = _tenant("Contoso")
    for scope in ROUTES:
        assert _call(client, scope, other, token).status_code == 403


def test_a_revoked_token_opens_nothing(client, tid, clock):
    h = _admin(client, tid)
    made = _make(client, tid, h, ["scores:recompute"]).json()
    r = client.delete(f"{_url(tid)}/{made['id']}", headers=h)
    assert r.status_code == 200
    assert _call(client, "scores:recompute", tid, made["token"]).status_code == 401
    (listed,) = client.get(_url(tid), headers=h).json()
    assert _at(listed["revoked_at"]) == T


def test_an_expired_token_opens_nothing(client, tid, clock):
    token = _token(client, tid, ["scores:recompute"])
    clock[0] = T + timedelta(days=365, seconds=1)
    assert _call(client, "scores:recompute", tid, token).status_code == 401


def test_the_list_says_each_tokens_state_by_the_servers_clock(client, tid, clock):
    """Review FX16: the console shows the server's word - a browser's clock can
    be off. Expired AT its end, exactly when a script is refused; revoked wins."""
    h = _admin(client, tid)
    month = _make(client, tid, h, ["scores:recompute"], name="month", expires_in_days=30).json()
    _make(client, tid, h, ["scores:recompute"], name="year")
    gone = _make(client, tid, h, ["scores:recompute"], name="gone", expires_in_days=30).json()
    assert client.delete(f"{_url(tid)}/{gone['id']}", headers=h).status_code == 200

    def states():
        return {t["name"]: t["status"] for t in client.get(_url(tid), headers=h).json()}

    clock[0] = T + timedelta(days=30, seconds=-1)
    assert states() == {"month": "active", "year": "active", "gone": "revoked"}
    assert _call(client, "scores:recompute", tid, month["token"]).status_code not in (401, 403)
    clock[0] = T + timedelta(days=30)
    assert states() == {"month": "expired", "year": "active", "gone": "revoked"}
    assert _call(client, "scores:recompute", tid, month["token"]).status_code == 401


def test_a_shorter_life_can_be_chosen(client, tid, clock):
    r = _make(client, tid, _admin(client, tid), ["scores:recompute"], expires_in_days=30)
    assert _at(r.json()["expires_at"]) == T + timedelta(days=30)


def test_the_audit_log_names_the_token(client, tid):
    token = _token(client, tid, ["events:write"])
    assert _call(client, "events:write", tid, token).status_code == 200
    with base.SessionLocal() as s:
        actors = [a.actor for a in s.query(m.AuditLog).filter_by(action="ingest_events")]
    assert actors == ["service:nightly import"]


def test_last_use_is_recorded(client, tid, clock):
    h = _admin(client, tid)
    made = _make(client, tid, h, ["scores:recompute"]).json()
    clock[0] = T + timedelta(hours=2)
    _call(client, "scores:recompute", tid, made["token"])
    (listed,) = client.get(_url(tid), headers=h).json()
    assert _at(listed["last_used_at"]) == T + timedelta(hours=2)


@pytest.mark.parametrize("body", [
    {"name": "x", "scopes": ["users:write"]},
    {"name": "x", "scopes": []},
    {"name": "x", "scopes": ["events:write"], "expires_in_days": 0},
    {"name": "x", "scopes": ["events:write"], "expires_in_days": 366},
    {"name": "  ", "scopes": ["events:write"]},
    {"name": "y" * 81, "scopes": ["events:write"]},
])
def test_a_request_for_a_token_must_make_sense(client, tid, body):
    h = _admin(client, tid)
    assert client.post(_url(tid), headers=h, json={**body, "code": own_code(h)}).status_code == 422


@pytest.mark.parametrize("token", ["pa_svc_short", "pa_svc_" + "A" * 43])
def test_a_malformed_or_unknown_token_is_refused(client, tid, token):
    assert _call(client, "scores:recompute", tid, token).status_code == 401


def test_making_and_revoking_are_on_the_record(client, tid):
    h = _admin(client, tid)
    made = _make(client, tid, h, ["campaigns:link"]).json()
    client.delete(f"{_url(tid)}/{made['id']}", headers=h)
    assert client.delete(f"{_url(tid)}/{made['id']}", headers=h).status_code == 200   # again
    with base.SessionLocal() as s:
        rows = [(a.action, a.detail) for a in s.query(m.AuditLog).filter(
            m.AuditLog.action.like("%service_token")).order_by(m.AuditLog.created_at)]
    assert [action for action, _ in rows] == ["create_service_token", "revoke_service_token"]
    assert rows[0][1]["name"] == "nightly import" and "token" not in rows[0][1]


def test_another_organisation_cannot_revoke_a_token(client, tid):
    made = _make(client, tid, _admin(client, tid), ["scores:recompute"]).json()
    other = _tenant("Contoso")
    r = client.delete(f"{_url(other)}/{made['id']}", headers=_admin(client, other))
    assert r.status_code == 404
    assert _call(client, "scores:recompute", tid, made["token"]).status_code == 200


def test_the_token_itself_refuses_another_organisation(client, tid):
    """Defence in depth: every scoped route also checks the organisation
    (enforce_tenant) - the token's own check must hold for one that forgot."""
    from fastapi import HTTPException
    from starlette.requests import Request

    from app.api.security import _service
    token = _token(client, tid, ["scores:recompute"])
    request = Request({"type": "http", "path_params": {"tenant_id": "another-org"},
                       "headers": []})
    with base.SessionLocal() as db, pytest.raises(HTTPException) as refused:
        _service(request, token, db, "scores:recompute")
    assert refused.value.status_code == 403


def test_a_script_notes_its_token_use_without_a_second_connection(one_connection_pool, tid, clock):
    """Review FX2: as for a person's session - the request's own connection."""
    import time
    client = TestClient(app)
    token = _token(client, tid, ["scores:recompute"])
    started = time.monotonic()
    r = client.post(f"/api/v1/tenants/{tid}/recompute", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.text
    assert time.monotonic() - started < 1.5
    with base.engine.connect() as c:
        used = c.execute(text("SELECT last_used_at FROM service_tokens")).scalar()
    assert used is not None and str(used).startswith("2026-10-08 09:00")


def test_two_revokes_at_once_revoke_and_audit_once(tid, clock):
    """Review FX17: revoke read the token, then wrote it - two DELETEs at the
    same moment both saw it live, both "revoked" it (two audit rows, the
    first time overwritten). The second here read the token before the first
    committed - as a concurrent request does."""
    with base.SessionLocal() as first, base.SessionLocal() as second:
        token, row = service_tokens.issue(first, tid, "job", ["events:write"], created_by="a@acme.test")
        first.commit()
        seen = second.get(m.ServiceToken, row.id)       # its earlier read (a request holds its row)
        assert seen.revoked_at is None
        revoked, now_revoked = service_tokens.revoke(first, tid, row.id)
        assert now_revoked is True and revoked.revoked_at is not None     # the token as it is now
        first.commit()
        clock[0] += timedelta(minutes=1)
        again, now_revoked = service_tokens.revoke(second, tid, row.id)
        second.commit()
        assert now_revoked is False
        assert again is not None
    with base.engine.connect() as c:
        at = c.execute(text("SELECT revoked_at FROM service_tokens WHERE id = :i"), {"i": row.id}).scalar()
    assert str(at).startswith("2026-10-08 09:00")                   # the first revoke's time stays
