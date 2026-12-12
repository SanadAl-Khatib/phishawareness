"""Phase 8, S14 / item 11 (the manager's N1507): the console's layout moved Account out of the top right into
the side menu. The words that send someone to their Security - the notice emails, the sentences of a sign-in
that ended - say where it is now, the same words wherever PhishAwareness sends someone there (the console's
SignedOut.jsx and the portal's admin pages carry their own copies). The old words are nowhere in the
backend's Python."""
from pathlib import Path

from app.accounts import sessions
from app.api import security
from app.mail import templates

NEW = ("In the console, open Account in the side menu (on a phone: Menu, then Account). "
       "Security is on that page.")
OLD = "open Account (top " + "right)"          # in two halves: this file is searched too


def test_the_words_name_the_side_menu():
    assert templates.WHERE_SECURITY == NEW


def test_every_sentence_that_sends_someone_to_security_ends_with_them():
    for reason in (sessions.DIFFERENT_BROWSER, sessions.NETWORK_CODE_FAILED):
        assert security.ENDED_SENTENCES[reason].endswith("If that wasn't you, sign in again and go to "
                                                         "Security. " + NEW), reason
    mail = templates.security_notice("ann@acme.test", headline="A new sign-in to your account.")
    assert f"go to Security, and tell your administrator. {NEW}\n" in mail.body


def test_the_old_words_are_nowhere_in_the_backends_python():
    backend = Path(__file__).resolve().parents[2]
    found = [str(path.relative_to(backend)) for path in backend.rglob("*.py")
             if not {".venv", "site-packages"} & set(path.parts) and OLD in path.read_text(encoding="utf-8")]
    assert found == []
