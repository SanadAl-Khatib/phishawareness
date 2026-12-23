"""Two administrators save the address of GoPhish or LDAP at once: the cases, on SQLite here, are in
address_race_cases.py (calls-3 of the check of batch K; N3983)."""
from __future__ import annotations

import pytest

pytest.register_assert_rewrite("app.tests.address_race_cases")

from app.tests import address_race_cases as cases  # noqa: E402


@pytest.mark.parametrize("form", cases.FORMS)
@pytest.mark.parametrize("case", cases.CASES, ids=lambda case: case.__name__)
def test_two_addresses_saved_at_once(fresh_db, case, form):
    case(form)


@pytest.mark.parametrize("n", cases.SENT)
def test_a_save_after_the_commit_sends_no_secret_elsewhere(fresh_db, n):
    cases.a_save_after_the_commit_sends_no_secret_elsewhere(n)


def test_two_entra_saves_at_once_leave_no_mixture(fresh_db):
    cases.two_entra_saves_at_once_leave_no_mixture()
