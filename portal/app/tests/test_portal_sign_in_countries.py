"""The portal's copy of the organisation's trusted countries (Phase 7b, step 7
item 1; design calls N194, N209, N340, N349-N351).

The setting is PhishAwareness's (the console's Manage, then Settings). The
portal's upkeep job reads it at every run - GET .../portal/sign-in-countries
with the service token - and keeps the answer in its settings row, so it
survives a restart and an outage of PhishAwareness: a change made in the
console reaches the portal within one run. Never read yet, or a
PhishAwareness that answers 404 (older than the setting): Off - logged at
once, then about once a day. One function, trusted_countries.effective,
answers "the setting that applies now" for the portal's checks: Off also
when this install's switch PORTAL_SIGN_IN_COUNTRIES is off (N196), and the
tick (the lookup service) only when this portal has a lookup service of its
own too (N209). Only httpx (the outermost I/O) is faked.
"""
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import create_engine, inspect, text

import app.db as dbm
from app import models as m
from app import pa_client as pa
from app import upkeep
from app.config import settings as cfg
from app.tests.conftest import set_setting
from app.tests.test_employee_alert_outbox import _Answer, _PhishAwareness

URL = "https://pa.example/api/v1/tenants/T1/portal/sign-in-countries"
T0 = datetime(2026, 11, 18, 9, 0, tzinfo=timezone.utc)
BLOCK = {"mode": "block", "countries": ["FR", "DE"], "time_zone": "Europe/Paris", "second_source": False}
ALERT = {"mode": "alert", "countries": ["JO"], "time_zone": "Asia/Amman", "second_source": True}
OFF = {"mode": "off", "countries": [], "time_zone": None, "second_source": False}
REAL = vars(pa).get("sign_in_countries")         # captured before the conftest's stub replaces it


@pytest.fixture(autouse=True)
def _fresh_job_state():
    upkeep.clear()
    yield
    upkeep.clear()


@pytest.fixture
def backend(monkeypatch):
    """PhishAwareness as httpx sees it - the real pa_client call (not the conftest's Off)."""
    fake = _PhishAwareness()
    fake.answer = _Answer(200, dict(BLOCK))
    monkeypatch.setattr(httpx, "request", fake)
    if REAL is not None:
        monkeypatch.setattr(pa, "sign_in_countries", REAL)
    set_setting(pa_base_url="https://pa.example", pa_service_token="svc-token", pa_tenant_id="T1")
    return fake


def _countries():
    from app.accounts import trusted_countries
    return trusted_countries


def _effective():
    with dbm.SessionLocal() as db:                     # a session of its own: the row, not memory
        return _countries().effective(db)


def _stored():
    with dbm.SessionLocal() as db:
        return _countries().stored(db)


def _as(answer) -> tuple:
    return answer["mode"], tuple(answer["countries"]), answer["time_zone"], answer["second_source"]


def _said(setting) -> tuple:
    return setting.mode, setting.countries, setting.time_zone, setting.second_source


def _lines(caplog, words) -> list[str]:
    return [r.getMessage() for r in caplog.records if words in r.getMessage()]


def _run(minutes=0, job=None):
    (job or upkeep.Job(started=T0)).run_once(T0 + timedelta(minutes=minutes))


# --- read at every run, kept in the settings row ------------------------------------------------------
def test_a_run_reads_the_setting_and_keeps_it(backend):
    _run()
    assert [(c["method"], c["url"], c["token"]) for c in backend.calls] == [("GET", URL, "svc-token")]
    assert _said(_effective()) == _as(BLOCK) and _said(_stored()) == _as(BLOCK)
    with dbm.SessionLocal() as db:                     # in the row: it survives a restart
        row = db.get(m.Setting, "singleton")
        assert row.sign_in_countries == BLOCK and row.sign_in_countries_at == T0


def test_a_change_in_the_console_reaches_the_portal_at_the_next_run(backend):
    job = upkeep.Job(started=T0)
    _run(0, job)
    assert _effective().mode == "block"
    backend.answer = _Answer(200, dict(ALERT, second_source=False))
    _run(5, job)
    assert _said(_effective()) == ("alert", ("JO",), "Asia/Amman", False)
    backend.answer = _Answer(200, dict(OFF, countries=["JO"], time_zone="Asia/Amman"))   # off, its list kept
    _run(10, job)
    assert _effective() == _countries().OFF and _stored().mode == "off"
    # one read a run (the job's daily summary - step 10 - may ask PhishAwareness something else too)
    assert [call["url"] for call in backend.calls].count(URL) == 3


def test_never_read_is_off():
    assert _effective() == _countries().OFF and _stored() == _countries().OFF
    assert _countries().OFF.mode == "off" and not _countries().OFF.on


# --- PhishAwareness away: the copy stays ----------------------------------------------------------------
@pytest.mark.parametrize("trouble", [httpx.ConnectError("no answer"), _Answer(500, {"detail": "boom"}),
                                     _Answer(401, {"detail": "Invalid portal token"}),
                                     _Answer(200, None)])
def test_while_phishawareness_cannot_say_the_copy_read_last_stays(backend, caplog, trouble):
    _run(0)
    backend.answer = trouble
    _run(5)
    assert _said(_effective()) == _as(BLOCK)
    [line] = _lines(caplog, "sign-in countries")
    assert "could not be asked" in line and "the setting read last stays" in line


def test_it_is_said_once_then_about_once_a_day_and_news_again_once_it_worked(backend, caplog):
    _run(0)
    backend.answer = httpx.ConnectError("no answer")
    for minutes in (5, 10, 60 * 24 - 5):
        _run(minutes)
    assert len(_lines(caplog, "could not be asked")) == 1
    _run(60 * 24 + 5)                                                    # a day after that line: the next
    assert _lines(caplog, "could not be asked")[1].endswith(
        " - 2 more such failures since the last such line")
    backend.answer = _Answer(200, dict(BLOCK))                           # it works again ...
    _run(60 * 24 + 10)
    backend.answer = httpx.ConnectError("no answer again")               # ... its next failure: news at once
    _run(60 * 24 + 15)
    assert len(_lines(caplog, "could not be asked")) == 3


def _row():
    with dbm.SessionLocal() as db:
        row = db.get(m.Setting, "singleton")
        return row.sign_in_countries_at, row.sign_in_countries_gone_at


@pytest.mark.parametrize("detail", ["Not Found", "tenant not found"])
def test_phishawarenesss_own_404_is_off_once_it_has_lasted_a_day(backend, caplog, detail):
    """S5 (N426): a 404 in PhishAwareness's own words - one older than the setting (FastAPI's "Not Found"),
    or no such organisation - keeps the copy for a day (before: Off at once), then Off; when it was read
    stays the last good read's; a read that works ends it."""
    _run(0)
    backend.answer = _Answer(404, {"detail": detail})
    _run(5)
    assert _said(_effective()) == _as(BLOCK)                              # the copy read last stays
    _run(60 * 24 + 4)
    assert _effective().mode == "block" and _row() == (T0, T0 + timedelta(minutes=5))
    [line] = _lines(caplog, "sign-in countries")
    assert line == ("sign-in countries: PhishAwareness has no such setting for this portal's organisation "
                    "(HTTP 404 - it may be older than this portal) - the setting read last stays until that "
                    "has lasted a day")
    _run(60 * 24 + 5)                                                    # a day since the first 404: Off
    assert _effective() == _countries().OFF and _stored() == _countries().OFF
    assert _lines(caplog, "sign-in countries")[1:] == [
        "sign-in countries: PhishAwareness has had no such setting for this portal's organisation since "
        "2026-11-18 09:05 UTC (HTTP 404 - it may be older than this portal) - Off: no sign-in is checked by "
        "country"]
    assert _row() == (T0, T0 + timedelta(minutes=5))
    backend.answer = _Answer(200, dict(BLOCK))                           # updated: read again at the next run
    _run(60 * 24 + 10)
    assert _effective().mode == "block" and _row() == (T0 + timedelta(days=1, minutes=10), None)


class _Page(_Answer):
    """A proxy's own page: not JSON."""

    def json(self):
        raise ValueError("not JSON")


@pytest.mark.parametrize("answer", [_Page(404, "<html>Not Found</html>"),
                                    _Answer(404, {"detail": "no route"}),
                                    _Answer(404, {"error": "Not Found"}), _Answer(404, ["Not Found"])])
def test_a_404_in_other_words_keeps_the_copy_as_any_failure(backend, caplog, answer):
    """S5 (N426): a proxy's 404 (an allow-list of paths, a deploy) is no answer of PhishAwareness's - the copy
    read last stays, for good, and the card is not told of a gone setting."""
    _run(0)
    backend.answer = answer
    for minutes in (5, 60 * 24 * 2):
        _run(minutes)
    assert _said(_effective()) == _as(BLOCK) and _row() == (T0, None)
    lines = _lines(caplog, "sign-in countries")
    assert len(lines) == 2 and all("could not be asked" in line and "the setting read last stays" in line
                                   for line in lines)


def test_without_a_service_token_nothing_is_asked_and_never_read_is_off(backend, caplog):
    set_setting(pa_service_token=None)
    _run(0)
    _run(5)
    assert backend.calls == [] and _effective() == _countries().OFF
    [line] = _lines(caplog, "sign-in countries")
    assert "no service token" in line and "Off" in line


def test_without_a_service_token_a_copy_read_before_stays(backend, caplog):
    _run(0)
    set_setting(pa_service_token=None)
    _run(5)
    assert len(backend.calls) == 1 and _effective().mode == "block"
    [line] = _lines(caplog, "sign-in countries")
    assert "the setting read last stays" in line


THIRTY_ONE = [f"A{c}" for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"] + ["BA", "BB", "BC", "BD", "BE"]


@pytest.mark.parametrize("answer", [
    ["block"], {"mode": "maybe", "countries": ["FR"]}, dict(BLOCK, mode="maybe"), dict(BLOCK, mode=None),
    dict(BLOCK, countries="FR"), dict(BLOCK, countries=["fr"]), dict(BLOCK, countries=["FRA"]),
    dict(BLOCK, countries=[7]), dict(BLOCK, countries=[]), dict(ALERT, countries=[]),
    dict(BLOCK, countries=THIRTY_ONE),
    dict(BLOCK, time_zone=5), dict(BLOCK, time_zone=""), dict(BLOCK, time_zone="x" * 65),
    dict(BLOCK, second_source="yes"), {k: v for k, v in BLOCK.items() if k != "second_source"},
    {k: v for k, v in BLOCK.items() if k != "mode"}, {k: v for k, v in BLOCK.items() if k != "countries"},
])
def test_an_answer_that_is_not_the_setting_is_not_taken(backend, caplog, answer):
    backend.answer = _Answer(200, dict(ALERT))
    _run(0)
    backend.answer = _Answer(200, answer)
    _run(5)
    assert _said(_stored()) == _as(ALERT)
    [line] = _lines(caplog, "sign-in countries")
    assert "unusable answer" in line


def test_thirty_countries_and_no_time_zone_are_taken(backend):
    codes = [f"A{c}" for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"] + ["BA", "BB", "BC", "BD"]
    backend.answer = _Answer(200, dict(BLOCK, countries=codes, time_zone=None))
    _run(0)
    assert _stored().countries == tuple(codes) and _stored().time_zone is None


def test_no_database_connection_is_held_while_phishawareness_is_asked(file_db, backend):
    """On a database FILE (one connection per session, as in production)."""
    def meanwhile():
        assert file_db.pool.checkedout() == 0                           # nothing held
        with file_db.connect() as other:                                # and a writer is not kept waiting
            other.execute(text("PRAGMA busy_timeout = 0"))
            other.execute(text("UPDATE settings SET updated_at = updated_at"))
            other.commit()
    backend.during = meanwhile
    _run(0)
    assert _effective().mode == "block"


# --- the setting that applies now -------------------------------------------------------------------
def test_this_installs_switch_off_is_off_whatever_the_copy_says(backend, monkeypatch):
    _run(0)
    monkeypatch.setattr(cfg, "SIGN_IN_COUNTRIES", "off")
    assert _effective() == _countries().OFF and _stored().mode == "block"


def test_the_tick_counts_only_where_this_portal_has_a_lookup_service_too(backend, monkeypatch):
    backend.answer = _Answer(200, dict(ALERT))
    _run(0)
    assert _stored().second_source is True
    monkeypatch.setattr(cfg, "COUNTRY_LOOKUP", "")
    assert _said(_effective()) == ("alert", ("JO",), "Asia/Amman", False)        # the files alone (N209)
    monkeypatch.setattr(cfg, "COUNTRY_LOOKUP", "ipinfo")
    monkeypatch.setattr(cfg, "COUNTRY_LOOKUP_KEY", "a-key")
    assert _said(_effective()) == _as(ALERT)


# --- an older portal.db ------------------------------------------------------------------------------
def _columns(engine) -> set:
    return {c["name"] for c in inspect(engine).get_columns("settings")}


def test_an_existing_portal_database_gains_the_columns_at_its_next_start(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'portal.db'}"
    db_engine = create_engine(url, future=True)
    monkeypatch.setattr(dbm, "engine", db_engine)
    monkeypatch.setattr(cfg, "DATABASE_URL", url)
    dbm.init_db()
    assert {"sign_in_countries", "sign_in_countries_at"} <= _columns(db_engine)      # new: create_all
    with db_engine.begin() as conn:                             # as the 7a build made it
        conn.exec_driver_sql("ALTER TABLE settings DROP COLUMN sign_in_countries")
        conn.exec_driver_sql("ALTER TABLE settings DROP COLUMN sign_in_countries_at")
        conn.exec_driver_sql("INSERT INTO settings (id, pa_tenant_id, updated_at) VALUES ('singleton', 'T9', "
                             "'2026-11-01 00:00:00')")
    dbm._patch_schema()
    dbm._patch_schema()                                         # a second start changes nothing
    assert {"sign_in_countries", "sign_in_countries_at"} <= _columns(db_engine)
    with db_engine.connect() as conn:
        rows = conn.exec_driver_sql("SELECT pa_tenant_id, sign_in_countries FROM settings").all()
    assert rows == [("T9", None)]


def test_a_portal_database_of_the_7b_build_gains_the_404s_column(tmp_path, monkeypatch):
    """S5 (N426): since when PhishAwareness has answered its own 404 is kept in the row (a restart, another
    process) - a settings table made before FX5 gains the column at the next start."""
    url = f"sqlite:///{tmp_path / 'portal.db'}"
    db_engine = create_engine(url, future=True)
    monkeypatch.setattr(dbm, "engine", db_engine)
    monkeypatch.setattr(cfg, "DATABASE_URL", url)
    dbm.init_db()
    assert "sign_in_countries_gone_at" in _columns(db_engine)                      # new: create_all
    with db_engine.begin() as conn:                             # as the 7b build made it
        conn.exec_driver_sql("ALTER TABLE settings DROP COLUMN sign_in_countries_gone_at")
    dbm._patch_schema()
    dbm._patch_schema()                                         # a second start changes nothing
    assert "sign_in_countries_gone_at" in _columns(db_engine)


def test_a_copy_that_is_not_a_setting_is_off():
    """Every answer is checked before it is kept; a row changed by hand is Off, not a guess."""
    set_setting(sign_in_countries={"mode": "maybe", "countries": ["FR"]})
    assert _stored() == _countries().OFF and _effective() == _countries().OFF
    set_setting(sign_in_countries=["block"])
    assert _stored() == _countries().OFF
