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
"""
from datetime import datetime, timezone

import pytest

import app.db as dbm
from app import models as m
from app import remediation as rem
from app.tests.accounts import make_employee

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


def _sync() -> tuple[bool, int, tuple]:
    """One sync of Ann: was a remediation module given ("remediation:..." among its actions), how many
    phishing-failure modules she has open, and the counts kept for the next sync."""
    with dbm.SessionLocal() as db:
        res = rem.sync_user(db, db.query(m.PortalUser).filter_by(email=ANN).one(), now=NOW)
    with dbm.SessionLocal() as db:
        user = db.query(m.PortalUser).filter_by(email=ANN).one()
        failures = db.query(m.Assignment).filter_by(user_id=user.id, reason=m.REASON_FAILURE).count()
        given = any(action.startswith("remediation:") for action in res["actions"])
        return given, failures, (user.last_campaigns_scored, user.last_campaigns_engaged)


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
