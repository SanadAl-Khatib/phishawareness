"""The registries' file, kept current (Phase 7b, step 2: N183, N184, N196,
N197, N215) - the twin of the other app's app/tests/test_country_refresh.py.
No test downloads anything: the opener (the outermost I/O) is replaced, as the
password check's tests replace Have I Been Pwned's."""
from __future__ import annotations

import hashlib
import io
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app import countries
from app.accounts import upkeep
from app.config import settings
from app.countries import __main__ as command
from app.countries import fetch, refresh
from app.tests.drip import Drip, head
from app.tests.side_files import names

_PREFIX = ""                                   # this app's settings have none
_START_FIXTURES = ("fresh_db",)                # what this app's real start needs in the tests

SAMPLE = Path(__file__).parent / "fixtures" / "delegated-sample.txt"
BODY = SAMPLE.read_bytes()
SHA = hashlib.sha256(BODY).hexdigest()
LINES = BODY.count(b"\n")
NEW = BODY.replace(b"|FR|ipv4|2.0.0.0|", b"|IT|ipv4|2.0.0.0|")      # the next day's file
NOW = datetime(2026, 11, 12, 3, 0, tzinfo=timezone.utc)      # two days after the sample's date
REAL_OPENER = refresh._OPENER                 # the module's own (the fixture replaces it)


class _Response(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class _Opener:
    """The registry's server: `answers` by address (bytes, or an exception)."""

    def __init__(self):
        self.answers: dict[str, object] = {}
        self.asked: list[tuple[str, float]] = []

    def open(self, req, timeout=None):
        self.asked.append((req.full_url, timeout))
        answer = self.answers[req.full_url]
        if isinstance(answer, BaseException):
            raise answer
        return _Response(answer)

    def publish(self, body: bytes, sha: str | None = None):
        self.answers[refresh.URL] = body
        sha = sha or hashlib.sha256(body).hexdigest()
        self.answers[refresh.SHA_URL] = f"{sha}  nro-delegated-stats\n".encode()


@pytest.fixture
def server(monkeypatch, tmp_path):
    """A clean state: the data folder empty, no table in use, the download on,
    the registry's server faked; what the log says, kept."""
    fake = _Opener()
    monkeypatch.setattr(refresh, "_OPENER", fake)
    monkeypatch.setattr(settings, "COUNTRY_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(settings, "COUNTRY_DOWNLOAD", "1")
    monkeypatch.setattr(countries, "_table", None)
    monkeypatch.setattr(refresh, "_installed_sha", None)
    monkeypatch.setattr(refresh, "_loaded_stamp", None)
    monkeypatch.setattr(refresh, "_next", None)
    refresh.clear()
    said = []
    for level in ("info", "warning", "error"):
        monkeypatch.setattr(refresh.log, level, lambda msg, *a, _l=level, **kw: said.append((_l, msg % a)))
    fake.said = said
    fake.folder = tmp_path / "data"
    yield fake
    refresh.clear()


def _warnings(server):
    return [line for level, line in server.said if level == "warning"]


def _shrunk(registry: str, keep: int) -> bytes:
    """The sample with only `keep` of `registry`'s IPv4 / IPv6 lines."""
    out, kept = [], 0
    for line in BODY.decode().splitlines(keepends=True):
        if line.startswith(registry + "|") and ("|ipv4|" in line or "|ipv6|" in line):
            kept += 1
            if kept > keep:
                continue
        out.append(line)
    return "".join(out).encode()


# --- a refresh ------------------------------------------------------------------------------------------
def test_a_new_file_is_checked_saved_and_used(server):
    server.publish(BODY)
    assert refresh.refresh(NOW) is True
    assert countries.country_of("2.1.2.0/24") == "FR"
    assert [url for url, _ in server.asked] == [refresh.SHA_URL, refresh.URL]      # the checksum first
    assert all(timeout == refresh.TIMEOUT_S for _, timeout in server.asked)
    assert names(server.folder) == [refresh.TABLE]     # the download is deleted
    assert refresh.data_date().isoformat() == "2026-11-10"


def test_an_unchanged_checksum_downloads_nothing(server):
    server.publish(BODY)
    refresh.refresh(NOW)
    server.asked.clear()
    assert refresh.refresh(NOW + timedelta(days=1)) is True
    assert [url for url, _ in server.asked] == [refresh.SHA_URL]


def test_a_start_reads_the_saved_table_and_its_checksum(server, monkeypatch):
    server.publish(BODY)
    refresh.refresh(NOW)
    monkeypatch.setattr(countries, "_table", None)          # a new process
    monkeypatch.setattr(refresh, "_installed_sha", None)
    monkeypatch.setattr(refresh, "_loaded_stamp", None)
    assert refresh.load() is True and countries.country_of("24.48.1.0/24") == "CA"
    server.asked.clear()
    refresh.refresh(NOW)
    assert [url for url, _ in server.asked] == [refresh.SHA_URL]


def _first_good(server):
    server.publish(BODY)
    assert refresh.refresh(NOW)
    return countries.current()


@pytest.mark.parametrize("why, publish, words", [
    ("a wrong checksum", lambda s: s.publish(NEW, sha="0" * 64), "the download is not the published file"),
    ("a short file", lambda s: s.publish(NEW[: len(NEW) // 2], sha=hashlib.sha256(NEW).hexdigest()),
     "the download is not the published file"),
    ("a parse failure", lambda s: s.publish(BODY + b"arin|US|ipv4|8.0.0|256|20200101|assigned|x|e\n"),
     f"the new file could not be read (line {LINES + 1}: not a valid ipv4 block)"),
    ("a registry under 80 %", lambda s: s.publish(_shrunk("ripencc", 5)),
     "the new file has 5 lines of ripencc, under 80% of the 7 of the table in use"),
])
def test_a_bad_new_file_keeps_the_old_table_with_a_warning(server, why, publish, words):
    old = _first_good(server)
    publish(server)
    assert refresh.refresh(NOW + timedelta(days=1)) is False
    assert countries.current() is old
    [line] = [w for w in _warnings(server) if "country data:" in w]
    assert words in line and "the table in use stays" in line
    assert names(server.folder) == [refresh.TABLE]
    assert refresh._read(server.folder / refresh.TABLE)[1] == SHA                   # the saved one too


def test_eighty_percent_of_a_registry_is_enough(server):
    _first_good(server)
    server.publish(_shrunk("ripencc", 6))                     # 6 of 7 = 86 %
    assert refresh.refresh(NOW) is True
    assert countries.current().counts["ripencc"] == 6


def test_the_first_file_has_nothing_to_be_compared_with(server):
    server.publish(_shrunk("ripencc", 1))
    assert refresh.refresh(NOW) is True


def test_a_crash_between_the_write_and_the_swap_leaves_the_old_table(server, monkeypatch):
    old = _first_good(server)
    saved = (server.folder / refresh.TABLE).read_bytes()

    def crash(src, dst):
        raise OSError("the power went")
    monkeypatch.setattr(refresh, "_replace", crash)
    server.publish(NEW)
    assert refresh.refresh(NOW) is False
    assert countries.current() is old and countries.country_of("2.1.2.0/24") == "FR"
    assert (server.folder / refresh.TABLE).read_bytes() == saved
    [line] = _warnings(server)
    assert "the new table could not be saved (OSError: the power went)" in line
    monkeypatch.setattr(refresh, "_replace", os.replace)       # the next day it works
    assert refresh.refresh(NOW + timedelta(days=1)) is True and countries.country_of("2.1.2.0/24") == "IT"


@pytest.mark.parametrize("failure, words", [
    (urllib.error.URLError("no route"), "the published SHA-256 could not be fetched (URLError: no route)"),
    (urllib.error.HTTPError(refresh.SHA_URL, 404, "Not Found", {}, None),
     "the published SHA-256 could not be fetched (HTTP 404 Not Found)"),
    (TimeoutError("timed out"), "the published SHA-256 could not be fetched (TimeoutError: timed out)"),
])
def test_an_unreachable_server_is_said_once_a_day(server, failure, words):
    server.answers[refresh.SHA_URL] = failure
    assert refresh.refresh(NOW) is False
    assert refresh.refresh(NOW + timedelta(hours=1)) is False                    # not said again
    assert refresh.refresh(NOW + timedelta(days=1, minutes=1)) is False          # about a day later: again
    first, again = _warnings(server)
    assert words in first and "there is still no country data" in first
    assert again.endswith("1 more such failures since the last such line")


def test_once_a_download_works_the_next_failure_is_news_at_once(server):
    server.answers[refresh.SHA_URL] = urllib.error.URLError("down")
    refresh.refresh(NOW)
    server.publish(BODY)
    assert refresh.refresh(NOW + timedelta(minutes=5))
    server.answers[refresh.SHA_URL] = urllib.error.URLError("down")
    refresh.refresh(NOW + timedelta(minutes=10))
    assert len([w for w in _warnings(server) if "could not be fetched" in w]) == 2


def test_once_an_unchanged_checksum_is_read_the_next_failure_is_news_at_once(server):
    _first_good(server)
    server.answers[refresh.SHA_URL] = urllib.error.URLError("down")
    refresh.refresh(NOW)
    server.publish(BODY)
    assert refresh.refresh(NOW + timedelta(minutes=5))                       # the same file: nothing fetched
    server.answers[refresh.SHA_URL] = urllib.error.URLError("down")
    refresh.refresh(NOW + timedelta(minutes=10))
    assert len([w for w in _warnings(server) if "could not be fetched" in w]) == 2


def test_the_download_failing_is_said(server):
    server.publish(BODY)
    server.answers[refresh.URL] = urllib.error.HTTPError(refresh.URL, 503, "Service Unavailable", {}, None)
    assert refresh.refresh(NOW) is False
    [line] = _warnings(server)
    assert "the download failed (HTTP 503 Service Unavailable)" in line
    assert list(server.folder.iterdir()) == []


def test_a_file_past_the_size_cap_is_not_read(server, monkeypatch):
    monkeypatch.setattr(refresh, "MAX_BYTES", len(BODY) - 1)
    monkeypatch.setattr(refresh, "CHUNK", 100)
    server.publish(BODY)
    assert refresh.refresh(NOW) is False
    assert "the download failed (ValueError: larger than" in _warnings(server)[0]
    assert countries.current() is None and names(server.folder) == []


def test_a_download_past_its_deadline_is_given_up(server, monkeypatch):
    clock = iter([0, 0, refresh.DEADLINE_S + 1])
    monkeypatch.setattr(refresh, "_clock", lambda: next(clock))
    monkeypatch.setattr(refresh, "CHUNK", len(BODY) // 2 + 1)
    server.publish(BODY)
    assert refresh.refresh(NOW) is False
    assert "the download failed (TimeoutError: it took longer than 15 minutes)" in _warnings(server)[0]


def _held_to(monkeypatch, seconds):
    """The module's own opener, a timeout of half a second a read, `seconds`
    in all."""
    monkeypatch.setattr(refresh, "_OPENER", REAL_OPENER)
    monkeypatch.setattr(refresh, "TIMEOUT_S", 0.5)
    monkeypatch.setattr(refresh, "DEADLINE_S", seconds)


def test_a_dripped_checksum_ends_at_the_deadline(server, monkeypatch):
    """The early review's S3: the published SHA-256 sent a byte at a time held
    the daily step for hours (a server of the test's own on loopback)."""
    _held_to(monkeypatch, 1)
    sha = f"{SHA}  nro-delegated-stats\n".encode()
    with Drip(b"", head(len(sha)) + sha) as published:
        monkeypatch.setattr(refresh, "SHA_URL", published.url)
        started = time.monotonic()
        assert refresh.refresh(NOW) is False
        took = time.monotonic() - started
    assert took < 2
    [line] = _warnings(server)
    assert "the published SHA-256 could not be fetched (TimeoutError" in line
    assert published.request.startswith(b"GET / HTTP/1.1")


def test_a_dripped_download_ends_at_the_deadline(server, monkeypatch):
    _held_to(monkeypatch, 1)
    sha = f"{SHA}  nro-delegated-stats\n".encode()
    with Drip(head(len(sha)) + sha) as published, Drip(head(len(BODY)), BODY) as the_file:
        monkeypatch.setattr(refresh, "SHA_URL", published.url)
        monkeypatch.setattr(refresh, "URL", the_file.url)
        started = time.monotonic()
        assert refresh.refresh(NOW) is False
        took = time.monotonic() - started
    assert took < 2
    [line] = _warnings(server)
    assert "the download failed (TimeoutError" in line
    assert countries.current() is None and names(server.folder) == []


def test_a_checksum_file_that_is_not_one_is_a_failure(server):
    server.publish(BODY)
    server.answers[refresh.SHA_URL] = b"<html>a captive portal</html>"
    assert refresh.refresh(NOW) is False
    assert "(ValueError: not a SHA-256)" in _warnings(server)[0]
    assert [url for url, _ in server.asked] == [refresh.SHA_URL]


def test_the_opener_refuses_redirects_and_checks_certificates():
    handlers = refresh._OPENER.handlers
    [https] = [h for h in handlers if isinstance(h, urllib.request.HTTPSHandler)]
    assert https._context.verify_mode.name == "CERT_REQUIRED" and https._context.check_hostname
    [redirect] = [h for h in handlers if isinstance(h, fetch.NoRedirect)]
    with pytest.raises(urllib.error.HTTPError, match="redirect refused"):
        redirect.redirect_request(type("R", (), {"full_url": refresh.URL})(), None, 302, "Found", {},
                                  "https://elsewhere.example/")
    assert refresh.URL.startswith("https://") and refresh.MAX_BYTES >= 200 << 20


# --- the switches ------------------------------------------------------------------------------------------
def test_with_the_download_off_nothing_is_asked(server, monkeypatch):
    monkeypatch.setattr(settings, "COUNTRY_DOWNLOAD", "0")
    assert refresh.refresh(NOW) is True and server.asked == []


@pytest.mark.parametrize("value, on", [("on", True), ("", True), ("off", False), ("OFF", False), ("0", False),
                                       ("no", False), ("false", False), ("of", True)])
def test_sign_in_countries_off_turns_the_feature_off_for_the_install(monkeypatch, value, on):
    monkeypatch.setattr(settings, "SIGN_IN_COUNTRIES", value)
    assert refresh.enabled() is on


@pytest.mark.parametrize("value, on", [("1", True), ("", True), ("0", False), ("off", False), ("No", False)])
def test_country_download(monkeypatch, value, on):
    monkeypatch.setattr(settings, "COUNTRY_DOWNLOAD", value)
    assert refresh.downloading() is on


def test_the_data_folder_is_the_setting(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "COUNTRY_DATA_DIR", str(tmp_path / "shared"))
    assert refresh.data_dir() == tmp_path / "shared"


def test_the_tests_never_download():
    assert os.environ.get(_PREFIX + "COUNTRY_DOWNLOAD") == "0" and not refresh.downloading()


def test_dev_loopback_country_gives_loopback_a_country(server, monkeypatch):
    _first_good(server)
    monkeypatch.setattr(settings, "DEV_LOOPBACK_COUNTRY", "fr")
    assert countries.country_of("127.0.0.0/24") == "FR" and countries.country_of("::/48") == "FR"
    assert countries.country_of("10.0.0.0/24") == countries.PRIVATE           # only loopback
    monkeypatch.setattr(settings, "DEV_LOOPBACK_COUNTRY", "xx")                # not a country
    assert countries.country_of("127.0.0.0/24") == countries.PRIVATE


@pytest.mark.parametrize("env", ["production", "prod", "staging", "prodution", ""])
def test_dev_loopback_country_is_refused_outside_development(server, monkeypatch, env):
    """An allow-list, as the start's (N3768): a staging server behind a proxy on the same machine that names
    no client would have taken every sign-in for one from that country."""
    monkeypatch.setattr(settings, "DEV_LOOPBACK_COUNTRY", "FR")
    monkeypatch.setattr(settings, "ENV", env)
    monkeypatch.setattr(countries, "_dev_refused", False)
    said = []
    monkeypatch.setattr(countries.log, "error", lambda msg, *a: said.append(msg % a))
    assert countries.country_of("127.0.0.0/24") == countries.PRIVATE
    assert countries.country_of("127.0.0.0/24") == countries.PRIVATE
    assert said == ["DEV_LOOPBACK_COUNTRY is set outside development - it is not used"]
    monkeypatch.setattr(settings, "ENV", "development")
    assert countries.country_of("127.0.0.0/24") == "FR"


# --- N184: the data's state --------------------------------------------------------------------------------
def test_no_data_is_said_as_an_error_every_day(server, monkeypatch):
    monkeypatch.setattr(settings, "COUNTRY_DOWNLOAD", "0")
    assert refresh.has_data() is False and refresh.data_date() is None and refresh.is_old(NOW) is False
    refresh.daily(NOW)
    [(level, line)] = server.said
    assert level == "error" and "there is none - the country check is skipped for every organisation" in line


def test_data_older_than_seven_days_is_used_with_a_warning(server, monkeypatch):
    _first_good(server)
    server.said.clear()
    monkeypatch.setattr(settings, "COUNTRY_DOWNLOAD", "0")
    late = datetime(2026, 11, 17, 23, 59, tzinfo=timezone.utc)                # 7 days after the 10th
    assert refresh.is_old(late) is False
    refresh.daily(late)
    assert server.said == []
    later = datetime(2026, 11, 18, 0, 1, tzinfo=timezone.utc)
    assert refresh.is_old(later) is True
    refresh.daily(later)
    assert server.said == [("warning", "country data: the registries' file is from 2026-11-10, older than 7 "
                                       "days - still used")]
    assert countries.country_of("2.1.2.0/24") == "FR"


def test_the_daily_step_is_due_a_day_after_it_worked_an_hour_after_it_failed(server, monkeypatch):
    monkeypatch.setattr(refresh, "_start_thread", lambda target: target())
    server.publish(BODY)
    assert refresh.due(NOW)
    refresh.upkeep_step(NOW)
    assert not refresh.due(NOW + timedelta(hours=23)) and refresh.due(NOW + timedelta(days=1))
    server.answers[refresh.SHA_URL] = urllib.error.URLError("down")
    refresh.upkeep_step(NOW + timedelta(days=1))
    assert not refresh.due(NOW + timedelta(days=1, minutes=59))
    assert refresh.due(NOW + timedelta(days=1, hours=1))


def test_the_daily_step_reads_a_table_another_writer_saved(server, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "COUNTRY_DOWNLOAD", "0")
    other = tmp_path / "other.txt"
    other.write_bytes(BODY)
    assert command.main(["import", str(other)]) == 0                         # in this process, but as if not:
    countries.install(None)
    refresh._installed_sha = refresh._loaded_stamp = None
    refresh.daily(NOW)
    assert countries.country_of("2.1.2.0/24") == "FR"


def test_with_the_download_on_the_step_runs_in_a_thread_of_its_own(server, monkeypatch):
    ran = []
    monkeypatch.setattr(refresh, "daily", lambda now: ran.append(now) or True)
    started = []

    class _Thread:
        def __init__(self, target, name, daemon):
            started.append((name, daemon))
            self.target = target

        def start(self):
            self.target()
    monkeypatch.setattr(refresh.threading, "Thread", _Thread)
    refresh.upkeep_step(NOW)
    assert started == [("country-data", True)] and ran == [NOW]


def test_with_the_download_off_the_step_runs_here(server, monkeypatch):
    monkeypatch.setattr(settings, "COUNTRY_DOWNLOAD", "0")
    monkeypatch.setattr(refresh.threading, "Thread", None)                    # no thread
    refresh.upkeep_step(NOW)
    assert not refresh.due(NOW + timedelta(hours=1))


def test_every_upkeep_run_reads_a_table_imported_meanwhile(server, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "COUNTRY_DOWNLOAD", "0")
    refresh.upkeep_step(NOW)                                                  # done for today
    path = tmp_path / "nro-delegated-stats"
    path.write_bytes(BODY)
    assert command.main(["import", str(path)]) == 0
    countries.install(None)                                                   # as the running app saw it
    refresh._loaded_stamp = None
    assert refresh.upkeep_step(NOW + timedelta(minutes=5)) is False           # not due ...
    assert countries.country_of("2.1.2.0/24") == "FR"                         # ... but read


# --- the import command ------------------------------------------------------------------------------------
def test_the_import_command_takes_the_combined_file(server, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(settings, "COUNTRY_DOWNLOAD", "0")
    path = tmp_path / "nro-delegated-stats"
    path.write_bytes(BODY)
    assert command.main(["import", str(path)]) == 0
    assert "the registries' file of 20261110" in capsys.readouterr().out
    assert countries.country_of("2.1.2.0/24") == "FR"
    assert refresh._read(server.folder / refresh.TABLE)[1] == SHA     # its checksum: no download needed after


def test_the_import_command_takes_a_folder_of_the_five_files(server, tmp_path, capsys):
    folder = tmp_path / "drop"
    folder.mkdir()
    lines = BODY.decode().splitlines(keepends=True)
    for registry in ("afrinic", "apnic", "arin", "lacnic", "ripencc"):
        (folder / f"delegated-{registry}-extended-latest").write_text(
            f"2|{registry}|20261109|9|19830101|20261109|+0000\n"
            + "".join(line for line in lines if line.startswith(registry + "|")), encoding="ascii")
        (folder / f"delegated-{registry}-extended-latest.md5").write_text("not a registry file\n")
    assert command.main(["import", str(folder)]) == 0
    assert "of 20261109" in capsys.readouterr().out
    assert countries.country_of("2a00:1000::/48") == "NL"


def test_the_import_command_keeps_the_table_on_a_bad_file(server, monkeypatch, tmp_path, capsys):
    _first_good(server)
    saved = (server.folder / refresh.TABLE).read_bytes()
    monkeypatch.setattr(countries, "_table", None)          # the command is a process of its own
    monkeypatch.setattr(refresh, "_installed_sha", None)
    monkeypatch.setattr(refresh, "_loaded_stamp", None)
    bad = tmp_path / "nro-delegated-stats"
    bad.write_bytes(_shrunk("arin", 1))
    assert command.main(["import", str(bad)]) == 1
    assert ("not imported: the new file has 1 lines of arin, under 80% of the 5 of the table in use - the "
            "table in use stays") in capsys.readouterr().out
    assert (server.folder / refresh.TABLE).read_bytes() == saved


def test_the_import_command_says_a_missing_file(server, tmp_path, capsys):
    assert command.main(["import", str(tmp_path / "nro-delegated-stats")]) == 1
    assert "not imported: FileNotFoundError" in capsys.readouterr().out


def test_the_upkeep_runs_the_country_step(monkeypatch):
    runs = []
    monkeypatch.setattr(upkeep, "_step", lambda what, busy, run, now: runs.append(run))
    upkeep.Job().run_once(NOW)
    assert refresh.upkeep_step in runs


@pytest.mark.parametrize("argv", [[], ["export"], ["import"]])
def test_the_import_command_says_how_it_is_used(argv, capsys):
    assert command.main(argv) == 2
    assert "python -m app.countries import" in capsys.readouterr().err


def test_the_import_command_runs_as_a_module(tmp_path):
    path = tmp_path / "nro-delegated-stats"
    path.write_bytes(BODY)
    env = {**os.environ, _PREFIX + "COUNTRY_DATA_DIR": str(tmp_path / "data")}
    done = subprocess.run([sys.executable, "-m", "app.countries", "import", str(path)], env=env, timeout=120,
                          cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert (tmp_path / "data" / refresh.TABLE).is_file()


def test_a_saved_table_that_cannot_be_read_is_not_used(server):
    server.folder.mkdir()
    (server.folder / refresh.TABLE).write_bytes(b'{"format": 1}\nnot arrays')
    assert refresh.load() is False and countries.current() is None
    [(level, line)] = server.said
    assert level == "error" and "could not be read (ValueError) - it is not used" in line


# --- the review of steps 1-2 (step 3, item 0): the start, the temp files, a damaged saved table -----------
@pytest.fixture
def started(request, monkeypatch):
    """The app's real start (its lifespan), with no upkeep run to read the
    table for it."""
    for name in _START_FIXTURES:
        request.getfixturevalue(name)
    from fastapi.testclient import TestClient

    from app.main import app
    monkeypatch.setattr(settings, "UPKEEP", False)
    return lambda: TestClient(app)


def _a_restart(monkeypatch):
    monkeypatch.setattr(countries, "_table", None)
    monkeypatch.setattr(refresh, "_installed_sha", None)
    monkeypatch.setattr(refresh, "_loaded_stamp", None)


def test_the_start_reads_the_saved_table_before_it_serves(server, started, monkeypatch):
    server.publish(BODY)
    refresh.refresh(NOW)
    _a_restart(monkeypatch)
    with started():
        assert countries.country_of("2.1.2.0/24") == "FR"


def test_a_broken_saved_table_does_not_stop_the_start(server, started, monkeypatch):
    server.folder.mkdir()
    (server.folder / refresh.TABLE).write_bytes(b'{"format": 1}\nnot arrays')
    with started():
        assert countries.current() is None
    assert any(level == "error" and "could not be read" in line for level, line in server.said)


def test_a_data_folder_that_cannot_be_read_does_not_stop_the_start(server, started, monkeypatch):
    monkeypatch.setattr(settings, "COUNTRY_DATA_DIR", str(server.folder) + "\0")    # stat() raises ValueError
    errors = []
    monkeypatch.setattr(refresh.log, "exception", lambda msg, *a, **kw: errors.append(msg % a))
    with started():
        assert countries.current() is None
    assert errors == ["country data: the saved table could not be read at the start - the next upkeep run "
                      "tries again"]


def test_the_download_and_the_new_table_are_named_by_the_process(server, monkeypatch):
    pid, written = os.getpid(), []
    real_download, real_save = refresh._download, refresh._save
    monkeypatch.setattr(refresh, "_download", lambda path: written.append(path.name) or real_download(path))
    monkeypatch.setattr(refresh, "_save",
                        lambda table, sha, path: written.append(path.name) or real_save(table, sha, path))
    server.publish(BODY)
    assert refresh.refresh(NOW) is True
    monkeypatch.setattr(refresh.os, "getpid", lambda: 4242)                  # another app, the same folder
    server.publish(NEW)
    assert refresh.refresh(NOW) is True
    assert written == [f"nro-delegated-stats.{pid}.part", f"countries.table.{pid}.new",
                       "nro-delegated-stats.4242.part", "countries.table.4242.new"]
    assert names(server.folder) == [refresh.TABLE]


def test_the_daily_step_removes_leftovers_older_than_a_day(server, monkeypatch):
    monkeypatch.setattr(settings, "COUNTRY_DOWNLOAD", "0")
    server.folder.mkdir()
    ages = {"nro-delegated-stats.4242.part": 25, "countries.table.4242.new": 25,
            "nro-delegated-stats.part": 25, "countries.table.new": 25,          # the names before N237
            "nro-delegated-stats.4343.part": 23, "countries.table.4343.new": 23,   # a writer may still be on
            "notes.txt": 25, "countries.table.bak": 25}                          # not ours
    for name, hours in ages.items():
        path = server.folder / name
        path.write_bytes(b"x")
        stamp = (NOW - timedelta(hours=hours)).timestamp()
        os.utime(path, (stamp, stamp))
    refresh.daily(NOW)
    assert names(server.folder) == [
        "countries.table.4343.new", "countries.table.bak", "notes.txt", "nro-delegated-stats.4343.part"]


def _damaged(table, how):
    """The table with one part of it damaged as `how` says."""
    from array import array
    if how == "a typecode":
        table.v4_code = array("I", table.v4_code)
    elif how == "a signed typecode":
        table.v6_first = array("q", table.v6_first)
    elif how == "an IPv4 array short":
        table.v4_last = table.v4_last[:-1]
    elif how == "an IPv6 array long":
        table.v6_code = table.v6_code + array("H", [0])
    elif how == "an IPv4 code past the codes":
        table.v4_code[0] = len(table.codes)
    elif how == "an IPv6 code past the codes":
        table.v6_code[-1] = len(table.codes)
    return table


DAMAGES = ("a typecode", "a signed typecode", "an IPv4 array short", "an IPv6 array long",
           "an IPv4 code past the codes", "an IPv6 code past the codes")


def _foreign(table, how):
    """The table changed as `how` says - each a table parse() could never
    have made (the early review's S6)."""
    if how == "a code that is not a country's":
        table.codes = ("private",) + table.codes[1:]
    elif how == "a region's code":
        table.codes = ("EU",) + table.codes[1:]
    elif how == "a code in lower case":
        table.codes = (table.codes[0].lower(),) + table.codes[1:]
    elif how == "a code that is a list":
        table.codes = ([table.codes[0]],) + table.codes[1:]
    elif how == "a code twice":
        table.codes = (table.codes[1],) + table.codes[1:]
    elif how == "IPv4 blocks out of order":
        for name in ("v4_first", "v4_last", "v4_code"):
            arr = getattr(table, name)
            arr[0], arr[1] = arr[1], arr[0]
    elif how == "IPv6 blocks that overlap":
        table.v6_last[0] = table.v6_first[1] + 1
    elif how == "two IPv6 blocks that share an address":
        table.v6_first[1] = table.v6_last[0]
    elif how == "an IPv4 block that ends before it starts":
        table.v4_last[0] = table.v4_first[0] - 1
    elif how == "a count below zero":
        table.counts = {**table.counts, "ripencc": -1}
    elif how == "a count in words":
        table.counts = {**table.counts, "ripencc": "many"}
    elif how == "a date that is not one":
        table.date = "2026-11-10"
    elif how == "a day that does not exist":
        table.date = "20261340"
    elif how == "a date of seven digits":
        table.date = "2026111"                          # strptime alone would read it
    return table


FOREIGN = ("a code that is not a country's", "a region's code", "a code in lower case",
           "a code that is a list", "a code twice", "IPv4 blocks out of order", "IPv6 blocks that overlap",
           "two IPv6 blocks that share an address", "an IPv4 block that ends before it starts",
           "a count below zero", "a count in words", "a date that is not one", "a day that does not exist",
           "a date of seven digits")


@pytest.mark.parametrize("how", FOREIGN)
def test_a_saved_table_parse_could_not_have_made_is_refused(server, how):
    """The early review's S6: a damaged or foreign countries.table could map
    blocks to any code, "private" included - and the backend shares the data
    folder with the portal (N181). Refused as a damaged one is: the table in
    use stays - and with none, there is no data, which never blocks (N184)."""
    from app.countries.delegated import parse
    old = _first_good(server)
    bad = _foreign(parse(BODY.splitlines(keepends=True)), how)
    refresh._save(bad, "0" * 64, server.folder / refresh.TABLE)
    refresh._loaded_stamp = None                                              # as if another writer saved it
    server.said.clear()
    assert refresh.load() is True and countries.current() is old
    [(level, line)] = server.said
    assert level == "error" and "could not be read (" in line and line.endswith(") - it is not used")
    countries.install(None)                                                   # no table in use: none comes
    assert refresh.load() is False and countries.current() is None


def test_a_saved_head_that_is_not_an_object_is_refused(server):
    server.folder.mkdir()
    (server.folder / refresh.TABLE).write_bytes(b"[1, 2]\n")
    assert refresh.load() is False and countries.current() is None
    [(level, line)] = server.said
    assert level == "error" and "could not be read (ValueError) - it is not used" in line


def test_a_good_saved_table_is_still_read(server, monkeypatch):
    table = _first_good(server)
    monkeypatch.setattr(countries, "_table", None)
    refresh._loaded_stamp = None
    assert refresh.load() is True
    again = countries.current()
    assert again is not table and again.codes == table.codes and again.v6_last == table.v6_last
    assert countries.country_of("2.1.2.0/24") == "FR"


@pytest.mark.parametrize("how", DAMAGES)
def test_a_damaged_saved_table_is_refused_and_the_table_in_use_stays(server, how):
    old = _first_good(server)
    from app.countries.delegated import parse
    bad = _damaged(parse(BODY.splitlines(keepends=True)), how)
    refresh._save(bad, "0" * 64, server.folder / refresh.TABLE)
    refresh._loaded_stamp = None                                              # as if another writer saved it
    server.said.clear()
    assert refresh.load() is True and countries.current() is old
    [(level, line)] = server.said
    assert level == "error" and "could not be read (ValueError) - it is not used" in line


# --- chat 45, FX9: a saved table that is not one (the late python review's P6, N430), and the data's state
# --- while a daily step is held (the silent-failure review's Q1, N440) -----------------------------------
def _errors(server):
    return [line for level, line in server.said if level == "error"]


def _stamped(path, when):
    """The file's time set to `when`: each write a stamp of its own (a coarse clock may give two quick
    writes one time)."""
    ns = int(when.timestamp()) * 1_000_000_000
    os.utime(path, ns=(ns, ns))


def _save_foreign(server, how, when):
    from app.countries.delegated import parse
    path = server.folder / refresh.TABLE
    refresh._save(_foreign(parse(BODY.splitlines(keepends=True)), how), "0" * 64, path)
    _stamped(path, when)
    return path


def _reads(monkeypatch):
    """The paths the saved table is read from."""
    read, real = [], refresh._read
    monkeypatch.setattr(refresh, "_read", lambda path: read.append(path) or real(path))
    return read


def _refused(path, why="ValueError"):
    return f"country data: the saved table {path} could not be read ({why}) - it is not used"


def _still(path, why="ValueError"):
    return (f"country data: the saved table {path} is still the one that could not be read ({why}) - it is "
            "not used until it changes")


NONE = ("country data: there is none - the country check is skipped for every organisation until the "
        "registries' file is downloaded or imported (python -m app.countries import <file>)")


def test_a_saved_table_that_is_not_one_is_read_once_and_said_once_a_day(server, monkeypatch):
    """P6: another writer's table that parse() could not have made (the download off: nothing replaces it)
    is read once, not at every upkeep run (every 5 minutes); said at once, then about once a day - by the
    upkeep's run, the daily step not due; a changed file is read again, and a good one used."""
    from app.countries.delegated import parse
    old = _first_good(server)
    monkeypatch.setattr(settings, "COUNTRY_DOWNLOAD", "0")
    assert refresh.upkeep_step(NOW) is True                                 # the daily step: done for today
    path = _save_foreign(server, "a region's code", NOW + timedelta(minutes=1))
    read = _reads(monkeypatch)
    for minutes in range(5, 24 * 60, 5):                                    # a day of upkeep runs
        assert refresh.upkeep_step(NOW + timedelta(minutes=minutes)) is False
    assert len(read) == 1 and countries.current() is old
    assert _errors(server) == [_refused(path)]
    assert refresh.upkeep_step(NOW + timedelta(days=1)) is True             # the daily step: not a day yet
    assert refresh.upkeep_step(NOW + timedelta(days=1, minutes=5)) is False                # a day since
    assert _errors(server) == [_refused(path), _still(path)] and len(read) == 1
    refresh.upkeep_step(NOW + timedelta(days=1, minutes=10))
    assert len(_errors(server)) == 2
    _save_foreign(server, "a count below zero", NOW + timedelta(days=1, minutes=11))       # another bad one
    refresh.upkeep_step(NOW + timedelta(days=1, minutes=15))
    assert len(read) == 2 and _errors(server)[2:] == [_refused(path)] and countries.current() is old
    refresh._save(parse(NEW.splitlines(keepends=True)), None, path)                         # a good one
    _stamped(path, NOW + timedelta(days=1, minutes=16))
    refresh.upkeep_step(NOW + timedelta(days=1, minutes=20))
    assert len(read) == 3 and countries.country_of("2.1.2.0/24") == "IT" and len(_errors(server)) == 3


def test_a_saved_table_refused_at_the_start_is_said_again_at_the_first_run_only(server, monkeypatch):
    """The start (and the import command) refuse it with no time: the first upkeep run says it is still
    the one, then about once a day."""
    monkeypatch.setattr(settings, "COUNTRY_DOWNLOAD", "0")
    server.folder.mkdir()
    path = _save_foreign(server, "a region's code", NOW - timedelta(hours=1))
    read = _reads(monkeypatch)
    refresh.at_start()
    refresh.upkeep_step(NOW)
    refresh.upkeep_step(NOW + timedelta(minutes=5))
    assert _errors(server) == [_refused(path), _still(path), NONE] and len(read) == 1
    assert countries.current() is None


def test_a_saved_table_that_could_not_be_opened_is_read_at_the_next_run(server, monkeypatch):
    """A file another program holds (an OSError) is not remembered: a good table is not kept out until it
    changes."""
    _first_good(server)
    _a_restart(monkeypatch)
    path, real, failed = server.folder / refresh.TABLE, refresh._read, []

    def held_once(where):
        if not failed:
            failed.append(where)
            raise PermissionError(13, "the file is held by another program")
        return real(where)
    monkeypatch.setattr(refresh, "_read", held_once)
    assert refresh.load() is False and countries.current() is None
    assert refresh.load() is True and countries.country_of("2.1.2.0/24") == "FR"
    assert _errors(server) == [_refused(path, "PermissionError")]


def test_no_data_is_said_once_a_day_while_the_refresh_fails_every_hour(server, monkeypatch):
    """N440: the hourly retry of a failing refresh does not repeat N184's line - said at once, then about
    once a day."""
    monkeypatch.setattr(refresh, "_start_thread", lambda target: target())
    server.answers[refresh.SHA_URL] = urllib.error.URLError("down")
    for hours in range(24):
        assert refresh.upkeep_step(NOW + timedelta(hours=hours)) is True      # due an hour after each
    assert refresh.upkeep_step(NOW + timedelta(days=1)) is True
    assert [line for line in _errors(server) if line == NONE] == [NONE, NONE]
    assert len(_warnings(server)) == 2                                        # the refresh's, once a day


def test_a_new_state_of_the_data_is_said_at_once(server, monkeypatch):
    """N440: each state is news at once - an old file imported hours after "there is none" was said is
    said as old then."""
    monkeypatch.setattr(settings, "COUNTRY_DOWNLOAD", "0")
    first = datetime(2026, 11, 17, 18, 0, tzinfo=timezone.utc)
    refresh.daily(first)
    refresh.install_lines(BODY.splitlines(keepends=True), SHA)              # the sample: of 10 November
    refresh.daily(first + timedelta(hours=12))                              # 8 days old
    assert server.said == [("error", NONE), ("warning", "country data: the registries' file is from "
                                                        "2026-11-10, older than 7 days - still used")]


def test_a_held_daily_step_is_said_by_the_upkeep_with_the_state(server, monkeypatch):
    """N440 (the silent-failure review's Q1): a daily step held in its thread (a name lookup has no time
    limit) is said by the upkeep's runs once past HELD - at once, then about once a day - with the data's
    state, which the held step cannot say; a new state at once. The run that starts a step says nothing
    (the step does, after its refresh); a new step's hold is news at once."""
    from app.countries.delegated import parse
    steps = []
    monkeypatch.setattr(refresh, "_running", threading.Lock())
    monkeypatch.setattr(refresh, "_began", None, raising=False)
    monkeypatch.setattr(refresh, "_start_thread", steps.append)
    server.publish(BODY)
    held = ("country data: the daily step started at 2026-11-12 03:00 UTC has not ended - its download may "
            "be held (a name lookup has no time limit); no other daily step starts until it ends or the app "
            "restarts")

    def run(minutes):
        before = len(server.said)
        refresh.upkeep_step(NOW + timedelta(minutes=minutes))
        return server.said[before:]
    assert run(0) == [] and len(steps) == 1                                 # the step starts
    assert run(5) == [] and run(59) == []
    assert run(60) == [("error", held), ("error", NONE)]
    assert run(65) == [] and run(24 * 60) == []
    assert run(25 * 60) == [("error", held), ("error", NONE)]
    imported = parse(BODY.splitlines(keepends=True))
    imported.date = "20261101"                                              # an old file, in use meanwhile
    countries.install(imported)
    assert run(25 * 60 + 5) == [("warning", "country data: the registries' file is from 2026-11-01, older "
                                            "than 7 days - still used")]
    assert run(25 * 60 + 10) == [] and len(steps) == 1
    steps[0]()                                                              # it ends: the download in use
    assert countries.country_of("2.1.2.0/24") == "FR"
    assert run(26 * 60) == [] and len(steps) == 2                           # due again: a new step
    assert run(27 * 60) == [("error", held.replace("2026-11-12 03:00", "2026-11-13 05:00"))]


# --- the silent-failure review's F6 (FX19, N436): a value the switch does not know --------------------------
@pytest.mark.parametrize("value, on, unknown", [
    ("on", True, None), ("", True, None), (" Yes ", True, None), ("1", True, None), ("TRUE", True, None),
    ("off", False, None), (" OFF ", False, None), ("0", False, None), ("no", False, None),
    ("False", False, None),
    ("disabled", True, "disabled"), (" none ", True, "none"), ("of", True, "of")])
def test_the_switch_knows_on_and_off_and_takes_any_other_value_as_on(monkeypatch, value, on, unknown):
    """The switch takes on or off and their listed synonyms; any other value keeps the checks on (the safe
    side) and is named - for the start's line and the setting page."""
    monkeypatch.setattr(settings, "SIGN_IN_COUNTRIES", value)
    assert (refresh.enabled(), refresh.switch_unknown()) == (on, unknown)


SWITCH_UNKNOWN = ("country data: SIGN_IN_COUNTRIES is 'disabled', a value the switch does not know - it is "
                  "taken as on: each organisation's own setting applies (off, 0, false or no turns the "
                  "checks off)")


@pytest.mark.parametrize("value, said", [("disabled", [SWITCH_UNKNOWN]), ("off", []), ("on", [])])
def test_the_start_says_a_value_the_switch_does_not_know(server, started, monkeypatch, value, said):
    """An operator who sets SIGN_IN_COUNTRIES=disabled to end a lockout learns at the start that the checks
    are still on - before, the log said nothing (F6). Said once, by the app's real start."""
    monkeypatch.setattr(settings, "SIGN_IN_COUNTRIES", value)
    with started():
        pass
    assert [line for line in _errors(server) if "SIGN_IN_COUNTRIES" in line] == said


def test_a_daily_step_whose_thread_cannot_start_is_started_by_the_next_run(server, monkeypatch):
    """FX53 (found by fix run 3): a daily step whose thread cannot be started (the system's limit on
    threads) lets the lock go and is said: the next upkeep run starts it - before, no daily step ran again
    until the app restarted."""
    steps = []

    def start(target):
        if not steps:
            steps.append(None)
            raise RuntimeError("can't start new thread")
        steps.append(target)
    monkeypatch.setattr(refresh, "_running", threading.Lock())
    monkeypatch.setattr(refresh, "_began", None, raising=False)
    monkeypatch.setattr(refresh, "_start_thread", start)
    server.publish(BODY)
    try:
        first = refresh.upkeep_step(NOW)
    except RuntimeError:
        first = "raised"                                  # before: out of the step, the lock kept
    assert first is False                                               # no step: its thread did not start
    assert refresh.upkeep_step(NOW + timedelta(minutes=5)) is True and len(steps) == 2
    assert ("error", "country data: the daily step could not be started (RuntimeError) - the next upkeep run "
                     "tries again") in server.said
    steps[1]()                                                          # it runs: the download in use
    assert countries.country_of("2.1.2.0/24") == "FR"
