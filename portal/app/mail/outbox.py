"""The dev outbox: account email kept as .eml files instead of sent.

The portal's own copy of the backend's dev outbox (decision E). Used only
in development when PORTAL_SMTP_HOST is not set (mailer.py); save() refuses
anywhere else as well. Files are named <UTC time>-<random>.eml, so their
names sort by age, and only the newest MAX_KEPT are kept. The folder
(PORTAL_MAIL_OUTBOX_DIR, default portal/mail_outbox) is git-ignored. The
messages hold live account links: the viewer (app/routes_dev.py) is off
unless PORTAL_DEV_OUTBOX_VIEWER=1 and answers only in development, on this
machine.
"""
from __future__ import annotations

import email
import email.policy
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path

from app.config import settings

MAX_KEPT = 500
_ID = re.compile(r"[0-9]{8}T[0-9]{12}Z-[0-9a-f]{8}")  # always fullmatch()
_STAMP = "%Y%m%dT%H%M%S%f"


def _folder() -> Path:
    return Path(settings.MAIL_OUTBOX_DIR)


def save(msg: EmailMessage) -> str:
    """Keep `msg` as <id>.eml; returns the id. Its text is written as it is, where a mail server gets it
    quoted-printable: whoever opens the file in a text editor copies a link that works (N3840)."""
    if not settings.is_development():
        raise RuntimeError("the dev outbox is only used in development")
    msg.set_content(msg.get_content(), cte="8bit")
    folder = _folder()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)  # live links: owner only
    mid = f"{_next_stamp(folder):{_STAMP}}Z-{secrets.token_hex(4)}"
    tmp = folder / f".{mid}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(msg.as_bytes())
    os.replace(tmp, folder / f"{mid}.eml")  # a reader never sees half a file
    _prune(folder)
    return mid


def _next_stamp(folder: Path) -> datetime:
    """Now - or, when the clock has not moved past the newest saved message
    (Windows ticks in ~15 ms steps; a clock set back), one microsecond after
    it: the names sort by age, never by their random part (FX35). Two saves
    at the same moment may share a time - they have no order to keep."""
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    ids = _ids(folder)
    if not ids:
        return now
    newest = datetime.strptime(ids[-1][:21], _STAMP)
    return max(now, newest + timedelta(microseconds=1))


def _ids(folder: Path) -> list[str]:
    """Message ids, oldest first."""
    if not folder.is_dir():
        return []
    return sorted(p.stem for p in folder.glob("*.eml") if _ID.fullmatch(p.stem))


def _prune(folder: Path) -> None:
    ids = _ids(folder)
    for mid in ids[:max(0, len(ids) - MAX_KEPT)]:
        (folder / f"{mid}.eml").unlink(missing_ok=True)


def _load(mid: str) -> EmailMessage | None:
    if not isinstance(mid, str) or not _ID.fullmatch(mid):
        return None
    try:
        raw = (_folder() / f"{mid}.eml").read_bytes()
    except OSError:  # gone (pruned) or unreadable
        return None
    return email.message_from_bytes(raw, policy=email.policy.default)


def _summary(mid: str, msg: EmailMessage) -> dict:
    return {"id": mid, "to": str(msg["To"] or ""), "subject": str(msg["Subject"] or ""),
            "date": str(msg["Date"] or "")}


def list_messages(limit: int = 200) -> list[dict]:
    """Newest first: id, to, subject, date."""
    out = []
    for mid in reversed(_ids(_folder())[-limit:]):
        msg = _load(mid)
        if msg is not None:
            out.append(_summary(mid, msg))
    return out


def read(mid: str) -> dict | None:
    """One message with its text, or None."""
    msg = _load(mid)
    if msg is None:
        return None
    return {**_summary(mid, msg), "from": str(msg["From"] or ""), "body": msg.get_content()}
