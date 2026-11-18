"""The portal's own tables for trusted countries (Phase 7b, step 7 item 2;
design calls N188, N191, N198, N212, N214, N336, N352-N353).

* portal_devices.trusted_until - a device trusted until the end of the
  organisation's day after a right code from inside the trusted countries
  (N188): NULL = not trusted.
* portal_sign_in_allowances - "Allow until" for an employee (N191, N212): the
  backend's sign_in_allowances, for the portal - scope "listed" (the countries
  listed with it) or "any", until, who gave it and when, who removed it and
  when, and the Activity entry it was given on (SET NULL when that entry goes).
  An employee's account removed takes their allowances with it.
* The 90-day cleanup: an allowance goes 90 days after it ended - removed or
  run out (N198); an Activity entry an allowance is active on stays while it
  is - its Remove is there (N214, N336).
* The portal has no migrations: a new portal.db gets all of it from
  create_all; an existing one at its next start (the table by create_all, the
  column by db._patch_schema).
"""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import app.db as dbm
from app import models as m
from app import upkeep
from app.config import settings as cfg

T0 = datetime(2026, 11, 18, 9, 0, tzinfo=timezone.utc)
OLD = T0 - timedelta(days=91)
ACTIVE = "ix_portal_sign_in_allowances_active"
BY_ENTRY = "ix_portal_sign_in_allowances_event_id"
COLUMNS = {"id", "user_id", "scope", "countries", "until", "granted_by", "created_at", "removed_at",
           "removed_by", "event_id"}


def _employee(email="ann@acme.test") -> str:
    with dbm.SessionLocal() as db:
        user = m.PortalUser(email=email, full_name="Ann", password_hash="x")
        db.add(user)
        db.commit()
        return user.id


def _entry(user_id, at=T0) -> str:
    with dbm.SessionLocal() as db:
        row = m.PortalSignInEvent(user_id=user_id, kind="blocked_country", created_at=at, listed_at=at,
                                  ip_prefix="203.0.113.0/24", detail={"country": "US", "outside": ["US"]})
        db.add(row)
        db.commit()
        return row.id


def _allow(user_id, *, scope="listed", countries=("US",), until=T0 + timedelta(days=7), event_id=None,
           removed=None, created=T0) -> str:
    with dbm.SessionLocal() as db:
        row = m.PortalSignInAllowance(user_id=user_id, scope=scope,
                                      countries=list(countries) if scope == "listed" else None, until=until,
                                      granted_by="boss@acme.test", created_at=created, removed_at=removed,
                                      removed_by="boss2@acme.test" if removed else None, event_id=event_id)
        db.add(row)
        db.commit()
        return row.id


def _ids(model) -> set:
    with dbm.SessionLocal() as db:
        return {row.id for row in db.query(model)}


# --- the tables -------------------------------------------------------------------------------------
def test_the_allowances_table_is_made_with_the_portals():
    found = inspect(dbm.engine)
    assert {c["name"] for c in found.get_columns("portal_sign_in_allowances")} == COLUMNS
    keys = {(k["referred_table"], tuple(k["constrained_columns"]), k["options"].get("ondelete"))
            for k in found.get_foreign_keys("portal_sign_in_allowances")}
    assert keys == {("portal_users", ("user_id",), "CASCADE"),
                    ("portal_sign_in_events", ("event_id",), "SET NULL")}
    indexes = {i["name"]: i["column_names"] for i in found.get_indexes("portal_sign_in_allowances")}
    assert indexes[ACTIVE] == ["user_id", "until"] and indexes[BY_ENTRY] == ["event_id"]
    with dbm.engine.connect() as conn:
        [sql] = conn.exec_driver_sql("SELECT sql FROM sqlite_master WHERE name = ?", (ACTIVE,)).scalars()
    assert " ".join(sql.split()).endswith("(user_id, until) WHERE removed_at IS NULL")


def test_a_device_has_a_day_trust_none_at_first():
    columns = {c["name"]: c for c in inspect(dbm.engine).get_columns("portal_devices")}
    assert columns["trusted_until"]["nullable"] is True
    user_id = _employee()
    with dbm.SessionLocal() as db:
        db.add(m.PortalDevice(user_id=user_id, cookie_hash="a" * 64))
        db.commit()
        assert db.query(m.PortalDevice).one().trusted_until is None


def test_the_scope_is_listed_or_any():
    user_id = _employee()
    _allow(user_id)
    _allow(user_id, scope="any")
    with pytest.raises(IntegrityError):
        _allow(user_id, scope="every")
    assert (m.ALLOW_LISTED, m.ALLOW_ANY) == ("listed", "any")


def test_an_employee_removed_takes_their_allowances_and_an_entry_removed_leaves_its_allowance():
    ann, bob = _employee(), _employee("bob@acme.test")
    entry = _entry(ann)
    kept = _allow(ann, event_id=entry)
    _allow(bob)
    with dbm.SessionLocal() as db:
        db.delete(db.get(m.PortalSignInEvent, entry))
        db.commit()
        assert db.get(m.PortalSignInAllowance, kept).event_id is None           # SET NULL
        db.delete(db.get(m.PortalUser, bob))
        db.commit()
    assert _ids(m.PortalSignInAllowance) == {kept}                               # CASCADE


# --- the 90-day cleanup -----------------------------------------------------------------------------
def test_an_allowance_goes_90_days_after_it_ended():
    ann = _employee()
    _allow(ann, removed=OLD, created=OLD - timedelta(days=1), until=T0 + timedelta(days=1))
    _allow(ann, until=OLD, created=OLD - timedelta(days=7))
    removed_lately = _allow(ann, removed=T0 - timedelta(days=89), created=OLD)
    ran_out_lately = _allow(ann, until=T0 - timedelta(days=89), created=OLD)
    active = _allow(ann)
    done = upkeep.cleanup(T0)
    assert done["allowances"] == 2
    assert _ids(m.PortalSignInAllowance) == {removed_lately, ran_out_lately, active}


def test_an_entry_an_allowance_is_active_on_stays_while_it_is():
    ann = _employee()
    held, free = _entry(ann, at=OLD), _entry(ann, at=OLD)
    allowance = _allow(ann, event_id=held)
    _allow(ann)                                     # active, no entry: keeps no old entry (NULL in NOT IN)
    upkeep.cleanup(T0)
    assert _ids(m.PortalSignInEvent) == {held} and free
    with dbm.SessionLocal() as db:                  # removed: its entry goes at the next cleanup
        db.get(m.PortalSignInAllowance, allowance).removed_at = T0
        db.commit()
    upkeep.cleanup(T0 + timedelta(minutes=5))
    assert _ids(m.PortalSignInEvent) == set()


def test_an_entry_whose_allowance_ran_out_goes():
    ann = _employee()
    entry = _entry(ann, at=OLD)
    _allow(ann, event_id=entry, until=T0 + timedelta(days=1))
    upkeep.cleanup(T0)
    assert _ids(m.PortalSignInEvent) == {entry}
    upkeep.cleanup(T0 + timedelta(days=1))          # at `until` it has ended
    assert _ids(m.PortalSignInEvent) == set()


# --- an older portal.db -----------------------------------------------------------------------------
def test_an_existing_portal_database_gains_them_at_its_next_start(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'portal.db'}"
    db_engine = create_engine(url, future=True)
    monkeypatch.setattr(dbm, "engine", db_engine)
    monkeypatch.setattr(cfg, "DATABASE_URL", url)
    dbm.init_db()
    with Session(db_engine) as db:                              # an employee and a device of before
        user = m.PortalUser(email="ann@acme.test", full_name="Ann", password_hash="x")
        db.add(user)
        db.flush()
        db.add(m.PortalDevice(id="d1", user_id=user.id, cookie_hash="h" * 64))
        db.commit()
    with db_engine.begin() as conn:                             # as the 7a build made it
        conn.exec_driver_sql("DROP TABLE portal_sign_in_allowances")
        conn.exec_driver_sql("ALTER TABLE portal_devices DROP COLUMN trusted_until")
    dbm.init_db()
    dbm.init_db()                                               # a second start changes nothing
    found = inspect(db_engine)
    assert "trusted_until" in {c["name"] for c in found.get_columns("portal_devices")}
    assert {i["name"] for i in found.get_indexes("portal_sign_in_allowances")} == {ACTIVE, BY_ENTRY}
    with db_engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT id, trusted_until FROM portal_devices").all() == [("d1", None)]
