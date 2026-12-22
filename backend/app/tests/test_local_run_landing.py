"""Phase 9c, R4 (PLAN_PHASE9C_BUILD.md section 7; decisions 3, 18, 19; SR-06, SR-13, TR-01, TR-09, TR-14,
TR-25, BD-14; N3110, N3111): the local runs' landing route, GET /sim/l?rid= and POST /sim/seen, where
its page's signals go (test_local_run_landing_signals.py) - outside /api/v1, out of the API description.

* On this PC only, checked in code - else 404, as an unknown address: the client a loopback address; the Host
  header exactly the landing base's host (sim_runs.landing_base(): 127.0.0.1, or [::1]) with any port -
  `localhost`, the console's cookies' host, and every other name refused; none of routes_dev._PROXY_HEADERS
  (imported, Via included). Not routes_dev's development clause, nor its Sec-Fetch-Site rule. Off this PC no
  method, trailing slash or number of requests tells its addresses from an unknown one (R-c-2, N3543).
* A console session's or sign-in's cookie - pa_session, pa_csrf, pa_pending, pa_pending_csrf, plain or
  __Host-, whatever the ENV, or the legacy pair - gets the teaching page, nothing recorded; pa_device alone
  is no session and is taken.
* It records only for a running local run (recipients.local_run_recording: the campaign running AND the
  run's own row sent and not ended - N3210): an unknown rid, a draft, halted or completed run's, a GoPhish
  campaign's, a rid two runs share, no rid, two rids - the same teaching page, nothing recorded.
* GET records "clicked" once, its source "landing", with an audit row, and serves our fixed page
  (backend/app/static/sim_landing.html) - for link_only the teaching page at once. Its own headers: the CSP of
  R4 exactly (a new nonce each answer, no 'self' in script-src), no-referrer, no-store. Every <script> and
  <style> carries the nonce; no inline event or style attribute; no script source at all; the
  form posts to the page's own address; its fields have no name. The beacon's settings one script, from
  json.dumps with <, >, &, U+2028 and U+2029 escaped; the rid never in the page; no draft text on it.
* The token embedded is the one the beacon accepts (beacon.beacon_token): read by its column alone - with
  every other secret of the organisation unreadable the page carries it and the beacon records; unreadable,
  the page carries none (said in the log) and the beacon refuses the page's posts.
* The page holds its script itself (chat 73, I-e: a strict tracker blocker never asks for a file called
  beacon.js): backend/app/static/beacon.js, a byte-equal copy of instrumentation/beacon.js, without its
  opening comment, in one <script> under the answer's nonce; the page asks for no other file.
* Its own rate-limit group ("/sim/", "landing", 10); its signals' is the beacon's.
"""
import json
import logging
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import text, update

import app.db.base as base
from app.api import ratelimit, routes_dev, sim_landing
from app.config import settings
from app.db import models as m
from app.integrations import beacon
from app.logging_config import LOGGER_NAME
from app.main import app
from app.tests.local_runs import CONTENT, draft, make_run, organisation, person, runs_path, send, signed_in

REPO = Path(__file__).resolve().parents[3]
STATIC = REPO / "backend" / "app" / "static"
TOKEN = "acme-own-beacon-token-0123456789"
OTHER = ("webhook_secret", "gophish_api_key", "portal_service_token", "entra_client_secret",
         "ldap_bind_password")
ENDPOINT = "/sim/seen"                   # where the page's signals go, on its own origin
POLICY = ("default-src 'none'; script-src 'nonce-{n}'; style-src 'nonce-{n}'; connect-src 'self'; "
          "form-action 'self'; img-src 'none'; frame-ancestors 'none'; base-uri 'none'")
NONCE = re.compile(r"script-src 'nonce-([A-Za-z0-9_-]{22})'")
SESSIONS = ("pa_session", "pa_csrf", "pa_pending", "pa_pending_csrf")
LEGACY = ("access_token", "csrf_token")
NOT_FOUND = {"detail": "Not Found"}


def pc(base_url: str = "http://127.0.0.1:8000", client: str = "127.0.0.1") -> TestClient:
    """A browser on this PC: a loopback client, the Host of `base_url`."""
    return TestClient(app, base_url=base_url, client=(client, 50000))


@pytest.fixture(autouse=True)
def _heard_here(monkeypatch):
    monkeypatch.setattr(logging.getLogger(LOGGER_NAME), "propagate", True)


@pytest.fixture(autouse=True)
def _nothing_said_yet(monkeypatch):
    monkeypatch.setattr(beacon, "_unreadable", {})


@pytest.fixture(autouse=True)
def _default_base(monkeypatch):
    monkeypatch.setattr(settings, "SIM_LANDING_BASE", "")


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


def _sent(client, tid, auth, vector="credential_harvest"):
    """A run of one person, its draft approved and sent: (the run's id, the person's rid)."""
    run = make_run(client, tid, auth, [person(tid, "Ann Lee")], vector=vector)
    draft(run["id"])
    assert send(client, tid, run["id"], auth).status_code == 200
    return run["id"], _rid(run["id"])


@pytest.fixture
def running(client, acme, operator):
    return _sent(client, acme, operator)


def _rid(run_id):
    with base.SessionLocal() as s:
        [rid] = [t.gophish_rid for t in s.query(m.CampaignTarget).filter_by(campaign_id=run_id)]
        return rid


def _events(campaign_id):
    # the send's own "sent" rows - one a person, source "simulation" (Phase 9c, D1) - are not the route's or
    # the beacon's: test_ignored_campaigns.py holds them
    with base.SessionLocal() as s:
        return sorted((e.event_type.value, e.event_metadata) for e in
                      s.query(m.InteractionEvent).filter_by(campaign_id=campaign_id)
                      .filter(m.InteractionEvent.event_type != m.EventType.sent))


def _all_events():
    with base.SessionLocal() as s:          # the send's own "sent" rows left out, as in _events
        return s.query(m.InteractionEvent).filter(m.InteractionEvent.event_type != m.EventType.sent).count()


def _audits(action="ingest_landing_event"):
    with base.SessionLocal() as s:
        return [(a.actor, a.detail) for a in s.query(m.AuditLog).filter_by(action=action)]


def _status(run_id, status):
    with base.SessionLocal() as s:
        s.get(m.Campaign, run_id).status = m.CampaignStatus(status)
        s.commit()


def _get(rid=None, *, query=None, browser=None, **kw):
    return (browser or pc()).get("/sim/l" + (query if query is not None else f"?rid={rid}"), **kw)


def _signal(tid, rid, *, browser=None, **kw):
    """A signal of the page - a field chosen - as its script posts it."""
    return (browser or pc()).post(f"{ENDPOINT}?tenant_id={tid}", json={
        "token": TOKEN, "rid": rid, "events": [{"type": "field_focus"}]}, **kw)


def _ask(which, tid, rid, **kw):
    """The route's two addresses, each asked as the browser asks it."""
    return _get(rid, **kw) if which == "page" else _signal(tid, rid, **kw)


class Page(HTMLParser):
    """What a page holds: each tag with its attributes; each script's text."""

    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.tags, self.scripts, self._in = [], [], None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        if tag == "script":
            self.scripts.append("")
            self._in = len(self.scripts) - 1

    def handle_endtag(self, tag):
        if tag == "script":
            self._in = None

    def handle_data(self, data):
        if self._in is not None:
            self.scripts[self._in] += data

    def named(self, name):
        return [attrs for tag, attrs in self.tags if tag == name]


def _nonce(r):
    found = NONCE.search(r.headers["content-security-policy"])
    assert found, r.headers["content-security-policy"]
    return found.group(1)


def _inline(r) -> str:
    """The text of the page's settings: the first of its two scripts, both inline."""
    page = Page(r.text)
    assert len(page.scripts) == 2 and not any("src" in attrs for attrs in page.named("script"))
    return page.scripts[0]


def _settings(r) -> dict:
    """The beacon's settings, read back from the page's first script."""
    inline = _inline(r)
    found = re.fullmatch(r"\s*window\.PHISH_BEACON = (.*);\s*", inline, re.S)
    assert found, inline
    return json.loads(found.group(1))


def _teaching(r) -> bool:
    page = Page(r.text)
    return r.status_code == 200 and "This was a phishing simulation" in r.text and not page.named("form") \
        and not page.named("script")


def _same_answer(r) -> tuple:
    """An answer with its nonce taken out - each answer has its own."""
    n = _nonce(r)
    headers = sorted((k, v.replace(n, "N")) for k, v in r.headers.items()
                     if k not in ("date", "content-length"))
    return r.status_code, r.text.replace(n, "N"), tuple(headers)


# --- on this PC only ---------------------------------------------------------------------------------------
@pytest.mark.parametrize("which", ["page", "signals"])
@pytest.mark.parametrize("host", ["localhost:8000", "localhost", "LOCALHOST:8000", "attacker.example",
                                  "127.0.0.1.nip.io:8000", "127.0.0.2:8000", "[::1]:8000", "127.0.0.1:",
                                  "127.0.0.1:8000:80", "127.0.0.1:80a", " 127.0.0.1:8000", "0.0.0.0:8000",
                                  ""])
def test_another_host_is_404_as_an_unknown_address(running, acme, which, host):
    _, rid = running
    r = _ask(which, acme, rid, headers={"Host": host})
    assert (r.status_code, r.json()) == (404, NOT_FOUND)
    assert _all_events() == 0


@pytest.mark.parametrize("host", ["127.0.0.1:8000", "127.0.0.1", "127.0.0.1:5173", "127.0.0.1:65535"])
def test_the_base_host_with_any_port_is_answered(running, acme, host):
    run_id, rid = running
    r = _get(rid, headers={"Host": host})
    assert r.status_code == 200 and Page(r.text).named("form")
    assert _signal(acme, rid, headers={"Host": host}).status_code == 202


def test_the_ipv6_base_answers_its_own_host_only(running, monkeypatch):
    monkeypatch.setattr(settings, "SIM_LANDING_BASE", "http://[::1]:8000")
    _, rid = running
    six = pc(client="::1")              # Starlette's TestClient takes no IPv6 base_url: the Host header given
    assert six.get(f"/sim/l?rid={rid}", headers={"Host": "[::1]:8000"}).status_code == 200
    assert six.get(f"/sim/l?rid={rid}", headers={"Host": "[::1]"}).status_code == 200
    assert six.get(f"/sim/l?rid={rid}", headers={"Host": "127.0.0.1:8000"}).status_code == 404
    assert pc().get(f"/sim/l?rid={rid}").status_code == 404


@pytest.mark.parametrize("which", ["page", "signals"])
@pytest.mark.parametrize("ip", ["203.0.113.9", "192.168.1.5", "10.0.0.1", "testclient"])
def test_a_client_off_this_pc_is_404(running, acme, which, ip):
    _, rid = running
    r = _ask(which, acme, rid, browser=pc(client=ip))
    assert (r.status_code, r.json()) == (404, NOT_FOUND)
    assert _all_events() == 0


def test_a_loopback_client_of_either_family_is_answered(running):
    _, rid = running
    for ip in ("127.0.0.1", "127.8.9.10", "::1"):
        assert pc(client=ip).get(f"/sim/l?rid={rid}").status_code == 200, ip


def test_the_proxy_headers_are_routes_devs_own_via_included():
    """Imported, not copied (TR-14)."""
    assert sim_landing._PROXY_HEADERS is routes_dev._PROXY_HEADERS
    assert "via" in sim_landing._PROXY_HEADERS


# R-c-3 (N3544): the headers proxies, load balancers and CDNs name the client, the first host or their own
# pass by - one of them alone refuses. By hand: routes_dev's six, the second adversarial check's list and the
# best known makers'
FORWARDED = ("Forwarded", "Via", "X-Forwarded-For", "X-Forwarded-Host", "X-Forwarded-Proto", "X-Real-IP",
             "X-Forwarded-Port", "X-Forwarded-Server", "X-Forwarded-Prefix", "X-Forwarded-Anything",
             "X-Original-Forwarded-For", "X-Original-Host", "X-Client-IP", "X-Cluster-Client-IP",
             "X-ARR-ClientIP", "True-Client-IP", "CF-Connecting-IP", "CF-Connecting-IPv6", "CF-Ray",
             "CDN-Loop", "Fastly-Client-IP", "Fly-Client-IP", "X-Azure-ClientIP",
             "X-Envoy-External-Address", "X-Amzn-Trace-Id")


def test_routes_devs_own_are_among_them():
    assert set(routes_dev._PROXY_HEADERS) <= {name.lower() for name in FORWARDED}


@pytest.mark.parametrize("which", ["page", "signals"])
@pytest.mark.parametrize("header", FORWARDED)
def test_each_proxy_header_is_404(running, acme, which, header):
    _, rid = running
    r = _ask(which, acme, rid, headers={header: "127.0.0.1"})
    assert (r.status_code, r.json()) == (404, NOT_FOUND)
    assert _all_events() == 0


# R-c-2 (N3543): another method was 405 (with the methods it takes) and a trailing slash a redirect to the
# page - answered by the router before the route's own check. Off this PC every such request is what an
# unknown address answers, to the header.
OFF = {"a client off this PC": ("203.0.113.9", {}),
       "another Host": ("127.0.0.1", {"Host": "attacker.example"}),
       "the console's Host": ("127.0.0.1", {"Host": "localhost:8000"}),
       "a proxy": ("127.0.0.1", {"X-Forwarded-Server": "proxy"})}


@pytest.mark.parametrize("off", OFF)
@pytest.mark.parametrize("path", ["/sim/l", "/sim/l/", "/sim/seen", "/sim/seen/"])
def test_off_this_pc_no_method_and_no_slash_tells_it_from_an_unknown_address(running, path, off):
    _, rid = running
    ip, headers = OFF[off]
    browser = pc(client=ip)

    def said(method, where):
        r = browser.request(method, where, params={"rid": rid}, headers=headers, follow_redirects=False)
        return r.status_code, r.text, sorted((k, v) for k, v in r.headers.items() if k != "date")
    for method in ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "TRACE", "PROPFIND"):
        unknown = said(method, "/nothing/at/all")
        assert unknown[0] == 404 and said(method, path) == unknown, method
        assert said(method, "/sim/nothing-here") == unknown, method
    assert _all_events() == 0


def test_off_this_pc_its_rate_limit_does_not_tell_it_either(running, monkeypatch):
    """An unknown address is never limited: nor are these, off this PC - on it the landing budget stays."""
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 1)              # the landing group: 10 a minute
    ratelimit._reset()
    try:
        _, rid = running
        away = pc(client="203.0.113.9")
        assert {away.get(f"/sim/l?rid={rid}").status_code for _ in range(12)} == {404}
        assert {_get(rid, headers={"Host": "localhost:8000"}).status_code for _ in range(12)} == {404}
        assert {_signal("x", rid, browser=away).status_code for _ in range(12)} == {404}
        assert [_get(rid).status_code for _ in range(12)] == [200] * 10 + [429] * 2
    finally:
        ratelimit._reset()


def test_on_this_pc_another_method_and_a_slash_are_answered_as_before(running):
    run_id, rid = running
    assert (pc().put(f"/sim/l?rid={rid}").status_code, pc().get(ENDPOINT).status_code) == (405, 405)
    r = _get(query=f"/?rid={rid}", follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (307, f"http://127.0.0.1:8000/sim/l?rid={rid}")
    assert _events(run_id) == []


@pytest.mark.parametrize("site", ["cross-site", "same-site", "none", "same-origin"])
def test_a_link_opened_from_another_site_is_answered(running, site):
    """Not routes_dev's Sec-Fetch-Site rule: the link is opened from the demo inbox, on the console's site."""
    _, rid = running
    assert _get(rid, headers={"Sec-Fetch-Site": site}).status_code == 200


def test_outside_development_too(running, monkeypatch):
    """Not routes_dev's development clause: the route is the demo's, whatever the ENV."""
    monkeypatch.setattr(settings, "ENV", "production")
    _, rid = running
    assert _get(rid).status_code == 200


# --- no console session or sign-in cookie -------------------------------------------------------------------
@pytest.mark.parametrize("env", ["development", "production"])
@pytest.mark.parametrize("cookie", [*SESSIONS, *(f"__Host-{c}" for c in SESSIONS), *LEGACY])
def test_a_session_or_sign_in_cookie_gets_the_teaching_page_and_nothing_is_recorded(running, monkeypatch,
                                                                                     env, cookie):
    monkeypatch.setattr(settings, "ENV", env)
    run_id, rid = running
    for value in ("x", ""):
        r = _get(rid, headers={"Cookie": f"{cookie}={value}"})
        assert _teaching(r), (cookie, value)
    assert _events(run_id) == [] and _audits() == []


@pytest.mark.parametrize("cookie", ["pa_device", "__Host-pa_device"])
def test_the_device_cookie_alone_is_no_session(running, cookie):
    run_id, rid = running
    r = _get(rid, headers={"Cookie": f"{cookie}=d" + "0" * 40})
    assert r.status_code == 200 and Page(r.text).named("form")
    assert _events(run_id) == [("clicked", {"source": "landing"})]


def test_the_device_cookie_beside_a_session_cookie_is_refused(running):
    run_id, rid = running
    assert _teaching(_get(rid, headers={"Cookie": "pa_device=d1; pa_session=x"}))
    assert _events(run_id) == []


# --- records only for a running local run ---------------------------------------------------------------
def test_a_running_runs_get_records_clicked_once_from_the_landing_with_an_audit_row(running, acme):
    run_id, rid = running
    for _ in range(3):
        assert _get(rid).status_code == 200
    assert _events(run_id) == [("clicked", {"source": "landing"})]
    with base.SessionLocal() as s:
        employee = s.query(m.CampaignTarget).filter_by(campaign_id=run_id).one().employee_id
    assert _audits() == [("landing-route", {"run": run_id, "employee": employee, "event": "clicked"})]


def test_a_link_only_run_records_the_click_and_shows_the_teaching_page_at_once(client, acme, operator):
    run_id, rid = _sent(client, acme, operator, vector="link_only")
    r = _get(rid)
    assert _teaching(r)
    assert _events(run_id) == [("clicked", {"source": "landing"})]


def _gophish_rid(tid):
    """A GoPhish campaign's recipient (no sim_runs row), running, with a rid of a local run's shape."""
    someone = person(tid)
    with base.SessionLocal() as s:
        campaign = m.Campaign(tenant_id=tid, name="Winter", tier=2, status=m.CampaignStatus.running,
                              external_ref="41", attack_vector=m.AttackVector.credential_harvest)
        s.add(campaign)
        s.flush()
        s.add(m.CampaignTarget(tenant_id=tid, campaign_id=campaign.id, employee_id=someone,
                               effective_tier=2, assigned_vector=m.AttackVector.credential_harvest,
                               gophish_rid="gpRid41gpRid41gpRid41x"))
        s.commit()
    return "gpRid41gpRid41gpRid41x"


def test_every_rid_that_records_nothing_answers_the_same(client, acme, operator, running):
    """TR-25: an unknown rid, a draft run's, a halted one's, a completed one's, a GoPhish campaign's, a rid
    two runs share, a running run whose status was put back from halted, none, an empty one, two, one of
    another shape - one answer, the teaching page, nothing recorded."""
    unknown = "NobodysRid0123456789ab"
    draft_run = make_run(client, acme, operator, [person(acme)])
    halted, halted_rid = _sent(client, acme, operator)
    assert client.post(runs_path(acme, f"/{halted}/halt"), headers=operator).status_code == 200
    completed, completed_rid = _sent(client, acme, operator)
    assert client.post(runs_path(acme, f"/{completed}/complete"), headers=operator).status_code == 200
    put_back, put_back_rid = _sent(client, acme, operator)
    assert client.post(runs_path(acme, f"/{put_back}/halt"), headers=operator).status_code == 200
    _status(put_back, "running")              # Manage's edit can, until R7 (the manager's finding 4)
    bolt = organisation("Bolt")
    shared_a, rid_a = _sent(client, bolt, signed_in(bolt, "operator")[0])
    shared_b, rid_b = _sent(client, acme, operator)
    with base.SessionLocal() as s:             # rids are unique only within an organisation
        s.execute(update(m.CampaignTarget).where(m.CampaignTarget.campaign_id == shared_b)
                  .values(gophish_rid=rid_a))
        s.commit()
    gophish = _gophish_rid(acme)
    before = _all_events()
    queries = [f"?rid={unknown}", f"?rid={_rid(draft_run['id'])}", f"?rid={halted_rid}",
               f"?rid={completed_rid}", f"?rid={put_back_rid}", f"?rid={rid_a}", f"?rid={gophish}", "",
               "?rid=",
               f"?rid={running[1]}&rid={running[1]}", f"?rid={running[1]}x%3C", f"?rid={'A' * 65}", "?id=7"]
    answers = {q: _get(query=q) for q in queries}
    for q, r in answers.items():
        assert _teaching(r), q
    assert len({_same_answer(r) for r in answers.values()}) == 1
    assert _all_events() == before == 0 and _audits() == []


@pytest.mark.parametrize("status", ["draft", "halted", "completed"])
def test_a_sent_runs_status_set_by_hand_records_nothing(running, status):
    run_id, rid = running
    _status(run_id, status)
    assert _teaching(_get(rid))
    assert _events(run_id) == []


@pytest.mark.parametrize("change", ["never sent", "halted", "completed"])
def test_the_runs_own_row_decides_too(running, change):
    """The campaign still running, but its own row says it was never sent, or it ended (N3210)."""
    run_id, rid = running
    with base.SessionLocal() as s:
        sim = s.get(m.SimRun, run_id)
        if change == "never sent":
            sim.sent_at = None
        elif change == "halted":
            sim.halted_at, sim.halted_by = sim.sent_at, "op@acme.example"
        else:
            sim.completed_at, sim.completed_by = sim.sent_at, "op@acme.example"
        s.commit()
    assert _teaching(_get(rid))
    assert _events(run_id) == []


@pytest.mark.parametrize("stored", ["A" * 65, "rid.with.dots", "rid with spaces", "rid%41"])
def test_only_a_rid_the_beacon_would_take_is_looked_up(running, stored):
    """The landing takes the beacon's own rid shape (1-64 of A-Z a-z 0-9 _ -, beacon.BeaconBatch): a local
    run's target whose stored rid has another shape - written by hand; ours are token_urlsafe(16) - is never
    found, whatever the address carries."""
    run_id, _ = running
    with base.SessionLocal() as s:
        s.execute(update(m.CampaignTarget).where(m.CampaignTarget.campaign_id == run_id)
                  .values(gophish_rid=stored))
        s.commit()
    assert _teaching(pc().get("/sim/l", params={"rid": stored}))
    assert _events(run_id) == []


def test_head_records_nothing(running):
    run_id, rid = running
    assert pc().head(f"/sim/l?rid={rid}").status_code == 405
    assert _events(run_id) == []


# --- the page and its headers ---------------------------------------------------------------------------
def test_the_pages_headers(running):
    _, rid = running
    first, second = _get(rid), _get(rid)
    for r in (first, second):
        n = _nonce(r)
        assert r.headers["content-security-policy"] == POLICY.format(n=n)
        assert r.headers["referrer-policy"] == "no-referrer"
        assert r.headers["cache-control"] == "no-store"
        assert r.headers["content-type"] == "text/html; charset=utf-8"
    assert _nonce(first) != _nonce(second)
    assert "'self'" not in first.headers["content-security-policy"].split("script-src")[1].split(";")[0]


def test_the_teaching_pages_headers(running):
    r = _get("NobodysRid0123456789ab")
    assert r.headers["content-security-policy"] == POLICY.format(n=_nonce(r))
    assert r.headers["referrer-policy"] == "no-referrer" and r.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("which", ["page", "teaching"])
def test_every_script_and_style_carries_the_nonce_and_no_inline_event_or_style(running, which):
    _, rid = running
    r = _get(rid if which == "page" else "NobodysRid0123456789ab")
    n, page = _nonce(r), Page(r.text)
    for tag in ("script", "style"):
        for attrs in page.named(tag):
            assert attrs.get("nonce") == n, (tag, attrs)
    assert page.named("style")
    for tag, attrs in page.tags:
        for name in attrs:
            assert not name.lower().startswith("on") and name.lower() != "style", (tag, name)
    assert "javascript:" not in r.text.lower()


def test_the_page_asks_for_no_other_file_and_the_form_posts_to_this_address(running):
    """Chat 73, I-e: nothing on it is fetched - no script, style, picture or frame from another address."""
    _, rid = running
    page = Page(_get(rid).text)
    assert len(page.named("script")) == 2
    for tag, attrs in page.tags:
        assert not {"src", "srcset", "href", "data", "poster", "background"} & set(attrs), (tag, attrs)
    [form] = page.named("form")
    assert form.get("method") == "post" and "action" not in form
    inputs = page.named("input")
    assert len(inputs) == 2 and all("name" not in attrs for attrs in inputs)
    assert not page.named("img") and not page.named("link") and not page.named("iframe")


def test_the_settings_are_the_beacons_and_the_rid_is_never_in_the_page(running, acme):
    _, rid = running
    r = _get(rid)
    assert _settings(r) == {"endpoint": ENDPOINT, "tenantId": acme, "token": TOKEN}
    assert rid not in r.text


def test_no_draft_text_on_the_page(running):
    _, rid = running
    page = _get(rid).text
    words = [CONTENT["subject"], CONTENT["sender_role"], CONTENT["button_label"], *CONTENT["paragraphs"],
             *CONTENT["red_flags"], "Spring check", "Ann Lee", "Acme Trading"]
    for text_ in words:
        assert text_ not in page, text_


@pytest.mark.parametrize("token", ["</script><script>alert(1)</script>", "<!--<script>", "a&b&amp;c",
                                   "line" + chr(0x2028) + "and" + chr(0x2029) + "para",
                                   "{{nonce}}{{settings}}", '"quoted\' \\ back'])
def test_the_settings_are_escaped_and_read_back_whole(running, acme, token):
    with base.SessionLocal() as s:
        s.get(m.Tenant, acme).ingest_token = token
        s.commit()
    _, rid = running
    r = _get(rid)
    inline = _inline(r)
    for raw in ("<", ">", "&", chr(0x2028), chr(0x2029)):
        assert raw not in inline, raw
    assert _settings(r)["token"] == token
    assert r.text.count("window.PHISH_BEACON = ") == 1


def test_the_token_embedded_is_the_one_the_beacon_accepts(running, acme):
    run_id, rid = running
    cfg = _settings(_get(rid))
    r = pc().post(f"{cfg['endpoint']}?tenant_id={cfg['tenantId']}",
                  json={"token": cfg["token"], "rid": rid, "events": [{"type": "field_focus"}]})
    assert r.status_code == 202
    assert ("field_focus", {"source": "beacon"}) in _events(run_id)


def test_with_no_token_of_its_own_the_page_carries_the_server_token_the_beacon_takes(client, fresh_db,
                                                                                    monkeypatch):
    monkeypatch.setattr(settings, "BEACON_INGEST_TOKEN", "the-server-wide-beacon-token")
    only = organisation("Only")
    run_id, rid = _sent(client, only, signed_in(only, "operator")[0])
    cfg = _settings(_get(rid))
    assert cfg["token"] == "the-server-wide-beacon-token"
    r = pc().post(f"{ENDPOINT}?tenant_id={only}", json={"token": cfg["token"], "rid": rid,
                                                          "events": [{"type": "field_focus"}]})
    assert r.status_code == 202 and ("field_focus", {"source": "beacon"}) in _events(run_id)


def _saved_under_another_key(tid, columns):
    other = Fernet(Fernet.generate_key())
    values = {c: other.encrypt(f"{c} under another key".encode()).decode() for c in columns}
    with base.SessionLocal() as s:
        s.execute(text(f"UPDATE tenants SET {', '.join(f'{c} = :{c}' for c in columns)} WHERE id = :id"),
                  {**values, "id": tid})
        s.commit()


def test_every_other_secret_unreadable_the_page_carries_the_token_and_the_beacon_records(running, acme):
    run_id, rid = running
    _saved_under_another_key(acme, OTHER)
    r = _get(rid)
    assert r.status_code == 200 and _settings(r)["token"] == TOKEN
    post = pc().post(f"{ENDPOINT}?tenant_id={acme}", json={"token": TOKEN, "rid": rid,
                                                            "events": [{"type": "dwell", "seconds": 5}]})
    assert post.status_code == 202 and ("dwell", {"source": "beacon"}) in _events(run_id)


def test_the_token_unreadable_the_page_carries_none_says_so_and_the_beacon_refuses(running, acme, caplog):
    run_id, rid = running
    _saved_under_another_key(acme, ("ingest_token",))
    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        r = _get(rid)
        assert r.status_code == 200
        assert _settings(r) == {"endpoint": ENDPOINT, "tenantId": acme, "token": None}
        _get(rid)
    lines = [rec.getMessage() for rec in caplog.records if rec.name.startswith(LOGGER_NAME)
             and rec.levelno == logging.WARNING]
    assert len(lines) == 1 and acme in lines[0] and "cannot be read" in lines[0]
    post = pc().post(f"{ENDPOINT}?tenant_id={acme}", json={"token": None, "rid": rid,
                                                            "events": [{"type": "field_focus"}]})
    assert post.status_code == 401
    assert _events(run_id) == [("clicked", {"source": "landing"})]


# --- the teaching page, beacon.js, the rate limit, the API description -----------------------------------
def test_the_teaching_page_has_no_script_no_form_and_its_style_carries_the_nonce(running):
    r = _get("NobodysRid0123456789ab")
    page = Page(r.text)
    assert not page.named("script") and not page.named("form") and not page.named("input")
    assert [a.get("nonce") for a in page.named("style")] == [_nonce(r)]


def test_the_pages_files_hold_their_marks_only_where_they_are_filled():
    """The landing page: the nonce in its three tags, the settings once and our script once, each alone in an
    inline script of its own; the teaching page: the nonce in its one style, neither of the others - so no
    value is ever put anywhere else."""
    landing, teaching = ((STATIC / name).read_text(encoding="utf-8") for name in ("sim_landing.html",
                                                                                   "sim_teaching.html"))
    assert landing.count("{{nonce}}") == 3 and landing.count('nonce="{{nonce}}"') == 3
    assert landing.count("{{settings}}") == 1
    assert "<script nonce=\"{{nonce}}\">window.PHISH_BEACON = {{settings}};</script>" in landing
    assert teaching.count("{{nonce}}") == 1 and '<style nonce="{{nonce}}">' in teaching
    assert landing.count("{{script}}") == 1
    assert "<script nonce=\"{{nonce}}\">\n{{script}}\n</script>" in landing
    assert "{{settings}}" not in teaching and "{{script}}" not in teaching
    for page in (landing, teaching):
        assert page.isascii()


def test_the_page_holds_the_static_script_without_its_opening_comment(running):
    """BD-14: backend/app/static/beacon.js is instrumentation/beacon.js, byte for byte - R6 changes both. The
    page's second script is that file from the line after its opening comment to its end, not a character
    more: nothing of a run, of a person or of the settings is in it, whichever page it is on."""
    source = (STATIC / "beacon.js").read_bytes()
    assert source == (REPO / "instrumentation" / "beacon.js").read_bytes()
    comment, script = source.decode("utf-8").split("\n */\n", 1)
    assert comment.startswith("/*\n") and "</script>" in comment          # why it is left out
    assert script.startswith("(function () {") and script.endswith("})();\n")
    _, rid = running
    page = Page(_get(rid).text)
    assert page.scripts[1].strip("\n") == script.strip("\n")
    assert page.scripts[1] == Page(_get(rid).text).scripts[1]


@pytest.mark.parametrize("ends", ["</script", "</SCRIPT >", "<!--", "]]>", "{{nonce}}", "{{settings}}"])
def test_a_script_that_could_end_its_own_tag_is_refused(ends):
    """The app does not start with one (the page is put together at the import): not in a text, not in a
    comment of the script. In the opening comment it is harmless - that is left out."""
    fine = "/* paste <script></script> <!-- ]]> {{.RId}} */\n(function () { go(); })();\n"
    assert sim_landing.page_script(fine) == "(function () { go(); })();"
    for bad in (fine + f'var x = "{ends}";\n', fine + f"// {ends}\n", fine.replace("go();", f"/* {ends} */")):
        with pytest.raises(RuntimeError, match="beacon.js"):
            sim_landing.page_script(bad)


@pytest.mark.parametrize("source", ["", "(function () {})();", "// one line\n(function () {})(); /* x */",
                                    "/* never closed (function () {})();"])
def test_a_script_without_its_opening_comment_is_refused(source):
    """Else what is cut off would be code."""
    with pytest.raises(RuntimeError, match="beacon.js"):
        sim_landing.page_script(source)


def test_the_scripts_own_address_is_gone(fresh_db):
    r = pc().get("/sim/beacon.js")
    assert (r.status_code, r.json()) == (404, NOT_FOUND)


def test_the_landing_has_its_own_rate_limit_group(running, monkeypatch):
    assert ("/sim/", "landing", 10) in ratelimit.GROUPS
    ratelimit._reset()
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 1)
    try:
        _, rid = running
        codes = [_get(rid).status_code for _ in range(11)]
        assert codes == [200] * 10 + [429]
        assert pc().post(f"{ENDPOINT}?tenant_id=x", json={"rid": rid, "events": [{"type": "clicked"}]}) \
            .status_code == 401                     # the beacon's own budget, not the landing's
    finally:
        ratelimit._reset()


def test_the_landing_is_outside_the_api_and_its_description():
    assert not any(path.startswith("/sim/") for path in app.openapi()["paths"])
    assert {route.path for route in sim_landing.router.routes} == {"/sim/l", ENDPOINT}
