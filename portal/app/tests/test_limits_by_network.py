"""A budget is counted by network over IPv6 (the final security review, po-auth-2 = be-auth-3; design call
N3762) - the portal's half.

Whoever has one IPv6 address has its whole /64. The limit counted each address on its own, so a caller who
took a new one for every try had no limit - on an employee's password, and on the sign-up requests, which
filled the queue (200) and so dropped other people's "Forgot password?" though each was answered 202. An IPv6
caller now pays as its /64, and all of a /48 together have ten times that; an IPv4 address pays as before.
"""
import threading

import pytest
from fastapi.testclient import TestClient

from app import middleware
from app.accounts import signup
from app.config import settings
from app.main import app
from app.tests.accounts import code_for, make_employee, password_step, secret_of, step_headers

LOGIN, FORGOT = "/api/portal/auth/login", "/api/portal/auth/forgot"
CODE = "/api/portal/auth/login/code"
NOBODY = {"email": "nobody@acme.test", "password": "Not-The-Password-42"}


@pytest.fixture(autouse=True)
def _fresh():
    middleware._reset()
    yield
    middleware._reset()


def tries(hosts, path=LOGIN, body=None):
    """What each of `hosts`, one after the other, is answered."""
    return [TestClient(app, client=(host, 50000)).post(path, json=body or NOBODY).status_code
            for host in hosts]


def test_one_64_has_one_budget_however_many_addresses_it_uses(client, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 5)
    assert tries(f"2001:db8:1:1::{n:x}" for n in range(1, 8)) == [401] * 5 + [429] * 2
    assert tries(["2001:db8:1:1:ffff::1"], "/api/portal/admin/auth/login",
                 {"email": "x@y.z", "password": "n", "code": "123456"}) == [429]


def test_another_64_is_not_held_back_by_it(client, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 2)
    assert tries(["2001:db8:1:1::1"] * 3) == [401, 401, 429]
    assert tries(["2001:db8:1:2::1", "2001:db8:2:1::1"]) == [401, 401]


def test_a_whole_48_has_ten_times_that(client, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 1)
    assert middleware.WIDE_FACTOR == 10
    assert tries(f"2001:db8:1:{n:x}::1" for n in range(1, 13)) == [401] * 10 + [429] * 2
    assert tries(["2001:db8:2:1::1"]) == [401]


def test_a_refused_try_uses_up_nothing_of_the_wider_network(client, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 1)
    assert tries(["2001:db8:1:1::1"] * 30) == [401] + [429] * 29
    assert tries(f"2001:db8:1:{n:x}::1" for n in range(2, 11)) == [401] * 9


def test_a_try_the_wider_network_refuses_uses_up_nothing_of_its_own(client, monkeypatch):
    """The /48 is full: a /64 that tried meanwhile, in vain, still has its whole budget once there is room."""
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 1)
    now = [1_000.0]
    monkeypatch.setattr(middleware.time, "time", lambda: now[0])
    assert tries(f"2001:db8:1:{n:x}::1" for n in range(1, 11)) == [401] * 10
    now[0] += 30
    assert tries(["2001:db8:1:ff::1"]) == [429]
    now[0] += 31                                          # the first ten are a minute old; that one is not
    assert tries(["2001:db8:1:ff::1"]) == [401]


def test_an_ipv4_address_pays_as_before(client, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 2)
    assert tries(["192.0.2.1"] * 3) == [401, 401, 429]
    assert tries(["192.0.2.2", "192.0.2.3", "192.0.2.4"]) == [401] * 3
    assert tries(["::ffff:192.0.2.1", "::ffff:192.0.2.5"]) == [429, 401]


@pytest.mark.parametrize("host", ["unknown", "testclient", ""])
def test_a_caller_that_is_no_address_is_counted_as_it_is(host):
    assert middleware.address_budgets("login", host, 7) == [(("login", host), 7)]


def test_without_a_session_a_heartbeat_pays_for_its_network(client, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 2)
    assert tries([f"2001:db8:1:1::{n:x}" for n in range(1, 4)], "/api/portal/assignments/a/heartbeat",
                 {"seconds": 0}) == [401, 401, 429]


def test_the_second_step_is_still_the_persons(client, fake_pa, monkeypatch):
    """The office's budget is spent by its password steps; the codes already asked for are not refused."""
    make_employee(fake_pa, "ann@acme.test")
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 2)
    ann = TestClient(app, client=("2001:db8:1:1::a", 50000))
    r = password_step(ann, "ann@acme.test")
    assert tries(["2001:db8:1:1::b", "2001:db8:1:1::c"]) == [401, 429]
    done = ann.post(CODE, json={"code": code_for(secret_of("ann@acme.test"))}, headers=step_headers(r))
    assert done.status_code == 200, done.text


def test_a_flood_from_one_64_does_not_fill_the_sign_up_queue(client, monkeypatch, caplog):
    """The worker is busy (PhishAwareness is slow): a flood from one /64, then ten people elsewhere who
    forgot their password - every one of them is in the queue."""
    asked, go_on = [], threading.Event()

    def slow(email):
        go_on.wait(30)
        asked.append(email)
    monkeypatch.setattr(signup, "_handle", slow)
    monkeypatch.setattr(signup, "_handle_forgot", slow)
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 60)
    try:
        flood = tries((f"2001:db8:1:1::{n:x}" for n in range(1, 251)), "/api/portal/auth/register",
                      {"email": "flood@acme.test"})
        people = [f"person{n}@acme.test" for n in range(10)]
        for n, person in enumerate(people):
            assert tries([f"198.51.100.{n + 1}"], FORGOT, {"email": person}) == [202]
    finally:
        go_on.set()
        assert signup.wait_until_done(30)
    assert flood == [202] * 60 + [429] * 190
    assert set(people) <= set(asked) and "was dropped" not in caplog.text
