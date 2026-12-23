"""An organisation whose secrets this server cannot decrypt is an ordinary one wherever none of them is
wanted, and says so where one is (the final security review, batch A; design calls N3750-N3752). The row, one
secret read, and the walk through every route: lost_key_cases.py, here on SQLite and in test_postgres.py on
Postgres. Here besides: the way back - a secret saved while another, or its own old value, cannot be read -,
what an unreadable secret is never taken for (none set: the server-wide one would be used, the other
directory's people taken over), the webhook, and the syncs, which read their one secret before they go to the
network."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
from datetime import datetime, timedelta, timezone

import pytest

pytest.register_assert_rewrite("app.tests.lost_key_cases")      # its asserts say what they met

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

import app.db.base as base  # noqa: E402
from app import crypto  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import models as m  # noqa: E402
from app.integrations import entra, gophish_sync, gophish_webhook, ldap_dir  # noqa: E402
from app.logging_config import LOGGER_NAME  # noqa: E402
from app.main import app  # noqa: E402
from app.tests import lost_key_cases as cases  # noqa: E402
from app.tests.accounts import headers_for, own_code  # noqa: E402

GP, DIRECTORY = "/integration/gophish", "/integration/{}"
NO_CAMPAIGN = {"total": 0, "campaigns": []}          # the short list of a GoPhish that has none
UNDER_ANOTHER_KEY = "failed to decrypt a stored secret - ENCRYPTION_KEY may have changed since it was saved"


@pytest.mark.parametrize("case", cases.CASES, ids=lambda case: case.__name__)
def test_an_organisation_whose_secrets_are_under_a_lost_key(fresh_db, dev_mail, case):
    case()


@pytest.fixture
def lost(fresh_db):
    """The one organisation of the install, all six secrets under the lost key."""
    tid = cases.organisation("Acme")
    cases.lose(tid)
    return tid


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def ask(lost, client, monkeypatch):
    """A call of the organisation's administrator to a route of Manage, answered 200."""
    monkeypatch.setattr(settings, "INTEGRATION_HOST_ALLOWLIST", "gophish.test,dc.test,two.test")
    auth = headers_for(client, lost)

    def call(method: str, path: str, body=None, status: int = 200) -> dict:
        r = client.request(method, f"/api/v1/tenants/{lost}/manage{path}", headers=auth, json=body)
        assert r.status_code == status, r.text
        return r.json()
    call.code = lambda: own_code(auth)
    return call


@pytest.fixture
def decrypted(monkeypatch):
    """The values given to decrypt, from here on."""
    given, real = [], crypto.decrypt
    monkeypatch.setattr(crypto, "decrypt", lambda value: given.append(value) or real(value))
    return given


def _audit(tid: str, action: str) -> dict:
    a = m.AuditLog
    with base.SessionLocal() as s:
        return s.execute(select(a.detail).where(a.tenant_id == tid, a.action == action)
                         .order_by(a.created_at.desc()).limit(1)).scalar_one()


# --- the way back: a save -----------------------------------------------------------------------------------
# (what is saved, the column it writes, the panel's own test of the connection, its flag, the audit row)
SAVES = {
    "gophish": ("/integration/gophish/config", "api_key", "gophish_api_key", "api_key_set",
                "set_gophish_config", "api_key_set"),
    "entra": ("/integration/entra/config", "client_secret", "entra_client_secret", "client_secret_set",
              "set_entra_config", "secret_set"),
    "ldap": ("/integration/ldap/config", "bind_password", "ldap_bind_password", "bind_password_set",
             "set_ldap_config", "password_set"),
}


@pytest.fixture
def services(monkeypatch):
    """The three services answer whoever comes with the new secret: what each was given."""
    given = []
    monkeypatch.setattr(gophish_sync, "_get", lambda url, key, path, verify: given.append(key) or NO_CAMPAIGN)
    monkeypatch.setattr(entra, "_token", lambda tid, cid, secret: given.append(secret) or "token")
    monkeypatch.setattr(entra, "_http", lambda request, what: {"value": []})
    monkeypatch.setattr(ldap_dir, "_entries",
                        lambda uri, dn, password, *a, **kw: given.append(password) or [])
    return given


@pytest.mark.parametrize("service", SAVES)
def test_a_new_secret_is_saved_over_one_it_cannot_read_and_the_connection_works(lost, ask, services, service):
    """The way back: every other secret, and this one's old value, under the lost key - the new one is saved,
    on record, and used; the other five are left as they were."""
    path, field, column, flag, action, noted = SAVES[service]
    before = cases.stored(lost)
    assert ask("POST", path, {field: "a new one"})[flag] is True
    services.clear()
    status = ask("GET", path.replace("config", "status"))
    assert (status[flag], status["source"], status["error"] if "error" in status else None) == (
        True, "tenant", None)
    assert services == ["a new one"] and _audit(lost, action)[noted] is True
    after = cases.stored(lost)
    assert {c for c in cases.SECRETS if after[c] != before[c]} == {column}
    assert crypto.decrypt(after[column]) == "a new one"


@pytest.mark.parametrize("service", SAVES)
def test_a_save_that_brings_no_secret_keeps_the_one_it_cannot_read(lost, ask, service):
    """The connection's other settings saved: "set" is read from what the column holds, in the answer and on
    record, and the value is kept. (A new address drops it: test_secret_dropped_with_its_address.py,
    N3782.)"""
    path, _, _, flag, action, noted = SAVES[service]
    before = cases.stored(lost)
    other = {"gophish": {"verify_tls": True}, "entra": {"client_id": "app-2"},
             "ldap": {"base_dn": "dc=two"}}[service]
    assert ask("POST", path, other)[flag] is True
    assert _audit(lost, action)[noted] is True and cases.stored(lost) == before


@pytest.mark.parametrize("service", SAVES)
def test_a_secret_it_cannot_read_can_be_taken_away(lost, ask, service):
    path, field, column, flag, action, noted = SAVES[service]
    assert ask("POST", path, {field: " "})[flag] is False
    assert _audit(lost, action)[noted] is False and cases.stored(lost)[column] is None


# --- what an unreadable secret is not -----------------------------------------------------------------------
@pytest.fixture
def servers_own(monkeypatch):
    """The operator's server-wide connections, complete - for the one organisation of an install (N3)."""
    for name, value in (("GOPHISH_API_URL", "https://operator.test"), ("GOPHISH_API_KEY", "operators-key"),
                        ("GOPHISH_WEBHOOK_SECRET", "operators-webhook"),
                        ("ENTRA_TENANT_ID", "o"), ("ENTRA_CLIENT_ID", "o"),
                        ("ENTRA_CLIENT_SECRET", "operators"), ("LDAP_URI", "ldaps://operator.test"),
                        ("LDAP_BIND_DN", "o"), ("LDAP_BASE_DN", "o"), ("LDAP_BIND_PASSWORD", "operators")):
        monkeypatch.setattr(settings, name, value)


def test_it_is_never_taken_for_none_set(lost, servers_own):
    """An organisation with no secret of its own may use the operator's, alone on its install; one whose own
    cannot be read may not: no key, no source, and the sentence."""
    with base.SessionLocal() as s:
        tenant = s.get(m.Tenant, lost)
        gophish, directory, ldap = (module.connection(tenant) for module in (gophish_sync, entra, ldap_dir))
    assert (gophish.api_key, gophish.source, gophish.problem) == ("", None, cases.GOPHISH)
    assert (directory.client_secret, directory.source, directory.problem) == ("", None, cases.ENTRA)
    assert (ldap.bind_password, ldap.source, ldap.problem) == ("", None, cases.LDAP)
    # the rest of its own connection is shown as saved
    assert (gophish.base_url, directory.tenant_id, ldap.uri) == ("https://gophish.test", "directory-1",
                                                                  "ldaps://dc.test")


ANN = "ann@acme.example"


@pytest.mark.parametrize("sync, other", [("ldap", "entra"), ("entra", "ldap")])
@pytest.mark.parametrize("its_secret, owner", [("cannot be read", "other"), ("taken away", "sync")])
def test_a_sync_takes_over_the_other_directorys_people_only_when_it_is_no_longer_used(
        lost, ask, services, monkeypatch, sync, other, its_secret, owner):
    """A directory adopts the other one's people when the organisation no longer uses that one. One whose
    secret cannot be read is still used - its people stay its own; one whose secret was taken away is not."""
    path, field, *_ = SAVES[sync]
    ask("POST", path, {field: "a new one"})
    if its_secret == "taken away":
        ask("POST", SAVES[other][0], {SAVES[other][1]: ""})
    with base.SessionLocal() as s:
        s.query(m.Employee).filter_by(tenant_id=lost, email=ANN).update({"directory_id": f"{other}:7"})
        s.commit()
    module, listed = {"ldap": (ldap_dir, {"mail": ANN, "displayName": "Ann", "objectGUID": "9"}),
                      "entra": (entra, {"mail": ANN, "displayName": "Ann", "id": "9"})}[sync]
    monkeypatch.setattr(module, "fetch_users", lambda tenant, limit=None: [listed])
    assert ask("POST", f"/integration/{sync}/sync")["updated"] == 1
    with base.SessionLocal() as s:
        now = s.query(m.Employee.directory_id).filter_by(tenant_id=lost, email=ANN).scalar()
    assert now == {"other": f"{other}:7", "sync": f"{sync}:9"}[owner]


# --- the syncs read their one secret before they go to the network ------------------------------------------
def test_the_gophish_sync_reads_its_key_before_it_lets_the_database_go(lost, ask, services, monkeypatch):
    """Its key readable, the other five not: read while the row is the session's, and no transaction is open
    during the call - nor does the detached row, asked again there, need one."""
    ask("POST", f"{GP}/config", {"api_key": "a new one"})
    services.clear()
    with base.SessionLocal() as s:
        open_during = []
        monkeypatch.setattr(gophish_sync, "_get", lambda url, key, path, verify: (
            services.append(key), open_during.append(s.in_transaction())) and NO_CAMPAIGN)
        assert gophish_sync.sync_tenant(s, lost)["campaigns_synced"] == 0
    assert (services, open_during) == (["a new one"], [False])


# --- the webhook --------------------------------------------------------------------------------------------
@pytest.fixture
def heard(monkeypatch, caplog):
    """The webhook's own lines, its clock at [the moment the test sets]."""
    monkeypatch.setattr(logging.getLogger(LOGGER_NAME), "propagate", True)
    monkeypatch.setattr(gophish_webhook, "_unreadable", {}, raising=False)
    now = [datetime(2026, 12, 22, 9, 0, tzinfo=timezone.utc)]
    monkeypatch.setattr(gophish_webhook, "_now", lambda: now[0], raising=False)
    caplog.set_level(logging.WARNING)
    return now, lambda: [r.getMessage() for r in caplog.records if r.name == gophish_webhook.log.name]


def _event(client, tid: str, secret: str | None) -> tuple[int, dict]:
    body = json.dumps({"campaign_id": int(cases.GOPHISH_REF), "email": ANN, "message": "Email Opened",
                       "time": "2026-12-20T09:00:00Z"}).encode()
    signed = {} if secret is None else {
        "X-Gophish-Signature": "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()}
    r = client.post("/api/v1/integrations/gophish/webhook", params={"tenant_id": tid}, content=body,
                    headers=signed)
    return r.status_code, r.json()


def test_a_webhook_whose_secret_cannot_be_read_is_refused_as_a_wrong_signature_is(
        lost, client, servers_own, heard):
    """Signed with its own secret, with the server-wide one, or not at all: 401 with the same words as a wrong
    signature - never taken as if it had no secret of its own (development would take it unsigned) - and
    nothing stored. Said at once, then at most once a day, with how many were left out."""
    now, said = heard
    refused = (401, {"detail": "invalid GoPhish webhook signature"})
    for secret in ("the webhook_secret", "operators-webhook", None):
        assert _event(client, lost, secret) == refused
    now[0] += timedelta(hours=23, minutes=59)
    assert _event(client, lost, None) == refused
    line = (f"the webhook secret of organisation {lost} cannot be read ({UNDER_ANOTHER_KEY}): its GoPhish "
            "webhooks are refused as a wrong signature is - list the old key in ENCRYPTION_OLD_KEYS, or set "
            "a new webhook secret (Manage -> Integration) and enter it in GoPhish")
    assert said() == [line]
    now[0] += timedelta(minutes=1)
    assert _event(client, lost, None) == refused
    assert said() == [line, f"{line} - 3 more such webhooks since the last such line"]
    with base.SessionLocal() as s:
        e = m.InteractionEvent
        assert s.query(e).filter_by(tenant_id=lost, event_type=m.EventType.opened).count() == 0


def test_a_webhook_whose_own_secret_can_be_read_is_taken_whatever_the_other_five_hold(
        lost, ask, client, heard, decrypted):
    now, said = heard
    new = ask("POST", "/integration/rotate", {"field": "webhook_secret", "code": ask.code()})["value"]
    held = cases.stored(lost)
    decrypted.clear()
    status, answer = _event(client, lost, new)
    assert (status, answer["status"], said()) == (200, "recorded", [])
    assert decrypted == [held["webhook_secret"]]
