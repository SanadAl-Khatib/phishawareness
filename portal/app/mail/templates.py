"""The portal's account emails, as plain text - its own copy of the
backend's templates (decision E); the helpers above the messages are the
backend's, unchanged.

Rules (Phase 5 decisions): an activation, confirmation or reset email
carries exactly ONE link - the single-use, expiring account link it is
about; a security notice carries NO link at all and tells the reader to open
the portal themselves. Every value put into a message is made one line and link-free
first (_value), so an organisation name, a browser string or a note can
neither add a header nor smuggle in text a mail client would make clickable.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from urllib.parse import urlsplit

from app.config import settings
from app.mail.mailer import InvalidMail, Mail

FOOTER = "--\nAwareness Portal account email. It was sent automatically; replies are not read."

# Dots that NFKC leaves alone but a mail client may still read as a dot.
_DOT_LOOKALIKES = str.maketrans(dict.fromkeys(
    "\u3002\uff61\u06d4\u0701\u0702\u2e33\u2e3c\ua60e", "."))
_INNER_DOT = re.compile(r"(?<=\S)\.(?=\S)")
# A colon glued to what follows ("https://", "tel:+1...", "x_https://"),
# whatever comes before it - but not one between two digits (14:00).
_SCHEME = re.compile(r"(?<=[^\s\d\[]):(?=\S)|(?<=\d):(?=[^\s\d])")


def _value(text, limit: int) -> str:
    """One line of plain text, at most `limit` characters before defanging,
    that no mail client turns into something to open: compatibility forms
    are folded first (NFKC: full-width dots, circled letters), invisible and
    bidi format characters dropped, line breaks made spaces; then every dot
    between two non-spaces becomes "[.]" (IP addresses and versions too), a
    scheme glued to its address "https[:]//..." or "tel[:]+1...", and a
    backslash "\u29f5" (Outlook opens UNC paths such as \\\\host\\share).
    Callers still pass facts the system made (a browser family, an IP
    prefix), never a raw User-Agent: phone numbers, for one, stay as typed."""
    v = unicodedata.normalize("NFKC", str(text or ""))
    v = "".join(" " if unicodedata.category(c) in ("Cc", "Zl", "Zp") else c
                for c in v if unicodedata.category(c) != "Cf")
    v = " ".join(v.translate(_DOT_LOOKALIKES).split())
    if len(v) > limit:
        v = v[:limit - 1].rstrip() + "\u2026"
    v = v.replace("\\", "\u29f5")
    return _INNER_DOT.sub("[.]", _SCHEME.sub("[:]", v))


def _origin(url: str) -> tuple:
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    return scheme, (parts.hostname or "").lower(), parts.port or {"https": 443, "http": 80}.get(scheme)


def _check_link(link: str) -> str:
    """One plain URL on the portal's own origin (PORTAL_URL) - so a link
    can never point where a request's Host header says - https outside
    development; no userinfo, no backslash (Python and browsers disagree on
    which host "https://evil" + backslash + "@good/" names), ASCII only."""
    try:
        ok = (isinstance(link, str) and len(link) <= 2048 and link.isascii()
              and link.count("://") == 1 and "\\" not in link
              and not any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in link))
        parts = urlsplit(link) if ok else None
        ok = (ok and parts.scheme in ("https", "http") and "@" not in parts.netloc
              and _origin(link) == _origin(settings.PORTAL_URL)
              and (parts.scheme == "https" or settings.is_development()))
    except ValueError:  # a port out of range, an unclosed [IPv6
        ok = False
    if not ok:
        raise InvalidMail("an account link must be one URL on the portal's own address "
                          "(PORTAL_URL), https outside development")
    return link


def _hours(n: int) -> str:
    if not isinstance(n, int) or n < 1:
        raise ValueError("expires_hours must be a whole number of hours")
    return "1 hour" if n == 1 else f"{n} hours"


def activation(to: str, *, link: str, expires_hours: int) -> Mail:
    """Roster-only sign-up (audit H3): sent only when the address belongs to
    someone on the organisation's roster; using the link is what creates a
    usable account (confirmed address + a password of their own)."""
    body = (
        "Hello,\n\n"
        "Someone asked to create an Awareness Portal account for this address - the portal "
        "where your organisation's security-awareness training is done.\n\n"
        f"To confirm the address and choose your password, open this link within "
        f"{_hours(expires_hours)}:\n\n{_check_link(link)}\n\n"
        "The link works once. If you did not ask for this, ignore this email: no account is "
        "created unless the link is used.\n\n" + FOOTER)
    return Mail(to=to, subject="Confirm your email to start using the Awareness Portal",
                body=body, kind="activation")


# What led to a confirmation email (review RF5): its opening line and advice.
_CONFIRM_REASONS = {
    "sign_in": (
        "Someone just signed in to an Awareness Portal account that uses this address.",
        "If you did not just try to sign in, someone else knows the password of an account "
        "in your name"),
    "request": (
        "Someone asked for an Awareness Portal email for this address - to create an "
        "account or to choose a new password - and an account already uses it.",
        "If you did not ask for this, the account may have been created in your name by "
        "someone else"),
}


def address_confirmation(to: str, *, link: str, expires_hours: int, reason: str) -> Mail:
    """An account made before the portal confirmed addresses (Phase 5c Gate 1,
    Q1). Whoever made it chose its password, so the link also sets a new one:
    confirming must never hand the account to someone else who knows the old
    password. `reason` is "sign_in" (a correct sign-in) or "request" (a sign-up
    or "forgot password") - only a sign-in means someone knows the password."""
    if reason not in _CONFIRM_REASONS:
        raise ValueError(f"unknown confirmation reason {reason!r}")
    happened, advice = _CONFIRM_REASONS[reason]
    body = (
        "Hello,\n\n"
        f"{happened} The account was created before the portal confirmed email addresses, so "
        "the address needs confirming once.\n\n"
        f"To confirm it and choose a new password, open this link within "
        f"{_hours(expires_hours)}:\n\n{_check_link(link)}\n\n"
        f"The link works once. Until it is used, nobody can sign in to the account. {advice}: "
        "open the link to take it over with a password of your own, and tell your "
        "administrator.\n\n" + FOOTER)
    return Mail(to=to, subject="Confirm your email to keep using the Awareness Portal",
                body=body, kind="confirm")


# What led to a reset email (Gate 2, G2-F 4 - the backend's, for the portal):
# its opening line. Its closing follows whether the old password still works
# (`set_aside`). An administrator here mails no reset link (they reset two-step
# sign-in only).
_RESET_REASONS = {
    "asked": "Someone asked to reset the password of your Awareness Portal account.",   # Forgot password?
    "wasnt_me": "You said a sign-in to your Awareness Portal account wasn't you.",       # the Security page
}


def password_reset(to: str, *, link: str, expires_hours: int, set_aside: bool = False,
                   reason: str = "asked") -> Mail:
    """`set_aside`: the account's password has already stopped working ("This
    wasn't me" - security.RESET_BY_OWNER): ignored, this email would leave the
    account locked out, so it must not say the password stays (7a browser check
    D1, N120). `reason` (_RESET_REASONS): what led to it - the opening says so
    (G2-F 4). Everything else is the same."""
    closing = ("Your old password no longer works. Use the link above to choose a new one."
               if set_aside else
               "If you did not ask for this, ignore this email: your password stays as it is.")
    body = (
        "Hello,\n\n"
        f"{_RESET_REASONS[reason]}\n\n"
        f"To choose a new password, open this link within {_hours(expires_hours)}:\n\n"
        f"{_check_link(link)}\n\n"
        f"The link works once. {closing}\n\n" + FOOTER)
    return Mail(to=to, subject="Reset your Awareness Portal password", body=body, kind="reset")


IF_YOU = "If this was you, there is nothing to do."


def security_notice(to: str, *, headline: str,
                    facts: Iterable[tuple[str, str]] = (), if_you: str = IF_YOU,
                    closing: str | None = None) -> Mail:
    """Something happened to the account (a repeated sign-up, a password
    change...). `facts` are (label, value) lines such as ("When", "...").
    `if_you`: what the employee does if it was them - by default nothing; a
    sign-in Block stopped says what lets it through instead (Phase 7b, N278's
    twin). `closing`: in place of both - what an administrator did to the
    account is not the employee's own act (an "Allow until" and its Remove,
    FX34)."""
    head = _value(headline, 120)
    lines = [f"{_value(label, 40)}: {_value(value, 200)}" for label, value in facts]
    said = _value(closing, 400) if closing is not None else (
        f"{_value(if_you, 400)} If it was not, open the Awareness Portal "
        "yourself - type its address or use your own bookmark, not a link in an email - "
        "go to its Security page, and tell your administrator.")
    body = (
        f"{head}\n\n" + "".join(f"{line}\n" for line in lines) + ("\n" if lines else "") +
        f"{said}\n\n"
        "This notice has no links on purpose: the portal never puts links in security "
        "notices, so a message like this one that asks you to click something is not "
        "from us.\n\n" + FOOTER)
    return Mail(to=to, subject=f"Awareness Portal security notice: {head}", body=body,
                kind="notice")
