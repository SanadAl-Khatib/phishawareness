"""Sending an administrator's email (invite, password reset, setup
confirmation) after its rows are saved - and what happens when it fails.

The caller saves first and sends after, so no transaction is open while the
mail server is talked to. send_or_undo() sends; if sending fails in ANY way
(review SF-M2: not only MailError - an outbox write error, a non-ASCII SMTP
password) it takes back what the action saved, in its own short write, and
answers with a clear error - never a bare 500:
  * the undo is guarded: it takes back nothing a person has already used
    (review DB-L5: the mail server accepted the message, the person set a
    password, THEN the server reported an error) - the action then counts as
    done, since the email evidently arrived;
  * if the undo itself fails, the answer says so and the log names the rows.
The mail server's own reply is in the server log (app/mail/mailer.py).

The email itself is written before the caller saves: written() refuses there,
with nothing saved, when CONSOLE_URL is no address its link may lead to.
require_mail() refuses earlier still, before a route looks at a code, where the
server's settings let no email go at all."""
from __future__ import annotations

from collections.abc import Callable

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.logging_config import get_logger
from app.mail import mailer
from app.mail.mailer import InvalidMail, MailError, MailNotConfigured

log = get_logger(__name__)


def mail_failure(exc: MailError, what: str, undone: str) -> HTTPException:
    """`what` names the email ("The invitation"); `undone` says what the
    caller took back ("Nothing was created.")."""
    if isinstance(exc, MailNotConfigured):
        return HTTPException(503, f"{what} could not be sent: this server cannot send email "
                                  f"yet ({exc}). {undone}")
    if isinstance(exc, InvalidMail):
        return HTTPException(422, f"{what} could not be sent: {exc}. {undone}")
    return HTTPException(502, f"{what} could not be sent: the mail server did not accept it "
                              f"(the server log has its reply). {undone}")


def require_mail(*, what: str, undone: str) -> None:
    """The 503 of send_or_undo() for a server that cannot send email yet, before anything is done: a code
    asked for afterwards is not used up by a request that could not succeed (N3908)."""
    try:
        mailer.check_settings()
    except MailNotConfigured as exc:
        raise mail_failure(exc, what, undone) from None


def written(write: Callable[[], mailer.Mail], *, what: str, undone: str) -> mailer.Mail:
    """write() - an account email with its link - or, when the templates refuse the link, a 503 that names
    the setting it is made from (N3842). Call it before the commit: what the request added goes with it."""
    try:
        return write()
    except InvalidMail:
        raise HTTPException(
            503, f"{what} could not be sent: CONSOLE_URL in the server's settings must be the console's full "
                 f"address, https:// outside development. {undone}") from None


def send_or_undo(db: Session, mail: mailer.Mail, undo: Callable[[Session], bool], *,
                 what: str, undone: str, ref: str) -> str:
    """Send `mail` (the caller has committed). On any failure run undo(db) -
    it returns False when there was nothing it could take back because the
    link was already used - commit it and raise the answer. Returns where the
    mail went (mailer.send's value; "smtp" when a failure came after the link
    was used). `ref` names the rows for the log (ids / the address)."""
    try:
        return mailer.send(mail)
    except Exception as exc:        # deliberate: whatever broke, nothing half-made stays
        failure = exc
    try:
        taken_back = undo(db)
        db.commit()
    except Exception:
        db.rollback()
        log.exception("%s could not be sent, and taking back what was saved failed too "
                      "(%s) - it is still there", what, ref)
        raise HTTPException(500, f"{what} could not be sent, and what was saved could not be "
                                 "taken back - the server log names it.") from None
    if not taken_back:
        log.warning("%s: the mail server reported a failure after the link in it had been "
                    "used (%s) - kept", what, ref)
        return "smtp"
    if isinstance(failure, MailError):
        raise mail_failure(failure, what, undone) from None
    log.error("%s could not be sent (%s): %s: %s", what, ref, type(failure).__name__, failure,
              exc_info=failure)
    raise HTTPException(500, f"{what} could not be sent: an unexpected error (the server log "
                             f"has it). {undone}") from None
