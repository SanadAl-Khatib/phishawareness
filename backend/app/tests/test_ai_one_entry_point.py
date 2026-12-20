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
   _from_claude -> claude.draft -> call -> _send -> client.built), the def known by its qualified name
   (N3438, caps-2: a method or a nested def named `draft` or `_from_claude` is no sender) - but `_send` and
   `client.built`, which claim no permit, only on claude.py's own call path: `_send` in claude.call,
   client.built in claude._send (N3482, K-h2 - the seventh adversarial check's caps-1);
2. inside the value of the `work=` keyword of a call to app.ai.caps.guarded (`work=lambda key, on_end:
   ...`) - the senders that claim the permit alone: claude.call, and claude.draft, drafting.produce and
   drafting._from_claude through it (N3482);
3. for drafting.produce, a direct call whose `use=` names the simulated provider ("simulated",
   drafting.SIMULATED or simulated.PROVIDER): it reads no key and sends nothing.
And (N3407): THE KEY READ, app.ai.client.key_for_call, only in caps.guarded's own body; a `spend=` given to
caps.guarded or drafting.write only as drafting.write giving its own on (`spend=spend`) - a Spend of one's own
reserves nothing and holds no slot, so only the tests give one - and no `**` there, which could hide one; an
SDK client class (anthropic.Anthropic, Client, AsyncAnthropic, AnthropicBedrock ... - every class built on
anthropic._base_client.BaseClient, as eval/claude_guard.install finds them) named only in app/ai/client.py,
the factory (5.4: "the only place a client is built"), and eval/claude_guard.py, the tests' guard that wraps
those constructors; the API's address ("anthropic.com") written only in the factory (a docstring sends
nothing) - and, N3438 (caps-1), named only there (app.ai.client.BASE_URL); THE KEY'S COLUMN
(app.db.models.AIProvider.api_key, and - N3484, K-h2, the seventh check's caps-2 - the table's own Column for
it, AIProvider.__table__.c.api_key, which a Core select decrypts as well) named only in the factory's read
(client.key_for_call) and in the status's "is it set" (routes_ai_provider._key_stored, never decrypted), and
THE KEY'S TABLE (AIProvider.__table__ and AIProvider.__mapper__ - `.c['api_key']`, a select of the whole
table: each returns the key decrypted, the column's deferred raiseload covers the ORM's entity loads alone)
named only there and in provider._column_default, which reads the form's defaults, never a value; THE KEY'S
ONE READ (N3327, N3505 - K-h3, the eighth check's kh2-2: app.db.models.ai_key_read and its context variable,
inside which alone the column's own type decrypts) opened only in client.key_for_call and kept in models.py;
no star import from the AI package or the SDK (it binds names the scan cannot see). And (N3436,
K-h1): THE PERMIT of one send (app.ai.claude.permitted - its Permit, its context variable and `_claim`, which
takes its send, too), which claude.call needs before it sends anything, granted only in caps.guarded's own
body and kept in claude.py.

A name is resolved through the module's imports anywhere in it (`from app.ai import claude [as x]`, `import
app.ai.claude [as x]`, `from app.ai.claude import call [as y]`, the relative `from . import claude`, `from
.drafting import produce`, `from .. import ai`), its own functions and constants, and an alias at its own
level of a name already known (`c = claude`, inside an if, a try or a with too - in scripts/ and eval/ as in
app/); a name bound more than once is read under EACH of its bindings, the safe side (N3438, caps-3: a
function's own import beside another's or a constant of that name). Then BY WHAT IT IS: a dotted name of the
backend's own modules or the SDK is imported and looked up, so a sender, the key read, the permit, the key's
column, the API's address, the entry point or a client class is known under any name a module of app/ or the
SDK re-exports it by (`from app.ai.caps import claude`, `from app.ai.client import anthropic`,
anthropic.Client - the Anthropic class itself). A work= whose function is defined elsewhere is not allowed by
rule 2 (its body is outside the keyword): such a function is reported, the safe side.

What it cannot see, declared: a name bound inside a function to another name (`c = claude; c.call(...)` in a
def); getattr, importlib, `__import__`, exec; a module of scripts/ or eval/ that re-exports a sender (`from
scripts.helpers import send` - those modules are never imported: they run code at import); a sender passed in
from another function, or reached on what a call returns (`claude.Quick().draft(...)` - Quick's own body is
read: its use of `call` is reported there); the key read through a row (`db.get(AIProvider, ...).api_key` -
the column is deferred with raiseload: it raises) or loaded with it, the key named by a string or not at all
(`select(AIProvider).options(undefer("*"))`, `db.get(..., options=[undefer("*")])`, `db.refresh(row,
["api_key"])` - the eighth check's kh2-2); the key's table reached some other way - through the metadata
(`Base.metadata.tables[...]`), sqlalchemy.inspect(AIProvider), a table made by name (`sa.table`) holding the
key's own column. BEHIND THESE THE COLUMN'S OWN TYPE STANDS (N3327, K-h3): models.AIKeySecret decrypts only
inside models.ai_key_read(), which client.key_for_call alone opens (watched here, above) - every such load
raises models.AIKeyRefused at run time, before any plaintext exists. Seen by neither, declared: a column made
by name with EncryptedSecret itself (`sa.column("api_key", EncryptedSecret())` - not the key's own type) and
a raw text read decrypted by hand (crypto.decrypt) - each a deliberate decrypt of what the column stores; an
address built from parts (an f-string). And rule 2 lets
a sender that claims the permit inside work= through - several sends, a sender kept and called after the
settle, a request asking for more than was reserved: claude.call's permit refuses those at run time, before
anything is sent (N3436); and a client built for anything but the send claude.call claimed - a sender passed
in or reached through getattr included - client.built refuses at run time, nothing built (N3483).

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
KEY_COLUMN = "app.db.models.AIProvider.api_key"                # the key's column (N3438) -
KEY_COLUMNS = (KEY_COLUMN, "app.db.models.AIProvider.__table__.c.api_key")      # and the table's (N3484)
KEY_COLUMN_AT = {("app/ai/client.py", "key_for_call"),         # the factory's read
                 ("app/api/routes_ai_provider.py", "_key_stored")}   # the status's "is it set" (no decrypt)
KEY_TABLE = ("app.db.models.AIProvider.__table__", "app.db.models.AIProvider.__mapper__")   # (N3484)
KEY_TABLE_AT = KEY_COLUMN_AT | {("app/ai/provider.py", "_column_default")}     # the form's defaults
KEY_GRANT = "app.db.models.ai_key_read"                        # the key's one read (N3327, N3505) -
KEY_GRANT_PARTS = {KEY_GRANT, "app.db.models._AI_KEY_READ"}    # and its context variable
KEY_GRANT_AT = {("app/ai/client.py", "key_for_call")}          # where it is opened
MODELS_FILE = "app/db/models.py"                               # where it is kept
ADDRESS = "app.ai.client.BASE_URL"                             # the API's address (N3438)
PERMIT = "app.ai.claude.permitted"                             # one send's permit (N3436)
PERMIT_PARTS = {PERMIT, "app.ai.claude._PERMIT", "app.ai.claude.Permit",       # what can grant one -
                "app.ai.claude._claim"}                                        # or take its send
UNCLAIMED_AT = {"app.ai.claude._send": ("app/ai/claude.py", "call"),           # the senders that claim no
                "app.ai.client.built": ("app/ai/claude.py", "_send")}          # permit: claude.py's call
                                                                               # path alone (N3482)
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
FOUND = {("app/ai/caps.py", "guarded", KEY_READ), ("app/ai/caps.py", "guarded", PERMIT),
         ("app/ai/client.py", "key_for_call", KEY_GRANT)}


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


def _module_level(body):
    """The module's own statements - those inside its if, try, with, for and while blocks too, never a def's
    or a class's (N3438, caps-3: "if claude: sender = claude" binds at the module's level)."""
    for node in body:
        yield node
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            for field in ("body", "orelse", "finalbody", "handlers"):
                yield from _module_level(getattr(node, field, []))


def _bindings(tree: ast.Module, rel: str, own: str) -> dict[str, list[str]]:
    """Each local name the module binds -> every dotted path it is bound to (N3438, caps-3: a name bound
    twice - a function's own import, another's, a constant - is read under each, the safe side): the imports
    anywhere in it, its own functions and constants, and an alias at its level of a name already known (`c =
    claude` is app.ai.claude - in scripts/ and eval/ too, whose own names are never imported)."""
    bound: dict[str, list[str]] = {}

    def bind(name: str, path: str) -> None:
        if path not in bound.setdefault(name, []):
            bound[name].append(path)
    package = _package(rel, own)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    bind(alias.asname, alias.name)
                else:
                    top = alias.name.split(".")[0]
                    bind(top, top)
        elif isinstance(node, ast.ImportFrom):
            base = _from(node, package)
            for alias in node.names if base else ():
                if alias.name != "*":
                    bind(alias.asname or alias.name, f"{base}.{alias.name}")
    for node in _module_level(tree.body):              # the module's own functions and constants
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            bind(node.name, f"{own}.{node.name}")
        targets = (node.targets if isinstance(node, ast.Assign)
                   else [node.target] if isinstance(node, ast.AnnAssign) else [])
        value = getattr(node, "value", None)
        for target in targets:
            for name in ([target] if isinstance(target, ast.Name) else
                         target.elts if isinstance(target, ast.Tuple) else []):
                if isinstance(name, ast.Name):
                    bind(name.id, f"{own}.{name.id}")
                    if name is target and isinstance(value, (ast.Name, ast.Attribute)):
                        for path in _all_dotted(value, bound):          # an alias: what it names
                            bind(name.id, path)
    return bound


def _names(tree: ast.Module, rel: str, own: str) -> dict[str, str]:
    """Each local name the module binds -> the dotted path it is bound to last (the rules' own reads)."""
    return {name: paths[-1] for name, paths in _bindings(tree, rel, own).items()}


def _all_dotted(node, bound: dict[str, list[str]]) -> list[str]:
    """Every dotted path a Name or an Attribute names, under each binding of its first name."""
    if isinstance(node, ast.Name):
        return list(bound.get(node.id, ()))
    if isinstance(node, ast.Attribute):
        return [f"{base}.{node.attr}" for base in _all_dotted(node.value, bound)]
    return []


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
    """The qualified name of the def the node is in - its classes' and defs' names, the outermost first
    ("Quick.draft", "write._from_claude"; N3438, caps-2: never the innermost def's bare name) - None at the
    module's level or in a class's body alone (a lambda is no def)."""
    names, in_def = [], False
    while node in parents:
        node = parents[node]
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.append(node.name)
            in_def = in_def or not isinstance(node, ast.ClassDef)
    return ".".join(reversed(names)) if in_def else None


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
    bound = _bindings(tree, rel, own)
    names = {name: paths[-1] for name, paths in bound.items()}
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
        inside = _function(node, parents)
        for path in _all_dotted(node, bound):          # under each binding: the first watched one decides
            kept = _reference(rel, own, path, node, inside, parents, names)
            if kept is not None:
                where, entry = kept
                if entry is not None:
                    {"wrong": wrong, "guarded": guarded, "chain": chain, "found": found}[where].append(entry)
                break
    return wrong, guarded, chain, found


def _reference(rel, own, path, node, inside, parents, names):
    """What one reference is - ("wrong" | "guarded" | "chain" | "found", its entry, or None where it is
    allowed and not recorded) - or None: nothing watched."""
    if _client_class(path):
        return ("ok", None) if rel in CLIENT_FILES else ("wrong", (rel, node.lineno, path))
    permit = _watched(path, PERMIT_PARTS)
    if permit is not None:
        if permit == PERMIT and (rel, inside) in PERMIT_AT:
            return "found", (rel, inside, PERMIT)
        return ("ok", None) if rel == CLAUDE_FILE else ("wrong", (rel, node.lineno, permit))
    grant = _watched(path, KEY_GRANT_PARTS)            # N3505: the column's one decrypt (N3327)
    if grant is not None:
        if grant == KEY_GRANT and (rel, inside) in KEY_GRANT_AT:
            return "found", (rel, inside, KEY_GRANT)
        return ("ok", None) if rel == MODELS_FILE else ("wrong", (rel, node.lineno, grant))
    if _watched(path, (KEY_READ,)):
        if (rel, inside) in KEY_READ_AT:
            return "found", (rel, inside, KEY_READ)
        return "wrong", (rel, node.lineno, KEY_READ)
    if _watched(path, KEY_COLUMNS):                    # N3438, caps-1; N3484, caps-2
        return ("ok", None) if (rel, inside) in KEY_COLUMN_AT else ("wrong", (rel, node.lineno, KEY_COLUMN))
    table = _watched(path, KEY_TABLE)                  # N3484: every column of it, the key's among them
    if table is not None:
        return ("ok", None) if (rel, inside) in KEY_TABLE_AT else ("wrong", (rel, node.lineno, table))
    if _watched(path, (ADDRESS,)):
        return ("ok", None) if rel in CLIENT_FILES else ("wrong", (rel, node.lineno, ADDRESS))
    sender = _watched(path, SENDERS)
    if sender is None:
        return None
    if sender in UNCLAIMED_AT:                         # N3482, caps-1: never in a work=, nor another sender
        return ("chain", (rel, inside, sender)) if (rel, inside) == UNCLAIMED_AT[sender] else (
            "wrong", (rel, node.lineno, sender))
    if inside is not None and f"{own}.{inside}" in SENDERS:
        return "chain", (rel, inside, sender)
    if _in_work(node, parents, names):
        return "guarded", (rel, inside, sender)
    if sender == PRODUCE and _simulated_call(node, parents, names):
        return "ok", None
    return "wrong", (rel, node.lineno, sender)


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
    "from app.ai import claude\ndef f(r):\n    return claude._claim(r)\n",
], ids=["granted-around-a-send", "imported", "set-by-hand", "re-exported", "claimed-by-hand"])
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


# --- K-h1 (D/c70_adv5_findings.md caps-1..3; design call N3438) ---------------------------------------------
# caps-2: rule 1 matches the chain by the qualified name - module, class, def - never the bare name
@pytest.mark.parametrize("rel, source", [
    ("app/ai/claude.py", "def call(key, r):\n    return _send(key, r)\nclass Quick:\n"
                         "    def draft(self, key, r):\n        return call(key, r)\n"),
    ("app/ai/drafting.py", "from app.ai import claude\ndef write(db, key):\n    def _from_claude():\n"
                           "        return claude.draft(key)\n    return _from_claude\n"),
    ("app/ai/claude.py", "def _send(k, q):\n    return 1\ndef outer(key, r):\n    def call(k, q):\n"
                         "        return _send(k, q)\n    return call(key, r)\n"),
], ids=["a-method-named-draft", "a-nested-def-named-from-claude", "a-nested-def-named-call"])
def test_a_def_named_like_a_sender_inside_another_is_no_chain(rel, source):
    # caps-2: "class Quick: def draft" in claude.py was recorded as the chain, and its use from a route unseen
    wrong, _, chain, _ = scan(rel, source)
    assert len(wrong) == 1 and all("." not in inside for _, inside, _ in chain), (wrong, chain)


def test_the_key_is_read_only_in_guarded_itself_not_a_def_of_that_name_inside_another():
    source = ("from app.ai import client\nclass Helper:\n    def guarded(self, db):\n"
              "        return client.key_for_call(db)\n")
    assert len(scan("app/ai/caps.py", source)[0]) == 1


# caps-1: the key's column read outside the factory (and the status's "is it set", which never decrypts it),
# and the API's address - client.BASE_URL - named outside the factory
@pytest.mark.parametrize("source", [
    "from sqlalchemy import select\nfrom app.db import models as m\ndef f(db):\n"
    "    return db.execute(select(m.AIProvider.api_key)).scalar()\n",
    "from app.db.models import AIProvider\ndef f(db):\n    return db.query(AIProvider.api_key).scalar()\n",
    "from app.ai import client\ndef f(http):\n    return http.post(client.BASE_URL + '/v1/messages')\n",
    "from app.ai.client import BASE_URL as API\ndef f(http):\n    return http.post(API)\n",
], ids=["the-key-column", "the-column-by-its-class", "the-address", "the-address-renamed"])
def test_the_key_column_and_the_apis_address_are_named_only_where_they_belong(source):
    # caps-1: app/api/zz_d.py read the key by its column and posted to client.BASE_URL with httpx2 - not seen
    assert len(scan("app/api/made_up.py", source)[0]) == 1, scan("app/api/made_up.py", source)[0]


def test_the_checks_raw_send_is_reported_whole():
    # D/c70_adv5_findings.md caps-1's app/api/zz_d.py: 2 passed on the real scan
    source = ("from sqlalchemy import select\nfrom app.ai import client\nfrom app.ai.sdk import httpx2\n"
              "from app.db import models as m\ndef send(db, request):\n"
              "    key = db.execute(select(m.AIProvider.api_key).where(m.AIProvider.id == m.AI_PROVIDER_ROW))"
              ".scalar()\n    with client.new_http_client() as http:\n"
              "        return http.post(client.BASE_URL + '/v1/messages', headers={'x-api-key': key}, "
              "json=request)\n")
    assert sorted(name for _, _, name in scan("app/api/zz_d.py", source)[0]) == [ADDRESS, KEY_COLUMN]


def test_the_factory_reads_the_key_column_and_names_the_address():
    read = ("from sqlalchemy import select\nfrom app.db import models as m\nBASE_URL = 'x'\n"
            "def key_for_call(db):\n    return db.execute(select(m.AIProvider.api_key)).scalar()\n")
    assert scan("app/ai/client.py", read)[0] == []
    status = "from app.db import models as m\ndef _key_stored():\n    return m.AIProvider.api_key\n"
    assert scan("app/api/routes_ai_provider.py", status)[0] == []
    assert len(scan("app/api/routes_ai_provider.py", status.replace("_key_stored", "other"))[0]) == 1


# caps-3: every binding of a name is read (the safe side) - a local import shadowed by another binding of the
# name; a module-level alias bound inside an if, a try or a with, and one in scripts/ or eval/ (an alias of a
# module is the module)
@pytest.mark.parametrize("rel, source", [
    ("app/api/made_up.py", "def send(key, r):\n    from app.ai import claude as svc\n"
                           "    return svc.call(key, r)\ndef other():\n    import json as svc\n"
                           "    return svc\n"),
    ("app/api/made_up.py", "svc = None\ndef send(key, r):\n    from app.ai import claude as svc\n"
                           "    return svc.call(key, r)\n"),
    ("app/api/made_up.py", "from app.ai import claude\nif claude:\n    sender = claude\ndef send(key, r):\n"
                           "    return sender.call(key, r)\n"),
    ("app/api/made_up.py", "try:\n    from app.ai import claude as sender\nexcept ImportError:\n"
                           "    sender = None\ndef send(key, r):\n    return sender.call(key, r)\n"),
    ("scripts/made_up.py", "from app.ai import claude\nc = claude\ndef send(key, r):\n"
                           "    return c.call(key, r)\n"),
    ("eval/made_up.py", "from app.ai import drafting\nd = drafting\ndef f(b, key):\n"
                        "    return d.produce(b, use='claude', key=key)\n"),
    ("scripts/made_up.py", "from app.ai import claude\nsend = claude.call\ndef f(key, r):\n"
                           "    return send(key, r)\n"),
], ids=["shadowed-local-import", "shadowed-by-a-constant", "alias-inside-an-if", "alias-inside-a-try",
        "module-alias-in-scripts", "module-alias-in-eval", "function-alias-in-scripts"])
def test_every_binding_of_a_name_and_a_module_level_alias_are_followed(rel, source):
    # D/c70_adv5_findings.md caps-3: each was [] (zz_b, zz_e, scripts/zz_c), and each sent with AI_DRAFTS off
    assert scan(rel, source)[0], scan(rel, source)


def test_a_class_named_like_a_sender_holds_no_chain_in_its_body():
    # N3438: a class's own body is in no def - a class named `call` in claude.py is no sender
    source = "def _send(k):\n    return 1\nclass call:\n    sent = _send\n"
    assert len(scan("app/ai/claude.py", source)[0]) == 1


# --- K-h2 (D/c70_adv7_findings.md caps-1; design call N3482): rule 2 lets through only the senders that claim
# the permit; claude._send and client.built, which claim none, only on claude.py's own call path -------------
SEND_IN_WORK = ("import time\nfrom app.ai import caps, claude\ndef test_call(db, request):\n"
                "    return caps.guarded(db, caps.size_of({'m': 1}), max_tokens=16, fallback=False,\n"
                "                        work=lambda key, on_end: claude._send(key, request, None, "
                "time.monotonic()))\n")
BUILT_IN_WORK = ("from app.ai import caps, client\ndef _ask(made, request):\n    with made as c:\n"
                 "        return c.beta.messages.create(**request)\ndef test_call(db, request):\n"
                 "    return caps.guarded(db, caps.size_of({'m': 1}), max_tokens=16, fallback=False,\n"
                 "                        work=lambda key, on_end: _ask(client.built(key), request))\n")


@pytest.mark.parametrize("rel, source, sender", [
    ("app/api/zz_probe.py", SEND_IN_WORK, "app.ai.claude._send"),
    ("app/api/zz_probe.py", BUILT_IN_WORK, "app.ai.client.built"),
    ("app/ai/drafting.py", "from app.ai import claude\ndef produce(b, key):\n"
                           "    return claude._send(key, {}, None, 0)\n", "app.ai.claude._send"),
    ("app/ai/drafting.py", "from app.ai import client\ndef _from_claude(key):\n"
                           "    with client.built(key) as c:\n        return c\n", "app.ai.client.built"),
    ("app/ai/claude.py", "def _send(k, r):\n    return 1\ndef draft(key):\n    return _send(key, {})\n",
     "app.ai.claude._send"),
    ("app/ai/claude.py", "from app.ai import client\ndef call(key, r):\n    with client.built(key) as c:\n"
                         "        return c\n", "app.ai.client.built"),
], ids=["send-in-work", "built-in-work", "send-in-produce", "built-in-from-claude", "send-in-draft",
        "built-in-call"])
def test_a_sender_that_claims_no_permit_is_named_only_on_claude_pys_call_path(rel, source, sender):
    # D/c70_adv7_findings.md caps-1: the check's two work= lambdas were rule 2's "guarded" places, wrong=[]
    wrong, guarded, _, _ = scan(rel, source)
    assert [name for _, _, name in wrong] == [sender] and guarded == [], (wrong, guarded)


def test_claude_pys_call_path_names_send_and_built():
    source = ("from functools import partial\nfrom app.ai import client\n"
              "def _send(key, request, permit=None):\n    with client.built(key, permit=permit) as c:\n"
              "        return c\ndef call(key, request):\n    return partial(_send, key, request)\n")
    wrong, _, chain, _ = scan("app/ai/claude.py", source)
    assert wrong == []
    assert set(chain) == {("app/ai/claude.py", "_send", "app.ai.client.built"),
                          ("app/ai/claude.py", "call", "app.ai.claude._send")}


def test_rule_two_lets_the_claiming_senders_through():
    # the four that claim the permit at run time - claude.call itself, and draft, produce, _from_claude by it
    for target in ("claude.call(key, r)", "claude.draft(key, model='m', system='s', user='u', schema={})",
                   "drafting.produce(b, use='claude', key=key)", "drafting._from_claude(b, key=key)"):
        source = HEAD + GUARDED_CALL.format("work=lambda key, on_end: " + target)
        wrong, guarded, _, _ = scan("app/api/made_up.py", source)
        assert wrong == [] and len(guarded) == 1, (target, wrong)


# --- K-h2 (D/c70_adv7_findings.md caps-2; design call N3484): the key's column through its table - the
# table's own Column, the AIProvider table and its mapper - named only where the key's column may be ---------
KEY_SELECT = "from sqlalchemy import select\nfrom app.db import models as m\ndef key(db):\n    return "


@pytest.mark.parametrize("source", [
    KEY_SELECT + "db.execute(select(m.AIProvider.__table__.c.api_key)).scalar()\n",
    KEY_SELECT + "db.execute(select(m.AIProvider.__table__.c['api_key'])).scalar()\n",
    KEY_SELECT + "dict(db.execute(select(m.AIProvider.__table__)).mappings().one())\n",
    "from app.db.models import AIProvider\ndef key(db):\n"
    "    return db.execute(AIProvider.__table__.select())\n",
    KEY_SELECT + "db.execute(select(m.AIProvider.__mapper__.c.api_key)).scalar()\n",
    "from app.db import models as m\ncolumn = m.AIProvider.__mapper__.columns['api_key']\n",
    "from app.db import models as m\nkey_column = m.AIProvider.__table__.c.api_key\n",
], ids=["the-tables-column", "by-its-name", "the-whole-table", "the-tables-select", "the-mappers-column",
        "the-mappers-columns", "a-module-constant"])
def test_the_key_column_through_its_table_is_reported(source):
    # D/c70_adv7_findings.md caps-2: the first three returned the decrypted key - a Core select decrypts it,
    # the deferred raiseload covers the ORM's entity loads alone - and the scan said wrong=[]
    assert len(scan("app/api/made_up.py", source)[0]) == 1, scan("app/api/made_up.py", source)[0]


def test_the_forms_defaults_are_read_through_the_table_and_the_factory_may_read_the_key_by_it():
    defaults = ("from app.db import models as m\ndef _column_default(name):\n"
                "    return m.AIProvider.__table__.c[name].default.arg\n")
    assert scan("app/ai/provider.py", defaults)[0] == []              # provider.DEFAULTS: never a value
    assert len(scan("app/ai/provider.py", defaults.replace("_column_default", "other"))[0]) == 1
    assert len(scan("app/api/made_up.py", defaults)[0]) == 1
    key = defaults.replace("c[name].default.arg", "c.api_key")         # the key's Column: the column's rule
    assert len(scan("app/ai/provider.py", key)[0]) == 1
    assert scan("app/ai/client.py", key.replace("_column_default", "key_for_call"))[0] == []
    other_table = "from app.db import models as m\ndef f():\n    return m.AIDay.__table__\n"
    assert scan("app/ai/caps.py", other_table)[0] == []                # another table: nothing of the key


# --- K-h3 (D/c70_adv8_findings.md kh2-2; design call N3505): the key's one read - models.ai_key_read and its
# context variable, inside which alone the column's own type decrypts (N3327) - opened only in
# client.key_for_call, kept in models.py
@pytest.mark.parametrize("rel, source", [
    ("app/api/made_up.py", "from app.db import models as m\ndef status(db):\n    with m.ai_key_read():\n"
                           "        return db.get(m.AIProvider, m.AI_PROVIDER_ROW)\n"),
    ("app/api/made_up.py", "from app.db.models import ai_key_read as opened\ndef f(read):\n"
                           "    with opened():\n        return read()\n"),
    ("app/api/made_up.py", "from app.db.models import _AI_KEY_READ\ndef f():\n    _AI_KEY_READ.set(True)\n"),
    ("app/api/made_up.py", "from app.db import models\nGRANT = models.ai_key_read\n"),
    ("app/ai/client.py", "from app.db import models as m\ndef built(key):\n    with m.ai_key_read():\n"
                         "        return key\n"),
    ("scripts/made_up.py", "from app.db import models as m\nwith m.ai_key_read():\n    pass\n"),
], ids=["opened-in-a-route", "by-another-name", "its-context-variable", "a-module-constant",
        "in-the-factorys-other-function", "in-scripts"])
def test_the_keys_one_read_is_opened_nowhere_else(rel, source):
    # the grant is what decrypts the column now: opened elsewhere, any load there would read the key
    wrong = scan(rel, source)[0]
    assert [name for _, _, name in wrong] in ([KEY_GRANT], ["app.db.models._AI_KEY_READ"]), wrong


def test_the_factorys_read_opens_the_grant_and_models_keeps_it():
    read = ("from sqlalchemy import select\nfrom app.db import models as m\ndef key_for_call(db):\n"
            "    with m.ai_key_read():\n        return db.execute(select(m.AIProvider.api_key)).scalar()\n")
    wrong, _, _, found = scan("app/ai/client.py", read)
    assert wrong == [] and found == [("app/ai/client.py", "key_for_call", KEY_GRANT)]
    assert sorted(name for _, _, name in scan("app/ai/client.py", read.replace("key_for_call", "other"))[0]) \
        == [KEY_COLUMN, KEY_GRANT]
    kept = ("from contextlib import contextmanager\nfrom contextvars import ContextVar\n"
            "_AI_KEY_READ = ContextVar('ai_key_read', default=False)\n@contextmanager\ndef ai_key_read():\n"
            "    token = _AI_KEY_READ.set(True)\n    yield\n    _AI_KEY_READ.reset(token)\n"
            "class AIKeySecret:\n    def process_result_value(self, value, dialect):\n"
            "        return _AI_KEY_READ.get()\n")
    assert scan("app/db/models.py", kept)[0] == []          # its own definitions and uses
