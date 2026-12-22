"""Phase 9c, Doc7: docs/DEMO_RUN_GUIDE.md, the page followed in front of the judges, is true of the demo's own
organisation - who is in it, whom the guide plays, and what their scores come to.

The guide's steps are walked here as it writes them, on a scratch database that the demo's own seed made
(scripts/demo_seed.py, through its function): a run of the HR department, Dana Barakat's open, click, stay,
focus and sent form, Farah Hamdan's report, the calculation, Recompute, Dana's details, her score ahead, the
end. Each name and figure is read from the guide's text, so neither the guide nor the seed or the scoring can
change without the other. The demo database itself is never opened: it holds the user's password, two-step
secret and Claude key (4.11).

The words on the screen, the points and the times are held by the console's test,
frontend/src/DemoRunGuide.test.js."""
from __future__ import annotations

import importlib.util
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

import app.db.base as base
from app.ai import caps, claude, cost, prompt
from app.db import models as m
from app.main import app
from app.scoring.engine import band_for
from app.tests.local_runs import CONTENT, draft, signed_in

ROOT = Path(__file__).resolve().parents[3]
GUIDE = " ".join((ROOT / "docs" / "DEMO_RUN_GUIDE.md").read_text(encoding="utf-8").split())
SCRIPT = ROOT / "backend" / "scripts" / "demo_seed.py"
DANA, FARAH = "Dana Barakat", "Farah Hamdan"
A_POINT = 1.0                      # "Yours may differ by a point"
KEPT = "Kept drafts"               # the name part 1, number 5 gives the run that is never sent


def _load():
    spec = importlib.util.spec_from_file_location("demo_seed_for_the_guide", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod                 # a dataclass looks its module up
    spec.loader.exec_module(mod)
    return mod


ds = _load()


def _said(pattern: str) -> tuple[str, ...]:
    """What the guide says there: the pattern's groups."""
    found = re.search(pattern, GUIDE)
    assert found, pattern
    return found.groups()


# the day the demo database is made, and twelve days later: it was made on 20 December, the session is on
# 1 January
@pytest.fixture(params=[0, 12])
def demo(fresh_db, request):
    """The demo's organisation in a scratch database, seeded `param` days ago and allowed to draft with
    Claude, with the kept drafts of part 1 (written by Claude, the one from their manager approved first,
    then the Tier 2 one; their run not sent); the super administrator signed in."""
    seeded = datetime.now(timezone.utc) - timedelta(days=request.param)
    with sessionmaker(bind=fresh_db, autoflush=False, expire_on_commit=False)() as db:
        made = ds.seed(db, now=seeded)
        db.add(m.AIProviderTenant(tenant_id=ds.DEMO_TENANT_ID, ticked_by="the.presenter@accounts.test"))
        db.commit()
    auth, _ = signed_in(None, "super_admin")
    client = TestClient(app)
    path = f"/api/v1/tenants/{ds.DEMO_TENANT_ID}"

    def ask(method: str, rest: str, body=None):
        r = client.request(method, path + rest, headers=auth, json=body)
        assert r.status_code < 300, r.text
        return r.json()

    def run(name: str, tier: int = 3, vector: str = "credential_harvest", **audience):
        return ask("POST", "/sim/runs", {"name": name, "tier": tier, "vector": vector,
                                         **(audience or {"department": "HR"})})
    kept = run(KEPT)["id"]
    drafts = {kind: draft(kept, kind, provider="anthropic", content=CONTENT)
              for kind in ("main", "tier2_fallback")}
    return SimpleNamespace(ask=ask, run=run, made=made, prepared=kept, kept=drafts, age=request.param)


def _roster() -> list[m.Employee]:
    e = m.Employee
    with base.SessionLocal() as s:
        return s.query(e).filter_by(tenant_id=ds.DEMO_TENANT_ID).order_by(e.full_name).all()


def test_the_company_the_guide_describes_is_the_one_the_seed_makes(demo):
    assert ds.DEMO_NAME in GUIDE
    assert (demo.made.people, demo.made.campaigns, demo.made.company_events) == (60, 8, 4)
    assert "with 60 made-up people" in GUIDE
    assert f'with the name "{KEPT}"' in GUIDE
    assert "eight past campaigns" in GUIDE
    assert "Leave the four events ticked" in GUIDE
    # the Overview's list: the kept drafts' run, everything still 0, and the eight
    listed = demo.ask("GET", "/dashboard/campaigns")
    assert len(listed) == 9
    mine = next(c for c in listed if c["name"] == KEPT)
    assert [mine[k] for k in ("opened", "clicked", "submitted", "reported")] == [0, 0, 0, 0]


def test_hr_is_the_department_to_choose_and_its_two_first_names_are_the_ones_played(demo):
    everyone = _roster()
    hr = [p.full_name for p in everyone if p.department == "HR"]
    assert f'choose "HR - {len(hr)} people"' in GUIDE
    assert f"Press **Send to {len(hr)} people**" in GUIDE
    assert f"With fewer than {len(hr)} the HR department cannot be chosen" in GUIDE
    assert hr[:2] == [DANA, FARAH]                    # the inbox shows the first by name: "chosen already"
    assert len(set(hr)) == len(hr)                    # no two of one name: nobody is numbered
    # ... but People finds two of Dana's name, one of them in HR
    assert sorted(p.department == "HR" for p in everyone if p.full_name == DANA) == [False, True]
    assert "Two people in the company have this name: press the one whose department is HR." in GUIDE


def test_the_run_needs_two_emails_and_danas_is_from_her_own_manager(demo):
    hr = [p for p in _roster() if p.department == "HR"]
    assert ("Five people in HR have a manager on file and get an email in that manager's name. The other "
            "four have none and get an ordinary one, a Tier 2 email.") in GUIDE
    assert [bool(p.manager_email) for p in hr].count(True) == 5 and len(hr) == 9
    tiers = [p["effective_tier"] for p in demo.run("Two emails")["people"]]
    assert (tiers.count(3), tiers.count(2)) == (5, 4)
    dana = next(p for p in hr if p.full_name == DANA)
    boss = next(p.full_name for p in _roster() if p.email == dana.manager_email)
    assert f"as Dana Barakat will receive it, from her manager, {boss}." in GUIDE


def _on_this_pc() -> TestClient:
    return TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000))


def _played(demo):
    """Steps 3 to 8, as the guide writes them: the run sent, Dana's visit, Farah's report. The run's address
    and Dana's link."""
    run = demo.run("Judges")
    here = f"/sim/runs/{run['id']}"
    # part 4: both kept drafts are on offer, the Tier 2 one - approved last - first
    assert [(k["kind"], k["id"]) for k in run["kept"]] == [("tier2_fallback", demo.kept["tier2_fallback"]),
                                                           ("main", demo.kept["main"])]
    for kept in run["kept"]:                              # "Use this kept draft", twice
        run = demo.ask("POST", f"{here}/draft", {"use": "kept", "draft": kept["id"]})
    assert sorted(d["kind"] for d in run["drafts"]) == ["main", "tier2_fallback"]
    for written in run["drafts"]:                         # "These emails too need your approval"
        assert written["status"] == "ready"
        demo.ask("POST", f"{here}/approve", {"draft": written["id"]})
    return _sent_and_played(demo, here, run)


def _sent_and_played(demo, here: str, run: dict):
    """Steps 6 to 8 for a run whose two emails are approved: sent as the page sends it, its drafts named."""
    demo.ask("POST", f"{here}/send", {"authorized": True, "drafts": [d["id"] for d in run["drafts"]]})
    dana, farah = demo.ask("GET", f"{here}/messages")[:2]
    assert (dana["full_name"], farah["full_name"]) == (DANA, FARAH)
    assert dana["sender_name"] == _said(r"from her manager, ([A-Z]\w+ [A-Z]\w+)\.")[0]
    demo.ask("POST", f"{here}/messages/{dana['id']}/open")
    browser = _on_this_pc()
    page = browser.get(dana["link"]).text
    assert "Sign in to continue" in page
    beacon = json.loads(re.search(r"PHISH_BEACON = (\{.*?\});", page)[1])
    rid = parse_qs(urlsplit(dana["link"]).query)["rid"][0]
    for event in ({"type": "clicked"}, {"type": "field_focus"}, {"type": "dwell", "seconds": 12}):
        told = browser.post(f"{beacon['endpoint']}?tenant_id={beacon['tenantId']}",
                            json={"token": beacon["token"], "rid": rid, "events": [event]})
        assert told.status_code == 202, told.text
    assert "This was a phishing simulation" in browser.post(dana["link"]).text
    demo.ask("POST", f"{here}/messages/{farah['id']}/report")
    return here, dana["link"]


def _made_earlier(run_id: str, days: int) -> None:
    """The run as if it had been made `days` days ago."""
    then = datetime.now(timezone.utc) - timedelta(days=days)
    with base.SessionLocal() as s:
        s.get(m.Campaign, run_id).created_at = s.get(m.SimRun, run_id).created_at = then
        s.commit()


def _about(score: float, said: str, band: str | None = None) -> None:
    assert abs(score - float(said)) <= A_POINT, (score, said)
    if band is not None:
        assert band_for(score) == band


def test_steps_7_to_12_come_to_the_figures_the_guide_gives(demo):
    here, link = _played(demo)
    trace = {p["full_name"]: p for p in demo.ask("GET", f"{here}/trace")["people"]}
    assert f"The large number is **{trace[DANA]['compromise_depth']:.0f}**" in GUIDE
    assert trace[FARAH]["compromise_depth"] == 0 and "her number stays 0" in GUIDE
    assert trace[FARAH]["opened_at"] is None and "Do not open her email." in GUIDE

    # step 9: the calculation
    who = {p["employee_id"]: p["full_name"] for p in trace.values()}
    scores = {who[p["employee_id"]]: p for p in demo.ask("GET", f"{here}/explanation")["people"]}
    dana, farah = scores[DANA], scores[FARAH]
    before, band_before, now, band_now = _said(
        r"\*\*HRS before the run\*\* is about (\d+), (\w+), and \*\*HRS now\*\* about (\d+), (\w+)\.")
    _about(dana["hrs_before"], before, band_before)
    _about(dana["hrs_now"], now, band_now)
    assert f"= {round(dana['r'], 2)}: her depth" in GUIDE
    high, low = _said(r"Her score went down, from about (\d+) to about (\d+)\.")
    _about(farah["hrs_before"], high)
    _about(farah["hrs_now"], low)
    assert farah["report_rule"] == "protective"

    # step 10: Recompute stores the same score, and the run comes first in her details
    demo.ask("POST", "/recompute")
    row = next(e for e in demo.ask("GET", "/dashboard/employees")
               if (e["full_name"], e["department"]) == (DANA, "HR"))
    assert row["hrs"] == dana["hrs_now"]
    details = demo.ask("GET", f"/dashboard/employees/{row['employee_id']}")
    assert details["campaigns"][0]["campaign_name"] == "Judges"

    # step 11: her score a year ahead, if nothing more happens
    after, band = _said(r"It falls with time, to about (\d+), (\w+), after a year\.")
    hers = f"/dashboard/employees/{row['employee_id']}/explanation"
    ahead = [demo.ask("GET", f"{hers}?as_of_days={days}")["hrs"] for days in (0, 30, 90, 180, 365)]
    assert ahead == sorted(ahead, reverse=True) and len(set(ahead)) == 5
    _about(ahead[-1], after, band)

    # step 12: the end - its links record nothing any more
    assert demo.ask("POST", f"{here}/complete")["status"] == "completed"
    seen = demo.ask("GET", f"{here}/trace")["people"]
    assert "This was a phishing simulation" in _on_this_pc().get(link).text
    assert demo.ask("GET", f"{here}/trace")["people"] == seen


@pytest.mark.parametrize("days", [1, 10])
def test_the_prepared_run_is_sent_live_as_it_is_and_scores_as_one_made_now(demo, days):
    """Part 4's quickest way: the run of part 1, number 5 is opened and sent, with nothing to write or
    approve; and one made the evening before, or ten days before, gives step 9's scores all the same - its age
    counts from its send (N3660)."""
    assert "Both emails are there, written by Claude and approved." in GUIDE
    assert GUIDE.count("a run's age counts from the moment it is sent") == 2          # parts 1 and 4
    here = f"/sim/runs/{demo.prepared}"
    _made_earlier(demo.prepared, days)
    run = demo.ask("GET", here)
    assert [(d["kind"], d["status"], d["provider"]) for d in run["drafts"]] == [
        ("main", "approved", "anthropic"), ("tier2_fallback", "approved", "anthropic")]
    _sent_and_played(demo, here, run)
    who = {p["employee_id"]: p["full_name"] for p in run["people"]}
    dana = next(p for p in demo.ask("GET", f"{here}/explanation")["people"] if who[p["employee_id"]] == DANA)
    before, now = _said(r"is about (\d+), \w+, and \*\*HRS now\*\* about (\d+), \w+\.")
    _about(dana["hrs_before"], before)
    _about(dana["hrs_now"], now)
    # nothing of it has faded: in her details it is a campaign of today
    hers = demo.ask("GET", f"/dashboard/employees/{dana['employee_id']}/explanation")["campaigns"]
    mine = next(c for c in hers if c["campaign_id"] == demo.prepared)
    assert mine["age_days"] < 0.01 and mine["w"] > 0.9999


def test_the_kept_drafts_change_no_score_and_are_offered_for_the_same_tier_and_vector_alone(demo):
    before = demo.ask("GET", "/dashboard/employees")
    demo.ask("POST", "/recompute")
    assert [(e["full_name"], e["hrs"]) for e in demo.ask("GET", "/dashboard/employees")] == [
        (e["full_name"], e["hrs"]) for e in before]
    assert "A run that is not sent changes nobody's score." in GUIDE
    assert demo.run("Another tier", tier=1)["kept"] == []
    assert demo.run("Another vector", vector="link_only")["kept"] == []


def test_why_a_click_can_lower_a_score_as_the_guide_answers_it(demo):
    """One click on a Tier 1, Link only email: below the average of what the person did before, it lowers the
    average, and so the score, while the worst campaign stays. The figures are those of the run played on
    22 December, on a demo made that day."""
    who = next(p for p in _roster() if p.full_name == "Bilal Odeh")
    run = demo.run("A small mistake", tier=1, vector="link_only", employee_ids=[who.id])
    here = f"/sim/runs/{run['id']}"
    written = demo.ask("POST", f"{here}/draft", {"use": "simulated"})["drafts"][-1]
    demo.ask("POST", f"{here}/approve", {"draft": written["id"]})
    demo.ask("POST", f"{here}/send", {"authorized": True})
    peak = demo.ask("GET", f"/dashboard/employees/{who.id}/explanation")["peak"]
    [message] = demo.ask("GET", f"{here}/messages")
    demo.ask("POST", f"{here}/messages/{message['id']}/open")
    # the page at once, with no form and no beacon: "nothing more than the open and the click is recorded"
    page = _on_this_pc().get(message["link"]).text
    assert "This was a phishing simulation" in page and "<form" not in page and "beacon" not in page
    [mine] = demo.ask("GET", f"{here}/trace")["people"]
    assert mine["opened_at"] and mine["clicked_at"] and mine["compromise_depth"] == 17
    [score] = demo.ask("GET", f"{here}/explanation")["people"]
    assert score["hrs_now"] < score["hrs_before"]
    after = demo.ask("GET", f"/dashboard/employees/{who.id}/explanation")
    assert abs(after["peak"] - peak) < 0.01 and after["mode"] == "blend" and after["alpha"] == 0.5
    assert "The score is made of two halves: the person's worst campaign, and the average" in GUIDE
    before, now = _said(r"In our own run of 22 December 2026 a click took one person from ([\d.]+) to "
                        r"([\d.]+)\.")
    if demo.age == 0:
        assert (score["hrs_before"], score["hrs_now"]) == (float(before), float(now))


def test_the_dollars_a_day_the_guide_asks_for_hold_a_few_calls_without_an_answer():
    """What the caps set aside for a draft of this demo, which a call with no answer keeps for its day
    (N3107)."""
    events = tuple(prompt.Event("e", title, text, tuple(tags), "2027-01-01")
                   for title, text, tags, _ in ds.EVENTS)
    built = prompt.build(prompt.Context(ds.DEMO_NAME, ds.PROFILE["industry"], "en", 2, "credential_harvest",
                                        "HR", events))
    aside = cost.worst_case(built.size, max_tokens=claude.DRAFT_MAX_TOKENS, attempts=caps.ATTEMPTS,
                            fallback=True).call / 1_000_000
    assert round(aside) == 1 and "About one dollar is set aside for each draft" in GUIDE
    asked, tight = _said(r"\| \*\*Dollars a day\*\* \| (\d\.\d\d) or more\. .*? so with (\d\.\d\d) one such "
                         r"call would stop the next draft \|")
    assert 2 * aside > float(tight)                   # one kept, and no room for the next
    assert 4 * aside <= float(asked)                  # the breaker's three kept, and room for one more
