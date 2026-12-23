"""The portal's admin sign-in carries the second step (Phase 6b step 6;
decision "2FA"). Administrators are PhishAwareness accounts: the portal sends
the address, the password AND the code of the admin's authenticator app (or a
recovery code) to PhishAwareness in one call (/auth/verify), which checks all
three - the portal never judges a code itself. An account that has not set
two-step sign-in up yet does that in the console; the portal says so.
"""
import httpx
import pytest

from app import db as dbm
from app import models as m
from app import pa_client as pa
from app import routes_employee

LOGIN = "/api/portal/admin/auth/login"
WHO = {"email": "ops@acme.test", "password": "x"}


def _sessions():
    with dbm.SessionLocal() as db:
        return db.query(m.PortalSession).filter_by(kind="admin").count()


# --- the route ----------------------------------------------------------------------
def test_the_code_goes_to_phishawareness_with_the_password_as_typed(client, fake_pa):
    r = client.post(LOGIN, json={**WHO, "code": " 123 456 "})
    assert r.status_code == 200, r.text
    assert fake_pa.codes == [" 123 456 "]                # PhishAwareness reads it, not the portal
    r = client.post(LOGIN, json={**WHO, "code": "abcd-efgh-jklm-npqr"})     # a recovery code
    assert r.status_code == 200 and fake_pa.codes[-1] == "abcd-efgh-jklm-npqr"


@pytest.mark.parametrize("body", [WHO, {**WHO, "code": ""}, {**WHO, "code": "1" * 65},
                                  {**WHO, "code": None}])
def test_a_sign_in_without_a_usable_code_is_not_even_asked(client, fake_pa, body):
    r = client.post(LOGIN, json=body)
    assert r.status_code == 422
    assert fake_pa.codes == [] and _sessions() == 0


def test_whatever_is_wrong_the_answer_names_all_three(client, fake_pa):
    fake_pa.refuse = pa.PAError("incorrect email, password or code")
    r = client.post(LOGIN, json={**WHO, "code": "123456"})
    assert (r.status_code, r.json()) == (401, {"detail": "incorrect email, password or code"})
    assert _sessions() == 0 and "set-cookie" not in r.headers


def test_an_account_without_two_step_sign_in_is_sent_to_the_console(client, fake_pa):
    fake_pa.refuse = pa.PASetUpFirst("two-step sign-in is not set up")
    r = client.post(LOGIN, json={**WHO, "code": "123456"})
    assert (r.status_code, r.json()) == (403, {
        "detail": "This account has not set up two-step sign-in yet. Sign in to the "
                  "PhishAwareness console once to set it up, then sign in here."})
    assert _sessions() == 0 and "set-cookie" not in r.headers
    assert fake_pa.logouts == []                         # there is no session there to end


@pytest.mark.parametrize("why, said", [
    ("role", "this PhishAwareness account is not an admin/operator"),
    ("other_organisation", "this PhishAwareness account belongs to a different organisation")])
def test_an_account_this_portal_can_never_admit_hears_why(client, fake_pa, why, said):
    """Review FX21: PhishAwareness refuses it before the code is looked at -
    the portal says why in the words it always used."""
    fake_pa.refuse = pa.PANotForThePortal(why)
    r = client.post(LOGIN, json={**WHO, "code": "123456"})
    assert (r.status_code, r.json()) == (403, {"detail": said})
    assert _sessions() == 0 and "set-cookie" not in r.headers
    assert fake_pa.logouts == []                         # PhishAwareness started no session to end


def test_when_phishawareness_cannot_answer_the_next_try_takes_a_new_code(client, fake_pa):
    """Review FX21 (P1): the code may have been used there before the answer
    was lost - typed again, an app's code would be a replay, counted wrong."""
    fake_pa.refuse = pa.PAUnavailable("PhishAwareness is unavailable")
    r = client.post(LOGIN, json={**WHO, "code": "123456"})
    assert (r.status_code, r.json()) == (503, {
        "detail": "PhishAwareness is unavailable - try again shortly, with a new code."})


# --- the call to PhishAwareness -------------------------------------------------------
class _Answer:
    def __init__(self, status_code, body):
        self.status_code, self._body = status_code, body

    def json(self):
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


def _answering(monkeypatch, status_code, body):
    sent = {}

    def post(url, data=None, headers=None, timeout=None, verify=None):
        sent.update(url=url, data=data)
        return _Answer(status_code, body)
    monkeypatch.setattr(httpx, "post", post)
    return sent


def test_the_code_is_a_field_of_the_verify_form(monkeypatch):
    sent = _answering(monkeypatch, 200, {"role": "org_admin", "tenant_id": "T1", "user_id": "U1",
                                         "session_token": "pas_" + "s" * 43})
    pa.login_verify("https://pa.example", "ops@acme.test", "hunter2", code="123456")
    assert sent == {"url": "https://pa.example/api/v1/auth/verify",
                    "data": {"username": "ops@acme.test", "password": "hunter2", "code": "123456"}}


def test_not_set_up_is_told_apart_from_a_refusal(monkeypatch):
    _answering(monkeypatch, 403, {"detail": "This account has not set up two-step sign-in yet.",
                                  "code": "set_up_first"})
    with pytest.raises(pa.PASetUpFirst):
        pa.login_verify("https://pa.example", "ops@acme.test", "hunter2", code="123456")


@pytest.mark.parametrize("why", ["role", "other_organisation"])
def test_never_admitted_is_told_apart_with_its_reason(monkeypatch, why):
    _answering(monkeypatch, 403, {"detail": "This account cannot sign in to this portal's admin pages.",
                                  "code": "not_for_the_portal", "why": why})
    with pytest.raises(pa.PANotForThePortal) as refused:
        pa.login_verify("https://pa.example", "ops@acme.test", "hunter2", code="123456")
    assert refused.value.why == why


@pytest.mark.parametrize("status_code, body", [
    (401, {"detail": "incorrect email, password or code"}),
    (403, {"detail": "not allowed"}), (403, {"detail": "x", "code": "something_else"}),
    (403, {"code": "not_for_the_portal"}), (403, {"code": "not_for_the_portal", "why": "anything"}),
    (401, {"code": "not_for_the_portal", "why": "role"}),
    (403, ValueError("not JSON")), (403, ["set_up_first"]), (401, {"code": "set_up_first"}),
    (401, {"detail": "Stopped.", "code": "needs_approval"}), (422, {"code": "needs_approval"}),
    (403, ["needs_approval"]),
    (401, {"code": "two_step_unreadable"}), (403, ["two_step_unreadable"])])
def test_every_other_refusal_is_the_one_refusal(monkeypatch, status_code, body):
    _answering(monkeypatch, status_code, body)
    with pytest.raises(pa.PAError) as refused:
        pa.login_verify("https://pa.example", "ops@acme.test", "hunter2", code="123456")
    assert type(refused.value) is pa.PAError
    assert str(refused.value) == "incorrect email, password or code"


# --- Block: a sign-in from outside the trusted countries (Phase 7b, N405) ---------------
# PhishAwareness's own sentence - it names no country (N324)
STOPPED = ("This sign-in is from outside the countries your organisation trusts. An administrator "
           "must approve it. Your administrators have been told - sign in again once they have "
           "approved it.")


@pytest.mark.parametrize("said", [STOPPED, "Stopped - in PhishAwareness's own words, whatever they are."])
def test_a_sign_in_block_stopped_is_told_so_in_phishawareness_words(client, monkeypatch, said):
    """N405: the password and the code were right, but the sign-in came from
    outside the organisation's trusted countries under Block - PhishAwareness
    started no session, used the code and told the administrators. The portal
    passes that refusal on as it came - never "incorrect email, password or
    code": nothing was incorrect, and typing them again cannot help."""
    sent = _answering(monkeypatch, 403, {"detail": said, "code": "needs_approval"})
    r = client.post(LOGIN, json={**WHO, "code": "123456"})
    assert sent["url"].endswith("/api/v1/auth/verify")               # the real call was made
    assert (r.status_code, r.json()) == (403, {"detail": said, "code": "needs_approval"})
    assert _sessions() == 0 and "set-cookie" not in r.headers


@pytest.mark.parametrize("body", [{"code": "needs_approval"}, {"code": "needs_approval", "detail": ""},
                                  {"code": "needs_approval", "detail": "   "},
                                  {"code": "needs_approval", "detail": ["a", "list"]},
                                  {"code": "needs_approval", "detail": None}])
def test_block_without_a_sentence_is_said_in_the_portals_own_words(client, monkeypatch, body):
    """No usable sentence from PhishAwareness: the portal's own words for
    Block - the ones its employees hear (routes_employee.NEEDS_APPROVAL)."""
    _answering(monkeypatch, 403, body)
    r = client.post(LOGIN, json={**WHO, "code": "123456"})
    assert (r.status_code, r.json()) == (403, {"detail": routes_employee.NEEDS_APPROVAL,
                                               "code": "needs_approval"})
    assert routes_employee.NEEDS_APPROVAL == STOPPED                  # the same words in both apps
    assert _sessions() == 0 and "set-cookie" not in r.headers


# --- an authenticator key PhishAwareness cannot read (N3760) ------------------------------
# PhishAwareness's own sentence (api/two_step.py UNREADABLE)
UNREADABLE = ("Your two-step sign-in cannot be read on this server - ask an administrator to reset it. "
              "One of your recovery codes still signs you in.")


@pytest.mark.parametrize("said", [UNREADABLE, "Unreadable - in PhishAwareness's own words, as they come."])
def test_an_unreadable_authenticator_is_said_in_phishawareness_words(client, monkeypatch, said):
    """The password was right and no code was checked: "incorrect email, password or code" sent the
    administrator round in circles, and typing them again could not help."""
    sent = _answering(monkeypatch, 403, {"detail": said, "code": "two_step_unreadable"})
    r = client.post(LOGIN, json={**WHO, "code": "123456"})
    assert sent["url"].endswith("/api/v1/auth/verify")               # the real call was made
    assert (r.status_code, r.json()) == (403, {"detail": said, "code": "two_step_unreadable"})
    assert _sessions() == 0 and "set-cookie" not in r.headers


@pytest.mark.parametrize("detail", [{}, {"detail": ""}, {"detail": "  "}, {"detail": ["a", "list"]},
                                    {"detail": None}])
def test_an_unreadable_authenticator_without_a_sentence_is_said_in_the_portals_words(client, monkeypatch,
                                                                                     detail):
    """... which are the same ones: an employee hears them for their own (two_step.UNREADABLE)."""
    _answering(monkeypatch, 403, {**detail, "code": "two_step_unreadable"})
    r = client.post(LOGIN, json={**WHO, "code": "123456"})
    assert (r.status_code, r.json()) == (403, {"detail": UNREADABLE, "code": "two_step_unreadable"})


def test_an_unreadable_authenticator_tells_no_more_than_phishawareness_says(client, monkeypatch, caplog):
    """Whatever else stands in that answer stays here; nothing is counted or ended, and the log names neither
    the account nor what was typed."""
    ended = []
    monkeypatch.setattr(pa, "portal_logout", lambda *a, **k: ended.append(a))
    _answering(monkeypatch, 403, {"detail": UNREADABLE, "code": "two_step_unreadable", "why": "role",
                                  "tries_left": 3, "until": "2027-01-01T00:00:00+00:00"})
    r = client.post(LOGIN, json={"email": WHO["email"], "password": "Kettle-Harbor-93", "code": "654321"})
    assert r.json() == {"detail": UNREADABLE, "code": "two_step_unreadable"}
    assert ended == [] and _sessions() == 0
    assert not any(typed in caplog.text for typed in (WHO["email"], "Kettle-Harbor-93", "654321"))


def test_block_is_told_apart_with_its_sentence(monkeypatch):
    _answering(monkeypatch, 403, {"detail": STOPPED, "code": "needs_approval"})
    with pytest.raises(pa.PAError) as stopped:
        pa.login_verify("https://pa.example", "ops@acme.test", "hunter2", code="123456")
    assert (type(stopped.value).__name__, stopped.value.status, stopped.value.code,
            stopped.value.detail) == ("PANeedsApproval", 403, "needs_approval", STOPPED)


def test_block_stopped_ends_nothing_at_phishawareness(client, fake_pa):
    """PhishAwareness started no session for a stopped sign-in: the portal
    has none to end there, and starts none here."""
    fake_pa.refuse = pa.PANeedsApproval(STOPPED)
    r = client.post(LOGIN, json={**WHO, "code": "123456"})
    assert (r.status_code, r.json()) == (403, {"detail": STOPPED, "code": "needs_approval"})
    assert fake_pa.logouts == [] and _sessions() == 0 and "set-cookie" not in r.headers
