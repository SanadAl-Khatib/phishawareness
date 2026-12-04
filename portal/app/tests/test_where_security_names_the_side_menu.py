"""Phase 8, S14 / item 11 (the manager's N1507): the console's layout moved Account out of the top right into
the side menu. A portal administrator's account is a PhishAwareness account - their Security is in the
console: the sentences of an admin sign-in that ended say where it is now, in PhishAwareness's own words
(backend app/mail/templates.py; the portal page's admin.js carries its own copy). The old words are nowhere in
the portal's Python."""
from pathlib import Path

from app import security, sessions

NEW = ("In the console, open Account in the side menu (on a phone: Menu, then Account). "
       "Security is on that page.")
OLD = "open Account (top " + "right)"          # in two halves: this file is searched too


def test_the_words_name_the_side_menu():
    assert security.WHERE_SECURITY == NEW


def test_every_admin_sentence_that_sends_them_to_security_ends_with_them():
    for reason in (sessions.DIFFERENT_BROWSER, sessions.NETWORK_CODE_FAILED):
        assert security.ADMIN_ENDED_SENTENCES[reason].endswith(
            "If that wasn't you, go to Security in the PhishAwareness console. " + NEW), reason


def test_the_old_words_are_nowhere_in_the_portals_python():
    portal = Path(__file__).resolve().parents[2]
    found = [str(path.relative_to(portal)) for path in portal.rglob("*.py")
             if not {".venv", "site-packages", "node_modules"} & set(path.parts)
             and OLD in path.read_text(encoding="utf-8")]
    assert found == []
