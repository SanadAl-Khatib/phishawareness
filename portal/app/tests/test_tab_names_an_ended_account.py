"""Another account's ENDED session is refused as a live one (the final security review, po-auth-4) - what the
console has done since Phase 8 (N1127), for the portal's two kinds of session.

A tab names the account it shows (X-Portal-As). When the browser's cookie was another account's session that
had ended, the tab was told that account's end: Ann, at a shared computer, read that "this account" had signed
in somewhere else, with the time, the browser and the network of Bob's sign-in at home. Now it is answered as
for a live session of another account: 409 `other_account`, nothing told and no cookie removed. A tab that
names the ended session's own account, and a request without the header, are answered as before.
"""
import pytest
from fastapi.testclient import TestClient

from app import security
from app.main import app
from app.tests.accounts import admin_sign_in, make_employee, sign_in

ME, SESSION = "/api/portal/me", "/api/portal/auth/session"
ADMIN_SESSION, OVERVIEW = "/api/portal/admin/auth/session", "/api/portal/admin/overview"
OTHER = {"detail": security.OTHER_ACCOUNT, "code": "other_account"}
AWAY = ("198.51.100.23", 4567)
CHROME = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
          "Chrome/130.0.0.0 Safari/537.36")


@pytest.fixture(params=["employee", "administrator"])
def kind(request, client, fake_pa):
    """(Ann's id, Bob's id, two addresses Bob's session opened, the keep-alive) - Bob signed in here after
    Ann, and then signed in again from another browser and network."""
    elsewhere = TestClient(app, client=AWAY, headers={"User-Agent": CHROME})
    if request.param == "employee":
        for who in ("ann@acme.test", "bob@acme.test"):
            make_employee(fake_pa, who)
        ann = sign_in(TestClient(app), "ann@acme.test")["user"]["id"]
        bob = sign_in(client, "bob@acme.test")["user"]["id"]
        sign_in(elsewhere, "bob@acme.test")
        return ann, bob, (ME, SESSION), "/api/portal/auth/session/keepalive"
    ann = admin_sign_in(TestClient(app), "ann@acme.test")["admin"]["id"]
    bob = admin_sign_in(client, "bob@acme.test")["admin"]["id"]
    admin_sign_in(elsewhere, "bob@acme.test")
    return ann, bob, (OVERVIEW, ADMIN_SESSION), "/api/portal/admin/auth/session/keepalive"


def test_another_accounts_end_is_never_told(client, kind):
    ann, _, paths, keepalive = kind
    for r in (*(client.get(path, headers={security.AS_HEADER: ann}) for path in paths),
              client.post(keepalive, headers={security.AS_HEADER: ann, "X-CSRF-Token": "any"})):
        assert (r.status_code, r.json()) == (409, OTHER)             # exactly: no `where`
        assert r.headers.get_list("set-cookie") == []


def test_its_own_tab_and_a_request_without_the_header_are_told_as_before(client, kind):
    _, bob, paths, _ = kind
    for path in paths:
        for headers in ({security.AS_HEADER: bob}, {}):
            r = client.get(path, headers=headers)
            assert (r.status_code, r.json()["code"]) == (401, "signed_in_elsewhere")
            assert r.json()["where"]["network"] == "198.51.100.0/24"
            assert "Chrome" in r.json()["where"]["browser"]


def test_a_tab_never_signs_out_another_accounts_ended_session(client, kind):
    """Ann's Sign out with the cookie of Bob's ended session: refused, its cookies stay - so Bob's own tab is
    still told why his ended. His own Sign out, and one without the header, remove them as before."""
    ann, bob, paths, keepalive = kind
    logout = keepalive.replace("/session/keepalive", "/logout")
    for query in ("", "?ended=1"):
        r = client.post(logout + query, headers={security.AS_HEADER: ann, "X-CSRF-Token": "any"})
        assert (r.status_code, r.json(), r.headers.get_list("set-cookie")) == (409, OTHER, [])
    r = client.get(paths[0], headers={security.AS_HEADER: bob})
    assert (r.status_code, r.json()["code"]) == (401, "signed_in_elsewhere")
    r = client.post(logout, headers={security.AS_HEADER: bob, "X-CSRF-Token": "any"})
    assert r.status_code == 200 and len(r.headers.get_list("set-cookie")) == 2


def test_a_cookie_that_is_no_session_names_no_account(client, fake_pa):
    make_employee(fake_pa, "ann@acme.test")
    ann = sign_in(TestClient(app), "ann@acme.test")["user"]["id"]
    client.cookies.set("portal_session", "pps_" + "A" * 43)          # a session's shape, nobody's
    r = client.get(ME, headers={security.AS_HEADER: ann})
    assert (r.status_code, r.json()["code"]) == (401, "signed_out")
