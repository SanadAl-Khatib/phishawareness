"""The lookup service at a sign-in (Phase 7b, step 4 item 5: N201, N205, N207;
design calls N292 onward). The question goes out once the password is right
(Alert and Block); Block waits for it at the second step - before the person's
lock, whatever the code - and at /verify after the password; Alert never
waits. A sign-in that went on by the files alone leaves a callback: a late
answer that puts the network outside is put on record once, with its emails,
and clears the day trust it gave. A fake provider replaces the opener (the
outermost I/O); nothing is sent outside. The country data is the made-up
sample (2.1.2.0/24 France, 3.200.1.0/24 the US, 10.0.0.0/8 private)."""
from __future__ import annotations

import io
import json
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import app.db.base as base
from app import countries
from app.accounts import sessions, sign_in_watch
from app.accounts import trusted_countries as tc
from app.api import routes_auth, security, two_step
from app.config import settings
from app.countries import lookup, parse
from app.db import models as m
from app.mail import mailer
from app.main import app
from app.tests.accounts import LOGIN_CODE, code_for, make_user, password_step, sent_mail, step_headers

K = m.SignInEventKind
SAMPLE = Path(__file__).parent / "fixtures" / "delegated-sample.txt"
FR, US, OFFICE = "2.1.2.9", "3.200.1.7", "10.1.2.3"
FR_NET, US_NET = "2.1.2.0/24", "3.200.1.0/24"
NOW = datetime(2026, 11, 12, 10, 0, tzinfo=timezone.utc)
PARIS_MIDNIGHT = datetime(2026, 11, 12, 23, 0, tzinfo=timezone.utc)
TOKEN = "portal-service-token-0123456789abcdef"
FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:131.0) Gecko/20100101 Firefox/131.0"


class _Response:
    def __init__(self, body: bytes):
        self.stream, self.status = io.BytesIO(body), 200

    def read(self, n=-1):
        return self.stream.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _Provider:
    """The lookup service: `country` for every address asked (None: its own "no country" -
    lookup.NO_COUNTRY); each
    request recorded; `gate`, when set, holds a request until it is opened - `closed()` is told."""

    def __init__(self, closed=lambda: None):
        self.country, self.requests, self._gate, self._closed = "FR", [], None, closed

    @property
    def gate(self):
        return self._gate

    @gate.setter
    def gate(self, gate):
        self._gate = gate
        self._closed()

    def open(self, req, timeout=None):
        first = req.full_url.rsplit("/", 1)[1]
        self.requests.append(first)
        if self.gate is not None:
            self.gate.wait(10)
        fields = {"ip": first, "country": "x"}
        if self.country is not None:
            fields["country_code"] = self.country
        else:                                         # the provider's own "no country" (an anycast block)
            fields["anycast"] = True
        return _Response(json.dumps(fields).encode())


@pytest.fixture
def table(monkeypatch):
    monkeypatch.setattr(countries, "_table", None)
    countries.install(parse(SAMPLE.read_text(encoding="ascii").splitlines()))


@pytest.fixture
def clock(monkeypatch):
    now = [NOW]
    monkeypatch.setattr(sessions, "_now", lambda: now[0])
    return now


@pytest.fixture
def provider(monkeypatch):
    """The fake service. Block waits for its answer as long as it takes - 30 s at most, far past any answer of
    the fake's: the wait ends on the answer, so a loaded PC's slow worker changes nothing (Phase 9c, F-d; with
    the 0.5 s it was, a test that needs the answer in time failed there - FX61's flake). Once the gate is
    closed no answer comes in time: it is waited for half a second."""
    fake = _Provider(closed=lambda: monkeypatch.setattr(routes_auth, "LOOKUP_WAIT_S", 0.5))
    monkeypatch.setattr(lookup, "_OPENER", fake)
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP", "ipinfo")
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_KEY", "test-lookup-token")
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_DAILY_MAX", 10000)
    monkeypatch.setattr(routes_auth, "LOOKUP_WAIT_S", 30)
    lookup.clear()
    yield fake
    if fake.gate is not None:
        fake.gate.set()
    _settle()
    lookup.clear()


@pytest.fixture
def late(monkeypatch):
    """Each late answer, once security.late_answer (the one late answer of a sign-in and a running
    session) has dealt with it."""
    done, real = [], security.late_answer

    def spy(answer, **kw):
        try:
            real(answer, **kw)
        finally:
            done.append(answer)
    monkeypatch.setattr(security, "late_answer", spy)
    return done


@pytest.fixture
def org(fresh_db, dev_mail, table, clock, provider):
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Northwind", portal_service_token=TOKEN)
        s.add(tenant)
        s.commit()
        tid = tenant.id
    return {"tid": tid, "boss": make_user(tid, "org_admin", email="boss@northwind.test"),
            "boss2": make_user(tid, "org_admin", email="boss2@northwind.test"),
            "root": make_user(None, "super_admin", email="root@example.test"),
            "amy": {**make_user(tid, "operator", email="amy@northwind.test"), "tid": tid}}


def _settle(seconds=10):
    """Every question in flight has been answered and its callbacks run."""
    deadline = time.monotonic() + seconds
    while lookup._in_flight and time.monotonic() < deadline:
        time.sleep(0.01)
    for _ in range(lookup.WORKERS):                     # the callbacks run after the question leaves
        lookup._POOL.submit(time.sleep, 0).result(seconds)
    assert mailer.wait_until_sent()


def _until(test, seconds=10):
    deadline = time.monotonic() + seconds
    while not test():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.01)


def _set(tid, mode, second_source=True, countries_=("FR", "DE")):
    with base.SessionLocal() as s:
        s.merge(m.SignInCountries(tenant_id=tid, mode=m.CountryMode(mode), countries=list(countries_),
                                  time_zone="Europe/Paris", second_source=second_source))
        s.commit()


def _browser(ip):
    return TestClient(app, client=(ip, 50000), headers={"User-Agent": FIREFOX})


def _password(user, ip):
    browser = _browser(ip)
    first = password_step(browser, user["email"], user["password"])
    assert first.status_code == 200, first.text
    return browser, first


def _code(browser, first, user, code=None):
    return browser.post(LOGIN_CODE, json={"code": code or code_for(user["totp_secret"])},
                        headers=step_headers(first))


def _sign_in(user, ip):
    browser, first = _password(user, ip)
    return _code(browser, first, user)


def _verify(user, forwarded, code=None):
    headers = {"X-Portal-Token": TOKEN, "X-Portal-Tenant": user["tid"], "X-Portal-Client-IP": forwarded,
               "X-Portal-Client-UA": FIREFOX, "X-Portal-Client-Device": ""}
    form = {"username": user["email"], "password": user["password"],
            "code": code or code_for(user["totp_secret"])}
    return TestClient(app, client=("10.0.0.5", 50000)).post("/api/v1/auth/verify", data=form, headers=headers)


def _events(user):
    with base.SessionLocal() as s:
        return [(r.kind, r.detail) for r in s.query(m.SignInEvent).filter_by(user_id=user["id"])
                if r.kind in (K.outside_country, K.blocked_country)]


def _trusted(user):
    with base.SessionLocal() as s:
        return [d.trusted_until.astimezone(timezone.utc) if d.trusted_until else None
                for d in s.query(m.Device).filter_by(user_id=user["id"])]


def _waits(monkeypatch):
    """Each lookup.wait(network, seconds) asked, and an event set as each begins."""
    calls, begun, real = [], threading.Event(), lookup.wait

    def spy(network, seconds, **kw):
        calls.append((network, seconds))
        begun.set()
        return real(network, seconds, **kw)
    monkeypatch.setattr(lookup, "wait", spy)
    return calls, begun


# --- the question at the password step ------------------------------------------------------------
@pytest.mark.parametrize("mode", ["alert", "block"])
def test_the_question_goes_out_once_the_password_is_right(org, provider, mode):
    _set(org["tid"], mode)
    _password(org["amy"], FR)
    _settle()
    assert provider.requests == ["2.1.2.0"]                   # the network's first address, nothing else
    assert lookup.remembered(FR_NET) == "FR"


def test_a_wrong_password_sends_nothing(org, provider):
    _set(org["tid"], "block")
    r = password_step(_browser(FR), org["amy"]["email"], "not-the-password-0123")
    assert r.status_code == 401
    _settle()
    assert provider.requests == []


@pytest.mark.parametrize("ip, mode, second_source", [
    (FR, "block", False),           # the organisation did not tick it
    (US, "alert", True),            # the files put it outside already: never sent (Block: S5 below)
    (US, "block", False),           # ... nor without the tick
    (OFFICE, "block", True),        # a private network
    (FR, "off", True),              # Off
])
def test_nothing_is_sent_unless_it_is_to_be_asked(org, provider, ip, mode, second_source):
    _set(org["tid"], mode, second_source, () if mode == "off" else ("FR", "DE"))
    _sign_in(org["amy"], ip)
    _settle()
    assert provider.requests == []


def test_nothing_is_sent_without_a_service_on_this_server(org, provider, monkeypatch):
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_KEY", "")
    calls, _ = _waits(monkeypatch)
    _set(org["tid"], "block")
    assert _sign_in(org["amy"], FR).status_code == 200
    _settle()
    assert provider.requests == [] and calls == []          # nobody waits for a service there is not


# --- Block: the answer in time decides with both sources (N205) ------------------------------------
def test_block_with_the_services_outside_answer_in_time_refuses(org, provider):
    _set(org["tid"], "block")
    provider.country = "US"
    done = _sign_in(org["amy"], FR)
    assert (done.status_code, done.json()["code"]) == (403, "needs_approval")
    assert _events(org["amy"]) == [(K.blocked_country, {"country": "FR", "second": "US", "outside": ["US"],
                                                        "admins": True})]
    _settle()
    body = sent_mail("amy@northwind.test")[0]["body"]
    assert "From: registered in France (FR); the lookup service places it in United States (US)\n" in body
    assert provider.requests == ["2.1.2.0"]                   # asked once, at the password step


def test_block_with_the_services_answer_inside_lets_it_in_and_trusts_the_day(org, provider, late):
    _set(org["tid"], "block")
    browser, first = _password(org["amy"], FR)
    _settle()                                                 # the answer is in before the code
    assert _code(browser, first, org["amy"]).status_code == 200
    _settle()
    assert _events(org["amy"]) == [] and _trusted(org["amy"]) == [PARIS_MIDNIGHT]
    assert late == []                                         # answered: no late question


def test_the_services_no_country_leaves_it_to_the_files(org, provider):
    _set(org["tid"], "block")
    provider.country = None
    assert _sign_in(org["amy"], FR).status_code == 200
    assert _events(org["amy"]) == [] and _trusted(org["amy"]) == [PARIS_MIDNIGHT]


def test_a_remembered_answer_is_used_without_a_new_question_or_a_wait(org, provider, monkeypatch):
    _set(org["tid"], "block")
    _sign_in(org["amy"], FR)
    _settle()
    provider.country = "US"                                   # it would say otherwise now
    calls, _ = _waits(monkeypatch)
    assert _sign_in(org["amy"], FR).status_code == 200
    _settle()
    assert provider.requests == ["2.1.2.0"] and calls == []


def test_the_network_that_types_the_code_is_waited_for(org, provider, monkeypatch):
    _set(org["tid"], "block")
    calls, _ = _waits(monkeypatch)
    provider.gate = threading.Event()
    first = password_step(_browser("5.1.4.20"), org["amy"]["email"], org["amy"]["password"])   # Germany
    _code(_browser(FR), first, org["amy"])
    assert calls == [(FR_NET, routes_auth.LOOKUP_WAIT_S)]


def test_block_waits_at_the_set_up_too(org, provider, monkeypatch):
    _set(org["tid"], "block")
    calls, _ = _waits(monkeypatch)
    new = make_user(org["tid"], "operator", email="new@northwind.test", two_step=False)
    provider.gate = threading.Event()
    browser, first = _password(new, FR)
    begun = browser.post("/api/v1/auth/totp/start", headers=step_headers(first))
    code = code_for(begun.json()["secret"].replace(" ", ""))
    done = browser.post("/api/v1/auth/totp/confirm", json={"code": code}, headers=step_headers(first))
    assert done.status_code == 200
    assert calls == [(FR_NET, routes_auth.LOOKUP_WAIT_S)]


def test_block_waits_before_the_lock_whatever_the_code(org, provider, monkeypatch):
    _set(org["tid"], "block")
    calls, _ = _waits(monkeypatch)
    provider.gate = threading.Event()                         # no answer yet
    browser, first = _password(org["amy"], FR)
    assert _code(browser, first, org["amy"], "000000").status_code == 401
    assert calls == [(FR_NET, routes_auth.LOOKUP_WAIT_S)]      # the wrong code waited the same


def test_without_an_answer_in_time_block_goes_on_by_the_files(org, provider, monkeypatch, late):
    _set(org["tid"], "block")
    calls, _ = _waits(monkeypatch)
    provider.gate = threading.Event()
    started = time.monotonic()
    assert _sign_in(org["amy"], FR).status_code == 200
    assert time.monotonic() - started >= routes_auth.LOOKUP_WAIT_S
    assert calls == [(FR_NET, routes_auth.LOOKUP_WAIT_S)]
    assert _events(org["amy"]) == [] and _trusted(org["amy"]) == [PARIS_MIDNIGHT]


# --- the early review's S5 (N325): under Block with the tick, the code step's wait tells nothing ---------
@pytest.mark.parametrize("ip, net, first", [(FR, FR_NET, "2.1.2.0"), (US, US_NET, "3.200.1.0")])
def test_block_with_the_tick_waits_the_same_whatever_the_files_say(org, provider, monkeypatch, ip, net,
                                                                  first):
    """A wrong code right after the password: the answer took the provider's
    round trip only when the files put the network inside - a map of the
    trusted countries for whoever holds the password. Now the question goes
    out and is waited for from inside and from outside alike."""
    _set(org["tid"], "block")
    calls, _ = _waits(monkeypatch)
    provider.gate = threading.Event()                         # no answer yet
    browser, first_step = _password(org["amy"], ip)
    started = time.monotonic()
    assert _code(browser, first_step, org["amy"], "000000").status_code == 401
    assert time.monotonic() - started >= routes_auth.LOOKUP_WAIT_S
    assert calls == [(net, routes_auth.LOOKUP_WAIT_S)]
    provider.gate.set()
    _settle()                                                 # a loaded PC's worker asks later than the wait
    assert provider.requests == [first]


def test_an_answer_about_a_network_the_files_put_outside_never_lets_it_in(org, provider):
    _set(org["tid"], "block")
    provider.country = "FR"                                   # the service would say: trusted
    done = _sign_in(org["amy"], US)
    assert (done.status_code, done.json()["code"]) == (403, "needs_approval")
    assert _events(org["amy"]) == [(K.blocked_country, {"country": "US", "second": "FR", "outside": ["US"],
                                                        "admins": True})]
    assert provider.requests == ["3.200.1.0"]


def test_verify_with_block_and_the_tick_waits_for_a_network_outside_too(org, provider, monkeypatch):
    _set(org["tid"], "block")
    calls, _ = _waits(monkeypatch)
    provider.gate = threading.Event()
    started = time.monotonic()
    done = _verify(org["amy"], US)
    assert (done.status_code, done.json()["code"]) == (403, "needs_approval")
    assert time.monotonic() - started >= routes_auth.LOOKUP_WAIT_S
    assert calls == [(US_NET, routes_auth.LOOKUP_WAIT_S)]


def test_without_a_service_nothing_waits_for_a_network_outside_either(org, provider, monkeypatch):
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_KEY", "")
    calls, _ = _waits(monkeypatch)
    _set(org["tid"], "block")
    assert _sign_in(org["amy"], US).status_code == 403
    assert calls == [] and provider.requests == []


@pytest.mark.parametrize("mode", ["alert", "block"])
def test_without_the_tick_a_network_outside_is_never_waited_for(org, provider, monkeypatch, mode):
    _set(org["tid"], mode, second_source=False)
    calls, _ = _waits(monkeypatch)
    _sign_in(org["amy"], US)
    _settle()
    assert calls == [] and provider.requests == []


# --- the early review's S4 (b): one account's questions a day (N328) --------------------------------------
def test_a_sign_ins_questions_count_on_the_persons_account(org, provider, monkeypatch):
    monkeypatch.setattr(lookup, "ACCOUNT_DAILY_MAX", 1)
    _set(org["tid"], "block")
    assert _sign_in(org["amy"], FR).status_code == 200
    assert _sign_in(org["amy"], "2.1.3.9").status_code == 200            # France too: the files decide
    assert _sign_in(org["boss"], "2.1.4.9").status_code == 200           # another account still asks
    _settle()
    assert provider.requests == ["2.1.2.0", "2.1.4.0"]


def test_with_the_accounts_questions_used_a_sign_in_asks_nothing_early_waiting_or_late(org, provider,
                                                                                         monkeypatch):
    monkeypatch.setattr(lookup, "ACCOUNT_DAILY_MAX", 0)
    for mode in ("alert", "block"):
        _set(org["tid"], mode)
        assert _sign_in(org["amy"], FR).status_code == 200                # the files decide
    _settle()
    assert provider.requests == []


def test_alert_never_waits(org, provider, monkeypatch):
    _set(org["tid"], "alert")
    calls, _ = _waits(monkeypatch)
    provider.gate = threading.Event()
    assert _sign_in(org["amy"], FR).status_code == 200
    assert calls == []


def test_another_writer_gets_through_while_a_sign_in_waits(org, provider, monkeypatch):
    _set(org["tid"], "block")
    _, begun = _waits(monkeypatch)
    provider.gate = threading.Event()
    browser, first = _password(org["amy"], FR)
    answers = []
    signing_in = threading.Thread(
        target=lambda: answers.append(_code(browser, first, org["amy"]).status_code))
    signing_in.start()
    assert begun.wait(5)
    with base.engine.connect() as other:                     # another writer, who gives up after 0.2 s
        if other.dialect.name == "sqlite":
            other.exec_driver_sql("PRAGMA busy_timeout = 200")
        other.execute(text("UPDATE tenants SET name = 'Northwind Ltd' WHERE id = :t"), {"t": org["tid"]})
        other.commit()
    signing_in.join(10)
    assert answers == [200]


# --- the late answer (N207) -----------------------------------------------------------------------
def test_a_late_outside_answer_under_block_is_put_on_record_and_clears_the_day_trust(org, provider, late):
    _set(org["tid"], "block")
    provider.gate = threading.Event()
    assert _sign_in(org["amy"], FR).status_code == 200
    assert _trusted(org["amy"]) == [PARIS_MIDNIGHT]
    provider.country = "US"
    provider.gate.set()
    _until(lambda: late)
    _settle()
    assert late == ["US"]
    assert _events(org["amy"]) == [(K.blocked_country, {"country": "FR", "second": "US", "outside": ["US"],
                                                        "running": True, "late": True, "admins": True})]
    assert _trusted(org["amy"]) == [None]
    assert [x["subject"] for x in sent_mail("amy@northwind.test")] == [
        "PhishAwareness security notice: " + sign_in_watch.RUNNING_BLOCKED]    # N304
    with base.SessionLocal() as s:
        event = s.query(m.SignInEvent).filter_by(kind=K.blocked_country).one()
        assert (event.ip_prefix, event.ua_family) == (FR_NET, "Firefox on Windows")
        assert s.get(m.AuthSession, event.session_id).stage == m.SessionStage.active
        assert tc.outside_now(s, org["tid"], FR_NET) is True      # step 5 refuses its next request


def test_a_late_outside_answer_under_alert_is_put_on_record(org, provider, late):
    _set(org["tid"], "alert")
    provider.gate = threading.Event()
    assert _sign_in(org["amy"], FR).status_code == 200
    provider.country = "US"
    provider.gate.set()
    _until(lambda: late)
    _settle()
    assert [k for k, _ in _events(org["amy"])] == [K.outside_country]
    assert "running" not in _events(org["amy"])[0][1]                   # the sign-in's words (N304)
    assert [x["subject"] for x in sent_mail("amy@northwind.test")] == [
        "PhishAwareness security notice: " + sign_in_watch.OUTSIDE]
    assert _trusted(org["amy"]) == [None]
    assert len(sent_mail("boss@northwind.test")) == 1


@pytest.mark.parametrize("country", ["FR", "DE", None])
def test_a_late_answer_that_agrees_changes_nothing(org, provider, late, country):
    _set(org["tid"], "alert")
    provider.gate = threading.Event()
    _sign_in(org["amy"], FR)
    provider.country = country
    provider.gate.set()
    _until(lambda: late)
    _settle()
    assert _events(org["amy"]) == [] and _trusted(org["amy"]) == [PARIS_MIDNIGHT]


@pytest.mark.parametrize("meanwhile", [{"mode": "alert", "second_source": False},
                                       {"mode": "off", "second_source": True, "countries_": ()}])
def test_a_late_answer_after_the_tick_or_the_setting_was_taken_off_changes_nothing(org, provider, late,
                                                                                    meanwhile):
    _set(org["tid"], "alert")
    provider.gate = threading.Event()
    _sign_in(org["amy"], FR)
    _set(org["tid"], **meanwhile)
    provider.country = "US"
    provider.gate.set()
    _until(lambda: late)
    _settle()
    assert _events(org["amy"]) == [] and _trusted(org["amy"]) == [PARIS_MIDNIGHT]


def test_a_late_answer_for_an_account_disabled_meanwhile_changes_nothing(org, provider, late):
    _set(org["tid"], "alert")
    provider.gate = threading.Event()
    _sign_in(org["amy"], FR)
    with base.SessionLocal() as s:
        s.get(m.User, org["amy"]["id"]).status = m.UserStatus.disabled
        s.commit()
    provider.country = "US"
    provider.gate.set()
    _until(lambda: late)
    _settle()
    assert _events(org["amy"]) == [] and sent_mail() == []


def test_a_set_up_leaves_a_late_question_too(org, provider, late):
    _set(org["tid"], "alert")
    new = make_user(org["tid"], "operator", email="new@northwind.test", two_step=False)
    provider.gate = threading.Event()
    browser, first = _password(new, FR)
    begun = browser.post("/api/v1/auth/totp/start", headers=step_headers(first))
    code = code_for(begun.json()["secret"].replace(" ", ""))
    assert browser.post("/api/v1/auth/totp/confirm", json={"code": code},
                        headers=step_headers(first)).status_code == 200
    provider.country = "US"
    provider.gate.set()
    _until(lambda: late)
    _settle()
    assert [k for k, _ in _events(new)] == [K.outside_country]


def test_a_late_answer_under_block_with_an_allowance_is_quiet(org, provider, late):
    _set(org["tid"], "block")
    with base.SessionLocal() as s:
        s.add(m.SignInAllowance(user_id=org["amy"]["id"], scope=m.AllowanceScope.any,
                                until=NOW + timedelta(days=1), granted_by="boss@northwind.test",
                                created_at=NOW))
        s.commit()
    provider.gate = threading.Event()
    _sign_in(org["amy"], FR)
    provider.country = "US"
    provider.gate.set()
    _until(lambda: late)
    _settle()
    assert _events(org["amy"]) == [(K.outside_country, {"country": "FR", "second": "US", "outside": ["US"],
                                                        "running": True, "late": True, "allowed": True})]
    assert sent_mail("amy@northwind.test") == []


def test_a_day_trust_given_since_stays(org, provider, late, clock):
    _set(org["tid"], "alert")
    provider.gate = threading.Event()
    _sign_in(org["amy"], FR)
    with base.SessionLocal() as s:                            # trusted again since, until another day
        device = s.query(m.Device).filter_by(user_id=org["amy"]["id"]).one()
        device.trusted_until = PARIS_MIDNIGHT + timedelta(days=1)
        s.commit()
    provider.country = "US"
    provider.gate.set()
    _until(lambda: late)
    _settle()
    assert _trusted(org["amy"]) == [PARIS_MIDNIGHT + timedelta(days=1)]


def late_answer_and_a_request_at_once(user_id: str) -> tuple[list, int]:
    """The late answer (security.late_answer for a sign-in, "US" for France's network) and a request
    of the same session (step 5's writer call) at the same moment: (what each said, the events
    written). The person's organisation must be on Block with the tick, France trusted, and the
    country data in."""
    with base.SessionLocal() as s:
        _, row = sessions.issue(s, user_id, m.SessionApp.console, ip=FR, ua=FIREFOX)
        s.commit()
        sid = row.id
    start, done = threading.Barrier(2), []

    def the_callback():
        start.wait()
        security.late_answer("US", user_id=user_id, app=m.SessionApp.console, session_id=sid,
                             judged=FR_NET, network=FR_NET, family="Firefox on Windows", device=None,
                             trusted=None, sign_in=True)
        done.append("callback")

    def a_request():
        where = tc.standing.stand(True, ("FR", "DE"), FR_NET, second_source=True, available=True, answer="US")
        start.wait()
        with base.SessionLocal() as s:
            notices = sign_in_watch.outside_country(
                s, s.get(m.User, user_id), app=m.SessionApp.console, session_id=sid,
                family="Firefox on Windows", network=FR_NET,
                outside=sign_in_watch.Outside(where, ("FR", "DE"), "block"))
            s.commit()
        done.append(len(notices))

    threads = [threading.Thread(target=f) for f in (the_callback, a_request)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    with base.SessionLocal() as s:
        written = s.query(m.SignInEvent).filter(
            m.SignInEvent.session_id == sid,
            m.SignInEvent.kind.in_((K.outside_country, K.blocked_country))).count()
    assert mailer.wait_until_sent()
    return sorted(map(str, done)), written


def test_the_late_answer_and_a_request_write_one_event(org, provider):
    _set(org["tid"], "block")
    said, written = late_answer_and_a_request_at_once(org["amy"]["id"])
    assert said in (["0", "callback"], ["3", "callback"])
    assert written == 1


# --- outside_now: what step 5 asks of a running session ------------------------------------------
def test_outside_now_reads_the_files_and_the_remembered_answer(org, provider):
    with base.SessionLocal() as s:
        assert tc.outside_now(s, org["tid"], FR_NET) is False          # Off
    _set(org["tid"], "block")
    with base.SessionLocal() as s:
        assert tc.outside_now(s, org["tid"], "3.200.1.0/24") is True   # the files
        assert tc.outside_now(s, org["tid"], FR_NET) is False          # no answer yet: nothing sent
    assert provider.requests == []
    provider.country = "US"
    lookup.wait(FR, 30)                                       # it ends on the answer
    with base.SessionLocal() as s:
        assert tc.outside_now(s, org["tid"], FR_NET) is True           # the remembered answer
    _set(org["tid"], "block", second_source=False)
    with base.SessionLocal() as s:
        assert tc.outside_now(s, org["tid"], FR_NET) is False          # not ticked: the files alone
        assert tc.outside_now(s, None, "3.200.1.0/24") is False        # no organisation


# --- /verify ------------------------------------------------------------------------------------------
def test_verify_with_block_waits_after_the_password_and_judges_with_both(org, provider, monkeypatch):
    _set(org["tid"], "block")
    calls, _ = _waits(monkeypatch)
    provider.country = "US"
    r = _verify(org["amy"], FR)
    assert (r.status_code, r.json()["code"]) == (403, "needs_approval")
    assert calls == [(FR_NET, routes_auth.LOOKUP_WAIT_S)]
    assert _events(org["amy"])[0][1]["second"] == "US"


def test_verify_waits_the_same_for_a_wrong_code_and_not_for_a_wrong_password(org, provider, monkeypatch):
    _set(org["tid"], "block")
    calls, _ = _waits(monkeypatch)
    provider.gate = threading.Event()
    assert _verify(org["amy"], FR, code="000000").status_code == 401
    assert calls == [(FR_NET, routes_auth.LOOKUP_WAIT_S)]
    wrong = {**org["amy"], "password": "not-the-password-0123"}
    assert _verify(wrong, FR).status_code == 401
    assert calls == [(FR_NET, routes_auth.LOOKUP_WAIT_S)]


def test_another_writer_gets_through_while_verify_waits(org, provider, monkeypatch):
    _set(org["tid"], "block")
    _, begun = _waits(monkeypatch)
    provider.gate = threading.Event()
    answers = []
    signing_in = threading.Thread(target=lambda: answers.append(_verify(org["amy"], FR).status_code))
    signing_in.start()
    assert begun.wait(5)
    with base.engine.connect() as other:
        if other.dialect.name == "sqlite":
            other.exec_driver_sql("PRAGMA busy_timeout = 200")
        other.execute(text("UPDATE tenants SET name = 'Northwind Ltd' WHERE id = :t"), {"t": org["tid"]})
        other.commit()
    signing_in.join(10)
    assert answers == [200]


def test_verify_leaves_a_late_question_too(org, provider, late):
    _set(org["tid"], "alert")
    provider.gate = threading.Event()
    assert _verify(org["amy"], FR).status_code == 200
    provider.country = "US"
    provider.gate.set()
    _until(lambda: late)
    _settle()
    assert [(k, d["second"]) for k, d in _events(org["amy"])] == [(K.outside_country, "US")]


# --- FX26 (the database review's D3, N444): the wait holds no database connection ------------------------
def a_connection(then=None) -> bool:
    """Another user of the database - the lookup's own worker, another request - gets one of the pool's
    connections now (one_connection_pool: its only one; it gives up after 2 s); `then(session)` runs with
    it, committed."""
    from sqlalchemy.exc import TimeoutError as NoConnection
    try:
        with base.SessionLocal() as other:
            other.execute(text("SELECT 1"))
            if then is not None:
                then(other)
            other.commit()
    except NoConnection:
        return False
    return True


def _others_while_waiting(monkeypatch, then=None) -> list:
    """lookup.wait with no answer in time - while it waits, another user of the database (a_connection);
    nothing is asked in the background (each lookup.ask is taken as sent)."""
    had = []

    def wait(network, seconds, **kw):
        had.append(a_connection(then))
    monkeypatch.setattr(lookup, "wait", wait)
    monkeypatch.setattr(lookup, "ask", lambda network, then=None, *, account=None, counted=False: True)
    return had


@pytest.mark.parametrize("step", ["code", "set_up", "verify"])
def test_while_block_waits_its_connection_is_free_for_others(org, provider, monkeypatch, one_connection_pool,
                                                            step):
    """FX26 (the database review's D3, N444): Block's wait for the lookup holds
    no database connection - a pool of ONE: while the sign-in waits, another
    user of the database gets it; the sign-in goes on by the files after."""
    _set(org["tid"], "block")
    had = _others_while_waiting(monkeypatch)
    if step == "code":
        done = _sign_in(org["amy"], FR)
    elif step == "verify":
        done = _verify(org["amy"], FR)
    else:
        new = make_user(org["tid"], "operator", email="new@northwind.test", two_step=False)
        browser, first = _password(new, FR)
        begun = browser.post("/api/v1/auth/totp/start", headers=step_headers(first))
        code = code_for(begun.json()["secret"].replace(" ", ""))
        done = browser.post("/api/v1/auth/totp/confirm", json={"code": code}, headers=step_headers(first))
    assert done.status_code == 200, done.text
    assert had == [True]


def test_a_password_changed_while_verify_waits_refuses_it(org, provider, monkeypatch):
    """The wait gives the connection back (FX26), and /verify still compares
    the password it checked - not one read again after the wait: a change
    written while it waited refuses the sign-in as a wrong password (review
    FX1; what was read is kept)."""
    _set(org["tid"], "block")
    had = _others_while_waiting(monkeypatch, then=lambda other: other.execute(
        text("UPDATE users SET password_hash = 'changed meanwhile' WHERE id = :u"), {"u": org["amy"]["id"]}))
    done = _verify(org["amy"], FR)
    assert had == [True]
    assert (done.status_code, done.json()["detail"]) == (401, routes_auth.VERIFY_REFUSED)


def test_a_request_with_changes_pending_cannot_give_its_connection_back(fresh_db):
    with base.SessionLocal() as db:
        db.add(m.Tenant(name="Pending Ltd"))
        with pytest.raises(RuntimeError, match="changes pending"):
            base.give_back(db)



# --- FX23 (the late reviews' Q2, N441): the late answer on a busy database --------------------------------
def _busy(monkeypatch, tries):
    """From now the database is busy for the first `tries` takes of a person's lock - the late answer's
    first write, nothing else takes it here: refused as SQLite refuses a write lock it waited for in vain.
    Returns (the takes, the lock waits each try set, the pauses between tries - recorded, not slept)."""
    from sqlalchemy.exc import OperationalError
    taken, waits, pauses = [], [], []
    real_lock, real_wait = sessions.lock_person, base.short_lock_wait

    def lock(db, user_id):
        taken.append(user_id)
        if len(taken) <= tries:
            raise OperationalError("UPDATE users", {}, Exception("database is locked"))
        return real_lock(db, user_id)

    def wait(conn, ms):
        waits.append(ms)
        return real_wait(conn, ms)
    monkeypatch.setattr(sessions, "lock_person", lock)
    monkeypatch.setattr(base, "short_lock_wait", wait)
    monkeypatch.setattr(security, "sleep", pauses.append, raising=False)
    return taken, waits, pauses


@pytest.mark.parametrize("mode, kind", [("alert", K.outside_country), ("block", K.blocked_country)])
def test_a_late_answer_that_meets_a_busy_database_is_tried_again(org, provider, late, monkeypatch, mode,
                                                                 kind):
    """FX23 (the late python review's Q2, the silent-failure review's Q2; N441):
    the late answer's transaction is tried again on a busy database - under
    Alert it is the only writer of the event and its emails when no request
    follows (N207); each try waits a short time for the write lock."""
    _set(org["tid"], mode)
    provider.gate = threading.Event()
    assert _sign_in(org["amy"], FR).status_code == 200
    taken, waits, pauses = _busy(monkeypatch, 1)                      # its first try finds it busy
    provider.country = "US"
    provider.gate.set()
    _until(lambda: late)
    _settle()
    assert [k for k, _ in _events(org["amy"])] == [kind]              # put on record by the second try
    assert len(sent_mail("amy@northwind.test")) == 1 and len(sent_mail("boss@northwind.test")) == 1
    assert _trusted(org["amy"]) == [None]                             # the day trust it gave is cleared
    assert len(taken) == 2 and pauses == [security.LATE_PAUSE_S]
    assert waits == [two_step.SIGN_IN_WAIT_MS] * 2


def test_a_late_answer_the_database_stays_busy_for_is_said_with_its_session(org, provider, late, monkeypatch):
    _set(org["tid"], "alert")
    provider.gate = threading.Event()
    assert _sign_in(org["amy"], FR).status_code == 200
    taken, _, pauses = _busy(monkeypatch, 100)                        # busy at every try
    said = []
    monkeypatch.setattr(security.log, "error", lambda msg, *a, **kw: said.append(msg % a))
    provider.country = "US"
    provider.gate.set()
    _until(lambda: late)
    _settle()
    with base.SessionLocal() as s:
        sid = s.query(m.AuthSession).filter_by(user_id=org["amy"]["id"], stage=m.SessionStage.active).one().id
    lines = [x for x in said if "late answer" in x]
    assert len(lines) == 1, said
    assert lines[0] == (f"session {sid}: the lookup's late answer could not be put on record - the database "
                        "was still busy after 3 tries (OperationalError); nobody was told of it, and a day "
                        "trust given with the question stays")
    assert len(taken) == 3 and len(pauses) == 2
    assert _events(org["amy"]) == [] and sent_mail("amy@northwind.test") == []
