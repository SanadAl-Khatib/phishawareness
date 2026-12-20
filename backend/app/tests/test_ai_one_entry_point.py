"""Phase 9c, K-g - K-f's adversarial finding K-f-6 (design call N3374; PLAN_PHASE9C_BUILD.md 5.5, N3342),
and K-h0 - the third adversarial check's K-g-1 (D/c69_adv3_findings.md; design call N3407): every call to
Claude goes through ONE entry point, caps.guarded - the switch AI_DRAFTS, the key read first, the breaker,
the caps' reservation and the in-flight slots, the connection given back, the settle. drafting.produce(use=
"claude") called on its own would send a real call with no switch, no cap and no slot, and nothing but a
convention kept every caller inside guarded: this scan pins it.

What it searches, read by Python's own parser: the backend's code in app/, scripts/ and eval/ - not the
tests. THE SENDERS - the functions on the path to a request to Anthropic: app.ai.claude's `call`, `draft`
and `_send`; app.ai.client's `built` (the client factory's build); app.ai.drafting's `produce` and
`_from_claude`. Any reference to one - a call, the function taken as a value (`f = claude.call`,
`partial(claude.call, ...)`), or one of its attributes (`claude.call.__call__`) - is allowed only:
1. inside the body of another sender, in that sender's own module - the chain itself (produce ->
   _from_claude -> claude.draft -> call -> _send -> client.built);
2. inside the value of the `work=` keyword of a call to app.ai.caps.guarded (`work=lambda key, on_end:
   ...`);
3. for drafting.produce, a direct call whose `use=` names the simulated provider ("simulated",
   drafting.SIMULATED or simulated.PROVIDER): it reads no key and sends nothing.
And (N3407): THE KEY READ, app.ai.client.key_for_call, only in caps.guarded's own body; a `spend=` given to
caps.guarded or drafting.write only as drafting.write giving its own on (`spend=spend`) - a Spend of one's own
reserves nothing and holds no slot, so only the tests give one - and no `**` there, which could hide one; an
SDK client class (anthropic.Anthropic, Client, AsyncAnthropic, AnthropicBedrock ... - every class built on
anthropic._base_client.BaseClient, as eval/claude_guard.install finds them) named only in app/ai/client.py,
the factory (5.4: "the only place a client is built"), and eval/claude_guard.py, the tests' guard that wraps
those constructors; the API's address ("anthropic.com") written only in the factory (a docstring sends
nothing); no star import from the AI package or the SDK (it binds names the scan cannot see). And (N3436,
K-h1): THE PERMIT of one send (app.ai.claude.permitted - its Permit and its context variable too), which
claude.call needs before it sends anything, granted only in caps.guarded's own body and kept in claude.py.

A name is resolved through the module's imports (`from app.ai import claude [as x]`, `import app.ai.claude
[as x]`, `from app.ai.claude import call [as y]`, the relative `from . import claude`, `from .drafting import
produce`, `from .. import ai`) and its own top-level functions and constants; and then BY WHAT IT IS: a dotted
name of the backend's own modules or the SDK is imported and looked up, so a sender, the key read, the entry
point or a client class is known under any name a module re-exports it by (`from app.ai.caps import claude`,
`from app.ai.client import anthropic`, anthropic.Client - the Anthropic class itself). What it cannot see: a
sender reached through a name bound only to another name at run time (`c = claude; c.call(...)` inside a
function), through getattr or importlib, or passed in from another function - and a work= whose function is
defined elsewhere is not allowed by rule 2 (its body is outside the keyword): such a function is reported,
the safe side.

The tests turn red when a reference is found outside the rules, when the scan no longer finds the places it
must (GUARDED, CHAIN, FOUND - so it cannot pass by finding nothing), or when its rules stop telling the cases
below apart (the scanner's own tests on made-up sources).
"""
from __future__ import annotations

import ast
import importlib
from pathlib import Path

import pytest
from anthropic._base_client import BaseClient

BACKEND = Path(__file__).resolve().parents[2]
SEARCHED = ("app", "scripts", "eval")
SENDERS = {"app.ai.claude.call", "app.ai.claude.draft", "app.ai.claude._send", "app.ai.client.built",
           "app.ai.drafting.produce", "app.ai.drafting._from_claude"}
PRODUCE = "app.ai.drafting.produce"
GUARD = "app.ai.caps.guarded"
WRITE = "app.ai.drafting.write"
KEY_READ = "app.ai.client.key_for_call"
KEY_READ_AT = {("app/ai/caps.py", "guarded")}                 # where the key is read for a call (N3407)
PERMIT = "app.ai.claude.permitted"                             # one send's permit (N3436)
PERMIT_PARTS = {PERMIT, "app.ai.claude._PERMIT", "app.ai.claude.Permit"}       # what can grant one
PERMIT_AT = {("app/ai/caps.py", "guarded")}                    # where it is granted
CLAUDE_FILE = "app/ai/claude.py"                                # where the permit is kept
SPEND_FORWARD = ("app/ai/drafting.py", "write")                # drafting.write gives its own spend= on
SIMULATED = {"app.ai.drafting.SIMULATED", "app.ai.simulated.PROVIDER"}
SDK = "anthropic"
RESOLVED_ROOTS = ("app", SDK)                     # the dotted names imported and looked up (N3407)
STAR_FREE = ("app.ai", SDK)                       # no star import from these
API_HOST = "anthropic.com"
CLIENT_FILES = {"app/ai/client.py", "eval/claude_guard.py"}

# what the scan must find today - rule 2's places, rule 1's chain, the key read: (file, the function it is in,
# what it names)
GUARDED = {("app/ai/drafting.py", "write", "app.ai.drafting.produce"),
           ("app/api/routes_ai_provider.py", "key_test", "app.ai.claude.call"),         # K7's Test call
           ("app/api/routes_ai_provider.py", "sample_draft", "app.ai.drafting.produce")}  # ... its sample
CHAIN = {("app/ai/claude.py", "draft", "app.ai.claude.call"),
         ("app/ai/claude.py", "call", "app.ai.claude._send"),
         ("app/ai/claude.py", "_send", "app.ai.client.built"),
         ("app/ai/drafting.py", "produce", "app.ai.drafting._from_claude"),
         ("app/ai/drafting.py", "_from_claude", "app.ai.claude.draft")}
FOUND = {("app/ai/caps.py", "guarded", KEY_READ), ("app/ai/caps.py", "guarded", PERMIT)}


def _module(rel: str) -> str:
    return rel[:-3].replace("/", ".").removesuffix(".__init__")


def _package(rel: str, own: str) -> str:
    """The package a module's relative imports start from: a package's __init__ is its own."""
    return own if rel.endswith("__init__.py") else own.rpartition(".")[0]


def _from(node: ast.ImportFrom, package: str) -> str | None:
    """The module an ImportFrom reads from, relative ones resolved against `package`."""
    if node.level == 0:
        return node.module
    parts = package.split(".") if package else []
    if node.level - 1 > len(parts):
        return None
    base = ".".join(parts[:len(parts) - (node.level - 1)])
    return ".".join(part for part in (base, node.module) if part)


def _names(tree: ast.Module, rel: str, own: str) -> dict[str, str]:
    """Each local name the module binds to a module or a module's attribute -> its dotted path."""
    names: dict[str, str] = {}
    package = _package(rel, own)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    names[alias.asname] = alias.name
                else:
                    top = alias.name.split(".")[0]
                    names[top] = top
        elif isinstance(node, ast.ImportFrom):
            base = _from(node, package)
            for alias in node.names if base else ():
                if alias.name != "*":
                    names[alias.asname or alias.name] = f"{base}.{alias.name}"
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
        return names.get(node.id)
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value, names)
        return None if base is None else f"{base}.{node.attr}"
    return None


_RESOLVED: dict[str, object] = {}
_NONE = object()


def _resolve(path: str):
    """The object a dotted path names - its longest prefix that is a module imported, the rest looked up -
    or None: a made-up module, a name bound at run time, a root other than the backend's own or the SDK."""
    if path not in _RESOLVED:
        found = _NONE
        parts = path.split(".")
        if parts[0] in RESOLVED_ROOTS:
            for cut in range(len(parts), 0, -1):
                try:
                    found = importlib.import_module(".".join(parts[:cut]))
                except Exception:
                    continue
                for part in parts[cut:]:
                    found = getattr(found, part, _NONE)
                    if found is _NONE:
                        break
                break
        _RESOLVED[path] = found
    found = _RESOLVED[path]
    return None if found is _NONE else found


def _prefixes(path: str):
    """`path` and each shorter dotted prefix of it, the longest first."""
    parts = path.split(".")
    return (".".join(parts[:cut]) for cut in range(len(parts), 0, -1))


def _is(path: str | None, name: str) -> bool:
    """Whether `path` names `name` - by its name, or by being the same object under another."""
    if path is None:
        return False
    if path == name:
        return True
    target = _resolve(name)
    return target is not None and _resolve(path) is target


def _watched(path: str, names) -> str | None:
    """The watched name (a sender, the key read) `path` or one of its prefixes is - by name or by object."""
    for prefix in _prefixes(path):
        for name in names:
            if _is(prefix, name):
                return name
    return None


def _client_class(path: str) -> bool:
    """Whether `path`, or a prefix of it, is one of the SDK's client classes - known by what it is."""
    for prefix in _prefixes(path):
        found = _resolve(prefix)
        if isinstance(found, type) and issubclass(found, BaseClient):
            return True
    return False


def _parents(tree) -> dict:
    parents = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node
    return parents


def _docstrings(tree) -> set:
    """The string constants that are docstrings - of the module, a class or a function."""
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                found.add(first.value)
    return found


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
                and _is(_dotted(parents[parent].func, names), GUARD)):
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


def _spends(rel: str, call: ast.Call, parents, names) -> list:
    """A call to caps.guarded or drafting.write given a spend= (or `**`), outside drafting.write's own giving
    on of its parameter: what it is reported as."""
    target = _dotted(call.func, names)
    if not (_is(target, GUARD) or _is(target, WRITE)):
        return []
    wrong = []
    for keyword in call.keywords:
        if keyword.arg is None:
            wrong.append((rel, call.lineno, "**"))
        elif keyword.arg == "spend" and not ((rel, _function(call, parents)) == SPEND_FORWARD
                                             and isinstance(keyword.value, ast.Name)
                                             and keyword.value.id == "spend"):
            wrong.append((rel, call.lineno, "spend="))
    return wrong


def scan(rel: str, source: str) -> tuple[list, list, list, list]:
    """(the references outside the rules, rule 2's places, rule 1's chain, the key read's places) of one
    module - each (file, a line or the function it is in, what it names)."""
    tree = ast.parse(source)
    own = _module(rel)
    names = _names(tree, rel, own)
    parents = _parents(tree)
    docstrings = _docstrings(tree)
    wrong, guarded, chain, found = [], [], [], []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and any(alias.name == "*" for alias in node.names):
            base = _from(node, _package(rel, own)) or ""
            if any(base == root or base.startswith(root + ".") for root in STAR_FREE):
                wrong.append((rel, node.lineno, base + ".*"))
            continue
        if (isinstance(node, ast.Constant) and isinstance(node.value, str) and API_HOST in node.value
                and node not in docstrings and rel not in CLIENT_FILES):
            wrong.append((rel, node.lineno, API_HOST))
            continue
        if isinstance(node, ast.Call):
            wrong += _spends(rel, node, parents, names)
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
        inside = _function(node, parents)
        permit = _watched(path, PERMIT_PARTS)
        if permit is not None:
            if permit == PERMIT and (rel, inside) in PERMIT_AT:
                found.append((rel, inside, PERMIT))
            elif rel != CLAUDE_FILE:
                wrong.append((rel, node.lineno, permit))
            continue
        if _watched(path, (KEY_READ,)):
            if (rel, inside) in KEY_READ_AT:
                found.append((rel, inside, KEY_READ))
            else:
                wrong.append((rel, node.lineno, KEY_READ))
            continue
        sender = _watched(path, SENDERS)
        if sender is None:
            continue
        if inside is not None and f"{own}.{inside}" in SENDERS:
            chain.append((rel, inside, sender))
        elif _in_work(node, parents, names):
            guarded.append((rel, inside, sender))
        elif not (sender == PRODUCE and _simulated_call(node, parents, names)):
            wrong.append((rel, node.lineno, sender))
    return wrong, guarded, chain, found


def _sources():
    for top in SEARCHED:
        for path in sorted((BACKEND / top).rglob("*.py")):
            if "tests" not in path.relative_to(BACKEND).parts:
                yield path.relative_to(BACKEND).as_posix(), path.read_text(encoding="utf-8")


def _whole() -> tuple[list, set, set, set]:
    wrong, guarded, chain, found = [], set(), set(), set()
    for rel, source in _sources():
        w, g, c, f = scan(rel, source)
        wrong += w
        guarded |= set(g)
        chain |= set(c)
        found |= set(f)
    return wrong, guarded, chain, found


# --- the backend's code -------------------------------------------------------------------------------------
def test_every_call_to_claude_goes_through_the_one_entry_point():
    wrong, _, _, _ = _whole()
    assert wrong == [], ("a call to Claude outside caps.guarded's work= (K-f-6): every call takes the "
                         f"switch, the key, the breaker, the caps and the slots - {wrong}")


def test_the_scan_finds_the_places_it_must():
    _, guarded, chain, found = _whole()
    assert guarded == GUARDED
    assert chain == CHAIN
    assert found == FOUND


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
    wrong = scan("app/api/made_up.py", HEAD + body)[0]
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
    wrong = scan("app/api/made_up.py", source)[0]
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


# --- the third adversarial check's K-g-1 (D/c69_adv3_findings.md; design call N3407): every form it found ---
@pytest.mark.parametrize("rel, source", [
    ("app/ai/made_up.py", "from . import claude\ndef f(key, r):\n    return claude.call(key, r)\n"),
    ("app/ai/made_up.py", "from .drafting import produce\ndef f(b, key):\n    return produce(b, "
                          "use='claude', key=key)\n"),
    ("app/ai/made_up.py", "from .claude import call as send\ndef f(key):\n    return send(key, {})\n"),
    ("app/ai/made_up.py", "from .. import ai\ndef f(key):\n    return ai.claude.call(key, {})\n"),
    ("app/ai/__init__.py", "from .claude import call\ndef f(key):\n    return call(key, {})\n"),
    ("app/api/made_up.py", "from app.ai.caps import claude\ndef f(key):\n    return claude.call(key, {})\n"),
    ("app/api/made_up.py", "from app.ai.drafting import claude\ndef f(key):\n    return claude.draft(key)\n"),
    ("app/api/made_up.py", "from app.ai import claude\ndef f(key, r):\n    return claude.call.__call__(key, "
                           "r)\n"),
    ("app/api/made_up.py", "from app.ai import drafting\ndef f(b, key):\n    return "
                           "drafting.produce.__call__(b, use='claude', key=key)\n"),
], ids=["relative-module", "relative-function", "relative-renamed", "two-levels-up", "in-a-package",
        "re-exported-by-caps", "re-exported-by-drafting", "dunder-call", "produce-dunder-call"])
def test_the_scan_follows_relative_imports_re_exports_and_a_senders_attributes(rel, source):
    assert len(scan(rel, source)[0]) == 1, scan(rel, source)[0]


@pytest.mark.parametrize("source", [
    "from app.ai.claude import *\ndef f(key):\n    return call(key, {})\n",
    "from anthropic import *\nc = Anthropic(api_key='k')\n", "from app.ai.client import *\n",
    "from app.ai.sdk import *\n",
], ids=["claude", "the-sdk", "the-factory", "the-sdk-module"])
def test_a_star_import_from_the_ai_package_or_the_sdk_is_reported(source):
    assert len(scan("app/api/made_up.py", source)[0]) >= 1
    assert len(scan("app/ai/made_up.py", source.replace("app.ai.", "."))[0]) >= 1


@pytest.mark.parametrize("source", [
    "import anthropic\nc = anthropic.Client(api_key='k')\n",
    "import anthropic\nc = anthropic.AsyncClient()\n",
    "import anthropic.lib.bedrock\nc = anthropic.lib.bedrock.AnthropicBedrock()\n",
    "from anthropic._client import Anthropic as A\nc = A()\n", "from app.ai.client import anthropic\n"
    "c = anthropic.Anthropic()\n", "from app.ai.claude import anthropic\nc = anthropic.Anthropic()\n",
    "from anthropic import Client\nc = Client(api_key='k')\n",
    "import anthropic\nc = anthropic.Anthropic.__call__\n",
], ids=["Client", "AsyncClient", "bedrock-submodule", "private-client-module", "via-the-factory",
        "via-claude", "Client-imported", "dunder"])
def test_an_sdk_client_class_is_known_by_what_it_is_not_its_name(source):
    assert len(scan("app/api/made_up.py", source)[0]) == 1, scan("app/api/made_up.py", source)[0]
    assert scan("app/ai/client.py", source)[0] == []


@pytest.mark.parametrize("source", [
    "from app.ai import client\ndef f(db):\n    return client.key_for_call(db)\n",
    "from app.ai.client import key_for_call as read\ndef f(db):\n    return read(db)\n",
    "from app.ai import caps\ndef f(db):\n    return caps.client.key_for_call(db)\n",
], ids=["the-factory's", "renamed", "re-exported"])
def test_the_key_is_read_for_a_call_only_in_the_entry_point(source):
    assert len(scan("app/api/made_up.py", source)[0]) == 1
    assert scan("app/ai/caps.py", source.replace("def f(", "def guarded("))[0] == []


@pytest.mark.parametrize("source", [
    HEAD + GUARDED_CALL.replace("{})", "{}, work=lambda k, e: claude.call(k, r), spend=object())"),
    HEAD + "def f(db):\n    return drafting.write(db, tenant_id='t', campaign_id='c', actor='a', "
           "spend=None)\n",
    HEAD + "def f(db, b, options):\n    return caps.guarded(db, b, **options)\n",
    "from app.ai.drafting import caps\ndef f(db, b, s):\n    return caps.guarded(db, b, work=lambda k, e: 1, "
    "spend=s)\n",
], ids=["a-spend-given", "write-given-a-spend", "keywords-unpacked", "re-exported-guarded"])
def test_a_spend_given_outside_the_tests_is_reported(source):
    assert len(scan("app/api/made_up.py", source)[0]) == 1, scan("app/api/made_up.py", source)[0]


def test_drafting_write_gives_its_own_spend_on_to_the_entry_point():
    source = ("from app.ai import caps\ndef write(db, spend=None):\n    return caps.guarded(db, None, "
              "work=lambda k, e: 1, spend=spend)\n")
    assert scan("app/ai/drafting.py", source)[0] == []
    assert len(scan("app/ai/drafting.py", source.replace("spend=spend", "spend=object()"))[0]) == 1
    assert len(scan("app/api/made_up.py", source)[0]) == 1


def test_the_apis_address_is_written_only_in_the_factory():
    source = '"""Docs: https://api.anthropic.com is never called here."""\nimport httpx2\n' \
             'def f():\n    return httpx2.post("https://api.anthropic.com/v1/messages")\n'
    assert len(scan("app/api/made_up.py", source)[0]) == 1           # the docstring is no call
    assert scan("app/ai/client.py", source)[0] == []


def test_the_checks_bypass_module_is_reported_whole():
    # D/c69_adv3_findings.md K-g-1: app/ai/zz_bypass.py with these passed the real test file (33 passed)
    source = ("from . import claude\nfrom .drafting import produce\nfrom anthropic import Client\n"
              "def a(key, r):\n    return claude.call(key, r)\n"
              "def b(built, key):\n    return produce(built, use='claude', key=key)\n"
              "def c(key):\n    return Client(api_key=key)\n")
    assert len(scan("app/ai/zz_bypass.py", source)[0]) == 3


# --- K-h1 (D/c70_adv5_findings.md caps-4; design call N3436): one send's permit, caps.guarded's alone ----
@pytest.mark.parametrize("source", [
    "from app.ai import claude\ndef f(key, r):\n    with claude.permitted(max_tokens=8000, fallback=True, "
    "size=10**6):\n        return claude.call(key, r)\n",
    "from app.ai.claude import permitted\ndef f():\n    return permitted(max_tokens=1, fallback=False, "
    "size=1)\n",
    "from app.ai import claude\ndef f():\n    claude._PERMIT.set(claude.Permit(8000, True, 10**6))\n",
    "from app.ai import caps\ndef f():\n    return caps.claude.permitted\n",
], ids=["granted-around-a-send", "imported", "set-by-hand", "re-exported"])
def test_a_permit_granted_outside_the_entry_point_is_reported(source):
    wrong = scan("app/api/made_up.py", source)[0]
    assert {name for _, _, name in wrong} & PERMIT_PARTS, wrong


def test_the_entry_point_grants_the_permit_and_claude_py_keeps_its_own():
    guard = ("from app.ai import claude\ndef guarded(work):\n    with claude.permitted(max_tokens=1, "
             "fallback=False, size=1):\n        return work()\n")
    assert scan("app/ai/caps.py", guard)[0] == []
    assert scan("app/ai/caps.py", guard)[3] == [("app/ai/caps.py", "guarded", PERMIT)]
    assert len(scan("app/ai/caps.py", guard.replace("def guarded(", "def other("))[0]) == 1
    own = "def permitted():\n    return Permit(1, False, 1), _PERMIT\n"
    assert scan("app/ai/claude.py", own)[0] == []
