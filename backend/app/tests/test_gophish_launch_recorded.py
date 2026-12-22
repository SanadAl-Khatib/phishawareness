"""Phase 9c, H-b (design call N3694): what GoPhish launched stays on record - a person deleted, or a sync, at
the moment a launch from the console records its campaign and its recipients (launch_race_cases;
test_postgres.py runs the cases on Postgres)."""
from __future__ import annotations

import pytest

from app.tests import launch_race_cases as cases


@pytest.mark.parametrize("case", cases.CASES, ids=lambda case: case.__name__)
def test_a_launch_and_another_write_at_once(fresh_db, case):
    case()
