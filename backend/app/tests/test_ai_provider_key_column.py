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
* N3327 (K-h3 - the eighth adversarial check's kh2-2): the column's own type (models.AIKeySecret) decrypts
  only inside models.ai_key_read(), the one read client.key_for_call opens - any other load of it (an entity
  with undefer("*"), db.get with it, db.refresh(row, ["api_key"]), a Core select of the table, its Column,
  the metadata's table, a function of the column, an UPDATE returning it) raises models.AIKeyRefused before
  any plaintext exists, whatever the column holds; the writes (an INSERT, an assignment, the removal's
  UPDATE) and the status's "is it set" never decrypt and need no grant; the grant ends with its block and
  stays in its own thread; the database type is unchanged (TEXT; a migration writes it sa.Text()).
"""
import os

os.environ.setdefault("DATABASE_URL", "sqlite://")

import threading  # noqa: E402

import pytest  # noqa: E402
from cryptography.fernet import Fernet  # noqa: E402
from sqlalchemy import String, Text, create_engine, func, select, text, type_coerce, update  # noqa: E402
from sqlalchemy import inspect as sa_inspect  # noqa: E402
from sqlalchemy.exc import IntegrityError, InvalidRequestError  # noqa: E402
from sqlalchemy.orm import Session, undefer  # noqa: E402

from app import crypto  # noqa: E402
from app.db import models as m  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.types import render_migration_item  # noqa: E402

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
            m.AIProviderKind.anthropic, "claude-sonnet-5-5", 10, 50, 500)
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
        with pytest.raises(crypto.CryptoError), m.ai_key_read():  # the key itself cannot be read here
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
    with Session(eng) as s, m.ai_key_read():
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
    with Session(eng) as s, m.ai_key_read():
        assert s.execute(select(m.AIProvider.api_key)).scalar_one() == KEY


# --- N3327 (K-h3, D/c70_adv8_findings.md kh2-2): the key decrypts only inside its one read ---------------
def _saved(eng, stored: str) -> None:
    """The install's row with its key under this server's ENCRYPTION_KEY, under another, or none."""
    if stored == "another-key":
        _saved_under_another_key(eng)
        return
    with Session(eng) as s:
        s.add(m.AIProvider(api_key=KEY if stored == "this-servers-key" else None))
        s.commit()


def _decrypts(monkeypatch) -> list:
    """Every value crypto.decrypt is given from now on - the secret's type decrypts through it."""
    seen, real = [], crypto.decrypt

    def spy(value):
        seen.append(value)
        return real(value)
    monkeypatch.setattr(crypto, "decrypt", spy)
    return seen


def _refreshed(s):
    row = s.get(m.AIProvider, m.AI_PROVIDER_ROW)
    s.refresh(row, ["api_key"])
    return row                                            # held: the session keeps its rows weakly


# the check's three (each returned the decrypted key, and the scan saw none: the key named by a string, or
# not at all), the forms the scan reports and the ones it cannot see - every load of the column that is not
# its one read
LOADS = {
    "undefer-star": lambda s: s.scalars(select(m.AIProvider).options(undefer("*"))).one(),
    "get-undefer-star": lambda s: s.get(m.AIProvider, m.AI_PROVIDER_ROW, options=[undefer("*")]),
    "refresh-by-name": _refreshed,
    "populate-existing": lambda s: s.execute(select(m.AIProvider).options(undefer("*"))
                                             .execution_options(populate_existing=True)).scalar_one(),
    "undefer-the-column": lambda s: s.scalars(select(m.AIProvider)
                                              .options(undefer(m.AIProvider.api_key))).one(),
    "the-column": lambda s: s.execute(select(m.AIProvider.api_key)).scalar_one(),
    "by-a-query": lambda s: s.query(m.AIProvider.api_key).scalar(),
    "the-table": lambda s: s.execute(select(m.AIProvider.__table__)).one(),
    "the-tables-column": lambda s: s.execute(select(m.AIProvider.__table__.c.api_key)).scalar_one(),
    "the-metadatas-table": lambda s: s.execute(select(Base.metadata.tables["ai_provider"])).one(),
    "inspect": lambda s: s.execute(select(sa_inspect(m.AIProvider).columns["api_key"])).scalar_one(),
    "a-function-of-it": lambda s: s.execute(select(func.coalesce(m.AIProvider.api_key, ""))).scalar_one(),
    "update-returning-it": lambda s: s.execute(update(m.AIProvider).values(model="claude-sonnet-5-5")
                                               .returning(m.AIProvider.api_key)).scalar_one(),
}


@pytest.mark.parametrize("stored", ["this-servers-key", "another-key", "none"])
@pytest.mark.parametrize("load", sorted(LOADS))
def test_any_load_of_the_key_outside_its_one_read_raises_before_any_plaintext_exists(eng, monkeypatch, load,
                                                                                    stored):
    # D/c70_adv8_findings.md kh2-2: undefer("*"), db.get(..., options=[undefer("*")]) and
    # db.refresh(row, ["api_key"]) returned the plaintext key; refused whatever the column holds
    _saved(eng, stored)
    seen = _decrypts(monkeypatch)
    with Session(eng) as s, pytest.raises(m.AIKeyRefused):
        LOADS[load](s)
    assert seen == []                                     # refused before the secret's type decrypts


# what each form loaded, read back: the key itself
READ_BACK = {"the-column": lambda loaded, s: loaded,
             "undefer-star": lambda loaded, s: loaded.api_key,
             "the-table": lambda loaded, s: loaded._mapping["api_key"],
             "refresh-by-name": lambda loaded, s: loaded.api_key}


@pytest.mark.parametrize("load", sorted(READ_BACK))
def test_inside_its_one_read_the_key_decrypts(eng, load):
    # the grant is the column's, not one form's: client.key_for_call's select(AIProvider.api_key) is the one
    # the product opens it for (the scan keeps it there)
    _saved(eng, "this-servers-key")
    with Session(eng) as s, m.ai_key_read():
        assert READ_BACK[load](LOADS[load](s), s) == KEY


def test_the_keys_one_read_ends_with_its_block_and_stays_in_its_own_thread(eng):
    _saved(eng, "this-servers-key")
    read = select(m.AIProvider.api_key)
    with Session(eng) as s:
        with pytest.raises(ZeroDivisionError), m.ai_key_read():
            assert s.execute(read).scalar_one() == KEY
            raise ZeroDivisionError                        # a block that ends in an error closes it too
        with pytest.raises(m.AIKeyRefused):
            s.execute(read).scalar_one()
        with m.ai_key_read():
            with m.ai_key_read():
                assert s.execute(read).scalar_one() == KEY
            assert s.execute(read).scalar_one() == KEY      # an inner block gives the outer one back
        with pytest.raises(m.AIKeyRefused):
            s.execute(read).scalar_one()
    got = []

    def elsewhere():
        with Session(eng) as other:
            try:
                got.append(other.execute(read).scalar_one())
            except m.AIKeyRefused:
                got.append("refused")
    with m.ai_key_read():
        thread = threading.Thread(target=elsewhere)
        thread.start()
        thread.join()
    assert got == ["refused"]                    # a thread started inside it reads in a context of its own


def test_the_refusal_is_the_codes_fault_never_an_unreadable_key():
    # client.key_for_call turns a CryptoError into key_unreadable ("enter it again"): a refusal is a bug
    assert issubclass(m.AIKeyRefused, RuntimeError) and not issubclass(m.AIKeyRefused, crypto.CryptoError)


def test_the_columns_type_is_the_keys_own_secret_and_the_database_type_is_unchanged(eng):
    column_type = m.AIProvider.__table__.c.api_key.type
    assert isinstance(column_type, m.AIKeySecret) and isinstance(column_type, crypto.EncryptedSecret)
    assert isinstance(column_type.impl, Text)
    assert render_migration_item("type", column_type, None) == "sa.Text()"     # what a migration writes
    with eng.connect() as c:                               # re-keyed with the other secrets (crypto.py)
        assert ("ai_provider", ["api_key"]) in list(crypto._secret_columns(c))
    for table in Base.metadata.sorted_tables:              # the key's column alone has the guarded type
        for column in table.columns:
            assert isinstance(column.type, m.AIKeySecret) == (column is m.AIProvider.__table__.c.api_key)


def test_the_key_is_written_replaced_and_removed_outside_its_one_read(eng):
    # the save (K4: a first INSERT, an assignment), the removal (an UPDATE by the row's id) and the status's
    # "is it set" never decrypt it - they need no grant
    with Session(eng) as s:
        s.add(m.AIProvider(api_key=KEY))
        s.commit()
        s.execute(update(m.AIProvider).where(m.AIProvider.id == m.AI_PROVIDER_ROW).values(api_key=None))
        s.commit()
        assert s.execute(select(type_coerce(m.AIProvider.api_key, String()).is_(None))).scalar() is True
        row = s.get(m.AIProvider, m.AI_PROVIDER_ROW)
        row.api_key = KEY
        s.commit()
        assert s.execute(select(type_coerce(m.AIProvider.api_key, String()).is_not(None))).scalar() is True
    with Session(eng) as s, m.ai_key_read():
        assert s.execute(select(m.AIProvider.api_key)).scalar_one() == KEY
