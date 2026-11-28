"""FX118 (a): the tests that look for copies left behind pass by the EMPTY file a busy Windows
machine's scanner shows for a moment after a deletion (side_files) - and still find every copy
and half-made copy of the tools' own. The runs below play that scanner: after each file the
test deletes, an empty file of its name in capitals plus ".tmp" - still there when the test
looks, as it was in FX118's run."""
from pathlib import Path

import pytest

from app.tests import test_key_rotation as rotation
from app.tests import test_local_secrets as secrets
from app.tests import test_migrate as migrate
from app.tests.side_files import passing
from app.tests.test_key_rotation import keys  # noqa: F401  (fixture)
from app.tests.test_local_secrets import _real_files_untouched, install  # noqa: F401  (fixtures)

SEEN = ["REKEY.DB.PRE-ROTATION-20261124T134814893266Z.BAK.tmp",   # FX118: beside the copy just deleted
        "APP.DB-SHM.tmp",                                          # FX54
        "FRESH.DB-SHM.tmp", "REKEY.DB-WAL.tmp", "BACKEND.DB-SHM.tmp", "PORTAL.DB-WAL.tmp",
        "APP.DB.PRE-B6C7D8E9F0A1.BAK-SHM.tmp"]
# another stamp: Windows ignores case, so "<COPY>.tmp" and the copy's own "<copy>.tmp" are one name
STAMP = "20261124T191134686711Z"
OURS = [f"rekey.db.pre-rotation-{STAMP}.bak", f"rekey.db.pre-rotation-{STAMP}.bak.tmp",
        f"rekey.db.pre-rotation-{STAMP}.bak.tmp-journal", ".backend.env.0a1b2c3d.tmp",
        ".portal.env.0a1b2c3d.tmp"]


@pytest.fixture
def scanner(monkeypatch):
    """After each file this process deletes, the scanner's empty file beside it - kept."""
    shown = []
    real = Path.unlink

    def unlink(self, missing_ok=False):
        there = self.exists()
        real(self, missing_ok=missing_ok)
        if there:
            shown.append(self.with_name(self.name.upper() + ".tmp"))
            shown[-1].write_bytes(b"")
    monkeypatch.setattr(Path, "unlink", unlink)
    return shown


def test_the_scanners_file_is_told_from_every_file_the_tools_make():
    assert [n for n in SEEN if not passing(n)] == []
    assert [n for n in OURS if passing(n)] == []


def test_the_copy_checks_pass_it_by_and_still_find_the_tools_own(tmp_path):
    for name in ["rekey.db", *SEEN, *OURS]:
        (tmp_path / name).write_bytes(b"")
    assert rotation._copies_left(tmp_path) == sorted(OURS)
    assert secrets._copies(tmp_path) == sorted(OURS)


def test_a_copy_removed_after_a_failed_compaction_with_the_scanner_at_work(
        tmp_path, keys, monkeypatch, capsys, scanner):  # noqa: F811
    rotation.test_a_database_that_cannot_be_compacted_is_reported_and_the_copy_removed(
        tmp_path, None, monkeypatch, capsys)
    assert [p.name.endswith(".BAK.tmp") for p in scanner if p.exists()] == [True]


def test_an_interrupted_copy_with_the_scanner_at_work(tmp_path, monkeypatch, scanner):
    migrate.test_an_interrupted_copy_is_never_taken_for_a_good_one(tmp_path, monkeypatch)
    assert [p.name.endswith(".BAK.TMP.tmp") for p in scanner if p.exists()] == [True]


def test_the_development_keys_moved_with_the_scanner_at_work(install, monkeypatch):  # noqa: F811
    """The rotation runs in a child process: SQLite deletes its database's -shm there."""
    real = secrets.gen._reencrypt
    shown = []

    def then_the_scanner(app, values):
        outcome = real(app, values)
        shown.append(install.path / (f"{app.name}.db-shm".upper() + ".tmp"))
        shown[-1].write_bytes(b"")
        return outcome
    monkeypatch.setattr(secrets.gen, "_reencrypt", then_the_scanner)
    secrets.test_secrets_under_the_development_keys_are_moved_to_the_new_ones(install)
    assert sorted(p.name for p in shown if p.exists()) == ["BACKEND.DB-SHM.tmp", "PORTAL.DB-SHM.tmp"]
