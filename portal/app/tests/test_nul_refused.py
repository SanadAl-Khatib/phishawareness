"""A NUL character (0x00) in a request's text is refused before it reaches the portal's database - on
SQLite here, on Postgres in test_nul_refused_on_postgres.py, the same cases (nul_cases.py; Phase 8,
review S56-2, N1806). SQLite would have stored it: a sign-in or a look-up answered as if the text were
any other."""
import pytest
from sqlalchemy import create_engine, text

from app.tests import nul_cases


@pytest.mark.parametrize("case", nul_cases.ENGINE, ids=lambda case: case.__name__)
def test_the_engine_gives_no_text_with_a_nul_to_the_driver(case):
    case()


@pytest.mark.parametrize("case", nul_cases.THROUGH_THE_APP, ids=lambda case: case.__name__)
def test_a_request_whose_text_holds_a_nul_is_refused_as_malformed(fake_pa, case):
    case()


def test_every_engine_refuses_it_not_only_the_portals(tmp_path):
    """Registered on every Engine - as the foreign-keys listener beside it: a test's engine refuses it
    too."""
    other = create_engine(f"sqlite:///{(tmp_path / 'other.db').as_posix()}")
    try:
        with other.connect() as conn:
            nul_cases.refused_by_the_engine(lambda: conn.execute(text("SELECT :x"), {"x": "\x00"}))
    finally:
        other.dispose()
