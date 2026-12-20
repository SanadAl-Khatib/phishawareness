"""Phase 9c, K3-K4 (PLAN_PHASE9C_BUILD.md 5.3 and section 12's first row; SR-11, SR-12): the install's Claude
key is never in an answer, an audit detail or a log line - nor anywhere else the AI provider's endpoints
write, but encrypted in its own column.

One walk through every endpoint of K3-K4 with every way a key can come in: saved, read back, kept by a blank,
replaced - by a key of the Console's user-linked form, `sk-ant-usr-` (K-h) -, refused (a wrong code, its admin
twin, a line break after it, a space in it, too short, under a published ENCRYPTION_KEY), then removed - a
wrong code first. Afterwards, nothing holds the key, what follows
its kind, its last 8 characters (its tail) or the first 8 after its kind: every answer's status line, headers
and body; every log record of every logger, at DEBUG (the app's own namespace heard too - its handler stops
it once the app has started); every value of every table of the database, the audit log included (the key's
own column holds only its Fernet token); every email in the dev outbox. And the walk did what it says: its
records are there.

Every key is a made-up value of the right form built in the test, never a real one.
"""
from __future__ import annotations

import json
import logging

from sqlalchemy import inspect, text

import app.db.base as base
from app.config import settings
from app.logging_config import LOGGER_NAME
from app.tests import ai_provider_cases as cases
from app.tests.ai_provider_cases import Console, audit, holds_any, made_up_key, stored_key

own_key, clock, install = cases.own_key, cases.clock, cases.install        # the shared fixtures


def _database_text() -> str:
    """Every value of every table, as text."""
    with base.engine.connect() as c:
        tables = inspect(c).get_table_names()
        return "\n".join(repr(row) for table in tables
                         for row in c.execute(text(f'SELECT * FROM "{table}"')).all())


def _outbox_text(outbox) -> str:
    if not outbox.exists():
        return ""
    return "\n".join(p.read_text(encoding="utf-8", errors="replace")
                     for p in outbox.rglob("*") if p.is_file())


def _answers_text(consoles) -> str:
    return "\n".join(f"{r.status_code} {dict(r.headers)} {r.text}" for console in consoles
                     for r in console.answers)


def _logged_text(caplog) -> str:
    lines = [f"{r.name} {r.levelname} {r.getMessage()} {r.exc_text or ''}" for r in caplog.records]
    return "\n".join([*lines, caplog.text])


def test_the_key_is_never_in_an_answer_a_log_line_or_a_stored_value(install, own_key, monkeypatch, caplog,
                                                                    dev_mail):
    monkeypatch.setattr(logging.getLogger(LOGGER_NAME), "propagate", True)
    caplog.set_level(logging.DEBUG)
    caplog.set_level(logging.DEBUG, logger=LOGGER_NAME)
    root, root2 = Console(install["root"]), Console(install["root2"])
    first, second = made_up_key(), made_up_key(120, kind="usr")         # the second of the user-linked form
    refused = [made_up_key(), made_up_key()]

    assert root.put(key=first, tenant_ids=[install["tid"]], code=root.code()).status_code == 200
    assert root.get().json()["key_set"] is True
    assert root.put(key="", model="claude-sonnet-5-5",
                    tenant_ids=[install["tid"]]).status_code == 200                    # kept by a blank
    assert root2.put(key=refused[0], model="claude-sonnet-5-5", code="000000").status_code == 403
    assert root2.put(key=refused[0].replace("-api03-", "-admin01-"), code=root2.code()).status_code == 422
    assert root2.put(key=refused[0] + "\n", code=root2.code()).status_code == 422
    assert root2.put(key=refused[1][:40] + " " + refused[1][40:], code=root2.code()).status_code == 422
    assert root2.put(key=refused[1][:60], code=root2.code()).status_code == 422         # too short
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", own_key)
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", settings._DEV_ENCRYPTION_KEY)
    assert root2.put(key=refused[1], code=root2.code()).status_code == 409             # a published key
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", own_key)
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", "")
    assert root2.put(key=second, model="claude-sonnet-5-5", tenant_ids=[install["tid"]],
                     code=root2.code()).status_code == 200                              # replaced
    assert stored_key() == second
    assert root.remove(code="111111").status_code == 403
    assert root.remove(code=root.code()).status_code == 200
    assert root.get().json()["key_set"] is False
    assert stored_key() is None

    one, two = install["root"]["email"], install["root2"]["email"]
    assert sorted((row[1], row[2]) for row in audit()
                  if row[2].startswith("ai_") or row[2] == "step_up_refused") == sorted([
        (one, "ai_organisations_changed"), (one, "ai_key_set"), (one, "ai_model_changed"),
        (two, "step_up_refused"), (two, "ai_key_set"), (one, "step_up_refused"), (one, "ai_key_removed")])
    assert len(root.answers) + len(root2.answers) == 13
    assert caplog.records                                     # the log was heard (each request's own lines)

    where = {"answers": _answers_text([root, root2]), "the log": _logged_text(caplog),
             "the database": _database_text(), "the outbox": _outbox_text(dev_mail)}
    for key in (first, second, *refused):
        assert {name: holds_any(blob, key) for name, blob in where.items()} == {name: [] for name in where}, \
            json.dumps({name: holds_any(blob, key) for name, blob in where.items()})


def test_while_it_is_set_the_database_holds_it_only_encrypted(install):
    root = Console(install["root"])
    key = made_up_key()
    assert root.put(key=key, code=root.code()).status_code == 200
    assert holds_any(_database_text(), key) == []
    assert stored_key() == key
