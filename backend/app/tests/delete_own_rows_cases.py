"""Manage's delete of a person and of a campaign takes its own organisation's rows and no other's (Phase 9c,
I-b - the last check's py-1: the organisation became a term no index is searched by in these statements,
db/narrowed.py; design calls N3725, N3726), shared by the SQLite tests (test_delete_own_rows.py) and
test_postgres.py. Each case makes its own organisations and looks at its own rows alone, so it also runs on a
database other tests share (Postgres's).

* What goes is everything of the person, or of the campaign; what stays is everything else: the colleagues'
  and the other campaigns' rows, and the whole of another organisation.
* Another organisation's person or campaign, asked for by its id under one's own organisation, is not found.
* A row of Beta's that names Acme's person or campaign - no route writes such a row - is not Acme's to take:
  the statement passes it by, the foreign key then keeps the person (or the campaign) it refers to, and the
  whole delete is undone. A statement that had lost its organisation would answer 200 with Beta's row gone.
"""
from __future__ import annotations

import re

from fastapi.testclient import TestClient
from sqlalchemy import event, select

import app.db.base as base
from app.db import models as m
from app.main import app
from app.tests.local_runs import organisation, person, sent_run, signed_in

EVENT, TARGET = m.InteractionEvent, m.CampaignTarget
RISK, SCORE = m.CampaignScoreRow, m.EmployeeScoreRow
OF_PERSON, OF_CAMPAIGN = (EVENT, TARGET, RISK, SCORE), (EVENT, TARGET, RISK)
EVERY = (*OF_PERSON, m.SimMessage, m.SimRun, m.AIDraft, m.Employee, m.Campaign)


def _row(table, tid: str, campaign_id: str, who: str):
    """A row of `table`, of the organisation `tid`, that names this campaign and this person."""
    return {
        EVENT: lambda: EVENT(campaign_id=campaign_id, event_type=m.EventType.clicked),
        TARGET: lambda: TARGET(campaign_id=campaign_id, effective_tier=2,
                               assigned_vector=m.AttackVector.credential_harvest),
        RISK: lambda: RISK(campaign_id=campaign_id, compromise_depth=15, campaign_risk_severity=19.5,
                           campaign_risk_susceptibility=18, penetration_ratio=0.2, reasons=[]),
        SCORE: lambda: SCORE(hrs=19.5, hrs_band="Guarded", susceptibility_index=18, org_risk=19.5),
    }[table](), {"tenant_id": tid, "employee_id": who}


def _store(table, tid: str, campaign_id: str, who: str) -> str:
    row, of = _row(table, tid, campaign_id, who)
    for column, value in of.items():
        setattr(row, column, value)
    with base.SessionLocal() as s:
        s.add(row)
        s.commit()
        return row.id


def _names(column: str, one: str):
    """Whether a row is `one` itself - the person, the campaign - or names it in `column`."""
    return lambda row: one in (getattr(row, column, None), getattr(row, "id", None))


class Organisation:
    """An organisation with an operator signed in, Ann and Bob, and two sent runs of both - every table the
    deletes write holding a row of each of them in each run."""

    def __init__(self, name: str):
        self.tid = organisation(name)
        self.auth, _ = signed_in(self.tid, "operator")
        self.ann, self.bob = person(self.tid, "Ann Lee"), person(self.tid, "Bob Ray")
        client = TestClient(app)
        self.run, self.other = (sent_run(client, self.tid, self.auth, [self.ann, self.bob])["id"]
                                for _ in range(2))
        for who in (self.ann, self.bob):
            for run in (self.run, self.other):
                _store(EVENT, self.tid, run, who)
                _store(RISK, self.tid, run, who)
            _store(SCORE, self.tid, self.run, who)

    def delete(self, what: str, which: str):
        """Manage's delete under this organisation, by its operator: the answer - a 500 is one to compare."""
        client = TestClient(app, raise_server_exceptions=False)
        return client.delete(f"/api/v1/tenants/{self.tid}/manage/{what}/{which}", headers=self.auth)

    def rows(self, but=lambda row: False) -> dict:
        """What is stored of the organisation, by table: the ids - without the rows `but` picks."""
        with base.SessionLocal() as s:
            return {t.__tablename__: sorted(str(getattr(row, "id", None) or row.campaign_id) for row in
                                            s.scalars(select(t).where(t.tenant_id == self.tid))
                                            if not but(row)) for t in EVERY}


def a_persons_delete_takes_theirs_and_nothing_else():
    acme, beta = Organisation("Acme (I-b: a person)"), Organisation("Beta (I-b: a person)")
    stays, betas = acme.rows(but=_names("employee_id", acme.ann)), beta.rows()
    r = acme.delete("employees", acme.ann)
    assert (r.status_code, r.json()) == (200, {"deleted": acme.ann})
    assert acme.rows() == stays
    assert {table: len(ids) for table, ids in stays.items()} == {
        "interaction_events": 4, "campaign_targets": 2, "campaign_scores": 2, "employee_scores": 1,
        "sim_messages": 2, "sim_runs": 2, "ai_drafts": 2, "employees": 1, "campaigns": 2}
    assert beta.rows() == betas


def a_campaigns_delete_takes_its_own_and_nothing_else():
    acme, beta = Organisation("Acme (I-b: a campaign)"), Organisation("Beta (I-b: a campaign)")
    stays, betas = acme.rows(but=_names("campaign_id", acme.run)), beta.rows()
    r = acme.delete("campaigns", acme.run)
    assert (r.status_code, r.json()["deleted"]) == (200, acme.run)
    assert acme.rows() == stays
    assert {table: len(ids) for table, ids in stays.items()} == {
        "interaction_events": 4, "campaign_targets": 2, "campaign_scores": 2, "employee_scores": 2,
        "sim_messages": 2, "sim_runs": 1, "ai_drafts": 1, "employees": 2, "campaigns": 1}
    assert beta.rows() == betas


def another_organisations_person_and_campaign_are_not_found():
    """By their id, under Beta: with everything of theirs on record, and with nothing at all - a person and a
    campaign no foreign key would keep."""
    acme, beta = Organisation("Acme (I-b: asked by Beta)"), Organisation("Beta (I-b: asks for Acme's)")
    alone = person(acme.tid, "Cy Dunn")
    with base.SessionLocal() as s:
        empty = m.Campaign(tenant_id=acme.tid, name="Empty", tier=1, attack_vector=m.AttackVector.link_only)
        s.add(empty)
        s.commit()
        nobodys = empty.id
    before = acme.rows(), beta.rows()
    for what, which, said in (("employees", acme.ann, "employee not found"),
                              ("employees", alone, "employee not found"),
                              ("campaigns", acme.run, "campaign not found"),
                              ("campaigns", nobodys, "campaign not found")):
        r = beta.delete(what, which)
        assert (r.status_code, r.json()) == (404, {"detail": said}), (what, r.text)
    assert (acme.rows(), beta.rows()) == before


def every_delete_names_the_organisation_and_answers_no_row():
    """The DELETEs as the driver is given them: each names the organisation - on SQLite, but for the person's
    and the campaign's own row, which goes by its id, as no term an index is searched by (db/narrowed.py), on
    Postgres plainly - and none asks for the rows it took (RETURNING), which the ORM adds to a condition it
    cannot work out itself."""
    acme = Organisation("Acme (I-b: the statements)")
    sent = []

    def before(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("DELETE"):
            values = parameters.values() if isinstance(parameters, dict) else parameters
            sent.append((re.sub(r"%\(\w+\)s", "?", statement), tuple(values)))
    event.listen(base.engine, "before_cursor_execute", before)
    try:
        assert acme.delete("employees", acme.ann).status_code == 200
        assert acme.delete("campaigns", acme.run).status_code == 200
    finally:
        event.remove(base.engine, "before_cursor_execute", before)

    def said(table, column, which):
        plus = "+" if base.engine.dialect.name == "sqlite" and column != "id" else ""
        return (f"DELETE FROM {table} WHERE {plus}{table}.tenant_id = ? AND {table}.{column} = ?",
                (acme.tid, which))
    want = [*(said(table.__tablename__, "employee_id", acme.ann) for table in OF_PERSON),
            said("employees", "id", acme.ann),
            *(said(table.__tablename__, "campaign_id", acme.run) for table in OF_CAMPAIGN),
            said("campaigns", "id", acme.run)]
    assert sent == want, sent


def _betas_row_stays(what: str, table) -> None:
    acme, beta = Organisation(f"Acme (I-b: {what})"), Organisation(f"Beta (I-b: {what})")
    if what == "employees":
        which, named = acme.ann, (beta.run, acme.ann)
    else:
        which, named = acme.run, (acme.run, beta.ann)
    row = _store(table, beta.tid, *named)
    before = acme.rows(), beta.rows()
    r = acme.delete(what, which)
    with base.SessionLocal() as s:
        assert s.get(table, row) is not None, f"{table.__tablename__}: Beta's row went ({r.status_code})"
    assert (r.status_code, (acme.rows(), beta.rows())) == (500, before)


def a_row_of_betas_that_names_acmes_person_is_never_taken(table) -> None:
    _betas_row_stays("employees", table)


def a_row_of_betas_that_names_acmes_campaign_is_never_taken(table) -> None:
    _betas_row_stays("campaigns", table)


CASES = [a_persons_delete_takes_theirs_and_nothing_else,
         a_campaigns_delete_takes_its_own_and_nothing_else,
         another_organisations_person_and_campaign_are_not_found,
         every_delete_names_the_organisation_and_answers_no_row]
NAMED = [(a_row_of_betas_that_names_acmes_person_is_never_taken, table) for table in OF_PERSON] + [
    (a_row_of_betas_that_names_acmes_campaign_is_never_taken, table) for table in OF_CAMPAIGN]
IDS = [f"{'person' if case is NAMED[0][0] else 'campaign'}-{table.__tablename__}" for case, table in NAMED]
