"""A directory sync writes its people together, so that it holds the organisation's lock - on SQLite the whole
database's write lock - for a short time (out-3 of the check of the fixes; design call N3865). It wrote each
person on their own: 4 seconds for 5,000 people and 15 for 20,000, and a sign-in gives up after 5."""
from __future__ import annotations

import pytest
from sqlalchemy import event

pytest.register_assert_rewrite("app.tests.directory_order_cases")

import app.db.base as base  # noqa: E402
from app.tests import directory_order_cases as cases  # noqa: E402
from app.tests.directory_order_cases import person, roster, sync  # noqa: E402


@pytest.fixture(autouse=True)
def _own_database(fresh_db):
    pass


@pytest.mark.parametrize("case", cases.CASES, ids=lambda case: case.__name__)
def test_the_order_of_the_directorys_list(case):
    case()


def _written(call) -> int:
    """How many statements wrote to the roster's people."""
    seen = []

    def told(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith(("INSERT INTO employees", "UPDATE employees")):
            seen.append(statement)
    event.listen(base.engine, "before_cursor_execute", told)
    try:
        call()
    finally:
        event.remove(base.engine, "before_cursor_execute", told)
    return len(seen)


def test_300_people_are_written_together():
    """New ones; the same with another title; and people of a file who get their directory id."""
    tid = cases.organisation()
    people = [person(str(n), f"p{n}@x.test") for n in range(300)]
    assert _written(lambda: sync(tid, *people)) <= 2
    assert _written(lambda: sync(tid, *({**p, "job_title": "Lead"} for p in people))) <= 2
    of_a_file = cases.organisation()
    sync(of_a_file, *({**p, "directory_id": None} for p in people))
    assert set(roster(of_a_file)) == {None}
    assert _written(lambda: sync(of_a_file, *people)) <= 2
    assert len(roster(of_a_file)) == 300


def test_a_rename_alone_is_written_at_its_turn():
    tid = cases.organisation()
    people = [person(str(n), f"p{n}@x.test") for n in range(100)]
    sync(tid, *people)
    people[40]["email"], people[70]["email"] = "new40@x.test", "new70@x.test"
    assert _written(lambda: sync(tid, *people)) == 2
