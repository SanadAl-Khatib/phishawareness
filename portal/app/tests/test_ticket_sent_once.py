"""The final security review's critic-7: a ticketing system that takes the ticket and answers after the
portal's wait (or whose answer is lost) counted as "failed", so the same person's ticket went out again every
hour, without an end: about twelve by the next morning.

A call that stopped after the request had gone out whole may have done what it asked: it is not repeated by
itself. One that never got that far, or that the system refused, is tried again as before. Real servers of the
test's own; the syncs are 61 minutes apart."""
import socket
import threading
from datetime import datetime, timedelta, timezone

import pytest

import app.db as dbm
from app import models as m
from app import remediation as rem
from app import ticket
from app.config import settings
from app.tests.accounts import make_employee
from app.tests.conftest import set_setting
from app.tests.drip import head
from app.tests.test_ticket_call_bounded import Host

ANN = "ann@acme.test"
T0 = datetime(2026, 12, 22, 9, 0, tzinfo=timezone.utc)
HOUR = timedelta(minutes=61)


class Desk:
    """A ticketing system: takes every request whole, keeps it, then answers `answer`, or nothing and keeps
    the connection open until the portal gives up."""

    def __init__(self, answer: bytes | None):
        self.answer, self.tickets, self.closing = answer, [], threading.Event()
        self._listener = socket.create_server(("127.0.0.1", 0))
        self.url = f"http://127.0.0.1:{self._listener.getsockname()[1]}/"
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self):
        while True:
            try:
                conn, _ = self._listener.accept()
            except OSError:
                return
            conn.settimeout(5)
            host = Host.__new__(Host)
            host.request = b""
            while not host._whole():
                host.request += conn.recv(4096)
            self.tickets.append(host.request.partition(b"\r\n\r\n")[2])
            try:
                if self.answer is not None:
                    conn.sendall(self.answer)
                else:
                    conn.recv(1)                                # until the portal hangs up
            except OSError:
                pass
            conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._listener.close()
        self._thread.join(5)


@pytest.fixture(autouse=True)
def _due(client, fake_pa, monkeypatch):
    """Ann is Critical and due for the in-person step; the portal's waits are short."""
    monkeypatch.setattr(settings, "TICKET_HOST_ALLOWLIST", "127.0.0.1")
    monkeypatch.setattr(ticket, "CALL_S", 1.0)
    monkeypatch.setattr(ticket, "READ_S", 0.3)
    make_employee(fake_pa, ANN)
    set_setting(inperson_after_days=0)
    fake_pa.set_state(ANN, hrs=92, campaigns=1, engaged=1)


def _syncs(url: str, n: int = 4) -> list[list[str]]:
    with dbm.SessionLocal() as db:
        db.merge(m.TicketConfig(id="singleton", enabled=True, webhook_url=url))
        db.commit()
        return [rem.sync_all(db, now=T0 + i * HOUR)["results"][0]["actions"] for i in range(n)]


def _escalations(actions: list[list[str]]) -> list[str]:
    return [a for one in actions for a in one if a.startswith("inperson")]


def _ann() -> m.PortalUser:
    with dbm.SessionLocal() as db:
        return db.query(m.PortalUser).filter_by(email=ANN).one()


@pytest.mark.parametrize("answer", [None, b"", b"HTTP/1.1 ", b"no HTTP at all\r\n\r\n",
                                    head(0, status="504 Gateway Timeout")],
                         ids=["no answer in time", "hung up", "cut in the status line", "not HTTP", "504"])
def test_a_ticket_that_may_have_arrived_is_not_sent_again(client, fake_pa, answer):
    with Desk(answer) as desk:
        actions = _syncs(desk.url)
    assert len(desk.tickets) == 1, actions
    assert _escalations(actions) == ["inperson_escalated"]
    ann = _ann()
    assert ann.inperson_escalated and ann.status == m.STATUS_FLAGGED and ann.escalation_attempted_at is None
    with dbm.SessionLocal() as db:
        row = db.query(m.TicketLog).one()
        # not "ok": nobody knows - and the log says what to do
        assert row.ok is False and "may have arrived" in row.response_snippet
        assert "not sent again" in row.response_snippet


@pytest.mark.parametrize("answer", [head(0, status="500 Oops"), head(0, status="503 Busy"),
                                    head(0, status="401 Who"), head(0, status="302 There")])
def test_a_ticket_the_system_refused_is_tried_again_every_hour(client, fake_pa, answer):
    with Desk(answer) as desk:
        actions = _syncs(desk.url, 3)
    assert len(desk.tickets) == 3
    assert _escalations(actions) == ["inperson_pending"] * 3 and not _ann().inperson_escalated


def test_a_ticket_that_never_got_out_is_tried_again(client, fake_pa):
    gone = socket.create_server(("127.0.0.1", 0))
    url = f"http://127.0.0.1:{gone.getsockname()[1]}/"
    gone.close()                                                # nobody listens there: refused
    assert _escalations(_syncs(url, 3)) == ["inperson_pending"] * 3
    with Desk(head(0, status="201 Created")) as desk:           # the desk is back
        with dbm.SessionLocal() as db:
            db.query(m.TicketConfig).one().webhook_url = desk.url
            db.commit()
            rem.sync_all(db, now=T0 + 4 * HOUR)
    assert len(desk.tickets) == 1 and _ann().inperson_escalated


def test_every_try_of_one_escalation_carries_the_same_id(client, fake_pa):
    """A ticketing system that said 500 and kept the ticket all the same can tell a repeat by it; the next
    time this person is stuck elevated it is another one."""
    import json
    with Desk(head(0, status="500 Oops")) as desk:
        _syncs(desk.url, 2)
        fake_pa.set_state(ANN, hrs=5)                           # lower again ...
        with dbm.SessionLocal() as db:
            rem.sync_all(db, now=T0 + 3 * HOUR)
            fake_pa.set_state(ANN, hrs=92)                      # ... and up: another escalation
            rem.sync_all(db, now=T0 + 5 * HOUR)
    first, again, later = (json.loads(t)["escalation_id"] for t in desk.tickets)
    assert first == again != later and len(first) == 36


def test_a_test_ticket_says_it_may_have_arrived(client, fake_pa):
    with Desk(None) as desk, dbm.SessionLocal() as db:
        db.merge(m.TicketConfig(id="singleton", enabled=True, webhook_url=desk.url))
        db.commit()
        out = ticket.send_test(db)
    assert out["ok"] is False and out["maybe_sent"] is True and "may have arrived" in out["response"]
