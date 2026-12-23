"""Phase 6c step 2: the portal's two-step code is a PINNED copy of the backend's
(handoff note C10; P4).

The two services are separate deployable codebases (both packages are `app`), so
the portal keeps its own copy of the code arithmetic (totp.py), the QR rows
(qr.py) and the store (mfa.py) - as it does crypto.py. A copy that drifts would
make a portal employee's codes, tries and locks differ from a console user's
without anyone deciding so. So each copy must be exactly its backend original
with the substitutions listed here (the portal's model names, its person lock,
its imports) and a header line: change the backend's, then the portal's - or
this fails. The backend's own tests of totp.py and qr.py are copied the same
way and run here against the portal's copies (the RFC 6238 vectors included).
"""
import ast
from datetime import timedelta
from pathlib import Path

import pytest

PORTAL = Path(__file__).resolve().parents[2]
BACKEND = PORTAL.parent / "backend"
HEADER = "# A deliberate copy of backend/{path} - test_two_step_copy.py keeps the two the same.\n"

_BACKEND_IMPORTS = (
    "from app.accounts import sessions, totp\n"
    "from app.accounts.setup import ALPHABET, LENGTH  # recovery codes look like setup codes\n"
    "from app.crypto import CryptoError\n"
    "from app.db import models as m\n"
    "from app.timeutil import AHEAD, as_utc\n")
_PORTAL_IMPORTS = (
    "from app import models as m\n"
    "from app import sessions\n"
    "from app.accounts import totp\n"
    "from app.crypto import CryptoError\n"
    "from app.timeutil import AHEAD, as_utc\n")
# the backend's setup-code alphabet: the portal has no setup codes, so it is
# written out here (test_the_recovery_code_alphabet_is_the_backends)
ALPHABET_LINES = ('ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"   # 32 symbols: no 0/O, no 1/I\n'
                  "LENGTH = 16                                     # 80 bits, shown as "
                  "XXXX-XXXX-XXXX-XXXX\n")

# (portal path, backend path, [(backend text, portal text, how many times)])
COPIES = [
    # P8: the portal's entry in an authenticator app is not the console's - one
    # person (an employee who also has a console account) may have both
    ("app/accounts/totp.py", "app/accounts/totp.py", [
        ('ISSUER = "PhishAwareness"  # the name the account is listed under in the app',
         'ISSUER = "Awareness Portal"  # the name the account is listed under in the app (P8)', 1),
        ('the account is listed as "PhishAwareness (account)"',
         'the account is listed as "Awareness Portal (account)"', 1),
    ]),
    ("app/accounts/qr.py", "app/accounts/qr.py", []),
    ("app/accounts/mfa.py", "app/accounts/mfa.py", [
        (_BACKEND_IMPORTS, _PORTAL_IMPORTS, 1),
        ("\nTRIES_PER_SIGN_IN = 5 ",
         "\n# recovery codes look like the backend's setup codes\n" + ALPHABET_LINES
         + "TRIES_PER_SIGN_IN = 5 ", 1),
        ("sessions.lock_person(db, user_id)", "sessions.lock_subject(db, sessions.EMPLOYEE, user_id)", 6),
        ("first (sessions.lock_person)", "first (sessions.lock_subject)", 1),
        ("m.UserTotp", "m.PortalUserTotp", 20),
        ("m.RecoveryCode", "m.PortalRecoveryCode", 12),
    ]),
    # how large a request may be (the final security review, N3766): the same rule, each app's own limits
    # (main.py _body_limit)
    ("app/body_limit.py", "app/api/body_limit.py", []),
    ("app/tests/asgi_cases.py", "app/tests/asgi_cases.py", []),
    ("app/tests/test_totp.py", "app/tests/test_totp.py", [
        ("otpauth://totp/PhishAwareness:", "otpauth://totp/Awareness%20Portal:", 2),
        ("issuer=PhishAwareness&", "issuer=Awareness%20Portal&", 1),
    ]),
    ("app/tests/test_qr.py", "app/tests/test_qr.py", []),
]


def expected(portal_path: str, backend_path: str, subs) -> str:
    """The portal file as the backend's original makes it."""
    text = (BACKEND / backend_path).read_bytes().decode("utf-8")
    for old, new, times in subs:
        assert text.count(old) == times, (
            f"backend/{backend_path} changed: {old!r} is there {text.count(old)} time(s), "
            f"not {times} - carry the change over to portal/{portal_path} and this list")
        text = text.replace(old, new)
    return HEADER.format(path=backend_path) + text


@pytest.mark.parametrize("portal_path,backend_path,subs", COPIES, ids=[c[0] for c in COPIES])
def test_the_portal_copy_is_the_backend_original(portal_path, backend_path, subs):
    got = (PORTAL / portal_path).read_bytes().decode("utf-8")
    assert got == expected(portal_path, backend_path, subs), (
        f"portal/{portal_path} is no longer backend/{backend_path} with the listed "
        "substitutions - change both, and this list, together")


def test_the_recovery_code_alphabet_is_the_backends():
    setup = (BACKEND / "app" / "accounts" / "setup.py").read_bytes().decode("utf-8")
    for line in ALPHABET_LINES.splitlines(keepends=True):
        assert line in setup


def test_the_mail_viewers_know_the_same_proxies():
    """What tells that a request came through a proxy: the backend's viewer, its landing page and the
    portal's viewer keep one rule (the final security review, po-auth-7; N3769)."""
    def rule(path):
        tree = ast.parse(path.read_bytes().decode("utf-8"))
        return [ast.unparse(node) for node in tree.body
                if (isinstance(node, ast.Assign) and node.targets[0].id == "_PROXY_HEADERS")
                or (isinstance(node, ast.FunctionDef) and node.name == "_through_a_proxy")]
    ours, theirs = rule(PORTAL / "app/routes_dev.py"), rule(BACKEND / "app/api/routes_dev.py")
    assert len(theirs) == 2 and ours == theirs


def test_the_limits_are_the_backends():
    """The numbers a person meets (C10): 5 tries per sign-in and per waiting
    key, 10 wrong codes in 15 minutes or 30 in a day lock checking, the
    ladder, 30 minutes for a new key, ten recovery codes."""
    from app.accounts import mfa
    assert (mfa.TRIES_PER_SIGN_IN, mfa.LOCK_AFTER, mfa.DAY_AFTER, mfa.RECOVERY_CODES) == (5, 10, 30, 10)
    assert (mfa.LOCK_WINDOW, mfa.DAY, mfa.LOCK_AGAIN) == (
        timedelta(minutes=15), timedelta(hours=24), timedelta(hours=24))
    assert mfa.LOCK_FOR == (timedelta(minutes=15), timedelta(hours=1), timedelta(hours=4),
                            timedelta(hours=24))
    assert mfa.WAITS_FOR == timedelta(minutes=30)


# The limits the portal's own modules copy from the backend's (6c review PY6 /
# FX8). mfa.py is pinned above line for line, but its `WAITS_FOR =
# sessions.ENROL_FOR` resolves in each package's OWN sessions.py - and the rest
# of the portal's sessions.py ("the rules are the backend's, copied") is no
# pinned copy at all - so a backend PENDING_FOR or ENROL_FOR that moved (or an
# IDLE, an ABSOLUTE...) passed every test here while an employee's sign-in, its
# new key's wait and a console user's drifted apart. Compared with the BACKEND'S
# values, read from its source: it cannot be imported (both packages are `app`,
# so `import app.accounts.sessions` here is the portal's).
SESSION_LIMITS = ("IDLE", "ABSOLUTE", "PENDING_FOR", "ENROL_FOR", "TOUCH_EVERY", "TOUCH_WAIT_MS",
                  "TOUCH_RETRY", "UA_MAX")


def _number(node: ast.expr, where: str):
    """An int, or a timedelta(...) of int keywords - the only shapes a limit has."""
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return node.value
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "timedelta"
            and not node.args and node.keywords
            and all(k.arg and isinstance(k.value, ast.Constant) and type(k.value.value) is int
                    for k in node.keywords)):
        return timedelta(**{k.arg: k.value.value for k in node.keywords})
    raise AssertionError(f"{where} = {ast.unparse(node)}: not a number or a timedelta of numbers - "
                         "read it in test_two_step_copy.py some other way")


def backend_limits(path: str, names) -> dict:
    """The values the backend's module `path` gives `names` at its top level."""
    tree = ast.parse((BACKEND / path).read_bytes().decode("utf-8"))
    got = {}
    for node in tree.body:
        target = (node.targets[0] if isinstance(node, ast.Assign) and len(node.targets) == 1
                  else node.target if isinstance(node, ast.AnnAssign) and node.value is not None
                  else None)
        if isinstance(target, ast.Name) and target.id in names:
            got[target.id] = _number(node.value, f"backend/{path} {target.id}")
    missing = sorted(set(names) - got.keys())
    assert not missing, f"backend/{path} no longer sets {missing} - carry the change over to the portal"
    return got


def test_the_session_limits_are_the_backends():
    """5 minutes for the code, 30 to set two-step sign-in up (and for a new
    key's first code - mfa.WAITS_FOR), 30 idle, 8 hours at most, the touch
    rules: the backend's numbers, whatever they are now."""
    from app import sessions
    from app.accounts import mfa
    backend = backend_limits("app/accounts/sessions.py", SESSION_LIMITS)
    assert {name: getattr(sessions, name) for name in SESSION_LIMITS} == backend
    assert mfa.WAITS_FOR == backend["ENROL_FOR"]


def test_the_sign_in_wait_is_the_backends():
    """How long a sign-in waits for the database before "busy" (the backend's
    review FX1, copied into the portal's security.py)."""
    from app import security
    backend = backend_limits("app/api/two_step.py", ("SIGN_IN_WAIT_MS",))
    assert security.SIGN_IN_WAIT_MS == backend["SIGN_IN_WAIT_MS"]
