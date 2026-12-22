"""A budget is counted by network over IPv6 (the final security review, be-auth-3 = po-auth-2; design call
N3762).

Whoever has one IPv6 address has its whole /64 - 2^64 addresses. The limit counted each of them on its own,
so a caller who took a new one for every try was never answered 429: no limit on passwords, setup codes or
links, and one portal could use up its organisation's cap. An IPv6 caller now pays as its /64, and all of a
/48 together have ten times that; an IPv4 address pays as before.
"""
import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.accounts import sessions
from app.api import ratelimit
from app.config import settings
from app.db import models as m
from app.main import app
from app.tests.accounts import code_for, make_user, password_step, step_headers

LOGIN, VERIFY = "/api/v1/auth/login", "/api/v1/auth/verify"
NOBODY = {"username": "nobody@acme.test", "password": "Not-The-Password-42"}
TOKEN = "portal-service-token-0123456789abcdef"


@pytest.fixture(autouse=True)
def _fresh(fresh_db):
    ratelimit._reset()
    yield
    ratelimit._reset()


def tries(hosts, path=LOGIN, headers=None):
    """What each of `hosts`, one after the other, is answered at a sign-in."""
    return [TestClient(app, client=(host, 50000)).post(path, data=NOBODY, headers=headers).status_code
            for host in hosts]


def test_one_64_has_one_budget_however_many_addresses_it_uses(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 5)
    assert tries(f"2001:db8:1:1::{n:x}" for n in range(1, 8)) == [401] * 5 + [429] * 2
    # the same network on every other path of the group, and for a sign-in through the portal
    there = TestClient(app, client=("2001:db8:1:1:ffff::1", 50000))
    assert there.get("/api/v1/setup/status").status_code == 429
    assert there.post("/api/v1/account/forgot", json={"email": "a@b.test"}).status_code == 429
    assert there.post(VERIFY, data=NOBODY).status_code == 429


def test_another_64_is_not_held_back_by_it(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 2)
    assert tries(["2001:db8:1:1::1"] * 3) == [401, 401, 429]
    assert tries(["2001:db8:1:2::1", "2001:db8:2:1::1"]) == [401, 401]    # of its /48, and of another


def test_a_whole_48_has_ten_times_that(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 1)
    assert ratelimit.WIDE_FACTOR == 10
    assert tries(f"2001:db8:1:{n:x}::1" for n in range(1, 13)) == [401] * 10 + [429] * 2
    assert tries(["2001:db8:2:1::1"]) == [401]


def test_a_refused_try_uses_up_nothing_of_the_wider_network(monkeypatch):
    """One /64 that goes on past its own budget must not shut out the rest of its /48 - a provider's
    customers, an office's other networks."""
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 1)
    assert tries(["2001:db8:1:1::1"] * 30) == [401] + [429] * 29
    assert tries(f"2001:db8:1:{n:x}::1" for n in range(2, 11)) == [401] * 9


def test_a_try_the_wider_network_refuses_uses_up_nothing_of_its_own(monkeypatch):
    """The /48 is full: a /64 that tried meanwhile, in vain, still has its whole budget once there is room."""
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 1)
    now = [1_000.0]
    monkeypatch.setattr(ratelimit.time, "time", lambda: now[0])
    assert tries(f"2001:db8:1:{n:x}::1" for n in range(1, 11)) == [401] * 10
    now[0] += 30
    assert tries(["2001:db8:1:ff::1"]) == [429]
    now[0] += 31                                          # the first ten are a minute old; that one is not
    assert tries(["2001:db8:1:ff::1"]) == [401]


def test_an_ipv4_address_pays_as_before(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 2)
    assert tries(["192.0.2.1"] * 3) == [401, 401, 429]
    assert tries(["192.0.2.2", "192.0.2.3", "192.0.2.4"]) == [401] * 3        # each its own, no wider one
    # the same address as a server that listens on IPv6 sees it
    assert tries(["::ffff:192.0.2.1", "::ffff:192.0.2.5"]) == [429, 401]


@pytest.mark.parametrize("host", ["unknown", "testclient", ""])
def test_a_caller_that_is_no_address_is_counted_as_it_is(host):
    assert ratelimit.address_budgets("login", host, 7) == [(("login", host), 7)]


def test_the_wider_network_is_the_one_the_sign_in_watch_knows():
    [own, wide] = ratelimit.address_budgets("beacon", "2001:db8:1:2:3::4", 600)
    assert own == (("beacon", "2001:db8:1:2::/64"), 600)
    assert wide == (("beacon", sessions.ip_prefix("2001:db8:1:2:3::4")), 6000) == (
        ("beacon", "2001:db8:1::/48"), 6000)


@pytest.fixture
def portal():
    """An organisation with a portal: the headers it forwards an administrator's address with."""
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Acme", portal_service_token=TOKEN)
        s.add(tenant)
        s.commit()
        tid = tenant.id

    def forwarded(ip, token=TOKEN):
        return {"X-Portal-Token": token, "X-Portal-Tenant": tid, "X-Portal-Client-IP": ip}
    return forwarded


def test_an_address_the_portal_forwards_is_counted_by_its_network(portal, monkeypatch):
    """One /64 at a portal's admin page is held to its own budget, so it alone cannot use up what all of the
    organisation's administrators share."""
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 2)
    server = TestClient(app, client=("192.0.2.9", 50000))
    codes = [server.post(VERIFY, data=NOBODY, headers=portal(f"2001:db8:1:1::{n:x}")).status_code
             for n in range(1, 31)]
    assert codes == [401] * 2 + [429] * 28
    assert server.post(VERIFY, data=NOBODY, headers=portal("198.51.100.7")).status_code == 401


def test_made_up_organisations_are_looked_up_within_the_networks_budget(monkeypatch):
    looked = []
    monkeypatch.setattr(ratelimit, "_stored_digest", lambda tenant_id: looked.append(tenant_id))
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 1)
    monkeypatch.setattr(ratelimit, "LOOKUP_FACTOR", 3)
    for n in range(1, 9):
        tries([f"2001:db8:1:1::{n:x}"], VERIFY, {"X-Portal-Token": "junk", "X-Portal-Tenant": f"made-up-{n}",
                                                 "X-Portal-Client-IP": "198.51.100.1"})
    assert len(looked) == 3


def test_an_office_of_one_64_signs_in_at_the_default_limit(monkeypatch, dev_mail):
    """Twenty-five people of one office, each at their own address of its /64, in one minute: both steps."""
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 60)
    people = [make_user(None, "super_admin") for _ in range(25)]
    for n, person in enumerate(people, 1):
        browser = TestClient(app, client=(f"2001:db8:1:1::{n:x}", 50000))
        r = password_step(browser, person["email"], person["password"])
        assert r.status_code == 200, (n, r.text)
        done = browser.post("/api/v1/auth/login/code", json={"code": code_for(person["totp_secret"])},
                            headers=step_headers(r))
        assert done.status_code == 200, (n, done.text)
