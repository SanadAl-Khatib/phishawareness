"""The account emails, as plain text.

Rules (Phase 5 decisions): a setup, invite or reset email carries exactly
ONE link - the single-use, expiring account link it is about; a security
notice carries NO link at all and tells the reader to open PhishAwareness
themselves. Every value put into a message is made one line and link-free
first (_value), so an organisation name, a browser string or a note can
neither add a header nor smuggle in text a mail client would make clickable.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from urllib.parse import urlsplit

from app.config import settings
from app.mail.mailer import InvalidMail, Mail

FOOTER = "--\nPhishAwareness account email. It was sent automatically; replies are not read."
ROLE_NAMES = {"super_admin": "super administrator", "org_admin": "organisation administrator",
              "operator": "operator", "dept_viewer": "department viewer"}

_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f  ]+")
_WIDE_DOTS = str.maketrans({"。": ".", "．": ".", "｡": "."})
_DOMAIN_DOT = re.compile(r"(?<=[\w-])\.(?=[^\W\d_])")  # evil.example, not 120.0 or 203.0


def _value(text, limit: int) -> str:
    """One line, at most `limit` characters, nothing a mail client would
    turn into a link: "https://evil.example" becomes "https[:]//evil[.]example"."""
    v = " ".join(_CONTROL.sub(" ", str(text or "")).translate(_WIDE_DOTS).split())
    if len(v) > limit:
        v = v[:limit - 1].rstrip() + "…"
    return _DOMAIN_DOT.sub("[.]", v.replace("://", "[:]//"))


def _origin(url: str) -> tuple:
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    return scheme, (parts.hostname or "").lower(), parts.port or {"https": 443, "http": 80}.get(scheme)


def _check_link(link: str) -> str:
    """One plain URL on the console's own origin (CONSOLE_URL) - so a link
    can never point where a request's Host header says - https in
    production; no userinfo, no backslash (Python and browsers disagree on
    which host "https://evil" + backslash + "@good/" names), ASCII only."""
    try:
        ok = (isinstance(link, str) and len(link) <= 2048 and link.isascii()
              and link.count("://") == 1 and "\\" not in link
              and not any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in link))
        parts = urlsplit(link) if ok else None
        ok = (ok and parts.scheme in ("https", "http") and "@" not in parts.netloc
              and _origin(link) == _origin(settings.CONSOLE_URL)
              and (parts.scheme == "https" or not settings.is_production()))
    except ValueError:  # a port out of range, an unclosed [IPv6
        ok = False
    if not ok:
        raise InvalidMail("an account link must be one URL on the console's own address "
                          "(CONSOLE_URL), https in production")
    return link


def _hours(n: int) -> str:
    if not isinstance(n, int) or n < 1:
        raise ValueError("expires_hours must be a whole number of hours")
    return "1 hour" if n == 1 else f"{n} hours"


def setup_confirmation(to: str, *, link: str, expires_hours: int) -> Mail:
    """First run: confirms the super administrator's address (decision H)."""
    body = (
        "Hello,\n\n"
        "Someone entered this installation's one-time setup code and named this address "
        "as the PhishAwareness super administrator.\n\n"
        f"To confirm the address and choose your password, open this link within "
        f"{_hours(expires_hours)}:\n\n{_check_link(link)}\n\n"
        "The link works once. If you did not start the setup, ignore this email: "
        "nothing is created until the link is used.\n\n" + FOOTER)
    return Mail(to=to, subject="Confirm your email to finish setting up PhishAwareness",
                body=body, kind="setup")


def invite(to: str, *, org_name: str, role: str, link: str, expires_hours: int) -> Mail:
    """An administrator invites someone; accepting = choosing a password."""
    if role not in ROLE_NAMES:
        raise InvalidMail(f"unknown role {role!r}")
    org = _value(org_name, 80) or "your organisation"
    name = ROLE_NAMES[role]
    body = (
        "Hello,\n\n"
        f"An administrator invited you to join {org} on PhishAwareness as "
        f"{'an' if name[0] in 'aeiou' else 'a'} {name}.\n\n"
        f"To accept, choose your password within {_hours(expires_hours)}:\n\n"
        f"{_check_link(link)}\n\n"
        "The link works once. If you were not expecting this invitation, ignore this "
        "email: nothing happens unless the link is used.\n\n" + FOOTER)
    return Mail(to=to, subject=f"You are invited to PhishAwareness ({org})", body=body,
                kind="invite")


def password_reset(to: str, *, link: str, expires_hours: int) -> Mail:
    body = (
        "Hello,\n\n"
        "Someone asked to reset the password of your PhishAwareness account.\n\n"
        f"To choose a new password, open this link within {_hours(expires_hours)}:\n\n"
        f"{_check_link(link)}\n\n"
        "The link works once. If you did not ask for this, ignore this email: your "
        "password stays as it is.\n\n" + FOOTER)
    return Mail(to=to, subject="Reset your PhishAwareness password", body=body, kind="reset")


def security_notice(to: str, *, headline: str,
                    facts: Iterable[tuple[str, str]] = ()) -> Mail:
    """Something happened to the account (a sign-in, a password change...).
    `facts` are (label, value) lines such as ("Browser", "Chrome on Windows")."""
    head = _value(headline, 120)
    lines = [f"{_value(label, 40)}: {_value(value, 200)}" for label, value in facts]
    body = (
        f"{head}\n\n" + "".join(f"{line}\n" for line in lines) + ("\n" if lines else "") +
        "If this was you, there is nothing to do. If it was not, open PhishAwareness "
        "yourself - type its address or use your own bookmark, not a link in an email - "
        "go to Security, and tell your administrator.\n\n"
        "This notice has no links on purpose: PhishAwareness never puts links in security "
        "notices, so a message like this one that asks you to click something is not "
        "from us.\n\n" + FOOTER)
    return Mail(to=to, subject=f"PhishAwareness security notice: {head}", body=body,
                kind="notice")
