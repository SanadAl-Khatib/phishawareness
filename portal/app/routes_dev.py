"""Dev-only viewer for the portal's account-email outbox (app/mail/outbox.py)
- the portal's own copy of the backend's viewer (decision E).

In development without SMTP, activation/reset messages land in the outbox
instead of a mailbox; these pages let a developer read them - and open the
one link - in a browser. They hold live account links, so every route
answers 404, exactly like an unknown URL, unless ALL of these hold:
  * PORTAL_DEV_OUTBOX_VIEWER=1 and PORTAL_ENV names a development
    environment (allow-list);
  * the connection comes from loopback and the Host header is a loopback
    name - a DNS-rebinding page connects from loopback but sends its own Host;
  * no proxy is involved: no X-Forwarded-* header and none of the others that
    proxies, load balancers and CDNs add (_PROXY_HEADERS - N3769; a trusted
    X-Forwarded-For could make a remote visitor look local). A forwarder on
    this machine that adds no header at all and rewrites Host (a bare nginx
    proxy_pass, an ssh -R tunnel) cannot be told apart - so the
    viewer stays off unless PORTAL_DEV_OUTBOX_VIEWER=1;
  * a browser request is not from another site (Sec-Fetch-Site).
The routes live outside /api. Not part of the API schema. The pages hold
no script and get their own strict Content-Security-Policy.

    GET /dev/outbox              list (HTML)
    GET /dev/outbox/{id}         one message (HTML, its link clickable)
    GET /dev/api/outbox          list (JSON)
    GET /dev/api/outbox/{id}     one message (JSON)
"""
from __future__ import annotations

import html
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse

from app.config import settings
from app.mail import outbox
from app.mail.mailer import is_loopback_host

_LOCAL_NAMES = {"localhost", "127.0.0.1", "[::1]"}
# what a proxy, a load balancer or a CDN names the client, the first host or its own pass by, beside every
# X-Forwarded-* (_through_a_proxy) - lower case, as the headers are read
_PROXY_HEADERS = ("forwarded", "x-real-ip", "via", "x-original-forwarded-for", "x-original-host",
                  "x-client-ip", "x-cluster-client-ip", "x-arr-clientip", "true-client-ip",
                  "cf-connecting-ip", "cf-connecting-ipv6", "cf-ray", "cdn-loop", "fastly-client-ip",
                  "fly-client-ip", "x-azure-clientip", "x-envoy-external-address", "x-amzn-trace-id")


def _host_name(host: str) -> str:
    """The Host header without its port: "[::1]:8000" -> "[::1]"."""
    host = host.strip().lower()
    if host.startswith("["):
        return host[:host.find("]") + 1] if "]" in host else host
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


def _through_a_proxy(headers) -> bool:
    """Whether a proxy says it passed the request on (N3544) - one that says nothing cannot be told apart."""
    return any(name in _PROXY_HEADERS or name.startswith("x-forwarded") for name in headers.keys())


def _local_development_only(request: Request) -> None:
    h = request.headers
    allowed = (settings.is_development() and settings.DEV_OUTBOX_VIEWER
               and request.client is not None and is_loopback_host(request.client.host)
               and _host_name(h.get("host", "")) in _LOCAL_NAMES
               and not _through_a_proxy(h)
               and h.get("sec-fetch-site", "none") in ("none", "same-origin"))
    if not allowed:
        raise HTTPException(404, "Not Found")


router = APIRouter(include_in_schema=False, dependencies=[Depends(_local_development_only)])

_URL = re.compile(r"https?://[^\s<>\"']+")


def _message_or_404(mid: str) -> dict:
    msg = outbox.read(mid)
    if msg is None:
        raise HTTPException(404, "Not Found")
    return msg


# No script, style or frame on these pages (the portal's own CSP is looser -
# the middleware only fills in headers a response has not set).
_STRICT_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"


def _page(title: str, content: str) -> HTMLResponse:
    return HTMLResponse(
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f"<title>{html.escape(title)}</title></head><body>{content}</body></html>",
        headers={"Content-Security-Policy": _STRICT_CSP})


def _linkify(text: str) -> str:
    """Escaped text with its http(s) URLs as links."""
    out, pos = [], 0
    for m in _URL.finditer(text):
        url = html.escape(m.group(0))
        out += [html.escape(text[pos:m.start()]), f'<a href="{url}">{url}</a>']
        pos = m.end()
    out.append(html.escape(text[pos:]))
    return "".join(out)


@router.get("/dev/api/outbox")
def outbox_list() -> list[dict]:
    return outbox.list_messages()


@router.get("/dev/api/outbox/{mid}")
def outbox_message(mid: str) -> dict:
    return _message_or_404(mid)


@router.get("/dev/outbox", response_class=HTMLResponse)
def outbox_page() -> HTMLResponse:
    rows = "".join(
        f"<tr><td>{html.escape(m['date'])}</td><td>{html.escape(m['to'])}</td>"
        f'<td><a href="/dev/outbox/{m["id"]}">{html.escape(m["subject"])}</a></td></tr>'
        for m in outbox.list_messages())
    return _page("Dev outbox", (
        "<h1>Dev outbox</h1><p>Portal account email saved on this machine because "
        "PORTAL_SMTP_HOST is not set (development only). Newest first.</p>"
        f"<table><tr><th>Date</th><th>To</th><th>Subject</th></tr>{rows}</table>"))


@router.get("/dev/outbox/{mid}", response_class=HTMLResponse)
def outbox_message_page(mid: str) -> HTMLResponse:
    m = _message_or_404(mid)
    head = "".join(f"<tr><th>{k}</th><td>{html.escape(m[k.lower()])}</td></tr>"
                   for k in ("From", "To", "Date", "Subject"))
    return _page(m["subject"], (
        f'<p><a href="/dev/outbox">All messages</a></p><table>{head}</table>'
        f"<pre>{_linkify(m['body'])}</pre>"))
