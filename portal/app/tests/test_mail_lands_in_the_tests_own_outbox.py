"""A mail a test queued lands in THAT test's own outbox, even when the background sender writes it after the
test body has ended (the re-review's O-2, FX115 - conftest._mail_lands_in_the_tests_own_outbox; the backend's
twin test). Two tests, in this order: the first queues a mail its sender writes only half a second later; the
second finds it in the first one's outbox - and none in the default one (portal/mail_outbox), where it went
before: monkeypatch had put the test's own outbox back by then."""
from __future__ import annotations

import time
import uuid
from pathlib import Path

from app.config import settings
from app.mail import mailer

DEFAULT = Path(settings.MAIL_OUTBOX_DIR)            # read at import: no test's monkeypatch is on
SUBJECT = f"FX115 a late mail {uuid.uuid4().hex[:12]}"
seen: dict = {}


def _with_the_subject(folder: Path) -> list[Path]:
    return [p for p in folder.glob("*.eml") if SUBJECT in p.read_text(encoding="utf-8", errors="replace")]


def test_a_mail_its_sender_writes_after_the_test_body(monkeypatch, tmp_path):
    for name, value in (("ENV", "development"), ("SMTP_HOST", ""),
                        ("MAIL_OUTBOX_DIR", str(tmp_path / "outbox"))):
        monkeypatch.setattr(settings, name, value)
    real = mailer.send

    def slow(mail):                                  # still writing when this test's body has ended
        time.sleep(0.5)
        return real(mail)
    monkeypatch.setattr(mailer, "send", slow)
    seen["outbox"] = tmp_path / "outbox"
    assert mailer.enqueue(mailer.Mail(to="late@example.test", subject=SUBJECT, body="Late.", kind="notice"))


def test_it_lands_in_that_tests_own_outbox():
    assert mailer.wait_until_sent()
    found = (len(_with_the_subject(Path(seen["outbox"]))), _with_the_subject(DEFAULT))
    assert found == (1, []), f"(in the test's own outbox, in the default one) = {found}"
