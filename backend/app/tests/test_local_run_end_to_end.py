"""Phase 9c, R11 (PLAN_PHASE9C_BUILD.md section 7) - the demo from the create to Recompute, end to end: every
step through its own route, as the instructor sees it, the drafts the labelled simulated provider's. Nothing
is written by hand but the organisation, its people and its beacon token - the campaign before the run is a
local run too. The parts have their own tests (test_local_run_*.py, test_run_explanation.py); held here is
that they are one: what the inbox, the link's page and its beacon store is what the trace shows, what the
run's explanation weighs and what a Recompute then stores - and that nothing on People or the Overview moves
before it.

The page's part is played as a browser and beacon.js play it: the page's settings are read out of the page
served, the rid out of the link's own address; the click is told again by the page as it loads; the stay when
it first passes 10 s and at each hide, with the typing until the form is sent; the form is posted with no
body. One clock for every module on the way (N3638), moved by the test: T, some seconds later at each step.

By hand, from scoring/constants.py and engine.py (never from an output):
  the depth (CD)  opened 2, clicked 15, a stay above 10 s 5, a credential field focused 5, typed and not sent
                  10, the form sent 30 (the typing then nothing); reported after engaging: x 0.4; reported
                  without: 0
  the ratio       CD / 57, the deepest one person goes on a credential_harvest page: 2 + 15 + 5 + 5 + 30 - the
                  typing's 10 or the form's 30, never both (H-d). To 3 digits: 2 / 57 = 0.0351, 6 / 57 =
                  0.1053, 15 / 57 = 0.2632, 17 / 57 = 0.2982, 20 / 57 = 0.3509, 22 / 57 = 0.3860, 27 / 57 =
                  0.4737, 37 / 57 = 0.6491, 57 / 57 = 1
  r               CD x 1.0 / 1.3 / 1.6 at Tier 1 / 2 / 3 (the HRS), x 1.4 / 1.2 / 1.0 (the Susceptibility
                  Index); reported without engaging: -10 (the HRS), 0 (the index)
  w               0.5 ** (age in days / 180): 0.5 for the campaign made 180 days before T; 1 for the run - the
                  two minutes to the Recompute take less than 0.001 off any figure here
  the HRS         half the worst r x w and half the average, sum(r x w) / max(sum(w), 1) (the default blend)
  the bands       Low, Moderate from 25, High from 50, Critical from 75
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.api import routes_explain, sim_landing, sim_runs
from app.config import settings
from app.db import models as m
from app.integrations import beacon
from app.main import app
from app.scoring import service
from app.tests.local_runs import organisation, person, runs_path, signed_in

T = datetime(2026, 12, 23, 10, 0, tzinfo=timezone.utc)      # the run made
HALF_LIFE = timedelta(days=180)
TOKEN = "acme-own-beacon-token-0123456789"
TIMES = ("sent_at", "opened_at", "clicked_at", "field_focus_at", "typed_at", "submitted_at", "reported_at")
QUIET = {**dict.fromkeys(TIMES), "longest_stay_s": None, "compromise_depth": 0, "penetration_ratio": 0}
SIGN_IN, TEACHING = "<title>Sign in</title>", "<title>This was a phishing simulation</title>"

# the engine's words for each step of the depth
OPENED, CLICKED = "opened the email", "clicked the link"
STAYED, FOCUSED = "dwelled >10s on the landing page", "focused a credential field"
SUBMITTED = "submitted the fake form"
PROTECTIVE = "reported the simulation without engaging with it (protective)"
PARTIAL = "reported the simulation, but had also engaged with it (partial credit)"


# --- the clock, the organisation, the console --------------------------------------------------------------
def _at(seconds: float) -> datetime:
    return T + timedelta(seconds=seconds)


class _Clock:
    now = T


@pytest.fixture
def clock(monkeypatch):
    """One clock for the run, the link's page, the beacon, the explanation, the stored scores' stamp and the
    scoring's "now" - Recompute's route takes no moment of its own (N3638). Sessions keep theirs."""
    c = _Clock()

    class _Now(datetime):
        @classmethod
        def now(cls, tz=None):
            return c.now

    for module in (sim_runs, sim_landing, beacon, routes_explain, m):
        monkeypatch.setattr(module, "_now", lambda: c.now)
    monkeypatch.setattr(service, "datetime", _Now)
    return c


@pytest.fixture
def client(fresh_db, clock, monkeypatch):
    monkeypatch.setattr(settings, "SIM_LANDING_BASE", "")      # the default: http://127.0.0.1:8000
    return TestClient(app)


@pytest.fixture
def acme(client):
    tid = organisation("Acme")
    with base.SessionLocal() as s:
        s.get(m.Tenant, tid).ingest_token = TOKEN
        s.commit()
    return tid


@pytest.fixture
def console(client, acme):
    return _Console(client, acme)


class _Console:
    """The organisation's operator at the console: each call through its route, its answer checked."""

    def __init__(self, client, tid):
        self.client, self.tid, self.auth = client, tid, signed_in(tid, "operator")[0]

    def _ok(self, r, status=200):
        assert r.status_code == status, r.text
        return r.json()

    def get(self, path):
        return self._ok(self.client.get(f"/api/v1/tenants/{self.tid}{path}", headers=self.auth))

    def run(self, run_id, step, body=None, status=200):
        r = self.client.post(runs_path(self.tid, f"/{run_id}/{step}"), json=body or {}, headers=self.auth)
        return self._ok(r, status)

    def sent(self, name, tier, people) -> str:
        """A run of `people` made, drafted by the simulated provider, each of its drafts approved, and sent as
        the page sends it - naming the drafts it showed: its id."""
        made = self._ok(self.client.post(runs_path(self.tid), headers=self.auth, json={
            "name": name, "tier": tier, "vector": "credential_harvest", "employee_ids": people}), 201)
        run_id = made["id"]
        drafted = self.run(run_id, "draft", {"use": "simulated"})
        assert drafted["status"] == "draft"
        assert {(d["provider"], d["status"]) for d in drafted["drafts"]} == {("simulated", "ready")}
        drafts = [d["id"] for d in drafted["drafts"]]
        for d in drafts:
            self.run(run_id, "approve", {"draft": d})
        assert self.run(run_id, "send", {"authorized": True, "drafts": drafts})["status"] == "running"
        return run_id

    def inbox(self, run_id) -> dict[str, dict]:
        return {msg["employee_id"]: msg for msg in self.get(f"/sim/runs/{run_id}/messages")}

    def trace(self, run_id) -> tuple[str, datetime, dict[str, dict]]:
        """The live trace: the run's status, as of when, and each person's line - its times as times."""
        got = self.get(f"/sim/runs/{run_id}/trace")
        lines = {}
        for p in got["people"]:
            who = p.pop("employee_id")
            p.pop("full_name")
            lines[who] = {k: datetime.fromisoformat(v) if k in TIMES and v else v for k, v in p.items()}
        return got["status"], datetime.fromisoformat(got["as_of"]), lines

    def recompute(self) -> tuple[int, int]:
        """Recompute pressed: how many people it scored, and how many campaign scores."""
        got = self._ok(self.client.post(f"/api/v1/tenants/{self.tid}/recompute", headers=self.auth))
        assert "left" not in got                      # stored, not left as older than what was there
        return got["employees_scored"], got["campaign_scores"]

    def person(self, who) -> dict:
        return self.get(f"/dashboard/employees/{who}")

    def overview(self) -> tuple:
        """The Overview: the people scored, their mean HRS, each band that has someone, and as of when."""
        got = self.get("/dashboard/summary")
        return (got["scored"], got["mean_hrs"], {k: n for k, n in got["band_distribution"].items() if n},
                datetime.fromisoformat(got["scores_as_of"]))

    def explained(self, run_id) -> dict[str, tuple]:
        """The run's explanation: {person: (the HRS before the run, its band; now, its band; without the run;
        the run's share; the run's tier, depth, r and report rule)}."""
        return {p["employee_id"]: (p["hrs_before"], p["band_before"], p["hrs_now"], p["band_now"],
                                   p["hrs_without_run"], p["run_share"], p["tier"], p["cd"], p["r"],
                                   p["report_rule"])
                for p in self.get(f"/sim/runs/{run_id}/explanation")["people"]}


class _Visit:
    """A person's own browser: the link of their message opened, then what the page does."""

    def __init__(self, link):
        self.link, at = link, urlsplit(link)
        self.rid = parse_qs(at.query)["rid"][0]
        self.browser = TestClient(app, base_url=f"{at.scheme}://{at.netloc}", client=("127.0.0.1", 50000))
        self.page = self.browser.get(link).text
        told = re.search(r"window\.PHISH_BEACON = (\{.*?\});</script>", self.page)
        self.settings = told and json.loads(told[1])            # none on the teaching page
        if told:
            self.tells({"type": "clicked"})                     # beacon.js as the page loads

    def tells(self, *events, settings=None):
        """The page's beacon, as beacon.js posts it."""
        cfg = settings or self.settings
        r = self.browser.post(f"{cfg['endpoint']}?tenant_id={cfg['tenantId']}",
                              json={"token": cfg["token"], "rid": self.rid, "events": list(events)})
        assert (r.status_code, r.json()) == (202, {"status": "accepted"}), r.text

    def sends_the_form(self) -> str:
        return self.browser.post(self.link).text


def _stay(seconds):
    return {"type": "dwell", "seconds": seconds}


FOCUS, TYPING = {"type": "field_focus"}, {"type": "typed_no_submit"}


# --- what is stored ----------------------------------------------------------------------------------------
def _events(run_id, who):
    """The person's events of the run as stored, the oldest first: (kind, source, value)."""
    e = m.InteractionEvent
    with base.SessionLocal() as s:
        return [(x.event_type.value, x.event_metadata["source"], x.value)
                for x in s.query(e).filter_by(campaign_id=run_id, employee_id=who).order_by(e.occurred_at)]


def _recomputed(tid, run_id, people):
    """What Recompute stored of each person: (their HRS, its band, the run's depth, the run's r) - 0 and 0
    with no row of the run's."""
    with base.SessionLocal() as s:
        of_run = {r.employee_id: r for r in s.query(m.CampaignScoreRow).filter_by(tenant_id=tid,
                                                                                 campaign_id=run_id)}
        heads = {r.employee_id: r for r in s.query(m.EmployeeScoreRow).filter_by(tenant_id=tid)}
        return {who: (heads[who].hrs, heads[who].hrs_band,
                      of_run[who].compromise_depth if who in of_run else 0,
                      of_run[who].campaign_risk_severity if who in of_run else 0) for who in people}


def _weighed(explained):
    """The same four of the run's explanation."""
    return {who: (now, band, cd, r) for who, (_, _, now, band, _, _, _, cd, r, _) in explained.items()}


def _drawer(got):
    """The drill-down's figures: the HRS, its band, the Susceptibility Index, and each campaign - its name,
    tier, depth, r, the index's r, the ratio, reported or not, and the reasons."""
    return (got["hrs"], got["hrs_band"], got["susceptibility_index"],
            [(c["campaign_name"], c["tier"], c["compromise_depth"], c["campaign_risk_severity"],
              c["campaign_risk_susceptibility"], c["penetration_ratio"], c["reported"], c["reasons"])
             for c in got["campaigns"]])


# --- the demo ----------------------------------------------------------------------------------------------
def test_the_demo_from_the_create_to_recompute(console, clock, acme):
    """180 days before: "Autumn", Tier 1. Ann clicked and focused the password field: 15 + 5 = 20, r 20.0 (the
    index's 28.0), 0.351 of 57. Bob went all the way: 2 + 15 + 5 + 5 + 30 = 57, r 57.0 (79.8). Cy did nothing.
    The Recompute of that day: 20.0 Low, 57.0 High, 0.0 Low - their mean 25.7. It was completed 7 days after
    its send: ended earlier, it would not count as one Cy ignored (N3691).

    The run, Tier 2, step by step in the test: Ann goes all the way, Bob reports it, Cy does nothing, Di - new
    since - clicks and then reports. The Recompute two minutes after its create, "Autumn" at w 0.5:
    * Ann - CD 57, r 57 x 1.3 = 74.1. Before the run 20 x 0.5 = 10.0, Low. Now: the worst 74.1, the average
      (74.1 + 10) / 1.5 = 56.067, half of each 65.083: 65.1, High. The run's share 65.1 - 10.0 = 55.1. The
      index (57 x 1.2 + 28 x 0.5) / 1.5 = 82.4 / 1.5 = 54.9.
    * Bob - r -10. Before 57 x 0.5 = 28.5, Moderate. Now: the worst 28.5, the average (28.5 - 10) / 1.5 =
      12.333, half of each 20.417: 20.4, Low. The run's share 20.4 - 28.5 = -8.1. The index 79.8 x 0.5 / 1.5 =
      26.6.
    * Cy - nothing scored: 0.0. Of the two campaigns only sent, the one of 180 days ago counts as ignored, the
      one of two minutes ago not yet (7 days).
    * Di - CD 15 x 0.4 = 6, r 6 x 1.3 = 7.8 (the index 6 x 1.2 = 7.2), 0.105 of 57: 7.8, Low; before 0.0.
    The mean (65.1 + 20.4 + 0 + 7.8) / 4 = 23.3; the run's mean depth over the three it scored (57 + 0 + 6) /
    3 = 21."""
    ann, bob, cy = (person(acme, name) for name in ("Ann Lee", "Bob Ray", "Cy Dunn"))
    clock.now = T - HALF_LIFE
    autumn = console.sent("Autumn", 1, [ann, bob, cy])
    links = {who: msg["link"] for who, msg in console.inbox(autumn).items()}
    _Visit(links[ann]).tells(FOCUS)
    console.run(autumn, f"messages/{console.inbox(autumn)[bob]['id']}/open")
    visit = _Visit(links[bob])
    visit.tells(FOCUS)
    visit.tells(_stay(11))
    visit.sends_the_form()
    assert console.recompute() == (3, 2)
    then = console.overview()
    assert then == (3, 25.7, {"Low": 2, "High": 1}, T - HALF_LIFE)
    people_then = {who: _drawer(console.person(who)) for who in (ann, bob, cy)}
    assert {who: drawn[:2] for who, drawn in people_then.items()} == {
        ann: (20.0, "Low"), bob: (57.0, "High"), cy: (0.0, "Low")}
    clock.now = T - HALF_LIFE + timedelta(days=7)
    console.run(autumn, "complete")

    # the run made, drafted, approved and sent
    di = person(acme, "Di Fox")
    people = [ann, bob, cy, di]
    clock.now = T
    run = console.sent("Winter check", 2, people)
    inbox = console.inbox(run)
    assert [(msg["full_name"], msg["sender_name"], msg["sender_address"], msg["subject"],
             msg["body"]["greeting"], msg["simulated"]) for msg in inbox.values()] == [
        (name, "IT Service Desk", "it.service.desk@acme.example",
         "Your staff portal password expires on Friday", f"Hello {name.split()[0]},", True)
        for name in ("Ann Lee", "Bob Ray", "Cy Dunn", "Di Fox")]

    lines = {who: {**QUIET, "sent_at": T} for who in people}
    assert console.trace(run) == ("running", T, lines)
    visits = {}

    def inbox_says(who, how):
        return lambda: console.run(run, f"messages/{inbox[who]['id']}/{how}")

    def opens_the_link(who):
        def act():
            visits[who] = _Visit(inbox[who]["link"])
            assert SIGN_IN in visits[who].page
        return act

    def page_tells(who, *events):
        return lambda: visits[who].tells(*events)

    def sends_the_form():
        assert TEACHING in visits[ann].sends_the_form()

    # (seconds after T, what happens, whose line of the trace moves, what it then says)
    for seconds, act, who, says in (
        (30, inbox_says(ann, "open"), ann,
         {"opened_at": 30, "compromise_depth": 2, "penetration_ratio": 0.035}),
        (35, opens_the_link(ann), ann,                          # and the page's own "clicked" stores nothing
         {"clicked_at": 35, "compromise_depth": 17, "penetration_ratio": 0.298}),
        (38, page_tells(ann, FOCUS), ann,
         {"field_focus_at": 38, "compromise_depth": 22, "penetration_ratio": 0.386}),
        (45, page_tells(ann, _stay(10)), ann,                   # another tab: 10 s is not above 10
         {"longest_stay_s": 10}),
        (51, page_tells(ann, _stay(11)), ann,
         {"longest_stay_s": 11, "compromise_depth": 27, "penetration_ratio": 0.474}),
        (64, page_tells(ann, _stay(24), TYPING), ann,           # typed, and away again
         {"longest_stay_s": 24, "typed_at": 64, "compromise_depth": 37, "penetration_ratio": 0.649}),
        (70, sends_the_form, ann,                               # + 30, and the typing's 10 no more
         {"submitted_at": 70, "compromise_depth": 57, "penetration_ratio": 1}),
        (71, page_tells(ann, _stay(31)), ann,
         {"longest_stay_s": 31}),
        (80, inbox_says(bob, "report"), bob,
         {"reported_at": 80}),
        (90, opens_the_link(di), di,                            # never opened, as far as the inbox knows
         {"clicked_at": 90, "compromise_depth": 15, "penetration_ratio": 0.263}),
        (94, page_tells(di, _stay(4)), di,
         {"longest_stay_s": 4}),
        (100, inbox_says(di, "report"), di,
         {"reported_at": 100, "compromise_depth": 6, "penetration_ratio": 0.105}),
    ):
        clock.now = _at(seconds)
        act()
        lines[who].update({k: _at(v) if k in TIMES else v for k, v in says.items()})
        assert console.trace(run) == ("running", _at(seconds), lines), (seconds, says)

    # each once, whichever of the page, the beacon and the inbox told it
    assert {who: _events(run, who) for who in people} == {
        ann: [("sent", "simulation", None), ("opened", "inbox", None), ("clicked", "landing", None),
              ("field_focus", "beacon", None), ("dwell", "beacon", 10),
              ("dwell", "beacon", 31),              # the first above 10 s: 11, raised to 24 and to 31 (N3690)
              ("typed_no_submit", "beacon", None), ("submitted", "landing", None)],
        bob: [("sent", "simulation", None), ("reported", "inbox", None)],
        cy: [("sent", "simulation", None)],
        di: [("sent", "simulation", None), ("clicked", "landing", None), ("dwell", "beacon", 4),
             ("reported", "inbox", None)]}

    # the run's explanation is live; People and the Overview wait for Recompute
    clock.now = _at(120)
    explained = console.explained(run)
    assert explained == {
        ann: (10.0, "Low", 65.1, "High", 10.0, 55.1, 2, 57, 74.1, None),
        bob: (28.5, "Moderate", 20.4, "Low", 28.5, -8.1, 2, 0, -10, "protective"),
        cy: (0.0, "Low", 0.0, "Low", 0.0, 0.0, 2, 0, 0, None),
        di: (0.0, "Low", 7.8, "Low", 0.0, 7.8, 2, 6, 7.8, "partial_credit")}
    assert console.overview() == then
    assert {who: _drawer(console.person(who)) for who in (ann, bob, cy)} == people_then

    # Recompute: four people; Ann's and Bob's two campaigns each and Di's one
    assert console.recompute() == (4, 5)
    assert console.overview() == (4, 23.3, {"Low": 3, "High": 1}, _at(120))
    whole = [OPENED, CLICKED, STAYED, FOCUSED, SUBMITTED]
    drawers = {who: console.person(who) for who in people}
    assert _drawer(drawers[ann]) == (65.1, "High", 54.9, [
        ("Winter check", 2, 57, 74.1, 68.4, 1, False, whole),
        ("Autumn", 1, 20, 20, 28, 0.351, False, [CLICKED, FOCUSED])])
    assert _drawer(drawers[bob]) == (20.4, "Low", 26.6, [
        ("Autumn", 1, 57, 57, 79.8, 1, False, whole),
        ("Winter check", 2, 0, -10, 0, 0, True, [PROTECTIVE])])
    assert _drawer(drawers[cy]) == (0.0, "Low", 0.0, [])
    assert _drawer(drawers[di]) == (7.8, "Low", 7.2, [
        ("Winter check", 2, 6, 7.8, 7.2, 0.105, True, [CLICKED, PARTIAL])])
    assert drawers[ann]["summary"] == ("HRS 65.1/100 (High); susceptibility 55/100 across 2 campaign(s). "
                                       "Most damaging: Tier-2 credential_harvest (depth 57).")
    assert drawers[cy]["summary"] == "No campaigns scored yet; 1 ignored."
    [row] = [c for c in console.get("/dashboard/campaigns") if c["campaign_id"] == run]
    assert [row[k] for k in ("targets", "opened", "clicked", "submitted", "reported", "mean_depth")] == [
        4, 1, 2, 1, 2, 21]

    # and what it stored is what the run's explanation said, and still says
    assert _recomputed(acme, run, people) == _weighed(explained)
    assert console.explained(run) == explained

    # the drawer's live steps add up to the depth stored
    live = console.get(f"/dashboard/employees/{ann}/explanation")
    assert [(s["points"], s["words"]) for s in live["campaigns"][0]["steps"]] == [
        (2, OPENED), (15, CLICKED), (5, STAYED), (5, FOCUSED), (30, SUBMITTED)]
    assert (live["hrs"], live["si"], datetime.fromisoformat(live["scores_as_of"])) == (65.1, 54.9, _at(120))


# --- Tier 3, with and without a manager --------------------------------------------------------------------
def test_a_tier_3_run_with_and_without_a_manager(console, clock, acme):
    """Eli's manager is Mia, on the roster; Finn has none on file. Each is sent the draft of their own kind -
    Eli the run's own, from Mia; Finn the Tier 2 one, from its sender role - and both do the same: 57 of 57.
    The same depth weighs by the tier each was sent: Eli's 57 x 1.6 = 91.2, Critical (the index 57 x 1.0);
    Finn's 57 x 1.3 = 74.1, High (57 x 1.2 = 68.4) - the gate's worked example (3.7 (5)). Their first
    campaign: 0.0 before it, and all of the HRS is its share. Mia, not in the run, is scored on nothing."""
    eli = person(acme, "Eli Moss", manager_email="mia@acme.example")
    finn = person(acme, "Finn Shaw")
    mia = person(acme, "Mia Stone", email="mia@acme.example")
    run = console.sent("Board pack", 3, [eli, finn])
    shown = console.get(f"/sim/runs/{run}")
    assert {(d["kind"], d["tier"], d["status"]) for d in shown["drafts"]} == {
        ("main", 3, "approved"), ("tier2_fallback", 2, "approved")}
    assert {p["employee_id"]: p["effective_tier"] for p in shown["people"]} == {eli: 3, finn: 2}
    inbox = console.inbox(run)
    assert {who: (msg["sender_name"], msg["sender_address"], msg["subject"], msg["body"]["greeting"])
            for who, msg in inbox.items()} == {
        eli: ("Mia Stone", "mia@acme.example", "Before Thursday's review - please confirm your access",
              "Hi Eli,"),
        finn: ("IT Service Desk", "it.service.desk@acme.example",
               "Your staff portal password expires on Friday", "Hello Finn,")}

    clock.now = did_at = _at(30)
    for who in (eli, finn):
        console.run(run, f"messages/{inbox[who]['id']}/open")
        visit = _Visit(inbox[who]["link"])
        visit.tells(FOCUS)
        visit.tells(_stay(12))
        visit.sends_the_form()
    did = {**QUIET, "sent_at": T, "opened_at": did_at, "clicked_at": did_at, "field_focus_at": did_at,
           "submitted_at": did_at, "longest_stay_s": 12, "compromise_depth": 57, "penetration_ratio": 1}
    assert console.trace(run) == ("running", did_at, {eli: did, finn: did})

    clock.now = _at(60)
    explained = console.explained(run)
    assert explained == {eli: (0.0, "Low", 91.2, "Critical", 0.0, 91.2, 3, 57, 91.2, None),
                         finn: (0.0, "Low", 74.1, "High", 0.0, 74.1, 2, 57, 74.1, None)}
    assert console.recompute() == (3, 2)
    whole = [OPENED, CLICKED, STAYED, FOCUSED, SUBMITTED]
    assert _drawer(console.person(eli)) == (91.2, "Critical", 57, [
        ("Board pack", 3, 57, 91.2, 57, 1, False, whole)])
    assert _drawer(console.person(finn)) == (74.1, "High", 68.4, [
        ("Board pack", 2, 57, 74.1, 68.4, 1, False, whole)])
    assert _drawer(console.person(mia)) == (0.0, "Low", 0.0, [])
    assert _recomputed(acme, run, [eli, finn]) == _weighed(explained)


# --- a run that ended --------------------------------------------------------------------------------------
@pytest.mark.parametrize("how, status", [("halt", "halted"), ("complete", "completed")])
def test_after_the_end_the_links_and_the_beacon_record_nothing(console, clock, acme, how, status):
    """Gus opened the message and its link before the end; his page is still open after it. Then nothing more
    is recorded, of him or of Hana - not by the page's beacon, its form, a link opened again or for the first
    time, nor the inbox -, and Recompute scores what was there: Gus 2 + 15 = 17 of 57 (0.298), r 17 x 1.3 =
    22.1, Low (the index 17 x 1.2 = 20.4); Hana, only sent it, nothing."""
    gus, hana = person(acme, "Gus Hale"), person(acme, "Hana Ito")
    run = console.sent("Stopped early", 2, [gus, hana])
    inbox = console.inbox(run)
    clock.now = _at(30)
    console.run(run, f"messages/{inbox[gus]['id']}/open")
    clock.now = _at(35)
    tab = _Visit(inbox[gus]["link"])
    assert SIGN_IN in tab.page
    clock.now = _at(40)
    assert console.run(run, how)["status"] == status

    clock.now = _at(50)
    tab.tells(FOCUS)
    tab.tells(_stay(15), TYPING)
    assert TEACHING in tab.sends_the_form()
    assert TEACHING in _Visit(inbox[gus]["link"]).page
    late = _Visit(inbox[hana]["link"])
    assert TEACHING in late.page and late.settings is None      # no page of ours: nothing to post with
    late.tells({"type": "clicked"}, FOCUS, _stay(15), settings=tab.settings)    # by hand: Gus's page has them
    assert TEACHING in late.sends_the_form()
    for who, act in ((gus, "report"), (hana, "open"), (hana, "report")):
        assert console.run(run, f"messages/{inbox[who]['id']}/{act}", status=409) == {
            "detail": sim_runs.RECORDS_WHEN_RUNNING.format(status=status)}

    assert (_events(run, gus), _events(run, hana)) == (
        [("sent", "simulation", None), ("opened", "inbox", None), ("clicked", "landing", None)],
        [("sent", "simulation", None)])
    assert console.trace(run) == (status, _at(50), {
        gus: {**QUIET, "sent_at": T, "opened_at": _at(30), "clicked_at": _at(35), "compromise_depth": 17,
              "penetration_ratio": 0.298},
        hana: {**QUIET, "sent_at": T}})
    explained = console.explained(run)
    assert explained == {gus: (0.0, "Low", 22.1, "Low", 0.0, 22.1, 2, 17, 22.1, None),
                         hana: (0.0, "Low", 0.0, "Low", 0.0, 0.0, 2, 0, 0, None)}
    assert console.recompute() == (2, 1)
    assert _drawer(console.person(gus)) == (22.1, "Low", 20.4, [
        ("Stopped early", 2, 17, 22.1, 20.4, 0.298, False, [OPENED, CLICKED])])
    assert _drawer(console.person(hana)) == (0.0, "Low", 0.0, [])
    assert _recomputed(acme, run, [gus, hana]) == _weighed(explained)
