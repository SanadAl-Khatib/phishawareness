"""Phase 9c, K5 (PLAN_PHASE9C_BUILD.md 5.4's client factory; section 12's row "the client: the address and
the key passed, 60 s / 5 s, one retry, the loggers at WARNING; built per call, no redirect, OpenTelemetry
off"; the gate's 4.2 and 4.10 (b); SR-09, SR-16, BD-20, CP-13): the one place a Claude client is built.

- The environment test: with ANTHROPIC_BASE_URL, ANTHROPIC_AUTH_TOKEN, ANTHROPIC_API_KEY, ANTHROPIC_PROFILE
  and the workload-identity variables set to dummies and a fake profile home, the mock transport sees only
  https://api.anthropic.com and exactly one credential - `Authorization: Bearer <the stored key>`, no
  `x-api-key` - and nothing of the dummies.
- ANTHROPIC_CUSTOM_HEADERS - which the SDK reads at every construction, whatever is passed, and whose headers
  would go above the credential - refuses every call before anything is read or sent (N3303).
- OpenTelemetry off, whatever ANTHROPIC_OPEN_TELEMETRY* say; no trace header.
- The fixed arguments: the address, 60 s with a 5 s connect, one retry.
- No redirect followed: a 307 to another host is an error kind, and nothing is sent there.
- Built per call and closed after it; a replaced key is the next call's, a removed one makes no call.
- A key stored under another ENCRYPTION_KEY: "cannot be read with this server's key - enter it again", nothing
  sent; no key: no call.
- The key in no log line; the start line names the variables it ignores, never their values.

Every client here is built on the tests' mock HTTP client (K2's guard fails any other), so nothing leaves this
PC; every key is a made-up value of the right form built in the test.
"""
from __future__ import annotations

import json
import logging

import anthropic
import httpx2
import pytest
from sqlalchemy import update

import app.db.base as base
from app.ai import claude, client, errors
from app.config import settings
from app.db import models as m
from app.logging_config import LOGGER_NAME
from app.tests import ai_provider_cases as cases
from app.tests.ai_provider_cases import holds_any, made_up_key, saved_row, under_another_key
from eval import claude_guard

own_key = cases.own_key                     # the shared fixture: this install's own ENCRYPTION_KEY

OPUS = "claude-opus-5-5"
ASK = {"model": OPUS, "max_tokens": 16, "messages": [{"role": "user", "content": "Hello"}]}
REPLY = {"id": "msg_test", "type": "message", "role": "assistant", "model": OPUS,
         "content": [{"type": "text", "text": "ok"}], "stop_reason": "end_turn", "stop_sequence": None,
         "usage": {"input_tokens": 1, "output_tokens": 1}}
CREDENTIAL_HEADERS = {"authorization", "x-api-key", "proxy-authorization", "cookie", "api-key"}
DUMMY = "dummy-not-a-credential"


class Mock:
    """The tests' mock HTTP client for one call (K2's guard), keeping every request it was sent."""

    def __init__(self, answer=None, **options):
        self.requests: list[httpx2.Request] = []
        self.answer = answer or (lambda request: httpx2.Response(200, json=REPLY))
        self.http = claude_guard.mock_http_client(self._handle, **options)

    def _handle(self, request):
        self.requests.append(request)
        return self.answer(request)


def claimed(request: dict = ASK) -> claude.Permit:
    """The send claude.call claims for `request` under a reservation that covers it - the factory builds a
    client only for one (K-h2, N3483)."""
    size = claude.request_bytes(request)
    with claude.permitted(max_tokens=request["max_tokens"], fallback=False, size=size):
        return claude._claim(request)


def call(key: str, mock: Mock):
    with client.built(key, mock.http, permit=claimed()) as made:
        return made.messages.create(**ASK)


def stored(key: str | None) -> None:
    """The install's row, its key `key` (saved under this server's ENCRYPTION_KEY)."""
    with base.SessionLocal() as s:
        if s.get(m.AIProvider, m.AI_PROVIDER_ROW) is None:
            s.add(m.AIProvider(id=m.AI_PROVIDER_ROW))
            s.flush()
        s.execute(update(m.AIProvider).where(m.AIProvider.id == m.AI_PROVIDER_ROW).values(api_key=key))
        s.commit()


def key_now() -> str:
    with base.SessionLocal() as s:
        return client.key_for_call(s)


@pytest.fixture
def install(own_key, fresh_db):
    """The install with its key saved; the key."""
    key = made_up_key()
    saved_row(api_key=key)
    return key


@pytest.fixture
def said(monkeypatch, caplog):
    """The start line said afresh in this test; every log line heard."""
    monkeypatch.setattr(client, "_configuration_said", False)
    monkeypatch.setattr(errors, "_said", {})
    monkeypatch.setattr(logging.getLogger(LOGGER_NAME), "propagate", True)
    caplog.set_level(logging.DEBUG)
    return caplog


# --- the environment --------------------------------------------------------------------------------------
@pytest.fixture
def dummies(monkeypatch, tmp_path):
    """Every variable the SDK reads a credential, an address or a profile from, set to a dummy; a fake profile
    home whose active profile names another address and a token."""
    home = tmp_path / "home"
    profiles = home / "Anthropic"
    (profiles / "configs").mkdir(parents=True)
    (profiles / "credentials").mkdir()
    (profiles / "configs" / "dummy-profile.json").write_text(json.dumps(
        {"base_url": "https://profile.invalid", "authentication": {"type": "user_oauth"}}), encoding="utf-8")
    (profiles / "credentials" / "dummy-profile.json").write_text(json.dumps(
        {"type": "oauth_token", "access_token": DUMMY + "-profile"}), encoding="utf-8")
    (profiles / "active_config").write_text("dummy-profile", encoding="utf-8")
    for name, value in {"ANTHROPIC_BASE_URL": "https://base-url.invalid",
                        "ANTHROPIC_AUTH_TOKEN": DUMMY + "-auth-token",
                        "ANTHROPIC_API_KEY": DUMMY + "-api-key",
                        "ANTHROPIC_PROFILE": "dummy-profile",
                        "ANTHROPIC_CONFIG_DIR": str(profiles),
                        "ANTHROPIC_IDENTITY_TOKEN": DUMMY + "-identity",
                        "ANTHROPIC_FEDERATION_RULE_ID": "fdrl_dummy",
                        "ANTHROPIC_ORGANIZATION_ID": "org_dummy",
                        "APPDATA": str(home), "HOME": str(home), "USERPROFILE": str(home)}.items():
        monkeypatch.setenv(name, value)


def test_only_the_address_and_the_stored_key_whatever_the_environment_says(install, dummies):
    mock = Mock()
    call(key_now(), mock)
    (request,) = mock.requests
    assert (request.url.scheme, request.url.host, request.url.port) == ("https", "api.anthropic.com", None)
    assert request.url.path == "/v1/messages"
    assert {name for name in request.headers if name.lower() in CREDENTIAL_HEADERS} == {"authorization"}
    assert request.headers.get_list("authorization") == [f"Bearer {install}"]        # exactly one credential
    assert "x-api-key" not in request.headers
    assert not any(DUMMY in value or "invalid" in value for value in request.headers.values())


def test_the_client_holds_the_stored_key_alone(install, dummies):
    with client.built(key_now(), Mock().http, permit=claimed()) as made:
        assert (made.api_key, made.auth_token, made.credentials) == (install, None, None)
        assert str(made.base_url).rstrip("/") == "https://api.anthropic.com"


def test_custom_headers_from_the_environment_refuse_every_call(install, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_CUSTOM_HEADERS", "x-api-key: " + DUMMY)
    with pytest.raises(errors.AIError) as refused, base.SessionLocal() as s:
        client.key_for_call(s)
    assert refused.value.kind == errors.ENVIRONMENT and not refused.value.sent
    mock = Mock()
    with pytest.raises(errors.AIError) as refused:
        call(install, mock)
    assert refused.value.kind == errors.ENVIRONMENT
    assert mock.requests == []


def test_custom_headers_refuse_before_the_key_is_read(own_key, fresh_db, monkeypatch):
    under_another_key(made_up_key())          # a key that could not be read either: the environment first
    monkeypatch.setenv("ANTHROPIC_CUSTOM_HEADERS", "x-api-key: " + DUMMY)
    with pytest.raises(errors.AIError) as refused:
        key_now()
    assert refused.value.kind == errors.ENVIRONMENT


# --- OpenTelemetry, the fixed arguments, one retry --------------------------------------------------------
def test_opentelemetry_is_off_whatever_its_variables_say(install, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_OPEN_TELEMETRY", "true")
    monkeypatch.setenv("ANTHROPIC_OPEN_TELEMETRY_TRACES_CONTENT_MODE", "content")
    monkeypatch.setenv("ANTHROPIC_OPEN_TELEMETRY_PROPAGATION", "true")
    mock = Mock()
    with client.built(install, mock.http, permit=claimed()) as made:
        assert made.open_telemetry["traces"]["enabled"] is False
        made.messages.create(**ASK)
    assert "traceparent" not in mock.requests[0].headers


def test_the_fixed_arguments(install):
    mock = Mock()
    with client.built(install, mock.http, permit=claimed()) as made:
        assert made.max_retries == 1
        assert made.timeout == anthropic.Timeout(60.0, connect=5.0)
        assert (made.base_url.scheme, made.base_url.host) == ("https", "api.anthropic.com")
        made.messages.create(**ASK)
    assert mock.requests[0].extensions["timeout"] == {"connect": 5.0, "read": 60.0, "write": 60.0,
                                                      "pool": 60.0}


def test_one_retry(install):
    mock = Mock(lambda request: httpx2.Response(
        529, json={"type": "error", "error": {"type": "overloaded_error", "message": "x"}},
        headers={"retry-after-ms": "1"}))
    with pytest.raises(anthropic.APIStatusError) as failed:
        call(install, mock)
    assert len(mock.requests) == 2                  # the first attempt and the SDK's one retry
    assert errors.from_exception(failed.value).retries_taken == 1


# --- no redirect --------------------------------------------------------------------------------------------
@pytest.mark.parametrize("status", [307, 308])
def test_a_redirect_to_another_host_is_not_followed(install, status):
    def answer(request):
        if request.url.host == "api.anthropic.com":
            return httpx2.Response(status, headers={"location": "https://elsewhere.invalid/v1/messages"})
        return httpx2.Response(200, json=REPLY)
    mock = Mock(answer)                   # the mock's own client follows redirects: the factory stops it
    assert mock.http.follow_redirects is True
    with pytest.raises(anthropic.APIStatusError) as failed:
        call(install, mock)
    assert errors.from_exception(failed.value).kind == errors.REDIRECT
    assert [request.url.host for request in mock.requests] == ["api.anthropic.com"]   # nothing sent elsewhere


def test_the_factorys_own_http_client_follows_no_redirect():
    http = client.new_http_client()
    try:
        assert isinstance(http, anthropic.DefaultHttpxClient)   # the SDK's own: its limits and timeouts
        assert http.follow_redirects is False
    finally:
        http.close()


# --- per call -----------------------------------------------------------------------------------------------
def test_built_per_call_and_closed_after_it(install):
    first, second = Mock(), Mock()
    with client.built(install, first.http, permit=claimed()) as one:
        one.messages.create(**ASK)
    assert first.http.is_closed and one.is_closed()
    with client.built(install, second.http, permit=claimed()) as two:
        two.messages.create(**ASK)
    assert two is not one and second.http.is_closed


def test_closed_after_a_failure_too(install):
    mock = Mock(lambda request: httpx2.Response(401, json={"type": "error", "error": {
        "type": "authentication_error", "message": "x"}}))
    with pytest.raises(anthropic.AuthenticationError):
        call(install, mock)
    assert mock.http.is_closed


def test_a_replaced_key_is_the_next_calls_and_a_removed_one_makes_no_call(install):
    first = Mock()
    call(key_now(), first)
    assert first.requests[0].headers["authorization"] == f"Bearer {install}"
    replaced = made_up_key(120)
    stored(replaced)
    second = Mock()
    call(key_now(), second)
    assert second.requests[0].headers.get_list("authorization") == [f"Bearer {replaced}"]
    stored(None)
    with pytest.raises(errors.AIError) as refused:
        key_now()
    assert refused.value.kind == errors.NO_KEY and not refused.value.sent


def test_no_key_without_a_row_or_with_an_empty_one(own_key, fresh_db):
    with pytest.raises(errors.AIError) as refused:
        key_now()
    assert refused.value.kind == errors.NO_KEY
    stored("")
    with pytest.raises(errors.AIError) as refused:
        key_now()
    assert refused.value.kind == errors.NO_KEY


def test_the_factory_builds_no_client_on_an_empty_key():
    mock = Mock()
    for empty in ("", None):
        with pytest.raises(errors.AIError) as refused:
            call(empty, mock)
        assert refused.value.kind == errors.NO_KEY
    assert mock.requests == []


# --- a key this server cannot read --------------------------------------------------------------------------
def test_a_key_stored_under_another_encryption_key_cannot_be_read_and_nothing_is_sent(own_key, fresh_db):
    under_another_key(made_up_key())
    with pytest.raises(errors.AIError) as refused:
        key_now()
    assert refused.value.kind == errors.KEY_UNREADABLE and not refused.value.sent
    assert "cannot be read with this server's key - enter it again" in str(refused.value)
    assert refused.value.__cause__ is None and refused.value.__suppress_context__


def test_a_key_this_servers_encryption_key_cannot_open(install, monkeypatch):
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", "not-a-fernet-key")
    with pytest.raises(errors.AIError) as refused:
        key_now()
    assert refused.value.kind == errors.KEY_UNREADABLE


def test_the_key_is_read_by_its_column_alone(install):
    with base.SessionLocal() as s:
        assert client.key_for_call(s) == install
        assert not any(isinstance(obj, m.AIProvider) for obj in s.identity_map.values())   # no row loaded


# --- the log ------------------------------------------------------------------------------------------------
def test_the_key_is_in_no_log_line(install, said, dummies):
    key = key_now()
    call(key, Mock())
    for status, type_ in ((401, "authentication_error"), (500, "api_error"), (307, None)):
        body = {"type": "error", "error": {"type": type_, "message": key}} if type_ else None
        mock = Mock(lambda request, s=status, b=body: httpx2.Response(
            s, json=b, headers={"request-id": key, "location": "https://elsewhere.invalid/"}))
        with pytest.raises(anthropic.APIStatusError) as failed:
            call(key, mock)
        errors.note(errors.from_exception(failed.value), key=key)
    under_another_key(made_up_key())
    with pytest.raises(errors.AIError):
        key_now()
    lines = [f"{r.name} {r.levelname} {r.getMessage()} {r.exc_text or ''}" for r in said.records]
    assert len(lines) >= 4                          # the start line and the three failures were said
    assert not holds_any("\n".join([*lines, said.text]), key)


def test_the_start_line_names_what_it_ignores_never_a_value(own_key, fresh_db, said, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://" + DUMMY + ".invalid")
    monkeypatch.setenv("ANTHROPIC_API_KEY", DUMMY)
    with pytest.raises(errors.AIError):
        key_now()                                  # no key yet: the line is said all the same
    with pytest.raises(errors.AIError):
        key_now()
    lines = [r.getMessage() for r in said.records if r.name.endswith(".client")]
    assert len(lines) == 1
    assert "ANTHROPIC_BASE_URL" in lines[0] and "ANTHROPIC_API_KEY" in lines[0] and "ignored" in lines[0]
    assert DUMMY not in said.text


def test_the_start_line_says_custom_headers_refuse_every_call(said, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_CUSTOM_HEADERS", "x-api-key: " + DUMMY)
    client.log_configuration()
    client.log_configuration()
    lines = [r.getMessage() for r in said.records if r.name.endswith(".client")]
    assert len(lines) == 1 and "ANTHROPIC_CUSTOM_HEADERS" in lines[0] and "refused" in lines[0]
    assert DUMMY not in said.text


def test_no_start_line_when_nothing_is_set(said):
    client.log_configuration()
    assert [r for r in said.records if r.name.endswith(".client")] == []
