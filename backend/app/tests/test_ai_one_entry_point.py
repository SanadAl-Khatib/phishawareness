"""Phase 9c, K-g - K-f's adversarial finding K-f-6 (design call N3374; PLAN_PHASE9C_BUILD.md 5.5, N3342):
every call to Claude goes through ONE entry point, caps.guarded - the switch AI_DRAFTS, the key read first,
the breaker, the caps' reservation and the in-flight slots, the connection given back, the settle.
drafting.produce(use="claude") called on its own would send a real call with no switch, no cap and no slot,
and nothing but a convention kept every caller inside guarded: this scan pins it.

What it searches, read by Python's own parser: the backend's code in app/, scripts/ and eval/ - not the
tests. THE SENDERS - the functions on the path to a request to Anthropic: app.ai.claude's `call`, `draft`
and `_send`; app.ai.client's `built` (the client factory's build); app.ai.drafting's `produce` and
`_from_claude`. Any reference to one - a call, or the function taken as a value (`f = claude.call`,
`partial(claude.call, ...)`) - is allowed only:
1. inside the body of another sender, in that sender's own module - the chain itself (produce ->
   _from_claude -> claude.draft -> call -> _send -> client.built);
2. inside the value of the `work=` keyword of a call to app.ai.caps.guarded (`work=lambda key, on_end:
   ...`);
3. for drafting.produce, a direct call whose `use=` names the simulated provider ("simulated",
   drafting.SIMULATED or simulated.PROVIDER): it reads no key and sends nothing.
And an SDK client class (anthropic.Anthropic, AsyncAnthropic, AnthropicBedrock..., by any name an import
gives the SDK - app.ai.sdk's `anthropic` too) is named only in app/ai/client.py, the factory (5.4: "the only
place a client is built"), and eval/claude_guard.py, the tests' guard that wraps those constructors.

A name is resolved through the module's imports (`from app.ai import claude [as x]`, `import app.ai.claude
[as x]`, `from app.ai.claude import call [as y]`) and its own top-level functions and constants. What it
cannot see: a sender reached through a name bound only to another name (`c = claude; c.call(...)`), through
getattr or importlib, or passed in from another function - and a work= whose function is defined elsewhere
is not allowed by rule 2 (its body is outside the keyword): such a function is reported, the safe side.

The tests turn red when a reference is found outside the three rules, when the scan no longer finds the
places it must (GUARDED, CHAIN - so it cannot pass by finding nothing), or when its rules stop telling the
cases below apart (the scanner's own tests on made-up sources).
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]
SEARCHED = ("app", "scripts", "eval")
SENDERS = {"app.ai.claude.call", "app.ai.claude.draft", "app.ai.claude._send", "app.ai.client.built",
           "app.ai.drafting.produce", "app.ai.drafting._from_claude"}
PRODUCE = "app.ai.drafting.produce"
GUARD = "app.ai.caps.guarded"
SIMULATED = {"app.ai.drafting.SIMULATED", "app.ai.simulated.PROVIDER"}
SDK = "anthropic"
SDK_ALIASES = ("app.ai.sdk.anthropic",)            # app.ai.sdk re-exports the SDK (K-d's N3302)
CLIENT_FILES = {"app/ai/client.py", "eval/claude_guard.py"}

# what the scan must find today - rule 2's places, rule 1's chain: (file, the function it is in, the sender)
GUARDED = {("app/ai/drafting.py", "write", "app.ai.drafting.produce"),
           ("app/api/routes_ai_provider.py", "key_test", "app.ai.claude.call"),         # K7's Test call
           ("app/api/routes_ai_provider.py", "sample_draft", "app.ai.drafting.produce")}  # ... its sample
CHAIN = {("app/ai/claude.py", "draft", "app.ai.claude.call"),
         ("app/ai/claude.py", "call", "app.ai.claude._send"),
         ("app/ai/claude.py", "_send", "app.ai.client.built"),
         ("app/ai/drafting.py", "produce", "app.ai.drafting._from_claude"),
         ("app/ai/drafting.py", "_from_claude", "app.ai.claude.draft")}


def _module(rel: str) -> str:
    return rel[:-3].replace("/", ".").removesuffix(".__init__")


def _names(tree: ast.Module, own: str) -> dict[str, str]:
    """Each local name the module binds to a module or a module's attribute -> its dotted path."""
    names: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    names[alias.asname] = alias.name
                else:
                    top = alias.name.split(".")[0]
                    names[top] = top
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            for alias in node.names:
                names[alias.asname or alias.name] = f"{node.module}.{alias.name}"
    for node in tree.body:                             # the module's own functions and constants
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            names[node.name] = f"{own}.{node.name}"
        targets = (node.targets if isinstance(node, ast.Assign)
                   else [node.target] if isinstance(node, ast.AnnAssign) else [])
        for target in targets:
            for name in ([target] if isinstance(target, ast.Name) else
                         target.elts if isinstance(target, ast.Tuple) else []):
                if isinstance(name, ast.Name):
                    names[name.id] = f"{own}.{name.id}"
    return names


def _dotted(node, names: dict[str, str]) -> str | None:
    if isinstance(node, ast.Name):
        path = names.get(node.id)
    elif isinstance(node, ast.Attribute):
        base = _dotted(node.value, names)
        path = None if base is None else f"{base}.{node.attr}"
    else:
        return None
    if path is not None:
        for alias in SDK_ALIASES:
            if path == alias or path.startswith(alias + "."):
                path = SDK + path[len(alias):]
    return path


def _parents(tree) -> dict:
    parents = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node
    return parents


def _function(node, parents) -> str | None:
    """The name of the innermost def the node is in (a lambda is no def)."""
    while node in parents:
        node = parents[node]
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return node.name
    return None


def _in_work(node, parents, names) -> bool:
    """Whether the node is inside the value of a `work=` given to caps.guarded."""
    while node in parents:
        parent = parents[node]
        if (isinstance(parent, ast.keyword) and parent.arg == "work" and parent.value is node
                and isinstance(parents.get(parent), ast.Call)
                and _dotted(parents[parent].func, names) == GUARD):
            return True
        node = parent
    return False


def _simulated_call(node, parents, names) -> bool:
    call = parents.get(node)
    if not (isinstance(call, ast.Call) and call.func is node):
        return False
    use = next((k.value for k in call.keywords if k.arg == "use"), None)
    return ((isinstance(use, ast.Constant) and use.value == "simulated")
            or _dotted(use, names) in SIMULATED)


def _client_class(path: str) -> bool:
    parts = path.split(".")
    return len(parts) > 1 and parts[0] == SDK and parts[1].removeprefix("Async").startswith("Anthropic")


def scan(rel: str, source: str) -> tuple[list, list, list]:
    """(the references outside the rules, rule 2's places, rule 1's chain) of one module - each (file, a
    line or the function it is in, what it names)."""
    tree = ast.parse(source)
    own = _module(rel)
    names = _names(tree, own)
    parents = _parents(tree)
    wrong, guarded, chain = [], [], []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Name, ast.Attribute)) or not isinstance(node.ctx, ast.Load):
            continue
        if isinstance(parents.get(node), ast.Attribute):
            continue                                   # a part of a longer name: the whole is looked at
        path = _dotted(node, names)
        if path is None:
            continue
        if _client_class(path):
            if rel not in CLIENT_FILES:
                wrong.append((rel, node.lineno, path))
            continue
        if path not in SENDERS:
            continue
        inside = _function(node, parents)
        if inside is not None and f"{own}.{inside}" in SENDERS:
            chain.append((rel, inside, path))
        elif _in_work(node, parents, names):
            guarded.append((rel, inside, path))
        elif not (path == PRODUCE and _simulated_call(node, parents, names)):
            wrong.append((rel, node.lineno, path))
    return wrong, guarded, chain


def _sources():
    for top in SEARCHED:
        for path in sorted((BACKEND / top).rglob("*.py")):
            if "tests" not in path.relative_to(BACKEND).parts:
                yield path.relative_to(BACKEND).as_posix(), path.read_text(encoding="utf-8")


def _whole() -> tuple[list, set, set]:
    wrong, guarded, chain = [], set(), set()
    for rel, source in _sources():
        w, g, c = scan(rel, source)
        wrong += w
        guarded |= set(g)
        chain |= set(c)
    return wrong, guarded, chain


# --- the backend's code -------------------------------------------------------------------------------------
def test_every_call_to_claude_goes_through_the_one_entry_point():
    wrong, _, _ = _whole()
    assert wrong == [], ("a call to Claude outside caps.guarded's work= (K-f-6): every call takes the "
                         f"switch, the key, the breaker, the caps and the slots - {wrong}")


def test_the_scan_finds_the_places_it_must():
    _, guarded, chain = _whole()
    assert guarded == GUARDED
    assert chain == CHAIN


# --- the scanner's own rules, on made-up sources ------------------------------------------------------------
HEAD = "from app.ai import caps, claude, drafting\n"
GUARDED_CALL = "def f(db, b, r):\n    return caps.guarded(db, b, {})\n"


@pytest.mark.parametrize("body", [
    "def f(key, r):\n    return claude.call(key, r)\n",
    "def f(key):\n    return claude.draft(key, model='m', system='s', user='u', schema={})\n",
    "def f(b, key):\n    return drafting.produce(b, use='claude', key=key)\n",
    "def f(b, key, use):\n    return drafting.produce(b, use=use, key=key)\n",
    "def f(b):\n    return drafting.produce(b, use=drafting.CLAUDE)\n",
    "send = claude.call\n",
    "from functools import partial\ndef f(key, r):\n    return partial(claude.call, key, r)\n",
    GUARDED_CALL.format("work=lambda k, e: 1, spent=lambda c: claude.call('k', r)"),
    "def w(key, on_end):\n    return claude.call(key, {})\n" + GUARDED_CALL.format("work=w"),
    "def f(db, b):\n    return caps.guarded(db, b, work=lambda k, e: 1), claude.call('k', {})\n",
], ids=["call", "draft", "produce for claude", "produce for a use not known", "produce for CLAUDE",
        "taken as a value", "in a partial", "in spent=", "a work defined elsewhere",
        "beside the guarded call"])
def test_the_scan_finds_a_call_outside_the_entry_point(body):
    wrong, _, _ = scan("app/api/made_up.py", HEAD + body)
    assert len(wrong) == 1, wrong


@pytest.mark.parametrize("source", [
    "import app.ai.claude\ndef f(key):\n    return app.ai.claude.call(key, {})\n",
    "import app.ai.claude as c\ndef f(key):\n    return c.call(key, {})\n",
    "from app.ai.claude import call\ndef f(key):\n    return call(key, {})\n",
    "from app.ai.claude import call as send\ndef f(key):\n    return send(key, {})\n",
    "from app.ai import drafting as d\ndef f(b):\n    return d.produce(b, use='claude')\n",
    "from app.ai import client\ndef f(key):\n    with client.built(key) as c:\n        return c\n",
    "from app.ai.drafting import _from_claude\ndef f(b):\n    return _from_claude(b, key='k', model='m', "
    "http_client=None, deadline_s=1, on_end=None)\n",
], ids=["the dotted module", "the module by another name", "the function imported", "by another name",
        "produce by the module's other name", "the client factory's build", "the private draft"])
def test_the_scan_follows_the_names_an_import_gives(source):
    wrong, _, _ = scan("app/api/made_up.py", source)
    assert len(wrong) == 1, wrong


@pytest.mark.parametrize("body", [
    GUARDED_CALL.format("work=lambda key, on_end: claude.call(key, r, on_end=on_end)"),
    GUARDED_CALL.format("work=lambda key, on_end: drafting.produce(b, use='claude', key=key, on_end=on_end)"),
    "from app.ai.caps import guarded\n"
    "def f(db, b, r):\n    return guarded(db, b, work=lambda k, e: claude.call(k, r))\n",
    "def f(b):\n    return drafting.produce(b, use='simulated')\n",
    "def f(b):\n    return drafting.produce(b, use=drafting.SIMULATED)\n",
    "from app.ai import simulated\ndef f(b):\n    return drafting.produce(b, use=simulated.PROVIDER)\n",
    "def f(r):\n    return claude.draft_request(model='m', system='s', user='u', schema={}), claude.read\n",
], ids=["a Test call inside work=", "a sample draft inside work=", "guarded imported by its name",
        "the simulated provider", "drafting.SIMULATED", "simulated.PROVIDER", "what sends nothing"])
def test_the_scan_takes_what_the_rules_allow(body):
    assert scan("app/api/made_up.py", HEAD + body)[0] == []


def test_the_chain_is_allowed_only_in_the_senders_own_module():
    source = "from app.ai import claude\ndef draft(key):\n    return claude.call(key, {})\n"
    assert scan("app/ai/claude.py", source)[0] == []            # claude.draft calling claude.call: the chain
    assert len(scan("app/api/made_up.py", source)[0]) == 1       # a function named draft elsewhere: no


@pytest.mark.parametrize("source", [
    "from app.ai.sdk import anthropic\nc = anthropic.Anthropic(api_key='k')\n",
    "import anthropic\nc = anthropic.AsyncAnthropic(api_key='k')\n",
    "from anthropic import Anthropic\nc = Anthropic(api_key='k')\n",
    "from anthropic import AnthropicBedrock as B\nc = B()\n",
    "from app.ai import sdk\nc = sdk.anthropic.Anthropic()\n",
], ids=["the sdk module's anthropic", "the package", "the class imported", "Bedrock's by another name",
        "through app.ai.sdk"])
def test_a_client_class_is_named_only_in_the_factory(source):
    assert len(scan("app/api/made_up.py", source)[0]) == 1
    assert scan("app/ai/client.py", source)[0] == []


def test_what_the_sdk_offers_beside_its_clients_is_named_anywhere():
    source = ("from app.ai.sdk import anthropic\n"
              "def f(e):\n    return isinstance(e, anthropic.APIStatusError), anthropic.DefaultHttpxClient\n")
    assert scan("app/ai/errors.py", source)[0] == []
