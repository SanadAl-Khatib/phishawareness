"""Phase 9c, R2 (PLAN_PHASE9C_BUILD.md section 7 R2; N3128, SR-04; design call N3465): a run's draft and its
approval at the same moment as another request of the same run - two approvals of one draft, two Claude
drafts of one run, a draft and the run's send - on the test's own SQLite file (fresh_db: two connections see
each other's commits). test_postgres.py runs the same cases on Postgres (local_run_draft_race_cases)."""
import pytest

from app.tests import local_run_draft_race_cases as cases


@pytest.mark.usefixtures("fresh_db")
@pytest.mark.parametrize("case", cases.CASES, ids=lambda case: case.__name__)
def test_a_runs_draft_or_approval_and_another_request_at_once(case):
    case()
