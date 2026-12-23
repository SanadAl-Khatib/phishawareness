"""What the 7a lists and N12 read, and the lock N12 takes (Phase 7a review DB2, DB5 -
FX10, FX11; design calls N64, N44, N59, N134).

* N12's throttle reads the organisation's alerts of the last day through
  ix_audit_log_tenant_action_created (tenant_id, action, created_at) - not the
  organisation's whole audit log, which is never cleaned (DB2).
* N12 takes the organisation's lock as every roster writer does
  (tenancy.lock_roster): Postgres FOR NO KEY UPDATE - the inserts of that
  organisation's rows that check their foreign key do not wait for it; SQLite a
  no-op UPDATE of `name`, never of the primary key (which would run the foreign
  key scans of every table that references tenants).
* The Security page's events list asks for the kinds it shows (kind IN ...),
  so ix_sign_in_events_user_kind limits it to them - an account under guessing
  has many wrong_password rows it never reads (DB5).
* The "To review" list's reviewed entries come through ix_sign_in_events_listed
  (created_at) WHERE listed_at IS NOT NULL - not every event of 90 days (DB5).
Each plan is SQLite's EXPLAIN QUERY PLAN of the statement the real request sent.
"""
from contextlib import contextmanager

from sqlalchemy import event
from sqlalchemy.orm import Query
from sqlalchemy.sql.selectable import GenerativeSelect

import app.db.base as base
from app.accounts import wrong_passwords
from app.api import routes_security
from app.db import models as m
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import make_user
from app.tests.test_portal_security_alerts import _alert, _org, roster  # noqa: F401 - its fixture
from app.tests.test_sign_in_watch import _browser, _sign_in

tid, clock = watch.tid, watch.clock      # their fixtures
K = m.SignInEventKind


@contextmanager
def _statements(*words):
    """The statements sent meanwhile that hold every one of `words`, with their parameters."""
    seen = []

    def note(conn, cursor, statement, parameters, context, many):
        if all(word in statement for word in words):
            seen.append((statement, parameters))
    event.listen(base.engine, "before_cursor_execute", note)
    try:
        yield seen
    finally:
        event.remove(base.engine, "before_cursor_execute", note)


def _plan(statement, parameters) -> str:
    with base.engine.connect() as conn:
        return " | ".join(row[-1] for row in conn.exec_driver_sql(f"EXPLAIN QUERY PLAN {statement}",
                                                                   parameters))


# --- N12 (DB2) --------------------------------------------------------------------------------------
def test_the_alert_throttle_reads_only_the_organisations_alerts_by_its_index(roster, clock):  # noqa: F811
    _org(roster)
    with _statements("FROM audit_log", "audit_log.action") as seen:
        assert _alert(roster).status_code == 200
    [(statement, parameters)] = seen
    # from both ends since N3784: an alert of a clock that was ahead holds nothing back
    assert "ix_audit_log_tenant_action_created (tenant_id=? AND action=? AND created_at>? AND created_at<?)" \
        in _plan(statement, parameters)


def test_the_alert_takes_the_organisations_lock_as_the_roster_writers_do(roster, clock, monkeypatch):  # noqa: F811
    """Since N2985 the alert locks the row by its id alone - a select of the id, not a query of the whole
    row: both kinds of lock request are watched, each with what it locks."""
    _org(roster)
    kinds = []

    def watched(real):
        def lock(self, **kw):
            kinds.append(({d.get("entity") for d in self.column_descriptions}, kw))
            return real(self, **kw)
        return lock
    monkeypatch.setattr(Query, "with_for_update", watched(Query.with_for_update))
    monkeypatch.setattr(GenerativeSelect, "with_for_update", watched(GenerativeSelect.with_for_update))
    with _statements("UPDATE tenants") as seen:
        assert _alert(roster).status_code == 200
    assert kinds == [({m.Tenant}, {"key_share": True})]          # Postgres: FOR NO KEY UPDATE
    [(statement, _)] = seen
    assert "SET name=" in statement and "SET id=" not in statement   # SQLite: no primary key in the SET


# --- the Security page's events (DB5) ----------------------------------------------------------------
def test_the_events_list_asks_for_the_kinds_it_shows_through_their_index(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    with _statements("FROM sign_in_events", "kind IN") as seen:
        assert browser.get("/api/v1/security").status_code == 200
    [(statement, parameters)] = seen
    assert "ix_sign_in_events_user_kind (user_id=? AND kind=?" in _plan(statement, parameters)


def test_the_events_list_shows_every_kind_but_the_wrong_passwords():
    """Its own list has those (Q5); every other kind - wasnt_me_mail_failed too
    (FX27) - is on the events list, as before (the `!=` it replaces)."""
    assert set(routes_security.EVENT_KINDS) == set(K) - {K.wrong_password}


def test_the_page_lists_the_events_and_the_wrong_passwords_apart(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    wrong_passwords.note(user["id"], m.SessionApp.console, family="Firefox on Windows",
                         network="192.0.2.0/24")
    assert wrong_passwords.write(clock[0]) == 1
    page = browser.get("/api/v1/security").json()
    assert "wrong_password" not in [e["kind"] for e in page["events"]]
    assert len(page["wrong_passwords"]) == 1


# --- the "To review" list (DB5) ---------------------------------------------------------------------
def test_the_reviewed_entries_come_through_the_listed_index(tid, clock):
    """The super administrator's list - every organisation's - newest first. (An
    organisation administrator's: SQLite, with no statistics, starts from the
    organisation's people - ix_users_tenant_id, then each one's events.)"""
    from app.tests.test_review_list import _admin_browser, _entries
    admin = make_user(None, "super_admin")
    browser = _admin_browser(admin, clock)
    with _statements("FROM sign_in_events", "reviewed_at IS NOT NULL") as seen:
        _entries(browser, "reviewed")
    [(statement, parameters)] = seen
    assert "ix_sign_in_events_listed" in _plan(statement, parameters)
