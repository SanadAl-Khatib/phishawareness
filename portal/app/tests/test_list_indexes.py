"""What the portal's 7a lists read (Phase 7a review DB5 - FX11; design calls N44, N59, N134 -
the backend's test_list_indexes.py, for the portal).

* An employee's Security page asks for the event kinds it shows (kind IN ...), so
  ix_portal_sign_in_events_user_kind limits it to them - an account under guessing
  has many wrong_password rows it never reads.
* The Activity list's reviewed entries come through ix_portal_sign_in_events_listed
  (created_at) WHERE listed_at IS NOT NULL - not every event of 90 days.
* The portal has no migrations: a new portal.db gets that index from create_all; an
  existing one from db._patch_schema (CREATE INDEX IF NOT EXISTS) at its next start.
Each plan is SQLite's EXPLAIN QUERY PLAN of the statement the real request sent.
"""
from contextlib import contextmanager

from sqlalchemy import create_engine, event, inspect

import app.db as dbm
from app.accounts import sign_in_watch
from app.config import settings as cfg
from app.tests import test_admin_activity_review as review
from app.tests import test_employee_sign_in_watch as w

mail_env, clock, ann = w.mail_env, w.clock, w.ann      # that module's fixtures
LISTED = "ix_portal_sign_in_events_listed"


@contextmanager
def _statements(*words):
    """The statements sent meanwhile that hold every one of `words`, with their parameters."""
    seen = []

    def note(conn, cursor, statement, parameters, context, many):
        if all(word in statement for word in words):
            seen.append((statement, parameters))
    event.listen(dbm.engine, "before_cursor_execute", note)
    try:
        yield seen
    finally:
        event.remove(dbm.engine, "before_cursor_execute", note)


def _plan(statement, parameters) -> str:
    with dbm.engine.connect() as conn:
        return " | ".join(row[-1] for row in conn.exec_driver_sql(f"EXPLAIN QUERY PLAN {statement}",
                                                                   parameters))


def test_the_events_list_asks_for_the_kinds_it_shows_through_their_index(ann):
    browser = w._browser()
    w._sign_in(browser)
    with _statements("FROM portal_sign_in_events", "kind IN") as seen:
        assert browser.get("/api/portal/security").status_code == 200
    [(statement, parameters)] = seen
    assert "ix_portal_sign_in_events_user_kind (user_id=? AND kind=?" in _plan(statement, parameters)


def test_the_events_list_shows_every_kind_but_the_wrong_passwords():
    """Its own list has those (Q5); every other kind the watch writes - the
    `*_KIND` names - is on the events list, as before (the `!=` it replaces)."""
    kinds = {value for name, value in vars(sign_in_watch).items() if name.endswith("_KIND")}
    assert "wasnt_me_mail_failed" in kinds and "heavy_guessing" in kinds
    assert set(sign_in_watch.EVENT_KINDS) == kinds - {sign_in_watch.WRONG_PASSWORD_KIND}


def test_the_reviewed_entries_come_through_the_listed_index(fake_pa, ann):
    review._event(ann, "copied_device", reviewed=True)
    browser = review._admin(fake_pa)
    with _statements("FROM portal_sign_in_events", "reviewed_at IS NOT NULL") as seen:
        assert browser.get(review.REVIEW, params={"state": "reviewed"}).status_code == 200
    [(statement, parameters)] = seen
    assert LISTED in _plan(statement, parameters)


def _event_indexes(engine) -> set:
    return {i["name"] for i in inspect(engine).get_indexes("portal_sign_in_events")}


def test_an_existing_portal_database_gains_the_listed_index_at_its_next_start(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'portal.db'}"
    db_engine = create_engine(url, future=True)
    monkeypatch.setattr(dbm, "engine", db_engine)
    monkeypatch.setattr(cfg, "DATABASE_URL", url)
    dbm.init_db()
    assert _listed_sql(db_engine).endswith("(created_at) WHERE listed_at IS NOT NULL")   # new: create_all
    with db_engine.begin() as conn:                             # as the 7a build made it
        conn.exec_driver_sql(f"DROP INDEX {LISTED}")
    dbm._patch_schema()
    dbm._patch_schema()                                         # a second start changes nothing
    assert _listed_sql(db_engine).endswith("(created_at) WHERE listed_at IS NOT NULL")


def _listed_sql(engine) -> str:
    with engine.connect() as conn:
        [sql] = conn.exec_driver_sql("SELECT sql FROM sqlite_master WHERE name = ?", (LISTED,)).scalars()
    return " ".join(sql.split())
