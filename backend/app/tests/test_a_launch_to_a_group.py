"""Who of a GoPhish group stops a launch: the cases, on SQLite here, are in launch_group_cases.py (people-5 of
the check of batch K; N3980)."""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.register_assert_rewrite("app.tests.launch_group_cases", "app.tests.removed_person_cases")

from app.tests import launch_group_cases as cases  # noqa: E402


@pytest.mark.parametrize("case", cases.CASES, ids=lambda case: case.__name__)
def test_a_launch_to_a_group(fresh_db, case):
    case()


def test_the_guide_says_who_and_what_to_do():
    guide = " ".join((Path(__file__).resolve().parents[3] / "docs" / "INTEGRATIONS_GUIDE.md").read_text(
        encoding="utf-8").split())
    assert ("A group that still holds somebody who has left is refused (HTTP 409). Push it again first. So is "
            "one with an address that was removed from the staff list: take the address out of the group in "
            "GoPhish, or add it to the staff list again.") in guide
