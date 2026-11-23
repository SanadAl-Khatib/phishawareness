"""FX18 (Phase 7b review: the silent-failure review's F5; the manager's N501;
design calls N511-N514): PhishAwareness knows when its portal last read the
organisation's trusted countries - before, the console said "The portal
follows the change within 5 minutes" and nothing checked it.

* The record: the portal's proved read (GET .../portal/sign-in-countries, the
  organisation's own service token) is noted on the organisation's setting
  row (`portal_read_at`) - when none is noted, when the noted one is over a
  minute old, or when the setting was changed after it: the first read after
  a change is always noted. What is noted is the read of the setting as it
  is - a change saved between the read and its note waits for the next read -
  and never earlier than that setting's save; the noted time never moves
  back. No setting row: nothing is noted (a read never makes one). A busy
  database skips the note; the read still answers.
* The setting's API (GET / PUT .../manage/sign-in-countries) says whether the
  organisation has a portal token now (`portal_token`) and when its portal
  last read the setting (`portal_read_at`, null: never noted) - the console's
  section says it (N501's console rule; agent C1).
* The daily summary: an organisation whose check is on (Alert or Block), that
  has a portal token, and whose portal has not read the setting for an hour,
  hears it - the organisation named. The hour counts from the later of the
  last noted read (none: the setting's save) and this server's upkeep start
  (N512): a portal cannot read while PhishAwareness is down, and right after
  an upgrade nothing is noted yet.
Only the clock, the client's address and the mail transport are replaced."""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import event, text

import app.db.base as base
from app import countries
from app.accounts import sessions, upkeep, wrong_passwords
from app.accounts import trusted_countries as tc
from app.api.manage import sign_in_countries as route
from app.config import settings
from app.countries import parse, refresh
from app.db import models as m
from app.mail import mailer, templates
from app.main import app
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import make_user, sent_mail
from app.tests.test_sign_in_countries import ALERT, FR, SAMPLE, Browser
from app.tests.test_sign_in_watch import PORTAL_TOKEN

tid, clock = watch.tid, watch.clock      # their fixtures: Northwind (a portal token), a clock (09:00:15 UTC)
SETTING = "/api/v1/tenants/{}/portal/sign-in-countries"
NEVER = ("PhishAwareness has no record that the portal of {} has read the sign-in countries setting. "
         "Until it does, the portal checks sign-ins with the last copy it has, or not by country at all if "
         "it has none. Ask the operator of the portal's server to check the portal's log.")
LAST = ("The portal of {} last read the sign-in countries setting from PhishAwareness at {} UTC, more than "
        "an hour ago. Until it reads it again, the portal checks sign-ins with the last copy it has, or not "
        "by country at all if it has none. Ask the operator of the portal's server to check the portal's "
        "log.")


def _read(tenant_id, token=PORTAL_TOKEN):
    """The portal's upkeep job reads the setting (its service token)."""
    return TestClient(app).get(SETTING.format(tenant_id), headers={"X-Portal-Token": token})


def _trusts(tenant_id, saved, mode="block", **values):
    with base.SessionLocal() as s:
        s.add(m.SignInCountries(tenant_id=tenant_id, mode=m.CountryMode(mode), countries=["FR"],
                                time_zone="Europe/Paris", updated_at=saved, **values))
        s.commit()


def _change(tenant_id, at, mode="alert"):
    """Another administrator's save, committed (the page's PUT writes these two)."""
    with base.SessionLocal() as s:
        row = s.get(m.SignInCountries, tenant_id)
        row.mode, row.updated_at = m.CountryMode(mode), at
        s.commit()


def _noted(tenant_id):
    with base.SessionLocal() as s:
        row = s.get(m.SignInCountries, tenant_id)
        return None if row is None else row.portal_read_at


@pytest.fixture
def writes(fresh_db):
    """The UPDATEs of the setting rows this test's requests made."""
    seen = []

    def grab(conn, cursor, statement, parameters, context, executemany):
        if " ".join(statement.split()).upper().startswith("UPDATE SIGN_IN_COUNTRIES"):
            seen.append(statement)
    event.listen(fresh_db, "before_cursor_execute", grab)
    yield seen
    event.remove(fresh_db, "before_cursor_execute", grab)


class _Told(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        self.lines.append((record.levelno, record.getMessage()))


# --- the record (N501, N511) ---------------------------------------------------------------------------
def test_the_portals_read_is_noted_on_its_organisations_setting(tid, clock):
    _trusts(tid, saved=clock[0] - timedelta(hours=2))
    r = _read(tid)
    assert (r.status_code, r.json()["mode"]) == (200, "block")
    assert _noted(tid) == clock[0]


def test_with_no_setting_nothing_is_noted_and_no_row_is_made(tid, clock):
    r = _read(tid)
    assert (r.status_code, r.json()["mode"]) == (200, "off")
    with base.SessionLocal() as s:
        assert s.query(m.SignInCountries).count() == 0


def test_a_read_within_the_minute_writes_nothing(tid, clock, writes):
    _trusts(tid, saved=clock[0] - timedelta(hours=2))
    first = clock[0]
    _read(tid)
    for seconds in (1, 30, 60):                                  # a minute old is not over a minute
        clock[0] = first + timedelta(seconds=seconds)
        assert _read(tid).status_code == 200
    assert (_noted(tid), len(writes)) == (first, 1)              # one write: the first read's
    clock[0] = first + timedelta(seconds=60, microseconds=1)     # over a minute old: noted again
    _read(tid)
    assert (_noted(tid), len(writes)) == (clock[0], 2)


def test_the_first_read_after_a_change_is_always_noted(tid, clock):
    _trusts(tid, saved=clock[0] - timedelta(hours=2))
    first = clock[0]
    _read(tid)
    _change(tid, first + timedelta(seconds=10))                  # saved again, ten seconds later
    clock[0] = first + timedelta(seconds=20)                     # within the minute of the last note
    assert _read(tid).json()["mode"] == "alert"
    assert _noted(tid) == clock[0]


def test_a_change_saved_between_the_read_and_its_note_waits_for_the_next_read(tid, clock, monkeypatch):
    """The portal was given the setting as it was: a save committed after that
    and before the note must not be taken as read - the console would say the
    portal follows a change it has not seen."""
    _trusts(tid, saved=clock[0] - timedelta(hours=2))
    real = tc.stored

    def saved_meanwhile(db, tenant_id):
        given = real(db, tenant_id)
        _change(tenant_id, clock[0] - timedelta(seconds=1))
        return given
    monkeypatch.setattr(tc, "stored", saved_meanwhile)
    assert _read(tid).json()["mode"] == "block"                  # the setting as it was
    assert _noted(tid) is None
    monkeypatch.setattr(tc, "stored", real)
    assert _read(tid).json()["mode"] == "alert"                  # the next read is of the change
    assert _noted(tid) == clock[0]


def test_the_noted_time_never_moves_back(tid, clock, monkeypatch):
    """Another process noted a read meanwhile with a clock ahead of this one's:
    this later note does not put the time back."""
    _trusts(tid, saved=clock[0] - timedelta(hours=2), portal_read_at=clock[0] - timedelta(minutes=10))
    real = tc.stored
    ahead = clock[0] + timedelta(seconds=30)

    def noted_meanwhile(db, tenant_id):
        given = real(db, tenant_id)
        with base.SessionLocal() as s:
            s.get(m.SignInCountries, tenant_id).portal_read_at = ahead
            s.commit()
        return given
    monkeypatch.setattr(tc, "stored", noted_meanwhile)
    assert _read(tid).status_code == 200
    assert _noted(tid) == ahead


def test_a_read_is_noted_no_earlier_than_the_setting_it_read(tid, clock):
    """The save came from a server whose clock is ahead of this one's: the read
    of that setting is noted at its save, never before it."""
    _trusts(tid, saved=clock[0] + timedelta(seconds=40))
    _read(tid)
    assert _noted(tid) == clock[0] + timedelta(seconds=40)


def test_a_busy_database_skips_the_note_and_the_read_still_answers(tid, clock, fresh_db):
    _trusts(tid, saved=clock[0] - timedelta(hours=2))
    told = _Told()
    tc.log.addHandler(told)
    holder = fresh_db.connect()
    holder.exec_driver_sql("BEGIN IMMEDIATE")                    # a long writer holds the lock
    try:
        started = time.monotonic()
        r = _read(tid)
        waited = time.monotonic() - started
    finally:
        holder.rollback()
        holder.close()
        tc.log.removeHandler(told)
    assert (r.status_code, r.json()["mode"]) == (200, "block")
    assert waited < 5                                            # TOUCH_WAIT_MS, not the engine's 30 s
    assert _noted(tid) is None
    assert [level for level, _ in told.lines] == [logging.WARNING]          # said, never raised
    assert tid in told.lines[0][1] and "the next one notes it" in told.lines[0][1]
    assert _read(tid).status_code == 200 and _noted(tid) == clock[0]


def test_a_read_with_a_wrong_token_is_not_noted(tid, clock):
    _trusts(tid, saved=clock[0] - timedelta(hours=2))
    assert _read(tid, token="a-wrong-token-0123456789abcdef").status_code == 401
    assert _noted(tid) is None


# --- the setting's API: what the console's section is told (N501) ---------------------------------------
@pytest.fixture
def table(monkeypatch):
    monkeypatch.setattr(countries, "_table", None)
    countries.install(parse(SAMPLE.read_text(encoding="ascii").splitlines()))


@pytest.fixture
def now(monkeypatch):
    """One clock for the save (the page's route) and the portal's read
    (sessions._now) - near the real time: the console's own session and the
    authenticator's codes stay the tests' usual ones."""
    t = [datetime.now(timezone.utc).replace(microsecond=0)]
    monkeypatch.setattr(sessions, "_now", lambda: t[0])
    monkeypatch.setattr(route, "_now", lambda: t[0])
    return t


def _token(tenant_id, value):
    with base.SessionLocal() as s:
        s.get(m.Tenant, tenant_id).portal_service_token = value
        s.commit()


def _when(answer):
    return None if answer is None else datetime.fromisoformat(answer.replace("Z", "+00:00"))


def test_the_page_says_whether_a_portal_can_read_the_setting(tid, table):
    boss = Browser(make_user(tid, "org_admin"), FR)
    assert boss.get(tid).json()["portal_token"] is True                  # Northwind has a portal token
    _token(tid, None)
    j = boss.get(tid).json()
    assert (j["portal_token"], j["portal_read_at"]) == (False, None)


def test_the_page_says_when_the_portal_last_read_the_setting(tid, table, now):
    boss = Browser(make_user(tid, "org_admin"), FR)
    assert boss.put(tid, **ALERT).json()["portal_read_at"] is None       # never noted
    read = now[0] = now[0] + timedelta(minutes=2)
    assert _read(tid).status_code == 200
    j = boss.get(tid).json()
    assert _when(j["portal_read_at"]) == read and _when(j["updated_at"]) < read


def test_after_a_change_the_page_has_the_read_before_it(tid, table, now):
    """N501's console rule then says the portal has not read the setting since
    this change - until its next read."""
    boss = Browser(make_user(tid, "org_admin"), FR)
    boss.put(tid, **ALERT)
    now[0] += timedelta(minutes=2)
    _read(tid)
    read = now[0]
    now[0] += timedelta(minutes=1)
    j = boss.put(tid, **{**ALERT, "mode": "block"}).json()
    assert (_when(j["portal_read_at"]), _when(j["updated_at"])) == (read, now[0])
    now[0] += timedelta(seconds=5)
    _read(tid)                                                           # within the minute: noted
    assert _when(boss.get(tid).json()["portal_read_at"]) == now[0]


def test_the_two_fields_are_in_the_answers_description():
    """N501's contract: exactly these two fields - a bool, and a time or null."""
    props = app.openapi()["components"]["schemas"]["SignInCountriesOut"]["properties"]
    assert props["portal_token"]["type"] == "boolean"
    assert {"type": "string", "format": "date-time"} in props["portal_read_at"]["anyOf"]
    assert {"type": "null"} in props["portal_read_at"]["anyOf"]
    assert set(props) == {"tenant_id", "mode", "countries", "time_zone", "second_source", "updated_at",
                          "updated_by", "your_address", "data", "install_off", "install_switch_unknown",
                          "lookup_service", "warning", "lookup", "portal_token", "portal_read_at",
                          "changed"}                         # FX49's (N503)


# --- the daily summary's line (N501, N512, N513) ----------------------------------------------------------
@pytest.fixture
def org(tid, clock, monkeypatch):
    """Northwind on Block (France), its setting saved two hours ago, country
    data in; two administrators and the super administrator."""
    monkeypatch.setattr(countries, "_table", None)
    countries.install(parse(SAMPLE.read_text(encoding="ascii").splitlines()))
    _trusts(tid, saved=clock[0] - timedelta(hours=2))
    return {"tid": tid, "admin": make_user(tid, "org_admin"), "admin2": make_user(tid, "org_admin"),
            "boss": make_user(None, "super_admin")}


def _mails(person):
    assert mailer.wait_until_sent()
    return [(x["subject"], x["body"]) for x in sent_mail(person["email"])
            if x["subject"] in (templates.REVIEW_SUBJECT, templates.COUNTRIES_SUBJECT)]


def _noted_at(tenant_id, at):
    with base.SessionLocal() as s:
        s.get(m.SignInCountries, tenant_id).portal_read_at = at
        s.commit()


def _job(monkeypatch, started, now):
    """The upkeep job of a process that started at `started`, run at `now` -
    only its summary does anything."""
    monkeypatch.setattr(wrong_passwords, "write", lambda when: 0)
    monkeypatch.setattr(upkeep, "deliver", lambda when: 0)
    monkeypatch.setattr(upkeep, "cleanup", lambda when: {})
    monkeypatch.setattr(refresh, "upkeep_step", lambda when: True)
    upkeep.Job(started=started).run_once(now)


def test_a_portal_that_never_read_the_setting_is_said(org, clock):
    assert upkeep.summarise(clock[0]) == 2
    for who in ("admin", "admin2"):
        [(subject, body)] = _mails(org[who])
        assert subject == templates.COUNTRIES_SUBJECT and NEVER.format("Northwind") in body
        assert upkeep.NO_COUNTRY_DATA not in body
    assert _mails(org["boss"]) == []


def test_a_read_over_an_hour_old_is_said_with_its_time(org, clock):
    _noted_at(org["tid"], clock[0] - timedelta(hours=1))                 # an hour is enough
    assert upkeep.summarise(clock[0]) == 2
    [(_, body)] = _mails(org["admin"])
    assert LAST.format("Northwind", "2026-10-23 08:00") in body


def test_a_read_within_the_hour_says_nothing(org, clock):
    _noted_at(org["tid"], clock[0] - timedelta(minutes=59, seconds=59))
    assert upkeep.summarise(clock[0]) == 0


def test_a_setting_saved_within_the_hour_and_not_read_yet_says_nothing(org, clock):
    _change(org["tid"], clock[0] - timedelta(minutes=30), mode="block")
    assert upkeep.summarise(clock[0]) == 0


@pytest.mark.parametrize("how", ["no portal token", "an empty portal token", "mode off", "no setting"])
def test_no_line_where_no_portal_reads_or_nothing_is_checked(org, clock, how):
    if how == "no portal token":
        _token(org["tid"], None)
    elif how == "an empty portal token":
        _token(org["tid"], "")
    elif how == "mode off":
        _change(org["tid"], clock[0] - timedelta(hours=2), mode="off")
    else:
        with base.SessionLocal() as s:
            s.delete(s.get(m.SignInCountries, org["tid"]))
            s.commit()
    assert upkeep.summarise(clock[0]) == 0 and _mails(org["admin"]) == []


def test_a_token_this_server_cannot_read_still_counts(org, clock):
    """A token saved under another ENCRYPTION_KEY: the portal cannot be proved
    with it, so it reads nothing - its line is due. The lines are read without
    decrypting any organisation's token: one that cannot be read stops no
    other organisation's lines."""
    stranger = Fernet(Fernet.generate_key()).encrypt(b"portal-service-token-under-another-key").decode()
    with base.SessionLocal() as s:
        s.execute(text("UPDATE tenants SET portal_service_token = :v WHERE id = :i"),
                  {"v": stranger, "i": org["tid"]})
        s.commit()
    with base.SessionLocal() as s:
        assert upkeep._country_lines(s, clock[0]) == {org["tid"]: [NEVER.format("Northwind")]}


def test_the_line_is_said_whatever_this_servers_switch(org, clock, monkeypatch):
    """SIGN_IN_COUNTRIES is each app's own (N196, N340): with this server's off,
    the portal still checks by the setting as saved - so its reads still
    matter; this server's own lines are not said."""
    monkeypatch.setattr(countries, "_table", None)                       # no data here: not said either
    with base.SessionLocal() as s:                                       # ... nor the lookup's misses
        s.get(m.SignInCountries, org["tid"]).second_source = True
        s.add(m.CountryLookupDay(day=(clock[0] - timedelta(days=1)).date(), asked=10, not_asked=3))
        s.commit()
    monkeypatch.setattr(settings, "SIGN_IN_COUNTRIES", "off")
    assert upkeep.summarise(clock[0]) == 2
    [(_, body)] = _mails(org["admin"])
    assert NEVER.format("Northwind") in body
    assert upkeep.NO_COUNTRY_DATA not in body and "could not be asked" not in body


def test_the_line_goes_with_the_other_lines_in_one_email(org, clock, monkeypatch):
    monkeypatch.setattr(countries, "_table", None)
    assert upkeep.summarise(clock[0]) == 2
    [(subject, body)] = _mails(org["admin"])
    assert body.index(upkeep.NO_COUNTRY_DATA) < body.index(NEVER.format("Northwind"))


def test_each_organisation_is_named(org, clock):
    """The super administrator hears the lines of organisations with no
    administrator of their own - each portal by its organisation's name."""
    with base.SessionLocal() as s:
        for name in ("Southwind", "east.example"):
            tenant = m.Tenant(name=name, portal_service_token=PORTAL_TOKEN)
            s.add(tenant)
            s.flush()
            s.add(m.SignInCountries(tenant_id=tenant.id, mode=m.CountryMode.alert, countries=["FR"],
                                    time_zone="Europe/Paris", updated_at=clock[0] - timedelta(hours=3)))
        s.commit()
    assert upkeep.summarise(clock[0]) == 3                                # admin, admin2, boss
    [(_, body)] = _mails(org["boss"])
    assert NEVER.format("Southwind") in body and NEVER.format("east[.]example") in body
    assert "Northwind" not in body                                       # it has administrators of its own


def test_it_is_said_once_a_day_and_its_claim_goes_back_when_nobody_got_it(org, clock, monkeypatch):
    real = mailer.send

    def refused(mail):
        raise mailer.MailError("the mail server said no")
    monkeypatch.setattr(mailer, "send", refused)
    assert upkeep.summarise(clock[0]) == 0
    monkeypatch.setattr(mailer, "send", real)
    assert upkeep.summarise(clock[0] + timedelta(minutes=5)) == 2
    assert upkeep.summarise(clock[0] + timedelta(hours=2)) == 0          # once a day
    assert upkeep.summarise(clock[0] + timedelta(days=1)) == 2


@pytest.mark.parametrize("up_for, said", [(timedelta(minutes=1), False), (timedelta(minutes=59), False),
                                          (timedelta(hours=1), True), (timedelta(days=2), True)])
def test_the_hour_counts_from_this_servers_start(org, clock, monkeypatch, up_for, said):
    """A portal cannot read while PhishAwareness is down, and right after an
    upgrade nothing is noted yet: the upkeep job's summary counts the hour from
    its own start too (the first summary comes a minute after it)."""
    _noted_at(org["tid"], clock[0] - timedelta(days=1))
    _job(monkeypatch, clock[0] - up_for, clock[0])
    assert bool(_mails(org["admin"])) is said


def test_the_jobs_start_counts_for_its_own_summary_only(org, clock, monkeypatch):
    """A summary outside the job afterwards - in the same thread - counts the
    hour as before."""
    _noted_at(org["tid"], clock[0] - timedelta(days=1))
    _job(monkeypatch, clock[0] - timedelta(minutes=1), clock[0])         # its first summary: too soon
    assert _mails(org["admin"]) == []
    assert upkeep.summarise(clock[0] + timedelta(minutes=30)) == 2
