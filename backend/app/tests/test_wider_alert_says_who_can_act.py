"""The console's wider-allowance alert says what its reader can do (Phase 7b, re-review FX116 - RB2-1; the
manager's call N632). Its "What to do" - remove it: To review, then Allowed - is true for a reader whose own
lists show the account's entries: the organisation's other administrators always, a super administrator
when the account is theirs to review (routes_review._theirs: an organisation administrator's, or any
account of an organisation with no other active organisation administrator). A super administrator whose
lists do not show the account is told who can act instead: the organisation's administrators. Who may list
and remove an allowance does not change (N213, N214). The real routes run; only the client's address, the
clock and the mail transport are replaced (test_allow_until's fixture and helpers)."""
from __future__ import annotations

from fastapi.testclient import TestClient

import app.db.base as base
from app.api import routes_review
from app.db import models as m
from app.main import app
from app.tests import test_allow_until as allow
from app.tests.accounts import login, make_user

org = allow.org                                              # Northwind: boss, boss2, amy; root
WIDER = {"scope": "chosen", "countries": ["US", "JP"]}       # wider than the entry's US
REMOVE_IT = ("What to do: if it should not be, remove it: in the console, open To review, then Allowed - it "
             "is on the account's stopped sign-in.\n")
ASK_THEM = ("What to do: if it should not be, ask the administrators of the account's organisation to "
            "remove it - they find it in the console under To review, then Allowed. Your own lists do not "
            "show it.\n")


def _alert(to: str) -> str:
    [(_, body)] = [x for x in allow._bodies(to) if routes_review.WIDER_ADMIN in x[0]]
    return body


def _allowed_list(user: dict) -> list[str]:
    """The entries the reader's own Allowed list shows."""
    client = TestClient(app, client=(allow.FR, 50000), headers={"User-Agent": allow.FIREFOX})
    r = client.get("/api/v1/review", params={"state": "allowed"},
                   headers={"Authorization": f"Bearer {login(client, user)}"})
    assert r.status_code == 200, r.text
    return [e["id"] for e in r.json()["entries"]]


def test_a_super_administrator_whose_lists_do_not_show_it_is_told_who_can_act(org):
    """RB2-1's scenario: Boss allows Amy (an operator) wider. Northwind has another administrator, so Amy is
    not the super administrator's to review: their copy names who can remove it; Boss2's says remove it."""
    entry = allow._blocked(org["amy"])
    assert allow._allow(org["boss"], entry, **WIDER).status_code == 200
    root = _alert("root@example.test")
    assert ASK_THEM in root and REMOVE_IT not in root
    assert _allowed_list(org["root"]) == []                                  # ... true: not on their list
    boss2 = _alert("boss2@northwind.test")
    assert REMOVE_IT in boss2 and ASK_THEM not in boss2
    assert _allowed_list(org["boss2"]) == [entry]                            # ... true: on theirs


def test_a_super_administrator_whose_lists_show_it_is_told_to_remove_it(org):
    """An organisation administrator's entry (Boss2's, allowed by Boss) is the super administrator's to
    review: their copy says remove it, as the other administrators' do."""
    entry = allow._blocked(org["boss2"])
    assert allow._allow(org["boss"], entry, **WIDER).status_code == 200
    root = _alert("root@example.test")
    assert REMOVE_IT in root and ASK_THEM not in root
    assert _allowed_list(org["root"]) == [entry]


def test_an_account_with_no_other_administrator_is_every_super_administrators(org):
    """Northwind's administrators are disabled: Amy is the super administrators' to review. Root allows her
    wider; the other super administrator's copy says remove it - their lists show it."""
    entry = allow._blocked(org["amy"])
    root2 = make_user(None, "super_admin", email="root2@example.test")
    with base.SessionLocal() as s:
        for who in ("boss", "boss2"):
            s.get(m.User, org[who]["id"]).status = m.UserStatus.disabled
        s.commit()
    assert allow._allow(org["root"], entry, **WIDER).status_code == 200
    told = _alert("root2@example.test")
    assert REMOVE_IT in told and ASK_THEM not in told
    assert _allowed_list(root2) == [entry]
