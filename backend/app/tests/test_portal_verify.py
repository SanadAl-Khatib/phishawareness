"""The portal admin's sign-in, checked here (Phase 6a-1 task 8; Gate 1 Q5 A).

The portal never signs anyone in to the CONSOLE: POST /api/v1/auth/verify
checks the password exactly as the console's sign-in does (same answer,
same cost) and starts a PORTAL ADMIN session - so every revocation here (a
reset, a role change, a removal) reaches the portal too, and the console
session (newest wins per app) is never touched. The portal re-checks that
session with its own token (GET /api/v1/auth/portal-session) and ends it
with POST /api/v1/auth/portal-session/logout.
"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import app.db.base as base
from app.accounts import sessions, totp
from app.api import ratelimit, security
from app.config import settings
from app.db import models as m
from app.mail import mailer
from app.main import app
from app.tests.accounts import code_for, make_user, recovery_codes_for, sent_mail, sign_in

VERIFY = "/api/v1/auth/verify"
CHECK, END = "/api/v1/auth/portal-session", "/api/v1/auth/portal-session/logout"


@pytest.fixture
def tid(fresh_db):
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Acme")
        s.add(tenant)
        s.commit()
        return tenant.id


@pytest.fixture
def portal(fresh_db):
    """The portal SERVER calling the backend (no browser cookies involved)."""
    return TestClient(app)


@pytest.fixture
def clock(monkeypatch):
    now = [datetime(2026, 10, 8, 9, 0, tzinfo=timezone.utc)]
    monkeypatch.setattr(sessions, "_now", lambda: now[0])
    return now


def _z(at):
    """A time as the API sends it (Pydantic: ISO 8601, UTC as "Z" - review FX21)."""
    return at.isoformat().replace("+00:00", "Z")


def _form(user, password=None, code=None):
    """What the portal sends: the address, the password and the code the
    admin typed - by default the right password and a fresh code."""
    secret = user.get("totp_secret")
    return {"username": user["email"], "password": password or user["password"],
            "code": code if code is not None else (code_for(secret) if secret else "")}


def _verify(portal, user, password=None, code=None):
    return portal.post(VERIFY, data=_form(user, password, code))


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


def _apps(user):
    with base.engine.connect() as c:
        return sorted((r.app, r.revoked_reason or "live") for r in c.execute(text(
            "SELECT app, revoked_reason FROM auth_sessions WHERE user_id = :u "
            "AND stage = 'active'"),
            {"u": user["id"]}))


def test_verify_starts_a_portal_admin_session_and_no_console_session(portal, tid, clock):
    admin = make_user(tid, "org_admin")
    console = TestClient(app)
    sign_in(console, admin["email"], admin["password"])
    r = _verify(portal, admin)
    assert r.status_code == 200
    body = r.json()
    token = body.pop("session_token")
    assert token.startswith("pas_")
    assert body == {"user_id": admin["id"], "email": admin["email"], "role": "org_admin",
                    "tenant_id": tid, "department_scope": None,
                    "signed_in_until": _z(clock[0] + timedelta(hours=8)),
                    "device": None,                       # no portal forwarded a device (Phase 7a)
                    "reported_at": None, "now": _z(clock[0])}     # no "This wasn't me" (FX31, N129)
    assert not r.cookies                                  # nothing for a browser
    assert _apps(admin) == [("console", "live"), ("portal_admin", "live")]
    assert console.get(f"/api/v1/tenants/{tid}/dashboard/summary").status_code == 200


def test_a_portal_admin_token_opens_nothing_in_the_console(portal, tid):
    admin = make_user(tid, "org_admin")
    token = _verify(portal, admin).json()["session_token"]
    r = TestClient(app).get(f"/api/v1/tenants/{tid}/dashboard/summary", headers=_bearer(token))
    assert (r.status_code, r.json()["code"]) == (401, "signed_out")


def test_a_console_token_is_not_a_portal_admin_session(portal, tid):
    admin = make_user(tid, "org_admin")
    console = sign_in(TestClient(app), admin["email"], admin["password"]).cookies["pa_session"]
    r = portal.get(CHECK, headers=_bearer(console))
    assert (r.status_code, r.json()["code"]) == (401, "signed_out")


@pytest.mark.parametrize("who", ["wrong password", "unknown", "invited", "disabled", "locked hash"])
def test_every_refusal_is_the_same_answer_at_the_same_cost(portal, tid, monkeypatch, who):
    """As the console's sign-in (audit M14): one password hash and one answer
    whatever is wrong - the portal's anonymous caller learns nothing."""
    user = make_user(tid, "operator")
    with base.SessionLocal() as s:
        if who == "invited":
            s.get(m.User, user["id"]).status = m.UserStatus.invited
        if who == "disabled":
            s.get(m.User, user["id"]).status = m.UserStatus.disabled
        if who == "locked hash":     # active, but its password replaced by a lock (review FX19)
            s.get(m.User, user["id"]).password_hash = "!locked-by-downgrade"
        s.commit()
    if who == "unknown":
        user = {**user, "email": "nobody@acme.test"}
    calls = []
    real = security.hashlib.pbkdf2_hmac

    def counted(*a, **kw):
        calls.append(1)
        return real(*a, **kw)
    monkeypatch.setattr(security.hashlib, "pbkdf2_hmac", counted)
    r = _verify(portal, user, "wrong-" + user["password"] if who == "wrong password" else None)
    assert (r.status_code, r.json(), len(calls)) == (
        401, {"detail": "incorrect email, password or code"}, 1)
    assert _apps(user) == []


def test_the_portal_rechecks_its_session_and_that_counts_as_activity(portal, tid, clock):
    admin = make_user(tid, "org_admin")
    token = _verify(portal, admin).json()["session_token"]
    start = clock[0]
    clock[0] += timedelta(minutes=29)
    r = portal.get(CHECK, headers=_bearer(token))
    assert r.status_code == 200
    assert r.json() == {"user_id": admin["id"], "email": admin["email"], "role": "org_admin",
                        "tenant_id": tid, "department_scope": None,
                        "signed_in_until": _z(start + timedelta(hours=8)),
                        "idle_until": _z(start + timedelta(minutes=59)),
                        "reported_at": None, "now": _z(clock[0]), "allowed": []}       # Phase 7b: none
    clock[0] = start + timedelta(minutes=58)
    assert portal.get(CHECK, headers=_bearer(token)).status_code == 200
    clock[0] = start + timedelta(minutes=58 + 31)
    r = portal.get(CHECK, headers=_bearer(token))
    assert (r.status_code, r.json()["code"]) == (401, "idle")


def test_a_change_here_reaches_the_portal_session(portal, tid):
    """A role change (or reset, or removal) ends the portal admin session too."""
    admin = make_user(tid, "org_admin")
    root = make_user(None, "super_admin")
    token = _verify(portal, admin).json()["session_token"]
    root_token = sign_in(TestClient(app), root["email"], root["password"]).cookies["pa_session"]
    assert TestClient(app).patch(f"/api/v1/tenants/{tid}/manage/users/{admin['id']}",
                                 headers=_bearer(root_token),
                                 json={"role": "operator"}).status_code == 200
    r = portal.get(CHECK, headers=_bearer(token))
    assert (r.status_code, r.json()["code"]) == (401, "access_changed")


def test_a_disabled_account_is_shut_out_of_the_portal_at_once(portal, tid):
    admin = make_user(tid, "org_admin")
    token = _verify(portal, admin).json()["session_token"]
    with base.SessionLocal() as s:
        s.get(m.User, admin["id"]).status = m.UserStatus.disabled
        s.commit()
    r = portal.get(CHECK, headers=_bearer(token))
    assert (r.status_code, r.json()["code"]) == (401, "removed")


@pytest.mark.usefixtures("dev_mail")                 # its sign-ins' notices: the test's own outbox (FX115)
def test_signing_in_to_the_portal_again_ends_only_the_earlier_portal_session(portal, tid):
    admin = make_user(tid, "org_admin")
    first = _verify(portal, admin).json()["session_token"]
    sign_in(TestClient(app), admin["email"], admin["password"])
    _verify(portal, admin)
    assert portal.get(CHECK, headers=_bearer(first)).json()["code"] == "signed_in_elsewhere"
    assert _apps(admin) == [("console", "live"), ("portal_admin", "live"),
                            ("portal_admin", "signed_in_elsewhere")]


def test_the_portal_signs_its_admin_out_here(portal, tid):
    admin = make_user(tid, "org_admin")
    token = _verify(portal, admin).json()["session_token"]
    assert portal.post(END, headers=_bearer(token)).status_code == 200
    assert portal.get(CHECK, headers=_bearer(token)).json()["code"] == "signed_out"
    assert portal.post(END, headers=_bearer(token)).status_code == 200      # idempotent


def test_verify_shares_the_sign_in_budget(portal, tid, monkeypatch):
    ratelimit._reset()
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 3)
    try:
        codes = [portal.post(VERIFY, data={"username": "x@acme.test", "password": "n"}
                             ).status_code for _ in range(5)]
        assert codes[0] == 401 and 429 in codes
    finally:
        ratelimit._reset()


# --- the admin's own address and browser, forwarded by the portal (review S5) -----
PORTAL_TOKEN = "portal-service-token-0123456789abcdef"
FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:131.0) Gecko/20100101 Firefox/131.0"
WRONG = {"username": "nobody@acme.test", "password": "Not-The-Password-42"}


def _portal_token(tid, token=PORTAL_TOKEN):
    with base.SessionLocal() as s:
        s.get(m.Tenant, tid).portal_service_token = token
        s.commit()


def _forwarded(tid, ip="198.51.100.23", ua=FIREFOX, token=PORTAL_TOKEN):
    return {"X-Portal-Token": token, "X-Portal-Tenant": tid,
            "X-Portal-Client-IP": ip, "X-Portal-Client-UA": ua}


def _where(user):
    with base.engine.connect() as c:
        return tuple(c.execute(text(
            "SELECT ip, ua_family, ip_prefix FROM auth_sessions WHERE user_id = :u "
            "AND app = 'portal_admin'"), {"u": user["id"]}).one())


def test_the_portal_says_where_its_admin_signs_in_from(portal, tid):
    """The portal admin session records the ADMIN's address and browser, not
    the portal server's - what "signed in somewhere else" and the Phase 7
    alerts show."""
    _portal_token(tid)
    admin = make_user(tid, "org_admin")
    r = portal.post(VERIFY, data=_form(admin),
                    headers=_forwarded(tid))
    assert r.status_code == 200
    assert _where(admin) == ("198.51.100.23", "Firefox on Windows", "198.51.100.0/24")


@pytest.mark.parametrize("why", ["no token", "wrong token", "another tenant", "unknown tenant",
                                 "tenant without a token", "not an address", "no address",
                                 "non-ascii token"])
def test_only_the_organisations_own_portal_may_say_where(portal, tid, why):
    """Anyone can call /verify: forwarded details count only when the call
    proves it comes from the organisation's portal (its portal service
    token). Otherwise the caller's own address and browser are recorded."""
    if why != "tenant without a token":
        _portal_token(tid)
    headers = _forwarded(tid)
    if why == "no token":
        del headers["X-Portal-Token"]
    elif why == "wrong token":
        headers["X-Portal-Token"] = "portal-service-token-0123456789abcdeX"
    elif why == "another tenant":
        with base.SessionLocal() as s:
            other = m.Tenant(name="Other", portal_service_token="other-portal-token-0123456789")
            s.add(other)
            s.commit()
            headers["X-Portal-Tenant"] = other.id
    elif why == "unknown tenant":
        headers["X-Portal-Tenant"] = "no-such-tenant"
    elif why == "not an address":
        headers["X-Portal-Client-IP"] = "198.51.100.300"
    elif why == "no address":
        del headers["X-Portal-Client-IP"]
    elif why == "non-ascii token":
        headers["X-Portal-Token"] = "é".encode()
    admin = make_user(tid, "org_admin")
    r = portal.post(VERIFY, data=_form(admin),
                    headers=headers)
    assert r.status_code == 200
    assert _where(admin) == ("testclient", "Unknown browser", None)


def test_a_token_without_an_organisation_is_no_proof_and_no_warning(portal, tid):
    """No organisation named: nothing to look the token up in - not even a
    lookup by an empty key (SQLAlchemy warns about that on every request)."""
    import warnings
    _portal_token(tid)
    headers = _forwarded(tid)
    del headers["X-Portal-Tenant"]
    admin = make_user(tid, "org_admin")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        r = portal.post(VERIFY, data=_form(admin),
                        headers=headers)
    assert r.status_code == 200
    assert _where(admin) == ("testclient", "Unknown browser", None)


def test_a_portal_token_this_server_cannot_read_is_no_proof(portal, tid):
    """Saved under a key this server no longer has: no forwarded details -
    and the sign-in itself still works."""
    from cryptography.fernet import Fernet
    foreign = Fernet(Fernet.generate_key()).encrypt(PORTAL_TOKEN.encode()).decode()
    with base.engine.begin() as c:
        c.execute(text("UPDATE tenants SET portal_service_token = :v WHERE id = :i"),
                  {"v": foreign, "i": tid})
    admin = make_user(tid, "org_admin")
    r = portal.post(VERIFY, data=_form(admin),
                    headers=_forwarded(tid))
    assert r.status_code == 200
    assert _where(admin) == ("testclient", "Unknown browser", None)


def test_a_forwarded_sign_in_spends_the_admins_budget_not_the_portals(portal, tid, monkeypatch):
    """One attacker on the portal's admin form used to spend the sign-in
    budget of every portal admin (all come from the portal's address)."""
    _portal_token(tid)
    ratelimit._reset()
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 2)
    try:
        attacker = [portal.post(VERIFY, data=WRONG, headers=_forwarded(tid, ip="198.51.100.1"))
                    .status_code for _ in range(3)]
        assert attacker == [401, 401, 429]
        colleague = portal.post(VERIFY, data=WRONG, headers=_forwarded(tid, ip="198.51.100.2"))
        assert colleague.status_code == 401                 # not locked out with them
        # without the portal's token the named address buys nothing: the
        # caller's own address pays
        spoofed = {**_forwarded(tid, ip="198.51.100.3"), "X-Portal-Token": "wrong"}
        assert [portal.post(VERIFY, data=WRONG, headers=spoofed).status_code
                for _ in range(3)] == [401, 401, 429]
        assert portal.post(VERIFY, data=WRONG, headers=_forwarded(tid, ip="198.51.100.3")
                           ).status_code == 401
    finally:
        ratelimit._reset()


def test_naming_an_address_never_spends_that_addresses_console_budget(portal, tid, monkeypatch):
    """Review PY-M1: forwarded sign-ins were charged to ("login", address) -
    the console's own count. Anyone with ANY organisation's portal service
    token could name another office's address and lock its console sign-in,
    setup and account pages (429) at no cost to themselves."""
    _portal_token(tid)
    ratelimit._reset()
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 2)
    office = "203.0.113.50"
    try:
        named = [portal.post(VERIFY, data=WRONG, headers=_forwarded(tid, ip=office)).status_code
                 for _ in range(3)]
        assert named == [401, 401, 429]        # that portal's sign-ins for that address are limited
        there = TestClient(app, client=(office, 50000))
        assert there.post("/api/v1/auth/login", data=WRONG).status_code == 401
        assert there.post(VERIFY, data=WRONG).status_code == 401
    finally:
        ratelimit._reset()


def test_each_organisations_portal_counts_an_address_on_its_own(portal, tid, monkeypatch):
    _portal_token(tid)
    with base.SessionLocal() as s:
        other = m.Tenant(name="Other", portal_service_token="other-portal-token-0123456789")
        s.add(other)
        s.commit()
        other_id = other.id
    ratelimit._reset()
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 1)
    try:
        assert [portal.post(VERIFY, data=WRONG, headers=_forwarded(tid, ip="198.51.100.9"))
                .status_code for _ in range(2)] == [401, 429]
        theirs = _forwarded(other_id, ip="198.51.100.9", token="other-portal-token-0123456789")
        assert portal.post(VERIFY, data=WRONG, headers=theirs).status_code == 401
    finally:
        ratelimit._reset()


def test_one_portal_cannot_guess_without_limit_by_naming_new_addresses(portal, tid, monkeypatch):
    """A stolen portal service token must not buy unlimited password
    guesses: all of one organisation's forwarded sign-ins share a budget of
    PORTAL_FACTOR times the sign-in budget."""
    _portal_token(tid)
    ratelimit._reset()
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 1)
    try:
        codes = [portal.post(VERIFY, data=WRONG, headers=_forwarded(tid, ip=f"198.51.100.{i}"))
                 .status_code for i in range(1, ratelimit.PORTAL_FACTOR + 2)]
        assert codes == [401] * ratelimit.PORTAL_FACTOR + [429]
    finally:
        ratelimit._reset()


class _TenantReads:
    """Counts the SELECTs of the tenants table on the test engine."""
    def __init__(self):
        self.n = 0

    def __call__(self, conn, cursor, statement, *args):
        if "FROM tenants" in statement:
            self.n += 1


@pytest.fixture
def tenant_reads():
    from sqlalchemy import event
    reads = _TenantReads()
    event.listen(base.engine, "before_cursor_execute", reads)
    yield reads
    event.remove(base.engine, "before_cursor_execute", reads)


def test_junk_portal_tokens_cost_no_database_read_before_the_budget(
        portal, tid, monkeypatch, tenant_reads):
    """Review SEC-L5: any /verify with ANY X-Portal-Token cost a threadpool
    hop, a database read and a decryption BEFORE the budget check - junk
    calls amplified. An organisation's portal token is remembered for
    PROOF_TTL seconds (and an organisation without one too)."""
    import secrets
    _portal_token(tid)
    ratelimit._reset()
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 1)
    try:
        assert portal.post(VERIFY, data=WRONG, headers=_forwarded(
            tid, token=secrets.token_hex(16))).status_code == 401      # the caller's own budget
        before = tenant_reads.n
        for _ in range(5):
            r = portal.post(VERIFY, data=WRONG, headers=_forwarded(tid, token=secrets.token_hex(16)))
            assert r.status_code == 429
        assert tenant_reads.n == before
        unknown = {**_forwarded(tid), "X-Portal-Tenant": "no-such-tenant"}
        for _ in range(3):
            portal.post(VERIFY, data=WRONG, headers=unknown)
        assert tenant_reads.n == before + 1      # looked up once, then remembered as no proof
    finally:
        ratelimit._reset()


def test_made_up_organisations_cost_few_reads_per_caller(portal, tid, monkeypatch, tenant_reads):
    """Re-review RR-3: the proof is remembered per organisation, so a caller
    naming a new made-up organisation each time missed it every time - a
    database read per call. Looking up a name not remembered has a budget of
    its own per caller address (LOOKUP_FACTOR x the sign-in budget a minute)."""
    import secrets
    ratelimit._reset()
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 1)
    monkeypatch.setattr(ratelimit, "LOOKUP_FACTOR", 2)
    try:
        codes = []
        for _ in range(20):
            junk = {**_forwarded(tid, token=secrets.token_hex(16)),
                    "X-Portal-Tenant": "made-up-" + secrets.token_hex(8)}
            codes.append(portal.post(VERIFY, data=WRONG, headers=junk).status_code)
        assert codes == [401] + [429] * 19
        assert tenant_reads.n == 2                       # that caller's lookup budget
    finally:
        ratelimit._reset()


def test_a_known_organisation_is_read_again_whatever_the_lookups(portal, tid, monkeypatch, tenant_reads):
    """The lookup budget is for names not remembered - a real organisation's
    proof is read again after PROOF_TTL even when the caller spent it."""
    _portal_token(tid)
    ratelimit._reset()
    now = [1000.0]
    monkeypatch.setattr(ratelimit, "_clock", lambda: now[0])
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 1)
    monkeypatch.setattr(ratelimit, "LOOKUP_FACTOR", 1)
    try:
        assert portal.post(VERIFY, data=WRONG, headers=_forwarded(tid, ip="198.51.100.1")
                           ).status_code == 401          # the caller's one lookup
        now[0] += ratelimit.PROOF_TTL
        before = tenant_reads.n
        assert portal.post(VERIFY, data=WRONG, headers=_forwarded(tid, ip="198.51.100.2")
                           ).status_code == 401
        assert tenant_reads.n == before + 1
    finally:
        ratelimit._reset()


def test_a_working_portal_is_never_refused_because_its_address_is_busy(portal, tid, monkeypatch):
    """Final review LOW-1: the RR-3 fix skipped the lookup when the caller's
    OWN sign-in budget was spent - console sign-ins from the portal's address
    (one host, a NAT, a proxy) after a backend restart made every admin
    sign-in through the portal 429."""
    _portal_token(tid)
    ratelimit._reset()                                   # a restart: nothing remembered
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 3)
    try:
        for _ in range(3):                               # the console, from the same address
            portal.post("/api/v1/auth/login", data=WRONG)
        codes = [portal.post(VERIFY, data=WRONG, headers=_forwarded(tid, ip=f"198.51.100.{i}"))
                 .status_code for i in range(1, 6)]
        assert codes == [401] * 5
    finally:
        ratelimit._reset()


def test_made_up_names_never_push_a_real_organisations_proof_out(
        portal, tid, monkeypatch, tenant_reads):
    import secrets
    _portal_token(tid)
    ratelimit._reset()
    monkeypatch.setattr(ratelimit, "_PROOF_MAX", 3)
    monkeypatch.setattr(ratelimit, "_NO_PROOF_MAX", 3, raising=False)
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 50)
    try:
        assert portal.post(VERIFY, data=WRONG, headers=_forwarded(tid, ip="198.51.100.1")
                           ).status_code == 401          # proved: remembered
        for _ in range(5):
            junk = {**_forwarded(tid, ip="198.51.100.9"),
                    "X-Portal-Tenant": "made-up-" + secrets.token_hex(8)}
            portal.post(VERIFY, data=WRONG, headers=junk)
        before = tenant_reads.n
        assert portal.post(VERIFY, data=WRONG, headers=_forwarded(tid, ip="198.51.100.2")
                           ).status_code == 401
        assert tenant_reads.n == before                  # still remembered: not read again
    finally:
        ratelimit._reset()


def test_a_rotated_portal_token_is_believed_after_the_proof_time(portal, tid, monkeypatch):
    """The organisation's token is remembered at most PROOF_TTL seconds: a
    rotated one proves the forwarding after that (until then such sign-ins
    pay on the portal server's own address)."""
    rotated = "rotated-portal-token-0123456789abcdef"
    _portal_token(tid)
    ratelimit._reset()
    now = [1000.0]
    monkeypatch.setattr(ratelimit, "_clock", lambda: now[0], raising=False)
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 1)
    try:
        assert portal.post(VERIFY, data=WRONG, headers=_forwarded(tid, ip="198.51.100.1")
                           ).status_code == 401                          # proved, and remembered
        _portal_token(tid, rotated)
        new = [_forwarded(tid, ip=f"198.51.100.{i}", token=rotated) for i in (2, 3, 4)]
        assert portal.post(VERIFY, data=WRONG, headers=new[0]).status_code == 401   # not proved:
        assert portal.post(VERIFY, data=WRONG, headers=new[1]).status_code == 429   # the portal's own budget
        now[0] += ratelimit.PROOF_TTL
        # read again - even with the portal's own budget spent (a known organisation)
        assert portal.post(VERIFY, data=WRONG, headers=new[2]).status_code == 401
    finally:
        ratelimit._reset()


def test_the_remembered_proofs_cannot_grow_without_bound(monkeypatch):
    monkeypatch.setattr(ratelimit, "_PROOF_MAX", 3)
    monkeypatch.setattr(ratelimit, "_NO_PROOF_MAX", 3)
    ratelimit._reset()
    try:
        for i in range(10):
            ratelimit._remember(f"tenant-{i}", b"d" * 32)
            ratelimit._remember(f"made-up-{i}", None)
            assert len(ratelimit._proofs) <= 3 and len(ratelimit._no_proof) <= 3
    finally:
        ratelimit._reset()
    assert ratelimit._proofs == {} and ratelimit._no_proof == {}     # each test starts with none


def test_rechecking_never_spends_the_sign_in_budget(portal, tid, monkeypatch):
    """Every admin's re-check comes from the one portal server: counted
    against the sign-in budget it would lock all of them out."""
    admin = make_user(tid, "org_admin")
    token = _verify(portal, admin).json()["session_token"]
    ratelimit._reset()
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 3)
    try:
        assert {portal.get(CHECK, headers=_bearer(token)).status_code for _ in range(6)} == {200}
    finally:
        ratelimit._reset()


# --- the second step, in the same call (Phase 6b; decision "2FA") ----------------
REFUSED = {"detail": "incorrect email, password or code"}


def _wrong_code(user):
    near = {totp.code_at(user["totp_secret"], totp.step_at() + n) for n in (-1, 0, 1, 2)}
    return next(c for c in ("000000", "111111", "222222", "333333", "444444") if c not in near)


def _wrong_codes_counted(user):
    with base.SessionLocal() as s:
        return s.query(m.UserTotp).filter_by(user_id=user["id"]).one().failed_count


def test_verify_needs_the_code_and_without_the_right_one_answers_like_a_wrong_password(
        portal, tid):
    admin = make_user(tid, "org_admin")
    for code in ("", _wrong_code(admin), "not a code"):
        r = _verify(portal, admin, code=code)
        assert (r.status_code, r.json()) == (401, REFUSED)
    assert _apps(admin) == []
    assert _wrong_codes_counted(admin) == 2              # as at the console; nothing typed is no guess
    assert _verify(portal, admin).status_code == 200


@pytest.mark.parametrize("nothing", ["", "   "])
def test_a_portal_that_sends_no_code_locks_nobody_out(portal, tid, nothing):
    """Review S4: a portal that is not upgraded yet sends no code (it is
    deployed by itself), and a blank field is no guess either. Each such
    sign-in with the right password gets the same 401 - and counts nothing:
    ten of them used to lock the account's code checks, at the console too."""
    admin = make_user(tid, "org_admin")
    for _ in range(11):
        r = _verify(portal, admin, code=nothing)
        assert (r.status_code, r.json()) == (401, REFUSED)
    assert _wrong_codes_counted(admin) == 0 and _apps(admin) == []
    assert _verify(portal, admin).status_code == 200      # not locked: the right code opens


def test_without_a_code_an_account_that_has_no_authenticator_is_still_sent_to_set_one_up(
        portal, tid):
    newcomer = make_user(tid, "org_admin", two_step=False)
    r = _verify(portal, newcomer, code="")
    assert (r.status_code, r.json()["code"]) == (403, "set_up_first")


def test_without_a_code_a_wrong_password_gets_the_same_answer(portal, tid):
    admin = make_user(tid, "org_admin")
    r = _verify(portal, admin, "wrong-" + admin["password"], code="")
    assert (r.status_code, r.json()) == (401, REFUSED)


def test_a_wrong_password_is_not_counted_as_a_wrong_code(portal, tid):
    admin = make_user(tid, "org_admin")
    r = _verify(portal, admin, "wrong-" + admin["password"], code=_wrong_code(admin))
    assert (r.status_code, r.json()) == (401, REFUSED)
    assert _wrong_codes_counted(admin) == 0


def test_a_code_opens_one_portal_sign_in_only(portal, tid):
    admin = make_user(tid, "org_admin")
    form = _form(admin)
    assert portal.post(VERIFY, data=form).status_code == 200
    again = portal.post(VERIFY, data=form)
    assert (again.status_code, again.json()) == (401, REFUSED)
    assert _apps(admin) == [("portal_admin", "live")]


def test_a_recovery_code_opens_the_portal_once_and_the_account_is_told(portal, tid, dev_mail):
    admin = make_user(tid, "org_admin")
    codes = recovery_codes_for(admin)
    r = _verify(portal, admin, code=codes[0])
    assert r.status_code == 200
    with base.SessionLocal() as s:
        [row] = s.query(m.AuditLog).filter_by(action="recovery_code_used").all()
        signed_in = s.query(m.AuthSession).filter_by(user_id=admin["id"]).one()
        assert (row.actor, row.detail, row.session_id, row.tenant_id) == (
            admin["email"], {"app": "portal_admin", "left": 9}, signed_in.id, tid)
    assert mailer.wait_until_sent()
    [notice] = sent_mail(admin["email"])
    assert "A recovery code was used to sign in to your account" in notice["subject"]
    assert "Signed in to: the portal" in notice["body"] and "Recovery codes left: 9" in notice["body"]
    assert "http" not in notice["body"]
    again = _verify(portal, admin, code=codes[0])
    assert (again.status_code, again.json()) == (401, REFUSED)


def test_an_account_without_an_authenticator_is_sent_to_the_console_first(portal, tid):
    admin = make_user(tid, "org_admin", two_step=False)
    r = _verify(portal, admin, code="123456")
    assert (r.status_code, r.json()) == (403, {
        "detail": "This account has not set up two-step sign-in yet - sign in to the "
                  "PhishAwareness console once to set it up, then sign in here.",
        "code": "set_up_first"})
    assert _apps(admin) == []
    # only the right password is told so
    wrong = _verify(portal, admin, "wrong-" + admin["password"], code="123456")
    assert (wrong.status_code, wrong.json()) == (401, REFUSED)


@pytest.mark.usefixtures("dev_mail")                 # the lock's emails: the test's own outbox (FX115)
def test_a_locked_account_gets_the_same_401_with_the_right_code(portal, tid):
    admin = make_user(tid, "org_admin")
    for _ in range(10):
        assert _verify(portal, admin, code=_wrong_code(admin)).status_code == 401
    r = _verify(portal, admin)
    assert (r.status_code, r.json()) == (401, REFUSED)
    assert _apps(admin) == [] and _wrong_codes_counted(admin) == 10
