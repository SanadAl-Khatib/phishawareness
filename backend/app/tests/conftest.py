"""Shared test setup, loaded before the test modules (so before the settings
object is built).

The tests' SECRET_KEY (it keys the stored session-token hashes and the CSRF
values) has at least 32 characters, as outside development is required; the
development default is shorter. Production refuses the default key outright
(main.py).
"""
import os

# A developer's backend/.env (generated keys, a real DATABASE_URL) never
# reaches a test - nor any subprocess a test starts (test_env_file.py).
os.environ["USE_DOTENV"] = "0"
os.environ.setdefault("SECRET_KEY", "test-only-jwt-signing-key-0123456789abcdef")
# The test process's database is the shared in-memory one, whichever module is collected first and
# whatever the shell holds. One that imported the application before any module set DATABASE_URL
# built the engine on the default URL - a FILE in the folder pytest runs in (./phishawareness.db: in a
# developer's checkout, their own database; D-NEW-2, chat 56) - or on a DATABASE_URL exported in the
# shell, and the administrators' guide exports the real database's there for the migrations (review
# S56c-1, N1831): set, never only defaulted, as the portal's conftest sets PORTAL_DATABASE_URL. A
# module that sets DATABASE_URL itself still does; the Postgres-only tests take TEST_POSTGRES_URL and
# an engine of their own.
os.environ["DATABASE_URL"] = "sqlite://"
# Tests never reach the internet: the password policy checks the bundled
# list only; test_passwords.py fakes Have I Been Pwned at the network call.
os.environ.setdefault("PASSWORD_BREACH_CHECK", "local")
# No upkeep thread cleaning up behind a test's back: test_upkeep.py runs the
# job itself, with its own clock.
os.environ["UPKEEP"] = "0"
# Nor its nightly recompute (Phase 9b) in the tests that run the job: its night
# is read on the server's clock, so whether a run is due would hang on the
# machine's zone; test_nightly_recompute.py turns it on, with zones of its own.
os.environ["NIGHTLY_RECOMPUTE"] = "0"
# Nor the registries' file (Phase 7b): test_country_refresh.py fakes its server;
# the country data lives in a folder of the run's own, empty at the start.
os.environ["COUNTRY_DOWNLOAD"] = "0"
os.environ["COUNTRY_DATA_DIR"] = __import__("tempfile").mkdtemp(prefix="pa-country-data-")
# Nor the demo's folder, the user's own (their password hash, two-step secret and Claude key): the scripts
# that take it from DEMO_DIR, and are not given one, look into a folder that is not there (N3697).
os.environ["DEMO_DIR"] = os.path.join(os.environ["COUNTRY_DATA_DIR"], "no-demo-here")
# Nor a country lookup service (N202): off; a test that needs one sets it on the settings.
os.environ["COUNTRY_LOOKUP"] = ""
os.environ["COUNTRY_LOOKUP_KEY"] = ""
# Nor Claude (Phase 9c, K2): every ANTHROPIC_* variable of the shell leaves the process (this PC's agent
# sessions set ANTHROPIC_BASE_URL, which the SDK reads whenever no address is passed), AI_DRAFTS is off, and
# the guard refuses any real Claude client and any request through httpx2's real transport - the same guard
# the evaluation package installs at its import (eval/claude_guard.py). Here, before anything imports the
# SDK (it reads ANTHROPIC_LOG at its import); the fixture below fails a test during which it refused.
from eval import claude_guard  # noqa: E402

claude_guard.install()


# --- fixtures for the account flows (Phase 5b-1) ----------------------------
# The app modules are imported inside the fixtures: importing them here would
# build the settings before a test module has set DATABASE_URL.
import shutil  # noqa: E402

import pytest  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _authenticator_clock():
    """The authenticator's clock in tests is app.tests.accounts.CLOCK: every
    code a helper makes is one step later than the last one (a code works
    once, and tests sign one account in many times within 30 seconds)."""
    from app.accounts import totp
    from app.tests import accounts
    real, totp._time = totp._time, accounts.CLOCK
    yield
    totp._time = real


@pytest.fixture(autouse=True)
def _no_wrong_passwords_waiting():
    """The wrong passwords one test noted (accounts/wrong_passwords.py) are not
    another's to write."""
    from app.accounts import wrong_passwords
    wrong_passwords.clear()


@pytest.fixture(autouse=True)
def _nothing_refused_by_the_claude_guard():
    """A test during which the Claude guard refused a real client or a real
    request fails - also when the code under test swallowed the refusal: a
    BaseException, which no `except Exception` catches, but a bare `except:`
    or a thread that dies with it can (Phase 9c, K2; eval/claude_guard.py)."""
    start = len(claude_guard.refusals)
    yield
    refused = claude_guard.refusals[start:]
    if refused:
        pytest.fail("the Claude guard refused during this test - no real Claude client and no real request "
                    f"in a test (Phase 9c, K2): {'; '.join(refused)}", pytrace=False)


@pytest.fixture(autouse=True)
def _claudes_breaker_closed():
    """Claude's breaker (app/ai/breaker.py) is the process's: the failures one test's calls counted, and a
    breaker they opened, are not another test's (Phase 9c, K6)."""
    from app.ai import breaker
    breaker.reset()
    yield
    breaker.reset()


@pytest.fixture(autouse=True)
def _no_claude_call_in_flight():
    """The caps' calls in flight (app/ai/caps.py LIVE) are the process's: a call one test reserved and never
    settled is not in flight in another (Phase 9c, K-h1 - caps-5, N3437). Emptied only where the caps are
    imported already: this imports nothing."""
    import sys
    caps = sys.modules.get("app.ai.caps")
    if caps is not None:
        caps.LIVE.clear()
    yield
    caps = sys.modules.get("app.ai.caps")
    if caps is not None:
        caps.LIVE.clear()


MAIL_DRAIN_S = 30          # the teardown's wait for the mail a test queued (FX115, FX129)


@pytest.hookimpl(wrapper=True, trylast=True)
def pytest_runtest_teardown(item, nextitem):
    """Every mail a test queued is written before any of its fixtures is torn
    down (the re-review's O-2, FX115) - while its outbox (dev_mail's, or one
    its fixtures or the test itself set) and its database are still its own:
    the background sender wrote a test's late mail into the next test's
    outbox, or - once monkeypatch had undone dev_mail - into
    backend/mail_outbox. A hook, not an autouse fixture: a fixture that asks
    for monkeypatch moves monkeypatch's teardown after fresh_db's, whose
    engine it then put back on a stale one. The teardown's innermost wrapper:
    it waits before every fixture's teardown, and a test whose mail did not
    drain in time FAILS once its fixtures are torn down - never silently (the
    final review's FQS-3, FX129)."""
    from app.mail import mailer
    drained = mailer.wait_until_sent(MAIL_DRAIN_S)
    result = yield
    if not drained:
        pytest.fail(f"the mail this test queued was not all written within {MAIL_DRAIN_S} s - the mailer did "
                    "not drain in time, and what is left may land in a later test's outbox (FX115, FX129)",
                    pytrace=False)
    return result


@pytest.fixture(scope="session")
def _migrated_template(tmp_path_factory):
    """One migrated SQLite file, copied for every fresh_db (migrating is slow)."""
    from sqlalchemy import create_engine

    from app.db.migrate import migrate_to_head
    path = tmp_path_factory.mktemp("template") / "template.db"
    eng = create_engine(f"sqlite:///{path.as_posix()}")
    migrate_to_head(eng)
    eng.dispose()
    return path


@pytest.fixture
def fresh_db(tmp_path, _migrated_template):
    """The application on a new, migrated SQLite FILE of its own for this test,
    then put back. The other test modules share one in-memory database, where
    accounts made by other tests would change the answer (is there an active
    super admin yet?); a file also lets a test hold a second connection."""
    from sqlalchemy import create_engine

    import app.db.base as base
    path = tmp_path / "fresh.db"
    shutil.copyfile(_migrated_template, path)
    url = f"sqlite:///{path.as_posix()}"
    eng = create_engine(url, **base.engine_options(url))
    old_engine, old_bind = base.engine, base.SessionLocal.kw.get("bind")
    base.engine = eng
    base.SessionLocal.configure(bind=eng)
    try:
        yield eng
    finally:
        base.SessionLocal.configure(bind=old_bind)
        base.engine = old_engine
        eng.dispose()


@pytest.fixture
def one_connection_pool(fresh_db, monkeypatch):
    """fresh_db's database behind a pool of ONE connection that gives up after
    2 s: a request that asks for a second connection while it holds the
    first (the pool's whole size under a burst - review FX2) waits and fails
    here at once instead of only under load."""
    from sqlalchemy import create_engine
    from sqlalchemy.pool import QueuePool

    import app.db.base as base
    tight = create_engine(fresh_db.url, poolclass=QueuePool, pool_size=1, max_overflow=0,
                          pool_timeout=2, connect_args={"check_same_thread": False, "timeout": 30})
    monkeypatch.setattr(base, "engine", tight)
    base.SessionLocal.configure(bind=tight)        # fresh_db puts the old bind back
    try:
        yield tight
    finally:
        tight.dispose()


@pytest.fixture
def dev_mail(monkeypatch, tmp_path):
    """Development, no SMTP: account email lands in a private dev outbox;
    links point at https://console.example.test."""
    from app.config import settings
    monkeypatch.setattr(settings, "ENV", "development")
    for name, value in (("SMTP_HOST", ""), ("SMTP_PORT", None), ("SMTP_TLS", "starttls"),
                        ("SMTP_USER", ""), ("SMTP_PASSWORD", ""), ("SMTP_FROM", "")):
        monkeypatch.setattr(settings, name, value)
    monkeypatch.setattr(settings, "MAIL_OUTBOX_DIR", str(tmp_path / "outbox"))
    monkeypatch.setattr(settings, "CONSOLE_URL", "https://console.example.test")
    return tmp_path / "outbox"
