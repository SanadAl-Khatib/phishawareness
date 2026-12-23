"""The Claude SDK the backend installs (Phase 9c, K1): `anthropic`, one major pinned - 2 - on httpx2.

Decision 13: the backend talks to Claude through the official SDK, pinned to one major (2.x is the newest),
so `backend/requirements.in` says `anthropic>=2.23,<3`. The SDK sends its requests through httpx2, the
maintained fork of httpx that anthropic 1.x and 2.x are built on - not httpx, which the portal's code uses.
The tests' guard against a real client (K2) patches httpx2, and the client factory (K5) hands the SDK its
own httpx2 client (`anthropic.DefaultHttpxClient(follow_redirects=False)`); a mock or a patch of httpx would
not see the SDK's traffic. These tests pin both facts on the installed package without building a Claude
client: no test ever builds one but on the tests' own mock HTTP client (K2).

The imports are inside the tests: in an environment without the SDK these fail and the rest of the suite
runs.
"""
from pathlib import Path

REQUIREMENTS_IN = Path(__file__).resolve().parents[2] / "requirements.in"


def _requirement(name):
    """The one line of backend/requirements.in that names `name`, as a parsed requirement."""
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name

    found = []
    for line in REQUIREMENTS_IN.read_text(encoding="utf-8").splitlines():
        text = line.split("#", 1)[0].strip()
        if text and not text.startswith("-"):
            requirement = Requirement(text)
            if canonicalize_name(requirement.name) == canonicalize_name(name):
                found.append(requirement)
    assert len(found) == 1, found
    return found[0]


def test_the_installed_sdk_is_the_one_major_the_requirement_pins():
    import anthropic

    version = anthropic.__version__
    assert version.split(".")[0] == "2", version
    spec = _requirement("anthropic").specifier
    assert spec.contains(version), (str(spec), version)
    # one major: the requirement lets in no 1.x below it and no 3.0 above it
    assert not spec.contains("1.999.999"), str(spec)
    assert not spec.contains("3.0.0"), str(spec)


def test_the_sdk_sends_through_httpx2():
    import anthropic
    import httpx2

    assert anthropic.Timeout is httpx2.Timeout
    assert issubclass(anthropic.DefaultHttpxClient, httpx2.Client)
    assert issubclass(anthropic.DefaultAsyncHttpxClient, httpx2.AsyncClient)
    # The client the factory hands the SDK: a request to Claude's address goes through httpx2's own transport,
    # the one K2's second layer refuses in a test (building the client sends nothing).
    with anthropic.DefaultHttpxClient(follow_redirects=False) as client:
        transport = client._transport_for_url(httpx2.URL("https://api.anthropic.com/v1/messages"))
        assert isinstance(transport, httpx2.HTTPTransport), type(transport)
