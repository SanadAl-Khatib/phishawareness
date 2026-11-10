"""The upkeep's claims on two real connections, on SQLite (review DB6 / PY4,
FX12): of two processes claiming the same delayed emails or summary entries at
once, the second waits for the first and then finds nothing left; and every
claim takes its rows in the order of their ids. test_postgres.py runs the same
cases on Postgres (claim_cases)."""
import pytest

from app.tests import claim_cases as cases


@pytest.mark.usefixtures("fresh_db")        # a database FILE: a second connection sees it
@pytest.mark.parametrize("case", cases.CASES, ids=lambda case: case.__name__)
def test_the_upkeeps_claims(case):
    case()
