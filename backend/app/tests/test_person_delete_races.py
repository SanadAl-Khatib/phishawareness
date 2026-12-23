"""Phase 9c, F-d: the roster's delete of a person as something of theirs is written - an event of any source,
their run sent or ended, their campaign deleted - in both orders: each answers its own answer, never a 500,
and nothing of the person is left (person_delete_race_cases). SQLite has one writer, so the two take turns
there; test_postgres.py runs the cases on Postgres, where the delete answered 500."""
from __future__ import annotations

import pytest

from app.tests import person_delete_race_cases as cases


@pytest.mark.parametrize("case", cases.CASES, ids=lambda case: case.__name__)
def test_a_persons_delete_and_another_write_of_theirs_at_once(fresh_db, case):
    case()
