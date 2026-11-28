""""Allow until" and the 90-day cleanup at the same moment, on SQLite (FX30, the
database review's DQ1): of the giver and the cleanup, the one that holds the entry
first goes through - the entry stays with its allowance, or the giver hears 404 and
nothing is kept; never an active allowance on no entry, never a 500. test_postgres.py
runs the same cases on Postgres (allow_until_cleanup_cases), and one only Postgres needs."""
import pytest

from app.tests import allow_until_cleanup_cases as cases


@pytest.mark.usefixtures("fresh_db", "dev_mail")      # a database FILE: a second connection sees it
@pytest.mark.parametrize("case", cases.CASES, ids=lambda case: case.__name__)
def test_allow_until_and_the_cleanup_at_once(case):
    case()
