"""Review DB-1 (5c, RF7): the sync must not hold SQLite's write lock while it
waits on PhishAwareness or the ticket webhook. It did: a remediation
assignment (a flush) took the lock, then the sync called PhishAwareness /
the webhook - and the sign-up worker's link write behind it gave up with
"database is locked" after 5 seconds, so the activation email was lost.

Each case runs on a SQLite FILE (one connection per session, as in
production): while the sync waits on the outbound call, a second connection
- the worker's - writes a link and must not be refused."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

import app.db as dbm
from app import models as m
from app import pa_client as pa
from app import remediation as rem
from app import ticket
from app.accounts import links
from app.tests.accounts import make_employee

pytestmark = pytest.mark.usefixtures("file_db")

ANN = "ann@acme.test"
NOW = datetime.now(timezone.utc)


def _other_writer():
    """The sign-up worker's write, on its own connection, giving up after 1 s."""
    other = create_engine(dbm.engine.url, future=True,
                          connect_args={"check_same_thread": False, "timeout": 1})
    try:
        with sessionmaker(bind=other, future=True)() as s:
            links.issue(s, "new.person@acme.test", m.LINK_ACTIVATION)
            s.commit()
        return "written"
    except OperationalError as exc:
        return f"refused: {exc.orig}"
    finally:
        other.dispose()


def _set(**values):
    db = dbm.SessionLocal()
    try:
        u = db.query(m.PortalUser).filter_by(email=ANN).one()
        for k, v in values.items():
            setattr(u, k, v)
        db.commit()
    finally:
        db.close()


def _sync():
    db = dbm.SessionLocal()
    try:
        return rem.sync_user(db, db.query(m.PortalUser).filter_by(email=ANN).one())
    finally:
        db.close()


def _while_waiting(real):
    """Wrap an outbound call: the other writer runs while the sync waits."""
    seen = []

    def call(*a, **k):
        seen.append(_other_writer())
        return real(*a, **k)
    return call, seen


@pytest.mark.parametrize("case", ["floor", "flag", "ticket", "clear_flag"])
def test_the_sync_holds_no_write_lock_during_an_outbound_call(client, fake_pa, monkeypatch,
                                                              case):
    make_employee(fake_pa, ANN)
    if case == "floor":          # onboarded, no floor in PhishAwareness yet
        _set(onboarded_at=NOW, status=m.STATUS_ACTIVE)
    if case in ("flag", "ticket"):   # High for 40 days: the in-person escalation is due
        _set(elevated_since=NOW - timedelta(days=40))
    if case == "ticket":
        fake_pa.emps[ANN]["needs_inperson_awareness"] = True   # PhishAwareness has the flag
        db = dbm.SessionLocal()
        try:
            db.merge(m.TicketConfig(id="singleton", enabled=True,
                                    webhook_url="https://tickets.example/hook"))
            db.commit()
        finally:
            db.close()
    if case in ("floor", "flag", "ticket"):
        # a fresh failure -> a remediation (a write): a click (engaged 0 -> 1), and Low -> High (N2920)
        fake_pa.set_state(ANN, 60, campaigns=1, engaged=1)
    if case == "clear_flag":     # came back while flagged, scored Low since; a policy to train on (a write)
        fake_pa.recompute()
        _set(status=m.STATUS_DEPARTED, inperson_escalated=True)
        db = dbm.SessionLocal()
        try:
            db.add(m.Policy(title="Clean desk", triggers_remediation=True))
            db.commit()
        finally:
            db.close()

    if case == "floor":
        call, seen = _while_waiting(pa.set_risk_floor)
        monkeypatch.setattr(pa, "set_risk_floor", call)
    elif case == "ticket":
        def post(*a, **k):
            seen.append(_other_writer())
            return SimpleNamespace(status_code=201, text="created")
        seen = []
        monkeypatch.setattr(ticket, "_post", post)
    else:
        call, seen = _while_waiting(pa.set_inperson_flag)
        monkeypatch.setattr(pa, "set_inperson_flag", call)

    res = _sync()
    assert seen == ["written"], seen
    expected = {"floor": "floor_pushed", "flag": "inperson_escalated",
                "ticket": "inperson_escalated", "clear_flag": "inperson_cleared"}[case]
    assert expected in res["actions"], res


def test_the_portal_waits_30_seconds_for_a_busy_database():
    """RF7: SQLite's default wait is 5 s; a sync's short writes must not make
    a sign-up's link write give up."""
    assert dbm._connect_args == {"check_same_thread": False, "timeout": 30}



def test_a_database_error_does_not_print_the_values(tmp_path):
    """Re-review RR4 (security LOW): a failed statement's traceback printed
    SQLAlchemy's [parameters: ...] - the full address, a token hash, a new
    password hash - past every masked log line. The portal's engine options
    hide them."""
    from sqlalchemy.exc import IntegrityError
    engine = create_engine(f"sqlite:///{tmp_path / 'p.db'}", **dbm.ENGINE_OPTIONS)
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql("CREATE TABLE t (email TEXT UNIQUE)")
            conn.exec_driver_sql("INSERT INTO t VALUES (?)", ("ann.archer@acme.test",))
        with pytest.raises(IntegrityError) as caught:
            with engine.begin() as conn:
                conn.exec_driver_sql("INSERT INTO t VALUES (?)", ("ann.archer@acme.test",))
        assert "ann.archer" not in str(caught.value)
        assert "hidden due to hide_parameters" in str(caught.value)
    finally:
        engine.dispose()
    assert dbm.ENGINE_OPTIONS["connect_args"] is dbm._connect_args



def test_the_app_engine_is_built_with_those_options(tmp_path):
    """The tests run on conftest's own engine - so look at the real one, made
    by a fresh import of app.db."""
    import os
    import subprocess
    import sys
    from pathlib import Path
    code = "import app.db as d; print(d.engine.hide_parameters, d.engine.dialect.name)"
    env = {**os.environ, "PORTAL_DATABASE_URL": f"sqlite:///{tmp_path / 'fresh.db'}"}
    out = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[2],
                         env=env, capture_output=True, text=True, timeout=60)
    assert out.stdout.split() == ["True", "sqlite"], out.stderr[-500:]
