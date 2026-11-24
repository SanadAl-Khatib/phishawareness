""""Allow until" and the deletion of the person's account at the same moment, on SQLite
(FX112, the re-review's RB2-3): of the giver and the deletion, the first goes through - the
account goes with the allowance just given, or the giver hears 404 and nothing is kept; never
a 500. SQLite has one writer, so both orders held here before FX112 too: these pin that it is
unchanged. test_postgres.py runs the same cases on Postgres (allow_until_deletion_cases),
where the giver first deadlocked before FX112."""
import pytest

from app.tests import allow_until_deletion_cases as cases


@pytest.mark.usefixtures("fresh_db", "dev_mail")      # a database FILE: a second connection sees it
@pytest.mark.parametrize("case", cases.CASES, ids=lambda case: case.__name__)
def test_allow_until_and_the_deletion_at_once(case):
    case()
