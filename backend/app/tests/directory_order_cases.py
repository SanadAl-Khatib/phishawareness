"""A directory sync writes the roster together, and an address that changes hands still changes them in the
order of the directory's list (out-3 of the check of the fixes; design call N3865) - shared by
test_directory_sync_holds_the_lock_briefly.py and test_postgres.py, whose unique indexes the order is for."""
from __future__ import annotations

import uuid

import app.db.base as base
from app.db import models as m
from app.integrations import directory_sync


def organisation() -> str:
    with base.SessionLocal() as s:
        t = m.Tenant(name=f"Directory {uuid.uuid4().hex[:6]}")
        s.add(t)
        s.commit()
        return t.id


def person(did, address, name=None, enabled=True) -> dict:
    return {"directory_id": did, "email": address, "full_name": name or address, "department": "IT",
            "job_title": "Clerk", "office_location": None, "seniority_level": "Staff", "enabled": enabled}


def sync(tid: str, *people: dict, source: str = "entra", takeover: bool = False) -> dict:
    with base.SessionLocal() as s:
        return directory_sync.upsert_roster_from_directory(
            s, tid, list(people), dict, f"{source}-sync", f"sync_{source}", source, takeover=takeover)


def roster(tid: str) -> dict:
    """{directory id: (address, name, active)}"""
    with base.SessionLocal() as s:
        return {e.directory_id: (e.email, e.full_name, e.active)
                for e in s.query(m.Employee).filter_by(tenant_id=tid)}


def an_address_set_free_is_taken_by_somebody_new():
    """The insert of the new person comes first in one flush, the change that frees their address after it."""
    tid = organisation()
    sync(tid, person("1", "a@x.test", "Ann"))
    out = sync(tid, person("1", "ann@x.test", "Ann"), person("2", "a@x.test", "Abe"),
               person("3", "c@x.test"))
    assert (out["renamed"], out["created"], out["conflicts"]) == (1, 2, 0)
    assert roster(tid) == {"entra:1": ("ann@x.test", "Ann", True), "entra:2": ("a@x.test", "Abe", True),
                           "entra:3": ("c@x.test", "c@x.test", True)}


def addresses_move_along_a_chain():
    """Each takes the one the person before has just left; the last frees one for a newcomer."""
    tid = organisation()
    sync(tid, *(person(str(n), f"p{n}@x.test", f"P{n}") for n in range(1, 5)))
    out = sync(tid, person("4", "last@x.test", "P4"), person("3", "p4@x.test", "P3"),
               person("2", "p3@x.test", "P2"), person("1", "p2@x.test", "P1"),
               person("9", "p1@x.test", "New"))
    assert (out["renamed"], out["created"], out["conflicts"]) == (4, 1, 0)
    assert {did: row[0] for did, row in roster(tid).items()} == {
        "entra:4": "last@x.test", "entra:3": "p4@x.test", "entra:2": "p3@x.test", "entra:1": "p2@x.test",
        "entra:9": "p1@x.test"}


def an_address_not_free_yet_is_a_conflict_as_before():
    """In the other order the address is still somebody's when it is asked for: left as it is, and said."""
    tid = organisation()
    sync(tid, person("1", "a@x.test"), person("2", "b@x.test"))
    out = sync(tid, person("1", "b@x.test"), person("2", "c@x.test"))
    assert (out["renamed"], out["conflicts"]) == (1, 1)
    assert {did: row[0] for did, row in roster(tid).items()} == {"entra:1": "a@x.test",
                                                                 "entra:2": "c@x.test"}


def an_account_made_again_and_the_other_directorys_people():
    """A new id for a known address, whose old one is gone; and every record of the directory used before."""
    tid = organisation()
    sync(tid, person("old", "a@x.test"), person("2", "b@x.test"))
    sync(tid, person("new", "a@x.test"), person("2", "b@x.test"), person("3", "d@x.test"))
    assert set(roster(tid)) == {"entra:new", "entra:2", "entra:3"}
    sync(tid, person("7", "a@x.test"), person("8", "b@x.test"), person("9", "d@x.test"), source="ldap",
         takeover=True)
    assert {did: row[0] for did, row in roster(tid).items()} == {
        "ldap:7": "a@x.test", "ldap:8": "b@x.test", "ldap:9": "d@x.test"}


CASES = [an_address_set_free_is_taken_by_somebody_new, addresses_move_along_a_chain,
         an_address_not_free_yet_is_a_conflict_as_before,
         an_account_made_again_and_the_other_directorys_people]
