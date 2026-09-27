"""The answer when an administrator's action cannot send its email (invite,
password reset, setup confirmation): a clear error, never a 500 - and the
caller has already undone what the action created (it saves first and sends
after, so no transaction is open while the mail server is being talked to).
The mail server's own reply is in the server log (app/mail/mailer.py)."""
from __future__ import annotations

from fastapi import HTTPException

from app.mail.mailer import InvalidMail, MailError, MailNotConfigured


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
