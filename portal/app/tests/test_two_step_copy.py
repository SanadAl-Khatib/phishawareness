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
from pathlib import Path

import pytest

PORTAL = Path(__file__).resolve().parents[2]
BACKEND = PORTAL.parent / "backend"
HEADER = "# A deliberate copy of backend/{path} - test_two_step_copy.py keeps the two the same.\n"

_BACKEND_IMPORTS = (
    "from app.accounts import sessions, totp\n"
    "from app.accounts.setup import ALPHABET, LENGTH  # recovery codes look like setup codes\n"
    "from app.db import models as m\n"
    "from app.timeutil import as_utc\n")
_PORTAL_IMPORTS = (
    "from app import models as m\n"
    "from app import sessions\n"
    "from app.accounts import totp\n"
    "from app.timeutil import as_utc\n")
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
        ("m.UserTotp", "m.PortalUserTotp", 19),
        ("m.RecoveryCode", "m.PortalRecoveryCode", 12),
    ]),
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


def test_the_limits_are_the_backends():
    """The numbers a person meets (C10): 5 tries per sign-in and per waiting
    key, 10 wrong codes in 15 minutes or 30 in a day lock checking, the
    ladder, 30 minutes for a new key, ten recovery codes."""
    from datetime import timedelta

    from app.accounts import mfa
    assert (mfa.TRIES_PER_SIGN_IN, mfa.LOCK_AFTER, mfa.DAY_AFTER, mfa.RECOVERY_CODES) == (5, 10, 30, 10)
    assert (mfa.LOCK_WINDOW, mfa.DAY, mfa.LOCK_AGAIN) == (
        timedelta(minutes=15), timedelta(hours=24), timedelta(hours=24))
    assert mfa.LOCK_FOR == (timedelta(minutes=15), timedelta(hours=1), timedelta(hours=4),
                            timedelta(hours=24))
    assert mfa.WAITS_FOR == timedelta(minutes=30)
