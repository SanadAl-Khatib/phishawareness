"""Phase 9c, chat 72 - a department viewer sees a local run once it reached their department: from its send,
not from its create (GATE1_PHASE9C.md's Tenancy and 4.7; the manager's item 5; design call N3646) - through
the real routes, by role. The run's own routes refuse a department viewer whatever the run (decision 42):
their tests hold that.
"""
import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.db import models as m
from app.main import app
from app.tests import local_run_department_cases as cases
from app.tests.local_runs import person, reads


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


@pytest.mark.parametrize("how", ["halt", "complete"])
def test_a_run_is_a_departments_from_its_send(client, how):
    cases.a_run_is_a_departments_from_its_send(client, how)


def test_a_run_never_sent_is_no_departments_whatever_its_status_says(client):
    cases.a_run_never_sent_is_no_departments_whatever_its_status_says(client)


def _everything_a_viewer_reads(acme, auth) -> list[str]:
    """The text of every answer a department viewer may read in the organisation."""
    paths = ["dashboard/summary", "dashboard/departments", "dashboard/campaigns", "dashboard/employees",
             "dashboard/trend", "manage/campaigns", "manage/export/employees.csv", "scoring/model"]
    for row in acme.get("dashboard/employees", auth).json():
        page = f"dashboard/employees/{row['employee_id']}"
        paths += [page, f"{page}/trend", f"{page}/explanation", f"{page}/explanation?as_of_days=30"]
    return [acme.get(path, auth).text for path in paths]


def test_no_answer_names_a_run_before_it_reached_them(client):
    """Every read a department viewer has, after a Recompute: before the send none of Finance's names the run,
    by its name or its id; after it the lists do, and the page of Ann, who was only sent it (her explanation).
    Sales' never do."""
    acme = cases.Acme(client)
    run_id = acme.make()
    recompute = f"/api/v1/tenants/{acme.tid}/recompute"

    def naming(dept):
        assert client.post(recompute, headers=acme.operator).status_code == 200
        texts = _everything_a_viewer_reads(acme, acme.viewers[dept])
        assert len(texts) == 12                               # the eight, and one person of theirs
        assert any(cases.AUTUMN in t for t in texts)
        return sum(cases.RUN in t or run_id in t for t in texts)

    assert (naming("Finance"), naming("Sales")) == (0, 0)
    acme.send(run_id)
    assert (naming("Finance"), naming("Sales")) == (4, 0)     # two lists, her explanation today and at +30


def test_a_mark_of_campaign_alerts_naming_an_unsent_run_stores_nothing(client):
    """Campaign alerts' "seen" of a run that did not reach them is passed over in silence, as any campaign
    that is not theirs; after the send it is stored."""
    acme = cases.Acme(client)
    run_id = acme.make()
    seen = {"campaigns": [{"campaign_id": c, "submitted": 0} for c in (run_id, acme.autumn)],
            "department": "Finance"}

    def marked():
        r = client.post(f"/api/v1/tenants/{acme.tid}/dashboard/campaigns/seen", json=seen,
                        headers=acme.viewers["Finance"])
        assert (r.status_code, r.json()) == (200, {"status": "seen"}), r.text
        with base.SessionLocal() as s:
            return {row.campaign_id for row in s.query(m.CampaignAlertsSeen)}

    assert marked() == {acme.autumn}
    acme.send(run_id)
    assert marked() == {acme.autumn, run_id}


@pytest.mark.parametrize("path", ["dashboard/campaigns", "manage/campaigns", "dashboard/summary"])
def test_it_is_asked_in_the_lists_own_statement(client, path):
    """As many statements with six runs - three of them sent - as with none."""
    acme = cases.Acme(client)
    url = f"/api/v1/tenants/{acme.tid}/{path}"

    def statements():
        return [q for q, _ in reads(lambda: client.get(url, headers=acme.viewers["Finance"]))]

    without = statements()
    for n in range(6):
        run_id = acme.make(f"Run {n}", [person(acme.tid, department="Finance")])
        if n % 2:
            acme.send(run_id)
    assert acme.listed(acme.viewers["Finance"])[2] == 4       # "Autumn drill" and the three sent
    assert statements() == without
