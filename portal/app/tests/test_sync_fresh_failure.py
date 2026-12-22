"""Phase 9b (the user's answer 6, "Count failures, this round"; the manager's N2920, N2921): while a person
is High or Critical, a fresh failure - a new module "after a phishing failure" - is a new campaign ENGAGED
WITH (PhishAwareness's `campaigns_engaged` rose: a click or deeper), or the band worsened (unchanged). It was
a new campaign SCORED, and a campaign is scored on any event, a report or an open too: an elevated person who
reported a new simulation, or only opened it, was given a module for a failure (GATE1_PHASE9B.md 6.1: 62 of
237 weekly modules on the sample).

The account keeps both counts from the last look (last_campaigns_scored, last_campaigns_engaged) and the
sync compares. When the engaged count is not known on one side - an account from before this change, at its
first sync (NULL kept); a PhishAwareness that sends none (an older one); the null PhishAwareness sends since
its F2 fix (N2926) for a person whose stored scores are from before its first recompute after its upgrade -
that sync goes by the old rule: a new campaign scored (N2921). The fake PhishAwareness (conftest.FakePA)
stands in for the HTTP calls only; remediation.sync_user runs as it does in the portal.

The same rule judges the answer of a floor write (N3001, the review's P5): PhishAwareness recomputes the whole
organisation for it, so the answer can hold a click no sync has seen - since its F2 fix the signal serves
the scores the last recompute stored. It is compared before it is kept, at the end of onboarding and at a
sync that pushes a floor that did not arrive; the band the floor itself sets is no failure.
"""
import ast
import inspect
import re
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

import app.db as dbm
from app import models as m
from app import pa_client as pa
from app import remediation as rem
from app.config import settings
from app.tests.accounts import employee, make_employee
from app.tests.conftest import auth, complete_assignment, set_setting

REPO = Path(__file__).resolve().parents[3]

ANN = "ann@acme.test"
NOW = datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc)


def _set(**values):
    with dbm.SessionLocal() as db:
        user = db.query(m.PortalUser).filter_by(email=ANN).one()
        for key, value in values.items():
            setattr(user, key, value)
        db.commit()


def _account(fake_pa, hrs, band, scored, engaged):
    """Ann, onboarded and active, as the last sync left her - PhishAwareness says the same now and has her
    floor (no floor is pushed in these syncs)."""
    make_employee(fake_pa, ANN)
    fake_pa.emps[ANN]["risk_floor"] = 35.0
    fake_pa.set_state(ANN, hrs, band=band, campaigns=scored, engaged=engaged)
    _set(last_hrs=float(hrs), last_band=band, last_campaigns_scored=scored, last_campaigns_engaged=engaged,
         onboarded_at=NOW, status=m.STATUS_ACTIVE)


def _kept() -> dict:
    """What Ann has and keeps now: her phishing-failure modules, the snapshot the next look compares with
    (HRS, band, campaigns scored, engaged), her status and her in-person clock."""
    with dbm.SessionLocal() as db:
        user = db.query(m.PortalUser).filter_by(email=ANN).one()
        failures = db.query(m.Assignment).filter_by(user_id=user.id, reason=m.REASON_FAILURE).count()
        return {"failures": failures,
                "snapshot": (user.last_hrs, user.last_band, user.last_campaigns_scored,
                             user.last_campaigns_engaged),
                "status": user.status, "elevated_since": user.elevated_since}


def _synced() -> dict:
    """One sync of Ann: its actions, and _kept() after it."""
    with dbm.SessionLocal() as db:
        res = rem.sync_user(db, db.query(m.PortalUser).filter_by(email=ANN).one(), now=NOW)
    return {"actions": res["actions"], **_kept()}


def _sync() -> tuple[bool, int, tuple]:
    """One sync of Ann: was a remediation module given ("remediation:..." among its actions), how many
    phishing-failure modules she has open, and the counts kept for the next sync."""
    out = _synced()
    given = any(action.startswith("remediation:") for action in out["actions"])
    return given, out["failures"], out["snapshot"][2:]


# Ann was High: 60, the campaigns scored and of them those engaged with as `before` says (one engaged with:
# her last failure). What PhishAwareness says now - both counts as its last recompute stored them, with the
# scores (since its F2 fix, N2926: a click shows at the first sync after the next recompute, and the
# engaged are never more than the scored) - and whether that is a fresh failure - by hand, from the rule
# (elevated now, AND the engaged count rose OR the band worsened):
@pytest.mark.parametrize("case,before,hrs,band,scored,engaged,module", [
    # a report: +1 scored, +0 engaged (its credit pulls her down a little, still High) - none
    ("reported a new simulation", (1, 1), 52.0, "High", 2, 1, False),
    # an open alone: +1 scored, +0 engaged, High - none
    ("only opened a new one", (1, 1), 61.0, "High", 2, 1, False),
    # a click: +1 engaged - a repeat failure in the same band: one
    ("clicked a new one", (1, 1), 66.0, "High", 2, 2, True),
    # a click on a campaign she had only reported (2 scored, 1 engaged), stored by the next recompute: the
    # same 2 scored, +1 engaged - one; only the engaged count shows it (the scored count did not rise)
    ("clicked one she had reported", (2, 1), 66.0, "High", 2, 2, True),
    # High -> Critical, no new campaign (a recompute or a floor): the band worsened - one (unchanged)
    ("the band worsened alone", (1, 1), 80.0, "Critical", 1, 1, True),
])
def test_only_a_new_campaign_engaged_with_or_a_worse_band_is_a_fresh_failure(
        fake_pa, case, before, hrs, band, scored, engaged, module):
    _account(fake_pa, 60.0, "High", *before)
    fake_pa.set_state(ANN, hrs, band=band, campaigns=scored, engaged=engaged)
    given, failures, kept = _sync()
    assert (given, failures) == ((True, 1) if module else (False, 0)), case
    assert kept == (scored, engaged), case                 # what the next sync compares with


def test_a_campaign_deleted_is_no_failure(fake_pa):
    """High (70; 3 scored, 2 engaged). A campaign she engaged with is deleted in the console and the scores
    recomputed: 62, High, 2 and 1 - the count fell, nothing new: no module; 1 is kept. Then a click: 3 and
    2 - a rise from the count kept: one module."""
    _account(fake_pa, 70.0, "High", 3, 2)
    fake_pa.set_state(ANN, 62.0, band="High", campaigns=2, engaged=1)
    assert _sync() == (False, 0, (2, 1))
    fake_pa.set_state(ANN, 66.0, band="High", campaigns=3, engaged=2)
    assert _sync() == (True, 1, (3, 2))


def test_nobody_below_high_is_given_a_module(fake_pa):
    """Moderate (40; 1 scored, 1 engaged), then a click: Moderate 45, 2 and 2 - the engaged count rose, but
    she is not elevated: no module (unchanged); the counts are kept."""
    _account(fake_pa, 40.0, "Moderate", 1, 1)
    fake_pa.set_state(ANN, 45.0, band="Moderate", campaigns=2, engaged=2)
    assert _sync() == (False, 0, (2, 2))


def test_an_account_from_before_goes_by_the_old_rule_once(fake_pa):
    """Its engaged count is not known (NULL - the column the upgrade added, db._patch_schema): at its first
    sync a new SCORED campaign is a fresh failure, as before - here a report (1 -> 2 scored, 1 engaged):
    one module, a failure is never passed over for want of the count - and the count PhishAwareness sent
    is kept (1). At the next sync another report (2 -> 3 scored, still 1 engaged) is none: the new rule
    holds from then on."""
    _account(fake_pa, 60.0, "High", 1, 1)
    _set(last_campaigns_engaged=None)
    fake_pa.set_state(ANN, 55.0, band="High", campaigns=2, engaged=1)
    assert _sync() == (True, 1, (2, 1))
    fake_pa.set_state(ANN, 52.0, band="High", campaigns=3, engaged=1)
    assert _sync() == (False, 1, (3, 1))


def test_a_phishawareness_that_sends_no_count_goes_by_the_old_rule(fake_pa):
    """An older PhishAwareness sends no campaigns_engaged: the sync goes by the old rule - a new scored
    campaign (1 -> 2) is a fresh failure: one module - and keeps no count (NULL: none known; 1 was kept).
    Its next sync brings nothing new (2 scored): none. Once PhishAwareness is upgraded and says 1, that
    sync still goes by the old rule (2 -> 2 scored: none) and keeps the 1; a click after (2 engaged) is a
    fresh failure - the module she has open is given again (the ladder: it is her level until done)."""
    _account(fake_pa, 60.0, "High", 1, 1)
    del fake_pa.emps[ANN]["campaigns_engaged"]
    fake_pa.set_state(ANN, 55.0, band="High", campaigns=2)
    assert _sync() == (True, 1, (2, None))
    assert _sync() == (False, 1, (2, None))
    fake_pa.set_state(ANN, 55.0, band="High", campaigns=2, engaged=1)
    assert _sync() == (False, 1, (2, 1))
    fake_pa.set_state(ANN, 66.0, band="High", campaigns=3, engaged=2)
    assert _sync() == (True, 1, (3, 2))


@pytest.mark.parametrize("sent,kept", [
    (3, 3), (0, 0),                                   # a count: kept
    ("missing", None), (None, None),                  # none sent: not known
    ("3", None), (2.5, None), (True, None), (-1, None),   # no count: a text, a fraction, a yes, below 0
])
def test_only_a_whole_count_is_kept(fake_pa, sent, kept):
    """What the account keeps of the count PhishAwareness sends: a whole number, 0 or more; anything else is
    no count (NULL), and that sync goes by the old rule. Three campaigns scored: a count of 3 sent is one
    PhishAwareness can serve (never more engaged than scored)."""
    _account(fake_pa, 30.0, "Moderate", 3, 1)
    if sent == "missing":
        del fake_pa.emps[ANN]["campaigns_engaged"]
    else:
        fake_pa.emps[ANN]["campaigns_engaged"] = sent
    assert _sync()[2] == (3, kept)


@pytest.mark.parametrize("answer", ["set_state", "get_by_email", "list_signals", "set_risk_floor",
                                    "set_inperson_flag"])
def test_the_fake_never_serves_more_campaigns_engaged_than_scored(fake_pa, answer):
    """The review's P6 = M6: since PhishAwareness's F2 fix (N2926) both counts are stored at the same
    recompute, the engaged among the scored - a state with more engaged than scored is one it never serves,
    and a test of the sync must not model it. The fake refuses it: set_state at once (nothing changed), and
    every answer that carries a record - here a count written into the record by hand (1 scored, 2
    engaged)."""
    make_employee(fake_pa, ANN)
    fake_pa.set_state(ANN, 60.0, band="High", campaigns=1, engaged=1)
    record = fake_pa.emps[ANN]
    with pytest.raises(AssertionError, match="never serves 2 campaigns engaged with of 1 scored"):
        if answer == "set_state":
            fake_pa.set_state(ANN, 66.0, band="High", campaigns=1, engaged=2)
        else:
            record["campaigns_engaged"] = 2
            call = getattr(fake_pa, answer)
            {"get_by_email": lambda: call(None, ANN), "list_signals": lambda: call(None),
             "set_risk_floor": lambda: call(None, record["employee_id"], 35.0),
             "set_inperson_flag": lambda: call(None, record["employee_id"], False)}[answer]()
    if answer == "set_state":
        assert (record["hrs"], record["campaigns_scored"], record["campaigns_engaged"]) == (60.0, 1, 1)


# --- the floor write's answer: compared before it is kept (N3001, the review's P5) ---------------------
LEVEL_1 = "remediation:remediation-spotting-phishing"        # the action of the ladder's first module


def _floor_not_pushed(fake_pa):
    """Ann's floor is not in PhishAwareness (its push at the end of her onboarding failed): every sync
    pushes it (remediation._push_missing_floor)."""
    fake_pa.emps[ANN]["risk_floor"] = None


def test_a_failure_in_the_floor_writes_answer_is_not_lost(fake_pa):
    """The review's P5: Ann is High (60; 1 scored, 1 engaged), onboarded, her floor not in PhishAwareness.
    At 02:00 PhishAwareness's recompute stored 60, High, 1 and 1. At 10:00 she clicks a new simulation: in
    its events, not in the stored scores. At 10:05 the sync's signal is the stored row - nothing new: no
    module from it. The sync pushes the floor (35); PhishAwareness recomputes the whole organisation for the
    write, and its answer holds the click: 66, High, 2 scored, 2 engaged - the floor below her score changes
    nothing. Compared with the kept 1 and 1 before it is kept: a new campaign engaged with while High - one
    module "after a phishing failure", her status remediation (it was kept unseen: after the next recompute
    the stored row equals the kept one - the failure lost, not delayed). The next sync (the stored row now
    that recompute's: 66, 2, 2; the floor there): nothing new - the same one module, none more."""
    _account(fake_pa, 60.0, "High", 1, 1)
    _floor_not_pushed(fake_pa)
    fake_pa.not_recomputed_yet(ANN, 66.0, band="High", campaigns=2, engaged=2)
    out = _synced()
    assert "floor_pushed" in out["actions"] and LEVEL_1 in out["actions"]
    assert (out["failures"], out["snapshot"]) == (1, (66.0, "High", 2, 2))
    assert out["status"] == m.STATUS_REMEDIATION
    out = _synced()
    assert out["actions"] == [] and out["failures"] == 1 and out["snapshot"] == (66.0, "High", 2, 2)


def test_a_band_climb_in_the_floor_writes_answer_above_the_floor_is_a_failure(fake_pa):
    """The sync's other half of the rule, at the answer: Ann is Moderate (45; 1 scored, 1 engaged - a click),
    her floor not pushed. Since the last recompute she has given her password on that campaign: the same
    campaigns, a deeper step - the answer: 55, High, 1 and 1. Her score is above the floor (35), so the band
    is hers, not the floor's: it climbed while High - one module."""
    _account(fake_pa, 45.0, "Moderate", 1, 1)
    _floor_not_pushed(fake_pa)
    fake_pa.not_recomputed_yet(ANN, 55.0, band="High", campaigns=1, engaged=1)
    out = _synced()
    assert "floor_pushed" in out["actions"] and LEVEL_1 in out["actions"]
    assert (out["failures"], out["snapshot"]) == (1, (55.0, "High", 1, 1))


def test_nobody_below_high_is_given_a_module_at_the_floor_writes_answer(fake_pa):
    """Moderate (40; 1 and 1), her floor not pushed; the answer holds a click since the last recompute: 45,
    still Moderate, 2 and 2 - the engaged count rose, but she is not elevated: no module, as at a sync; the
    answer is kept."""
    _account(fake_pa, 40.0, "Moderate", 1, 1)
    _floor_not_pushed(fake_pa)
    fake_pa.not_recomputed_yet(ANN, 45.0, band="Moderate", campaigns=2, engaged=2)
    out = _synced()
    assert "floor_pushed" in out["actions"] and not any(a.startswith("remediation:") for a in out["actions"])
    assert (out["failures"], out["snapshot"]) == (0, (45.0, "Moderate", 2, 2))


# the floor an administrator set (the portal's Settings; the default 35) and the band PhishAwareness gives a
# score held at it - to the HRS's one decimal: 52.36 is held at 52.4 - by its bands (Low 0-24, Moderate
# 25-49, High 50-74, Critical 75-100)
FLOORS = [(35.0, 35.0, "Moderate"), (52.36, 52.4, "High"), (60.0, 60.0, "High"), (80.0, 80.0, "Critical")]


@pytest.mark.parametrize("floor,held,band", FLOORS)
def test_the_band_the_floor_itself_sets_is_no_failure(fake_pa, floor, held, band):
    """A new hire's first floor, pushed by a sync: nothing scored (0, Low; 0 and 0). The answer: her score
    held at the floor, with its band - elevated with a floor of 50 or more -, nothing new: the band is the
    floor's, nothing she did - no module. The answer is kept: the next sync compares with it."""
    set_setting(onboarding_floor=floor)
    _account(fake_pa, 0.0, "Low", 0, 0)
    _floor_not_pushed(fake_pa)
    out = _synced()
    assert "floor_pushed" in out["actions"] and not any(a.startswith("remediation:") for a in out["actions"])
    assert (out["failures"], out["snapshot"], out["status"]) == (0, (held, band, 0, 0), m.STATUS_ACTIVE)


def test_two_failures_at_one_sync_give_one_module(fake_pa):
    """High (60; 1 and 1), her floor not pushed. The stored row shows a click (66; 2 and 2) - a failure at
    the signal: one module; the floor write's answer shows another since (70; 3 and 3) - a failure at the
    answer too: the module she has open is her level until done (the ladder), so the same one - one
    module, said once among the sync's actions."""
    _account(fake_pa, 60.0, "High", 1, 1)
    _floor_not_pushed(fake_pa)
    fake_pa.set_state(ANN, 66.0, band="High", campaigns=2, engaged=2)
    fake_pa.not_recomputed_yet(ANN, 70.0, band="High", campaigns=3, engaged=3)
    out = _synced()
    assert [a for a in out["actions"] if a.startswith("remediation:")] == [LEVEL_1]
    assert (out["failures"], out["snapshot"]) == (1, (70.0, "High", 3, 3))


# --- the floor in force at a sync: the band it sets is no failure there either (the Python review's S2) ---
# PhishAwareness stores a floor before it recomputes the whole organisation for the write (its
# routes_portal.py: the commit, then the scores), so when the write's answer is lost - its read timed out (a
# large organisation's recompute can outlast the portal's 15 s wait, pa_client._req), the connection cut, a
# 500 from the recompute - the floor stands there all the same, and the next sync is the first look at it: its
# signal's risk_floor, the score held at it. The portal's real client makes these calls (pa_client),
# PhishAwareness's network faked under it.
_REAL_SET_RISK_FLOOR = pa.set_risk_floor          # before the fake_pa fixture replaces it
PA_AT = "https://pa.test"


def _real_floor_write(fake_pa, monkeypatch, *, stored: bool, failure):
    """The portal's own floor write (pa_client.set_risk_floor), PhishAwareness's network under it faked: it
    stores the floor (`stored`: what its route does first - fake_pa then holds her at it) and the call fails
    with `failure` - an httpx exception, or an httpx.Response (an error status)."""
    set_setting(pa_base_url=PA_AT, pa_tenant_id="T1", pa_service_token="test-service-token")
    monkeypatch.setattr(pa, "set_risk_floor", _REAL_SET_RISK_FLOOR)

    def request(method, url, headers=None, json=None, **kw):
        assert (method, url) == ("POST", f"{PA_AT}/api/v1/tenants/T1/portal/employees/pa-{ANN}/risk-floor")
        if stored:
            fake_pa.set_risk_floor(None, f"pa-{ANN}", json["value"])
        if isinstance(failure, httpx.Response):
            return failure
        raise failure
    monkeypatch.setattr(httpx, "request", request)


# what the log says of a floor write whose answer was lost: its read timed out
LOST = ("onboarding floor of a***@acme.test may have been stored (no answer: ReadTimeout: timed out) - the "
        "next sync looks")


def _warnings(monkeypatch) -> list[str]:
    """What remediation logs as warnings from now on, each line as said."""
    said = []
    monkeypatch.setattr(rem.log, "warning", lambda *a, **k: said.append(a[0] % a[1:]))
    return said


@pytest.mark.parametrize("floor,held,band", FLOORS)
def test_the_band_the_floor_sets_is_no_failure_at_the_sync_after_its_answer_was_lost(
        fake_pa, monkeypatch, floor, held, band):
    """The Python review's S2: an administrator's floor (60 is High; the default 35 is Moderate). A new hire
    onboarded with nothing scored (0, Low; 0 and 0), her floor not in PhishAwareness: the sync pushes it.
    PhishAwareness stores it and holds her at it - 60.0, High - but the answer is lost: the read times out.
    That sync says the floor may have been stored, gives no module and keeps what it had. The next sync is the
    first look at the floor: its signal holds her at it, with its risk_floor - the band the floor itself sets,
    nothing she did: no module (it was one "after a phishing failure": Low -> High with no floor to judge by),
    no floor pushed again, the answer kept."""
    set_setting(onboarding_floor=floor)
    _account(fake_pa, 0.0, "Low", 0, 0)
    _floor_not_pushed(fake_pa)
    _real_floor_write(fake_pa, monkeypatch, stored=True, failure=httpx.ReadTimeout("timed out"))
    said = _warnings(monkeypatch)
    out = _synced()
    assert (out["actions"], out["failures"], out["snapshot"]) == (["floor_pending"], 0, (0.0, "Low", 0, 0))
    assert said == [LOST]
    assert (fake_pa.emps[ANN]["risk_floor"], fake_pa.emps[ANN]["hrs"]) == (floor, held)
    out = _synced()
    assert (out["actions"], out["failures"], out["snapshot"], out["status"]) == (
        [], 0, (held, band, 0, 0), m.STATUS_ACTIVE)


def test_the_floor_held_at_the_onboardings_end_is_no_failure_when_its_answer_was_lost(client, fake_pa,
                                                                                      monkeypatch):
    """S2 at the end of onboarding: an administrator's floor of 60; Ann passes her onboarding (kept 0, Low;
    0 and 0 from her activation), the floor write stores the floor and its answer is lost. She is active, the
    log says the floor may have been stored. The next sync: PhishAwareness holds her at 60.0, High, its
    risk_floor 60 - the floor's band: no module, nothing pushed again."""
    set_setting(onboarding_floor=60.0)
    tok = _new_hire(client, fake_pa)
    _real_floor_write(fake_pa, monkeypatch, stored=True, failure=httpx.ReadTimeout("timed out"))
    said = _warnings(monkeypatch)
    assert _pass_onboarding(client, tok)["user"]["status"] == m.STATUS_ACTIVE
    assert said == [LOST]
    out = _synced()
    assert (out["actions"], out["failures"], out["snapshot"], out["status"]) == (
        [], 0, (60.0, "High", 0, 0), m.STATUS_ACTIVE)


@pytest.mark.parametrize("failure,stored,why,may_be", [
    # the request went out whole and its answer was lost: PhishAwareness may have stored the floor
    (httpx.ReadTimeout("timed out"), True, "no answer: ReadTimeout: timed out", True),
    (httpx.RemoteProtocolError("Server disconnected without sending a response."), True,
     "no answer: RemoteProtocolError: Server disconnected without sending a response.", True),
    # it answered with a server's failure - its recompute after the floor's commit, or a gateway in front
    (httpx.Response(500, text="Internal Server Error"), True, "HTTP 500", True),
    (httpx.Response(504, text="Gateway Timeout"), True, "HTTP 504", True),
    # nothing reached it whole, or it refused: not stored
    (httpx.ConnectError("[Errno 111] Connection refused"), False,
     "no answer: ConnectError: [Errno 111] Connection refused", False),
    (httpx.WriteTimeout("timed out"), False, "no answer: WriteTimeout: timed out", False),
    (httpx.Response(422, json={"detail": "value out of range"}), False, "HTTP 422: value out of range",
     False),
])
def test_a_floor_write_that_failed_says_whether_it_may_have_been_stored(fake_pa, monkeypatch, failure, stored,
                                                                        why, may_be):
    """S2's other half: how a failed floor write is said (pa_client.may_have_been_done). PhishAwareness's
    route commits the floor first, so when the request reached it whole and no usable answer came back the
    floor may be there - "the next sync looks" (its signal's risk_floor: pushed again only if none); when
    nothing reached it, or it refused, it is not - "still not pushed". The next sync then looks: a floor
    stored is not pushed again; one not stored is."""
    _account(fake_pa, 0.0, "Low", 0, 0)
    _floor_not_pushed(fake_pa)
    _real_floor_write(fake_pa, monkeypatch, stored=stored, failure=failure)
    said = _warnings(monkeypatch)
    assert _synced()["actions"] == ["floor_pending"]
    assert said == [f"onboarding floor of a***@acme.test may have been stored ({why}) - the next sync looks"
                    if may_be else f"onboarding floor of a***@acme.test still not pushed ({why})"]
    monkeypatch.setattr(pa, "set_risk_floor", fake_pa.set_risk_floor)        # PhishAwareness answers again
    assert _synced()["actions"] == ([] if stored else ["floor_pushed"])


@pytest.mark.parametrize("failure,says", [
    (httpx.ReadTimeout("timed out"),
     "may have been stored (no answer: ReadTimeout: timed out) - the next sync looks"),
    (httpx.ConnectError("[Errno 111] Connection refused"),
     "not pushed yet (no answer: ConnectError: [Errno 111] Connection refused) - the next sync pushes it"),
])
def test_the_onboardings_floor_write_that_failed_says_whether_it_may_have_been_stored(client, fake_pa,
                                                                                      monkeypatch, failure,
                                                                                      says):
    """The same at the end of onboarding: her onboarding completes either way (saved before the call)."""
    tok = _new_hire(client, fake_pa)
    _real_floor_write(fake_pa, monkeypatch, stored=isinstance(failure, httpx.ReadTimeout), failure=failure)
    said = _warnings(monkeypatch)
    assert _pass_onboarding(client, tok)["user"]["status"] == m.STATUS_ACTIVE
    assert said == [f"onboarding floor of a***@acme.test {says}"]


@pytest.mark.parametrize("risk_floor,module", [
    (60.0, False), (60, False),                   # a number: the floor held - its band is no failure
    (None, True),                                 # none held: a climb while High is a failure, as before
    (True, True), ("60", True),                   # no number: a yes, a text
    (float("nan"), True), (float("inf"), True),   # no number a floor can be (JSON has neither)
])
def test_the_sync_judges_by_the_floor_its_signal_says_is_held(fake_pa, risk_floor, module):
    """The floor in force at a sync is the signal's risk_floor when it is a number a score can be held at - a
    whole or a decimal number, finite, not a yes or no. Ann was kept at 0, Low (0 and 0); PhishAwareness now
    says 60.0, High, the same campaigns: held at a floor of 60, no module; without a floor to judge by, the
    climb is a failure as before - one module. (With none held the sync pushes the default floor, 35: its
    answer, 60.0 High, is no climb from the 60.0 High the signal gave - the one module is the signal's.)"""
    _account(fake_pa, 0.0, "Low", 0, 0)
    fake_pa.set_state(ANN, 60.0, band="High", campaigns=0, engaged=0)
    fake_pa.emps[ANN]["risk_floor"] = risk_floor
    assert _sync() == ((True, 1, (0, 0)) if module else (False, 0, (0, 0)))


@pytest.mark.parametrize("hrs,band,scored,engaged", [
    (60.0, "High", 2, 2),          # a click on a new campaign, her own score below the floor: held at 60
    (80.0, "Critical", 1, 1),      # a deeper step that lifts her above the floor: a climb of her own
])
def test_a_failure_is_one_at_a_sync_with_an_administrators_floor_in_force(fake_pa, hrs, band, scored,
                                                                          engaged):
    """The floor masks only its own band: Ann is held at an administrator's floor of 60 (60.0, High; 1 and 1).
    A new campaign engaged with - one module; a climb above the floor (Critical) - one module."""
    _account(fake_pa, 60.0, "High", 1, 1)
    fake_pa.emps[ANN]["risk_floor"] = 60.0
    fake_pa.set_state(ANN, hrs, band=band, campaigns=scored, engaged=engaged)
    assert _sync() == (True, 1, (scored, engaged))


def _new_hire(client, fake_pa) -> str:
    """Ann, a new hire: her account made from the roster - nothing scored yet, so 0, Low, 0 and 0 kept at its
    activation (remediation.on_activated) -, her onboarding assigned, signed in. Her session."""
    return employee(client, fake_pa, ANN)["session"]


def _pass_onboarding(client, tok) -> dict:
    """She passes her onboarding through the real exam, which completes it and writes her floor
    (remediation._complete_onboarding): the exam's answer."""
    rows = client.get("/api/portal/assignments", headers=auth(tok)).json()
    [a] = [x for x in rows if x["module"]["kind"] == m.KIND_ONBOARDING]
    r = complete_assignment(client, tok, a["id"], a["module"]["key"], a["module"]["min_seconds"])
    assert r.status_code == 200 and r.json()["passed"] is True, r.text
    return r.json()


def test_a_failure_in_the_onboarding_floors_answer_is_not_lost(client, fake_pa):
    """The review's P5, its second case: during her onboarding Ann clicks a simulation and gives her
    password - in PhishAwareness's events, not yet in its stored scores. She passes her onboarding: the floor
    write recomputes, its answer holds it - 60, High, 1 scored, 1 engaged (above the floor 35). Compared with
    the kept 0 and 0 before it is kept: a new campaign engaged with while High - one module, her status
    remediation, as the exam's answer says."""
    tok = _new_hire(client, fake_pa)
    fake_pa.not_recomputed_yet(ANN, 60.0, band="High", campaigns=1, engaged=1)
    done = _pass_onboarding(client, tok)
    assert done["user"]["status"] == m.STATUS_REMEDIATION
    out = _kept()
    assert (out["failures"], out["snapshot"]) == (1, (60.0, "High", 1, 1))


@pytest.mark.parametrize("floor,held,band", FLOORS)
def test_the_band_the_onboarding_floor_sets_is_no_failure(client, fake_pa, floor, held, band):
    """Nothing scored, she passes her onboarding: the answer is her score held at the floor, with its band -
    the floor's, nothing she did: no module; she is active; the answer is kept."""
    set_setting(onboarding_floor=floor)
    tok = _new_hire(client, fake_pa)
    done = _pass_onboarding(client, tok)
    assert done["user"]["status"] == m.STATUS_ACTIVE
    out = _kept()
    assert (out["failures"], out["snapshot"]) == (0, (held, band, 0, 0))


# --- onboarding ends in REMEDIATION while a remediation module is open (the Python review's S4) ---------
def _given_during_onboarding(fake_pa, how: str) -> str:
    """A module given to Ann while she is still onboarding - each way changes the status of an ACTIVE account
    only, so hers stays ONBOARDING: after a phishing failure a sync saw (PhishAwareness's stored row since her
    activation's 0, Low, 0 and 0: a click, 60, High, 1 and 1), for a new policy published, or by an
    administrator as an escalation, or as a manual one. The module's key."""
    if how == "failure":
        fake_pa.set_state(ANN, 60.0, band="High", campaigns=1, engaged=1)
        out = _synced()
        assert LEVEL_1 in out["actions"] and out["status"] == m.STATUS_ONBOARDING
        return "remediation-spotting-phishing"
    with dbm.SessionLocal() as db:
        if how == "policy":
            policy = m.Policy(title="Acceptable use", version="2.0", triggers_remediation=True)
            db.add(policy)
            db.flush()
            assert rem.on_policy_created(db, policy) == 1
            key = "policy-acceptable-use"
        else:
            user = db.query(m.PortalUser).filter_by(email=ANN).one()
            module = db.query(m.Module).filter_by(key="remediation-targeted-extended").one()
            rem.assign(db, user, module, {"escalation": m.REASON_ESCALATION, "manual": m.REASON_MANUAL}[how])
            db.commit()
            key = module.key
        assert db.query(m.PortalUser).filter_by(email=ANN).one().status == m.STATUS_ONBOARDING
    return key


@pytest.mark.parametrize("how,status", [
    ("failure", m.STATUS_REMEDIATION), ("policy", m.STATUS_REMEDIATION), ("escalation", m.STATUS_REMEDIATION),
    ("manual", m.STATUS_ACTIVE),             # no remediation (remediation._return's rule: nor when back)
])
def test_onboarding_ends_in_remediation_while_a_remediation_module_is_open(client, fake_pa, monkeypatch, how,
                                                                           status):
    """The Python review's S4: Ann is given a module while still onboarding (after a phishing failure, for a
    new policy, as an escalation) - then passes her onboarding. The account is onboarded with remediation
    open: REMEDIATION, as for anyone back with remediation open (remediation._return) - it was ACTIVE, and
    nothing set it REMEDIATION again (only a clear of REMEDIATION follows a module done). A manual module is
    no remediation there either: ACTIVE. That status is the one saved before the floor write - what every
    other request reads while PhishAwareness answers. The module is still hers; once it is done she is
    ACTIVE."""
    tok = _new_hire(client, fake_pa)
    key = _given_during_onboarding(fake_pa, how)
    saved, write = [], fake_pa.set_risk_floor

    def floor_write(db, pid, value):
        with dbm.SessionLocal() as other:        # another request, while PhishAwareness is asked
            saved.append(other.query(m.PortalUser).filter_by(email=ANN).one().status)
        return write(db, pid, value)
    monkeypatch.setattr("app.pa_client.set_risk_floor", floor_write)
    assert _pass_onboarding(client, tok)["user"]["status"] == status
    assert (saved, _kept()["status"]) == ([status], status)
    [a] = [x for x in client.get("/api/portal/assignments", headers=auth(tok)).json()
           if x["module"]["key"] == key]
    r = complete_assignment(client, tok, a["id"], key, a["module"]["min_seconds"])
    assert r.status_code == 200 and r.json()["user"]["status"] == m.STATUS_ACTIVE, r.text


# --- the look where the count first arrives: a band climb there is no failure (N3000, P1 = M1) --------
# PhishAwareness's first recompute under the version that stores the count applies its 180-day half-life
# too, which alone lifts people a band with nothing new done - a lone Tier-3 click and submission 60 days
# old scores 45.4 (Moderate) at 90 days and 57.1 (High) at 180 (its engine: c65/rev_python/halflife_probe.py,
# the reviewers'). Before it, the stored row is from before the count (null) - or the portal is new: none
# kept.
def test_the_sync_where_the_count_first_arrives_takes_no_band_climb_for_a_failure(fake_pa):
    """Ann: 45.4, Moderate, 1 scored, no count kept. The sync after that recompute: 57.1, High, 1 scored, 1
    engaged - the count known for the first time, no new campaign: no module (it was one "after a phishing
    failure"); the snapshot is kept - 57.1, High, 1 and 1 - and her in-person clock starts (she is High: the
    accepted 71 -> 109 of GATE1_PHASE9B.md 4.1). The next sync: 80, Critical, the same campaigns - a band
    climb with the count known on both sides: one module, as before the change."""
    _account(fake_pa, 45.4, "Moderate", 1, None)
    fake_pa.set_state(ANN, 57.1, band="High", campaigns=1, engaged=1)
    out = _synced()
    assert not any(a.startswith("remediation:") for a in out["actions"])
    assert (out["failures"], out["snapshot"], out["status"]) == (0, (57.1, "High", 1, 1), m.STATUS_ACTIVE)
    assert out["elevated_since"] == NOW
    fake_pa.set_state(ANN, 80.0, band="Critical", campaigns=1, engaged=1)
    assert _sync() == (True, 1, (1, 1))


def test_at_that_sync_a_new_campaign_scored_is_still_a_failure(fake_pa):
    """The same sync, with a new campaign scored since the last look - here a report (1 -> 2 scored; 1
    engaged, the count known for the first time): the old rule holds at that sync - one module; a failure
    is never passed over for want of the count (N2921)."""
    _account(fake_pa, 45.4, "Moderate", 1, None)
    fake_pa.set_state(ANN, 57.1, band="High", campaigns=2, engaged=1)
    assert _sync() == (True, 1, (2, 1))


def _no_count_sent(fake_pa, sent):
    """PhishAwareness sends no count: "missing" - no such field (a version from before it); None - null (a
    stored row from before it)."""
    if sent == "missing":
        del fake_pa.emps[ANN]["campaigns_engaged"]
    else:
        fake_pa.emps[ANN]["campaigns_engaged"] = None


@pytest.mark.parametrize("sent", [
    "missing",              # an older PhishAwareness: never a count - none kept, none sent
    None,                   # null: its stored row is from before the count (until its next recompute)
])
def test_a_band_climb_while_the_count_does_not_arrive_is_a_failure_as_before(fake_pa, sent):
    """With no count on either side - none kept, none sent - a climb while elevated is a failure as it always
    was - 45.4 Moderate -> 57.1 High, 1 scored both times: one module; no count kept (NULL). (A count kept,
    then none: below - the look where it stops arriving.)"""
    _account(fake_pa, 45.4, "Moderate", 1, None)
    fake_pa.set_state(ANN, 57.1, band="High", campaigns=1)
    _no_count_sent(fake_pa, sent)
    assert _sync() == (True, 1, (1, None))


# --- the look where the count stops arriving: the model changes back - no band climb for a failure there
# either (the MLE review's T1). PhishAwareness restored to the copy its upgrade kept (migrate.py: rows from
# before the count - null), or back on the version from before it (no such field): its 90-day scores lift
# people a band again - a Tier-3 click and password 3 days old with two Tier-1 simulations reported 120 days
# ago, 3 scored, 1 engaged: 52.8, High, at 90 days; 48.6, Moderate, at 180 (its engine:
# c65/portal2_probe/t1_probe.py).
@pytest.mark.parametrize("sent", [
    None,                   # null: PhishAwareness restored to its copy from before the upgrade
    "missing",              # no such field: PhishAwareness back on the version from before it
])
def test_the_look_where_the_count_stops_arriving_takes_no_band_climb_for_a_failure(fake_pa, sent):
    """The MLE review's T1: Ann was kept at 48.6, Moderate, 3 scored, 1 engaged (the 180-day scores). The
    sync after the way back: 52.8, High, the same 3 campaigns, no count - the old scores, nothing new done:
    no module (it was a second one "after a phishing failure" for the click the old portal had answered);
    the snapshot kept - 52.8, High, 3, no count - and her in-person clock starts (she is High). The next sync,
    the count still not sent: 80, Critical, the same campaigns - a climb with no count on either side: one
    module, as before the change."""
    _account(fake_pa, 48.6, "Moderate", 3, 1)
    fake_pa.set_state(ANN, 52.8, band="High", campaigns=3)
    _no_count_sent(fake_pa, sent)
    out = _synced()
    assert not any(a.startswith("remediation:") for a in out["actions"])
    assert (out["failures"], out["snapshot"], out["status"]) == (0, (52.8, "High", 3, None), m.STATUS_ACTIVE)
    assert out["elevated_since"] == NOW
    fake_pa.set_state(ANN, 80.0, band="Critical", campaigns=3)
    assert _sync() == (True, 1, (3, None))


def test_at_the_look_where_the_count_stops_a_new_campaign_scored_is_still_a_failure(fake_pa):
    """The same look with a new campaign scored since the last one (3 -> 4; no count sent): the old rule holds
    there - one module (_failed_again: a side not known)."""
    _account(fake_pa, 48.6, "Moderate", 3, 1)
    fake_pa.set_state(ANN, 52.8, band="High", campaigns=4)
    _no_count_sent(fake_pa, None)
    assert _sync() == (True, 1, (4, None))


def test_the_floor_writes_answer_can_be_where_the_count_first_arrives(fake_pa):
    """N3000 at a floor write's answer - one rule for every look (N3001): Ann, 45.4 Moderate, 1 scored, no
    count kept, her floor not pushed; PhishAwareness's stored row is from before the count - the sync's
    signal: the same 45.4, Moderate, 1, null - nothing new. Its floor push: the write recomputes under the new
    version - 57.1, High, 1 scored, 1 engaged (above the floor 35): the count's first look, a band climb, no
    new campaign - no module; kept 57.1, High, 1 and 1."""
    _account(fake_pa, 45.4, "Moderate", 1, None)
    fake_pa.emps[ANN]["campaigns_engaged"] = None
    _floor_not_pushed(fake_pa)
    fake_pa.not_recomputed_yet(ANN, 57.1, band="High", campaigns=1, engaged=1)
    out = _synced()
    assert "floor_pushed" in out["actions"] and not any(a.startswith("remediation:") for a in out["actions"])
    assert (out["failures"], out["snapshot"]) == (0, (57.1, "High", 1, 1))


# --- the portal guide says the rule (docs/PORTAL_GUIDE.md section 4) ----------------------------------
def _guide_rule() -> str:
    """The guide's section 4, its lines joined."""
    guide = " ".join((REPO / "docs" / "PORTAL_GUIDE.md").read_text(encoding="utf-8").split())
    start = guide.index("## 4. The remediation / escalation policy")
    return guide[start:guide.index("## 5. Training content")]


def _band_of(hrs: float) -> str:
    """The band PhishAwareness gives an HRS: its bands as backend/app/scoring/constants.py has them, each from
    its lower bound to the next one's (engine.band_for)."""
    tree = ast.parse((REPO / "backend" / "app" / "scoring" / "constants.py").read_text(encoding="utf-8"))
    [bands] = [ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign)
               and [getattr(target, "id", None) for target in node.targets] == ["BANDS"]]
    return [name for low, _high, name in bands if low <= round(hrs, 1)][-1]


def _constant(name: str):
    """One of PhishAwareness's scoring constants, as backend/app/scoring/constants.py has it."""
    tree = ast.parse((REPO / "backend" / "app" / "scoring" / "constants.py").read_text(encoding="utf-8"))
    [value] = [ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign)
               and [getattr(target, "id", None) for target in node.targets] == [name]]
    return value


def _lone_hrs(tier: int, days: float, half_life: float) -> float:
    """The HRS of a person whose only campaign is a click and a submission `days` ago at `tier`, by
    PhishAwareness's constants: its risk r = CD x the tier's severity (capped), its weight w halves every
    `half_life` days; alone, the peak is r x w and so is the average - its weights' sum, w < 1, floored at the
    evidence floor - so every aggregation gives r x w (engine.score_employee), to one decimal."""
    cd = _constant("CD_POINTS")
    r = min((cd["clicked"] + cd["submitted"]) * _constant("TIER_SEVERITY")[tier],
            _constant("CAMPAIGN_RISK_CAP"))
    w = 0.5 ** (days / half_life)
    peak, average = r * w, r * w / max(w, _constant("EVIDENCE_FLOOR"))
    assert peak == average
    return round(peak, 1)


def test_the_portal_guide_says_the_floor_writes_answer_is_judged_too():
    """N3001: the guide says where the rule judges, and what the floor's own band is - the portal's default
    floor and PhishAwareness's bands as the code has them; a change of either fails here until the guide
    follows."""
    rule = _guide_rule()
    floor = settings.ONBOARDING_FLOOR
    assert (_band_of(floor), _band_of(49.9), _band_of(50.0)) == ("Moderate", "Moderate", "High")
    assert ("On sync, and in the answer of a floor write, the band is High or Critical AND either a new "
            "campaign was engaged with") in rule
    assert ("### The floor write's answer is judged too When the portal writes a floor (at the end of "
            "onboarding, or at a sync that pushes a floor that did not arrive), PhishAwareness recomputes "
            "the whole organisation and answers with the person's new scores, which can hold a click no sync "
            "has seen yet. The portal judges that answer by the same rule before it keeps it. The band the "
            "floor itself sets (a score held at the floor) is no failure: the default floor, "
            f"{floor:g}, is Moderate; an administrator's floor of 50 or more is High.") in rule
    # the Python review's S2: the same at a sync - the floor PhishAwareness holds (remediation._floor_held),
    # and the log's words for a write whose answer was lost (remediation._floor_failed)
    assert ("A sync judges by the floor PhishAwareness says it holds, the same way. PhishAwareness stores "
            "a floor before it recomputes. When a write's answer is lost, because a large organisation's "
            "recompute can outlast the portal's wait, the floor may be there all the same, and the server "
            "log says that it \"may have been stored\". The next sync, the first to see it, takes the band "
            "it sets for no failure either.") in rule
    assert "may have been stored (%s) - the next sync looks" in inspect.getsource(rem._floor_failed)


def test_the_portal_guides_onboarding_row_says_both_ends():
    """N3001's other place (the portal builder's found item): the table's "Onboarding complete" row said
    "status -> ACTIVE" only - since N3001 the end of onboarding judges the floor write's answer, and a
    failure in it gives the next module and REMEDIATION (test_a_failure_in_the_onboarding_floors_answer_is_
    not_lost; ACTIVE otherwise: test_the_band_the_onboarding_floor_sets_is_no_failure); and since the Python
    review's S4 a remediation module given during onboarding and still open makes it REMEDIATION too
    (test_onboarding_ends_in_remediation_while_a_remediation_module_is_open). The row says all of it, with
    the portal's default floor as the code has it."""
    rule = _guide_rule()
    assert ("| Onboarding complete | All onboarding assignments passed | Pushes the Moderate floor "
            f"(default HRS {settings.ONBOARDING_FLOOR:g}) to PhishAwareness; status ACTIVE. When the floor "
            "write's answer shows a phishing failure (the next row's rule), it gives the next remediation "
            "module and the status is REMEDIATION. The status is REMEDIATION too while a module given "
            "during onboarding (after a phishing failure, for a new policy, or as an escalation) is still "
            "open |") in rule
    assert "PhishAwareness; status ACTIVE |" not in rule
    assert "module and the status is REMEDIATION |" not in rule                      # N3059's row, before S4


def test_the_portal_guides_lifecycle_has_onboarding_end_in_remediation():
    """Section 3's lifecycle diagram (the manager's N3070): onboarding can end in REMEDIATION - since N3001
    when the floor write's answer shows a phishing failure, since S4 when a remediation module given during
    onboarding is still open (test_onboarding_ends_in_remediation_while_a_remediation_module_is_open). The
    diagram's arrow from ONBOARDING down to REMEDIATION, its label, and the REMEDIATION state's words."""
    guide = (REPO / "docs" / "PORTAL_GUIDE.md").read_text(encoding="utf-8")
    section = guide[guide.index("## 3. Employee lifecycle"):guide.index("## 4. The remediation")]
    # the diagram's box characters, escaped: this file stays ASCII
    line, arrow, bar, tee = "\u2500\u2500", "\u25ba", "\u2502", "\u251c"
    assert (f"\n ONBOARDING {line}(all onboarding modules passed){line}{arrow} ACTIVE\n"
            f"     {bar}  (all passed, a remediation module open)    {bar}  push Moderate floor to PA\n"
            f"     {tee}") in section
    assert ("| REMEDIATION | Remediation training is open: after a phishing failure, for a new policy, or "
            "because an administrator gave a module by hand. It can come straight after onboarding (the "
            "floor is pushed either way), when onboarding ends with a remediation module open: one given "
            "while onboarding, or the next on the ladder when the floor write's answer shows a phishing "
            "failure (section 4) |") in section


def test_the_portal_guide_says_where_the_count_first_arrives_and_the_upgrade_order():
    """N3000: the guide says the look where the count first arrives takes no band climb for a failure - and
    why, with the reviewers' example as PhishAwareness's half-life and bands give it -, and that the portal is
    upgraded first: a portal still on its old version when PhishAwareness first recomputes gives the wave
    itself. Since the MLE review's T1 the same of the look where the count stops arriving, and that the new
    portal is kept on the way back. A change of either fails here until the guide follows."""
    rule = _guide_rule()
    constants = (REPO / "backend" / "app" / "scoring" / "constants.py").read_text(encoding="utf-8")
    assert re.findall(r"^DECAY_HALF_LIFE_DAYS = (\d+)\b", constants, re.MULTILINE) == ["180"]
    assert (_band_of(45.4), _band_of(57.1)) == ("Moderate", "High")
    # the example as PhishAwareness's constants make it (the MLE review's T5): Tier 3 only - at Tier 2 or 1 a
    # lone click and submission 60 days old stays Moderate at both half-lives
    assert [_lone_hrs(tier, 60, 90) for tier in (3, 2, 1)] == [45.4, 36.9, 28.3]
    assert [_lone_hrs(tier, 60, 180) for tier in (3, 2, 1)] == [57.1, 46.4, 35.7]
    assert [_band_of(_lone_hrs(tier, 60, 180)) for tier in (3, 2, 1)] == ["High", "Moderate", "Moderate"]
    assert ("At the one sync, or floor write's answer, where an account's count first becomes known, a "
            "band that climbed is no failure. That look always comes after PhishAwareness's first "
            "recompute under the version that stores the count. The same recompute applies the 180-day "
            "half-life, which alone lifts some people a band with nothing new done (a lone Tier-3 click "
            "and submission 60 days old: 45.4, Moderate, at 90 days; 57.1, High, at 180). It is the same "
            "at the look where a count kept stops arriving: PhishAwareness restored to the copy its "
            "upgrade kept, or on its old version again, puts the 90-day scores back, which lift others a "
            "band. Keep the new portal then; one rolled back with PhishAwareness takes those bands for "
            "fresh failures. A new campaign scored is still a failure at either look, the in-person clock "
            "starts as for anyone High or Critical, and from the next look on a band that climbs is a "
            "failure again.") in rule
    # the cost of that look, and the order of the upgrade that leaves it only the half-life's change (the
    # Python review's S3 = the MLE review's T6)
    assert ("What the first look passes over is lost, not put off. A deeper step on a campaign already "
            "scored (a click on a simulation only opened or reported, a password given after a click), "
            "made between the last recompute under the old version and the first under the new one, raises "
            "the band but adds no campaign scored. The count kept from that look on already holds it, so "
            "no later look gives it a module either. The in-person clock still runs.") in rule
    assert ("Upgrade the portal first, and let it see one recompute of the old PhishAwareness before "
            "PhishAwareness is upgraded: 1. Upgrade the portal. 2. Press **Recompute** on the old "
            "PhishAwareness and let the portal sync once. 3. Upgrade PhishAwareness. The portal's first "
            "look at the new version's scores then holds only what the longer half-life changes and what "
            "was done in the minutes of the upgrade. A portal still on its old version when PhishAwareness "
            "first recomputes after its upgrade (its nightly step catches up soon after it starts) takes "
            "every band the new half-life raised for a fresh failure, and gives each such person a module "
            "\"after a phishing failure\". Upgrading both together, the old portal stopped before the new "
            "PhishAwareness starts, avoids that wave but not the loss below.") in rule
    assert "Upgrade the portal together with PhishAwareness." not in rule
    assert "before PhishAwareness, or with it," not in rule                     # the order before the cure
    assert "**The look where the count first arrives.**" not in rule           # the first look alone (T1)
    # ... and what the sync goes by while the count is not known (N2921)
    assert ("While the count is not known, the sync takes a new campaign *scored* (one with any event, a "
            "report or an open too) as a failure, as the portal did before.") in rule
