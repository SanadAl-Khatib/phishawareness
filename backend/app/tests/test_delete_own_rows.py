"""Phase 9c, I-b (py-1; N3725, N3726): Manage's delete of a person and of a campaign takes its own
organisation's rows and no other's (delete_own_rows_cases; test_postgres.py runs the cases on Postgres)."""
from __future__ import annotations

import pytest

from app.tests import delete_own_rows_cases as cases


@pytest.mark.parametrize("case", cases.CASES, ids=lambda case: case.__name__)
def test_a_delete_takes_its_own_organisations_rows_alone(fresh_db, case):
    case()


@pytest.mark.parametrize("case, table", cases.NAMED, ids=cases.IDS)
def test_a_delete_never_takes_another_organisations_row(fresh_db, case, table):
    case(table)
