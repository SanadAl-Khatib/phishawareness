"""A campaign's age counts from GoPhish's launch (the final security review, be-data-4 and py-2; design calls
N3774 to N3776) - shared by test_gophish_campaign_dates.py and test_postgres.py.

The scores weigh a campaign by its age: half after 180 days. A sync dated each campaign it found with the
moment of the sync, and one made in Manage and linked to an old GoPhish number kept the day it was made, so a
failure of two years ago counted as today's. The owner's word on those linked before: "Yes sync them"."""
from __future__ import annotations

import io
import json
import urllib.error
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from unittest import mock

from fastapi.testclient import TestClient

import app.db.base as base
from app.config import settings
from app.db import models as m
from app.integrations import outbound
from app.main import app
from app.tests.accounts import headers_for

NOW = datetime.now(timezone.utc).replace(microsecond=0)
OLD = NOW - timedelta(days=365, hours=3)
GO_UNSET = "0001-01-01T00:00:00Z"               # how Go writes a time that was never set


def stamp(at):
    """A time as GoPhish writes it, to the nanosecond; whatever is no time as it is."""
    return at.strftime("%Y-%m-%dT%H:%M:%S.123456789Z") if isinstance(at, datetime) else at


def as_kept(at: datetime) -> datetime:
    return at.replace(microsecond=123456)


def listed(number: int, launch=OLD, created=OLD, events=(), rid="r1", email="ann@acme.test") -> dict:
    """A campaign as GoPhish lists it; `launch`, `created` and an event's: times, or the text itself."""
    return {"id": number, "name": f"GoPhish {number}", "status": "Completed", "launch_date": stamp(launch),
            "created_date": stamp(created), "completed_date": GO_UNSET,
            "results": [{"id": f"{rid}-{number}", "email": email, "first_name": "Ann"}],
            "timeline": [{"email": email, "message": message, "time": stamp(at), "details": ""}
                         for message, at in events]}


def _short(campaign: dict) -> dict:
    """A campaign as the short list has it. GoPhish counts people there, each at the furthest they came."""
    came = {"Email Sent": "sent", "Email Opened": "opened", "Clicked Link": "clicked",
            "Submitted Data": "submitted_data", "Email Reported": "email_reported"}
    stats = dict.fromkeys((*came.values(), "error"), 0)
    for message, name in came.items():
        stats[name] = len({ev["email"] for ev in campaign["timeline"] if ev["message"] == message})
    return {**{k: campaign[k] for k in ("id", "name", "status", "launch_date", "created_date",
                                        "completed_date")},
            "stats": {"total": len(campaign["results"]), **stats}}


class Org:
    """An organisation with its own GoPhish, which lists `campaigns`; Ann; an operator's sign-in."""

    def __init__(self, *campaigns: dict):
        self.campaigns = list(campaigns)
        self.asked, self.deleted = [], set()    # the paths asked; the numbers gone since the short list
        self.fails: dict[str, Exception] = {}   # by number: what the question for its results ends with
        with base.SessionLocal() as s:
            t = m.Tenant(name=f"Dates {uuid.uuid4().hex[:6]}", gophish_base_url="https://gp.dates.test",
                         gophish_api_key="k")
            s.add(t)
            s.flush()
            s.add(m.Employee(tenant_id=t.id, full_name="Ann", email="ann@acme.test", department="F",
                             job_title="C"))
            s.commit()
            self.tid = t.id
        self.client = TestClient(app)
        self.auth = headers_for(self.client, self.tid, "operator")

    def campaign(self, ref: str | None, at: datetime = NOW, name: str = "Ours") -> str:
        with base.SessionLocal() as s:
            c = m.Campaign(tenant_id=self.tid, name=name, tier=2, external_ref=ref, created_at=at,
                           attack_vector=m.AttackVector.credential_harvest, status=m.CampaignStatus.running)
            s.add(c)
            s.commit()
            return c.id

    @contextmanager
    def gophish(self):
        """GoPhish's own answers (0.12.1): the short list, which has every campaign's times and names nobody;
        a campaign's results, which have its people and events and not its times; 404 for one it has not."""
        def ask(req, timeout, verify):
            path, method = req.full_url.removeprefix("https://gp.dates.test/api"), req.get_method()
            self.asked.append(path)
            if method == "POST":                        # a launch
                return self._says(self.launched)
            if path == "/campaigns/summary":
                return self._says({"total": len(self.campaigns),
                                   "campaigns": [_short(c) for c in self.campaigns]})
            if not path.startswith("/campaigns/"):
                return self._says([])
            _, _, number, what = path.split("/")
            one = {str(c["id"]): c for c in self.campaigns}.get(number)
            if number in self.fails:
                raise self.fails[number]
            if one is None or number in self.deleted:
                raise urllib.error.HTTPError(req.full_url, 404, "Not Found", None, io.BytesIO(b"{}"))
            return self._says(_short(one) if what == "summary" else {
                k: one[k] for k in ("id", "name", "status", "results", "timeline")})
        with (mock.patch.object(outbound, "open_url", ask),
              mock.patch.object(settings, "INTEGRATION_HOST_ALLOWLIST", "gp.dates.test")):
            yield

    @staticmethod
    def _says(answer):
        return io.BytesIO(json.dumps(answer).encode())

    def ask(self, method: str, path: str, body=None, status: int = 200) -> dict:
        with self.gophish():
            r = self.client.request(method, f"/api/v1/tenants/{self.tid}{path}", headers=self.auth, json=body)
        assert r.status_code == status, r.text
        return r.json()

    def sync(self) -> dict:
        return self.ask("POST", "/manage/integration/gophish/sync")

    def dates(self) -> dict:
        """{the campaign's number: its date}"""
        with base.SessionLocal() as s:
            return {c.external_ref: c.created_at for c in s.query(m.Campaign).filter_by(tenant_id=self.tid)}

    def kept(self) -> dict:
        """Everything a sync may write of the organisation: its campaigns, people, recipients and events."""
        out = {}
        with base.SessionLocal() as s:
            for of in (m.Campaign, m.Employee, m.CampaignTarget, m.InteractionEvent):
                table = of.__table__
                rows = s.execute(table.select().where(table.c.tenant_id == self.tid)).all()
                out[table.name] = sorted(map(str, rows))
        return out


FAILED = (("Email Sent", OLD), ("Email Opened", OLD), ("Clicked Link", OLD), ("Submitted Data", OLD))


def a_second_sync_changes_nothing():
    """Every kind of campaign at once - a new one, one linked before, one planned for later, and one whose
    times cannot be read -: the second sync of the same answer leaves each row as it is."""
    org = Org(listed(1, events=FAILED), listed(2, events=FAILED), listed(3, NOW + timedelta(days=9), NOW),
              listed(4, GO_UNSET, GO_UNSET, events=(("Clicked Link", GO_UNSET), ("Email Opened", "soon"))),
              listed(5, None, None, events=(("Clicked Link", None),)))
    org.campaign("2")
    first = org.sync()
    kept = org.kept()
    second = org.sync()
    assert org.kept() == kept
    assert (first["campaigns_redated"], second["campaigns_redated"]) == (1, 0)
    assert (first["events_ingested"], second["events_ingested"], second["skipped_existing"]) == (11, 0, 11)


def two_campaigns_of_one_number_are_both_dated_and_the_events_stay_with_one():
    """Two of ours with one GoPhish number (left to Phase 10): both are dated by its launch, and the number's
    events stay with the one that has its recipients - whichever was made first, and whichever was written
    last. Taken as the database happened to give them, the older one got every event a second time as soon as
    it had the number too."""
    for holder_is_older in (False, True):
        org = Org(listed(7, events=FAILED))
        made = [org.campaign(None, NOW - timedelta(days=5 - i), f"Made {i}") for i in range(2)]
        holder, other = made if holder_is_older else reversed(made)

        def link(cid, org=org):
            with base.SessionLocal() as s:
                s.get(m.Campaign, cid).external_ref = "7"
                s.commit()
        link(holder)
        assert org.sync()["events_ingested"] == 4
        link(other)
        again = org.sync()
        assert (again["events_ingested"], again["campaigns_redated"]) == (0, 1), holder_is_older
        with base.SessionLocal() as s:
            of_whom = s.query(m.InteractionEvent.campaign_id).filter_by(tenant_id=org.tid).distinct()
            assert of_whom.all() == [(holder,)]
            assert {c.created_at for c in s.query(m.Campaign).filter_by(tenant_id=org.tid)} == {as_kept(OLD)}


RECENT = NOW - timedelta(hours=2)
AGAIN = (("Email Sent", RECENT), ("Clicked Link", RECENT))


def a_campaign_older_than_its_numbers_launch_keeps_its_date():
    """Known from before the rids were kept, so nothing says whether GoPhish was set up anew (then its rids
    do: gophish_set_up_anew_cases.py). Dated by the number's new launch, ours of a year ago, with everybody
    who failed it, would count as today's (fable-1 of the check of the fixes; N3862)."""
    org = Org(listed(1, events=FAILED))
    org.sync()
    with base.SessionLocal() as s:
        s.query(m.CampaignTarget).filter_by(tenant_id=org.tid).update({"gophish_rid": None})
        s.commit()
    org.campaigns = [listed(1, RECENT, RECENT, AGAIN, rid="new", email="bob@acme.test")]
    for _ in range(2):                          # the nightly sync's next question finds the same
        out = org.sync()
        assert (out["campaigns_redated"], out["campaigns_date_kept"], out["campaigns_unlinked"]) == (0, 1, 0)
        [said] = [d["date_kept"] for d in out["details"]]
        assert "right if it was linked to another number before" in said and "Take the number off" not in said
    assert org.dates() == {"1": as_kept(OLD)}


def events_of_the_first_hours_by_another_clock_do_not_keep_a_wrong_date():
    """Ours was dated on the day it was linked; the landing page's signals have this server's clock, which is
    behind GoPhish's. The launch is still its date."""
    org = Org(listed(1, events=FAILED))
    cid = org.campaign("1", OLD - timedelta(days=30))
    with base.SessionLocal() as s:
        ann = s.query(m.Employee.id).filter_by(tenant_id=org.tid).scalar()
        s.add(m.InteractionEvent(tenant_id=org.tid, campaign_id=cid, employee_id=ann,
                                 event_type=m.EventType.clicked, occurred_at=OLD - timedelta(hours=3)))
        s.commit()
    out = org.sync()
    assert (out["campaigns_redated"], out["campaigns_date_kept"]) == (1, 0)
    assert org.dates() == {"1": as_kept(OLD)}


CASES = [a_second_sync_changes_nothing,
         two_campaigns_of_one_number_are_both_dated_and_the_events_stay_with_one,
         a_campaign_older_than_its_numbers_launch_keeps_its_date,
         events_of_the_first_hours_by_another_clock_do_not_keep_a_wrong_date]
