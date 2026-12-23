"""The Claude guard (Phase 9c, K2): no test, evaluation run or CI job builds a real Claude client or sends.

The gate's 4.2 (`GATE1_PHASE9C.md:680-682`) and 4.10 (b); the build plan's 5.2 (CP-04) and its section 12 row
"the guard fails a test that builds a real client or would send". The guard is `eval/claude_guard.py`: the
tests' conftest installs it at its load and fails any test during which it refused something, also when the
code under test caught the refusal; the evaluation package installs the same guard at its import. These tests
hold:

- the conftest's environment: no ANTHROPIC_* variable, AI_DRAFTS "off";
- building a client is refused without the tests' mock HTTP client - every client class the SDK exports, each
  at its own constructor -, on an HTTP client with a real transport (the SDK's own, httpx2's, a mock beside a
  real one or behind a proxy), and without its key in code; the refusal comes before the SDK looks for a
  credential; a client class the SDK does not export is refused at the two base classes all clients are built
  on;
- a client on the mock with its key works, sync and async, and its one request goes to the mock's handler;
- any request through httpx2's real transports is refused, sync and async, and the SDK's own retry loop does
  not take the refusal for a network error;
- end to end, in a pytest run of its own: a test that builds a real client fails, and so does one that catches
  the refusal, or a refused request; a test on the mock passes; the shell's ANTHROPIC_* variables never reach
  a test;
- the evaluation package's import installs the same guard (a process of its own);
- CI holds no key, and its backend job runs both guarded entries.

Nothing here can leave this machine, even with the guard broken (a mutant): every request the guard must
refuse goes to 127.0.0.1 port 9, where nothing listens; the keys are dummies; and where a broken guard would
let the SDK look for a profile on disk, ANTHROPIC_CONFIG_DIR names an empty folder of the test's own.
"""
import asyncio
import os
import subprocess
import sys
from pathlib import Path

import anthropic
import httpx2
import pytest
import yaml
from anthropic._base_client import AsyncAPIClient, SyncAPIClient

from eval import claude_guard

BACKEND = Path(__file__).resolve().parents[2]
ROOT = BACKEND.parent
NOWHERE = "http://127.0.0.1:9"        # the discard port of this machine: nothing listens, nothing leaves it
KEY = "test-only-not-a-key"
REPLY = {"id": "msg_test", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
         "content": [{"type": "text", "text": "ok"}], "stop_reason": "end_turn", "stop_sequence": None,
         "usage": {"input_tokens": 1, "output_tokens": 1}}
ASK = {"model": "claude-opus-5-5", "max_tokens": 16, "messages": [{"role": "user", "content": "Hello"}]}
# The client classes anthropic 2.23.0 exports (its __init__.py, read by hand), each guarded at its constructor
CLIENT_CLASSES = ("Anthropic", "AsyncAnthropic", "AnthropicAWS", "AsyncAnthropicAWS", "AnthropicBedrock",
                  "AsyncAnthropicBedrock", "AnthropicBedrockMantle", "AsyncAnthropicBedrockMantle",
                  "AnthropicFoundry", "AsyncAnthropicFoundry", "AnthropicGoogleCloud",
                  "AsyncAnthropicGoogleCloud", "AnthropicVertex", "AsyncAnthropicVertex")


@pytest.fixture
def no_profile_on_disk(monkeypatch, tmp_path):
    """Where a broken guard would let the SDK look for a profile, it looks in an empty folder of this test's
    own - never in the profile of whoever runs the tests (%APPDATA%\\Anthropic on Windows)."""
    folder = tmp_path / "no-anthropic-profile"
    folder.mkdir()
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(folder))


def _answer(seen):
    def handler(request):
        seen.append((request.method, str(request.url)))
        return httpx2.Response(200, json=REPLY)
    return handler


def test_no_anthropic_variable_reaches_a_test_and_the_drafts_are_off():
    assert [name for name in os.environ if name.upper().startswith("ANTHROPIC_")] == []
    assert os.environ.get("AI_DRAFTS") == "off"


@pytest.mark.parametrize("name", CLIENT_CLASSES)
def test_every_client_class_of_the_sdk_is_guarded_at_its_own_constructor(name):
    assert getattr(vars(getattr(anthropic, name))["__init__"], "_claude_guard", False), name


@pytest.mark.parametrize("name", CLIENT_CLASSES)
def test_a_client_without_the_mock_is_refused(name, no_profile_on_disk):
    with claude_guard.refused():
        getattr(anthropic, name)()


SYNC_REAL = {
    "the SDK's own HTTP client": lambda: anthropic.DefaultHttpxClient(),
    "httpx2's own client": lambda: httpx2.Client(),
    "a mock beside a real transport": lambda: anthropic.DefaultHttpxClient(
        transport=httpx2.MockTransport(_answer([])), mounts={"https://": httpx2.HTTPTransport()}),
    "the mock behind a proxy": lambda: claude_guard.mock_http_client(_answer([]), proxy=NOWHERE),
}
ASYNC_REAL = {
    "the SDK's own HTTP client": lambda: anthropic.DefaultAsyncHttpxClient(),
    "httpx2's own client": lambda: httpx2.AsyncClient(),
    "the mock behind a proxy": lambda: claude_guard.mock_async_http_client(_answer([]), proxy=NOWHERE),
}


@pytest.mark.parametrize("what", SYNC_REAL)
def test_a_client_on_a_real_transport_is_refused(what):
    with SYNC_REAL[what]() as http_client, claude_guard.refused():
        anthropic.Anthropic(api_key=KEY, http_client=http_client)


def test_an_http_client_whose_transports_the_guard_cannot_see_is_refused():
    """As on an httpx2 that kept its transports elsewhere: every client refused, never one let through."""
    with claude_guard.mock_http_client(_answer([])) as http_client:
        mounts, http_client._mounts = http_client._mounts, None
        try:
            with claude_guard.refused():
                anthropic.Anthropic(api_key=KEY, http_client=http_client)
        finally:
            http_client._mounts = mounts


@pytest.mark.parametrize("what", ASYNC_REAL)
def test_an_async_client_on_a_real_transport_is_refused(what):
    async def build():
        async with ASYNC_REAL[what]() as http_client:
            with claude_guard.refused():
                anthropic.AsyncAnthropic(api_key=KEY, http_client=http_client)
    asyncio.run(build())


@pytest.mark.parametrize("credential", [{}, {"api_key": None}, {"profile": "default"}],
                         ids=["none", "a key of None", "a profile"])
def test_a_client_on_the_mock_without_its_key_in_code_is_refused(credential, no_profile_on_disk):
    with claude_guard.mock_http_client(_answer([])) as http_client, claude_guard.refused():
        anthropic.Anthropic(http_client=http_client, **credential)


@pytest.mark.parametrize("cls", [anthropic.Anthropic, anthropic.AsyncAnthropic], ids=lambda cls: cls.__name__)
def test_the_refusal_comes_before_the_sdk_looks_for_a_credential(cls, monkeypatch):
    looked = []
    monkeypatch.setattr(anthropic._client, "static_credential_from_env",
                        lambda **_: looked.append("the environment") or (None, None))
    monkeypatch.setattr(anthropic._client, "default_credentials", lambda **_: looked.append("a profile"))
    with claude_guard.refused():
        cls()
    assert looked == []


def test_a_client_class_the_sdk_does_not_export_is_refused_at_the_base_classes():
    class Bare(SyncAPIClient):
        pass

    class BareAsync(AsyncAPIClient):
        pass

    for base in (Bare, BareAsync):
        with claude_guard.refused():
            base(version="0", base_url=NOWHERE, _strict_response_validation=False)
    with claude_guard.mock_http_client(_answer([])) as http_client:     # the base asks no key: built
        Bare(version="0", base_url=NOWHERE, http_client=http_client, _strict_response_validation=False)


def test_a_client_on_the_mock_with_its_key_works():
    seen = []
    with anthropic.Anthropic(api_key=KEY, max_retries=0,
                             http_client=claude_guard.mock_http_client(_answer(seen))) as client:
        reply = client.messages.create(**ASK)
    assert reply.content[0].text == "ok"
    assert seen == [("POST", "https://api.anthropic.com/v1/messages")]


def test_an_async_client_on_the_mock_with_its_key_works():
    seen = []

    async def ask():
        http_client = claude_guard.mock_async_http_client(_answer(seen))
        async with anthropic.AsyncAnthropic(api_key=KEY, max_retries=0, http_client=http_client) as client:
            return await client.messages.create(**ASK)
    assert asyncio.run(ask()).content[0].text == "ok"
    assert seen == [("POST", "https://api.anthropic.com/v1/messages")]


def test_a_request_through_the_real_transport_is_refused_and_not_retried():
    """A client built on the mock, then given a real HTTP client: its request is refused at httpx2's
    transport, once - the SDK's retry loop (`except Exception`, two retries) does not take it for a network
    error."""
    start = len(claude_guard.refusals)
    with anthropic.Anthropic(api_key=KEY, base_url=NOWHERE, max_retries=2,
                             http_client=claude_guard.mock_http_client(_answer([]))) as client:
        client._client = anthropic.DefaultHttpxClient()          # swapped in after the build
        with claude_guard.refused():
            try:
                client.messages.create(**ASK)
            finally:
                noted = claude_guard.refusals[start:]
    assert len(noted) == 1 and noted[0].startswith("POST http://127.0.0.1:9 "), noted


def test_a_plain_httpx2_request_is_refused():
    with claude_guard.refused():
        httpx2.get(NOWHERE)


def test_an_async_httpx2_request_is_refused():
    async def send():
        async with httpx2.AsyncClient() as client:
            with claude_guard.refused():
                await client.get(NOWHERE)
    asyncio.run(send())


def test_installing_it_again_changes_nothing():
    guarded = [(cls, name, vars(cls)[name]) for cls, name in (
        (anthropic.Anthropic, "__init__"), (anthropic.AsyncAnthropic, "__init__"),
        (SyncAPIClient, "__init__"), (AsyncAPIClient, "__init__"), (httpx2.HTTPTransport, "handle_request"),
        (httpx2.AsyncHTTPTransport, "handle_async_request"))]
    claude_guard.install()
    assert [(cls, name, vars(cls)[name]) for cls, name, _ in guarded] == guarded
    assert all(getattr(function, "_claude_guard", False) for _, _, function in guarded)


def test_refused_asks_for_a_refusal():
    """The guard's own tests cannot pass with nothing refused."""
    with pytest.raises(AssertionError, match="let it through"):
        with claude_guard.refused():
            pass


PROBE = f'''
import os

import anthropic
import httpx2

from eval import claude_guard

REPLY = {REPLY!r}
ASK = {ASK!r}


def test_builds_a_real_client():
    anthropic.Anthropic(api_key={KEY!r})


def test_catches_the_refused_client():
    try:
        anthropic.Anthropic(api_key={KEY!r})
    except BaseException:
        pass


def test_catches_the_refused_request():
    try:
        httpx2.get({NOWHERE!r})
    except BaseException:
        pass


def test_on_the_mock():
    answer = claude_guard.mock_http_client(lambda request: httpx2.Response(200, json=REPLY))
    with anthropic.Anthropic(api_key={KEY!r}, max_retries=0, http_client=answer) as client:
        assert client.messages.create(**ASK).content[0].text == "ok"


def test_the_shells_variables_are_gone():
    assert [name for name in os.environ if name.upper().startswith("ANTHROPIC_")] == []
    assert os.environ.get("AI_DRAFTS") == "off"
'''
# what the probes' shell brings: a key, an address and the SDK's debug log (dummies), and the drafts on
SHELL = {"ANTHROPIC_API_KEY": KEY, "ANTHROPIC_BASE_URL": NOWHERE, "ANTHROPIC_LOG": "debug", "AI_DRAFTS": "on"}


def test_the_guard_fails_a_test_that_builds_a_real_client_or_would_send(tmp_path):
    """The tests' conftest (loaded as a plugin, as in test_a_test_run_never_uses_a_database_named_in_the_
    environment.py) in a pytest run of its own, on a probe file of five tests."""
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tmp_path / "test_probe.py").write_text(PROBE, encoding="utf-8")
    run = subprocess.run(
        [sys.executable, "-m", "pytest", str(tmp_path / "test_probe.py"), "-p", "app.tests.conftest",
         "-c", str(tmp_path / "pytest.ini"), "--rootdir", str(tmp_path), "-q", "-rA",
         "-p", "no:cacheprovider", f"--basetemp={tmp_path / 'basetemp'}"],
        cwd=BACKEND, env={**os.environ, **SHELL}, capture_output=True, text=True, timeout=300)
    outcomes = {}         # each probe test's outcomes in the short summary (its path told from pytest's cwd)
    for line in run.stdout.splitlines():
        word, _, rest = line.partition(" ")
        if word in ("PASSED", "FAILED", "ERROR") and "test_probe.py::" in rest:
            outcomes.setdefault(rest.split("test_probe.py::", 1)[1].split(" ")[0], set()).add(word)
    assert outcomes == {
        "test_builds_a_real_client": {"FAILED", "ERROR"},
        "test_catches_the_refused_client": {"PASSED", "ERROR"},
        "test_catches_the_refused_request": {"PASSED", "ERROR"},
        "test_on_the_mock": {"PASSED"},
        "test_the_shells_variables_are_gone": {"PASSED"},
    }, run.stdout[-4000:] + run.stderr[-2000:]
    assert run.returncode == 1


EVAL_PROBE = f'''
import os

import eval  # what every entry of the evaluation does first: scripts/run_eval.py, python -m eval.<module>
from eval import claude_guard

print("left:", sorted(name for name in os.environ if name.upper().startswith("ANTHROPIC_")))
print("drafts:", os.environ.get("AI_DRAFTS"))
import anthropic  # noqa: E402
import httpx2  # noqa: E402

for build in (lambda: anthropic.Anthropic(api_key={KEY!r}), lambda: httpx2.get({NOWHERE!r})):
    try:
        build()
    except claude_guard.Refused:
        print("refused")
anthropic.Anthropic(api_key={KEY!r})
'''


def test_the_evaluation_package_installs_the_same_guard():
    run = subprocess.run([sys.executable, "-c", EVAL_PROBE], cwd=BACKEND, env={**os.environ, **SHELL},
                         capture_output=True, text=True, timeout=300)
    told = run.stdout + run.stderr
    assert run.stdout.splitlines() == ["left: []", "drafts: off", "refused", "refused"], told
    assert run.returncode == 1 and "Refused" in run.stderr, run.stderr[-2000:]


def _env_names(node):
    """Every variable name an `env:` mapping of the workflow sets, at any depth (the workflow, a job, a step,
    a service)."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "env" and isinstance(value, dict):
                yield from value
            yield from _env_names(value)
    elif isinstance(node, list):
        for item in node:
            yield from _env_names(item)


def test_ci_holds_no_key_and_runs_both_guarded_entries():
    """CI gives no job an ANTHROPIC_* variable or any secret (a secret given to CI is a reviewed change of
    this test), and its backend job runs, from backend/, the suite - under the conftest's guard - and the
    evaluation gate - under the evaluation package's."""
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    workflow = yaml.safe_load(text)
    names = list(_env_names(workflow))
    assert names and [name for name in names if name.upper().startswith("ANTHROPIC")] == []
    assert "secrets." not in text
    backend = workflow["jobs"]["backend"]
    commands = [line.strip() for step in backend["steps"] for line in step.get("run", "").splitlines()]
    assert backend["defaults"]["run"]["working-directory"] == "backend"
    assert any(command.startswith("python -m pytest app/tests") for command in commands), commands
    assert "python scripts/run_eval.py" in commands, commands
