"""FX123 (F1): the tests that list a folder whole right after a deletion or a replace pass by the
EMPTY file a busy Windows machine's scanner shows for a moment beside a file just deleted
(side_files, FX118) - and still see every file the code under test leaves. The runs below play
that scanner: after each file the test deletes - or replaces with another - an empty file of its
name in capitals plus ".tmp", still there when the test looks."""
import os
from pathlib import Path

import pytest

from app.countries import refresh
from app.tests import test_country_refresh as country_refresh
from app.tests import test_key_rotation as rotation
from app.tests import test_local_secrets as secrets
from app.tests.side_files import names
from app.tests.test_country_refresh import server  # noqa: F401  (fixture)
from app.tests.test_local_secrets import _real_files_untouched, install  # noqa: F401  (fixtures)

BAD = {case[0]: case                                                   # its four cases, by their first value
       for mark in country_refresh.test_a_bad_new_file_keeps_the_old_table_with_a_warning.pytestmark
       if mark.name == "parametrize" for case in mark.args[1]}


@pytest.fixture
def scanner(monkeypatch):
    """After each file this process deletes, or replaces with another, the scanner's empty file
    beside it - kept."""
    shown = []
    real_unlink, real_replace = Path.unlink, os.replace

    def show(path):
        shown.append(path.with_name(path.name.upper() + ".tmp"))
        shown[-1].write_bytes(b"")

    def unlink(self, missing_ok=False):
        there = self.exists()
        real_unlink(self, missing_ok=missing_ok)
        if there:
            show(self)

    def replace(src, dst, **kw):
        there = Path(dst).exists()
        real_replace(src, dst, **kw)
        if there:                                     # the file replaced is deleted
            show(Path(dst))
    monkeypatch.setattr(Path, "unlink", unlink)
    monkeypatch.setattr(os, "replace", replace)
    return shown


def _shown(scanner, folder):
    """The scanner's files still in `folder`."""
    return sorted({p.name for p in scanner if p.parent == folder and p.exists()})


def _part(pid):
    """The scanner's name for a deleted download of process `pid`."""
    return refresh.PART.format(pid=pid).upper() + ".tmp"


def test_names_leave_out_the_scanners_files_and_nothing_else(tmp_path):
    """Sorted as Python sorts, not in the folder's order ("README.txt" comes first, not after "n")."""
    ours = ["countries.table", "nro-delegated-stats.4242.part", "countries.table.4242.new", "notes.txt",
            "README.txt", "broken.db", "broken.db.pre-rotation-1.bak.tmp", "backend.env",
            ".backend.env.0a1b2c3d.tmp"]
    theirs = ["NRO-DELEGATED-STATS.4242.PART.tmp", "COUNTRIES.TABLE.tmp", "COUNTRIES.TABLE.4242.NEW.tmp",
              "BROKEN.DB.PRE-ROTATION-1.BAK.TMP.tmp", "BACKEND.ENV.tmp", ".BACKEND.ENV.0A1B2C3D.TMP.tmp"]
    for name in [*ours, *theirs]:
        (tmp_path / name).write_bytes(b"")
    assert names(tmp_path) == sorted(ours)


# --- the registries' file: the refresh deletes its download, replaces the table, clears leftovers ----------
def test_a_new_file_saved_with_the_scanner_at_work(server, scanner):  # noqa: F811
    country_refresh.test_a_new_file_is_checked_saved_and_used(server)
    assert _shown(scanner, server.folder) == [_part(os.getpid())]


@pytest.mark.parametrize("why", sorted(BAD))
def test_a_bad_new_file_with_the_scanner_at_work(server, scanner, why):  # noqa: F811
    country_refresh.test_a_bad_new_file_keeps_the_old_table_with_a_warning(server, *BAD[why])
    assert _shown(scanner, server.folder) == [_part(os.getpid())]


def test_a_file_past_the_size_cap_with_the_scanner_at_work(server, monkeypatch, scanner):  # noqa: F811
    country_refresh.test_a_file_past_the_size_cap_is_not_read(server, monkeypatch)
    assert _shown(scanner, server.folder) == [_part(os.getpid())]


def test_a_dripped_download_with_the_scanner_at_work(server, monkeypatch, scanner):  # noqa: F811
    country_refresh.test_a_dripped_download_ends_at_the_deadline(server, monkeypatch)
    assert _shown(scanner, server.folder) == [_part(os.getpid())]


def test_two_processes_downloads_with_the_scanner_at_work(server, monkeypatch, scanner):  # noqa: F811
    pid = os.getpid()                                 # the test plays another process (4242) after its own
    country_refresh.test_the_download_and_the_new_table_are_named_by_the_process(server, monkeypatch)
    assert _shown(scanner, server.folder) == sorted([_part(pid), _part(4242), refresh.TABLE.upper() + ".tmp"])


def test_leftovers_cleared_with_the_scanner_at_work(server, monkeypatch, scanner):  # noqa: F811
    country_refresh.test_the_daily_step_removes_leftovers_older_than_a_day(server, monkeypatch)
    assert _shown(scanner, server.folder) == [
        "COUNTRIES.TABLE.4242.NEW.tmp", "COUNTRIES.TABLE.NEW.tmp", "NRO-DELEGATED-STATS.4242.PART.tmp",
        "NRO-DELEGATED-STATS.PART.tmp"]


# --- a copy that fails: copy_sqlite deletes its half-made file ---------------------------------------------
def test_a_failed_copy_with_the_scanner_at_work(tmp_path, monkeypatch, scanner):
    rotation.test_a_failed_copy_leaves_no_half_written_file(tmp_path, monkeypatch)
    assert _shown(scanner, tmp_path) == ["BROKEN.DB.PRE-ROTATION-1.BAK.TMP.tmp"]


# --- the local keys: each .env is replaced by its second write ---------------------------------------------
def test_a_fresh_install_with_the_scanner_at_work(install, capsys, scanner):  # noqa: F811
    secrets.test_a_fresh_install_gets_strong_keys_of_its_own(install, capsys)
    assert _shown(scanner, install.path) == ["BACKEND.ENV.tmp", "PORTAL.ENV.tmp"]


def test_a_private_folder_not_kept_is_seen_with_the_scanner_at_work(install, monkeypatch, capsys,  # noqa: F811
                                                                    scanner):
    """That check proves the emptied private folders were KEPT: the scanner's file beside a replaced
    .env must not pass it. With the hold undone no folder is kept, and the check must fail."""
    monkeypatch.setattr(secrets, "_held", lambda real, held, in_use: real)     # nothing is held
    with pytest.raises(AssertionError, match=r"assert \[\] != \[\]"):
        secrets.test_a_private_folder_held_open_does_not_fail_a_written_file(install, monkeypatch, capsys)
    assert _shown(scanner, install.path) == ["BACKEND.ENV.tmp", "PORTAL.ENV.tmp"]
