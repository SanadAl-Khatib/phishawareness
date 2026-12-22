"""Phase 9c, F-b (the ninth adversarial check's W1 = tr-1; PLAN_PHASE9C_BUILD.md sections 7 and 12: "after
halt and complete, the route and the beacon record nothing"; design call N3575): a run halted or completed
while a click, a sent form, a beacon post, an Open or a Report waits for the person's row records none of
them, and the trace's last poll - the one that says the run ended - shows all the run holds. Two real
connections on the test's own SQLite file; test_postgres.py runs the same cases (local_run_end_race_cases)."""
import pytest

from app.tests import local_run_end_race_cases as cases


@pytest.mark.usefixtures("fresh_db")        # a database FILE: two connections see each other's commits
@pytest.mark.parametrize("what, how", cases.CASES)
def test_a_run_ended_while_a_request_waited_records_nothing(what, how):
    cases.a_run_ended_while_a_request_waited_records_nothing(what, how)
