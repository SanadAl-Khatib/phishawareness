"""Phase 9c, F-c: an events batch and a recompute whose campaign, or person, is deleted just before they
store - the event counted as rejected, the scores left out, everything else stored; never a 500
(deleted_meanwhile_race_cases). test_postgres.py runs the cases on Postgres."""
from __future__ import annotations

import pytest

from app.tests import deleted_meanwhile_race_cases as cases


@pytest.mark.parametrize("case", cases.CASES, ids=lambda case: case.__name__)
def test_a_store_and_a_delete_at_once(fresh_db, case):
    case()
