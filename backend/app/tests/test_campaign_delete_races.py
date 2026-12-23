"""Phase 9c, D-b: Manage's delete of a campaign as its run is sent, halted or completed, or as an event of it
is stored - 200 or the run's 404, never a 500, and nothing of the campaign left
(campaign_delete_race_cases). SQLite has one writer, so the two take turns there; test_postgres.py runs the
cases on Postgres, where the delete could deadlock with each of them."""
from __future__ import annotations

import pytest

from app.tests import campaign_delete_race_cases as cases


@pytest.mark.parametrize("case", cases.CASES, ids=lambda case: case.__name__)
def test_a_delete_and_another_write_of_the_campaign_at_once(fresh_db, case):
    case()
