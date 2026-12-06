"""The directory sync's two older lines name an address masked, as every other line of the sync (Phase 8 -
S12's note (b) of chat 56). A rename it skipped and two accounts claiming one address logged the
directory's address - and the record's - whole and as they came: a person's address in the log, and a line
break in it wrote a second, forged line. mask() keeps only the characters an address can have (N2026).
On SQLite: the engine plays no part."""
import app.db.base as base
from app.integrations import directory_sync
from app.tests.nul_cases import _org, logged_by


def _row(did: str, email: str) -> dict:
    """A directory's record in the common shape map_fn gives (directory_sync.py)."""
    return {"directory_id": did, "email": email, "full_name": "Pat Person", "department": "IT",
            "job_title": "Engineer", "office_location": "HQ", "seniority_level": None, "enabled": True}


def _run(tid: str, rows: list[dict]):
    lines, listening = logged_by(directory_sync)
    with base.SessionLocal() as db, listening:
        out = directory_sync.upsert_roster_from_directory(db, tid, rows, lambda d: d, "tester", "sync_entra",
                                                          "entra")
    return out, lines


def test_a_rename_it_skipped_names_both_addresses_masked(fresh_db, dev_mail):
    tid, _, _ = _org()
    _run(tid, [_row("u1", "old.name@corp.example"), _row("u2", "taken.name@corp.example")])
    out, lines = _run(tid, [_row("u1", "taken.name@corp.example"), _row("u2", "taken.name@corp.example")])
    assert out["conflicts"] == 1
    assert lines == [f"directory rename of o***@corp.example to t***@corp.example skipped in tenant {tid}: "
                     "that address already belongs to another record"]


def test_two_accounts_claiming_one_address_name_it_masked(fresh_db, dev_mail):
    tid, _, _ = _org()
    _run(tid, [_row("a1", "shared.box@corp.example")])
    out, lines = _run(tid, [_row("b1", "shared.box@corp.example"), _row("a1", "shared.box@corp.example")])
    assert out["conflicts"] == 1
    assert lines == [f"two entra accounts claim s***@corp.example in tenant {tid}; record left as is"]
