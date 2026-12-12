"""Phase 8, AS - the manager's call N1005 (RS1's rest): a console tab names its account; the server
refuses another's.

The console names the account its tab shows in `X-Console-As`: the address, percent-encoded as UTF-8 (the
page's encodeURIComponent), so any address fits a header. When the header is there and, decoded, is not the
address of the account whose session the request goes with - compared as a sign-in compares addresses (any
case, white space around it ignored) - the answer is 409 {"detail": "This browser is now signed in to another
account.", "code": "other_account"} BEFORE ANYTHING HAPPENS: the session is not touched (its last-seen time,
so its idle end, stays), no record or note is written, nothing is counted, no pause for a network is started,
nothing is changed, nobody is signed out - a sign-out included. Its place among the checks is the portal's
(`portal/app/security.py` `check_tab`): after the same-browser check, before CSRF. A request without the
header is not refused (an older page, a script, the portal's own calls); a value that cannot be decoded names
no account of ours: 409 too. Not part of it: the portal administrators' sessions and a sign-in not finished.

How a person meets it (review RS1): one browser, tab A shows Ann; Bob signs in in tab B - the browser's one
session cookie is Bob's now, and tab A's next requests would go as Bob.
"""
from datetime import timedelta
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import app.db.base as base
from app.accounts import oversight
from app.db import models as m
from app.mail import mailer
from app.main import app
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import make_user, password_step, sent_mail
from app.tests.test_session_browser import _thief
from app.tests.test_sign_in_watch import (
    AWAY,
    CHROME,
    FIREFOX,
    HOME,
    _browser,
    _code,
    _second_step,
    _sign_in,
)

tid, clock = watch.tid, watch.clock      # an organisation (dev mail on), a set clock
A = "/api/v1/auth"
SESSION, LOGOUT, KEEPALIVE = f"{A}/session", f"{A}/logout", f"{A}/session/keepalive"
AS = "X-Console-As"
OTHER = {"detail": "This browser is now signed in to another account.", "code": "other_account"}


def _as(address: str) -> str:
    """The header's value as the console writes it: encodeURIComponent(address)."""
    return quote(address, safe="-_.!~*'()")


def _csrf(browser) -> dict:
    return {"X-CSRF-Token": browser.cookies.get("pa_csrf")}


def _tab_of(user, browser, **more) -> dict:
    """A tab that shows `user`: its CSRF header and its X-Console-As."""
    return {**_csrf(browser), AS: _as(user["email"]), **more}


def _both_signed_in(tid, clock, ann=None, bob=None):
    """Tab A showed Ann; then Bob signed in in tab B of the same browser - the browser's one session
    cookie is Bob's (Ann's session lives on, in no cookie of this browser). Five minutes later: any request
    of Bob's session that counts as activity would write its last-seen time now."""
    ann = ann or make_user(tid, "org_admin")
    bob = bob or make_user(tid, "org_admin")
    browser = _browser()
    _sign_in(ann, clock, browser)
    _sign_in(bob, clock, browser)
    clock[0] += timedelta(minutes=5)
    return ann, bob, browser


def _everything() -> dict:
    """Every row of every table, and the dev outbox - what a refused request leaves exactly as it was."""
    assert mailer.wait_until_sent(10)
    with base.engine.connect() as c:
        rows = {t.name: sorted((tuple(row) for row in c.execute(t.select())), key=repr)
                for t in m.Base.metadata.sorted_tables}
    return {"rows": rows, "mail": sorted(msg["id"] for msg in sent_mail())}


def _refused(r):
    assert r.status_code == 409, r.text
    assert r.json() == OTHER
    assert r.headers.get_list("set-cookie") == []          # nobody's cookies change


def _session_of(user):
    with base.SessionLocal() as s:
        return s.query(m.AuthSession).filter_by(user_id=user["id"], app=m.SessionApp.console,
                                                stage=m.SessionStage.active).one()


# --- refused, and nothing happened ------------------------------------------------------------
def test_a_tab_never_reads_as_another_account(tid, clock):
    ann, bob, browser = _both_signed_in(tid, clock)
    bob_seen = _session_of(bob).last_seen_at
    before = _everything()
    _refused(browser.get(SESSION, headers=_tab_of(ann, browser)))
    _refused(browser.get(f"/api/v1/tenants/{tid}/dashboard/summary", headers=_tab_of(ann, browser)))
    _refused(browser.post(KEEPALIVE, headers=_tab_of(ann, browser)))       # "Stay signed in" too
    assert _everything() == before
    assert _session_of(bob).last_seen_at == bob_seen                       # the idle end did not move


def test_a_script_with_the_token_is_refused_the_same_when_it_names_another(tid, clock):
    ann, bob, browser = _both_signed_in(tid, clock)
    before = _everything()
    script = TestClient(app, client=(HOME, 4567), headers={"User-Agent": FIREFOX})
    bearer = {"Authorization": f"Bearer {browser.cookies.get('pa_session')}"}
    _refused(script.get(SESSION, headers={**bearer, AS: _as(ann["email"])}))
    assert _everything() == before
    assert script.get(SESSION, headers=bearer).status_code == 200          # without the header: never refused


def test_a_tab_never_changes_anything_as_another_account(tid, clock):
    ann, bob, browser = _both_signed_in(tid, clock)
    zoe = make_user(tid, "operator")
    remove = f"/api/v1/tenants/{tid}/manage/users/{zoe['id']}"
    before = _everything()
    _refused(browser.delete(remove, headers=_tab_of(ann, browser)))
    assert _everything() == before                                         # Zoe is there, nothing on record
    r = browser.delete(remove, headers=_tab_of(bob, browser))              # Bob's own tab: done
    assert r.status_code == 200, r.text
    with base.SessionLocal() as s:
        assert s.get(m.User, zoe["id"]) is None


def test_a_tab_never_signs_out_another_account(tid, clock):
    ann, bob, browser = _both_signed_in(tid, clock)
    before = _everything()
    _refused(browser.post(LOGOUT, headers=_tab_of(ann, browser)))
    assert _everything() == before                                         # Bob's session lives on
    assert browser.get(SESSION).json()["email"] == bob["email"]           # ... in his cookie
    r = browser.post(LOGOUT, headers=_tab_of(bob, browser))
    assert r.status_code == 200
    assert _session_of_any(bob).revoked_reason == "signed_out"


def _session_of_any(user):
    with base.SessionLocal() as s:
        return s.query(m.AuthSession).filter_by(user_id=user["id"], app=m.SessionApp.console,
                                                stage=m.SessionStage.active) \
            .order_by(m.AuthSession.created_at.desc()).first()


# --- the tab's own account, any spelling a sign-in accepts; no header ---------------------------
@pytest.mark.parametrize("spelt", [str, str.upper, lambda a: f"  {a.title()} "])
def test_the_tabs_own_account_goes_on_spelt_as_a_sign_in_accepts_it(tid, clock, spelt):
    ann, bob, browser = _both_signed_in(tid, clock)
    r = browser.get(SESSION, headers={**_csrf(browser), AS: _as(spelt(bob["email"]))})
    assert r.status_code == 200, r.text
    assert r.json()["email"] == bob["email"]


def test_without_the_header_nothing_is_refused(tid, clock):
    ann, bob, browser = _both_signed_in(tid, clock)
    seen = _session_of(bob).last_seen_at
    r = browser.get(f"/api/v1/tenants/{tid}/dashboard/summary")
    assert r.status_code == 200
    assert _session_of(bob).last_seen_at == clock[0] != seen               # as ever: it counted as activity


# --- any address fits; a value that cannot be decoded names no account of ours ------------------
def test_any_address_fits_the_header(tid, clock):
    ann = make_user(tid, "org_admin", email="zoë.ünal@acme.test")
    bob = make_user(tid, "org_admin", email="jürgen.groß@acme.test")
    ann, bob, browser = _both_signed_in(tid, clock, ann, bob)
    assert _as(bob["email"]) == "j%C3%BCrgen.gro%C3%9F%40acme.test"
    assert browser.get(SESSION, headers={AS: _as(bob["email"])}).status_code == 200
    assert browser.get(SESSION, headers={AS: _as("JÜRGEN.GROß@ACME.TEST")}).status_code == 200   # any case
    _refused(browser.get(SESSION, headers={AS: _as(ann["email"])}))


@pytest.mark.parametrize("tail", ["%FF", "%E2%82", "%C3%28", "%C0%AF", "%ED%A0%80"])
def test_bytes_that_are_not_utf8_name_no_account(tid, clock, tail):
    """Decoded leniently - the bad bytes dropped - each would name Bob, the session's own account."""
    ann, bob, browser = _both_signed_in(tid, clock)
    before = _everything()
    _refused(browser.get(SESSION, headers={AS: _as(bob["email"]) + tail}))
    assert _everything() == before


@pytest.mark.parametrize("raw", ["bo%zz@acme.test", "bo%7@acme.test", "bob%@acme.test"])
def test_a_broken_escape_names_no_account(tid, clock, raw):
    """Not percent-encoding: refused even for an account whose address happens to be spelt so (made here in
    the database - the product's own ways of making an account never take a "%")."""
    ann, bob, browser = _both_signed_in(tid, clock, bob=make_user(tid, "org_admin", email=raw))
    _refused(browser.get(SESSION, headers={AS: raw}))
    assert browser.get(SESSION, headers={AS: _as(raw)}).status_code == 200


def test_a_session_whose_account_is_gone_says_so_whatever_the_tab_names(tid, clock):
    """Bob's account went while his session's row stayed - only in a race: a removal deletes the account's
    sessions with it. Whose address the session had is not known any more, so no tab is refused for it: the
    session says it has ended (`removed`), as before - never that another account is signed in."""
    ann, bob, browser = _both_signed_in(tid, clock)
    with base.engine.connect() as c:
        c.exec_driver_sql("PRAGMA foreign_keys=OFF")
        c.execute(text("DELETE FROM users WHERE id = :u"), {"u": bob["id"]})
        c.commit()
    for tab in ({AS: _as(ann["email"])}, {AS: _as(bob["email"])}, {}):
        r = browser.get(SESSION, headers=tab)
        assert (r.status_code, r.json()["code"]) == (401, "removed")


# --- its place among the checks: after the same-browser check, before CSRF and everything else ----
def test_a_copied_token_still_ends_first(tid, clock):
    ann, bob, browser = _both_signed_in(tid, clock)
    thief = _thief(browser.cookies.get("pa_session"), ua=CHROME, ip=HOME)
    r = thief.get(SESSION, headers={AS: _as(ann["email"])})
    assert (r.status_code, r.json()["code"]) == (401, "different_browser")
    assert _session_of_any(bob).revoked_reason == "different_browser"


def test_before_the_csrf_check(tid, clock):
    ann, bob, browser = _both_signed_in(tid, clock)
    zoe = make_user(tid, "operator")
    remove = f"/api/v1/tenants/{tid}/manage/users/{zoe['id']}"
    _refused(browser.delete(remove, headers={AS: _as(ann["email"])}))     # no CSRF value: still a 409
    _refused(browser.post(LOGOUT, headers={AS: _as(ann["email"])}))
    assert browser.delete(remove, headers={AS: _as(bob["email"])}).status_code == 403       # then CSRF


def _from(browser, ip):
    """The same browser - its User-Agent and cookies - on another network."""
    other = _thief(browser.cookies.get("pa_session"), ua=FIREFOX, ip=ip)
    other.cookies.set("pa_csrf", browser.cookies.get("pa_csrf"))
    return other


def test_before_the_pause_for_a_new_network(tid, clock):
    ann, bob, browser = _both_signed_in(tid, clock)
    away = _from(browser, AWAY)
    before = _everything()
    _refused(away.get(SESSION, headers={AS: _as(ann["email"])}))
    assert _everything() == before                                         # no pause started, nothing noted
    r = away.get(SESSION, headers={AS: _as(bob["email"])})                 # Bob's own tab: paused, as ever
    assert (r.status_code, r.json()["code"]) == (401, "confirm_again")
    with base.SessionLocal() as s:
        assert s.query(m.SessionNetwork).filter_by(session_id=_session_of(bob).id).count() == 1


def test_a_code_typed_in_another_accounts_tab_is_never_checked_nor_counted(tid, clock):
    """Review RS1: the code tab A's "Type your code to go on" dialog sends - checked against Bob, counted on
    Bob's lock - is refused before it is looked at."""
    ann, bob, browser = _both_signed_in(tid, clock)
    away = _from(browser, AWAY)
    away.get(SESSION, headers={AS: _as(bob["email"])})                     # paused: the network is noted
    before = _everything()
    for code in ("000000", _code(bob["totp_secret"], clock)):              # a wrong one, the right one
        _refused(away.post(f"{A}/session/confirm", json={"code": code}, headers=_tab_of(ann, away)))
    assert _everything() == before                                         # no miss, no lock, no record
    r = away.post(f"{A}/session/confirm", json={"code": "000000"}, headers=_tab_of(bob, away))
    assert (r.status_code, r.json()["code"]) == (403, "wrong_code")       # Bob's own tab: counted, as ever


def test_before_the_super_administrators_note(tid, clock):
    ann, boss, browser = _both_signed_in(tid, clock, bob=make_user(None, "super_admin"))
    summary = f"/api/v1/tenants/{tid}/dashboard/summary"
    before = _everything()
    _refused(browser.get(summary, headers={AS: _as(ann["email"])}))
    assert _everything() == before                                         # the visit is not on record
    assert browser.get(summary, headers={AS: _as(boss["email"])}).status_code == 200
    with base.SessionLocal() as s:
        assert s.query(m.AuditLog).filter_by(tenant_id=tid, action=oversight.OPENED).count() == 1


# --- not part of it: a sign-in not finished yet, the portal's administrators ---------------------
def test_an_unfinished_sign_in_is_not_part_of_it(tid, clock):
    ann, bob = make_user(tid, "org_admin"), make_user(tid, "org_admin")
    browser = _browser()
    first = password_step(browser, bob["email"], bob["password"])
    step = {**_second_step(browser, first), AS: _as(ann["email"])}
    assert browser.get(f"{A}/login/state", headers=step).status_code == 200
    r = browser.post(f"{A}/login/code", headers=step, json={"code": _code(bob["totp_secret"], clock)})
    assert r.status_code == 200, r.text
    assert r.json()["email"] == bob["email"]


def test_the_portals_administrator_sessions_are_not_part_of_it(tid, clock):
    ann, bob = make_user(tid, "org_admin"), make_user(tid, "org_admin")
    portal = TestClient(app)
    r = portal.post(f"{A}/verify", data={"username": bob["email"], "password": bob["password"],
                                         "code": _code(bob["totp_secret"], clock)})
    assert r.status_code == 200, r.text
    token = r.json()["session_token"]
    check = portal.get(f"{A}/portal-session",
                       headers={"Authorization": f"Bearer {token}", AS: _as(ann["email"])})
    assert check.status_code == 200, check.text
