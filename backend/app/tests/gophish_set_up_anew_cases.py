"""A GoPhish that was set up anew counts its campaigns from 1 again, so the number of an old campaign of ours
is another campaign's there (the check of batch K, people-1 and people-2; design calls N3960 to N3963) -
and so it is when an older GoPhish is connected after the new one, or still tells of its own (the check of
those mends; N4021 to N4025). Shared by test_gophish_set_up_anew.py and test_postgres.py.

The new campaign's results were stored on the old one, by its date: whoever failed today was scored as if it
had been a year ago (14.3 Low, not 58.5 High). GoPhish names every recipient by a rid it never gives twice, so
a rid of ours that its campaign does not have says that it is another one: the number is taken off the old
campaign, and GoPhish's gets one of its own."""
from __future__ import annotations

import json
from datetime import timedelta
from unittest import mock

import app.db.base as base
from app.db import models as m
from app.integrations import gophish_sync
from app.tests.campaign_delete_race_cases import _after, at_once
from app.tests.gophish_date_cases import FAILED, NOW, OLD, RECENT, Org, as_kept, listed, stamp
from app.tests.gophish_race_cases import STORE

ANN, BOB, CY = "ann@acme.test", "bob@acme.test", "cy@acme.test"
TOKEN = "beacon-token-of-the-new-gophish"
NEW = (("Email Sent", RECENT), ("Clicked Link", RECENT + timedelta(minutes=5)))
LAUNCH = {"name": "December lure", "template": "T", "page": "P", "smtp": "S", "group": "G", "url": "https://x.test",
          "tier": 3, "attack_vector": "link_only", "authorized": True}


def anew(number: int = 1) -> dict:
    """The new GoPhish's campaign of the number: sent to Ann, who had the old one too, and to Bob; both
    clicked."""
    ann = listed(number, RECENT, RECENT, NEW, rid="new-ann", email=ANN)
    bob = listed(number, RECENT, RECENT, NEW, rid="new-bob", email=BOB)
    return {**ann, "name": "Parcel", "results": ann["results"] + bob["results"],
            "timeline": ann["timeline"] + bob["timeline"]}


def synced() -> tuple[Org, str]:
    """An organisation whose campaign "Ours", Tier 3, was synced from the old GoPhish's number 1; its id."""
    org = Org(listed(1, events=FAILED))
    ours = org.campaign("1")
    with base.SessionLocal() as s:
        s.get(m.Campaign, ours).tier = 3
        s.get(m.Tenant, org.tid).ingest_token = TOKEN
        s.add(m.Employee(tenant_id=org.tid, full_name="Bob", email=BOB, department="F", job_title="C"))
        s.commit()
    assert org.sync()["events_ingested"] == 4
    return org, ours


def record(org: Org) -> dict:
    """{campaign id: what is on record of it}"""
    c, e, t, p = m.Campaign, m.InteractionEvent, m.CampaignTarget, m.Employee
    with base.SessionLocal() as s:
        who = dict(s.query(p.id, p.email).filter_by(tenant_id=org.tid).all())
        return {one.id: {
            "name": one.name, "number": one.external_ref, "date": one.created_at, "tier": one.tier,
            "vector": one.attack_vector.value,
            "people": {who[r.employee_id]: r.gophish_rid for r in s.query(t).filter_by(campaign_id=one.id)},
            "events": sorted((who[r.employee_id], r.event_type.value, r.occurred_at)
                             for r in s.query(e).filter_by(campaign_id=one.id))}
            for one in s.query(c).filter_by(tenant_id=org.tid)}


def happened(*people: str, more=()) -> list:
    """What `anew` says of these people, as it is stored."""
    return sorted([(who, kind, as_kept(at)) for who in people
                   for kind, at in (("sent", NEW[0][1]), ("clicked", NEW[1][1]))] + list(more))


def tell(org: Org, message: str, email: str, rid: str, at=None, number: int = 1) -> dict:
    """GoPhish's webhook of one event - of `anew`, unless it has a time of its own: a send names no rid."""
    return org.client.post(f"/api/v1/integrations/gophish/webhook?tenant_id={org.tid}", json={
        "campaign_id": number, "email": email, "message": message, "time": stamp(at or dict(NEW)[message]),
        "details": "" if message == "Email Sent" else json.dumps({"payload": {"rid": [rid]}})}).json()


def signal(org: Org, rid: str) -> int:
    """The landing page's script, which knows its visitor by the rid alone."""
    return org.client.post(f"/api/v1/integrations/beacon/events?tenant_id={org.tid}", json={
        "token": TOKEN, "rid": rid, "events": [{"type": "field_focus"}]}).status_code


def audited(org: Org, action: str) -> list:
    with base.SessionLocal() as s:
        return [(r.actor, r.detail) for r in s.query(m.AuditLog).filter_by(tenant_id=org.tid, action=action)
                .order_by(m.AuditLog.created_at)]


def _apart(org: Org, ours: str, before: dict, people: dict, events: list, **as_made) -> str:
    """The old campaign is as it was, but for its number; GoPhish's of today has one of its own. Its id."""
    now = record(org)
    assert now.pop(ours) == {**before, "number": None}, now
    [(new, its)] = now.items()
    assert its == {"name": "Parcel", "number": "1", "date": as_kept(RECENT), "tier": 2,
                   "vector": "credential_harvest", **as_made, "people": people, "events": events}, its
    return new


BOTH = {ANN: "new-ann-1", BOB: "new-bob-1"}


def a_sync_gives_gophishs_campaign_one_of_its_own():
    org, ours = synced()
    before = record(org)[ours]
    org.campaigns = [anew()]
    out = org.sync()
    new = _apart(org, ours, before, BOTH, happened(ANN, BOB))
    assert {k: out[k] for k in ("campaigns_unlinked", "campaigns_date_kept", "campaigns_redated",
                                "campaigns_synced", "events_ingested")} == {
        "campaigns_unlinked": 1, "campaigns_date_kept": 0, "campaigns_redated": 0, "campaigns_synced": 1,
        "events_ingested": 4}, out
    assert [d.get("number_taken_from") for d in out["details"]] == [["Ours"]]
    assert audited(org, "unlink_gophish") == [("gophish-sync", {
        "campaign": ours, "external_ref": "1", "linked_now": new, "events_moved": 0})]
    assert audited(org, "sync_gophish")[-1][1]["campaigns_unlinked"] == 1
    kept = org.kept()
    again = org.sync()
    assert (org.kept(), again["campaigns_unlinked"], again["events_ingested"]) == (kept, 0, 0)


def what_came_before_that_sync_is_the_new_campaigns():
    """The new GoPhish's webhooks and its page's script, while the number was still the old campaign's. Ann
    has a rid on it already, so an event of hers with another one is left to the sync. Bob was never sent the
    old one. What the old GoPhish told on its last day, by its own rid, stays."""
    org, ours = synced()
    last = RECENT - timedelta(hours=3)
    assert tell(org, "Email Reported", ANN, "r1-1", last)["status"] == "recorded"
    before = record(org)[ours]
    assert (ANN, "reported", as_kept(last)) in before["events"]
    assert tell(org, "Email Sent", ANN, "")["status"] == "recorded"
    assert tell(org, "Clicked Link", ANN, "new-ann-1") == {"status": "unmapped", "reasons": ["another_rid"]}
    assert [tell(org, message, BOB, "new-bob-1")["status"] for message, _ in NEW] == ["recorded"] * 2
    assert signal(org, "new-bob-1") == 202
    assert record(org)[ours]["people"] == {ANN: "r1-1", BOB: "new-bob-1"}
    [focus] = [one for one in record(org)[ours]["events"] if one[1] == "field_focus"]
    org.campaigns = [anew()]
    out = org.sync()
    new = _apart(org, ours, before, BOTH, happened(ANN, BOB, more=[focus]))
    assert (out["campaigns_unlinked"], out["events_ingested"], out["skipped_existing"]) == (1, 1, 3), out
    assert audited(org, "unlink_gophish")[0][1] == {"campaign": ours, "external_ref": "1", "linked_now": new,
                                                    "events_moved": 4}
    assert signal(org, "r1-1") == 202 and signal(org, "new-bob-1") == 202      # each on its own campaign
    kinds = {cid: [(who, kind) for who, kind, _ in one["events"] if kind == "field_focus"]
             for cid, one in record(org).items()}
    assert kinds == {ours: [(ANN, "field_focus")], new: [(BOB, "field_focus")]}


def a_person_of_both_whose_old_row_had_no_rid_keeps_the_old_events():
    """The old campaign is known from webhooks of before the rids were kept: Bob's row on it has none, and
    gets the new campaign's from his click. His events are parted by their time; his row stays on the old one,
    without it."""
    org, ours = synced()
    with base.SessionLocal() as s:
        bob = s.query(m.Employee.id).filter_by(tenant_id=org.tid, email=BOB).scalar()
        old = NOW - timedelta(days=300)
        s.add(m.CampaignTarget(tenant_id=org.tid, campaign_id=ours, employee_id=bob, effective_tier=2,
                               assigned_vector=m.AttackVector.credential_harvest))
        s.add(m.InteractionEvent(tenant_id=org.tid, campaign_id=ours, employee_id=bob, occurred_at=old,
                                 event_type=m.EventType.submitted))
        s.commit()
    before = record(org)[ours]
    assert tell(org, "Clicked Link", BOB, "new-bob-1")["status"] == "recorded"
    org.campaigns = [anew()]
    org.sync()
    _apart(org, ours, before, BOTH, happened(ANN, BOB))


def results_of_both_that_an_earlier_version_kept_together_are_parted():
    """Syncs of before this rule stored the new campaign on the old one, and gave Ann the new one's rid there.
    Cy had the old one alone, and his rid still says what it was - of his report too, which came when the new
    GoPhish was running already."""
    org, ours = synced()
    cy = listed(1, events=(*FAILED, ("Email Reported", RECENT + timedelta(minutes=9))), rid="r3",
                email="cy@acme.test")
    org.campaigns[0]["results"] += cy["results"]
    org.campaigns[0]["timeline"] += cy["timeline"]
    org.sync()
    before = record(org)[ours]
    org.campaigns = [anew()]
    with mock.patch.object(gophish_sync, "take_number_off", lambda *_: []):
        assert org.sync()["events_ingested"] == 4
    assert record(org)[ours]["people"] == {**BOTH, "cy@acme.test": "r3-1"}
    out = org.sync()
    _apart(org, ours, {**before, "people": {ANN: None, "cy@acme.test": "r3-1"}}, BOTH, happened(ANN, BOB))
    assert (out["campaigns_unlinked"], out["events_ingested"], out["skipped_existing"]) == (1, 0, 4)


def one_made_in_manage_for_the_new_number_stays_linked():
    """Made before the first sync, with the number, its tier and its vector, as the guide says."""
    org, ours = synced()
    before = record(org)[ours]
    org.campaigns = [anew()]
    made = org.ask("POST", "/manage/campaigns", {
        "name": "Made for it", "tier": 1, "attack_vector": "link_only", "status": "running",
        "external_ref": "1"}, 201)["id"]
    out = org.sync()
    assert _apart(org, ours, before, BOTH, happened(ANN, BOB), name="Made for it", tier=1,
                  vector="link_only") == made
    assert (out["campaigns_unlinked"], out["campaigns_redated"]) == (1, 0)


def one_made_in_manage_for_a_campaign_still_to_go_out_stays_linked():
    """Its number is right, and nothing of it is older than its launch."""
    later = NOW + timedelta(days=9)
    org = Org({**listed(5, later, NOW), "timeline": []})
    cid = org.campaign("5")
    for _ in range(2):
        out = org.sync()
        assert (out["campaigns_unlinked"], out["campaigns_date_kept"]) == (0, 0)
        assert org.dates() == {"5": as_kept(later)}
    assert list(record(org)) == [cid]


def a_number_put_right_by_hand_stays():
    """Linked to #1 by mistake and synced, then linked to its own #7: it has events from before #7's launch,
    and every rid of its own is #7's. It keeps its number, and the date of its oldest results (N3862)."""
    org, ours = synced()
    org.campaigns.append(anew(7))
    org.ask("POST", f"/campaigns/{ours}/link", {"external_ref": "7"})
    org.campaigns = org.campaigns[1:]
    for _ in range(2):
        out = org.sync()
        assert (out["campaigns_unlinked"], out["campaigns_date_kept"]) == (0, 1)
        [(cid, it)] = record(org).items()
        assert (cid, it["number"], it["date"]) == (ours, "7", as_kept(OLD))


def a_launch_from_our_console_is_never_an_older_campaign():
    """GoPhish sends as soon as it has the launch, so its webhooks can come before the launch is on record:
    they are the new campaign's too. An old campaign that nobody did anything in has no event, only its
    people's rids; nor has one that was still to go out."""
    for old_one in ("as synced", "nothing happened", "still to go out"):
        org, ours = synced()
        if old_one != "as synced":
            with base.SessionLocal() as s:
                s.query(m.InteractionEvent).filter_by(campaign_id=ours).delete()
                if old_one == "still to go out":
                    s.get(m.Campaign, ours).created_at = NOW + timedelta(days=9)
                s.commit()
        before = record(org)[ours]
        one, says = anew(), org._says

        def answer(what, org=org, says=says):
            if what is org.launched:
                assert tell(org, "Email Sent", ANN, "")["status"] == "recorded"
                for message, _ in NEW:
                    assert tell(org, message, BOB, "new-bob-1")["status"] == "recorded"
            return says(what)
        org.launched = {k: one[k] for k in ("id", "status", "results", "launch_date", "created_date")}
        org._says = answer
        said = org.ask("POST", "/manage/integration/gophish/campaigns/launch", LAUNCH)
        org._says = says
        so_far = [one for one in happened(ANN, BOB) if one[:2] != (ANN, "clicked")]
        new = _apart(org, ours, before, BOTH, so_far, name="December lure", tier=3, vector="link_only")
        assert said["local_campaign_id"] == new
        assert said["warning"] == (
            "GoPhish gave this campaign the number 1, which an older campaign here had: Ours. The older one "
            "keeps its results and its date, and has no GoPhish number now.")
        [(actor, detail)] = audited(org, "unlink_gophish")
        assert "@" in actor and detail == {"campaign": ours, "external_ref": "1", "linked_now": new,
                                           "events_moved": 3}
        org.campaigns = [one]
        out = org.sync()
        assert (out["campaigns_unlinked"], out["campaigns_date_kept"], out["events_ingested"]) == (0, 0, 1)
        _apart(org, ours, before, BOTH, happened(ANN, BOB), name="December lure", tier=3, vector="link_only")


def set_up_anew_within_a_day_a_launch_knows_it_and_a_sync_does_not():
    """The guide says so. Nothing of the old campaign is older than the launch: the ids alone say that it is
    another one, and to a sync a rid that GoPhish does not list may be one that somebody tried the webhook
    with."""
    for by_launch in (True, False):
        org = Org(listed(1, NOW - timedelta(hours=9), NOW - timedelta(hours=9),
                         (("Clicked Link", NOW - timedelta(hours=8)),)))
        org.sync()
        [ours] = record(org)
        org.campaigns = [anew()]
        if by_launch:
            org.launched = {k: anew()[k] for k in ("id", "status", "results", "launch_date", "created_date")}
            org.ask("POST", "/manage/integration/gophish/campaigns/launch", LAUNCH)
            assert record(org)[ours]["number"] is None
        assert org.sync()["campaigns_unlinked"] == 0
        assert len(record(org)) == (2 if by_launch else 1)


def back_on_the_gophish_of_before_each_campaign_has_its_number_again():
    """The connection leads to the new GoPhish, back to the old one, and to the new one again: each number is
    that of the campaign whose rids GoPhish lists. The new campaign was dated by the old one's launch, so
    whoever had failed it was Low, and the old one's results were stored a second time."""
    org, ours = synced()
    before, theirs = record(org)[ours], org.campaigns
    org.campaigns = [anew()]
    assert tell(org, "Email Sent", BOB, "")["status"] == "recorded"
    org.sync()
    [new] = set(record(org)) - {ours}
    after = record(org)[new]
    assert after["number"] == "1"
    late = RECENT + timedelta(minutes=30)
    for again in range(2):
        org.campaigns = theirs
        if not again:       # a last click told by the old GoPhish: the rid is the old campaign's (N4024)
            assert tell(org, "Clicked Link", ANN, "r1-1", late)["status"] == "recorded"
            before["events"] = sorted([*before["events"], (ANN, "clicked", as_kept(late))])
        out = org.sync()
        assert record(org) == {ours: before, new: {**after, "number": None}}
        assert (out["campaigns_unlinked"], out["campaigns_redated"], out["events_ingested"]) == (1, 0, 0)
        assert audited(org, "unlink_gophish")[-1][1] == {
            "campaign": new, "external_ref": "1", "linked_now": ours, "events_moved": 0}
        org.campaigns = [anew()]
        out = org.sync()
        assert record(org) == {ours: {**before, "number": None}, new: after}
        assert (out["campaigns_unlinked"], out["events_ingested"]) == (1, 0)
    org.ask("DELETE", f"/manage/campaigns/{new}")
    org.campaigns = theirs
    assert (org.sync()["campaigns_unlinked"], record(org)) == (0, {ours: before})


def _with(one: dict, *others: dict) -> dict:
    """`one` with the recipients and the events of the others too."""
    return {**one, **{k: sum((it[k] for it in (one, *others)), []) for k in ("results", "timeline")}}


def _kept(who: str, events) -> list:
    """The events of `listed`, as they are stored."""
    return [(who, gophish_sync._EVENT_MAP[message], as_kept(at)) for message, at in events]


def an_older_gophish_connected_second_gets_campaigns_of_its_own():
    """The new GoPhish came first here, then the one of before, whose number 1 is a year older than ours. Ours
    was dated back to that launch and got its people, so whoever had failed it was Low (number-1 of the check
    of these mends; N4021). The old one still runs, and its webhook told of the number while it was ours: of
    Cy, who never got ours, and of Bob, whose row on ours has no rid (from before they were kept). What names
    no rid is parted by GoPhish's own list: its sends are as late as ours, and Bob's click by the sync is
    ours (N4022)."""
    org = Org(anew())
    org.ask("POST", "/manage/employees", {"full_name": "Cy", "email": CY, "department": "F",
                                          "job_title": "C"}, 201)
    org.sync()
    [ours] = record(org)
    org.ask("PATCH", f"/manage/campaigns/{ours}", {"tier": 3})
    before = record(org)[ours]
    with base.SessionLocal() as s:
        s.query(m.CampaignTarget).filter_by(tenant_id=org.tid, gophish_rid="new-bob-1").update(
            {"gophish_rid": None})
        s.commit()
    theirs, late = listed(1, events=FAILED), (("Email Sent", RECENT + timedelta(minutes=60)),
                                              ("Clicked Link", RECENT + timedelta(minutes=65)))
    for email, rid in ((CY, "r3"), (BOB, "r2")):
        for message, at in late:
            assert tell(org, message, email, f"{rid}-1", at)["status"] == "recorded"
        theirs = _with(theirs, listed(1, events=late, rid=rid, email=email))
    assert signal(org, "r3-1") == 202
    [focus] = [one for one in record(org)[ours]["events"] if one[1] == "field_focus"]
    org.campaigns = [theirs]
    out = org.sync()
    now = record(org)
    assert now.pop(ours) == {**before, "number": None, "people": {**BOTH, BOB: None}}, now
    [(old, its)] = now.items()
    assert its == {"name": "GoPhish 1", "number": "1", "date": as_kept(OLD), "tier": 2,
                   "vector": "credential_harvest", "people": {ANN: "r1-1", BOB: "r2-1", CY: "r3-1"},
                   "events": sorted([*_kept(ANN, FAILED), *_kept(BOB, late), *_kept(CY, late), focus])}, its
    assert (out["campaigns_unlinked"], out["campaigns_redated"], out["events_ingested"]) == (1, 0, 4), out
    assert [d.get("number_taken_from") for d in out["details"]] == [["Parcel"]]
    assert audited(org, "unlink_gophish") == [("gophish-sync", {
        "campaign": ours, "external_ref": "1", "linked_now": old, "events_moved": 5})]
    kept = org.kept()
    again = org.sync()
    assert (org.kept(), again["campaigns_unlinked"], again["events_ingested"]) == (kept, 0, 0)


def back_on_the_gophish_of_before_a_campaign_never_fetched_gets_one_of_its_own():
    """The guide's way back. The old GoPhish launched its number 2 after the last sync with it, and the new
    one has a number 2 by now: that one was dated back, and Bob, who clicked in it today, with it (N4021).
    The old GoPhish lists no event of its number 2, so a send that is on record is not its."""
    org, ours = synced()
    first, later = record(org)[ours], NOW - timedelta(days=200)
    theirs = [*org.campaigns, listed(2, later, later, rid="r2", email=BOB)]
    org.campaigns = [anew(1), {**anew(2), "name": "Parcel 2"}]
    org.sync()
    for number in (1, 2):
        assert tell(org, "Email Sent", BOB, "", NOW, number)["status"] == "recorded"
    new = {one["name"]: one for cid, one in record(org).items() if cid != ours}
    assert {name: one["number"] for name, one in new.items()} == {"Parcel": "1", "Parcel 2": "2"}
    org.campaigns = theirs
    assert [org.sync()["campaigns_unlinked"] for _ in range(2)] == [2, 0]
    now = {one["name"]: one for one in record(org).values()}
    assert now.pop("GoPhish 2") == {
        "name": "GoPhish 2", "number": "2", "date": as_kept(later), "tier": 2, "vector": "credential_harvest",
        "people": {BOB: "r2-2"}, "events": []}
    assert now == {"Ours": first, **{name: {**one, "number": None} for name, one in new.items()}}


def an_address_changed_before_that_sync_makes_nobody_twice():
    """The new GoPhish told of Bob while the number was still the old campaign's, then his address changed.
    His rid went with his row there, so the sync knew him by the address alone: a second person, with every
    event once more (number-2 of the check of these mends; N4023)."""
    org, ours = synced()
    before = record(org)[ours]
    for message, _ in NEW:
        assert tell(org, message, BOB, "new-bob-1")["status"] == "recorded"
    with base.SessionLocal() as s:
        bob = s.query(m.Employee.id).filter_by(tenant_id=org.tid, email=BOB).scalar()
    org.ask("PATCH", f"/manage/employees/{bob}", {"email": "robert@acme.test"})
    org.campaigns = [anew()]
    out = org.sync()
    _apart(org, ours, before, {ANN: "new-ann-1", "robert@acme.test": "new-bob-1"},
           sorted(happened(ANN) + [("robert@acme.test", *rest) for _, *rest in happened(BOB)]))
    assert (out["employees_created"], out["events_ingested"], out["skipped_existing"]) == (0, 2, 2), out


def a_late_event_of_the_old_gophish_is_the_old_campaigns():
    """The old GoPhish still runs, with its webhook, when the new one has the number here. Cy, who had the
    old email alone, opens it today: the click and the form were the new campaign's, which Cy never got (58.5
    High). Ann had both, and hers were left out (edges-1 and number-3 of the check of these mends; N4024).
    The rid says whose they are, and which campaign's; that one has no number now, and gets none by it."""
    org, ours = synced()
    org.campaigns[0] = _with(org.campaigns[0], listed(1, events=FAILED[:1], rid="r3", email=CY))
    org.sync()
    theirs, late = org.campaigns, RECENT + timedelta(minutes=30)
    org.campaigns = [anew()]
    org.sync()
    now = record(org)
    for who, rid in ((CY, "r3-1"), (ANN, "r1-1")):
        for message, kind in (("Clicked Link", "clicked"), ("Submitted Data", "submitted")):
            for status in ("recorded", "duplicate"):
                said = tell(org, message, who, rid, late)
                assert (said["status"], said["campaign_id"]) == (status, ours)
            now[ours]["events"].append((who, kind, as_kept(late)))
    now[ours]["events"].sort()
    assert record(org) == now and now[ours]["number"] is None
    org.sync()
    assert record(org) == now
    told = [listed(1, events=(("Clicked Link", late), ("Submitted Data", late)), rid=rid, email=who)
            for who, rid in ((CY, "r3"), (ANN, "r1"))]
    org.campaigns = [_with(theirs[0], *({**one, "results": []} for one in told))]
    assert org.sync()["events_ingested"] == 0           # the old GoPhish lists the same events
    assert record(org)[ours] == {**now[ours], "number": "1"}


def one_told_while_that_sync_takes_the_number_off_is_stored_too():
    """The webhook has looked the number up, then the sync takes it off: the old campaign is read again, with
    the rid, and has none."""
    org, ours = synced()
    before, late = record(org)[ours], RECENT + timedelta(minutes=30)
    org.campaigns = [anew()]
    assert at_once(lambda: tell(org, "Clicked Link", ANN, "r1-1", late)["status"],
                   lambda: org.sync()["campaigns_unlinked"], "SELECT campaigns.", _after) == ("recorded", 1)
    _apart(org, ours, {**before, "events": sorted([*before["events"], (ANN, "clicked", as_kept(late))])},
           BOTH, happened(ANN, BOB))


def two_first_events_of_a_person_at_the_same_moment_both_stay():
    """The click has looked for its rid and found nobody, then the open is stored, with the same rid: the
    click was refused as another campaign's (the check of these mends; N4025)."""
    org = Org(listed(1, RECENT, RECENT))
    ours = org.campaign("1", RECENT)
    both = [lambda message=message: tell(org, message, ANN, "r1-1", RECENT)["status"]
            for message in ("Clicked Link", "Email Opened")]
    assert at_once(*both, "SELECT employees") == ("recorded", "recorded")
    assert record(org)[ours]["events"] == [(ANN, kind, as_kept(RECENT)) for kind in ("clicked", "opened")]
    assert record(org)[ours]["people"] == {ANN: "r1-1"}


def a_webhook_at_that_moment_leaves_nothing_on_the_old_campaign():
    """The webhook is about to store Bob's click on the old campaign: the sync waits for its commit and hands
    the click over. Or the sync has taken the number off and is not committed yet: the webhook waits, finds
    the number gone and stores nothing - the sync has the event itself. The same when Bob's rid is on record
    already, with the old campaign, and is handed over at that moment."""
    for first in ("the webhook", "the sync", "the sync, his rid on record"):
        org, ours = synced()
        before, more = record(org)[ours], []
        if "rid" in first:
            assert tell(org, "Email Opened", BOB, "new-bob-1", RECENT)["status"] == "recorded"
            more = [(BOB, "opened", as_kept(RECENT))]
        org.campaigns = [anew()]
        both = [lambda org=org: tell(org, "Clicked Link", BOB, "new-bob-1")["status"],
                lambda org=org: org.sync()["campaigns_unlinked"]]
        if first == "the webhook":
            assert at_once(*both, STORE) == ("recorded", 1)
        else:
            assert at_once(*both[::-1], "INSERT INTO campaign_targets") == (1, "ignored")
        _apart(org, ours, before, BOTH, happened(ANN, BOB, more=more))


CASES = [a_sync_gives_gophishs_campaign_one_of_its_own, what_came_before_that_sync_is_the_new_campaigns,
         a_person_of_both_whose_old_row_had_no_rid_keeps_the_old_events,
         results_of_both_that_an_earlier_version_kept_together_are_parted,
         one_made_in_manage_for_the_new_number_stays_linked,
         one_made_in_manage_for_a_campaign_still_to_go_out_stays_linked, a_number_put_right_by_hand_stays,
         a_launch_from_our_console_is_never_an_older_campaign,
         set_up_anew_within_a_day_a_launch_knows_it_and_a_sync_does_not,
         back_on_the_gophish_of_before_each_campaign_has_its_number_again,
         an_older_gophish_connected_second_gets_campaigns_of_its_own,
         back_on_the_gophish_of_before_a_campaign_never_fetched_gets_one_of_its_own,
         an_address_changed_before_that_sync_makes_nobody_twice,
         a_late_event_of_the_old_gophish_is_the_old_campaigns,
         one_told_while_that_sync_takes_the_number_off_is_stored_too,
         two_first_events_of_a_person_at_the_same_moment_both_stay,
         a_webhook_at_that_moment_leaves_nothing_on_the_old_campaign]
