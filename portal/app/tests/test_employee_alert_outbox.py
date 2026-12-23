"""The administrators' side of an employee's high-risk sign-in event (Phase 7a,
N12 / N70): an outbox.

The portal does not know who an organisation's administrators are -
PhishAwareness does, and words the email. So a high-risk event (a copied
device cookie, a lock, ...) waits on its row (`admins_after`) until
upkeep.tell_administrators has given it to PhishAwareness's alert endpoint
(POST .../portal/security-alerts with the service token): `sent` or
`throttled` - done (`admins_told_at`); 422 with the code `not_on_roster` -
done, it never will be; another refusal of that alert (a 422 without that
code) - it waits and is tried again by a later run, and the run goes on with
the next alert (review PY1); anything else (no answer, an error, an older
PhishAwareness) - it waits, and this run stops. A run CLAIMS each row first
(admins_after moves CLAIM_FOR ahead), so two processes never both send it,
and a run that dies leaves it due again. No database connection is held
while PhishAwareness is asked. Only httpx (the outermost I/O) is faked.
"""
import logging
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text, update

import app.db as dbm
from app import models as m
from app import security, upkeep
from app.main import app
from app.tests.accounts import code_for, make_employee, password_step, secret_of, step_headers
from app.tests.conftest import set_setting

ANN = "ann@acme.test"
URL = "https://pa.example/api/v1/tenants/T1/portal/security-alerts"
T0 = datetime(2026, 10, 28, 1, 0, tzinfo=timezone.utc)
CHROME = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
          "Chrome/130.0.0.0 Safari/537.36")


class _Answer:
    def __init__(self, status_code, body=None):
        self.status_code, self._body = status_code, body
        self.content = b"" if body is None else b"1"
        self.text = "" if body is None else str(body)

    def json(self):
        return self._body


class _PhishAwareness:
    """The alert endpoint as httpx sees it: what each call sent; the answer
    (or the trouble) it gets - a list: one per call, in turn."""

    def __init__(self):
        self.calls, self.answer, self.during = [], _Answer(200, {"status": "sent", "admins": 2}), None

    def __call__(self, method, url, headers=None, timeout=None, verify=None, json=None, **kw):
        self.calls.append({"method": method, "url": url, "token": headers.get("X-Portal-Token"),
                           "body": json})
        if self.during is not None:
            self.during()
        answer = self.answer.pop(0) if isinstance(self.answer, list) else self.answer
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
def backend(monkeypatch):
    pa = _PhishAwareness()
    monkeypatch.setattr(httpx, "request", pa)
    set_setting(pa_base_url="https://pa.example", pa_service_token="svc-token", pa_tenant_id="T1")
    return pa


@pytest.fixture
def ann(fake_pa):
    return make_employee(fake_pa, ANN)


def _event(user_id, kind="copied_device", *, at=T0, after=T0, told=None) -> str:
    with dbm.SessionLocal() as db:
        row = m.PortalSignInEvent(user_id=user_id, kind=kind, ua_family="Chrome on Windows",
                                  ip_prefix="203.0.113.0/24", created_at=at, admins_after=after,
                                  admins_told_at=told)
        db.add(row)
        db.commit()
        return row.id


def _row(event_id) -> m.PortalSignInEvent:
    with dbm.SessionLocal() as db:
        return db.get(m.PortalSignInEvent, event_id)


def test_a_high_risk_event_goes_to_phishawareness(backend, ann):
    event = _event(ann)
    assert upkeep.tell_administrators(T0 + timedelta(seconds=1)) == 1
    [call] = backend.calls
    assert (call["method"], call["url"], call["token"]) == ("POST", URL, "svc-token")
    assert call["body"] == {"kind": "copied_device", "email": ANN, "browser": "Chrome on Windows",
                            "network": "203.0.113.0/24", "at": T0.isoformat()}
    assert _row(event).admins_told_at == T0 + timedelta(seconds=1)


def test_throttled_there_is_done_too(backend, ann):
    backend.answer = _Answer(200, {"status": "throttled", "admins": 0})
    event = _event(ann, "code_lock")
    assert upkeep.tell_administrators(T0) == 1
    assert backend.calls[0]["body"]["kind"] == "code_lock" and _row(event).admins_told_at == T0


ROSTER = _Answer(422, {"detail": "No active employee with that address is on this organisation's roster.",
                        "code": "not_on_roster"})
IN_THE_FUTURE = _Answer(422, {"detail": "`at` is in the future."})     # a PhishAwareness before FX2


def test_an_employee_not_on_the_roster_is_given_up(backend, ann, caplog):
    backend.answer = ROSTER
    event = _event(ann)
    upkeep.tell_administrators(T0)
    assert _row(event).admins_told_at == T0                     # it never will be: not tried again
    assert "roster" in caplog.text


def test_another_refusal_waits_and_the_alert_goes_at_a_later_run(backend, ann):
    """Review PY1: PhishAwareness refuses an alert for something else than its roster (its
    clock behind this one's, a value it does not take): the alert is not given up."""
    backend.answer = IN_THE_FUTURE
    event = _event(ann)
    assert upkeep.tell_administrators(T0) == 0
    row = _row(event)
    assert row.admins_told_at is None and row.admins_after == T0 + upkeep.CLAIM_FOR
    backend.answer = _Answer(200, {"status": "sent", "admins": 2})
    assert upkeep.tell_administrators(T0 + upkeep.CLAIM_FOR) == 1
    assert _row(event).admins_told_at == T0 + upkeep.CLAIM_FOR and len(backend.calls) == 2


def test_a_refused_alert_holds_back_no_other(backend, ann):
    """PhishAwareness answered - the refusal is this alert's own: the run goes on with the
    next one (were it to stop, the oldest refused alert would come first at every run, and
    nothing behind it would ever go)."""
    refused, after_it = _event(ann), _event(ann, "code_lock", at=T0 + timedelta(seconds=1))
    backend.answer = [IN_THE_FUTURE, _Answer(200, {"status": "sent", "admins": 2})]
    assert upkeep.tell_administrators(T0 + timedelta(seconds=2)) == 1
    assert [call["body"]["kind"] for call in backend.calls] == ["copied_device", "code_lock"]
    assert _row(refused).admins_told_at is None and _row(after_it).admins_told_at is not None


def test_while_phishawareness_is_away_it_waits_and_is_tried_again(backend, ann):
    backend.answer = httpx.ConnectError("no answer")
    event = _event(ann)
    assert upkeep.tell_administrators(T0) == 0
    row = _row(event)
    assert row.admins_told_at is None and row.admins_after == T0 + upkeep.CLAIM_FOR
    assert upkeep.tell_administrators(T0 + timedelta(minutes=1)) == 0     # not due yet
    assert len(backend.calls) == 1
    backend.answer = _Answer(200, {"status": "sent", "admins": 1})
    assert upkeep.tell_administrators(T0 + upkeep.CLAIM_FOR) == 1         # due again: sent
    assert _row(event).admins_told_at == T0 + upkeep.CLAIM_FOR


@pytest.mark.parametrize("answer", [
    _Answer(500, {"detail": "boom"}),
    _Answer(503, {"detail": "The administrators could not be emailed just now - try again later."}),   # FX26
    _Answer(404, {"detail": "Not Found"}),          # a PhishAwareness older than Phase 7
    _Answer(401, {"detail": "bad token"}),
    _Answer(200, {"status": "maybe"}),              # an answer that is not one of its two
    _Answer(200, None),
])
def test_any_other_answer_is_tried_again_and_ends_the_run(backend, ann, answer):
    backend.answer = answer
    first, second = _event(ann), _event(ann, "code_lock", at=T0 + timedelta(seconds=1))
    assert upkeep.tell_administrators(T0 + timedelta(seconds=2)) == 0
    assert len(backend.calls) == 1                  # one failure is enough for this run
    assert _row(first).admins_told_at is None and _row(second).admins_told_at is None
    assert _row(first).admins_after == T0 + timedelta(seconds=2) + upkeep.CLAIM_FOR


def test_without_a_service_token_nothing_is_sent(backend, ann):
    set_setting(pa_service_token="")
    event = _event(ann)
    assert upkeep.tell_administrators(T0) == 0
    assert backend.calls == [] and _row(event).admins_after == T0        # still due, unclaimed


def test_only_due_high_risk_events_go(backend, ann):
    _event(ann, "new_device", after=None)                               # never for the administrators
    _event(ann, after=T0 + timedelta(minutes=1))                        # not yet
    _event(ann, told=T0 - timedelta(minutes=1))                         # done already
    assert upkeep.tell_administrators(T0) == 0 and backend.calls == []


def test_the_oldest_go_first_and_a_run_takes_a_batch(backend, ann, monkeypatch):
    monkeypatch.setattr(upkeep, "BATCH", 2)
    late = _event(ann, at=T0 + timedelta(seconds=2), after=T0 + timedelta(seconds=2))
    early = _event(ann, "code_lock", at=T0, after=T0)
    middle = _event(ann, "wasnt_me", at=T0 + timedelta(seconds=1), after=T0 + timedelta(seconds=1))
    assert upkeep.tell_administrators(T0 + timedelta(seconds=3)) == 2
    assert [c["body"]["kind"] for c in backend.calls] == ["code_lock", "wasnt_me"]
    assert _row(late).admins_told_at is None and None not in (_row(early).admins_told_at,
                                                             _row(middle).admins_told_at)


def test_two_runs_at_once_send_it_once(backend, ann):
    """The second process finds the row claimed by the first."""
    _event(ann)
    seen = []
    backend.during = lambda: seen.append(upkeep.tell_administrators(T0)) if not seen else None
    assert upkeep.tell_administrators(T0) == 1
    assert seen == [0] and len(backend.calls) == 1


def test_no_database_connection_is_held_while_phishawareness_is_asked(file_db, backend):
    """On a database FILE (one connection per session, as in production):
    `backend` writes its setting there - file_db comes first."""
    _event(make_employee_on(file_db))

    def meanwhile():
        assert file_db.pool.checkedout() == 0                           # nothing held
        with file_db.connect() as other:                                # and a writer is not kept waiting
            other.execute(text("PRAGMA busy_timeout = 0"))
            other.execute(text("UPDATE settings SET updated_at = updated_at"))
            other.commit()
    backend.during = meanwhile
    assert upkeep.tell_administrators(T0) == 1


def make_employee_on(engine) -> str:
    """An employee in the file database (the fake roster is not needed here)."""
    with dbm.SessionLocal() as db:
        user = m.PortalUser(email="cy@acme.test", full_name="Cy", password_hash="x",
                            status=m.STATUS_ACTIVE, confirmed_at=T0)
        db.add(user)
        db.commit()
        return user.id


@pytest.mark.usefixtures("own_outbox")               # its sign-ins' notices: the test's own outbox (FX115)
def test_a_copied_cookie_reaches_phishawareness_end_to_end(backend, ann):
    def sign_in(ua, cookie=None):
        browser = TestClient(app, client=("198.51.100.7", 1), headers={"user-agent": ua})
        if cookie:
            browser.cookies.set(security.DEVICE_COOKIE, cookie)
        step = password_step(browser, ANN)
        return browser.post("/api/portal/auth/login/code", headers=step_headers(step),
                            json={"code": code_for(secret_of(ANN))})
    device = sign_in("Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:131.0) Gecko/20100101 Firefox/131.0"
                     ).cookies[security.DEVICE_COOKIE]
    sign_in(CHROME, device)
    assert upkeep.tell_administrators(datetime.now(timezone.utc) + timedelta(seconds=1)) == 1
    [call] = backend.calls
    assert call["body"]["kind"] == "copied_device" and call["body"]["browser"] == "Chrome on Windows"


def _meanwhile(monkeypatch, **values):
    """Another process changes the event between this run's look at what is
    due and its claim (resolve_conn runs between the two)."""
    real = upkeep.pa.resolve_conn

    def resolve(db, **kw):
        with dbm.SessionLocal() as other:
            other.execute(update(m.PortalSignInEvent).values(**values))
            other.commit()
        return real(db, **kw)
    monkeypatch.setattr(upkeep.pa, "resolve_conn", resolve)


def test_an_event_another_run_claimed_meanwhile_is_left_to_it(backend, ann, monkeypatch):
    event = _event(ann)
    _meanwhile(monkeypatch, admins_after=T0 + upkeep.CLAIM_FOR)
    assert upkeep.tell_administrators(T0) == 0 and backend.calls == []
    assert _row(event).admins_after == T0 + upkeep.CLAIM_FOR


def test_an_event_another_run_finished_meanwhile_is_not_sent_again(backend, ann, monkeypatch):
    event = _event(ann)
    _meanwhile(monkeypatch, admins_told_at=T0)
    assert upkeep.tell_administrators(T0) == 0 and backend.calls == []
    assert _row(event).admins_after == T0


def test_finished_events_never_take_a_runs_place(backend, ann, monkeypatch):
    """A finished event keeps its admins_after: were it still looked at, enough
    of them would fill every run's batch and nothing new would go."""
    monkeypatch.setattr(upkeep, "BATCH", 1)
    _event(ann, at=T0 - timedelta(hours=1), after=T0 - timedelta(hours=1), told=T0 - timedelta(minutes=59))
    waiting = _event(ann, "code_lock")
    assert upkeep.tell_administrators(T0) == 1
    assert backend.calls[0]["body"]["kind"] == "code_lock" and _row(waiting).admins_told_at == T0


# --- a refusal that lasts (Phase 7b, step 7 item 6 - 7a's N131 rule): an older PhishAwareness ----------
OLDER = _Answer(422, {"detail": [{"type": "literal_error", "loc": ["body", "kind"],
                                  "msg": "Input should be 'copied_device', ..."}]})     # not this kind


@pytest.mark.parametrize("waited, again", [(timedelta(minutes=20), timedelta(minutes=20)),
                                           (timedelta(hours=3), timedelta(hours=1)),
                                           (timedelta(hours=23, minutes=59), timedelta(hours=1))])
def test_a_refused_alert_waits_as_long_as_it_has_waited_at_most_an_hour(backend, ann, waited, again):
    backend.answer = OLDER
    event = _event(ann, "outside_country")
    assert upkeep.tell_administrators(T0 + waited) == 0
    row = _row(event)
    assert row.admins_told_at is None and row.admins_after == T0 + waited + again


def test_an_alert_refused_for_a_day_is_given_up_and_stays_listed(backend, ann, caplog):
    backend.answer = OLDER
    event = _event(ann, "blocked_country")
    with dbm.SessionLocal() as db:
        db.execute(update(m.PortalSignInEvent).where(m.PortalSignInEvent.id == event)
                   .values(listed_at=T0, detail={"country": "US", "outside": ["US"]}))
        db.commit()
    with caplog.at_level(logging.ERROR, logger="app.upkeep"):
        assert upkeep.tell_administrators(T0 + timedelta(days=1)) == 0
    row = _row(event)
    assert (row.admins_after, row.admins_told_at, row.listed_at) == (None, None, T0)      # not told; listed
    assert any("given up" in rec.getMessage() and event in rec.getMessage() for rec in caplog.records
               if rec.levelno == logging.ERROR)
    assert upkeep.tell_administrators(T0 + timedelta(days=2)) == 0 and len(backend.calls) == 1   # never again


def test_a_refusal_after_another_run_took_it_changes_nothing(backend, ann, monkeypatch):
    backend.answer = OLDER
    event = _event(ann)
    backend.during = lambda: _meanwhile_claim(event, T0 + timedelta(hours=2))
    upkeep.tell_administrators(T0 + timedelta(minutes=20))
    assert _row(event).admins_after == T0 + timedelta(hours=2)          # the other run's claim stands


def _meanwhile_claim(event_id, after):
    with dbm.SessionLocal() as db:
        db.execute(update(m.PortalSignInEvent).where(m.PortalSignInEvent.id == event_id)
                   .values(admins_after=after))
        db.commit()
