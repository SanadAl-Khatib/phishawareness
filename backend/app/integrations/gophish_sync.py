"""
GoPhish sync - pull campaigns/results from the GoPhish REST API into our
platform so an org runs everything from one front-facing console.

READ-ONLY by design: we only GET campaigns/results/timeline. We never create,
launch, or send a campaign from here - that stays an explicit action in GoPhish.
Submitted-form payloads in the timeline are ignored; only the fact of an event
is recorded (credentials are never stored), exactly like the webhook adapter.
"""
from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.request
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from typing import NamedTuple

from app.config import settings
from app.crypto import CryptoError
from app.db import models as m
from app.db.base import NUL, _holds_nul
from app.db.maintenance import normalise_email
from app.integrations import outbound, removed
from app.integrations.lengths import cut, too_long
from app.integrations.recipients import linked_campaign, record_recipients
from app.logging_config import get_logger, one_line
from app.mail.mailer import mask
from app.tenancy import is_only_tenant, lock_roster, unreadable_secret
from app.timeutil import as_utc

log = get_logger(__name__)      # the backend's log stream (review S56c-5) - not Python's last-resort handler

# a campaign GoPhish listed that the sync could not store (N1816, N3779): said in its details
CAMPAIGN_NOT_SYNCED = "Its id or its name in GoPhish holds a NUL character (0x00), which cannot be stored."
CAMPAIGN_ID_TOO_LONG = "Its id in GoPhish {why}, which cannot be stored."
HOLDS_NUL = "holds a NUL character (0x00)"
# a campaign of ours that is older than GoPhish's of its number (predates), where nothing says whether it is
# another one (take_number_off): said in the details
DATE_KEPT = ("This campaign has results from before GoPhish launched the campaign of its number, so its date "
             "stays as it is. That is right if it was linked to another number before. If GoPhish was set up "
             "anew since then, the number is another campaign's now: docs/GoPhish_Integration.md, section 4, "
             "says how to take it off.")
# what GoPhish says of a recipient that a NEW roster record is made from (_new_employee)
_NEW_PERSON_FIELDS = ("first_name", "last_name", "department", "position")

# GoPhish timeline message -> our EventType value, as the webhook's map
# (gophish_webhook.EVENT_MAP). "Email Sent" among them since Phase 9c (D2): the
# first sync after the upgrade brings past campaigns' sends, each at its own
# time (decision 28)
_EVENT_MAP = {
    "Email Sent": "sent",
    "Email Opened": "opened",
    "Clicked Link": "clicked",
    "Submitted Data": "submitted",
    "Email Reported": "reported",
}


class GoPhishError(Exception):
    def __init__(self, message: str = "", status: int | None = None, may_have_arrived: bool = False,
                 not_asked: bool = False):
        super().__init__(message)
        self.status = status            # GoPhish's HTTP status, when it answered
        # the request was sent, and what became of it is not known: GoPhish may have done what it asks (N3781)
        self.may_have_arrived = may_have_arrived
        self.not_asked = not_asked      # this server sent nothing: ten calls wait (outbound.a_place)


class GoPhishNotConfigured(GoPhishError):
    """This tenant has no GoPhish connection it may use."""


SHARED_REFUSED = ("This installation hosts more than one organisation, so the server-wide "
                  "GoPhish connection is switched off. Enter your own GoPhish API key under "
                  "Integration -> GoPhish.")
URL_WITHOUT_KEY = ("Enter the API key for this GoPhish server: the server-wide key is only "
                   "ever sent to the server-wide GoPhish URL.")
NO_KEY = "GoPhish API key not set"
KEY_UNREADABLE = unreadable_secret("GoPhish API key")


class GoPhishConn(NamedTuple):
    base_url: str
    api_key: str
    verify_tls: bool
    source: str | None      # "tenant" (its own key), "server" (the env key), None (unusable)
    problem: str | None     # why there is no usable connection


def _own_key(tenant) -> str:
    """The tenant's own API key ("" for none) - loaded by this read, alone (the
    column is deferred, N3750). One this server cannot read: GoPhishNotConfigured
    with KEY_UNREADABLE, never "" - the server-wide key would be used in its
    place."""
    try:
        return getattr(tenant, "gophish_api_key", None) or ""
    except CryptoError:
        raise GoPhishNotConfigured(KEY_UNREADABLE) from None


def connection(tenant) -> GoPhishConn:
    """The GoPhish connection this tenant may use; never raises.

    A tenant's own API key is always used - against its own URL, or the
    server-wide URL when it set none (one GoPhish can host several
    organisations, one GoPhish user each; GoPhish keeps their campaigns
    apart). The server-wide key (GOPHISH_API_KEY) is only ever sent to the
    server-wide URL, and only while the install has exactly one tenant: with
    several it gave every tenant without a key of its own the same GoPhish
    account - list, sync, complete and delete each other's campaigns
    (audit C4).

    What stays secret is the server-wide KEY; the server URL is not treated
    as one (a tenant with its own key on the shared GoPhish needs it, and a
    failed connection's error text can name the host).

    verify_tls resolves per tenant: one tenant's server having a self-signed
    cert (verify off) must not force every other tenant sharing this
    deployment to also skip verification. Over the operator's key a tenant
    may only make verification stricter."""
    own_url = (getattr(tenant, "gophish_base_url", None) or "").rstrip("/")
    server_url = (settings.GOPHISH_API_URL or "").rstrip("/")
    tenant_verify = getattr(tenant, "gophish_verify_tls", None)
    problem = None
    try:
        own_key = _own_key(tenant)
    except GoPhishNotConfigured as unreadable:
        own_key, problem = "", str(unreadable)

    if own_key or problem:
        url = own_url or server_url
        verify = tenant_verify if tenant_verify is not None else outbound.verify_tls_default(url)
        problem = problem or (None if url else "GoPhish base URL not configured")
        if url and problem is None:
            try:
                outbound.check_url(url, tenant)   # saved before the allowlist existed (H8)
            except outbound.HostNotAllowed as e:
                problem = str(e)
        return GoPhishConn(url, own_key, verify, None if problem else "tenant", problem)
    verify = (tenant_verify if tenant_verify is not None
              else outbound.verify_tls_default(own_url or server_url))
    # Without a key of its own, a tenant on a multi-tenant install gets one
    # answer whatever URL it typed - so a refusal can't confirm a guess at
    # the server URL.
    if not is_only_tenant(tenant):
        problem = SHARED_REFUSED
    elif not settings.GOPHISH_API_KEY:
        problem = NO_KEY
    elif own_url and own_url != server_url:
        problem = URL_WITHOUT_KEY
    elif not server_url:
        problem = "GoPhish base URL not configured"
    else:
        return GoPhishConn(server_url, settings.GOPHISH_API_KEY,
                           outbound.verify_tls_default(server_url) or tenant_verify is True,
                           "server", None)
    # a refusal shows the tenant only the URL it typed itself
    return GoPhishConn(own_url, "", verify, None, problem)


def resolve_conn(tenant):
    """(base_url, api_key, verify_tls) for this tenant; GoPhishNotConfigured
    when it has no connection it may use (see `connection`)."""
    c = connection(tenant)
    if c.problem:
        raise GoPhishNotConfigured(c.problem)
    return c.base_url, c.api_key, c.verify_tls


CANNOT_BE_SENT = ("the saved GoPhish address or API key holds a space, a line break or another character "
                  "that cannot be sent - enter them again")
NOT_IN_TIME = "GoPhish did not answer in time"
BROKE_OFF = "the connection to GoPhish broke off before its answer was complete"
UNREADABLE = "GoPhish's answer could not be read - check that the address is GoPhish's"
_PROXY_LOST_IT = (502, 504)         # a proxy's, before GoPhish: it had no answer, or waited too long for one


def ask(req, timeout, verify, words=lambda refused: refused.reason) -> bytes:
    """One question to GoPhish: its whole answer, as one of the calls an organisation may have at once
    (outbound.a_place). Whatever goes wrong is a GoPhishError - `words` gives an HTTP refusal's own."""
    try:
        with outbound.a_place():                    # until an error's body is read too
            return _answer(req, timeout, verify, words)
    except outbound.TooManyCalls as e:
        raise GoPhishError(str(e), not_asked=True) from e       # not sent: never may_have_arrived


def _answer(req, timeout, verify, words) -> bytes:
    """ask's own work. Which of our sentences it is, the stage decides: urllib raises a URLError while
    it connects and sends, anything else comes after the request was sent (may_have_arrived, N3781). No
    sentence quotes what was sent: the refusal of a key with a line break in it quotes the whole key
    (be-data-8)."""
    try:
        with outbound.open_url(req, timeout=timeout, verify=verify) as r:
            return outbound.read_answer(r)
    except urllib.error.HTTPError as e:
        raise GoPhishError(f"GoPhish API error {e.code}: {words(e)}", status=e.code,
                           may_have_arrived=e.code in _PROXY_LOST_IT) from e
    except urllib.error.URLError as e:
        raise GoPhishError(f"cannot reach GoPhish ({e.reason})") from e
    except outbound.HostNotAllowed as e:
        raise GoPhishError(str(e)) from e
    except (http.client.InvalidURL, ValueError):            # its header or its address, before it was sent
        raise GoPhishError(CANNOT_BE_SENT) from None
    except TimeoutError as e:
        raise GoPhishError(NOT_IN_TIME, may_have_arrived=True) from e
    except outbound.AnswerTooLarge as e:
        raise GoPhishError(f"GoPhish's answer cannot be taken: {e}", may_have_arrived=True) from e
    except (http.client.HTTPException, OSError) as e:
        raise GoPhishError(BROKE_OFF, may_have_arrived=True) from e


def read_json(answer: bytes):
    """GoPhish's answer as JSON - of a wrong address it is most often a page."""
    try:
        return json.loads(answer.decode())
    except (ValueError, RecursionError) as e:
        raise GoPhishError(UNREADABLE, may_have_arrived=True) from e


SHORT_LIST = "/api/campaigns/summary"


def _get(base, key, path, verify):
    if not base or not key:
        raise GoPhishError("GoPhish base URL or API key not configured")
    req = urllib.request.Request(base + path, headers={"Authorization": "Bearer " + key})
    return read_json(ask(req, outbound.ANSWER_S if path == SHORT_LIST else 20, verify))      # why: _short


def _short(base, key, verify) -> list[dict]:
    """GoPhish's short list of its campaigns: each with its number, name, status and times, and how many
    people came how far - nobody by name, no event. GoPhish 0.12.1 reads all its recipients several times for
    each campaign of it, so a large one's first byte may take as long as a whole answer (N3965; the guide says
    from which size on, and what makes it quick)."""
    answer = _get(base, key, SHORT_LIST, verify)
    if not isinstance(answer, dict) or "campaigns" not in answer:
        raise GoPhishError(UNREADABLE)
    campaigns = answer["campaigns"] or []
    if not (isinstance(campaigns, list)
            and all(isinstance(c, dict) and isinstance(c.get("id"), int) for c in campaigns)):
        raise GoPhishError(UNREADABLE)
    return campaigns


def short_list(tenant) -> list[dict]:
    return _short(*resolve_conn(tenant))


# what GoPhish, or a proxy before it, answers to every question alike: the key is not taken, or too many came
_EVERY_QUESTION = (401, 403, 407, 408, 429)


def _this_one_alone(e: GoPhishError) -> bool:
    """Did the question fail for the campaign it was about, while GoPhish is there and answers?"""
    return isinstance(e.__cause__, outbound.AnswerTooLarge) or (
        e.status is not None and 400 <= e.status <= 500 and e.status not in _EVERY_QUESTION)


def list_campaigns(tenant) -> Iterator[dict]:
    """GoPhish's campaigns, each with its people and events, and asked for only when its turn comes (N3861):
    in one answer they are about 700 bytes a person and campaign, more than an answer may hold
    (outbound.ANSWER_BYTES) from 36 campaigns of 2,000 people on. One deleted in GoPhish since the short list
    is passed over; one that fails for itself alone comes with the reason, as `not_synced`: the campaigns
    after it would never be reached (N3966)."""
    base, key, verify = resolve_conn(tenant)
    for short in _short(base, key, verify):
        try:
            whole = _get(base, key, f"/api/campaigns/{short['id']}/results", verify)
        except GoPhishError as e:
            if e.status == 404:
                continue
            if not _this_one_alone(e):
                raise
            whole = {"not_synced": str(e)}
        if not isinstance(whole, dict):
            raise GoPhishError(UNREADABLE)
        yield {**short, **whole}                    # the times are the short list's alone


def test_connection(tenant):
    conn = connection(tenant)
    out = {"configured": conn.problem is None, "base_url": conn.base_url,
           "source": conn.source, "verify_tls": conn.verify_tls,
           "reachable": False, "campaign_count": 0, "error": conn.problem}
    if not out["configured"]:
        return out
    try:
        out["campaign_count"] = len(short_list(tenant))
        out["reachable"] = True
    except GoPhishError as e:
        out["error"] = str(e)
    return out


def time_of(said) -> datetime | None:
    """A time as GoPhish says it, in UTC - None when it says none: nothing, a text that is no time, or the
    year 1, as Go writes a time that was never set."""
    try:
        at = as_utc(datetime.fromisoformat(said.replace("Z", "+00:00")))
    except (AttributeError, TypeError, ValueError, OverflowError):      # past year 1 or 9999 in UTC: the last
        return None
    return at if at.year > 1 else None


def launched_at(gc: dict) -> datetime | None:
    """When GoPhish launched this campaign (one it lists, its summary, its answer to a launch): what our
    campaign's age is counted from (N3774) - a time still to come for one planned for later, whose age is 0
    until then. Never before it was made in GoPhish: one given a launch date in the past went out when it was
    made (N3775). None when neither time can be read."""
    said = (time_of(gc.get("launch_date")), time_of(gc.get("created_date")))
    return max((at for at in said if at), default=None)


def _first_event(gc: dict) -> datetime | None:
    """The time of the first event GoPhish lists of a campaign, if any can be read."""
    return min((at for ev in gc.get("timeline") or [] if (at := time_of(ev.get("time")))), default=None)


_CLOCKS_APART = timedelta(days=1)       # an event of the first hours may have the time of another clock


def predates(db, camp: m.Campaign, launched: datetime) -> bool:
    """Has our campaign an event from before GoPhish launched the one of its number? Then the number names
    another campaign there now - a GoPhish that was set up anew counts from 1 again (take_number_off) -, or
    ours was linked to another number before. Either way it is not dated by that launch: every failure of long
    ago would count as of that day (N3862)."""
    e = m.InteractionEvent
    return db.query(e.id).filter(e.campaign_id == camp.id,
                                 e.occurred_at < launched - _CLOCKS_APART).first() is not None


def rids_of(gc: dict) -> set[str]:
    """GoPhish's ids of a campaign's recipients (its results, its answer to a launch): all of them, from its
    launch on, each given once and never again."""
    return {str(res["id"]) for res in gc.get("results") or [] if res.get("id")}


def _has_others(db, camp: m.Campaign, rids: set[str]) -> bool:
    """Has our campaign a recipient, by their rid, who is not among those GoPhish lists - `rids`, if any?"""
    t = m.CampaignTarget
    ours = db.query(t.gophish_rid).filter(t.campaign_id == camp.id, t.gophish_rid.is_not(None))
    return bool(rids) and any(rid not in rids for (rid,) in ours)


def _without_number(db, tenant_id: str, rids: set[str]) -> m.Campaign | None:
    """Our campaign that has one of GoPhish's `rids` and no number: it was taken off (take_number_off), and
    the connection leads to the GoPhish of before again (N3967). One unlinked by hand has no rid."""
    c, t, listed = m.Campaign, m.CampaignTarget, sorted(rids)
    for i in range(0, len(listed), _IN_CHUNK):
        camp = (db.query(c).populate_existing().join(t, t.campaign_id == c.id)
                .filter(c.tenant_id == tenant_id, c.external_ref.is_(None), t.tenant_id == tenant_id,
                        t.gophish_rid.in_(listed[i:i + _IN_CHUNK])).order_by(c.id).first())
        if camp is not None:
            return camp
    return None


def take_number_off(db, tenant_id: str, ext: str, launched: datetime | None, rids: set[str],
                    just_launched: bool = False) -> list[m.Campaign]:
    """GoPhish's number `ext` taken off our campaigns that are not its campaign of today (N3960): those older
    than its launch (predates), or dated more than a day after it - the connection leads to an older GoPhish
    (N4021) -, that have a rid GoPhish does not list among its recipients' `rids`. One such rid is enough: a
    webhook that came before this may have added some of the other campaign's. Where GoPhish lists nobody, or
    ours has no rid - linked to another number by hand (recipients.forget_rids), or known from before the rids
    were kept -, nothing tells the two apart, and it keeps its number. `just_launched`: GoPhish has launched
    it this moment, so ours is no newer one, and one of the two other signs is enough. And every other
    campaign loses the number when GoPhish lists the one that had it before (_without_number): that one has it
    again.

    A campaign keeps all it has but its number. Under the organisation's lock, and its row written before any
    recipient's, as an edit of the link does it (manage.campaigns.hold_to_relink): a webhook that is storing
    on it ends first (then: hand_over), and one that comes now finds the number gone."""
    if launched is None:
        return []
    linked = (db.query(m.Campaign).populate_existing().filter_by(tenant_id=tenant_id, external_ref=ext)
              .order_by(m.Campaign.id).all())
    if linked and all(camp.created_at == launched for camp in linked):      # as nearly always
        return []
    back = _without_number(db, tenant_id, rids)
    off = [camp for camp in linked if camp.created_at != launched and (back is not None or (
        predates(db, camp, launched) or _has_others(db, camp, rids) if just_launched
        else (camp.created_at > launched + _CLOCKS_APART or predates(db, camp, launched))
        and _has_others(db, camp, rids)))]
    for camp in off:
        camp.external_ref = None
    if back is not None:
        back.external_ref = ext
    db.flush()
    return off


def hand_over(db, old: m.Campaign, camp: m.Campaign, rids: set[str], launched: datetime, actor: str,
              events: set[tuple] | None = None) -> None:
    """What was told of GoPhish's campaign while `old` still had its number, moved to `camp`, its own (N3961):
    by a webhook - which names the recipient's rid, or none for a send and for a report GoPhish read from a
    mailbox -, by the landing page's script, and by the syncs of before this rule; these two are the person's
    whose row here has one of its rids. What names no rid is GoPhish's from its launch on, as long as `old` is
    the older of the two. Where `old` is the newer one, that time says nothing - all of its own came after
    it -, and GoPhish's own list of the campaign's events does: `events`, the kind and the time of each, None
    at a launch (N4022).

    The rids go too, each with the person it is bound to: their address may have changed since (N4023). And
    the number's way from one to the other, in the audit log and the server's."""
    _hold_targets(db, old.id)           # nothing of the page's is stored on it from here on
    e, t = m.InteractionEvent, m.CampaignTarget
    rows = {r.employee_id: r for r in db.query(t).populate_existing().filter_by(campaign_id=old.id)}
    named = {who: r.gophish_rid for who, r in rows.items() if r.gophish_rid in rids}
    is_newer = events is not None and old.created_at > launched

    def is_new(ev: m.InteractionEvent) -> bool:
        told = ev.event_metadata or {}
        if told.get("source") == "beacon":
            return ev.employee_id in named
        if told.get("source") != "gophish":         # a script's: it named our campaign, by our id
            return False
        if rid := told.get("gophish_rid"):
            return rid in rids
        if is_newer:
            return (ev.event_type, ev.occurred_at) in events
        return ev.occurred_at >= launched and ("ingest" not in told or ev.employee_id in named)
    moved = [ev for ev in db.query(e).filter(e.campaign_id == old.id, m.known_event_kinds(),
                                             e.occurred_at >= launched - _CLOCKS_APART) if is_new(ev)]
    for ev in moved:
        ev.campaign_id = camp.id
    db.flush()
    left = {who for (who,) in db.query(e.employee_id).filter_by(campaign_id=old.id).distinct()}
    for who in {*named, *(ev.employee_id for ev in moved)}:
        row = rows.get(who)
        if row is None or row.gophish_rid and row.gophish_rid not in rids:
            continue                    # a recipient of the old one, by its own rid
        if who in left:
            row.gophish_rid = None
        else:
            db.delete(row)
    db.flush()                          # before the same rids are written on the new one's rows
    _, people = _campaign_people(db, old.tenant_id, (), named)
    record_recipients(db, camp, [(person, named[who]) for who, person in people.items()])
    db.add(m.AuditLog(tenant_id=old.tenant_id, actor=actor, action="unlink_gophish",
                      detail={"campaign": old.id, "external_ref": camp.external_ref, "linked_now": camp.id,
                              "events_moved": len(moved)}))
    log.warning("gophish: the number %s is taken off campaign %s in tenant %s: in GoPhish it is another "
                "campaign's now, here %s", one_line(camp.external_ref), old.id, old.tenant_id, camp.id)


def _date_by_launch(db, tenant_id: str, ext: str, launched: datetime | None) -> tuple[int, int]:
    """Our campaigns linked to GoPhish campaign `ext` dated by its launch: how many had another date - one
    linked before this rule, or linked while nobody could ask GoPhish -, and how many kept theirs because
    they are older (predates). The same launch again changes none. Every campaign of the number (two may
    have it: Phase 10)."""
    if launched is None:
        return 0, 0
    linked = db.query(m.Campaign).populate_existing().filter_by(tenant_id=tenant_id, external_ref=ext)
    others = [camp for camp in linked if camp.created_at != launched]
    older = [camp for camp in others if predates(db, camp, launched)]
    for camp in others:
        if camp not in older:
            camp.created_at = launched
    db.flush()
    return len(others) - len(older), len(older)


def _stats(gc):
    c = {"sent": 0, "opened": 0, "clicked": 0, "submitted": 0, "reported": 0}
    for ev in gc.get("timeline", []) or []:
        kind = _EVENT_MAP.get(ev.get("message"))
        if kind is not None:
            c[kind] += 1
    return c


# our name of a stage -> GoPhish's in its short list
_COUNTED = {"sent": "sent", "opened": "opened", "clicked": "clicked", "submitted": "submitted_data",
            "reported": "email_reported"}


def list_campaigns_view(tenant):
    """Lightweight campaign list for the console: id, name, status, stats -
    GoPhish's own, as on its dashboard: people, not events -, and whether it's
    already linked to a platform campaign."""
    from app.db.base import SessionLocal
    camps = short_list(tenant)
    view = []
    s = SessionLocal()
    try:
        for gc in camps:
            stats = gc.get("stats") or {}
            ext = str(gc.get("id"))
            linked = s.query(m.Campaign).filter_by(
                tenant_id=tenant.id, external_ref=ext).first() is not None
            view.append({"id": gc.get("id"), "name": gc.get("name"),
                         "status": gc.get("status"), "launch_date": gc.get("launch_date"),
                         "stats": {ours: stats.get(theirs) or 0 for ours, theirs in _COUNTED.items()},
                         "linked": linked})
    finally:
        s.close()
    return view


def _new_employee(tenant_id, email, details):
    """A roster record for a GoPhish recipient address HR hasn't loaded yet,
    built from GoPhish's own recipient details."""
    fn = ((details.get("first_name") or "") + " "
          + (details.get("last_name") or "")).strip() or email
    shown = {"full_name": fn, "department": details.get("department") or "Imported",
             "job_title": details.get("position") or "Unknown"}
    return m.Employee(tenant_id=tenant_id, email=email,
                      **{field: cut(text, getattr(m.Employee, field)) for field, text in shown.items()})


_IN_CHUNK = 500     # values per IN (...) - well inside SQLite's variable limit


def _campaign_people(db, tenant_id, emails, ids):
    """The roster records one campaign concerns, read as they are now (under
    the roster lock): its recipient addresses and the people its rids are
    already bound to - not the whole roster (database review). Returns
    ({email: employee}, {id: employee}); populate_existing gives objects
    the session already holds their current values."""
    found = {}
    for column, values in ((m.Employee.email, list(emails)), (m.Employee.id, list(ids))):
        for i in range(0, len(values), _IN_CHUNK):
            for e in db.query(m.Employee).populate_existing().filter(
                    m.Employee.tenant_id == tenant_id, column.in_(values[i:i + _IN_CHUNK])):
                found[e.id] = e
    return {e.email: e for e in found.values()}, found


def _stored_events(db, campaign_id: str) -> set[tuple]:
    """What is stored of the campaign's events: (person, kind, when) - of the
    kinds this version knows (M3, N3010): no other is synced, and loading one
    fails."""
    e = m.InteractionEvent
    return {(r.employee_id, r.event_type, r.occurred_at) for r in
            db.query(e.employee_id, e.event_type, e.occurred_at).filter_by(campaign_id=campaign_id)
            .filter(m.known_event_kinds())}


def _wrong(what: str, text: str | None, column) -> str | None:
    """Why a text that names somebody cannot be stored - it holds a NUL, or is longer than its column -, said
    of `what` it is; None when it can."""
    why = HOLDS_NUL if _holds_nul(text) else too_long(text, column)
    return f"{what} {why}" if why else None


def _hold_targets(db, campaign_id: str) -> None:
    """The campaign's target rows held until its commit, before the sync asks
    again what is stored (the fifth adversarial check's rd-4): a webhook's
    delivery of an event the sync is about to store waits at its recipient's
    row (recipients.hold_target) and then reads it stored, or the sync waits
    for the delivery's commit and reads its. The strength of hold_target's
    own hold, in one statement for the campaign - never a write a person
    (design call N3522). SQLite: nothing is written here - the sync has held
    the database's write lock since lock_roster."""
    t = m.CampaignTarget
    db.query(t.id).filter(t.campaign_id == campaign_id).with_for_update(key_share=True).all()


def _campaign_not_synced(out: dict, tenant_id: str, ext: str, held: str, why: str = HOLDS_NUL) -> None:
    """A campaign GoPhish listed whose id, or name for a new link, holds a NUL,
    or whose id is longer than its column (N3779): not synced, said in the
    answer's details and named in the log (N1816) - on one line, whatever else
    the id holds (N2108)."""
    log.warning("gophish sync: campaign %s not synced in tenant %s: its %s %s, which cannot be stored",
                one_line(ext), tenant_id, held, why)
    out["campaigns_not_synced"] += 1
    out["details"].append({"gophish_id": ext.replace(NUL, "?"), "name": None,
                           "not_synced": CAMPAIGN_NOT_SYNCED if why == HOLDS_NUL
                           else CAMPAIGN_ID_TOO_LONG.format(why=why)})


def _campaign_passed_over(out: dict, tenant_id: str, ext: str, gc: dict) -> None:
    """A campaign GoPhish did not give (list_campaigns): said in the details, and named in the log."""
    log.warning("gophish sync: campaign %s passed over in tenant %s: %s", one_line(ext), tenant_id,
                one_line(gc["not_synced"]))
    out["campaigns_not_synced"] += 1
    out["details"].append({"gophish_id": ext, "name": gc.get("name"), "not_synced": gc["not_synced"]})


STOPPED_AFTER = "{why}. {n} campaign(s) were synced before that. Press Sync now again for the rest."


def sync_tenant(db, tenant_id):
    """Pull every campaign of the organisation's GoPhish into the platform; says what was done. GoPhish is
    asked for one campaign after the other: when it is away or too slow at one, those before it are stored and
    stay so, and the error says how many they are."""
    tenant = db.query(m.Tenant).filter_by(id=tenant_id).first()
    if tenant is None:
        raise GoPhishError("tenant not found")
    out = {"campaigns_synced": 0, "employees_created": 0,
           "events_ingested": 0, "skipped_existing": 0, "details": [],
           "recipients_not_synced": 0, "campaigns_not_synced": 0, "campaigns_redated": 0,
           "campaigns_date_kept": 0, "campaigns_unlinked": 0, "recipients_removed": 0}
    try:
        _sync_campaigns(db, tenant, out)
    except GoPhishError as e:
        if not out["campaigns_synced"]:
            raise
        _note_sync(db, tenant_id, out, stopped=True)
        # one of our own reasons ends with a full stop (outbound.AT_ONCE)
        said = STOPPED_AFTER.format(why=str(e).rstrip("."), n=out["campaigns_synced"])
        raise GoPhishError(said, status=e.status) from e
    _note_sync(db, tenant_id, out)
    return out


def _note_sync(db, tenant_id: str, out: dict, **more) -> None:
    db.add(m.AuditLog(tenant_id=tenant_id, actor="gophish-sync", action="sync_gophish",
                      detail={"campaigns": out["campaigns_synced"],
                              "events": out["events_ingested"],
                              # scores move by the first, and by the last somebody is not in them
                              **{k: out[k] for k in ("campaigns_redated", "campaigns_date_kept",
                                                     "campaigns_unlinked", "recipients_removed") if out[k]},
                              **more}))
    db.commit()


def _sync_campaigns(db, tenant: m.Tenant, out: dict) -> None:
    tenant_id = tenant.id
    # no connection is held, and no read transaction stays open ("idle in
    # transaction" on Postgres), for as long as GoPhish takes to answer - at the
    # next campaign neither: each ends with its commit
    campaigns = list_campaigns(outbound.before_call(db, tenant, "gophish_api_key"))
    gone_people = set()         # addresses left out: their person was removed from the roster (N3860)

    # Bulk, and committed per campaign: row-by-row work held SQLite's single
    # write lock for the whole sync, so webhooks arriving meanwhile failed
    # with "database is locked".
    # A text GoPhish sent that would be stored or looked up holds a NUL (N1816,
    # review C56b-3): no database is given one - that ONE recipient is left out of
    # its campaign (no roster record, no target, no event), or that ONE campaign
    # is not synced, each named in the log; the rest is synced. The same for a text
    # that names somebody or something and is longer than its column; one that only
    # shows is cut (N3779).
    for gc in campaigns:
        ext = str(gc.get("id"))
        if _holds_nul(ext):
            _campaign_not_synced(out, tenant_id, ext, "id")
            continue
        if long := too_long(ext, m.Campaign.external_ref):
            _campaign_not_synced(out, tenant_id, ext, "id", long)
            continue
        if gc.get("not_synced"):
            _campaign_passed_over(out, tenant_id, ext, gc)
            continue
        left = {}            # an address left out of this campaign -> what is wrong with a text of theirs
        names = {}
        for res in gc.get("results", []) or []:
            em = normalise_email(res.get("email") or "")
            if em:
                rid = str(res["id"]) if res.get("id") else None
                held = (_wrong("address", em, m.Employee.email)
                        or _wrong("rid", rid, m.CampaignTarget.gophish_rid))
                if held:
                    left.setdefault(em, held)
                else:
                    names[em] = res
        timeline = []
        for ev in gc.get("timeline", []) or []:
            et = _EVENT_MAP.get(ev.get("message"))
            em = normalise_email(ev.get("email") or "")
            if et is not None and em:
                if held := _wrong("address", em, m.Employee.email):
                    left.setdefault(em, held)
                elif em not in left:
                    timeline.append((m.EventType(et), em, ev))

        rids = {em: (str(res["id"]) if res.get("id") else None) for em, res in names.items()}
        for _, em, _ in timeline:
            rids.setdefault(em, None)

        # each campaign is its own transaction (committed below): take the
        # roster lock again - someone may have been added, renamed or deleted
        # since the last campaign committed
        lock_roster(db, tenant_id)
        launched, listed = launched_at(gc), rids_of(gc)
        others = take_number_off(db, tenant_id, ext, launched, listed)
        camp = linked_campaign(db, tenant_id, ext)
        if camp is None and _holds_nul(gc.get("name")):     # a new link stores its name
            db.rollback()                                   # the lock, before GoPhish is asked for the next
            _campaign_not_synced(out, tenant_id, ext, "name")
            continue
        if camp is None:
            # New link: default tier/vector - Edit in the Campaigns tab changes them, and no later sync takes
            # that back. Dated by its launch, or else by its first event: dated today, a failure of long ago
            # would count as today's.
            camp = m.Campaign(tenant_id=tenant_id,
                              name=cut(gc.get("name"), m.Campaign.name) or f"GoPhish {ext}",
                              tier=2, attack_vector=m.AttackVector.credential_harvest,
                              status=m.CampaignStatus.running, external_ref=ext,
                              created_at=launched or _first_event(gc) or datetime.now(timezone.utc))
            db.add(camp)
            db.flush()
        for other in others:
            hand_over(db, other, camp, listed, launched, "gophish-sync",
                      {(et, at) for et, _, ev in timeline if (at := time_of(ev.get("time")))})
        out["campaigns_unlinked"] += len(others)
        redated, older = _date_by_launch(db, tenant_id, ext, launched)
        out["campaigns_redated"] += redated
        out["campaigns_date_kept"] += older

        # 0) a recipient whose rid is already bound is that person, even if
        #    their address has since changed in the directory (M6)
        bound = {t.gophish_rid: t.employee_id for t in db.query(
            m.CampaignTarget.gophish_rid, m.CampaignTarget.employee_id).filter(
            m.CampaignTarget.campaign_id == camp.id, m.CampaignTarget.gophish_rid.isnot(None))}
        roster, by_id = _campaign_people(db, tenant_id, rids, set(bound.values()))
        person = {}
        for em, rid in rids.items():
            if rid in bound and bound[rid] in by_id:
                person[em] = by_id[bound[rid]]

        # 1) a roster record for every other address GoPhish mentions - one flush;
        #    one whose details hold a NUL gets none, and is left out (N1816), and so
        #    is one whose person was removed from the roster (N3860)
        gone = removed.left_out(db, tenant_id, {em: rid for em, rid in rids.items()
                                                if em not in person and em not in roster})
        for em in rids:
            if em not in person and em not in gone:
                if em not in roster:
                    details = names.get(em, {})
                    held = next((f for f in _NEW_PERSON_FIELDS if _holds_nul(details.get(f))), None)
                    if held:
                        left.setdefault(em, f"{held} {HOLDS_NUL}")
                        continue
                    roster[em] = _new_employee(tenant_id, em, details)
                    db.add(roster[em])
                    out["employees_created"] += 1
                person[em] = roster[em]
        db.flush()
        for e in person.values():
            by_id[e.id] = e

        # 2) every recipient, with GoPhish's rid (results[].id) - including the
        #    ones who never opened anything: the rid is the only key the public
        #    beacon may use (C2), the target row records the send (H11)
        record_recipients(db, camp, [(person[em], rid) for em, rid in rids.items() if em in person])

        # 3) timeline events not stored yet - by the webhook, a previous sync or
        #    earlier in this one: one query for what exists (audit M4), asked
        #    again with the recipients held when any is new (rd-4)
        told = []
        for et, em, ev in timeline:
            if em in person:                 # else left out (N1816, N3860)
                # one whose time cannot be read is dated as its campaign, the same at every sync
                occurred = time_of(ev.get("time")) or launched or camp.created_at
                told.append(((person[em].id, et, as_utc(occurred)), occurred, ev))     # stored in UTC (M8)
        stored = _stored_events(db, camp.id)
        if any(key not in stored for key, _, _ in told):
            _hold_targets(db, camp.id)
            stored = _stored_events(db, camp.id)
        ingested = 0
        for key, occurred, ev in told:
            if key in stored:
                out["skipped_existing"] += 1
                continue
            stored.add(key)
            # metadata only - provenance, never the submitted form payload
            employee_id, et, _ = key
            db.add(m.InteractionEvent(
                tenant_id=tenant_id, campaign_id=camp.id, employee_id=employee_id,
                event_type=et, value=None, breached=None, occurred_at=occurred,
                event_metadata={"source": "gophish", "ingest": "sync",
                                "gophish_campaign": ext, "gophish_event": ev.get("message")}))
            ingested += 1
        out["events_ingested"] += ingested
        out["campaigns_synced"] += 1
        out["details"].append({"gophish_id": ext, "name": gc.get("name"),
                               "events_ingested": ingested, "stats": _stats(gc),
                               "recipients_not_synced": len(left),
                               **({"recipients_removed": len(gone)} if gone else {}),
                               **({"number_taken_from": [other.name for other in others]} if others else {}),
                               **({"date_kept": DATE_KEPT} if older else {})})
        db.commit()      # release the write lock between campaigns
        out["recipients_not_synced"] += len(left)
        gone_people |= gone
        out["recipients_removed"] = len(gone_people)
        if older:
            log.warning("gophish sync: the campaign linked to %s in tenant %s has events from before GoPhish "
                        "launched that one, and keeps its date", one_line(ext), tenant_id)
        if gone:
            log.info("gophish sync: %d recipient(s) of campaign %s left out in tenant %s: they were removed "
                     "from the roster", len(gone), one_line(ext), tenant_id)
        for em, held in left.items():
            log.warning("gophish sync: recipient %s left out of campaign %s in tenant %s: their %s, which "
                        "cannot be stored", mask(em), one_line(ext), tenant_id, held)

