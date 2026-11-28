"""FX129 (the final review's FQS-3, N640): the teardown hook that writes every mail a test queued before the
test's fixtures are torn down (FX115) never ends silently. When the mailer does not drain in time
(mailer.wait_until_sent answers False after its wait), the test FAILS in its teardown, saying so - its mail
may land in a later test's outbox; its fixtures are still torn down. A real pytest run of its own, in a
process of its own, with this app's real hook (its conftest's)."""
from __future__ import annotations

from pathlib import Path

import pytest

pytest_plugins = ["pytester"]

APP_FOLDER = Path(__file__).resolve().parents[2]          # this app's folder: `app` is importable from it
INNER_CONFTEST = "from app.tests.conftest import pytest_runtest_teardown  # noqa: F401  (under test)\n"
INNER_TEST = """
import logging

import pytest

from app.mail import mailer


@pytest.fixture
def its_own():
    yield
    with open({marker!r}, "w") as torn:
        torn.write("torn down")


def waits(timeout=30):
    logging.getLogger("app.mail").warning("still sending the mail of this test")
    return {drained}


def test_its_mail(its_own, monkeypatch):
    monkeypatch.setattr(mailer, "wait_until_sent", waits)
"""


@pytest.mark.parametrize("drained", [False, True], ids=["it does not drain", "it drains"])
def test_a_test_whose_mail_does_not_drain_fails_in_its_teardown(pytester, monkeypatch, drained):
    marker = pytester.path / "torn.txt"
    monkeypatch.setenv("PYTHONPATH", str(APP_FOLDER))
    pytester.makeconftest(INNER_CONFTEST)
    pytester.makepyfile(INNER_TEST.format(marker=str(marker), drained=drained))
    result = pytester.runpytest_subprocess("-p", "no:cacheprovider")
    if drained:
        result.assert_outcomes(passed=1)
    else:
        result.assert_outcomes(passed=1, errors=1)         # its own checks passed; its teardown failed
        result.stdout.fnmatch_lines(["*the mailer did not drain in time*may land in a later test's outbox*",
                                     "*Captured log teardown*",         # the wait is the test's own:
                                     "*still sending the mail of this test*"])   # in its log capture
    assert marker.read_text() == "torn down"               # its fixtures were torn down all the same
