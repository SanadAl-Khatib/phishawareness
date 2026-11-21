"""A sign-in from outside the trusted countries is put on record (Phase 7b,
step 4 item 2: N189, N190, N195, N199, N207; design calls N272 onward). ONE
writer - sign_in_watch.outside_country - for a sign-in and (step 5) for a
running session: at most once per session and network, under the person's
lock; it RETURNS the emails, which go after the commit. The real writer is
driven; only the mail transport (the dev outbox) and the clock are replaced."""
from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.accounts import sessions, sign_in_watch
from app.api import two_step
from app.countries.standing import OUTSIDE, Standing
from app.db import models as m
from app.mail import mailer, templates
from app.main import app
from app.tests.accounts import login, make_user, sent_mail

K = m.SignInEventKind
NOW = datetime(2026, 11, 15, 9, 0, tzinfo=timezone.utc)
NOTICE, ALERT = "PhishAwareness security notice: ", "PhishAwareness security alert: "
FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:131.0) Gecko/20100101 Firefox/131.0"
US_NET, JP_NET = "3.200.1.0/24", "6.6.6.0/24"
US_SAID = "3[.]200[.]1[.]0/24"          # the emails defang every dot (templates._value)
TRUSTED = ("FR", "DE")
IN_US = Standing(OUTSIDE, "US", outside=("US",))
IN_FR_BY_FILES_US_BY_SERVICE = Standing(OUTSIDE, "FR", "US", ("US",))
IN_JP = Standing(OUTSIDE, "JP", outside=("JP",))
IF_NOT = "If it was not, open PhishAwareness yourself"


@pytest.fixture
def clock(monkeypatch):
    now = [NOW]
    monkeypatch.setattr(sessions, "_now", lambda: now[0])
    return now


@pytest.fixture
def org(fresh_db, dev_mail, clock):
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Northwind")
        s.add(tenant)
        s.commit()
        tid = tenant.id
    return {"tid": tid, "boss": make_user(tid, "org_admin", email="boss@northwind.test"),
            "boss2": make_user(tid, "org_admin", email="boss2@northwind.test"),
            "root": make_user(None, "super_admin", email="root@example.test"),
            "amy": make_user(tid, "operator", email="amy@northwind.test")}


def _session(user, network="3.200.1.7"):
    with base.SessionLocal() as s:
        _, row = sessions.issue(s, user["id"], m.SessionApp.console, ip=network, ua=FIREFOX)
        s.commit()
        return row.id


def _write(user, session_id, standing=IN_US, *, mode="alert", allowed=False, network=US_NET,
           trusted=TRUSTED, running=False):
    """The writer, in a transaction of its own, then the emails after the commit."""
    with base.SessionLocal() as s:
        person = s.get(m.User, user["id"])
        notices = sign_in_watch.outside_country(
            s, person, app=m.SessionApp.console, session_id=session_id, family="Firefox on Windows",
            network=network, outside=sign_in_watch.Outside(standing, trusted, mode, allowed),
            **({"running": True} if running else {}))
        s.commit()
    two_step.notify(*notices)
    assert mailer.wait_until_sent()     # delivered before the next test's outbox
    return notices


def _events(user):
    with base.SessionLocal() as s:
        rows = s.query(m.SignInEvent).filter_by(user_id=user["id"]).order_by(m.SignInEvent.created_at).all()
        return [(r.kind, r.session_id, r.ip_prefix, r.detail, r.listed_at is not None,
                 r.notified_at is not None) for r in rows]


def _sent(to=None):
    """The dev outbox, once the mail queue has handled what was queued."""
    assert mailer.wait_until_sent()
    return sent_mail(to)


def _subjects():
    return sorted((mail["to"], mail["subject"]) for mail in _sent())


def _body(to):
    found = _sent(to)
    assert len(found) == 1, found
    return found[0]["body"]


# --- the kinds, the list, the Security page ------------------------------------------------------
def test_the_two_kinds_are_high_risk():
    assert K.outside_country.value == "outside_country" and K.blocked_country.value == "blocked_country"
    assert {K.outside_country, K.blocked_country} <= sign_in_watch.HIGH_RISK


def test_both_are_on_the_list_as_high_risk_and_on_the_owners_security_page(org):
    _write(org["amy"], _session(org["amy"]))
    _write(org["amy"], _session(org["amy"], "6.6.6.6"), IN_JP, mode="block", network=JP_NET)
    boss = TestClient(app)
    listed = boss.get("/api/v1/review", headers={"Authorization": f"Bearer {login(boss, org['boss'])}"})
    assert listed.status_code == 200, listed.text
    assert sorted((e["kind"], e["high"], e["network"]) for e in listed.json()["entries"]) == [
        ("blocked_country", True, JP_NET), ("outside_country", True, US_NET)]
    amy = TestClient(app)
    page = amy.get("/api/v1/security", headers={"Authorization": f"Bearer {login(amy, org['amy'])}"})
    assert page.status_code == 200, page.text
    assert {"outside_country", "blocked_country"} <= {e["kind"] for e in page.json()["events"]}


# --- Alert --------------------------------------------------------------------------------------
def test_alert_puts_it_on_record_and_tells_the_owner_and_the_administrators(org):
    sid = _session(org["amy"])
    notices = _write(org["amy"], sid)
    assert _events(org["amy"]) == [(K.outside_country, sid, US_NET, {"country": "US", "outside": ["US"],
                                                                     "admins": True}, True, True)]
    assert len(notices) == 3
    assert _subjects() == sorted([
        ("amy@northwind.test", NOTICE + sign_in_watch.OUTSIDE),
        ("boss@northwind.test", ALERT + sign_in_watch.OUTSIDE_ADMIN),
        ("boss2@northwind.test", ALERT + sign_in_watch.OUTSIDE_ADMIN)])
    owner = _body("amy@northwind.test")
    assert "Signed in to: the console\n" in owner
    assert "From: United States (US)\n" in owner
    assert "Trusted countries: France (FR) and Germany (DE)\n" in owner
    assert "Browser: Firefox on Windows\n" in owner
    assert f"Network: {US_SAID}\n" in owner
    assert templates.IF_YOU + " " + IF_NOT in owner
    assert templates.WHERE_SECURITY in owner
    admin = _body("boss@northwind.test")
    assert "Account: amy@northwind[.]test\n" in admin
    assert "From: United States (US)\n" in admin
    assert "Trusted countries: France (FR) and Germany (DE)\n" in admin
    assert sign_in_watch.BLOCKED_ADMIN_FACT[1] not in admin
    assert "http" not in owner + admin


def test_both_answers_are_named(org):
    _write(org["amy"], _session(org["amy"]), IN_FR_BY_FILES_US_BY_SERVICE)
    assert _events(org["amy"])[0][3] == {"country": "FR", "second": "US", "outside": ["US"], "admins": True}
    said = "From: registered in France (FR); the lookup service places it in United States (US)\n"
    assert said in _body("amy@northwind.test")
    assert said in _body("boss@northwind.test")


def test_the_services_answer_that_agrees_is_named_once(org):
    _write(org["amy"], _session(org["amy"]), Standing(OUTSIDE, "US", "US", ("US",)))
    assert "From: United States (US)\n" in _body("amy@northwind.test")
    assert _events(org["amy"])[0][3]["second"] == "US"


def test_the_services_no_country_is_not_named(org):
    _write(org["amy"], _session(org["amy"]), Standing(OUTSIDE, "US", "none", ("US",)))
    assert "second" not in _events(org["amy"])[0][3]
    assert "From: United States (US)\n" in _body("amy@northwind.test")


def test_an_unknown_country_is_said(org):
    _write(org["amy"], _session(org["amy"]), Standing(OUTSIDE, "unknown", outside=("unknown",)))
    assert "From: an unknown country\n" in _body("amy@northwind.test")


def test_many_trusted_countries_are_said_without_being_cut_off(org):
    codes = ("FR", "DE", "IT", "ES", "PT", "NL", "BE", "LU", "AT", "CH", "DK", "SE", "NO", "FI", "IS",
             "IE", "GB", "PL", "CZ", "SK", "HU", "SI", "HR", "RO", "BG", "GR", "CY", "MT", "EE", "LV")
    _write(org["amy"], _session(org["amy"]), trusted=codes)
    line = [x for x in _body("amy@northwind.test").splitlines() if x.startswith("Trusted countries: ")][0]
    assert line.startswith("Trusted countries: France (FR), Germany (DE), Italy (IT)")
    assert line.endswith(" more") and "…" not in line
    named = len(line.split(", "))                 # "A, B, ..., K and n more": K is the last one named
    assert line.endswith(f" and {30 - named} more") and 1 < named < 30
    assert len(sign_in_watch.trusted_words(codes)) <= sign_in_watch.TRUSTED_WORDS_MAX


def test_a_few_trusted_countries_are_all_named():
    assert sign_in_watch.trusted_words(("FR",)) == "France (FR)"
    assert sign_in_watch.trusted_words(("FR", "DE", "IT")) == "France (FR), Germany (DE) and Italy (IT)"


def test_an_organisation_administrators_own_tells_the_super_administrator_too(org):
    _write(org["boss"], _session(org["boss"]))
    assert {to for to, _ in _subjects()} == {"boss@northwind.test", "boss2@northwind.test",
                                             "root@example.test"}


def test_an_allowance_under_alert_changes_nothing(org):
    assert len(_write(org["amy"], _session(org["amy"]), allowed=True)) == 3
    assert _events(org["amy"])[0][3] == {"country": "US", "outside": ["US"], "admins": True}


# --- once per session and network; safe against two writers --------------------------------------
def test_one_session_network_and_kind_is_written_once(org):
    """Per session, network AND kind (N303): two writers of one moment write the same kind - one row."""
    sid = _session(org["amy"])
    _write(org["amy"], sid)
    assert _write(org["amy"], sid) == []
    assert _write(org["amy"], sid, mode="block", allowed=True) == []         # also `outside_country`
    assert len(_events(org["amy"])) == 1


def test_a_session_let_in_then_refused_is_written_and_told_again(org, clock):
    """A session let in (Alert, an allowance) whose organisation turns to Block, or whose allowance ends, is
    refused - and its administrators must have been told (N303)."""
    sid = _session(org["amy"])
    _write(org["amy"], sid)
    clock[0] += timedelta(minutes=1)
    assert len(_write(org["amy"], sid, mode="block")) == 3        # the owner and two administrators
    assert [k for k, *_ in _events(org["amy"])] == [K.outside_country, K.blocked_country]
    assert _write(org["amy"], sid, mode="block") == []


def test_another_network_of_the_session_is_written_again(org, clock):
    sid = _session(org["amy"])
    _write(org["amy"], sid)
    clock[0] += timedelta(minutes=1)
    _write(org["amy"], sid, IN_JP, network=JP_NET)
    assert [(k, n) for k, _, n, *_ in _events(org["amy"])] == [(K.outside_country, US_NET),
                                                               (K.outside_country, JP_NET)]


def test_another_session_on_the_same_network_is_written_again(org, clock):
    _write(org["amy"], _session(org["amy"]))
    clock[0] += timedelta(minutes=1)
    _write(org["amy"], _session(org["amy"]))
    assert len(_events(org["amy"])) == 2


def test_another_persons_event_does_not_count(org):
    sid = _session(org["amy"])
    with base.SessionLocal() as s:                    # the same session and network, on bob's record
        bob = make_user(org["tid"], "operator", email="bob@northwind.test")
        s.add(m.SignInEvent(user_id=bob["id"], app=m.SessionApp.console, kind=K.outside_country,
                            session_id=sid, ip_prefix=US_NET, created_at=NOW))
        s.commit()
    assert len(_write(org["amy"], sid)) == 3


def test_other_kinds_of_the_session_do_not_count(org):
    sid = _session(org["amy"])
    with base.SessionLocal() as s:
        s.add(m.SignInEvent(user_id=org["amy"]["id"], app=m.SessionApp.console, kind=K.new_network,
                            session_id=sid, ip_prefix=US_NET, created_at=NOW))
        s.commit()
    assert len(_write(org["amy"], sid)) == 3


def test_a_session_with_no_network_is_written_once(org):
    sid = _session(org["amy"])
    _write(org["amy"], sid, network=None)
    _write(org["amy"], sid, network=None)
    assert len(_events(org["amy"])) == 1


def test_no_network_and_a_network_are_two(org):
    sid = _session(org["amy"])
    _write(org["amy"], sid, network=None)
    assert len(_write(org["amy"], sid, IN_JP, network=JP_NET)) == 3
    assert len(_events(org["amy"])) == 2


def test_without_a_session_every_call_is_written(org):
    """No session (the portal's one-call sign-in): each call is an attempt of its own - on record every
    time; the throttle keeps the second quiet (step 4 review)."""
    _write(org["amy"], None)
    assert _write(org["amy"], None) == []
    assert len(_events(org["amy"])) == 2


def test_two_writers_at_once_write_one_event(org):
    sid = _session(org["amy"])
    start, results = threading.Barrier(2), []

    def one():
        start.wait()
        results.append(len(_write(org["amy"], sid)))

    threads = [threading.Thread(target=one) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert sorted(results) == [0, 3]
    assert len(_events(org["amy"])) == 1


def test_the_writer_takes_the_persons_lock(org, monkeypatch):
    sid, taken = _session(org["amy"]), []
    real = sessions.lock_person
    monkeypatch.setattr(sessions, "lock_person", lambda db, uid: (taken.append(uid), real(db, uid)))
    _write(org["amy"], sid)
    assert taken == [org["amy"]["id"]]


def test_nothing_is_mailed_before_the_commit_and_nothing_for_a_roll_back(org):
    sid = _session(org["amy"])
    with base.SessionLocal() as s:
        sign_in_watch.outside_country(
            s, s.get(m.User, org["amy"]["id"]), app=m.SessionApp.console, session_id=sid,
            family=None, network=US_NET, outside=sign_in_watch.Outside(IN_US, TRUSTED, "alert"))
        assert _sent() == []
        s.rollback()
    assert _events(org["amy"]) == []
    assert len(_write(org["amy"], sid)) == 3            # the rolled-back one did not count


# --- the throttles --------------------------------------------------------------------------------
def test_alert_mails_once_a_day_per_person_and_country(org, clock):
    _write(org["amy"], _session(org["amy"]))
    clock[0] += timedelta(hours=23, minutes=59)
    assert _write(org["amy"], _session(org["amy"])) == []         # the same country: on record only
    assert [(r[3], r[4], r[5]) for r in _events(org["amy"])][1] == ({"country": "US", "outside": ["US"]},
                                                                    True, False)
    assert len(_write(org["amy"], _session(org["amy"], "6.6.6.6"), IN_JP, network=JP_NET)) == 3
    clock[0] += timedelta(minutes=2)
    assert len(_write(org["amy"], _session(org["amy"]))) == 3     # a day after the first


def test_a_sign_in_with_a_country_not_told_yet_is_told(org, clock):
    _write(org["amy"], _session(org["amy"]))
    clock[0] += timedelta(minutes=1)
    both = Standing(OUTSIDE, "US", "JP", ("US", "JP"))
    assert len(_write(org["amy"], _session(org["amy"]), both)) == 3
    clock[0] += timedelta(minutes=1)
    assert _write(org["amy"], _session(org["amy"]), IN_JP, network=JP_NET) == []


def test_alerts_throttle_is_per_person(org):
    _write(org["amy"], _session(org["amy"]))
    other = make_user(org["tid"], "operator", email="bob@northwind.test")
    assert len(_write(other, _session(other))) == 3


def test_block_mails_once_an_hour_per_person_and_country(org, clock):
    _write(org["amy"], _session(org["amy"]), mode="block")
    clock[0] += timedelta(minutes=59)
    assert _write(org["amy"], _session(org["amy"]), mode="block") == []
    clock[0] += timedelta(minutes=2)
    assert len(_write(org["amy"], _session(org["amy"]), mode="block")) == 3


def test_alert_and_block_are_throttled_apart(org):
    _write(org["amy"], _session(org["amy"]))
    assert len(_write(org["amy"], _session(org["amy"]), mode="block")) == 3


def test_a_notice_not_delivered_counts_as_not_told(org, clock):
    notices = _write(org["amy"], _session(org["amy"]))
    owner = [n for n in notices if n.to == "amy@northwind.test"][0]
    owner.not_sent()
    clock[0] += timedelta(minutes=5)
    assert [n.to for n in _write(org["amy"], _session(org["amy"]))] == ["amy@northwind.test"]


def test_the_administrators_throttle_has_its_own_mark(org, clock):
    notices = _write(org["amy"], _session(org["amy"]))
    [n for n in notices if n.to == "amy@northwind.test"][0].not_sent()
    clock[0] += timedelta(minutes=5)
    _write(org["amy"], _session(org["amy"]))
    assert "admins" not in _events(org["amy"])[1][3]


def _refusing(monkeypatch, *refused):
    """The mail server refuses the messages to `refused` (the outermost I/O); the others go."""
    real = mailer.send

    def send(mail):
        if mail.to in refused:
            raise mailer.MailDeliveryError("the mail server did not accept the message")
        return real(mail)
    monkeypatch.setattr(mailer, "send", send)
    return real


@pytest.mark.parametrize("mode, later", [("alert", timedelta(hours=2)), ("block", timedelta(minutes=5))])
def test_administrators_none_reached_count_as_not_told(org, clock, monkeypatch, mode, later):
    """FX15 (the silent-failure review's F1, N432): N127 for the administrators - the mail server refused
    EVERY administrator's alert, so the event's mark is taken back and the same country is told to them
    again (the throttle - a day under Alert, an hour under Block - would have kept it from them)."""
    real = _refusing(monkeypatch, "boss@northwind.test", "boss2@northwind.test")
    _write(org["amy"], _session(org["amy"]), mode=mode)
    assert "admins" not in _events(org["amy"])[0][3]
    monkeypatch.setattr(mailer, "send", real)                                  # the mail server is back
    clock[0] += later
    notices = _write(org["amy"], _session(org["amy"]), mode=mode)
    assert sorted(n.to for n in notices if n.to != "amy@northwind.test") == ["boss2@northwind.test",
                                                                              "boss@northwind.test"]
    assert len(_sent("boss@northwind.test")) == 1 and _events(org["amy"])[1][3]["admins"] is True


def test_one_administrator_reached_counts_as_told(org, clock, monkeypatch):
    """N127's rule for the administrators: one of them reached is the administrators told."""
    real = _refusing(monkeypatch, "boss2@northwind.test")
    _write(org["amy"], _session(org["amy"]))
    assert _events(org["amy"])[0][3]["admins"] is True
    monkeypatch.setattr(mailer, "send", real)
    clock[0] += timedelta(hours=2)
    assert _write(org["amy"], _session(org["amy"])) == []                     # throttled for the day: told


def _status(users, status):
    with base.SessionLocal() as s:
        for user in users:
            s.get(m.User, user["id"]).status = status
        s.commit()


def test_administrators_not_told_yet_are_told_though_the_owner_was(org, clock):
    admins = [org["boss"], org["boss2"], org["root"]]
    _status(admins, m.UserStatus.disabled)                   # nobody to tell: no administrators' mark
    assert [n.to for n in _write(org["amy"], _session(org["amy"]))] == ["amy@northwind.test"]
    _status(admins, m.UserStatus.active)
    clock[0] += timedelta(minutes=1)
    notices = _write(org["amy"], _session(org["amy"]))
    assert sorted(n.to for n in notices) == ["boss2@northwind.test", "boss@northwind.test"]


def test_an_administrators_mark_on_another_country_does_not_throttle(org, clock):
    _write(org["amy"], _session(org["amy"]), IN_JP, network=JP_NET)
    clock[0] += timedelta(minutes=1)
    notices = _write(org["amy"], _session(org["amy"]))
    assert sorted(n.to for n in notices) == ["amy@northwind.test", "boss2@northwind.test",
                                             "boss@northwind.test"]


# --- Block, and Block with an allowance ----------------------------------------------------------
def test_block_puts_it_on_record_and_tells_the_owner_and_the_administrators(org):
    sid = _session(org["amy"])
    _write(org["amy"], sid, mode="block")
    assert _events(org["amy"]) == [(K.blocked_country, sid, US_NET, {"country": "US", "outside": ["US"],
                                                                     "admins": True}, True, True)]
    assert _subjects() == sorted([
        ("amy@northwind.test", NOTICE + sign_in_watch.BLOCKED),
        ("boss@northwind.test", ALERT + sign_in_watch.BLOCKED_ADMIN),
        ("boss2@northwind.test", ALERT + sign_in_watch.BLOCKED_ADMIN)])
    owner = _body("amy@northwind.test")
    assert templates.IF_YOU not in owner
    assert sign_in_watch.BLOCKED_IF_YOU + " " + IF_NOT in owner
    assert "Signing in to: the console\n" in owner
    assert "From: United States (US)\n" in owner
    admin = _body("boss@northwind.test")
    assert "Signing in to: the console\n" in admin
    assert f"{sign_in_watch.BLOCKED_ADMIN_FACT[0]}: {sign_in_watch.BLOCKED_ADMIN_FACT[1]}\n" in admin


def test_an_allowed_sign_in_is_on_the_security_page_only_and_mails_nobody(org):
    sid = _session(org["amy"])
    assert _write(org["amy"], sid, mode="block", allowed=True) == []
    assert _events(org["amy"]) == [(K.outside_country, sid, US_NET,
                                    {"country": "US", "outside": ["US"], "allowed": True}, False, False)]
    assert _sent() == []


def test_an_allowed_one_does_not_throttle_a_stopped_one(org, clock):
    _write(org["amy"], _session(org["amy"]), mode="block", allowed=True)
    clock[0] += timedelta(minutes=1)
    assert len(_write(org["amy"], _session(org["amy"]), mode="block")) == 3


def test_the_portal_admin_pages_are_named_and_nothing_goes_until_the_caller_sends(org):
    with base.SessionLocal() as s:
        notices = sign_in_watch.outside_country(
            s, s.get(m.User, org["amy"]["id"]), app=m.SessionApp.portal_admin, session_id=None,
            family=None, network=None, outside=sign_in_watch.Outside(IN_US, TRUSTED, "block"))
        s.commit()
    assert _sent() == []                               # the writer sends nothing itself
    two_step.notify(*notices)
    owner = _body("amy@northwind.test")
    assert "Signing in to: the portal's admin pages\n" in owner
    assert "Browser: unknown\nNetwork: unknown\n" in owner
    assert _events(org["amy"])[0][:3] == (K.blocked_country, None, None)


# --- the notice's sentence ---------------------------------------------------------------------
def test_a_notice_says_by_default_there_is_nothing_to_do():
    body = templates.security_notice("op@corp.test", headline="Something").body
    assert "If this was you, there is nothing to do. If it was not, open PhishAwareness" in body


def test_a_notice_can_say_what_to_do_instead():
    body = templates.security_notice("op@corp.test", headline="Something", if_you="Do this.").body
    assert "Do this. If it was not, open PhishAwareness" in body
    assert "nothing to do" not in body


# --- one email per sign-in (N189: the new-device or new-network email is folded in) -----------------
def _signed_in(user, network="3.200.1.7", outside=None):
    with base.SessionLocal() as s:
        _, row = sessions.issue(s, user["id"], m.SessionApp.console, ip=network, ua=FIREFOX)
        watched = sign_in_watch.signed_in(s, s.get(m.User, user["id"]), row, device=None, outside=outside)
        s.commit()
    two_step.notify(*watched.notices)
    assert mailer.wait_until_sent()
    return watched.notices


def test_alert_folds_the_new_device_email_into_its_own(org, clock):
    _signed_in(org["amy"], "10.0.0.1")                         # the account's first sign-in: quiet
    clock[0] += timedelta(minutes=1)
    notices = _signed_in(org["amy"], outside=sign_in_watch.Outside(IN_US, TRUSTED, "alert"))
    assert sorted(n.to for n in notices) == ["amy@northwind.test", "boss2@northwind.test",
                                             "boss@northwind.test"]
    owner = _body("amy@northwind.test")
    assert _sent("amy@northwind.test")[0]["subject"] == NOTICE + sign_in_watch.OUTSIDE
    assert sign_in_watch.NEW_DEVICE_FACT[0] + ": " + sign_in_watch.NEW_DEVICE_FACT[1] + "\n" in owner
    assert "New network: yes - your account had not used it in the last 90 days\n" in owner
    assert "New device" not in _body("boss@northwind.test")
    kinds = {r[0]: r[5] for r in _events(org["amy"])}
    assert kinds == {K.new_device: True, K.outside_country: True}    # both told, by one email


def test_alert_folds_the_new_network_email_into_its_own(org, clock):
    with base.SessionLocal() as s:                            # a known device, a new network
        _, row = sessions.issue(s, org["amy"]["id"], m.SessionApp.console, ip="10.0.0.1", ua=FIREFOX)
        first = sign_in_watch.signed_in(s, s.get(m.User, org["amy"]["id"]), row, device=None)
        s.commit()
    clock[0] += timedelta(minutes=1)
    with base.SessionLocal() as s:
        _, row = sessions.issue(s, org["amy"]["id"], m.SessionApp.console, ip="3.200.1.7", ua=FIREFOX)
        watched = sign_in_watch.signed_in(s, s.get(m.User, org["amy"]["id"]), row, device=first.device,
                                          outside=sign_in_watch.Outside(IN_US, TRUSTED, "alert"))
        s.commit()
    two_step.notify(*watched.notices)
    assert mailer.wait_until_sent()
    owner = _body("amy@northwind.test")
    assert _sent("amy@northwind.test")[0]["subject"] == NOTICE + sign_in_watch.OUTSIDE
    assert "New network: yes - your account had not used it in the last 90 days\n" in owner
    assert "New device" not in owner
    assert {r[0]: r[5] for r in _events(org["amy"])} == {K.new_network: True, K.outside_country: True}


def test_the_folded_one_counts_as_not_told_when_the_email_is_not_delivered(org, clock):
    _signed_in(org["amy"], "10.0.0.1")
    clock[0] += timedelta(minutes=1)
    notices = _signed_in(org["amy"], outside=sign_in_watch.Outside(IN_US, TRUSTED, "alert"))
    [n for n in notices if n.to == "amy@northwind.test"][0].not_sent()
    assert {r[0]: r[5] for r in _events(org["amy"])} == {K.new_device: False, K.outside_country: False}


def test_with_the_alert_throttled_the_new_device_email_goes_on_its_own(org, clock):
    _signed_in(org["amy"], "10.0.0.1")
    _write(org["amy"], _session(org["amy"]))                   # told of the US today already
    dev_mail_before = len(_sent())
    clock[0] += timedelta(minutes=1)
    notices = _signed_in(org["amy"], outside=sign_in_watch.Outside(IN_US, TRUSTED, "alert"))
    assert [(n.to, n.subject) for n in notices] == [("amy@northwind.test", NOTICE + sign_in_watch.NEW_DEVICE)]
    assert len(_sent()) == dev_mail_before + 1
    notices[0].not_sent()                                      # its own notice untells its own row
    assert [r[5] for r in _events(org["amy"]) if r[0] == K.new_device] == [False]


def test_a_sign_in_already_on_record_still_sends_its_new_device_email(org, clock):
    _signed_in(org["amy"], "10.0.0.1")
    clock[0] += timedelta(minutes=1)
    with base.SessionLocal() as s:
        _, row = sessions.issue(s, org["amy"]["id"], m.SessionApp.console, ip="3.200.1.7", ua=FIREFOX)
        s.add(m.SignInEvent(user_id=org["amy"]["id"], app=m.SessionApp.console, kind=K.outside_country,
                            session_id=row.id, ip_prefix=US_NET, created_at=NOW))
        watched = sign_in_watch.signed_in(s, s.get(m.User, org["amy"]["id"]), row, device=None,
                                          outside=sign_in_watch.Outside(IN_US, TRUSTED, "alert"))
        s.commit()
    assert [(n.to, n.subject) for n in watched.notices] == [
        ("amy@northwind.test", NOTICE + sign_in_watch.NEW_DEVICE)]


def test_an_allowed_sign_in_keeps_its_new_device_email(org, clock):
    _signed_in(org["amy"], "10.0.0.1")
    clock[0] += timedelta(minutes=1)
    notices = _signed_in(org["amy"], outside=sign_in_watch.Outside(IN_US, TRUSTED, "block", True))
    assert [(n.to, n.subject) for n in notices] == [("amy@northwind.test", NOTICE + sign_in_watch.NEW_DEVICE)]
    assert "New network: yes" in _body("amy@northwind.test")


def test_a_quiet_sign_in_from_outside_still_alerts(org):
    notices = _signed_in(org["amy"], outside=sign_in_watch.Outside(IN_US, TRUSTED, "alert"))
    assert len(notices) == 3
    assert sign_in_watch.NEW_DEVICE_FACT[1] not in _body("amy@northwind.test")
    assert [r[0] for r in _events(org["amy"])] == [K.outside_country]


def test_without_outside_the_sign_in_is_as_today(org, clock):
    _signed_in(org["amy"], "10.0.0.1")
    clock[0] += timedelta(minutes=1)
    notices = _signed_in(org["amy"])
    assert [(n.to, n.subject) for n in notices] == [("amy@northwind.test", NOTICE + sign_in_watch.NEW_DEVICE)]
    assert {r[0] for r in _events(org["amy"])} == {K.new_device}
    body = _body("amy@northwind.test")
    assert "New network: yes" in body and "New device:" not in body
    assert templates.IF_YOU + " " + IF_NOT in body


# --- a running session's words (step 5, N304) -------------------------------------------------------
def test_a_running_session_refused_has_the_sessions_words(org):
    sid = _session(org["amy"])
    _write(org["amy"], sid, mode="block", running=True)
    assert _events(org["amy"])[0][3] == {"country": "US", "outside": ["US"], "running": True, "admins": True}
    assert _subjects() == sorted([
        ("amy@northwind.test", NOTICE + sign_in_watch.RUNNING_BLOCKED),
        ("boss@northwind.test", ALERT + sign_in_watch.RUNNING_BLOCKED_ADMIN),
        ("boss2@northwind.test", ALERT + sign_in_watch.RUNNING_BLOCKED_ADMIN)])
    body = _body("amy@northwind.test")
    assert "Signed in to: the console\n" in body and "Signing in to" not in body
    assert sign_in_watch.RUNNING_BLOCKED_IF_YOU in body and sign_in_watch.BLOCKED_IF_YOU not in body
    assert "What to do: " in _body("boss@northwind.test")


def test_a_running_session_let_in_has_the_sessions_words(org):
    _write(org["amy"], _session(org["amy"]), running=True)
    assert _subjects()[0] == ("amy@northwind.test", NOTICE + sign_in_watch.RUNNING_OUTSIDE)
    assert ("boss@northwind.test", ALERT + sign_in_watch.RUNNING_OUTSIDE_ADMIN) in _subjects()
    body = _body("amy@northwind.test")
    assert "Signed in to: the console\n" in body and templates.IF_YOU in body


def test_running_is_said_only_for_a_running_session(org):
    _write(org["amy"], _session(org["amy"]), mode="block")
    assert "running" not in _events(org["amy"])[0][3]
    assert "Signing in to: the console\n" in _body("amy@northwind.test")


def test_a_running_sessions_refusal_deletes_no_unfinished_event(org):
    sid = _session(org["amy"])
    with base.SessionLocal() as s:
        s.add(m.SignInEvent(user_id=org["amy"]["id"], app=m.SessionApp.console, kind=K.unfinished,
                            session_id=sid, ip_prefix=US_NET, created_at=NOW, notify_after=NOW))
        s.commit()
    _write(org["amy"], sid, mode="block", running=True)
    assert sorted(k.value for k, *_ in _events(org["amy"])) == ["blocked_country", "unfinished"]
