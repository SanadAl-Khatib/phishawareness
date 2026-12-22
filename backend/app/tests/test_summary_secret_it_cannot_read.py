"""FX60 (found by agent A while testing FX18 - its FA1; the manager's number;
design call N520): an organisation with a secret this server cannot decrypt
(saved under another ENCRYPTION_KEY) stops no other organisation's daily
summary. Before, the summary took each organisation's lock with
tenancy.lock_roster, which LOADED the tenant row then (until N3539) -
decrypting every secret column of it: one such organisation made the whole
step fail, every day, for every organisation and 7a's entries too. Now the lock is taken by the
organisation's id alone. Only the clock and the mail transport are replaced."""
from __future__ import annotations

from datetime import timedelta

from cryptography.fernet import Fernet
from sqlalchemy import text

import app.db.base as base
from app.accounts import upkeep, wrong_passwords
from app.countries import refresh
from app.db import models as m
from app.mail import templates
from app.tests import test_summary_countries as summary
from app.tests.accounts import make_user

tid, clock, org = summary.tid, summary.clock, summary.org       # Northwind on Block, no data: a line


def _job(monkeypatch, now):
    """The upkeep job's run - only its summary does anything; a step's failure is logged, not raised."""
    monkeypatch.setattr(wrong_passwords, "write", lambda when: 0)
    monkeypatch.setattr(upkeep, "deliver", lambda when: 0)
    monkeypatch.setattr(upkeep, "cleanup", lambda when: {})
    monkeypatch.setattr(refresh, "upkeep_step", lambda when: True)
    upkeep.Job(started=now - timedelta(days=1)).run_once(now)


def test_an_organisation_whose_secret_cannot_be_read_stops_no_summary(org, clock, monkeypatch):
    with base.SessionLocal() as s:
        other = m.Tenant(name="Southwind")
        s.add(other)
        s.flush()
        s.add(m.SignInCountries(tenant_id=other.id, mode=m.CountryMode.alert, countries=["FR"],
                                time_zone="Europe/Paris"))
        s.add(m.SignInEvent(user_id=org["operator"]["id"], app=m.SessionApp.console,
                            kind=m.SignInEventKind.code_lock, created_at=clock[0] - timedelta(hours=1),
                            listed_at=clock[0] - timedelta(hours=1)))
        s.commit()
        southwind = other.id
    stranger = Fernet(Fernet.generate_key()).encrypt(b"a GoPhish key under another key").decode()
    with base.SessionLocal() as s:
        s.execute(text("UPDATE tenants SET gophish_api_key = :v WHERE id = :i"),
                  {"v": stranger, "i": southwind})
        s.commit()
    its_admin = make_user(southwind, "org_admin")
    _job(monkeypatch, clock[0])
    northwind, southwind_mails = summary._mails(org["admin"]), summary._mails(its_admin)
    assert (len(northwind), len(southwind_mails)) == (1, 1)
    [(subject, body)] = northwind                                # Northwind: its entry and its line
    assert subject == templates.REVIEW_SUBJECT and "1 entry about 1 account" in body
    assert upkeep.NO_COUNTRY_DATA in body
    assert upkeep.NO_COUNTRY_DATA in southwind_mails[0][1]       # Southwind: its own line
