"""A server of the test's own on loopback that sends its answer slowly - the
drip of the early review's S3 (Phase 7b) - for the country package's
downloads; and a TLS certificate of the test's own for it. The twin of the
other app's app/tests/drip.py - the same text byte for byte. Nothing leaves
the machine."""
from __future__ import annotations

import datetime as dt
import ipaddress
import socket
import ssl
import threading
import time
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

EVERY = 0.05        # a byte this often - each well inside the timeout of one read the tests set
PATIENCE = 4.0      # the server gives up this long after the request (the code before S3 waited that long)


def head(length: int | None = None, *, chunked: bool = False, pad: int = 0, status: str = "200 OK",
         more: tuple[str, ...] = ()) -> bytes:
    """An answer's status line and headers: `length` for Content-Length, or
    `chunked`; `pad` bytes more in a header of its own."""
    lines = [f"HTTP/1.1 {status}", "Content-Type: application/json", "Connection: close", *more]
    if pad:
        lines.append("X-Pad: " + "x" * pad)
    lines.append("Transfer-Encoding: chunked" if chunked else f"Content-Length: {length}")
    return ("\r\n".join(lines) + "\r\n\r\n").encode()


class Drip:
    """Takes ONE connection on 127.0.0.1, reads the request, sends `at_once`,
    then `dripped` one byte at a time, each `every` seconds after the last; it
    gives up (closes) PATIENCE seconds after the request. `tls`: a server
    context - the connection is TLS, its handshake at once."""

    def __init__(self, at_once: bytes, dripped: bytes = b"", *, tls: ssl.SSLContext | None = None,
                 every: float = EVERY):
        self.at_once, self.dripped, self.tls, self.every = at_once, dripped, tls, every
        self.request = b""
        self._listener = socket.create_server(("127.0.0.1", 0))
        self._listener.settimeout(PATIENCE)
        self.url = f"{'https' if tls else 'http'}://127.0.0.1:{self._listener.getsockname()[1]}/"
        self._thread = threading.Thread(target=self._serve, name="drip", daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        try:
            conn, _ = self._listener.accept()
        except OSError:
            return                                     # nobody came
        try:
            conn.settimeout(PATIENCE)
            if self.tls is not None:
                conn = self.tls.wrap_socket(conn, server_side=True)
            while b"\r\n\r\n" not in self.request:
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

    def close(self) -> None:
        self._listener.close()
        self._thread.join(PATIENCE + 2)

    def __enter__(self) -> Drip:
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def tls_pair(folder: Path) -> tuple[ssl.SSLContext, ssl.SSLContext]:
    """(a server's context, a client's that trusts it and nothing else): a
    certificate of the test's own for 127.0.0.1, made now, its files in
    `folder`."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "country data test")])
    now = dt.datetime.now(dt.timezone.utc)
    ski = x509.SubjectKeyIdentifier.from_public_key(key.public_key())
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(hours=1)).not_valid_after(now + dt.timedelta(hours=1))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),
                           critical=False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(
                digital_signature=True, content_commitment=False, key_encipherment=False,
                data_encipherment=False, key_agreement=False, key_cert_sign=True, crl_sign=True,
                encipher_only=False, decipher_only=False), critical=True)
            .add_extension(ski, critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_subject_key_identifier(ski),
                           critical=False)
            .sign(key, hashes.SHA256()))
    (folder / "cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (folder / "key.pem").write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(folder / "cert.pem", folder / "key.pem")
    client = ssl.create_default_context(cafile=str(folder / "cert.pem"))
    return server, client
