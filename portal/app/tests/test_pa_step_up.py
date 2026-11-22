"""Phase 6c step 5 (P2): the portal asks PhishAwareness whether a code is its
administrator's own - POST /api/v1/auth/portal-session/step-up with that
admin's portal session token (pa_client.portal_step_up). PhishAwareness
checks it on the admin's account; the portal passes its refusal on as it
came (403 wrong_code, 429 locked + Retry-After), an ended session as ended,
anything else as "unavailable" - and never logs the token or the code.
"""
import httpx
import pytest

from app import pa_client as pa

BASE = "https://pa.example.test"
PAS = "pas_" + "t" * 43


class _Answer:
    def __init__(self, status, body=None, *, json_ok=True, headers=None):
        self.status_code, self._body, self._json_ok = status, body, json_ok
        self.headers = headers or {}

    def json(self):
        if not self._json_ok:
            raise ValueError("not JSON")
        return self._body


def _answering(monkeypatch, answer, asked=None):
    def fake_post(url, json=None, headers=None, timeout=None, verify=None):
        if asked is not None:
            asked.update(url=url, json=json, headers=headers, timeout=timeout)
        return answer
    monkeypatch.setattr(httpx, "post", fake_post)


def test_the_portal_asks_with_the_admins_own_session(monkeypatch):
    asked = {}
    _answering(monkeypatch, _Answer(200, {"status": "ok"}), asked)
    assert pa.portal_step_up(BASE, PAS, "123456", "ann@acme.test") is None
    assert asked["url"] == f"{BASE}/api/v1/auth/portal-session/step-up"
    assert asked["headers"] == {"Authorization": f"Bearer {PAS}"}
    assert asked["json"] == {"code": "123456", "at": "reset_two_step", "employee": "ann@acme.test"}
    assert asked["timeout"] is not None and 0 < asked["timeout"] <= 10


def test_the_portal_says_what_the_code_is_for(monkeypatch):
    """P10: a change of the portal's PhishAwareness connection - no employee."""
    asked = {}
    _answering(monkeypatch, _Answer(200, {"status": "ok"}), asked)
    assert pa.portal_step_up(BASE, PAS, "123456", None, at="connection") is None
    assert asked["json"] == {"code": "123456", "at": "connection", "employee": None}


def test_a_wrong_code_is_passed_on(monkeypatch):
    _answering(monkeypatch, _Answer(403, {"detail": "That code is not right.", "code": "wrong_code"}))
    with pytest.raises(pa.PAStepRefused) as refused:
        pa.portal_step_up(BASE, PAS, "000000", "ann@acme.test")
    r = refused.value
    assert (r.status, r.code, r.detail, r.retry_after, r.until) == (
        403, "wrong_code", "That code is not right.", None, None)


def test_a_locked_admin_is_passed_on_with_until_when(monkeypatch):
    _answering(monkeypatch, _Answer(429, {"detail": "Too many.", "code": "locked",
                                          "until": "2026-10-21T20:00:00Z"},
                                    headers={"Retry-After": "600"}))
    with pytest.raises(pa.PAStepRefused) as refused:
        pa.portal_step_up(BASE, PAS, "000000", None)
    r = refused.value
    assert (r.status, r.code, r.retry_after, r.until) == (429, "locked", "600", "2026-10-21T20:00:00Z")


@pytest.mark.parametrize("answer, code", [
    (_Answer(401, {"detail": "x", "code": "idle"}), "idle"),
    (_Answer(401, json_ok=False), "signed_out")])
def test_an_ended_session_says_why(monkeypatch, answer, code):
    _answering(monkeypatch, answer)
    with pytest.raises(pa.PASessionEnded) as ended:
        pa.portal_step_up(BASE, PAS, "123456", None)
    assert ended.value.code == code


@pytest.mark.parametrize("answer", [
    _Answer(500), _Answer(503, {"detail": "busy"}), _Answer(200, {"status": "no"}),
    _Answer(200, json_ok=False), _Answer(403, {"no": "code"}), _Answer(429, ["a", "list"])])
def test_no_usable_answer_is_unavailable(monkeypatch, answer):
    _answering(monkeypatch, answer)
    with pytest.raises(pa.PAUnavailable):
        pa.portal_step_up(BASE, PAS, "123456", None)


def test_no_answer_is_unavailable_and_neither_token_nor_code_is_logged(monkeypatch, caplog):
    def refuse(url, json=None, headers=None, timeout=None, verify=None):
        raise httpx.ConnectError("refused")
    monkeypatch.setattr(httpx, "post", refuse)
    with pytest.raises(pa.PAUnavailable):
        pa.portal_step_up(BASE, PAS, "424242", None)
    assert PAS not in caplog.text and "424242" not in caplog.text
