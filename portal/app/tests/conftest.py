"""
Portal test harness: in-memory DB, a fake PhishAwareness client (so the whole
escalation flow is testable without a live PA), and helpers to drive a module
through its non-skippable dwell + exam.
"""
import os
from datetime import datetime, timedelta, timezone

# A developer's portal/.env (generated keys, a real database) never reaches
# a test - nor any subprocess a test starts (test_env_file.py).
os.environ["PORTAL_USE_DOTENV"] = "0"
os.environ["PORTAL_DATABASE_URL"] = "sqlite://"
# a 32+ character key (it keys the stored session-token hashes and the CSRF
# values), as outside development is required - the development default is shorter
os.environ.setdefault("PORTAL_SECRET_KEY", "test-only-portal-jwt-key-0123456789abcdef")
# tests never call Have I Been Pwned; the tests of that check fake its opener
os.environ["PORTAL_PASSWORD_BREACH_CHECK"] = "local"
# nor does the automatic sync (on by default): tests call run_auto_sync or rem.sync_all
os.environ["PORTAL_AUTO_SYNC_SECONDS"] = "0"
# the upkeep job's thread never runs on its own in a test: tests call run_once
os.environ["PORTAL_UPKEEP"] = "0"
# nor the registries' file (Phase 7b): test_country_refresh.py fakes its server;
# the country data lives in a folder of the run's own, empty at the start
os.environ["PORTAL_COUNTRY_DOWNLOAD"] = "0"
os.environ["PORTAL_COUNTRY_DATA_DIR"] = __import__("tempfile").mkdtemp(prefix="portal-country-data-")
# nor a country lookup service (N202): off; test_country_lookup.py fakes its opener
os.environ["PORTAL_COUNTRY_LOOKUP"] = ""
os.environ["PORTAL_COUNTRY_LOOKUP_KEY"] = ""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

import app.db as dbm

dbm.engine = create_engine(
    "sqlite://", connect_args={"check_same_thread": False},
    poolclass=StaticPool, future=True)
dbm.SessionLocal.configure(bind=dbm.engine)

from app import models as m  # noqa: E402
from app import pa_client as pa  # noqa: E402
from app.db import Base  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import ensure_seed  # noqa: E402


def _band(h: float) -> str:
    return ("Low" if h < 25 else "Moderate" if h < 50
            else "High" if h < 75 else "Critical")


def _never_more_engaged(record: dict) -> None:
    """Refuse a record with more campaigns engaged with than scored: since PhishAwareness's F2 fix (N2926)
    both are counted at the same recompute, the engaged among the scored, so it never serves one - a test
    that sets it models nothing real (the review's P6 = M6). Only whole counts are compared: a test of what
    the portal makes of no count (a text, a fraction, a yes) sets those on purpose."""
    scored, engaged = record.get("campaigns_scored"), record.get("campaigns_engaged")
    if type(scored) is int and type(engaged) is int and engaged > scored:
        raise AssertionError(f"PhishAwareness never serves {engaged} campaigns engaged with of {scored} "
                             "scored: both are counted at the same recompute, the engaged among the scored "
                             "(F2, N2926)")


class FakePA:
    """In-memory stand-in for the PhishAwareness /portal API - and for its
    portal admin sign-in (/auth/verify, /auth/portal-session[/logout])."""
    def __init__(self):
        self.emps: dict[str, dict] = {}
        # the backend's portal admin sessions: token -> what a re-check answers
        self.sessions: dict[str, dict] = {}
        self.ended: dict[str, tuple] = {}         # token -> (code, where)
        self.roles: dict[str, str] = {}           # email -> role (default org_admin)
        self.tenants: dict[str, str | None] = {}  # email -> tenant (default T1)
        self.reachable = True
        self.verified, self.checks, self.logouts, self.forwarded = [], [], [], []
        self.login_bases, self.told = [], []         # where it was asked / (base, token) told
        self.codes = []                              # the second step each sign-in carried
        self.refuse = None                           # an exception the next sign-ins get
        self.last_token = None
        self.step_ups = []                           # (token, code, employee) of each step-up asked
        self.step_up_bases = []                      # the PhishAwareness each one was sent to (review S1)
        self.step_up_ats = []                        # what each one was for (P10)
        self.step_up_refusal = None                  # an exception the next step-ups get (6c)
        self.whys = []                               # (token, why, browser, network) of each sign-out (7a)
        # the account's latest "This wasn't me", as the sign-in's and the checks' answers carry it
        # (7a, N129): email -> `reported_at` (an address not here: no such field - an older PhishAwareness)
        self.reported = {}
        self.skew = timedelta(0)                     # its clock minus this portal's: the answers' `now`
        self.told_as = {}                            # a field of those said otherwise (an unreadable one)
        # what the portal told of its admins' requests from outside the trusted countries (7b, N193):
        # (token, network, browser, country, second); an exception the next ones get
        self.outside, self.outside_refusal = [], None
        # what the portal told of an "Allow until" wider than its entry (7b, N213, N374): each call's
        # words, the session's token with them; an exception the next ones get
        self.allowed_told, self.allowed_refusal = [], None
        # email -> what PhishAwareness's next recompute will store for them: events it holds and has not
        # scored yet (not_recomputed_yet - N3001)
        self.unscored: dict[str, dict] = {}

    def _told(self, email) -> dict:
        """What the answers say of the account's latest "This wasn't me" (N129) - with
        PhishAwareness's own clock - for an address the test gave a value."""
        if email not in self.reported:
            return {}
        # the portal's clock (a test's `clock` moves it), and PhishAwareness's is `skew` apart
        from app import sessions
        now = (sessions._now() + self.skew).isoformat().replace("+00:00", "Z")
        return {"reported_at": self.reported[email], "now": now, **self.told_as}

    def _new(self, email, full_name, department, job_title):
        # campaigns_engaged: of them, those engaged with - clicked or deeper (Phase 9b, N2920); a test of
        # an older PhishAwareness takes the field away
        # scored: PhishAwareness stores a score for every active person at a recompute, and drops the one of
        # somebody who left (recompute); a new person has none yet (the final review's py-1)
        return {"employee_id": "pa-" + email, "email": email, "scored": False,
                "full_name": full_name, "department": department,
                "job_title": job_title, "hrs": 0.0, "hrs_band": "Low",
                "campaigns_scored": 0, "campaigns_engaged": 0, "susceptibility_index": 0.0,
                "org_risk": 0.0, "risk_floor": None,
                "needs_inperson_awareness": False, "inperson_reason": None,
                "inperson_since": None, "active": True,
                "organisation": "Acme Corporation"}      # as PhishAwareness sends it (RF15)

    @staticmethod
    def _served(e) -> dict:
        """A record as an answer carries it - never one with more campaigns engaged with than scored. Without
        a stored score: 0 / Low, nothing scored (backend app/api/routes_portal.py _signal)."""
        _never_more_engaged(e)
        return dict(e) if e.get("scored", True) else {
            **e, "hrs": 0.0, "hrs_band": "Low", "campaigns_scored": 0, "campaigns_engaged": 0}

    def recompute(self):
        """PhishAwareness's recompute (the nightly step, a floor's write): a score stored for every active
        person - of the events it holds - and none for the others."""
        for e in self.emps.values():
            e["scored"] = e["active"]

    def get_by_email(self, db, email):
        e = self.emps.get(email)
        if not e:       # what PhishAwareness answers for an address on no roster record
            raise pa.PAError("GET by-email -> 404", status=404, detail="employee not found")
        return self._served(e)

    def _by_id(self, pid):
        for e in self.emps.values():
            if e["employee_id"] == pid:
                return e
        raise pa.PAError("no employee " + pid)

    def set_risk_floor(self, db, pid, value):
        """The floor write: PhishAwareness saves the floor and recomputes the WHOLE organisation first -
        what not_recomputed_yet set is stored now and in the answer (N3001) - then holds a score below the
        floor at it, to the HRS's one decimal, with its band (scoring/service.py)."""
        e = self._by_id(pid)
        self.recompute()
        if e["email"] in self.unscored:
            self.set_state(e["email"], **self.unscored.pop(e["email"]))
        e["risk_floor"] = value
        if value and e["hrs"] < value:
            e["hrs"] = round(float(value), 1)
            e["hrs_band"] = _band(e["hrs"])
        return self._served(e)

    def set_inperson_flag(self, db, pid, on, reason=None):
        e = self._by_id(pid)
        e["needs_inperson_awareness"] = bool(on)
        e["inperson_reason"] = reason
        return self._served(e)

    def list_signals(self, db):
        """The roster's list: active people only (M6)."""
        return [self._served(e) for e in self.emps.values() if e["active"]]

    def test_connection(self, db):
        return {"ok": True, "employees": len(self.emps)}

    def login_verify(self, base, email, password, verify=True, *, client_ip=None,
                     user_agent=None, service=None, code="", device=None):
        """The backend's /auth/verify answer (Phase 6a-1): by default an
        organisation admin of T1 (operators may not configure the portal -
        H6), with a new portal admin session token each time."""
        import secrets
        self.codes.append(code)
        if self.refuse is not None:
            raise self.refuse
        token = "pas_" + secrets.token_urlsafe(32)
        who = {"user_id": "pa-" + email, "role": self.roles.get(email, "org_admin"),
               "tenant_id": self.tenants.get(email, "T1"), "email": email,
               "department_scope": None, "signed_in_until": "2099-01-01T00:00:00Z"}
        self.sessions[token] = dict(who)
        self.verified.append((email, client_ip, user_agent))
        self.login_bases.append(base)
        # the S5 headers the real call would send (review PY-M3), the device cookie too (7a, N5)
        self.forwarded.append(pa.forwarded_client(service, client_ip, user_agent, device))
        self.last_token = token
        return {**who, "session_token": token, **self._told(email)}

    def end(self, token, code, where=None):
        """PhishAwareness ends that portal admin session (a reset, ...)."""
        self.ended[token] = (code, where)

    def portal_session(self, base, token, verify=True):
        self.checks.append(token)
        if not self.reachable:
            raise pa.PAUnavailable("PhishAwareness is unavailable")
        if token in self.ended or token not in self.sessions:
            code, where = self.ended.get(token, ("signed_out", None))
            raise pa.PASessionEnded(code, where)
        return {**self.sessions[token], **self._told(self.sessions[token]["email"])}

    def portal_step_up(self, base, token, code, employee, verify=True, *, at="reset_two_step"):
        """The backend's step-up for its admin (6c): "123456" is the admin's
        code here; any other is wrong."""
        self.step_ups.append((token, code, employee))
        self.step_up_bases.append(base)
        self.step_up_ats.append(at)
        if self.step_up_refusal is not None:
            raise self.step_up_refusal
        if token in self.ended or token not in self.sessions:
            raise pa.PASessionEnded(self.ended.get(token, ("signed_out", None))[0])
        if code != "123456":
            raise pa.PAStepRefused(403, "wrong_code", "That code is not right.")

    def portal_outside(self, base, token, verify=True, *, network, browser, country, second):
        if self.outside_refusal is not None:
            raise self.outside_refusal
        self.outside.append((token, network, browser, country, second))

    def portal_allowed(self, base, token, verify=True, *, organisation, employee, scope, countries, until,
                       stopped_from, again=False):
        if self.allowed_refusal is not None:
            raise self.allowed_refusal
        if token in self.ended or token not in self.sessions:
            raise pa.PASessionEnded(self.ended.get(token, ("signed_out", None))[0])
        self.allowed_told.append({"token": token, "organisation": organisation, "employee": employee,
                                  "scope": scope, "countries": countries, "until": until,
                                  "stopped_from": stopped_from})

    def portal_logout(self, base, token, verify=True, *, why=None, browser=None, network=None):
        if not self.reachable:
            raise pa.PAUnavailable("PhishAwareness is unavailable")
        self.logouts.append(token)
        self.told.append((base, token))
        self.whys.append((token, why, browser, network))
        self.ended[token] = (why or "signed_out", None)

    # test-only mutation
    def set_state(self, email, hrs, band=None, campaigns=None, engaged=None):
        """What PhishAwareness says of them now: the score and band; `campaigns` scored - on any event, a
        report or an open too; `engaged` - of those, the campaigns with a click or deeper: a test that
        models a phishing failure raises it (Phase 9b, N2920 - a scored one alone is no failure). Never more
        engaged than scored: refused at once, nothing changed (P6 = M6)."""
        e = self.emps[email]
        new = {"hrs": float(hrs), "hrs_band": band or _band(float(hrs)), "scored": True}
        if campaigns is not None:
            new["campaigns_scored"] = campaigns
        if engaged is not None:
            new["campaigns_engaged"] = engaged
        _never_more_engaged({**e, **new})
        e.update(new)

    def not_recomputed_yet(self, email, hrs, band=None, campaigns=None, engaged=None):
        """Events PhishAwareness holds for them and has not scored yet: what its next recompute will store
        (as set_state takes it). Since its F2 fix (N2926) its answers serve the scores the last recompute
        stored, so get_by_email does not show these; the floor write recomputes first, so its answer does
        (N3001, the review's P5)."""
        self.unscored[email] = {"hrs": hrs, "band": band, "campaigns": campaigns, "engaged": engaged}


@pytest.fixture(autouse=True)
def _reset_db():
    Base.metadata.drop_all(bind=dbm.engine)
    Base.metadata.create_all(bind=dbm.engine)
    db = dbm.SessionLocal()
    try:
        ensure_seed(db)
    finally:
        db.close()
    yield


@pytest.fixture
def file_db(tmp_path):
    """The app on its own SQLite FILE for one test - one connection per
    session, as in production. The in-memory test DB is ONE connection shared
    by every thread, so a request's session cleanup (a rollback) can undo the
    sign-up worker's unfinished write, and no lock contention can show: use
    this where a request and a background thread use the DB at once."""
    memory = dbm.engine
    engine = create_engine(f"sqlite:///{tmp_path / 'portal.db'}", future=True,
                           connect_args={"check_same_thread": False, "timeout": 30})
    Base.metadata.create_all(bind=engine)
    dbm.engine = engine
    dbm.SessionLocal.configure(bind=engine)
    try:
        db = dbm.SessionLocal()
        try:
            ensure_seed(db)
        finally:
            db.close()
        yield engine
    finally:
        dbm.engine = memory
        dbm.SessionLocal.configure(bind=memory)
        engine.dispose()


@pytest.fixture
def client():
    # no `with` -> lifespan skipped; schema/seed handled by _reset_db
    return TestClient(app)


@pytest.fixture(autouse=True)
def _no_wrong_passwords_waiting():
    """The wrong passwords an earlier test's sign-ins noted (memory only,
    Phase 7a Q5) are not this test's."""
    from app.accounts import wrong_passwords
    wrong_passwords.clear()


MAIL_DRAIN_S = 30          # the teardown's wait for the mail a test queued (FX115, FX129)


@pytest.hookimpl(wrapper=True, trylast=True)
def pytest_runtest_teardown(item, nextitem):
    """Every mail a test queued is written before any of its fixtures is torn
    down (the re-review's O-2, FX115) - while its outbox (its module's mail
    fixture, own_outbox, or one the test itself set) and its database are
    still its own: the background sender wrote a test's late mail into the
    next test's outbox, or - once monkeypatch had undone the test's own -
    into portal/mail_outbox. A hook, not an autouse fixture: a fixture that
    asks for monkeypatch moves monkeypatch's teardown against the fixtures
    that swap the database by hand. The teardown's innermost wrapper: it
    waits before every fixture's teardown, and a test whose mail did not
    drain in time FAILS once its fixtures are torn down - never silently (the
    final review's FQS-3, FX129)."""
    from app.mail import mailer
    drained = mailer.wait_until_sent(MAIL_DRAIN_S)
    result = yield
    if not drained:
        pytest.fail(f"the mail this test queued was not all written within {MAIL_DRAIN_S} s - the mailer did "
                    "not drain in time, and what is left may land in a later test's outbox (FX115, FX129)",
                    pytrace=False)
    return result


@pytest.fixture
def own_outbox(monkeypatch, tmp_path):
    """The test's own dev outbox, nothing else changed (FX115): a test whose
    sign-ins send notices, in a module with no mail fixture of its own,
    wrote them into portal/mail_outbox."""
    from app.config import settings
    monkeypatch.setattr(settings, "MAIL_OUTBOX_DIR", str(tmp_path / "outbox"))
    return tmp_path / "outbox"


@pytest.fixture(autouse=True)
def _no_dns(monkeypatch):
    """No real DNS lookups in tests: every name resolves to one public
    address; a test that needs another answer sets it."""
    import ipaddress

    from app import outbound
    monkeypatch.setattr(outbound, "_addresses",
                        lambda host: {ipaddress.ip_address("93.184.216.34")})


SAYS_OFF = {"mode": "off", "countries": [], "time_zone": None, "second_source": False}


@pytest.fixture(autouse=True)
def _phishawareness_says_off(monkeypatch):
    """The upkeep job reads the organisation's trusted countries from
    PhishAwareness at every run (Phase 7b, N194): in the tests PhishAwareness
    says Off - no call goes out - unless a test says otherwise
    (test_portal_sign_in_countries.py drives the real call, httpx faked)."""
    monkeypatch.setattr(pa, "sign_in_countries", lambda conn: dict(SAYS_OFF), raising=False)


@pytest.fixture
def fake_pa(monkeypatch):
    fp = FakePA()
    for name in ("get_by_email", "set_risk_floor",
                 "set_inperson_flag", "list_signals", "test_connection",
                 "login_verify", "portal_session", "portal_logout", "portal_step_up", "portal_outside",
                 "portal_allowed"):
        monkeypatch.setattr(pa, name, getattr(fp, name), raising=False)
    return fp


class Clock:
    """Controllable stand-in for the heartbeat clock, so lesson dwell can be
    earned the honest way (real elapsed time) without the tests sleeping."""
    START = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def __init__(self):
        self.t = self.START

    def __call__(self):
        return self.t

    def advance(self, seconds):
        self.t += timedelta(seconds=seconds)


CLOCK = Clock()


@pytest.fixture(autouse=True)
def _clock(monkeypatch):
    import app.routes_employee as routes_employee
    CLOCK.t = Clock.START
    monkeypatch.setattr(routes_employee, "_now", CLOCK)
    return CLOCK


@pytest.fixture(autouse=True)
def _authenticator_clock(monkeypatch):
    """The authenticator's clock in tests is app.tests.accounts.CLOCK: every
    code a helper makes is one step later, so each works once (6c)."""
    from app.accounts import totp
    from app.tests import accounts
    monkeypatch.setattr(totp, "_time", accounts.CLOCK)


def auth(tok):
    return {"Authorization": f"Bearer {tok}"}


def set_setting(**kw):
    from app import remediation as rem
    db = dbm.SessionLocal()
    try:
        s = rem.ensure_setting(db)
        for k, v in kw.items():
            setattr(s, k, v)
        db.commit()
    finally:
        db.close()


def correct_answers_for(module_key, assignment_id=None):
    """The module's correct choices. With `assignment_id`, as the positions
    that employee actually sees - choices are shuffled per assignment."""
    from app.routes_employee import _choice_order
    db = dbm.SessionLocal()
    try:
        mod = db.query(m.Module).filter_by(key=module_key).first()
        qs = sorted(mod.questions, key=lambda q: q.order)
        if assignment_id is None:
            return [q.correct_index for q in qs]
        return [_choice_order(assignment_id, q.id, len(q.choices)).index(q.correct_index)
                for q in qs]
    finally:
        db.close()


def wrong_answers_for(module_key, assignment_id):
    """A guaranteed-wrong answer for every question, in displayed positions."""
    return [1 if c == 0 else 0 for c in correct_answers_for(module_key, assignment_id)]


def dwell(client, tok, aid, seconds):
    """Earn `seconds` of lesson time the way a real browser does: one heartbeat
    to start the clock, then heartbeats spaced by elapsed (fake) time."""
    url = f"/api/portal/assignments/{aid}/heartbeat"
    client.post(url, json={"seconds": 0}, headers=auth(tok))
    remaining = seconds
    while remaining > 0:
        step = min(30, remaining)
        CLOCK.advance(step)
        client.post(url, json={"seconds": step}, headers=auth(tok))
        remaining -= step


def complete_assignment(client, tok, aid, module_key, min_seconds):
    dwell(client, tok, aid, min_seconds)
    return client.post(f"/api/portal/assignments/{aid}/exam",
                       json={"answers": correct_answers_for(module_key, aid)},
                       headers=auth(tok))
