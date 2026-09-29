"""users: one account per email address, whatever its case

Phase 5b-1 review DB-M4. Since 5b-1 every account route lower-cases the
address and compares case-insensitively, but the only rule in the database
was UNIQUE(email) - exact. Before 5b-1 an address was stored as typed and
compared exactly, so an old database may hold "Bob@x" and "bob@x": sign-in
then finds one of them and never the other, "Forgot password?" picks either,
and two requests inviting one address at once could both succeed.

upgrade(): if such accounts exist it STOPS and names them (nothing is
changed - keep one of each and start again); otherwise a unique index on
lower(email), which also serves every sign-in and "Forgot password?" lookup.
downgrade(): drops the index.

FOR EVERY LATER MIGRATION THAT TOUCHES users: on SQLite a batch migration
rebuilds the table (any alter_column does) and drops this expression index
SILENTLY - SQLite cannot reflect it, so `alembic check` cannot see it gone.
Re-create it at the end of that migration (op.create_index(INDEX, "users",
[sa.text("lower(email)")], unique=True)); test_accounts_schema's
test_one_account_per_address_holds_at_head fails otherwise.

Revision ID: d6e7f8a9b0c1
Revises: c5d6e7f8a9b0
Create Date: 2026-09-28
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'd6e7f8a9b0c1'
down_revision: Union[str, Sequence[str], None] = 'c5d6e7f8a9b0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INDEX = "uq_users_email_lower"


def _fail_fast() -> str | None:
    # CREATE INDEX locks the users table: on Postgres, give up after 5 s
    # instead of queueing every sign-in behind a long transaction (rerun the
    # upgrade); returns the limit in force before, for _restore
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return None
    before = bind.exec_driver_sql("SHOW lock_timeout").scalar()
    op.execute("SET LOCAL lock_timeout = '5s'")
    return before


def _restore(before: str | None) -> None:
    # later migrations in the same transaction keep their own limit
    if before is not None:
        op.get_bind().execute(sa.text("SELECT set_config('lock_timeout', :v, true)"),
                              {"v": before})


def upgrade() -> None:
    before = _fail_fast()
    clashes = op.get_bind().execute(sa.text(
        "SELECT lower(email) FROM users GROUP BY lower(email) HAVING count(*) > 1 "
        "ORDER BY lower(email)")).scalars().all()
    if clashes:
        raise RuntimeError(
            "accounts whose email addresses differ only in upper/lower case: "
            + ", ".join(clashes) + " - sign-in can reach only one of each. Keep one account "
            "per address (remove or rename the others in the users table), then start "
            "again. Nothing was changed.")
    op.create_index(INDEX, "users", [sa.text("lower(email)")], unique=True)
    _restore(before)


def downgrade() -> None:
    before = _fail_fast()
    op.drop_index(INDEX, table_name="users")
    _restore(before)
