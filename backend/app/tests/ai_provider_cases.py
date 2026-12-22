"""What the AI provider's API tests share (Phase 9c, K-c - PLAN_PHASE9C_BUILD.md 5.3): the install with its
accounts, a console signed in as one of them, made-up keys of the API key's form, a key saved under another
ENCRYPTION_KEY, the clock, the audit rows and the counted wrong codes.

Every key here is a made-up value of the right form built in the test (random, never a real one); nothing
calls Claude (K2's guard). The install's own ENCRYPTION_KEY is a fresh one, set before any account is made (a
two-step secret is a secret column too): the development key the suite runs with by default is a published
one, under which no Claude key may be saved.
"""
from __future__ import annotations

import secrets
from datetime import datetime, timezone

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import text

import app.db.base as base
from app.ai import breaker
from app.api import routes_ai_provider as route
from app.config import settings
from app.db import models as m
from app.main import app
from app.tests.accounts import code_for, login, make_user

URL = "/api/v1/ai-provider"
REMOVE = f"{URL}/key/remove"
TEST = f"{URL}/test"              # K7
SAMPLE = f"{URL}/sample"
NOW = datetime(2026, 12, 19, 9, 30, tzinfo=timezone.utc)
OPUS, SONNET = "claude-opus-5-5", "claude-sonnet-5-5"
OPUS_56, SONNET_56 = "claude-opus-5-6", "claude-sonnet-5-6"         # offered since 22 Dec 2026 (F-a, N3541)
# as the screen offers them: the default - the user's choice of 20 Dec 2026 - first (F-a, N3535)
MODELS = [{"id": SONNET, "name": "Claude Sonnet 5.5"}, {"id": SONNET_56, "name": "Claude Sonnet 5.6"},
          {"id": OPUS, "name": "Claude Opus 5.5"}, {"id": OPUS_56, "name": "Claude Opus 5.6"}]
CAPS = {"per_run_cap": 10, "daily_draft_cap": 50, "daily_cost_cap_cents": 500}      # a new row's


def made_up_key(length: int = 90, kind: str = "api03") -> str:
    """A made-up value of the form `sk-ant-<kind>-` + `length` characters of [A-Za-z0-9_-] (token_urlsafe's
    alphabet) - random, built here, never a real key. The default is the API key's form (K4); `kind="usr"`
    the Console's API key linked to a user account (K-h)."""
    body = ""
    while len(body) < length:
        body += secrets.token_urlsafe(length)
    return f"sk-ant-{kind}-{body[:length]}"


def pieces(key: str) -> list[str]:
    """What of `key` no answer, audit detail or log line may hold: the key, what follows its kind, its last 8
    characters (its tail) and the first 8 after its kind."""
    body = key.split("-", 3)[3]
    return [key, body, key[-8:], body[:8]]


def holds_any(text_: str, key: str) -> list[str]:
    return [piece for piece in pieces(key) if piece in text_]


@pytest.fixture
def own_key(monkeypatch):
    """This install's own ENCRYPTION_KEY (a fresh one), no old keys."""
    key = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", key)
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", "")
    return key


@pytest.fixture
def clock(monkeypatch):
    """The AI provider's clock (routes_ai_provider._now) at [the moment the test sets], NOW at first - and the
    breaker's stopwatch with it, as time passes on both."""
    now = [NOW]
    monkeypatch.setattr(route, "_now", lambda: now[0])
    monkeypatch.setattr(breaker, "_monotonic", lambda: (now[0] - NOW).total_seconds())
    return now


@pytest.fixture
def install(own_key, fresh_db, dev_mail, clock):
    """Two organisations and an account of every role: the super administrator (`root`) and a second one
    (`root2`); Northwind's administrator, operator and department viewer."""
    with base.SessionLocal() as s:
        north, south = m.Tenant(name="Northwind"), m.Tenant(name="Southwind")
        s.add_all([north, south])
        s.commit()
        tid, other = north.id, south.id
    return {"tid": tid, "other": other,
            "root": make_user(None, "super_admin"), "root2": make_user(None, "super_admin"),
            "boss": make_user(tid, "org_admin"), "op": make_user(tid, "operator"),
            "viewer": make_user(tid, "dept_viewer")}


class Console:
    """`user` signed in to the console, asking the AI provider with a Bearer token (an Authorization header
    wins over the session cookie the sign-in left: no CSRF value is needed - the cookie's case is
    test_ai_provider_save.py's). Every answer is kept (`answers`), for the tests that read them all."""

    def __init__(self, user: dict):
        self.user = user
        self.client = TestClient(app)
        self.auth = {"Authorization": f"Bearer {login(self.client, user)}"}
        self.answers = []

    def _kept(self, r):
        self.answers.append(r)
        return r

    def code(self) -> str:
        return code_for(self.user["totp_secret"])

    def get(self):
        return self._kept(self.client.get(URL, headers=self.auth))

    def put(self, **body):
        form = {"model": SONNET, **CAPS, "tenant_ids": [], **body}
        return self._kept(self.client.put(URL, json=form, headers=self.auth))

    def remove(self, **body):
        return self._kept(self.client.post(REMOVE, json=body, headers=self.auth))

    def key_test(self, body=None):
        """K7's Test call (its body `{}`)."""
        return self._kept(self.client.post(TEST, json={} if body is None else body, headers=self.auth))

    def sample(self, **body):
        """K7's sample draft."""
        return self._kept(self.client.post(SAMPLE, json=body, headers=self.auth))


def saved_row(**values) -> None:
    """The install's row with `values` (through the model, under this server's key)."""
    with base.SessionLocal() as s:
        s.add(m.AIProvider(id=m.AI_PROVIDER_ROW, **values))
        s.commit()


def under_another_key(key: str) -> str:
    """The install's key column holds `key` saved under ANOTHER ENCRYPTION_KEY (a copy of another install's
    database, or the key changed since the save) - written straight into the column with SQL, the row made
    first if there is none. Returns what the column holds."""
    stored = Fernet(Fernet.generate_key()).encrypt(key.encode()).decode()
    with base.SessionLocal() as s:
        if s.get(m.AIProvider, m.AI_PROVIDER_ROW) is None:
            s.add(m.AIProvider(id=m.AI_PROVIDER_ROW))
            s.flush()
        s.execute(text("UPDATE ai_provider SET api_key = :key WHERE id = :id"),
                  {"key": stored, "id": m.AI_PROVIDER_ROW})
        s.commit()
    return stored


def stored_key():
    """The key as the client factory reads it (K5): the column alone, decrypted - inside its one read
    (models.ai_key_read, N3327: any other load of the column raises)."""
    from sqlalchemy import select
    with base.SessionLocal() as s, m.ai_key_read():
        return s.execute(select(m.AIProvider.api_key).where(m.AIProvider.id == m.AI_PROVIDER_ROW)).scalar()


def raw_key():
    """What the key column holds, as stored."""
    with base.SessionLocal() as s:
        return s.execute(text("SELECT api_key FROM ai_provider WHERE id = :id"),
                         {"id": m.AI_PROVIDER_ROW}).scalar()


def audit(*actions: str) -> list[tuple]:
    """The audit rows of `actions` (all when none named), oldest first: (tenant_id, actor, action, detail)."""
    with base.SessionLocal() as s:
        q = s.query(m.AuditLog)
        if actions:
            q = q.filter(m.AuditLog.action.in_(actions))
        return [(a.tenant_id, a.actor, a.action, a.detail) for a in q.order_by(m.AuditLog.created_at)]


def misses(user: dict) -> int:
    """The wrong codes counted on `user`'s account now."""
    with base.SessionLocal() as s:
        return s.query(m.UserTotp).filter_by(user_id=user["id"]).one().failed_count


def ticks() -> list[tuple]:
    """The organisations ticked, as stored: (tenant_id, ticked_by), by id."""
    with base.SessionLocal() as s:
        return [(t.tenant_id, t.ticked_by) for t in s.query(m.AIProviderTenant).order_by(
            m.AIProviderTenant.tenant_id)]
