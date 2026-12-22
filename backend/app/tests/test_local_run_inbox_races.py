"""Phase 9c, R8 (PLAN_PHASE9C_BUILD.md section 7 and 12: "Each event once, whatever its source"; TR-01,
SR-10): two requests of the demo inbox for one message at the same moment - two Opens, two Reports, an Open
and a Report - on two real connections of the test's own SQLite file; and an Open recorded already asks for
no lock while another connection holds the database's (rd-2's rule). test_postgres.py runs the same cases
(local_run_inbox_race_cases)."""
import pytest

from app.tests import local_run_inbox_race_cases as cases
from app.tests.test_local_run_landing_race import write_lock_held


@pytest.mark.usefixtures("fresh_db")        # a database FILE: two connections see each other's commits
@pytest.mark.parametrize("case", cases.CASES, ids=lambda case: case.__name__)
def test_two_requests_for_one_message_at_once_record_once(case):
    case()


def test_an_open_recorded_already_answers_at_once_while_another_writer_holds_the_lock(fresh_db):
    cases.a_repeat_waits_for_no_lock(lambda tenant_id, run_id: write_lock_held(fresh_db))
