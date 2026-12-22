"""Phase 9c, chat 72 - when a local run is a department viewer's, on either database
(test_local_run_departments.py and test_postgres.py run these: the choice is the database's).
GATE1_PHASE9C.md, the user's approved text: a department viewer sees a run's campaign "when it reached their
department - its name, figures and scores - never its draft, messages or inbox". Its targets are written when
it is made, so until its send it was theirs too early (the manager's item 5; design call N3646).
"""
from __future__ import annotations

from datetime import datetime, timezone

import app.db.base as base
from app.db import models as m
from app.tests.local_runs import draft, make_run, organisation, person, runs_path, send, signed_in

RUN, AUTUMN = "Payslip check", "Autumn drill"


class Acme:
    """An organisation with a GoPhish-like campaign, "Autumn drill", of its one Sales person and one Finance
    person, and the accounts that read it."""

    def __init__(self, client, name="Acme"):
        self.client, self.tid = client, organisation(name)
        self.ann = person(self.tid, "Ann Lee", department="Finance")
        self.sal = person(self.tid, "Sal Moss", department="Sales")
        with base.SessionLocal() as s:
            autumn = m.Campaign(tenant_id=self.tid, name=AUTUMN, tier=1, status=m.CampaignStatus.completed,
                                attack_vector=m.AttackVector.link_only)
            s.add(autumn)
            s.flush()
            self.autumn = autumn.id
            for who in (self.ann, self.sal):
                s.add(m.CampaignTarget(tenant_id=self.tid, campaign_id=autumn.id, employee_id=who,
                                       assigned_vector=m.AttackVector.link_only, effective_tier=1))
                s.add(m.InteractionEvent(tenant_id=self.tid, campaign_id=autumn.id, employee_id=who,
                                         event_type=m.EventType.clicked))
            s.commit()
        self.managers = {role: signed_in(None if role == "super_admin" else self.tid, role)[0]
                         for role in ("operator", "org_admin", "super_admin")}
        self.viewers = {dept: signed_in(self.tid, "dept_viewer", department_scope=dept)[0]
                        for dept in ("Finance", "Sales")}
        self.operator = self.managers["operator"]

    def make(self, name=RUN, people=None) -> str:
        """A run of Finance's Ann - made, its draft approved, not sent: its id."""
        run_id = make_run(self.client, self.tid, self.operator, people or [self.ann], name=name)["id"]
        draft(run_id)
        return run_id

    def send(self, run_id):
        assert send(self.client, self.tid, run_id, self.operator).status_code == 200

    def end(self, run_id, how):
        r = self.client.post(runs_path(self.tid, f"/{run_id}/{how}"), headers=self.operator)
        assert r.status_code == 200, r.text

    def get(self, path, auth):
        r = self.client.get(f"/api/v1/tenants/{self.tid}/{path}", headers=auth)
        assert r.status_code == 200, (path, r.text)
        return r

    def listed(self, auth) -> tuple[list, list, int]:
        """The campaigns' names in the Overview's list - Campaign alerts read it too - and in Manage's, and
        the Overview's count of them."""
        return (sorted(c["name"] for c in self.get("dashboard/campaigns", auth).json()),
                sorted(c["name"] for c in self.get("manage/campaigns", auth).json()),
                self.get("dashboard/summary", auth).json()["campaigns"])


def _said(*names):
    return sorted(names), sorted(names), len(names)


def a_run_is_a_departments_from_its_send(client, how):
    """Before the send - drafted and approved too - Finance's viewer is served "Autumn drill" alone; from the
    send on the run too, running and once ended (`how`); Sales' viewer never; every manager all along."""
    acme = Acme(client)
    run_id = acme.make()

    def seen():
        return ({dept: acme.listed(auth) for dept, auth in acme.viewers.items()},
                {role: acme.listed(auth) for role, auth in acme.managers.items()})

    every = dict.fromkeys(acme.managers, _said(AUTUMN, RUN))
    assert seen() == ({"Finance": _said(AUTUMN), "Sales": _said(AUTUMN)}, every)
    acme.send(run_id)
    theirs = {"Finance": _said(AUTUMN, RUN), "Sales": _said(AUTUMN)}
    assert seen() == (theirs, every)
    acme.end(run_id, how)
    assert seen() == (theirs, every)


def a_run_never_sent_is_no_departments_whatever_its_status_says(client):
    """The run's own row is asked for its send (sim_runs.sent_at), never the campaign's status, which says
    "running" or "halted" for a run that reached nobody only when written by hand."""
    acme = Acme(client)
    run_id = acme.make()
    for status in m.CampaignStatus:
        with base.SessionLocal() as s:
            s.get(m.Campaign, run_id).status = status
            s.get(m.SimRun, run_id).halted_at = (datetime.now(timezone.utc) if status.value == "halted"
                                                 else None)
            s.commit()
        assert acme.listed(acme.viewers["Finance"]) == _said(AUTUMN), status
        assert acme.listed(acme.operator) == _said(AUTUMN, RUN), status
