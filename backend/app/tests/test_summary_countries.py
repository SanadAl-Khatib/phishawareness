"""The daily summary's lines about the country check (Phase 7b, step 6 item 5:
N184, N208; design calls N347 onward).

* An organisation whose setting is on (Alert or Block, the install's switch
  not off) hears in its administrators' daily summary when this server has
  NO country data at all - its sign-ins are not checked by country (N184).
* One with the lookup ticked hears how often the lookup service could not be
  asked YESTERDAY (UTC) - those sign-ins and signed-in sessions were checked
  with the files only (N208).
* The summary goes out for these lines even with nothing new to review -
  once a day for each organisation: its record of the day is the claim, so
  of two processes one sends them; an email none of its administrators got
  puts the claim back.
* Who hears: the organisation's active administrators - the super
  administrator when it has none. Only the clock and the mail transport are
  replaced."""
from __future__ import annotations

from datetime import timedelta

import pytest

import app.db.base as base
from app import countries
from app.accounts import upkeep
from app.config import settings
from app.countries import parse
from app.db import models as m
from app.mail import mailer, templates
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import make_user, sent_mail
from app.tests.test_country_verify import SAMPLE

tid, clock = watch.tid, watch.clock          # their fixtures: Northwind, a set clock (09:00 UTC)
NOT_ASKED_3 = ("The lookup service could not be asked 3 times yesterday - those sign-ins and signed-in "
               "sessions were checked with the registry files only.")


@pytest.fixture
def org(tid, clock, monkeypatch):
    """Northwind on Block (France), no country data until a test installs it;
    two administrators, an operator, the super administrator."""
    monkeypatch.setattr(countries, "_table", None)
    with base.SessionLocal() as s:
        s.add(m.SignInCountries(tenant_id=tid, mode=m.CountryMode.block, countries=["FR"],
                                time_zone="Europe/Paris"))
        s.commit()
    return {"tid": tid, "admin": make_user(tid, "org_admin"), "admin2": make_user(tid, "org_admin"),
            "operator": make_user(tid, "operator"), "boss": make_user(None, "super_admin")}


def _with_data():
    countries.install(parse(SAMPLE.read_text(encoding="ascii").splitlines()))


def _setting(tenant_id, **values):
    with base.SessionLocal() as s:
        row = s.get(m.SignInCountries, tenant_id)
        for name, value in values.items():
            setattr(row, name, value)
        s.commit()


def _service(monkeypatch):
    """This server has a lookup service (FX22: a tick without one is a line of its own)."""
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP", "ipinfo")
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_KEY", "test-lookup-token")


def _not_asked_yesterday(now, n):
    with base.SessionLocal() as s:
        s.add(m.CountryLookupDay(day=(now - timedelta(days=1)).date(), asked=10, not_asked=n))
        s.commit()


def _mails(person):
    assert mailer.wait_until_sent()
    return [(x["subject"], x["body"]) for x in sent_mail(person["email"])
            if x["subject"] in (templates.REVIEW_SUBJECT, templates.COUNTRIES_SUBJECT)]


# --- no country data (N184) --------------------------------------------------------------------------
def test_no_country_data_is_said_to_the_organisations_administrators(org, clock):
    assert upkeep.summarise(clock[0]) == 2
    for who in ("admin", "admin2"):
        [(subject, body)] = _mails(org[who])
        assert subject == templates.COUNTRIES_SUBJECT
        assert upkeep.NO_COUNTRY_DATA in body and "To review list" not in body and "http" not in body
        assert "look at the sign-in countries under Manage, then Settings." in body
    assert _mails(org["operator"]) == [] and _mails(org["boss"]) == []


def test_each_organisation_is_claimed_on_its_own_and_a_line_is_said_once(org, clock):
    """Two more organisations on Block with no administrator of their own:
    the super administrator hears the line once; each organisation has its
    own record - another action on the record is no claim."""
    others = []
    with base.SessionLocal() as s:
        for name in ("Southwind", "Eastwind"):
            tenant = m.Tenant(name=name)
            s.add(tenant)
            s.flush()
            s.add(m.SignInCountries(tenant_id=tenant.id, mode=m.CountryMode.block, countries=["FR"],
                                    time_zone="Europe/Paris"))
            others.append(tenant.id)
        s.add(m.AuditLog(tenant_id=others[1], actor="someone", action="sign_in_reviewed",
                         created_at=clock[0]))
        s.commit()
    assert upkeep.summarise(clock[0]) == 3                               # admin, admin2, boss
    [(_, body)] = _mails(org["boss"])
    assert body.count(upkeep.NO_COUNTRY_DATA) == 1
    with base.SessionLocal() as s:
        claimed = {a.tenant_id for a in s.query(m.AuditLog).filter_by(action=upkeep.COUNTRY_CLAIM)}
    assert claimed == {org["tid"], *others}


def test_it_is_said_once_a_day(org, clock):
    assert upkeep.summarise(clock[0]) == 2
    assert upkeep.summarise(clock[0] + timedelta(hours=2)) == 0          # another process, the same day
    assert upkeep.summarise(clock[0] + timedelta(days=1)) == 2           # the next day again
    assert len(_mails(org["admin"])) == 2
    with base.SessionLocal() as s:
        assert s.query(m.AuditLog).filter_by(tenant_id=org["tid"], action=upkeep.COUNTRY_CLAIM).count() == 2


def test_a_record_claims_its_own_organisation_only(org, clock):
    """Another organisation turned on later the same day still hears its
    line: Northwind's record is Northwind's claim alone."""
    assert upkeep.summarise(clock[0]) == 2
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Southwind")
        s.add(tenant)
        s.flush()
        s.add(m.SignInCountries(tenant_id=tenant.id, mode=m.CountryMode.alert, countries=["FR"],
                                time_zone="Europe/Paris"))
        s.commit()
        southwind = tenant.id
    boss = make_user(southwind, "org_admin")
    assert upkeep.summarise(clock[0] + timedelta(hours=2)) == 1
    [(_, body)] = _mails(boss)
    assert upkeep.NO_COUNTRY_DATA in body


def test_with_country_data_nothing_is_said(org, clock):
    _with_data()
    assert upkeep.summarise(clock[0]) == 0 and _mails(org["admin"]) == []


@pytest.mark.parametrize("how", ["mode off", "no setting", "the install switched off"])
def test_an_organisation_not_checked_hears_nothing(org, clock, monkeypatch, how):
    if how == "mode off":
        _setting(org["tid"], mode=m.CountryMode.off)
    elif how == "no setting":
        with base.SessionLocal() as s:
            s.delete(s.get(m.SignInCountries, org["tid"]))
            s.commit()
    else:
        monkeypatch.setattr(settings, "SIGN_IN_COUNTRIES", "off")
    assert upkeep.summarise(clock[0]) == 0 and _mails(org["admin"]) == []


def test_with_no_administrator_of_its_own_the_super_administrator_hears_it(org, clock):
    with base.SessionLocal() as s:
        for who in ("admin", "admin2"):
            s.get(m.User, org[who]["id"]).status = m.UserStatus.disabled
        s.commit()
    assert upkeep.summarise(clock[0]) == 1
    [(_, body)] = _mails(org["boss"])
    assert upkeep.NO_COUNTRY_DATA in body


# --- the lookup service's misses (N208) ----------------------------------------------------------------
def test_yesterdays_misses_are_said_when_the_lookup_is_ticked(org, clock):
    _with_data()
    _setting(org["tid"], second_source=True)
    _not_asked_yesterday(clock[0], 3)
    assert upkeep.summarise(clock[0]) == 2
    [(subject, body)] = _mails(org["admin"])
    assert subject == templates.COUNTRIES_SUBJECT and NOT_ASKED_3 in body
    assert upkeep.NO_COUNTRY_DATA not in body


def test_one_miss_is_one_time(org, clock):
    _with_data()
    _setting(org["tid"], second_source=True)
    _not_asked_yesterday(clock[0], 1)
    upkeep.summarise(clock[0])
    [(_, body)] = _mails(org["admin"])
    assert "could not be asked 1 time yesterday" in body


@pytest.mark.parametrize("ticked, missed", [(False, 3), (True, 0)])
def test_no_line_without_the_tick_or_without_a_miss(org, clock, monkeypatch, ticked, missed):
    _service(monkeypatch)                     # a tick with no service is said (FX22) - here there is one
    _with_data()
    _setting(org["tid"], second_source=ticked)
    _not_asked_yesterday(clock[0], missed)
    assert upkeep.summarise(clock[0]) == 0


def test_todays_misses_wait_for_tomorrows_summary(org, clock, monkeypatch):
    _service(monkeypatch)
    _with_data()
    _setting(org["tid"], second_source=True)
    with base.SessionLocal() as s:
        s.add(m.CountryLookupDay(day=clock[0].date(), asked=5, not_asked=4))
        s.commit()
    assert upkeep.summarise(clock[0]) == 0


def test_both_lines_and_the_entries_go_in_one_email(org, clock):
    _setting(org["tid"], second_source=True)
    _not_asked_yesterday(clock[0], 3)
    with base.SessionLocal() as s:
        hour_ago = clock[0] - timedelta(hours=1)
        s.add(m.SignInEvent(user_id=org["operator"]["id"], app=m.SessionApp.console,
                            kind=m.SignInEventKind.code_lock, created_at=hour_ago, listed_at=hour_ago))
        s.commit()
    assert upkeep.summarise(clock[0]) == 2
    [(subject, body)] = _mails(org["admin"])
    assert subject == templates.REVIEW_SUBJECT
    assert "1 entry about 1 account - 1 of them high risk" in body
    assert body.index("1 of them high risk") < body.index(upkeep.NO_COUNTRY_DATA) < body.index(NOT_ASKED_3)


# --- an email not sent puts the claim back -------------------------------------------------------------
def test_an_email_none_of_its_administrators_got_is_tried_the_next_run(org, clock, monkeypatch):
    real = mailer.send

    def refused(mail):
        raise mailer.MailError("the mail server said no")
    monkeypatch.setattr(mailer, "send", refused)
    assert upkeep.summarise(clock[0]) == 0
    with base.SessionLocal() as s:
        assert s.query(m.AuditLog).filter_by(tenant_id=org["tid"], action=upkeep.COUNTRY_CLAIM).count() == 0
    monkeypatch.setattr(mailer, "send", real)
    assert upkeep.summarise(clock[0] + timedelta(minutes=5)) == 2
