"""The final security review's po-app-3: the ticketing webhook is somebody else's server, and the portal
waited for its answer without an end. The 10-second timeout is one READ's: a byte every few seconds starts it
again, in the headers as in the body. The sync held its lock meanwhile - every other sync answered 409, nobody
who had left was closed - until the host let go or the portal was restarted. A large answer was read whole
into memory to keep 300 characters of it.

The whole call has an end now, whatever step it is at, and at most a few KB of the answer are read. Each case
runs against a real server of the test's own on this machine."""
import socket
import threading
import time

import httpcore
import httpx
import pytest

import app.db as dbm
from app import models as m
from app import remediation as rem
from app import ticket
from app.config import settings
from app.tests.accounts import make_employee
from app.tests.drip import PATIENCE, Drip, head, tls_pair


class Host(Drip):
    """drip.py's server, for a POST: the whole request is read first, its body too - closed with a part of it
    unread, Windows resets the connection and the answer is lost."""

    def _serve(self) -> None:
        try:
            conn, _ = self._listener.accept()
        except OSError:
            return                                     # nobody came
        try:
            conn.settimeout(PATIENCE)
            if self.tls is not None:
                conn = self.tls.wrap_socket(conn, server_side=True)
            while not self._whole():
                part = conn.recv(4096)
                if not part:
                    return
                self.request += part
            end = time.monotonic() + PATIENCE
            conn.sendall(self.at_once)
            for i in range(len(self.dripped)):
                time.sleep(self.every)
                if time.monotonic() > end:
                    return
                conn.sendall(self.dripped[i:i + 1])
        except OSError:
            return                                     # the client gave up
        finally:
            conn.close()

    def _whole(self) -> bool:
        before, ended, body = self.request.partition(b"\r\n\r\n")
        length = next((int(line[15:]) for line in before.lower().split(b"\r\n")
                       if line.startswith(b"content-length:")), 0)
        return bool(ended) and len(body) >= length


SLOW = b"x" * 1000                      # a byte every 0.05 s: 50 s, but the server gives up after 4


@pytest.fixture(autouse=True)
def _short(monkeypatch):
    """The test's own hosts allowed, and the times cut: the whole call 1 s, one silence 0.6 s."""
    monkeypatch.setattr(settings, "TICKET_HOST_ALLOWLIST", "127.0.0.1")
    monkeypatch.setattr(ticket, "CALL_S", 1.0, raising=False)
    monkeypatch.setattr(ticket, "READ_S", 0.6, raising=False)


def _to(url: str) -> None:
    with dbm.SessionLocal() as db:
        db.merge(m.TicketConfig(id="singleton", enabled=True, webhook_url=url))
        db.commit()


def _timed(url: str) -> tuple[dict, float]:
    _to(url)
    began = time.monotonic()
    with dbm.SessionLocal() as db:
        out = ticket.send_test(db)
    return out, time.monotonic() - began


DRIPS = {"status line": (b"HTTP/1.1 20", b"1 Created" + SLOW),
         "headers": (b"HTTP/1.1 201 Created\r\nX-Pad: ", SLOW),
         "interim answers": (b"", b"HTTP/1.1 102 Processing\r\n\r\n" * 40)}


@pytest.mark.parametrize("where", DRIPS)
def test_an_answer_that_never_gets_to_its_body_ends_in_time(client, where):
    with Host(*DRIPS[where]) as slow:
        out, took = _timed(slow.url)
    assert out["ok"] is False and out["status_code"] is None
    assert "Timeout" in out["response"]
    assert took < 2.5, took


def test_so_it_does_over_tls(client, tmp_path, monkeypatch):
    server, trusted = tls_pair(tmp_path)
    monkeypatch.setattr(ticket.httpx, "create_ssl_context", lambda *a, **k: trusted)
    with Host(*DRIPS["headers"], tls=server) as slow:
        out, took = _timed(slow.url)
    assert "ReadTimeout" in out["response"] and took < 2.5, (out, took)


@pytest.mark.parametrize("status,ok", [("201 Created", True), ("503 Busy", False)])
def test_a_body_that_never_ends_keeps_what_the_status_line_said(client, status, ok):
    """A ticket the system took is not sent again because its answer's body was slow."""
    with Host(head(5000, status=status) + b"created ", SLOW) as slow:
        out, took = _timed(slow.url)
    assert (out["ok"], out["status_code"]) == (ok, int(status[:3]))
    assert out["response"].startswith("created x") and took < 2.5, (out, took)


@pytest.mark.parametrize("cut", [head(5000) + b"created", head(chunked=True) + b"7\r\ncreated\r\n"])
def test_a_body_cut_short_keeps_it_too(client, cut):
    with Host(cut) as short:
        out, _ = _timed(short.url)
    assert out == {"ok": True, "status_code": 200, "response": "created"}


def test_a_large_answer_is_read_only_at_its_beginning(client, monkeypatch):
    """By its size alone: with the short time of the other tests the clock could stop it first."""
    monkeypatch.setattr(ticket, "CALL_S", 30.0)
    sent = []

    def serve(listener):
        conn, _ = listener.accept()
        conn.settimeout(5)
        conn.recv(65536)
        part = b"y" * 65536
        try:
            conn.sendall(head(1024 * len(part)))                       # 64 MB
            for _ in range(1024):
                conn.sendall(part)
                sent.append(len(part))
        except OSError:
            pass
        finally:
            conn.close()
    listener = socket.create_server(("127.0.0.1", 0))
    thread = threading.Thread(target=serve, args=(listener,), daemon=True)
    thread.start()
    out, _ = _timed(f"http://127.0.0.1:{listener.getsockname()[1]}/")
    thread.join(10)
    listener.close()
    assert out == {"ok": True, "status_code": 200, "response": "y" * 300}
    assert sum(sent) < 16 * 1024 * 1024, sum(sent)                   # what the sockets hold, not the 64 MB


def test_a_compressed_answer_is_not_unpacked(client):
    """The portal asks for a plain one; a host that packs it all the same could make a few KB any size."""
    with Host(head(4, more=("Content-Encoding: gzip",)) + b"\x1f\x8b\x08\x00") as packed:
        out, _ = _timed(packed.url)
    assert (out["ok"], out["status_code"]) == (True, 200) and "compressed" in out["response"]
    assert b"accept-encoding: identity" in packed.request.lower()


def test_an_ordinary_answer_is_kept_as_before(client):
    text = "angelegt: Gr" + chr(0xfc) + "n"
    body = text.encode("latin-1")
    plain = head(len(body), status="201 Created").replace(b"application/json", b"text/plain; charset=latin-1")
    with Host(plain + body) as host:
        out, _ = _timed(host.url)
    assert out == {"ok": True, "status_code": 201, "response": text}
    said = host.request
    assert said.startswith(b"POST / HTTP/1.1\r\n") and b"content-type: application/json" in said.lower()


def test_a_slow_host_does_not_hold_the_next_sync(client, fake_pa):
    """The lock is free once the call has ended: a second sync runs, where it answered 409 without an end."""
    from app.tests.conftest import set_setting
    make_employee(fake_pa, "ann@acme.test")
    fake_pa.set_state("ann@acme.test", hrs=92, campaigns=1, engaged=1)
    set_setting(inperson_after_days=0)
    with Host(*DRIPS["headers"]) as slow:
        _to(slow.url)
        began = time.monotonic()
        with dbm.SessionLocal() as db:
            rem.sync_all(db)
            assert time.monotonic() - began < 2.5
            assert rem.sync_all(db)["synced"] == 1


# --- a name with many addresses ---------------------------------------------------------------
def test_every_address_of_the_name_shares_the_one_time(monkeypatch):
    """socket.create_connection gives EACH address the whole timeout: a name with twenty silent ones took
    twenty times as long."""
    now, tried = [100.0], []
    monkeypatch.setattr(ticket, "_clock", lambda: now[0])
    monkeypatch.setattr(ticket.socket, "getaddrinfo", lambda host, port, **kw: [
        (2, 1, 6, "", (f"198.51.100.{n}", port)) for n in range(1, 21)])

    class Silent(httpcore.SyncBackend):
        def connect_tcp(self, host, port, timeout=None, **kw):
            tried.append((host, timeout))
            now[0] += timeout
            raise httpcore.ConnectTimeout("timed out")
    backend = ticket._Backend(ticket._Left(25.0), Silent())
    with pytest.raises(httpcore.ConnectTimeout):
        backend.connect_tcp("tickets.example", 443, timeout=10.0)
    assert tried == [("198.51.100.1", 10.0), ("198.51.100.2", 10.0), ("198.51.100.3", 5.0)]
    assert now[0] == 125.0


def test_the_next_address_is_tried_when_one_refuses(monkeypatch):
    listener = socket.create_server(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    real = socket.getaddrinfo                       # an address in figures is asked for once more to connect
    monkeypatch.setattr(ticket.socket, "getaddrinfo", lambda host, p, *a, **kw: real(host, p, *a, **kw)
                        if host != "tickets.example" else
                        [(2, 1, 6, "", ("127.0.0.2", p)), (2, 1, 6, "", ("127.0.0.1", p))])
    stream = ticket._Backend(ticket._Left(5.0)).connect_tcp("tickets.example", port, timeout=2.0)
    assert stream.get_extra_info("server_addr") == ("127.0.0.1", port)
    stream.close()
    listener.close()


def test_a_name_that_is_gone_is_a_failure_to_connect(monkeypatch):
    def gone(host, port, **kw):
        raise socket.gaierror(11001, "getaddrinfo failed")
    monkeypatch.setattr(ticket.socket, "getaddrinfo", gone)
    with pytest.raises(httpcore.ConnectError):
        ticket._Backend(ticket._Left(5.0)).connect_tcp("tickets.example", 443, timeout=2.0)
    assert issubclass(httpx.ConnectError, httpx.HTTPError)
