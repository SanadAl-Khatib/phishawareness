"""Phase 9c, H-b (the final review's s5-sec-1; design call N3690): a person's stays in a campaign never grow
into a row each, a post of them costs the same whatever is stored, and what reads them answers as it did when
each longer stay was a row - but for Manage's Integration page, which counts the rows (beacon_stay_cases -
test_postgres.py runs the same cases there). Two longer stays posted at the same moment:
landing_race_cases."""
import pytest

from app.tests import beacon_stay_cases as cases


@pytest.mark.usefixtures("fresh_db")
@pytest.mark.parametrize("case", cases.CASES, ids=lambda case: case.__name__)
def test_a_persons_stays(case):
    case()
