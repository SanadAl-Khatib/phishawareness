"""The portal tells what it saw (Phase 7b, step 7 item 4; design calls N193, N192,
N367 onward): POST /api/v1/auth/portal-session/outside - its administrator's
RUNNING session was used from a network outside the organisation's trusted
countries. Only the portal sees its admins' requests (this server sees the portal
server), so it checks them itself and says it here; this server puts it on record
as a console session's: the ONE writer, once per session, network and kind -
blocked_country when Block refuses it (no allowance of the admin's covers it),
outside_country otherwise - listed, the admin and their administrators told under
the throttles; an allowance under Block: on the record only. Judged against the
organisation's trusted countries as they are HERE now. The session is not ended.
Bearer = the portal admin session's token, which only the portal server holds.
Only the mail transport is replaced."""
from __future__ import annotations

from datetime import timedelta

import pytest

import app.db.base as base
from app.accounts import sign_in_watch
from app.api import routes_auth
from app.config import settings
from app.db import models as m
from app.mail import mailer
from app.main import app
from app.tests import test_portal_allowed as allowed
from app.tests import test_portal_countries as tp
from app.tests import test_portal_step_up as step_up
from app.tests.accounts import make_user, sent_mail

portal, acme = step_up.portal, step_up.tid               # their fixtures
OUTSIDE = "/api/v1/auth/portal-session/outside"
US_NET = "3.200.1.0/24"
NOTICE = "PhishAwareness security notice: "


@pytest.fixture
def admin(portal, acme, dev_mail):
    """An org admin of Acme signed in to the portal, through the portal (its forwarding proved - FX1):
    (the admin, the Bearer header); Acme trusts FR and DE."""
    user = make_user(acme, "org_admin")
    return user, allowed._signed_in(portal, user, acme)


def _tell(portal, h, network=US_NET, country="US", second=None, browser="Firefox on Windows"):
    body = {"network": network, "browser": browser, "country": country}
    if second is not None:
        body["second"] = second
    return portal.post(OUTSIDE, json=body, headers=h)


def _events(user) -> list[tuple]:
    with base.SessionLocal() as s:
        rows = (s.query(m.SignInEvent).filter_by(user_id=user["id"])
                .filter(m.SignInEvent.kind.in_((m.SignInEventKind.outside_country,
                                                m.SignInEventKind.blocked_country)))
                .order_by(m.SignInEvent.created_at).all())
        return [(r.kind.value, r.app.value if r.app else None, r.ip_prefix, r.ua_family, r.detail,
                 r.listed_at is not None, r.session_id) for r in rows]


def _session_id(user) -> str:
    with base.SessionLocal() as s:
        return s.query(m.AuthSession).filter_by(user_id=user["id"], app=m.SessionApp.portal_admin).one().id


def _subjects(email) -> list[str]:
    assert mailer.wait_until_sent()
    return [x["subject"] for x in sent_mail(email)]


def test_block_puts_the_refused_request_on_record_and_tells(portal, acme, admin):
    user, h = admin
    tp._trusts(acme)
    r = _tell(portal, h)
    assert (r.status_code, r.json()) == (200, {"status": "ok"})
    [(kind, app_name, net, family, detail, listed, sid)] = _events(user)
    assert (kind, app_name, net, family, listed, sid) == ("blocked_country", "portal_admin", US_NET,
                                                          "Firefox on Windows", True, _session_id(user))
    assert detail["country"] == "US" and detail["outside"] == ["US"] and detail["running"] is True
    assert NOTICE + sign_in_watch.RUNNING_BLOCKED in _subjects(user["email"])
    with base.SessionLocal() as s:                                      # not an end
        assert s.get(m.AuthSession, _session_id(user)).revoked_at is None


def test_alert_puts_it_on_record_as_outside_country(portal, acme, admin):
    user, h = admin
    tp._trusts(acme, mode="alert")
    assert _tell(portal, h).status_code == 200
    assert [e[0] for e in _events(user)] == ["outside_country"]
    assert NOTICE + sign_in_watch.RUNNING_OUTSIDE in _subjects(user["email"])


def test_once_per_session_network_and_kind(portal, acme, admin):
    user, h = admin
    tp._trusts(acme)
    for _ in range(3):
        assert _tell(portal, h).status_code == 200
    assert _tell(portal, h, network="3.200.2.0/24").status_code == 200
    assert [(e[0], e[2]) for e in _events(user)] == [("blocked_country", US_NET),
                                                     ("blocked_country", "3.200.2.0/24")]


def test_both_answers_are_kept_and_the_lookups_alone_may_make_it_outside(portal, acme, admin):
    user, h = admin
    tp._trusts(acme)
    assert _tell(portal, h, network="2.1.2.0/24", country="FR", second="US").status_code == 200
    [event] = _events(user)
    assert event[4]["country"] == "FR" and event[4]["second"] == "US" and event[4]["outside"] == ["US"]


def test_an_allowance_under_block_is_on_the_record_only(portal, acme, admin):
    user, h = admin
    tp._trusts(acme)
    with base.SessionLocal() as s:
        now = s.get(m.AuthSession, _session_id(user)).created_at
    tp._allowance(user["id"], scope=m.AllowanceScope.any, countries=None, until=now + timedelta(days=3),
                  created=now)
    assert _tell(portal, h).status_code == 200
    [event] = _events(user)
    assert (event[0], event[4].get("allowed"), event[5]) == ("outside_country", True, False)
    assert not any(sign_in_watch.RUNNING_OUTSIDE in x for x in _subjects(user["email"]))


@pytest.mark.parametrize("how", ["off", "no setting", "inside now"])
def test_nothing_when_nothing_is_outside_here(portal, acme, admin, how):
    user, h = admin
    if how == "off":
        tp._trusts(acme, mode="off", countries=())
    elif how == "inside now":
        tp._trusts(acme, countries=("FR", "US"))                       # the list changed meanwhile
    assert _tell(portal, h).status_code == 200
    assert _events(user) == []


def test_the_super_administrator_is_never_put_on_record(portal, acme, dev_mail):
    tp._trusts(acme)
    boss = make_user(None, "super_admin")
    assert _tell(portal, allowed._signed_in(portal, boss, acme)).status_code == 200 and _events(boss) == []


def test_a_session_no_portal_proved_may_not_say_it(portal, acme, dev_mail):
    """Anyone with an administrator's password and one code may call /verify themselves: that session has
    no network (N124), and it tells of no network (FX1)."""
    tp._trusts(acme)
    user = make_user(acme, "org_admin")
    r = _tell(portal, allowed._signed_in(portal, user, acme, proved=False))
    assert (r.status_code, r.json().get("detail")) == (403, routes_auth.NOT_THROUGH_THE_PORTAL)
    assert _events(user) == [] and _subjects(user["email"]) == []


@pytest.mark.parametrize("token", [None, "pas_not-a-session-token"])
def test_only_a_live_portal_admin_session_may_say_it(portal, acme, admin, token):
    user, _ = admin
    tp._trusts(acme)
    h = {} if token is None else {"Authorization": f"Bearer {token}"}
    assert _tell(portal, h).status_code == 401 and _events(user) == []


@pytest.mark.parametrize("body", [
    {"network": "3.200.1.7/32", "country": "US"},          # an address, not the portal's network
    {"network": "3.200.1.0/16", "country": "US"},
    {"network": "3.200.1.0/24", "country": "X1"},          # not a country's code
    {"network": "3.200.1.0/24", "country": "us"},
    {"network": "3.200.1.0/24", "country": "US", "second": "X1"},
    {"network": "3.200.1.0/24"},
    {"network": "not a network", "country": "US"},
])
def test_what_is_not_the_portals_word_is_refused(portal, acme, admin, body):
    user, h = admin
    tp._trusts(acme)
    assert portal.post(OUTSIDE, json=body, headers=h).status_code == 422 and _events(user) == []


def test_an_ipv6_network_is_a_48(portal, acme, admin):
    user, h = admin
    tp._trusts(acme)
    assert _tell(portal, h, network="2600:1:2::/48").status_code == 200
    r = portal.post(OUTSIDE, json={"network": "2600:1:2:3::/64", "country": "US"}, headers=h)
    assert r.status_code == 422


def test_it_is_in_the_openapi_description():
    spec = app.openapi()
    assert "/api/v1/auth/portal-session/outside" in spec["paths"]
    assert set(spec["components"]["schemas"]["PortalOutsideIn"]["properties"]) == {"network", "browser",
                                                                                  "country", "second"}
    assert "portal" in spec["paths"]["/api/v1/auth/portal-session/outside"]["post"]["responses"]["403"][
        "description"]


def test_a_code_outside_the_names_table_is_kept(portal, acme, admin):
    """FX3, N424: the lookup service may place a network in a code the names table does not hold."""
    user, h = admin
    tp._trusts(acme)
    assert _tell(portal, h, network="2.1.2.0/24", country="FR", second="QZ").status_code == 200
    [event] = _events(user)
    assert (event[4]["second"], event[4]["outside"]) == ("QZ", ["QZ"])



# --- FX21 (the silent-failure review's F8, N438): judged by the setting as saved ----------------------------
@pytest.mark.parametrize("mode, kind", [("block", "blocked_country"), ("alert", "outside_country")])
def test_with_this_servers_switch_off_the_portals_report_is_still_put_on_record(portal, acme, admin,
                                                                                 monkeypatch, mode, kind):
    """The portal enforces the setting as SAVED (N340), with its own switch:
    what it refuses is judged here by the same, whatever this server's switch
    says - on record (an entry to allow), the admin and their administrators
    told."""
    user, h = admin
    tp._trusts(acme, mode=mode)
    monkeypatch.setattr(settings, "SIGN_IN_COUNTRIES", "off")
    assert _tell(portal, h).status_code == 200
    assert [e[0] for e in _events(user)] == [kind]
    words = sign_in_watch.RUNNING_BLOCKED if mode == "block" else sign_in_watch.RUNNING_OUTSIDE
    assert NOTICE + words in _subjects(user["email"])


@pytest.mark.parametrize("how, why", [("off", "the setting here is Off"),
                                      ("inside now", "its countries are trusted here")])
def test_a_report_not_put_on_record_is_said(portal, acme, admin, monkeypatch, how, why):
    user, h = admin
    if how == "off":
        tp._trusts(acme, mode="off", countries=())
    else:
        tp._trusts(acme, countries=("FR", "US"))                       # the list changed meanwhile
    said = []
    monkeypatch.setattr(routes_auth.log, "warning", lambda msg, *a, **kw: said.append(msg % a))
    assert _tell(portal, h).status_code == 200 and _events(user) == []
    assert [x for x in said if "report" in x] == [
        f"portal admin session {_session_id(user)}: the portal's report of a network outside the trusted "
        f"countries was not put on record - {why}"]
