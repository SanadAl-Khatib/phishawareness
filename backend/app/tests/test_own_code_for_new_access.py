"""An invitation, a new organisation, a service token and a new secret need a code of the administrator's
OWN authenticator (the user's word at the final security review's gate, 23 December 2026; design calls N3900
to N3905).

Until then a signed-in session was enough: whoever had stolen one could invite an address of their own, make
a token for a year or copy the portal's new service token, and each of these outlives the session. It is the
step-up that a reset of two-step sign-in (Phase 6b) and the Claude key (Phase 9c) ask for. It comes after
everything else that can refuse the request, so that such a refusal leaves the code good.

Not behind a code, on purpose: an invitation sent again (to an address that a code has confirmed), a password
reset (it goes to the account's own address), a token revoked, the first set-up. A higher role needs one too,
since the same day: test_own_code_for_a_higher_role.py.
"""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import text

import app.db.base as base
from app.accounts import mfa, sessions, totp
from app.api import ratelimit, two_step
from app.config import settings
from app.db import models as m
from app.mail import mailer
from app.main import app
from app.tests.accounts import (
    make_user,
    recovery_codes_for,
    sent_mail,
    sign_in,
    slow_link_issue,
    taken_meanwhile,
)

WRONG = {"detail": "That code is not right. Type the code your authenticator app shows now.",
         "code": "wrong_code"}
MIN = timedelta(minutes=1)

# what each of the four asks: (who asks here, the address, the body without the code, the answer's status,
# what the code is asked for, whom or what a refused try names)
FOUR = {
    "invitation": ("boss", "/api/v1/tenants/{tid}/manage/users",
                   {"email": "ann@northwind.test", "role": "operator"},
                   201, "invite_user", {"email": "ann@northwind.test", "organisation": "{tid}"}),
    "organisation": ("root", "/api/v1/organisations",
                     {"name": "Fabrikam", "admin_email": "kim@fabrikam.test"},
                     201, "create_organisation", {"name": "Fabrikam", "admin_email": "kim@fabrikam.test"}),
    "service token": ("boss", "/api/v1/tenants/{tid}/manage/service-tokens",
                      {"name": "nightly", "scopes": ["events:write"]},
                      201, "create_service_token", {"name": "nightly", "organisation": "{tid}"}),
    "secret": ("boss", "/api/v1/tenants/{tid}/manage/integration/rotate", {"field": "portal_service_token"},
               200, "rotate_secret", {"field": "portal_service_token", "organisation": "{tid}"}),
}
four = pytest.mark.parametrize("what", list(FOUR))


@pytest.fixture
def clock(monkeypatch):
    now = [datetime(2026, 12, 23, 9, 0, 15, tzinfo=timezone.utc)]
    monkeypatch.setattr(sessions, "_now", lambda: now[0])
    monkeypatch.setattr(mfa, "_now", lambda: now[0])
    monkeypatch.setattr(totp, "_time", lambda: now[0].timestamp())
    return now


@pytest.fixture
def org(fresh_db, dev_mail, clock):
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Northwind")
        s.add(tenant)
        s.commit()
        tid = tenant.id
    return SimpleNamespace(tid=tid, engine=fresh_db, clock=clock, boss=make_user(tid, "org_admin"),
                           root=make_user(None, "super_admin"), op=make_user(tid, "operator"))


def _filled(value, tid):
    """`value` with this organisation's id where the table above has {tid}."""
    if isinstance(value, dict):
        return {key: _filled(item, tid) for key, item in value.items()}
    return value.replace("{tid}", tid) if isinstance(value, str) else value


class Asker:
    """The administrator of `what` (or `who`), signed in, and the request of `what`."""

    def __init__(self, org, what, who=None):
        name, url, body, self.done, self.at, about = FOUR[what]
        self.org, self.user = org, getattr(org, who or name)
        self.url, self.body, self.about = _filled(url, org.tid), dict(body), _filled(about, org.tid)
        self.browser = TestClient(app, raise_server_exceptions=False)
        org.clock[0] += timedelta(seconds=30)
        sign_in(self.browser, self.user["email"], self.user["password"])

    def code(self):
        """What the administrator's authenticator shows, one step later (each code works once)."""
        self.org.clock[0] += timedelta(seconds=30)
        return totp.code_at(self.user["totp_secret"], totp.step_at())

    def wrong(self):
        shown = {totp.code_at(self.user["totp_secret"], totp.step_at() + n) for n in range(-1, 14)}
        return next(code for code in ("000000", "111111", "222222") if code not in shown)

    def ask(self, code=..., url=None, **change):
        body = {**self.body, **change, **({} if code is ... else {"code": code})}
        return self.browser.post(url or self.url, content=json.dumps(body),      # half a character too
                                 headers={"X-CSRF-Token": self.browser.cookies["pa_csrf"],
                                          "Content-Type": "application/json"})

    def misses(self):
        with base.SessionLocal() as s:
            return s.query(m.UserTotp).filter_by(user_id=self.user["id"]).one().failed_count

    def refused(self):
        with base.SessionLocal() as s:
            return [(a.tenant_id, a.actor, a.detail)
                    for a in s.query(m.AuditLog).filter_by(action="step_up_refused")]


def _made(org):
    """Everything one of the four could have made or sent."""
    with base.SessionLocal() as s:
        rows = {t.__tablename__: sorted(str(row) for row in s.execute(t.__table__.select()))
                for t in (m.User, m.AccountLink, m.ServiceToken)}
        rows["tenants"] = sorted(str(row) for row in s.execute(text(
            "SELECT id, name, webhook_secret, ingest_token, portal_service_token FROM tenants")))
        rows["audit"] = s.query(m.AuditLog).filter(m.AuditLog.action.in_(
            [asked[4] for asked in FOUR.values()])).count()
    return rows | {"mail": len(sent_mail())}


# --- the code ---------------------------------------------------------------------------------------------
@four
def test_the_right_code_does_it_and_is_used_up(org, what):
    asker, before = Asker(org, what), _made(org)
    code = asker.code()
    r = asker.ask(code)
    assert r.status_code == asker.done, r.text
    assert _made(org) != before and asker.misses() == 0 and asker.refused() == []
    # each code once: the same one makes nothing more
    after = _made(org)
    changed = {"invitation": {"email": "bea@northwind.test"}, "organisation": {
        "name": "Contoso", "admin_email": "lee@contoso.test"}}.get(what, {})
    r = asker.ask(code, **changed)
    assert (r.status_code, r.json()) == (403, WRONG)
    assert _made(org) == after and asker.misses() == 1


@four
@pytest.mark.parametrize("typed", [{}, {"code": ""}, {"code": None}, {"code": "1" * 65}],
                         ids=["no code", "empty", "null", "too long"])
def test_without_a_code_nothing_is_made_or_counted(org, what, typed):
    asker, before = Asker(org, what), _made(org)
    r = asker.ask(**typed)
    assert r.status_code == 422, r.text
    assert [error["loc"] for error in r.json()["detail"]] == [["body", "code"]]
    assert _made(org) == before and asker.misses() == 0 and asker.refused() == []


@four
def test_a_wrong_code_makes_nothing_counts_and_is_on_the_record(org, what):
    asker, before = Asker(org, what), _made(org)
    r = asker.ask(asker.wrong())
    assert (r.status_code, r.json()) == (403, WRONG)
    assert _made(org) == before and asker.misses() == 1
    of = None if asker.user is org.root else org.tid            # the asker's own organisation
    assert asker.refused() == [(of, asker.user["email"], {"at": asker.at, **asker.about})]
    assert asker.browser.get("/api/v1/auth/session").status_code == 200       # still signed in
    assert asker.ask(asker.code()).status_code == asker.done


@four
def test_neither_the_sign_ins_own_code_nor_a_recovery_code_is_one(org, what):
    asker = Asker(org, what)
    before, spare = _made(org), recovery_codes_for(asker.user)
    for code in (totp.code_at(asker.user["totp_secret"], totp.step_at()), spare[0]):
        r = asker.ask(code)
        assert (r.status_code, r.json()) == (403, WRONG)
    assert _made(org) == before and asker.misses() == 2
    with base.SessionLocal() as s:                   # the recovery code is not used up
        assert mfa.recovery_codes_left(s, asker.user["id"]) == 10


@four
def test_ten_wrong_codes_lock_and_a_right_one_does_nothing_then(org, what):
    asker, before = Asker(org, what), _made(org)
    wrong = asker.wrong()
    for _ in range(9):
        assert asker.ask(wrong).status_code == 403
    until = (org.clock[0] + 15 * MIN).isoformat()
    tenth = asker.ask(wrong)
    assert (tenth.status_code, tenth.json()["code"], tenth.json()["until"], tenth.headers["Retry-After"]) == (
        429, "locked", until, "900")
    assert mailer.wait_until_sent()
    assert len(sent_mail(asker.user["email"])) == 1                           # the person is told
    mails = len(sent_mail())
    right = asker.ask(asker.code())
    assert (right.status_code, right.json()["code"]) == (429, "locked")
    assert _made(org) == before | {"mail": mails}
    with base.SessionLocal() as s:
        [lock] = s.query(m.AuditLog).filter_by(action="two_step_locked")
        assert lock.detail == {"at": asker.at, "until": until, **asker.about}


@pytest.mark.parametrize("why", ["a NUL in it", "the database refuses it"])
@four
def test_a_wrong_code_counts_even_when_its_row_cannot_be_written(org, what, why, monkeypatch):
    """The refused try and the lock go on the record beside the count, in one transaction: a text the
    database takes no row for undid the count too, and codes could be tried without end (N3907)."""
    asker, before = Asker(org, what), _made(org)
    logged, real = [], two_step.record
    monkeypatch.setattr(two_step.log, "exception", lambda *a, **k: logged.append(a[0] % a[1:]))
    if why == "a NUL in it":
        monkeypatch.setattr(two_step, "record", lambda *a, **k: real(*a, **{**k, "why": "\x00"}))
    else:
        with base.SessionLocal() as s:
            s.execute(text("CREATE TRIGGER no_row BEFORE INSERT ON audit_log WHEN NEW.action IN "
                           "('step_up_refused', 'two_step_locked') BEGIN SELECT RAISE(ABORT, 'no'); END"))
            s.commit()
    wrong = asker.wrong()
    for n in range(1, 10):
        r = asker.ask(wrong)
        assert (r.status_code, r.json(), asker.misses()) == (403, WRONG, n)
    r = asker.ask(wrong)
    assert (r.status_code, r.json()["code"]) == (429, "locked")
    assert mailer.wait_until_sent() and len(sent_mail(asker.user["email"])) == 1      # the person is told
    assert _made(org) == before | {"mail": len(sent_mail())} and asker.refused() == []
    # the server's log has what the record has not
    assert [line.split(":")[0] for line in logged] == ["step_up_refused"] * 9 + ["two_step_locked"]
    assert all(asker.user["id"] in line for line in logged)


@four
def test_an_authenticator_key_this_server_cannot_read_is_said_so(org, what):
    asker, before = Asker(org, what), _made(org)
    held = Fernet(Fernet.generate_key()).encrypt(b"JBSWY3DPEHPK3PXP").decode()
    with base.SessionLocal() as s:
        s.execute(text("UPDATE user_totp SET secret = :v WHERE user_id = :u"),
                  {"v": held, "u": asker.user["id"]})
        s.commit()
    r = asker.ask("123456")
    assert (r.status_code, r.json()["code"]) == (403, "two_step_unreadable")
    assert _made(org) == before and asker.refused() == []


# --- what else refuses the request comes first: the code is still good ----------------------------------
@pytest.mark.parametrize("what, status, change", [
    ("invitation", 403, {"role": "org_admin"}), ("invitation", 403, {"role": "super_admin"}),
    ("invitation", 409, {"email": "Root@PA.test"}), ("invitation", 422, {"email": "not-an-address"}),
    ("invitation", 422, {"role": "dept_viewer"}), ("invitation", 422, {"role": "boss"}),
    ("organisation", 409, {"name": " NORTHWIND"}), ("organisation", 409, {"admin_email": "Root@PA.test"}),
    ("organisation", 422, {"admin_email": "not-an-address"}), ("organisation", 422, {"name": " "}),
    ("service token", 422, {"scopes": ["everything"]}), ("service token", 422, {"expires_in_days": 366}),
    ("secret", 422, {"field": "gophish_api_key"}),
], ids=str)
def test_another_refusal_comes_first_and_leaves_the_code_good(org, what, status, change):
    make_user(None, "super_admin", email="root@pa.test")
    asker, before = Asker(org, what), _made(org)
    code = asker.code()
    r = asker.ask(code, **change)
    assert r.status_code == status and "wrong_code" not in r.text, r.text
    assert asker.ask(asker.wrong(), **change).status_code == status           # a wrong one is not looked at
    assert _made(org) == before and asker.misses() == 0 and asker.refused() == []
    assert asker.ask(code).status_code == asker.done


@pytest.mark.parametrize("what", ["organisation", "service token"])
@pytest.mark.parametrize("name", ["night\x00ly", "night\x1bly", "night\u200bly", "night\ud800ly"], ids=ascii)
def test_a_name_that_no_audit_row_could_hold_is_refused_before_the_code(org, what, name):
    """A refused code's row has the name in it (N3907): a NUL, or half a character, is the field's 422."""
    asker, before = Asker(org, what), _made(org)
    code = asker.code()
    for typed in (asker.wrong(), code):
        r = asker.ask(typed, name=name)
        assert r.status_code == 422, r.text
        assert [error["loc"] for error in r.json()["detail"]] == [["body", "name"]]
    assert _made(org) == before and asker.misses() == 0 and asker.refused() == []
    assert asker.ask(code).status_code == asker.done


NO_EMAIL = {                               # settings no message can go with, and what the answer says of them
    "no mail server": ({"ENV": "staging", "SMTP_HOST": "", "CONSOLE_URL": "https://console.example.test"},
                       "SMTP_HOST is not set"),
    "an unknown SMTP_TLS": ({"SMTP_HOST": "smtp.example.test", "SMTP_TLS": "tls1.3"}, "SMTP_TLS must be"),
    "no TLS to another machine": ({"SMTP_HOST": "smtp.example.test", "SMTP_TLS": "none"}, "SMTP_TLS=none"),
    "no SMTP_FROM": ({"SMTP_HOST": "smtp.example.test", "SMTP_FROM": ""}, "SMTP_FROM must be"),
    "no such SMTP_CA_FILE": ({"SMTP_HOST": "smtp.example.test", "SMTP_FROM": "pa@example.test",
                              "SMTP_CA_FILE": "no-such-file.pem"}, "SMTP_CA_FILE"),
}


@pytest.mark.parametrize("what", ["invitation", "organisation"])
@pytest.mark.parametrize("how", list(NO_EMAIL))
def test_where_no_email_can_be_sent_the_code_stays_good(org, what, how, monkeypatch):
    """The request could never succeed, whatever the code (N3908). A mail server that refuses the message is
    another matter: that is known only once the code is used."""
    asker, before = Asker(org, what), _made(org)
    code, (values, said) = asker.code(), NO_EMAIL[how]
    with monkeypatch.context() as wrong:
        for name, value in values.items():
            wrong.setattr(settings, name, value)
        for typed in (code, asker.wrong()):
            r = asker.ask(typed)
            assert r.status_code == 503, r.text
            assert "could not be sent: this server cannot send email yet (" + said in r.json()["detail"]
            assert r.json()["detail"].endswith("). Nothing was created.")
    assert _made(org) == before and asker.misses() == 0 and asker.refused() == []
    assert asker.ask(code).status_code == asker.done


@pytest.mark.parametrize("what", ["invitation", "service token", "secret"])
def test_an_organisation_that_does_not_exist_or_is_not_theirs_leaves_the_code_good(org, what):
    for who, tid, status in (("root", "no-such-organisation", 404), ("boss", "no-such-organisation", 403),
                             ("op", org.tid, 403)):
        asker = Asker(org, what, who)
        code = asker.code()
        r = asker.ask(code, url=asker.url.replace(org.tid, tid))
        assert r.status_code == status and set(r.json()) == {"detail"}, r.text
        assert asker.misses() == 0 and asker.refused() == []
        with base.SessionLocal() as s:                                        # not used up
            assert mfa.check(s, asker.user["id"], code) == mfa.BY_APP


def test_only_the_super_administrator_makes_an_organisation_whatever_the_code(org):
    asker = Asker(org, "organisation", "boss")
    r = asker.ask(asker.code())
    assert r.status_code == 403 and set(r.json()) == {"detail"} and asker.misses() == 0


@pytest.mark.parametrize("what, email", [("invitation", "Ann@Northwind.test"),
                                         ("organisation", "Kim@Fabrikam.test")])
def test_an_address_taken_after_the_code_was_checked_gives_the_code_back(org, what, email):
    """Postgres: another administrator's account is saved between the look and this one's (the lock is on the
    person who asks) - 409, and all of it is taken back, the code's use too."""
    asker, before = Asker(org, what), _made(org)
    code = asker.code()
    with taken_meanwhile(email, tenant_id=org.tid, inside=True) as taken:
        r = asker.ask(code)
    assert taken and (r.status_code, r.json()) == (409, {"detail": "That address already has an account."})
    assert _made(org) == before
    assert asker.ask(code).status_code == asker.done


@pytest.mark.parametrize("what", ["invitation", "organisation"])
def test_a_link_that_cannot_be_written_gives_the_code_back(org, what, monkeypatch):
    asker, before = Asker(org, what), _made(org)
    code = asker.code()
    with monkeypatch.context() as wrong:
        wrong.setattr(settings, "CONSOLE_URL", "console.example.test")
        r = asker.ask(code)
    assert r.status_code == 503 and "CONSOLE_URL" in r.json()["detail"]
    assert _made(org) == before
    assert asker.ask(code).status_code == asker.done


@four
def test_a_busy_database_is_said_so_and_the_code_is_still_good(org, what, monkeypatch):
    """A roster import holds SQLite's write lock for its whole run: 503 after a sign-in's wait."""
    asker, before = Asker(org, what), _made(org)
    code = asker.code()
    with monkeypatch.context() as short, org.engine.connect() as holder:
        short.setattr(two_step, "SIGN_IN_WAIT_MS", 300)
        holder.exec_driver_sql("BEGIN IMMEDIATE")
        r = asker.ask(code)
        holder.exec_driver_sql("ROLLBACK")
    assert (r.status_code, r.headers.get("Retry-After"), r.json()) == (
        503, "5", {"detail": "The server is busy - try again in a moment."})
    assert _made(org) == before and asker.misses() == 0
    assert asker.ask(code).status_code == asker.done


def test_the_same_invitation_sent_twice_is_refused_for_its_address_not_for_its_code(org):
    """A double click: the second finds the account there; its code, used by the first, is not looked at."""
    asker = Asker(org, "invitation")
    code = asker.code()
    assert asker.ask(code).status_code == 201
    r = asker.ask(code)
    assert (r.status_code, r.json()) == (409, {"detail": "That address already has an account."})
    assert asker.misses() == 0


def test_a_double_click_makes_one_account_and_counts_no_wrong_code(org, monkeypatch):
    """The two at the same moment: the second waits for the first BEFORE it looks at the address (N3901)."""
    asker = Asker(org, "invitation")
    code = asker.code()
    slow_link_issue(monkeypatch)
    with ThreadPoolExecutor(max_workers=2) as pool:
        answers = list(pool.map(lambda _: asker.ask(code).status_code, range(2)))
    assert sorted(answers) == [201, 409] and asker.misses() == 0


# --- which routes ask for a code ---------------------------------------------------------------------------
MANAGE = "/api/v1/tenants/{tenant_id}/manage"
ASK_FOR_A_CODE = {
    # signing in, one's own two-step sign-in, going on from a new network, the first set-up's code
    "POST /api/v1/auth/login/code", "POST /api/v1/auth/totp/confirm", "POST /api/v1/auth/verify",
    "POST /api/v1/auth/two-step/recovery-codes", "POST /api/v1/auth/two-step/replace/start",
    "POST /api/v1/auth/two-step/replace/confirm", "POST /api/v1/auth/session/confirm", "POST /api/v1/setup",
    # the portal asks for its administrator's
    "POST /api/v1/auth/portal-session/step-up",
    # what a stolen session must not do
    f"POST {MANAGE}/users", "POST /api/v1/organisations", f"POST {MANAGE}/service-tokens",
    f"POST {MANAGE}/integration/rotate", f"POST {MANAGE}/users/{{user_id}}/reset-two-step",
    f"PATCH {MANAGE}/users/{{user_id}}",
    f"PUT {MANAGE}/sign-in-countries", "POST /api/v1/review/{entry_id}/allow",
    "PUT /api/v1/ai-provider", "POST /api/v1/ai-provider/key/remove",
}
NOT_ALWAYS = {                              # asked for in some cases alone: the route's own text says which
    "POST /api/v1/auth/verify", "POST /api/v1/review/{entry_id}/allow", "PUT /api/v1/ai-provider",
    f"PATCH {MANAGE}/users/{{user_id}}"}


def test_exactly_these_routes_take_a_code():
    """Every route the app describes, by its body: a new one that takes a code - or one of these that stops
    asking for it - is a decision, written here. An invitation sent again, a password reset and a token
    revoked take none."""
    spec = app.openapi()
    takes, always = set(), set()
    for path, methods in spec["paths"].items():
        for method, route in methods.items():
            for body in route.get("requestBody", {}).get("content", {}).values():
                fields = body["schema"]
                if "$ref" in fields:
                    fields = spec["components"]["schemas"][fields["$ref"].rsplit("/", 1)[1]]
                if "code" in fields.get("properties", {}):
                    takes.add(f"{method.upper()} {path}")
                    if "code" in fields.get("required", []):
                        always.add(f"{method.upper()} {path}")
    assert takes == ASK_FOR_A_CODE and always == ASK_FOR_A_CODE - NOT_ALWAYS
    for without in (f"POST {MANAGE}/users/{{user_id}}/resend-invite",
                    f"POST {MANAGE}/users/{{user_id}}/reset-password",
                    f"DELETE {MANAGE}/service-tokens/{{token_id}}"):
        method, path = without.split(" ")
        assert method.lower() in spec["paths"][path], without              # there, and not in the list above


def test_the_four_say_what_their_429_is():
    """The limit per address is for signing in and what outsiders reach, never for these four (N3909)."""
    paths = app.openapi()["paths"]
    for route in (f"{MANAGE}/users", "/api/v1/organisations", f"{MANAGE}/service-tokens",
                  f"{MANAGE}/integration/rotate", f"{MANAGE}/users/{{user_id}}/reset-two-step"):
        assert not any(route.startswith(prefix) for prefix, _, _ in ratelimit.GROUPS)
        assert paths[route]["post"]["responses"]["429"]["description"] == (
            "Too many wrong codes for YOUR account (`locked`, with `until`).")


# --- the guides ------------------------------------------------------------------------------------------
FIELD = "**Code from your own authenticator app**"        # as the console's forms and its dialog call it


@pytest.mark.parametrize("guide, said", [
    ("docs/Administration.md", f"administrator's email address, and under {FIELD} the code your app shows "
                               "now. 3. Press **Create and invite**."),
    ("docs/Administration.md", f"the code your app shows under {FIELD}; **Send invitation** |"),
    ("docs/Administration.md", "(**Generate**, later **Rotate**), take the code your authenticator app"),
    ("docs/Administration.md", "portal service token, each with a code of your own app;"),
    ("docs/INTEGRATIONS_GUIDE.md", "A new secret, and a service token for scripts, also need the code from "
                                   "the administrator's own authenticator app;"),
    ("docs/GoPhish_Integration.md", "**Generate**, and type the code your authenticator app shows under "
                                    f"{FIELD}."),
    ("docs/GoPhish_Integration.md", '"expires_in_days": 365, "code": "<6 digits>"}`'),
    ("docs/GoPhish_Runbook.md", '"Webhook signing secret", type the code your authenticator app shows,'),
    ("docs/GoPhish_Runbook.md", "press **Generate** and type the code your authenticator app shows. Before"),
    ("instrumentation/README.md", '"Beacon ingest token" and type the code your authenticator app shows.'),
    ("docs/PORTAL_GUIDE.md", "Either asks for the code the administrator's own authenticator app shows."),
    ("docs/PORTAL_GUIDE.md", "(Manage, Integration), types the code their authenticator app shows, pastes"),
    ("docs/PORTAL_GUIDE.md", '"Portal service token" and type the code your authenticator app shows. Paste'),
    ("README.md", "Five more requests take that code, in the field `code`,"),
])
def test_a_guide_says_that_the_code_is_typed_where_a_reader_makes_one(guide, said):
    text = (Path(__file__).resolve().parents[3] / guide).read_text(encoding="utf-8")
    assert said in " ".join(text.split())
