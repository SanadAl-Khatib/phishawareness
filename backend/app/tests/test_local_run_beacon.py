"""Phase 9c, R5 (PLAN_PHASE9C_BUILD.md section 7; 4.5, 4.7, decision 43; SR-13, TR-05, N2984): the public
landing-page beacon (`POST /api/v1/integrations/beacon/events`) and a local run.

* A local run's links record only while it runs: its campaign running and its own sim_runs row sent and
  neither halted nor completed (recipients.local_run_recording). A rid of a DRAFT run (R-a's finding: 9b's
  beacon recorded for any known rid), of a halted or a completed one - or of a run whose campaign status
  Manage's edit put back to running (until R7) - records nothing, and the answer is the same 202 as for a
  rid that records. A GoPhish campaign's rid records as before, whatever its status; an unknown rid's events
  still wait a day (beacon_pending).
* A link_only run's page has no script and no form (H-b, the final review's s5-sec-2; design call N3692): of
  the beacon's events its click alone is recorded - a stay, a field focus or typing for its rid answers the
  same 202 and stores nothing, as its form's POST does (N3218). A GoPhish campaign's vector limits nothing.
* "submitted" is still refused from the public beacon, a local run's rid included (audit C2).
* The organisation's existence and its beacon token are read by their columns alone (N2984): with every
  OTHER secret of the organisation saved under another key, the beacon still records. Its own token
  unreadable: the post is refused with a wrong token's 401 - never the server-wide BEACON_INGEST_TOKEN, never
  unsigned - and said in the log at once, then at most once a day per organisation, with how many were left
  out (the routes_portal._token_unreadable pattern), never a secret.
* record_landing_events stores each event's source, "beacon" unless told (N3112, TR-01).
"""
import logging
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import event, text, update

import app.db.base as base
from app.config import settings
from app.db import models as m
from app.integrations import beacon, recipients
from app.logging_config import LOGGER_NAME
from app.main import app
from app.tests.local_runs import make_run, organisation, person, runs_path, sent_run, signed_in

BEACON = "/api/v1/integrations/beacon/events?tenant_id={}"
TOKEN = "acme-own-beacon-token-0123456789"
SERVER_TOKEN = "the-server-wide-beacon-token"
ACCEPTED = {"status": "accepted"}
WRONG = {"detail": "invalid beacon token"}
SECRETS = ("webhook_secret", "ingest_token", "gophish_api_key", "portal_service_token", "entra_client_secret",
           "ldap_bind_password")
OTHER = tuple(c for c in SECRETS if c != "ingest_token")
UNDER_ANOTHER_KEY = "failed to decrypt a stored secret - ENCRYPTION_KEY may have changed since it was saved"
T = datetime(2026, 12, 19, 20, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _heard_here(monkeypatch):
    """The app's own namespace stops at its handler once configure_logging ran: let caplog hear it too."""
    monkeypatch.setattr(logging.getLogger(LOGGER_NAME), "propagate", True)


@pytest.fixture(autouse=True)
def _nothing_said_yet(monkeypatch):
    """No line of an unreadable token said yet in this process, as when it starts."""
    monkeypatch.setattr(beacon, "_unreadable", {})


@pytest.fixture
def clock(monkeypatch):
    """The beacon's clock (beacon._now) at [the moment the test sets], T at first."""
    now = [T]
    monkeypatch.setattr(beacon, "_now", lambda: now[0])
    return now


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


@pytest.fixture
def acme(fresh_db):
    tid = organisation("Acme")
    with base.SessionLocal() as s:
        s.get(m.Tenant, tid).ingest_token = TOKEN
        s.commit()
    return tid


@pytest.fixture
def operator(acme):
    return signed_in(acme, "operator")[0]


@pytest.fixture
def ann(acme):
    return person(acme, "Ann Lee")


def _rid(run_id: str) -> str:
    with base.SessionLocal() as s:
        [rid] = [t.gophish_rid for t in s.query(m.CampaignTarget).filter_by(campaign_id=run_id)]
        return rid


def _post(client, tid, rid, *events, token=TOKEN):
    return client.post(BEACON.format(tid), json={"token": token, "rid": rid,
                                                 "events": list(events) or [{"type": "field_focus"}]})


def _events(campaign_id: str) -> list[tuple[str, dict]]:
    # the send's own "sent" rows - one a person, source "simulation" (Phase 9c, D1) - are not the route's or
    # the beacon's: test_ignored_campaigns.py holds them
    with base.SessionLocal() as s:
        return sorted((e.event_type.value, e.event_metadata) for e in
                      s.query(m.InteractionEvent).filter_by(campaign_id=campaign_id)
                      .filter(m.InteractionEvent.event_type != m.EventType.sent))


def _pending(tid: str) -> int:
    with base.SessionLocal() as s:
        return s.query(m.BeaconPending).filter_by(tenant_id=tid).count()


def _ingest_audits(tid: str) -> int:
    with base.SessionLocal() as s:
        return s.query(m.AuditLog).filter_by(tenant_id=tid, action="ingest_beacon_events").count()


def _run_row(run_id: str, **values) -> None:
    """The run's own sim_runs row written straight - as no route of ours would."""
    with base.SessionLocal() as s:
        s.execute(update(m.SimRun).where(m.SimRun.campaign_id == run_id).values(**values))
        s.commit()


def _status(run_id: str, status: m.CampaignStatus) -> None:
    """The campaign's status put back as Manage's edit can (until R7 guards a local run)."""
    with base.SessionLocal() as s:
        s.get(m.Campaign, run_id).status = status
        s.commit()


def _halted(client, tid, auth, people) -> dict:
    run = sent_run(client, tid, auth, people)
    r = client.post(runs_path(tid, f"/{run['id']}/halt"), headers=auth)
    assert r.status_code == 200, r.text
    return run


def _completed(client, tid, auth, people) -> dict:
    run = sent_run(client, tid, auth, people)
    r = client.post(runs_path(tid, f"/{run['id']}/complete"), headers=auth)
    assert r.status_code == 200, r.text
    return run


# --- a local run's links record only while it runs ---------------------------------------------------------
def test_a_running_runs_rid_records_once_each_and_its_source_is_the_beacon(client, acme, operator, ann):
    run = sent_run(client, acme, operator, [ann])
    rid = _rid(run["id"])
    for _ in range(2):
        r = _post(client, acme, rid, {"type": "clicked"}, {"type": "field_focus"},
                  {"type": "dwell", "seconds": 12}, {"type": "typed_no_submit"})
        assert (r.status_code, r.json()) == (202, ACCEPTED)
    source = {"source": "beacon"}
    assert _events(run["id"]) == [("clicked", source), ("dwell", source), ("field_focus", source),
                                  ("typed_no_submit", source)]
    assert _ingest_audits(acme) == 1


@pytest.mark.parametrize("state", ["draft", "halted", "completed"])
def test_a_run_that_is_not_running_records_nothing_and_answers_the_same(client, acme, operator, ann, state):
    """R-a's finding (a DRAFT run's rid recorded before R5) and R3's "halt and complete end the recording" -
    the same answer as a rid that records, nothing stored, nothing left waiting."""
    run = {"draft": lambda: make_run(client, acme, operator, [ann]),
           "halted": lambda: _halted(client, acme, operator, [ann]),
           "completed": lambda: _completed(client, acme, operator, [ann])}[state]()
    r = _post(client, acme, _rid(run["id"]), {"type": "clicked"}, {"type": "field_focus"},
              {"type": "dwell", "seconds": 40}, {"type": "typed_no_submit"})
    assert (r.status_code, r.json()) == (202, ACCEPTED)
    assert _events(run["id"]) == [] and _pending(acme) == 0 and _ingest_audits(acme) == 0


@pytest.mark.parametrize("row", [{"sent_at": None}, {"halted_at": T, "halted_by": "op@acme.example"},
                                 {"completed_at": T, "completed_by": "op@acme.example"}])
def test_the_runs_own_row_decides_too_whatever_the_campaigns_status_says(client, acme, operator, ann, row):
    """A status put back to running (Manage's edit can, until R7) never makes a run record that was never
    sent, or that was halted or completed: the run's own row must say it was sent and has not ended."""
    run = sent_run(client, acme, operator, [ann])
    _run_row(run["id"], **row)
    assert _post(client, acme, _rid(run["id"])).status_code == 202
    assert _events(run["id"]) == []


@pytest.mark.parametrize("status", [m.CampaignStatus.draft, m.CampaignStatus.halted,
                                    m.CampaignStatus.completed])
def test_a_sent_runs_campaign_set_to_another_status_by_hand_records_nothing(client, acme, operator, ann,
                                                                             status):
    """The other half of the rule: the run's own row says sent and not ended, but its campaign is not
    running."""
    run = sent_run(client, acme, operator, [ann])
    _status(run["id"], status)
    assert _post(client, acme, _rid(run["id"])).status_code == 202
    assert _events(run["id"]) == []


def test_a_draft_run_set_running_by_hand_records_nothing(client, acme, operator, ann):
    run = make_run(client, acme, operator, [ann])
    _status(run["id"], m.CampaignStatus.running)
    assert _post(client, acme, _rid(run["id"])).status_code == 202
    assert _events(run["id"]) == []


def test_a_halted_run_records_again_never_by_its_status_put_back(client, acme, operator, ann):
    run = _halted(client, acme, operator, [ann])
    _status(run["id"], m.CampaignStatus.running)
    assert _post(client, acme, _rid(run["id"])).status_code == 202
    assert _events(run["id"]) == []


@pytest.mark.parametrize("status", [m.CampaignStatus.running, m.CampaignStatus.completed,
                                    m.CampaignStatus.draft])
def test_a_gophish_campaigns_rid_records_as_before_whatever_its_status(client, acme, ann, status):
    """Not a local run (no sim_runs row): 9b's rule, unchanged - any known rid records."""
    with base.SessionLocal() as s:
        campaign = m.Campaign(tenant_id=acme, name="Winter", tier=2, status=status, external_ref="41",
                              attack_vector=m.AttackVector.credential_harvest)
        s.add(campaign)
        s.flush()
        s.add(m.CampaignTarget(tenant_id=acme, campaign_id=campaign.id, employee_id=ann, effective_tier=2,
                               assigned_vector=m.AttackVector.credential_harvest, gophish_rid="gpRid41"))
        s.commit()
        cid = campaign.id
    assert _post(client, acme, "gpRid41").status_code == 202
    assert _events(cid) == [("field_focus", {"source": "beacon"})]


def test_an_unknown_rids_events_still_wait(client, acme):
    assert _post(client, acme, "NobodysRid01").json() == ACCEPTED
    assert _pending(acme) == 1


def test_submitted_is_still_refused_for_a_local_runs_rid(client, acme, operator, ann):
    run = sent_run(client, acme, operator, [ann])
    r = _post(client, acme, _rid(run["id"]), {"type": "submitted"})
    assert r.status_code == 422
    assert _events(run["id"]) == [] and _pending(acme) == 0


def test_the_rule_in_one_place():
    """recipients.landing_events: a campaign that is not a local run records; a local run only while
    local_run_recording() holds - the clause the landing route's lookup uses too."""
    rule = str(recipients.local_run_recording())
    for part in ("campaigns.status = ", "sim_runs.sent_at IS NOT NULL", "sim_runs.halted_at IS NULL",
                 "sim_runs.completed_at IS NULL"):
        assert part in rule, part


def test_events_that_waited_for_a_rid_of_an_ended_run_are_dropped_unrecorded(client, acme, operator, ann):
    """The one store's other caller (N3575): a local run's rid is known from its create, so nothing should
    ever wait for one - a row that did, by hand, is not recorded for a halted run, and does not stay."""
    run = _halted(client, acme, operator, [ann])
    with base.SessionLocal() as s:
        s.add(m.BeaconPending(tenant_id=acme, gophish_rid=_rid(run["id"]), events=[{"type": "clicked"}],
                              received_at=datetime.now(timezone.utc)))
        s.commit()
        target = s.query(m.CampaignTarget).filter_by(campaign_id=run["id"]).one()
        assert recipients.apply_pending(s, target) == 0
        s.commit()
    assert _events(run["id"]) == [] and _pending(acme) == 0


# --- a link_only run records what its page can send ---------------------------------------------------------
SCRIPTS = [{"type": "dwell", "seconds": 60}, {"type": "field_focus"}, {"type": "typed_no_submit"}]


@pytest.mark.parametrize("events", [*[[e] for e in SCRIPTS], SCRIPTS],
                         ids=["a stay", "a field focus", "typing", "all three"])
def test_a_link_only_runs_page_has_no_script_and_what_one_would_tell_is_not_recorded(
        client, acme, operator, ann, fresh_db, events):
    """And no lock is taken for it (N3440): nothing is written."""
    run = sent_run(client, acme, operator, [ann], vector="link_only")
    rid, writes = _rid(run["id"]), []

    def before(conn, cursor, statement, parameters, context, executemany):
        if not statement.lstrip().startswith("SELECT"):
            writes.append(statement)
    event.listen(fresh_db, "before_cursor_execute", before)
    try:
        r = _post(client, acme, rid, *events)
    finally:
        event.remove(fresh_db, "before_cursor_execute", before)
    assert (r.status_code, r.json(), writes) == (202, ACCEPTED, [])
    assert _events(run["id"]) == [] and _ingest_audits(acme) == 0 and _pending(acme) == 0


def test_a_forged_post_lifts_nobody_past_a_link_only_runs_click(client, acme, operator, ann):
    """The review's probe: the click is worth 15 x 1.3 = 19.5, Low; the forged stay, focus and typing made it
    45.5, Moderate. Of a post that has a click beside them, the click is recorded."""
    run = sent_run(client, acme, operator, [ann], vector="link_only")
    assert _post(client, acme, _rid(run["id"]), *SCRIPTS, {"type": "clicked"}, *SCRIPTS).status_code == 202
    assert _events(run["id"]) == [("clicked", {"source": "beacon"})] and _ingest_audits(acme) == 1
    assert _post(client, acme, _rid(run["id"]), *SCRIPTS).status_code == 202
    [line] = client.get(runs_path(acme, f"/{run['id']}/trace"), headers=operator).json()["people"]
    assert (line["compromise_depth"], line["longest_stay_s"], line["field_focus_at"], line["typed_at"]) == (
        15, None, None, None)
    assert client.post(f"/api/v1/tenants/{acme}/recompute", headers=operator).status_code == 200
    [row] = client.get(f"/api/v1/tenants/{acme}/dashboard/employees", headers=operator).json()
    assert (row["hrs"], row["hrs_band"]) == (19.5, "Low")


def test_the_store_itself_takes_no_scripts_signal_of_a_link_only_run(client, acme, operator, ann):
    """Its other callers: what waited for a rid (none should, a local run's is known from its create), and the
    demo inbox, whose Open and Report are the message's, not the page's, and are recorded."""
    run = sent_run(client, acme, operator, [ann], vector="link_only")
    with base.SessionLocal() as s:
        s.add(m.BeaconPending(tenant_id=acme, gophish_rid=_rid(run["id"]),
                              events=[{"type": "clicked"}, *SCRIPTS], received_at=datetime.now(timezone.utc)))
        s.commit()
        target = s.query(m.CampaignTarget).filter_by(campaign_id=run["id"]).one()
        assert recipients.apply_pending(s, target) == 1
        for kind in ("opened", "reported"):
            assert recipients.record_landing_events(s, target, [{"type": kind}], T, source="inbox",
                                                    once=(kind,)) == 1
        s.commit()
    assert _events(run["id"]) == [("clicked", {"source": "beacon"}), ("opened", {"source": "inbox"}),
                                  ("reported", {"source": "inbox"})]


def test_a_gophish_campaigns_vector_limits_nothing(client, acme, ann):
    """Its page is GoPhish's, with our script: a link_only one's signals are recorded as before."""
    with base.SessionLocal() as s:
        camp = m.Campaign(tenant_id=acme, name="GoPhish's", tier=2, attack_vector=m.AttackVector.link_only,
                          status=m.CampaignStatus.running, external_ref="42")
        s.add(camp)
        s.flush()
        s.add(m.CampaignTarget(tenant_id=acme, campaign_id=camp.id, employee_id=ann, effective_tier=2,
                               assigned_vector=m.AttackVector.link_only, gophish_rid="gpRid42"))
        s.commit()
        cid = camp.id
    assert _post(client, acme, "gpRid42", *SCRIPTS).status_code == 202
    assert [kind for kind, _ in _events(cid)] == ["dwell", "field_focus", "typed_no_submit"]


# --- the organisation and its token, by their columns alone ------------------------------------------------
def _saved_under_another_key(tid: str, columns) -> None:
    """The organisation's `columns` hold values saved under ANOTHER key - written straight into them, never
    through the model (F1's set-up)."""
    other = Fernet(Fernet.generate_key())
    values = {c: other.encrypt(f"{c} under another key".encode()).decode() for c in columns}
    with base.SessionLocal() as s:
        s.execute(text(f"UPDATE tenants SET {', '.join(f'{c} = :{c}' for c in columns)} WHERE id = :id"),
                  {**values, "id": tid})
        s.commit()


def test_every_other_secret_unreadable_the_beacon_still_records(client, acme, operator, ann):
    run = sent_run(client, acme, operator, [ann])
    _saved_under_another_key(acme, OTHER)
    assert _post(client, acme, _rid(run["id"])).status_code == 202
    assert _events(run["id"]) == [("field_focus", {"source": "beacon"})]
    assert _post(client, acme, _rid(run["id"]), token="not-the-token").json() == WRONG


@pytest.mark.parametrize("sent", [TOKEN, SERVER_TOKEN, None])
def test_the_token_unreadable_refuses_the_post_never_the_server_token_nor_unsigned(
        client, acme, operator, ann, monkeypatch, caplog, sent):
    """SR-13, TR-05: the post is refused as a wrong token's - with the organisation's old token, with the
    server-wide one, with none - and nothing is recorded or left waiting."""
    monkeypatch.setattr(settings, "BEACON_INGEST_TOKEN", SERVER_TOKEN)
    run = sent_run(client, acme, operator, [ann])
    _saved_under_another_key(acme, SECRETS)
    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        r = _post(client, acme, _rid(run["id"]), token=sent)
    assert (r.status_code, r.json()) == (401, WRONG)
    assert _events(run["id"]) == [] and _pending(acme) == 0
    [line] = [rec.getMessage() for rec in caplog.records if rec.name.startswith(LOGGER_NAME)
              and rec.levelno == logging.WARNING]
    assert acme in line and UNDER_ANOTHER_KEY in line and "ENCRYPTION_OLD_KEYS" in line
    assert TOKEN not in line and SERVER_TOKEN not in line and "under another key" not in line


def test_the_unreadable_token_is_said_at_once_then_once_a_day_with_how_many_left_out(
        client, acme, operator, ann, clock, caplog):
    run = sent_run(client, acme, operator, [ann])
    rid = _rid(run["id"])
    _saved_under_another_key(acme, SECRETS)

    def said():
        return [rec.getMessage() for rec in caplog.records if rec.name.startswith(LOGGER_NAME)
                and rec.levelno == logging.WARNING]

    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        for _ in range(3):
            assert _post(client, acme, rid).status_code == 401
        assert len(said()) == 1 and "more" not in said()[0]
        clock[0] = T + timedelta(days=1) - timedelta(seconds=1)
        assert _post(client, acme, rid).status_code == 401
        assert len(said()) == 1
        clock[0] = T + timedelta(days=1)
        assert _post(client, acme, rid).status_code == 401
        assert len(said()) == 2 and "3 more" in said()[1]


def test_one_organisations_unreadable_token_is_said_apart_from_anothers(client, acme, clock, caplog):
    other = organisation("Bolt")
    for tid in (acme, other):
        _saved_under_another_key(tid, ("ingest_token",))
    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        for tid in (acme, other, acme, other):
            assert _post(client, tid, "AnyRid0001").status_code == 401
    lines = [rec.getMessage() for rec in caplog.records if rec.name.startswith(LOGGER_NAME)
             and rec.levelno == logging.WARNING]
    assert len(lines) == 2 and acme in lines[0] and other in lines[1]


def test_an_unknown_organisation_is_refused_as_a_wrong_token_is(client, acme):
    assert _post(client, "no-such-organisation", "AnyRid0001").json() == WRONG
    assert _post(client, acme, "AnyRid0001", token="wrong").json() == WRONG


def test_the_token_read_by_its_column_alone(acme):
    """beacon_token: the organisation's existence and its own token from one read of that column - every other
    secret unreadable leaves it readable."""
    _saved_under_another_key(acme, OTHER)
    with base.SessionLocal() as s:
        assert beacon.beacon_token(s, acme) == beacon.Token(known=True, value=TOKEN, unreadable=None)
        assert beacon.beacon_token(s, "no-such-organisation") == beacon.Token(known=False, value=None,
                                                                              unreadable=None)


def test_with_no_token_of_its_own_the_server_token_where_shared_is_allowed(fresh_db, monkeypatch):
    """tenancy.shared_credential_allowed's rule, unchanged (audit M14): outside production the server-wide
    token; in production only on an install of one organisation - its other secrets unread."""
    monkeypatch.setattr(settings, "BEACON_INGEST_TOKEN", SERVER_TOKEN)
    only = organisation("Only")
    _saved_under_another_key(only, OTHER)
    with base.SessionLocal() as s:
        assert beacon.beacon_token(s, only).value == SERVER_TOKEN
        monkeypatch.setattr(settings, "ENV", "production")
        assert beacon.beacon_token(s, only).value == SERVER_TOKEN
        organisation("Second")
        assert beacon.beacon_token(s, only) == beacon.Token(known=True, value=None, unreadable=None)
        monkeypatch.setattr(settings, "BEACON_INGEST_TOKEN", "")
        monkeypatch.setattr(settings, "ENV", "development")
        assert beacon.beacon_token(s, only) == beacon.Token(known=True, value=None, unreadable=None)


# --- each event's source -----------------------------------------------------------------------------------
def test_record_landing_events_stores_its_source_the_beacon_unless_told(client, acme, operator, ann):
    run = sent_run(client, acme, operator, [ann])
    with base.SessionLocal() as s:
        target = s.query(m.CampaignTarget).filter_by(campaign_id=run["id"]).one()
        assert recipients.record_landing_events(s, target, [{"type": "field_focus"}], T) == 1
        assert recipients.record_landing_events(s, target, [{"type": "clicked"}], T, source="landing") == 1
        s.commit()
    assert _events(run["id"]) == [("clicked", {"source": "landing"}), ("field_focus", {"source": "beacon"})]
