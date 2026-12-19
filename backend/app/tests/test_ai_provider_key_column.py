"""Phase 9c, S1 (PLAN_PHASE9C_BUILD.md section 3; SR-12, TR-19): the install's Claude key is a secret column
of a row of its own, and nothing reads it by accident.

* One row for the whole install: its id is always "install" (models.AI_PROVIDER_ROW, as the setup code's row
  is "current"), so a second first save meets the primary key instead of making a second row.
* The key is stored encrypted (EncryptedSecret) and mapped deferred with raiseload: a row loaded for its
  status - the model, the caps, the last test - never decrypts the key, also after a rollback and after
  refresh(), so the status opens while the key cannot be read with this server's ENCRYPTION_KEY; and reading
  `row.api_key` on such a row RAISES instead of loading it - a status read, a serialiser or an audit diff
  cannot decrypt it unseen. Only a read that asks for the column gets it (the client factory's
  `select(AIProvider.api_key)`); the status asks only whether it is set (`type_coerce(api_key, String())`, as
  the Integration panel's secrets).
"""
import os

os.environ.setdefault("DATABASE_URL", "sqlite://")

import pytest  # noqa: E402
from cryptography.fernet import Fernet  # noqa: E402
from sqlalchemy import String, create_engine, select, text, type_coerce  # noqa: E402
from sqlalchemy.exc import IntegrityError, InvalidRequestError  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app import crypto  # noqa: E402
from app.db import models as m  # noqa: E402
from app.db.base import Base  # noqa: E402

KEY = "sk-ant-api03-" + "Ab1_-" * 18          # the API key's form (K4): 90 characters after the prefix


@pytest.fixture
def eng(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'ai.db').as_posix()}")
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


def _saved_under_another_key(eng) -> None:
    """The install's row as a save leaves it, its key encrypted under a key this server does not hold (a copy
    of another install's database, or ENCRYPTION_KEY changed since the save)."""
    with eng.begin() as c:
        c.execute(text("INSERT INTO ai_provider (id, model, api_key, per_run_cap, daily_draft_cap, "
                       "daily_cost_cap_cents, updated_at, updated_by, last_test_ok, last_test_ms, "
                       "last_test_model, "
                       "last_test_detail) VALUES ('install', 'claude-sonnet-5-5', :key, 7, 40, 250, "
                       "'2026-12-19 09:00:00', 'root@acme.test', 1, 812, 'claude-sonnet-5-5', 'ok')"),
                  {"key": Fernet(Fernet.generate_key()).encrypt(KEY.encode()).decode()})


def _status(row) -> tuple:
    return (row.provider, row.model, row.per_run_cap, row.daily_draft_cap, row.daily_cost_cap_cents,
            row.updated_by,
            row.last_test_ok, row.last_test_ms, row.last_test_model, row.last_test_detail)


STATUS = (m.AIProviderKind.anthropic, "claude-sonnet-5-5", 7, 40, 250, "root@acme.test", True, 812,
          "claude-sonnet-5-5", "ok")


def test_the_install_has_one_row_and_its_id_is_always_the_same(eng):
    with Session(eng) as s:
        s.add(m.AIProvider())
        s.commit()
        assert s.execute(select(m.AIProvider.id)).scalars().all() == ["install"] == [m.AI_PROVIDER_ROW]
    with Session(eng) as s:
        s.add(m.AIProvider(model="claude-sonnet-5-5"))           # a second first save, at the same moment
        with pytest.raises(IntegrityError):
            s.flush()


def test_a_new_row_starts_with_the_default_model_and_caps_and_no_key(eng):
    with Session(eng) as s:
        s.add(m.AIProvider())
        s.commit()
        row = s.get(m.AIProvider, "install")
        assert (row.provider, row.model, row.per_run_cap, row.daily_draft_cap, row.daily_cost_cap_cents) == (
            m.AIProviderKind.anthropic, "claude-opus-5-5", 10, 50, 500)
        assert row.updated_at is not None and row.key_set_at is None
        assert (row.call_slot_a_at, row.call_slot_b_at, row.last_test_at) == (None, None, None)
        assert s.execute(select(type_coerce(m.AIProvider.api_key, String()).is_(None))).scalar() is True


def test_the_status_reads_without_decrypting_the_key_also_after_a_rollback_and_a_refresh(eng):
    _saved_under_another_key(eng)
    with Session(eng) as s:
        row = s.get(m.AIProvider, "install")
        assert _status(row) == STATUS
        assert s.execute(select(type_coerce(m.AIProvider.api_key, String()).is_not(None))).scalar() is True
        s.rollback()                         # every attribute expired: the next read loads the row again
        assert _status(row) == STATUS
        s.refresh(row)
        assert _status(row) == STATUS
        s.expire(row)
        assert _status(row) == STATUS
        with pytest.raises(crypto.CryptoError):                 # the key itself cannot be read here
            s.execute(select(m.AIProvider.api_key)).scalar_one()


@pytest.mark.parametrize("readable", [True, False], ids=["under this server's key", "under another key"])
def test_reading_the_key_on_a_row_loaded_for_the_status_raises(eng, readable):
    """Not a decryption that fails: a read nobody asked for, refused whatever the key is stored under."""
    if readable:
        with Session(eng) as s:
            s.add(m.AIProvider(api_key=KEY))
            s.commit()
    else:
        _saved_under_another_key(eng)
    with Session(eng) as s:
        row = s.get(m.AIProvider, "install")
        with pytest.raises(InvalidRequestError, match="api_key"):
            row.api_key  # noqa: B018 - the read itself is the test
        s.rollback()
        with pytest.raises(InvalidRequestError, match="api_key"):
            row.api_key  # noqa: B018


def test_only_a_read_that_asks_for_the_column_gets_the_key_and_it_is_stored_encrypted(eng):
    with Session(eng) as s:
        s.add(m.AIProvider(api_key=KEY))
        s.commit()
    with Session(eng) as s:
        assert s.execute(select(m.AIProvider.api_key)).scalar_one() == KEY
    with eng.connect() as c:
        raw = c.execute(text("SELECT api_key FROM ai_provider")).scalar_one()
    assert crypto.looks_encrypted(raw) and KEY not in raw


def test_a_new_key_is_written_without_reading_the_old_one(eng):
    """The save (K4) replaces the key on a row loaded for its status - an assignment, never a read."""
    _saved_under_another_key(eng)
    with Session(eng) as s:
        row = s.get(m.AIProvider, "install")
        row.api_key = KEY
        s.commit()
    with Session(eng) as s:
        assert s.execute(select(m.AIProvider.api_key)).scalar_one() == KEY
