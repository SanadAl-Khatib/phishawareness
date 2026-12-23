"""An organisation whose six secrets were all saved under a key this server does not have (the final
security review, batch A; design calls N3750-N3752) - shared by the SQLite tests (test_lost_key.py) and
test_postgres.py.

`Tenant` holds six EncryptedSecret columns. Loading its row decrypted all six, so one value this server
cannot read stopped everything that only wanted the organisation's name. They are deferred in the model now:
a load of the row names none of them, and a read of one loads that one alone. The walk goes through every
route of one organisation, as its administrator and as the super administrator, for two organisations alike
but for the key of their secrets: a route that needs no secret answers both alike and decrypts none; the
others are named in NEEDS, each with what it says. A new route of an organisation is in neither: the walk
fails until it is.
"""
from __future__ import annotations

import re
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import event, inspect, text

import app.db.base as base
from app import countries, crypto
from app.config import settings
from app.db import models as m
from app.main import app
from app.tests.accounts import code_for, link_token, login, make_user, sent_mail

SECRETS = ("webhook_secret", "ingest_token", "gophish_api_key", "portal_service_token", "entra_client_secret",
           "ldap_bind_password")
# what a connection says whose saved secret this server cannot read (tenancy.unreadable_secret)
GOPHISH = "The saved GoPhish API key cannot be read with this server's key - enter it again."
ENTRA = "The saved Entra client secret cannot be read with this server's key - enter it again."
LDAP = "The saved LDAP bind password cannot be read with this server's key - enter it again."
# made-up country data (Phase 7b)
SAMPLE = Path(__file__).parent / "fixtures" / "delegated-sample.txt"
GOPHISH_REF = "71"           # the GoPhish campaign one of the organisation's is linked to


# --- the organisation ---------------------------------------------------------------------------------------
def organisation(name: str) -> str:
    """An organisation with everything a route of it reads: a company profile, the AI provider's tick, Ann
    and Bo, three campaigns (Winter with events, Spring, and one linked to GoPhish), and its own GoPhish,
    Entra and LDAP connections - all six secrets saved through the model, under this server's key. Its id."""
    now = datetime.now(timezone.utc)
    with base.SessionLocal() as s:
        tenant = m.Tenant(name=name, gophish_base_url="https://gophish.test", entra_tenant_id="directory-1",
                          entra_client_id="app-1", ldap_uri="ldaps://dc.test", ldap_bind_dn="cn=reader",
                          ldap_base_dn="dc=test", **{column: f"the {column}" for column in SECRETS})
        s.add(tenant)
        s.flush()
        s.add(m.AIProviderTenant(tenant_id=tenant.id, ticked_by="boss@accounts.test"))
        s.add(m.CompanyProfile(tenant_id=tenant.id, org_name="Acme Trading", industry="Retail",
                               sending_domain="acme.example", locale="en"))
        ann, bo = (m.Employee(tenant_id=tenant.id, full_name=who.title(), email=f"{who}@acme.example",
                              department="Finance", job_title="Clerk") for who in ("ann", "bo"))
        winter, _, linked = campaigns = [
            m.Campaign(tenant_id=tenant.id, name=title, tier=1, status=m.CampaignStatus.completed,
                       attack_vector=m.AttackVector.credential_harvest, created_at=now - timedelta(days=30))
            for title in ("Winter", "Spring", "Linked")]
        linked.external_ref = GOPHISH_REF
        s.add_all([ann, bo, *campaigns])
        s.flush()
        for person, kind in ((ann, m.EventType.clicked), (bo, m.EventType.reported)):
            s.add(m.InteractionEvent(tenant_id=tenant.id, campaign_id=winter.id, employee_id=person.id,
                                     event_type=kind, occurred_at=now - timedelta(days=29)))
        s.commit()
        return tenant.id


def lose(tid: str, columns=SECRETS) -> dict[str, str]:
    """The organisation's `columns` hold values saved under a key this server does not have - written with
    SQL, never through the model. {column: what it holds}."""
    other = Fernet(Fernet.generate_key())
    held = {c: other.encrypt(f"the {c}".encode()).decode() for c in columns}
    with base.SessionLocal() as s:
        s.execute(text(f"UPDATE tenants SET {', '.join(f'{c} = :{c}' for c in columns)} WHERE id = :id"),
                  {**held, "id": tid})
        s.commit()
    return held


def stored(tid: str) -> dict[str, str | None]:
    """What the six columns hold, as stored."""
    with base.SessionLocal() as s:
        return dict(s.execute(text(f"SELECT {', '.join(SECRETS)} FROM tenants WHERE id = :id"),
                              {"id": tid}).mappings().one())


def statements(act) -> list[str]:
    """Every statement `act` sends, on one line each."""
    seen = []

    def listen(conn, cursor, statement, parameters, context, executemany):
        seen.append(" ".join(statement.split()))
    event.listen(base.engine, "before_cursor_execute", listen)
    try:
        act()
    finally:
        event.remove(base.engine, "before_cursor_execute", listen)
    return seen


def _named(statement: str) -> set[str]:
    return {column for column in SECRETS if re.search(rf"\b{column}\b", statement)}


# --- the model ----------------------------------------------------------------------------------------------
def a_load_of_the_row_names_no_secret():
    """By its id, again after a rollback (which undoes a deferral a query asked for, not the model's),
    refreshed, by a query, through a person's `tenant`: one statement each, and none names a secret column."""
    tid = organisation("The row")
    lose(tid)
    with base.SessionLocal() as s:
        held = []

        def by_id():
            held.append(s.get(m.Tenant, tid))
            assert held[0].name == "The row"

        def again_after_a_rollback():
            s.rollback()
            assert held[0].name == "The row"

        def refreshed():
            s.refresh(held[0])

        def by_a_query():
            s.expunge_all()
            assert s.query(m.Tenant).filter_by(id=tid).one().name == "The row"

        def of_a_person():
            s.expunge_all()
            assert s.query(m.Employee).filter_by(tenant_id=tid).first().tenant.name == "The row"
        for act in (by_id, again_after_a_rollback, refreshed, by_a_query, of_a_person):
            said = [one for one in statements(act) if "FROM tenants" in one]
            assert len(said) == 1 and "tenants.name" in said[0], (act.__name__, said)
            assert _named(said[0]) == set(), (act.__name__, said[0])


def a_read_of_one_secret_loads_that_one_alone():
    """Each of the six, the other five under the lost key: its value, one statement, and that column alone."""
    tid = organisation("One secret")
    for column in SECRETS:
        with base.SessionLocal() as s:
            s.query(m.Tenant).filter_by(id=tid).update({column: f"the {column}"})
            s.commit()
        lose(tid, [c for c in SECRETS if c != column])
        with base.SessionLocal() as s:
            row, got = s.get(m.Tenant, tid), []
            said = statements(lambda: got.append(getattr(row, column)))      # noqa: B023 (called at once)
            assert got == [f"the {column}"]
            assert [_named(one) for one in said] == [{column}], said
            assert set(SECRETS) - set(inspect(row).unloaded) == {column}


# --- the walk -----------------------------------------------------------------------------------------------
API = "/api/v1/tenants/{tenant_id}"
MANAGE, SIM, PORTAL = f"{API}/manage", f"{API}/sim", f"{API}/portal"
INTEGRATION = f"{MANAGE}/integration"
# what is the organisation's own in an answer: its ids, the times, a new secret or a link's rid, an account
_OWN = [(re.compile(pattern), said) for pattern, said in (
    (r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", "ID"),
    (r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}[0-9:.]*(?:Z|[+-]\d{2}:\d{2})?", "WHEN"),
    (r"(?:rid=|pa_svc_)[\w-]+", "SECRET"), (r"[\w.]+@accounts\.test", "ACCOUNT"))]


class Walk:
    """One organisation's routes, called as one account: what each answered, and which were called."""

    def __init__(self, tid: str, role: str, name: str):
        self.tid, self.name, self.said, self.called = tid, name, [], set()
        self.client = TestClient(app, raise_server_exceptions=False, client=("10.1.2.3", 50000))
        self.account = make_user(None if role == "super_admin" else tid, role)
        self.auth = {"Authorization": f"Bearer {login(self.client, self.account)}"}
        self.client.cookies.clear()

    def alike(self, what):
        """What an answer says, without what is the organisation's own; a figure to 2 places (its age moves
        it), a list in one order (its own may hang on the ids), and not how long a draft took."""
        if isinstance(what, dict):
            return {key: self.alike(value) for key, value in what.items() if key != "elapsed_ms"}
        if isinstance(what, list):
            return sorted((self.alike(one) for one in what), key=repr)
        if isinstance(what, str):
            what = what.replace(self.name, "NAME")
            for own, said in _OWN:
                what = own.sub(said, what)
        return round(what, 2) if isinstance(what, float) else what

    def ask(self, method: str, path: str, status: int = 200, *, headers=None, compare: bool = True, **kw):
        ids = kw.pop("ids", {})
        r = self.client.request(method, path.format(tenant_id=self.tid, **ids),
                                headers=self.auth if headers is None else headers, **kw)
        assert r.status_code == status, (method, path, r.status_code, r.text)
        self.called.add((method, path))
        if compare:
            json = r.headers["content-type"].startswith("application/json")
            self.said.append((method, path, self.alike(r.json() if json else r.text.splitlines())))
        return r


def _people_and_scores(w: Walk) -> None:
    w.ask("POST", f"{API}/recompute")
    people = {e["email"].split("@")[0]: e["id"] for e in w.ask("GET", f"{MANAGE}/employees").json()}
    w.ask("GET", f"{API}/dashboard/employees")
    campaigns = {c["name"]: c["id"] for c in w.ask("GET", f"{MANAGE}/campaigns").json()}
    ann, winter = {"employee_id": people["ann"]}, campaigns["Winter"]
    for path in ("summary", "departments", "campaigns", "trend"):
        w.ask("GET", f"{API}/dashboard/{path}")
    for path in ("", "/trend", "/explanation"):
        w.ask("GET", f"{API}/dashboard/employees/{{employee_id}}{path}", ids=ann)
    w.ask("POST", f"{API}/dashboard/campaigns/seen", json={
        "campaigns": [{"campaign_id": winter, "submitted": 0}]})
    w.ask("GET", f"{API}/scoring/model")
    w.ask("POST", f"{API}/events", json={"events": [
        {"campaign_id": winter, "employee_id": people["bo"], "event_type": "opened"}]})
    row = f"campaign_id,employee_id,event_type\n{winter},{people['bo']},clicked\n"
    w.ask("POST", f"{API}/events/csv", files={"file": ("events.csv", row.encode(), "text/csv")})


def _manage(w: Walk) -> None:
    made = w.ask("POST", f"{MANAGE}/campaigns", 201, json={"name": "Autumn", "tier": 2,
                                                          "attack_vector": "credential_harvest"}).json()
    autumn = {"campaign_id": made["id"]}
    w.ask("PATCH", f"{MANAGE}/campaigns/{{campaign_id}}", ids=autumn, json={"tier": 1})
    w.ask("DELETE", f"{MANAGE}/campaigns/{{campaign_id}}", ids=autumn)
    cy = w.ask("POST", f"{MANAGE}/employees", 201, json={
        "full_name": "Cy Nash", "email": "cy@acme.example", "department": "Finance",
        "job_title": "Clerk"}).json()
    w.ask("PATCH", f"{MANAGE}/employees/{{employee_id}}", ids={"employee_id": cy["id"]},
          json={"job_title": "Lead"})
    w.ask("DELETE", f"{MANAGE}/employees/{{employee_id}}", ids={"employee_id": cy["id"]})
    rows = b"full_name,email,department,job_title\nAnn,ann@acme.example,Finance,Clerk\n"
    w.ask("POST", f"{MANAGE}/employees/import", files={"file": ("roster.csv", rows, "text/csv")})
    w.ask("GET", f"{MANAGE}/export/employees.csv")
    token = w.ask("POST", f"{MANAGE}/service-tokens", 201, json={
        "name": "a script", "scopes": ["events:write"], "code": code_for(w.account["totp_secret"])}).json()
    w.ask("GET", f"{MANAGE}/service-tokens")
    w.ask("DELETE", f"{MANAGE}/service-tokens/{{token_id}}", ids={"token_id": token["id"]})
    w.ask("GET", f"{MANAGE}/settings")
    w.ask("PATCH", f"{MANAGE}/settings", json={"aggregation": "blend", "blend_alpha": 0.4})
    w.ask("GET", INTEGRATION)
    w.ask("GET", f"{INTEGRATION}/status")
    w.ask("GET", f"{MANAGE}/sign-in-countries")
    for setting in ({"mode": "alert", "countries": ["FR"], "time_zone": "Europe/Paris"}, {"mode": "off"}):
        saved = w.ask("PUT", f"{MANAGE}/sign-in-countries", json={
            **setting, "code": code_for(w.account["totp_secret"])}).json()
        assert (saved["changed"], saved["portal_token"]) == (True, True)


def _accounts(w: Walk) -> None:
    """The organisation's accounts; an invitation's link names the organisation (routes_account)."""
    address = f"new.{uuid.uuid4().hex[:8]}@accounts.test"
    invited = w.ask("POST", f"{MANAGE}/users", 201, compare=False, json={
        "email": address, "role": "operator", "code": code_for(w.account["totp_secret"])}).json()
    w.ask("POST", f"{MANAGE}/users/{{user_id}}/resend-invite", ids={"user_id": invited["id"]}, compare=False)
    for mail in sent_mail(address):
        assert w.name in mail["body"]
    link = w.ask("POST", "/api/v1/account/link/inspect", json={"token": link_token(sent_mail(address)[0])},
                 compare=False).json()
    assert (link["email"], link["organisation"]) == (address, w.name)
    w.ask("GET", f"{MANAGE}/users", compare=False)
    helper = {"user_id": make_user(w.tid, "operator")["id"]}
    w.ask("PATCH", f"{MANAGE}/users/{{user_id}}", ids=helper, compare=False,
          json={"role": "dept_viewer", "department_scope": "Finance"})
    w.ask("POST", f"{MANAGE}/users/{{user_id}}/reset-password", ids=helper, compare=False)
    w.ask("POST", f"{MANAGE}/users/{{user_id}}/reset-two-step", ids=helper, compare=False,
          json={"code": code_for(w.account["totp_secret"])})
    w.ask("DELETE", f"{MANAGE}/users/{{user_id}}", ids=helper, compare=False)


def _local_runs(w: Walk) -> None:
    """A run from its create to its end, and one halted."""
    people = [e["id"] for e in w.ask("GET", f"{MANAGE}/employees").json()]
    w.ask("GET", f"{SIM}/context")
    for end in ("complete", "halt"):
        made = w.ask("POST", f"{SIM}/runs", 201, json={
            "name": "A check", "tier": 2, "vector": "credential_harvest", "employee_ids": people}).json()
        run = {"run_id": made["id"]}
        at = f"{SIM}/runs/{{run_id}}"
        drafted = w.ask("POST", f"{at}/draft", ids=run, json={"use": "simulated"}).json()
        drafts = [d["id"] for d in drafted["drafts"]]
        for draft in drafts:
            w.ask("POST", f"{at}/approve", ids=run, json={"draft": draft})
        w.ask("POST", f"{at}/send", ids=run, json={"authorized": True, "drafts": drafts})
        message = {**run, "message_id": w.ask("GET", f"{at}/messages", ids=run).json()[0]["id"]}
        for act in ("open", "report"):
            w.ask("POST", f"{at}/messages/{{message_id}}/{act}", ids=message, json={})
        for read in ("", "/trace", "/explanation"):
            w.ask("GET", f"{at}{read}", ids=run)
        w.ask("POST", f"{at}/{end}", ids=run)
    w.ask("GET", f"{SIM}/runs")


# every route of one organisation that needs one of its secrets: (method, path, request, status, what its
# answer says). The portal's are refused as a wrong token is; the log alone says why
WRONG_TOKEN = {"detail": "invalid or missing portal service token"}
BY = {"X-Portal-Token": "the portal_service_token"}
ALERT = {"kind": "copied_device", "email": "ann@acme.example"}
LAUNCH = {"name": "L", "template": "t", "page": "p", "smtp": "s", "group": "g", "url": "https://l.test",
          "authorized": True}
GP = f"{INTEGRATION}/gophish"
_PORTAL_CALLS = [("GET", f"{PORTAL}/employees", {}),
                 ("GET", f"{PORTAL}/employees/by-email", {"params": {"email": "ann@acme.example"}}),
                 ("POST", f"{PORTAL}/employees/{{employee_id}}/risk-floor", {"json": {"value": 35}}),
                 ("POST", f"{PORTAL}/employees/{{employee_id}}/inperson-flag", {"json": {"on": True}}),
                 ("POST", f"{PORTAL}/security-alerts", {"json": ALERT}),
                 ("POST", f"{PORTAL}/review-summary", {"json": {"entries": 1, "employees": 1}}),
                 ("GET", f"{PORTAL}/sign-in-countries", {})]
NEEDS = [
    *((method, path, {**kw, "headers": BY}, 401, WRONG_TOKEN) for method, path, kw in _PORTAL_CALLS),
    ("GET", f"{GP}/status", {}, 200, {"configured": False, "reachable": False, "api_key_set": True,
                                     "source": None, "error": GOPHISH}),
    *(("GET", f"{GP}/{what}", {}, 409, {"detail": GOPHISH})
      for what in ("campaigns", "templates", "pages", "smtp", "groups")),
    ("POST", f"{GP}/sync", {}, 409, {"detail": GOPHISH}),
    ("POST", f"{GP}/groups/from-roster", {"json": {"name": "g"}}, 409, {"detail": GOPHISH}),
    ("POST", f"{GP}/campaigns/launch", {"json": LAUNCH}, 409, {"detail": GOPHISH}),
    ("POST", f"{GP}/campaigns/{{gophish_id}}/complete", {}, 409, {"detail": GOPHISH}),
    ("DELETE", f"{GP}/campaigns/{{gophish_id}}", {}, 409, {"detail": GOPHISH}),
    ("GET", f"{INTEGRATION}/entra/status", {}, 200, {"configured": False, "ok": False, "source": None,
                                                    "client_secret_set": True, "error": ENTRA}),
    ("GET", f"{INTEGRATION}/entra/preview", {}, 502, {"detail": f"Entra: {ENTRA}"}),
    ("POST", f"{INTEGRATION}/entra/sync", {}, 502, {"detail": f"Entra: {ENTRA}"}),
    ("GET", f"{INTEGRATION}/ldap/status", {}, 200, {"configured": False, "ok": False, "source": None,
                                                   "bind_password_set": True, "error": LDAP}),
    ("GET", f"{INTEGRATION}/ldap/preview", {}, 502, {"detail": f"LDAP: {LDAP}"}),
    ("POST", f"{INTEGRATION}/ldap/sync", {}, 502, {"detail": f"LDAP: {LDAP}"}),
    # a link to a GoPhish campaign is checked with the key: not to be checked, it is taken as from an
    # organisation with no connection it may use (gophish_admin.link_check: development here)
    ("POST", f"{API}/campaigns/{{campaign_id}}/link", {"json": {"external_ref": "72"}}, 200, {}),
    # each saves what it is given - the way back (the_way_back) - and answers whether the connection works
    ("POST", f"{GP}/config", {"json": {"verify_tls": True}}, 200, {"api_key_set": True, "error": GOPHISH}),
    ("POST", f"{INTEGRATION}/entra/config", {"json": {"client_id": "app-2"}}, 200,
     {"client_id_set": True, "client_secret_set": True, "source": None}),
    ("POST", f"{INTEGRATION}/ldap/config", {"json": {"base_dn": "dc=two"}}, 200,
     {"ldap_base_dn": "dc=two", "bind_password_set": True, "source": None}),
]
# writes a new secret, reads none: held by test_integration_secret_it_cannot_read.py and the_way_back
ROTATE = ("POST", f"{INTEGRATION}/rotate")


def _of_an_organisation() -> set[tuple[str, str]]:
    """Every route of the application that names one organisation in its path."""
    return {(method.upper(), path) for path, by in app.openapi()["paths"].items() if "{tenant_id}" in path
            for method in by}


def every_route_that_needs_no_secret_answers_as_for_a_healthy_one():
    """The walk, as the organisation's administrator and as the super administrator: the two organisations are
    answered alike, route by route - and none of the values under the lost key is ever given to decrypt."""
    tag, decrypted, real = uuid.uuid4().hex[:6], [], crypto.decrypt
    names = {organisation(name): name for name in (f"Healthy {tag}", f"Lost its key {tag}")}
    healthy, lost = names
    held = set(lose(lost).values())

    def decrypt(value):
        decrypted.extend([value] if value in held else [])
        return real(value)
    said, called = {}, set()
    with mock.patch.object(crypto, "decrypt", decrypt), mock.patch.object(countries, "_table", None):
        countries.install(countries.parse(SAMPLE.read_text(encoding="ascii").splitlines()))
        for tid, name in names.items():
            for role in ("org_admin", "super_admin"):
                w = Walk(tid, role, name)
                for part in (_people_and_scores, _manage, _accounts, _local_runs):
                    part(w)
                    assert decrypted == [], (role, part.__name__)
                said[tid, role] = w.said
                called |= w.called
        boss = Walk(lost, "super_admin", names[lost])
        rows = {row["id"]: row for row in boss.ask("GET", "/api/v1/organisations", compare=False).json()}
    assert {tid: rows[tid]["name"] for tid in names} == names and decrypted == []
    for role in ("org_admin", "super_admin"):
        both = zip(said[healthy, role], said[lost, role], strict=True)
        assert [answers for answers in both if answers[0] != answers[1]] == []
    needs = {(method, path) for method, path, *_ in NEEDS}
    walked = {route for route in called if "{tenant_id}" in route[1]}
    assert walked & needs == set() and walked | needs | {ROTATE} == _of_an_organisation()


def every_route_that_needs_a_secret_says_so():
    """All six under the lost key: each route of NEEDS answers a sentence of its own, never a plain 500 - and
    nothing outside is asked (a call to a service fails the test)."""
    tid = organisation("Needs one")
    lose(tid)
    with base.SessionLocal() as s:
        ann = s.query(m.Employee.id).filter_by(tenant_id=tid, email="ann@acme.example").scalar()
        spring = s.query(m.Campaign.id).filter_by(tenant_id=tid, name="Spring").scalar()
    ids = {"employee_id": ann, "campaign_id": spring, "gophish_id": GOPHISH_REF}
    for role in ("org_admin", "super_admin"):
        w = Walk(tid, role, "Needs one")
        with nothing_outside():
            for method, path, request, status, says in NEEDS:
                answer = w.ask(method, path, status, ids=ids, **request).json()
                assert {key: answer.get(key) for key in says} == says, (role, method, path, answer)


@contextmanager
def nothing_outside():
    """No integration reaches a service: a call to one fails the test."""
    def asked(*a, **kw):
        raise AssertionError(f"a service was asked: {a} {kw}")
    at = "app.integrations"
    with (mock.patch(f"{at}.outbound.open_url", asked), mock.patch(f"{at}.entra._http", asked),
          mock.patch(f"{at}.ldap_dir._entries", asked),
          mock.patch.object(settings, "INTEGRATION_HOST_ALLOWLIST", "gophish.test,dc.test")):
        yield


CASES = [a_load_of_the_row_names_no_secret, a_read_of_one_secret_loads_that_one_alone,
         every_route_that_needs_no_secret_answers_as_for_a_healthy_one,
         every_route_that_needs_a_secret_says_so]
