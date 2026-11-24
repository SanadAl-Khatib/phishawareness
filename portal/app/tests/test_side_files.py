"""FX118 (a), the portal's twin: the test that looks for copies left behind passes by the EMPTY
file a busy Windows machine's scanner shows for a moment after a deletion (side_files) - and
still finds every copy and half-made copy of the rotation's own. The run below plays that
scanner: after each file the test deletes, an empty file of its name in capitals plus ".tmp" -
still there when the test looks, as it was in FX118's run."""
from pathlib import Path

import pytest

from app.tests import test_key_rotation as rotation
from app.tests.side_files import passing
from app.tests.test_key_rotation import keys  # noqa: F401  (fixture)

SEEN = ["REKEY.DB.PRE-ROTATION-20261124T134814893266Z.BAK.tmp",   # FX118: beside the copy just deleted
        "REKEY.DB-SHM.tmp", "REKEY.DB-WAL.tmp", "PORTAL.DB-SHM.tmp", "PORTAL.DB-WAL.tmp"]
# another stamp: Windows ignores case, so "<COPY>.tmp" and the copy's own "<copy>.tmp" are one name
STAMP = "20261124T191134686711Z"
OURS = [f"rekey.db.pre-rotation-{STAMP}.bak", f"rekey.db.pre-rotation-{STAMP}.bak.tmp",
        f"rekey.db.pre-rotation-{STAMP}.bak.tmp-journal"]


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


def test_the_scanners_file_is_told_from_every_file_the_rotation_makes():
    assert [n for n in SEEN if not passing(n)] == []
    assert [n for n in OURS if passing(n)] == []


def test_the_copy_check_passes_it_by_and_still_finds_the_rotations_own(tmp_path):
    for name in ["rekey.db", *SEEN, *OURS]:
        (tmp_path / name).write_bytes(b"")
    assert rotation._copies_left(tmp_path) == sorted(OURS)


def test_a_copy_removed_after_a_failed_compaction_with_the_scanner_at_work(
        tmp_path, keys, monkeypatch, capsys, scanner):  # noqa: F811
    rotation.test_a_database_that_cannot_be_compacted_is_reported_and_the_copy_removed(
        tmp_path, None, monkeypatch, capsys)
    assert [p.name.endswith(".BAK.tmp") for p in scanner if p.exists()] == [True]
