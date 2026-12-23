"""At most ten calls of one organisation to its GoPhish, Entra and LDAP are under way at once (the check of
the review's fixes, out-1; design call N3863). Each holds one of the server's 40 worker threads for as long as
the service takes, up to a minute: forty of one organisation's stopped every other's requests for 57
seconds."""
from __future__ import annotations

import io
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.config import settings
from app.db import models as m
from app.integrations import entra, gophish_admin, gophish_sync, ldap_dir, outbound
from app.main import app
from app.tests.accounts import headers_for

GP = "/api/v1/tenants/{}/manage/integration/gophish"
LAUNCH = {"name": "Spring", "template": "T", "page": "P", "smtp": "S", "group": "G", "url": "https://x.test",
          "authorized": True}
SAID = "10 other requests of your organisation are still waiting for an answer from GoPhish or the directory"


class Slow:
    """GoPhish of two organisations: every question waits until `go`."""

    def __init__(self):
        self.go, self.waiting, self.most = threading.Event(), 0, 0
        self._lock = threading.Lock()

    def __call__(self, *_, **__):
        with self._lock:
            self.waiting += 1
            self.most = max(self.most, self.waiting)
        assert self.go.wait(20)
        with self._lock:
            self.waiting -= 1
        raise TimeoutError

    def until(self, n: int) -> None:
        end = time.monotonic() + 15
        while self.waiting < n:
            assert time.monotonic() < end, self.waiting
            time.sleep(0.01)


@pytest.fixture
def orgs(fresh_db, monkeypatch):
    monkeypatch.setattr(settings, "INTEGRATION_HOST_ALLOWLIST", "gp.corp.test,dc.corp.test")
    made = []
    with base.SessionLocal() as s:
        for name in ("Slow", "Beside it"):
            t = m.Tenant(name=name, gophish_base_url="https://gp.corp.test", gophish_api_key="k",
                         entra_tenant_id="acme.test", entra_client_id="c", entra_client_secret="s",
                         ldap_uri="ldaps://dc.corp.test", ldap_bind_dn="cn=r", ldap_bind_password="pw",
                         ldap_base_dn="dc=test")
            s.add(t)
            s.flush()
            made.append(t.id)
        s.commit()
    return made


@pytest.fixture
def slow(monkeypatch):
    service = Slow()
    monkeypatch.setattr(outbound, "open_url", service)
    yield service
    service.go.set()


def _caller(tid: str, *secrets):
    with base.SessionLocal() as s:
        return outbound.before_call(s, s.get(m.Tenant, tid), *secrets)


def _status(tid):
    """What a request does: its organisation named before the call, in a thread of its own."""
    return gophish_sync.test_connection(_caller(tid, "gophish_api_key"))


def test_the_eleventh_is_refused_at_once_and_another_organisation_is_not(orgs, slow):
    ours, theirs = orgs
    with ThreadPoolExecutor(12) as pool:
        first = [pool.submit(_status, ours) for _ in range(10)]
        slow.until(10)
        start = time.monotonic()
        refused = pool.submit(_status, ours).result(5)
        assert time.monotonic() - start < 5 and refused["reachable"] is False
        assert refused["error"].startswith(SAID)
        beside = pool.submit(_status, theirs)
        slow.until(11)                                  # it is asked: theirs are counted on their own
        slow.go.set()
        assert {f.result(20)["error"] for f in (*first, beside)} == {gophish_sync.NOT_IN_TIME}
    assert slow.most == 11
    assert outbound._under_way == {}                    # each gave its place back, a failed one too


def test_the_page_and_load_content_fit_in(orgs, slow):
    """What the console asks at once at the most, twice over: the page's status and Load content's four."""
    with ThreadPoolExecutor(10) as pool:
        asked = [pool.submit(_status, orgs[0]) for _ in range(10)]
        slow.until(10)
        slow.go.set()
        assert [SAID in f.result(20)["error"] for f in asked] == [False] * 10


@pytest.fixture
def full(orgs):
    """The first organisation's ten places taken."""
    outbound._under_way[orgs[0]] = outbound.CALLS_AT_ONCE
    yield orgs[0]
    outbound._under_way.clear()


def test_a_refused_launch_has_not_gone_out(full):
    """Nothing was sent: the answer is the refusal, never "it may have gone out", and nothing is on record."""
    _refused(full)


def _refused(tid: str) -> None:
    """The launch's refusal, and nothing of it on record."""
    client = TestClient(app)
    r = client.post(GP.format(tid) + "/campaigns/launch", headers=headers_for(client, tid), json=LAUNCH)
    assert r.status_code == 502, r.text
    assert r.json()["detail"].startswith(f"This campaign was not launched: {SAID}"), r.text
    with base.SessionLocal() as s:
        assert s.query(m.AuditLog).filter_by(tenant_id=tid, action="gophish_launch_campaign").count() == 0


@pytest.mark.parametrize("step", ["list_pages", "group_emails", "create_campaign"])
def test_a_launch_stops_at_the_step_that_was_never_asked(orgs, monkeypatch, step):
    """calls-2 of the check of batch K (N3982): ten calls wait at one step of the launch, and one ends right
    after it. A safety check that GoPhish fails is passed over with a warning. One that this server did not
    even ask was passed over too, and the campaign went out."""
    asked, real = [], getattr(gophish_admin, step)

    def gophish(req, timeout, verify):
        asked.append(req.get_method())
        return io.BytesIO(b'{"id": 9}' if req.get_method() == "POST" else b"[]")

    def while_ten_wait(*a):
        outbound._under_way[orgs[0]] = outbound.CALLS_AT_ONCE
        try:
            return real(*a)
        finally:
            outbound._under_way.clear()
    monkeypatch.setattr(outbound, "open_url", gophish)
    monkeypatch.setattr(gophish_admin, step, while_ten_wait)
    _refused(orgs[0])
    assert asked == ["GET"] * ["list_pages", "group_emails", "create_campaign"].index(step)


@pytest.mark.parametrize("module, error, reader", [(ldap_dir, ldap_dir.LdapError, "_entries"),
                                                   (entra, entra.EntraError, "_token")],
                         ids=["LDAP", "Entra"])
def test_a_directorys_reading_is_one_of_the_ten(full, orgs, monkeypatch, module, error, reader):
    """From the bind, or the token, to the last page: one call, and one place."""
    seen = []

    def noted(*a, **kw):
        seen.append(dict(outbound._under_way))
        return "token" if reader == "_token" else []
    monkeypatch.setattr(module, reader, noted)
    monkeypatch.setattr(entra, "_http", lambda req, what: {"value": noted() and []})
    with pytest.raises(error, match=SAID):
        module.fetch_users(_caller(full, *module.SECRETS))
    assert seen == []
    module.fetch_users(_caller(orgs[1], *module.SECRETS))
    assert seen and all(taken[orgs[1]] == 1 for taken in seen)
    assert outbound._under_way == {full: outbound.CALLS_AT_ONCE}


def test_security_md_says_one_number_in_both_places():
    """Section 4 had the ten; section 5 still said that there was no limit for each organisation."""
    security = (Path(__file__).resolve().parents[3] / "SECURITY.md").read_text(encoding="utf-8")
    security = " ".join(security.split())
    assert outbound.CALLS_AT_ONCE == 10 and outbound.ANSWER_S == 60
    assert "An organisation can have ten calls to its GoPhish, Entra and LDAP under way at once" in security
    assert "One organisation can have ten such calls under way (section 4)" in security
    assert "no limit for each organisation" not in security
