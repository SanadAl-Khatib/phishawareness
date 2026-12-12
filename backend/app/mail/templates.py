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
import unicodedata
from collections.abc import Iterable
from datetime import datetime
from urllib.parse import urlsplit

from app.config import settings
from app.mail.mailer import InvalidMail, Mail

FOOTER = "--\nPhishAwareness account email. It was sent automatically; replies are not read."
# Where an account's Security is (Gate 2, G2-F 1): the console has no Security tab - it is a
# section of the Account view, which the side menu opens (Phase 8's layout: S14 / item 11,
# N1507). The same words wherever PhishAwareness sends someone there (api/security.py's
# sentences, the console's SignedOut.jsx, the portal's admin pages).
WHERE_SECURITY = ("In the console, open Account in the side menu (on a phone: Menu, then Account). "
                  "Security is on that page.")
ROLE_NAMES = {"super_admin": "super administrator", "org_admin": "organisation administrator",
              "operator": "operator", "dept_viewer": "department viewer"}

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
    """One plain URL on the console's own origin (CONSOLE_URL) - so a link
    can never point where a request's Host header says - https outside
    development; no userinfo, no backslash (Python and browsers disagree on
    which host "https://evil" + backslash + "@good/" names), ASCII only."""
    try:
        ok = (isinstance(link, str) and len(link) <= 2048 and link.isascii()
              and link.count("://") == 1 and "\\" not in link
              and not any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in link))
        parts = urlsplit(link) if ok else None
        ok = (ok and parts.scheme in ("https", "http") and "@" not in parts.netloc
              and _origin(link) == _origin(settings.CONSOLE_URL)
              and (parts.scheme == "https" or settings.is_development()))
    except ValueError:  # a port out of range, an unclosed [IPv6
        ok = False
    if not ok:
        raise InvalidMail("an account link must be one URL on the console's own address "
                          "(CONSOLE_URL), https outside development")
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


# What led to a reset email (Gate 2, G2-F 4): its opening line. Its closing
# follows whether the old password still works (`set_aside`).
_RESET_REASONS = {
    "asked": "Someone asked to reset the password of your PhishAwareness account.",      # Forgot password?
    "wasnt_me": "You said a sign-in to your PhishAwareness account wasn't you.",          # the Security page
    "admin": "An administrator asked for a link to reset the password of your PhishAwareness account.",
}


def password_reset(to: str, *, link: str, expires_hours: int, set_aside: bool = False,
                   reason: str = "asked") -> Mail:
    """`set_aside`: the account's password has already stopped working ("This
    wasn't me" - the RESET_BY_OWNER marker): ignored, this email would leave the
    account locked out, so it must not say the password stays (7a browser check
    D1, N120). `reason` (_RESET_REASONS): what led to it - the opening says so
    (G2-F 4); with the password still working, an administrator's reset does not
    tell the owner they asked (Gate 2 J1, N177). Everything else is the same."""
    if set_aside:
        closing = "Your old password no longer works. Use the link above to choose a new one."
    elif reason == "admin":
        closing = ("If you did not expect this, you can ignore this email: your password stays as "
                   "it is. Ask your administrator if you are unsure.")
    else:
        closing = "If you did not ask for this, ignore this email: your password stays as it is."
    body = (
        "Hello,\n\n"
        f"{_RESET_REASONS[reason]}\n\n"
        f"To choose a new password, open this link within {_hours(expires_hours)}:\n\n"
        f"{_check_link(link)}\n\n"
        f"The link works once. {closing}\n\n" + FOOTER)
    return Mail(to=to, subject="Reset your PhishAwareness password", body=body, kind="reset")


IF_YOU = "If this was you, there is nothing to do."


def security_notice(to: str, *, headline: str,
                    facts: Iterable[tuple[str, str]] = (), if_you: str = IF_YOU,
                    closing: str | None = None) -> Mail:
    """Something happened to the account (a sign-in, a password change...).
    `facts` are (label, value) lines such as ("Browser", "Chrome on Windows").
    `if_you`: what the owner does if it was them - by default nothing; a
    sign-in that was stopped says what lets it through (Phase 7b, N190).
    `closing`: in place of both - what an administrator did to the account
    is not the owner's own act (an "Allow until" and its Remove, FX34)."""
    head = _value(headline, 120)
    said = _value(closing, 400) if closing is not None else (
        f"{_value(if_you, 400)} If it was not, open PhishAwareness "
        "yourself - type its address or use your own bookmark, not a link in an email - "
        f"go to Security, and tell your administrator. {WHERE_SECURITY}")
    body = (
        f"{head}\n\n" + _lines(facts) + f"{said}\n\n"
        "This notice has no links on purpose: PhishAwareness never puts links in security "
        "notices, so a message like this one that asks you to click something is not "
        "from us.\n\n" + FOOTER)
    return Mail(to=to, subject=f"PhishAwareness security notice: {head}", body=body,
                kind="notice")


REVIEW_SUBJECT = "PhishAwareness: sign-in events wait for your review"
COUNTRIES_SUBJECT = "PhishAwareness: the sign-in countries check needs a look"   # Phase 7b, N345


def review_summary(to: str, *, accounts: int, events: int, high: int, notes: Iterable[str] = ()) -> Mail:
    """The administrators' daily summary of what is new on their "To review"
    list (Phase 7a, N20): how much - never what, and no link. `notes`: lines
    about the sign-in countries check (Phase 7b, N184, N208), after the
    entries - with no entry, the email is about them alone (N345)."""
    parts = []
    if events:
        what = (f"{events} {'entry' if events == 1 else 'entries'} about {accounts} "
                f"{'account' if accounts == 1 else 'accounts'}")
        parts.append(f"New on your To review list in PhishAwareness since the last summary: {what} - "
                     f"{high} of them high risk.")
    parts += notes
    parts.append(
        "Open PhishAwareness yourself - type its address or use your own bookmark, not a link in an "
        "email - and look under To review: each entry says what happened, and you mark it reviewed "
        "there." if events else
        "Open PhishAwareness yourself - type its address or use your own bookmark, not a link in an "
        "email - and look at the sign-in countries under Manage, then Settings.")
    parts.append("This summary has no links on purpose: PhishAwareness never puts links in security notices, "
                 "so a message like this one that asks you to click something is not from us.")
    return Mail(to=to, subject=REVIEW_SUBJECT if events else COUNTRIES_SUBJECT,
                body="\n\n".join(parts) + "\n\n" + FOOTER, kind="notice")


def portal_not_read(organisation: str, read_at: datetime | None) -> str:
    """One of review_summary's notes (Phase 7b review FX18, N501): the
    organisation's portal has not read the sign-in countries setting for an
    hour - when it last did, or that PhishAwareness has no record of a read.
    The organisation is named: a super administrator may hear it for
    several."""
    portal = f"the portal of {_value(organisation, 200)}"
    if read_at is None:
        said = (f"PhishAwareness has no record that {portal} has read the sign-in countries setting. "
                "Until it does")
    else:
        said = (f"T{portal[1:]} last read the sign-in countries setting from PhishAwareness at "
                f"{read_at:%Y-%m-%d %H:%M} UTC, more than an hour ago. Until it reads it again")
    return (f"{said}, the portal checks sign-ins with the last copy it has, or not by country at all if it "
            "has none. Ask the operator of the portal's server to check the portal's log.")


PORTAL_REVIEW_SUBJECT = "PhishAwareness: employee sign-in events wait on the portal's Activity page"
PORTAL_COUNTRIES_SUBJECT = "PhishAwareness: the portal's sign-in countries check needs a look"   # Phase 7b


def portal_review_summary(to: str, *, organisation: str, entries: int, employees: int, high: int,
                          notes: Iterable[str] = ()) -> Mail:
    """The daily summary of what is new on the organisation's portal's
    Activity page (Phase 7b, N200 - the portal does not know its
    administrators' addresses, N83): how much - never what, and no link; the
    numbers are the portal's, every word is this server's. The organisation
    is named first - a super administrator may hear it for several (N381).
    `notes`: the portal's lines about its own sign-in countries check (N184,
    N208) - with no entry, the email is about them alone."""
    parts = [f"Organisation: {_value(organisation, 200)}"]
    if entries:
        what = (f"{entries} {'entry' if entries == 1 else 'entries'} about {employees} "
                f"{'employee' if employees == 1 else 'employees'}")
        parts.append(f"New on the portal's Activity page since the last summary: {what} - {high} of them "
                     "high risk.")
    parts += notes
    parts.append(
        "Open the portal's admin pages yourself - type their address or use your own bookmark, not a link in "
        "an email - and look under Activity: each entry says what happened, and you mark it reviewed there."
        if entries else
        "The trusted countries are set in PhishAwareness: open it yourself - type its address or use your "
        "own bookmark, not a link in an email - and look at the sign-in countries under Manage, then "
        "Settings.")
    parts.append("This summary has no links on purpose: PhishAwareness never puts links in security notices, "
                 "so a message like this one that asks you to click something is not from us.")
    return Mail(to=to, subject=PORTAL_REVIEW_SUBJECT if entries else PORTAL_COUNTRIES_SUBJECT,
                body="\n\n".join(parts) + "\n\n" + FOOTER, kind="notice")


ADMIN_ALERT_CLOSING = (           # where the reset is, never "there" (Gate 2, G2-F 3)
    "The account's owner was told too. Open PhishAwareness yourself - type its address "
    "or use your own bookmark, not a link in an email - and look at it under To review. "
    "If you cannot reach the owner, you can send them a new reset link or reset their two-step "
    "sign-in: in the console, open Manage, then Users - the buttons are on the account's row. "
    "An organisation administrator's account is managed by the super administrator, who opens "
    "its organisation first.")


def admin_alert(to: str, *, headline: str, facts: Iterable[tuple[str, str]] = (),
                closing: str = ADMIN_ALERT_CLOSING) -> Mail:
    """An administrator is told of a high-risk event on an account of their
    organisation (Phase 7a: a copied device cookie, a lock of its code
    checks). No link, like every security notice; `facts` name the account.
    `closing`: what to do - by default, look and reset; an allowance wider
    than its entry has its own (FX34: no sign-in of the owner's was taken)."""
    head = _value(headline, 120)
    body = (
        f"{head}\n\n" + _lines(facts) + f"{_value(closing, 600)}\n\n"
        "This alert has no links on purpose: PhishAwareness never puts links in security "
        "notices, so a message like this one that asks you to click something is not "
        "from us.\n\n" + FOOTER)
    return Mail(to=to, subject=f"PhishAwareness security alert: {head}", body=body, kind="notice")


EMPLOYEE_ALERT_CLOSING = (        # where the reset is: not on Activity (G2-F 3)
    "The organisation's portal reported it. Open the portal's admin pages yourself - type "
    "their address or use your own bookmark, not a link in an email - and look at the "
    "employee's sign-ins under Activity. If someone else may have their sign-in, you can "
    "reset the employee's two-step sign-in: on the portal's admin pages, open Employees, then "
    "the employee's View - the button is Reset two-step sign-in.")


def employee_alert(to: str, *, headline: str, facts: Iterable[tuple[str, str]] = (),
                   closing: str = EMPLOYEE_ALERT_CLOSING) -> Mail:
    """An administrator is told of a high-risk event on an employee's portal
    sign-in, as the organisation's portal reported it (Phase 7a, N12). No
    link, like every security notice; `facts` name the employee. `closing`:
    what to do - by default, look and reset; a portal's allowance wider than
    its entry has its own (FX34)."""
    head = _value(headline, 120)
    body = (
        f"{head}\n\n" + _lines(facts) + f"{_value(closing, 600)}\n\n"
        "This alert has no links on purpose: PhishAwareness never puts links in security "
        "notices, so a message like this one that asks you to click something is not "
        "from us.\n\n" + FOOTER)
    return Mail(to=to, subject=f"PhishAwareness security alert: {head}", body=body, kind="notice")


def sign_in_countries_changed(to: str, *, org_name: str, by: str, before: str, now: str) -> Mail:
    """An organisation's trusted countries were changed (Phase 7b, N186): its
    other administrators and the super administrator hear who changed them,
    from what to what - so nobody turns the check off quietly. `before` /
    `now`: the setting in words (accounts/trusted_countries.describe). No link."""
    org = _value(org_name, 80) or "your organisation"
    who = _value(by, 200)
    body = (
        f"{who} changed the trusted sign-in countries of {org}.\n\n"
        f"Before: {_value(before, 2000)}\n"
        f"Now: {_value(now, 2000)}\n\n"
        "If you did not expect this change, ask the person who made it. To see the setting, open "
        "PhishAwareness yourself - type its address or use your own bookmark, not a link in an "
        "email.\n\n"
        "This notice has no links on purpose: PhishAwareness never puts links in security "
        "notices, so a message like this one that asks you to click something is not "
        "from us.\n\n" + FOOTER)
    return Mail(to=to, subject=f"PhishAwareness: the trusted sign-in countries of {org} were changed",
                body=body, kind="notice")


def _lines(facts: Iterable[tuple[str, str]]) -> str:
    """(label, value) facts as one "Label: value" line each, then a blank line."""
    lines = [f"{_value(label, 40)}: {_value(value, 200)}" for label, value in facts]
    return "".join(f"{line}\n" for line in lines) + ("\n" if lines else "")
