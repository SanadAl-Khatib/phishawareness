"""The dev outbox: account email kept as .eml files instead of sent.

Used only in development when SMTP_HOST is not set (mailer.py); save()
refuses anywhere else as well. Files are named <UTC time>-<random>.eml, so
their names sort by age, and only the newest MAX_KEPT are kept. The folder
(MAIL_OUTBOX_DIR, default backend/mail_outbox) is git-ignored. The messages
hold live account links: the viewer (app/api/routes_dev.py) is off unless
DEV_OUTBOX_VIEWER=1 and answers only in development, on this machine.
"""
from __future__ import annotations

import email
import email.policy
import os
import re
import secrets
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path

from app.config import settings

MAX_KEPT = 500
_ID = re.compile(r"^\d{8}T\d{12}Z-[0-9a-f]{8}$")


def _folder() -> Path:
    return Path(settings.MAIL_OUTBOX_DIR)


def save(msg: EmailMessage) -> str:
    """Keep `msg` as <id>.eml; returns the id."""
    if not settings.is_development():
        raise RuntimeError("the dev outbox is only used in development")
    folder = _folder()
    folder.mkdir(parents=True, exist_ok=True)
    mid = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}-{secrets.token_hex(4)}"
    tmp = folder / f".{mid}.tmp"
    tmp.write_bytes(msg.as_bytes())
    os.replace(tmp, folder / f"{mid}.eml")  # a reader never sees half a file
    _prune(folder)
    return mid


def _ids(folder: Path) -> list[str]:
    """Message ids, oldest first."""
    if not folder.is_dir():
        return []
    return sorted(p.stem for p in folder.glob("*.eml") if _ID.match(p.stem))


def _prune(folder: Path) -> None:
    ids = _ids(folder)
    for mid in ids[:max(0, len(ids) - MAX_KEPT)]:
        (folder / f"{mid}.eml").unlink(missing_ok=True)


def _load(mid: str) -> EmailMessage | None:
    if not _ID.match(mid):
        return None
    try:
        raw = (_folder() / f"{mid}.eml").read_bytes()
    except FileNotFoundError:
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
